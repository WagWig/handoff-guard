import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

from guard.engine import Engine


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.engine = Engine()
        self.addCleanup(self.engine.close)
        self.db = self.engine.db

    def by_id(self):
        return {case["id"]: case for case in self.engine.cases()}

    def test_retries_do_not_duplicate_amounts_or_revert_versions(self):
        cases = self.engine.cases()
        self.assertEqual(len(cases), 12)
        self.assertEqual(sum(c["amount"] for c in cases), 495000)
        self.assertEqual([c["id"] for c in cases], sorted(self.by_id()))
        late = self.by_id()["HG-009"]
        self.assertEqual(late["events"][-1]["version"], 4)
        self.assertEqual(late["marketing_version"], 5)
        self.assertEqual(late["decision"], "review")
        self.assertTrue(late["read_marketing"])
        self.assertFalse(late["repairable"])

    def test_late_arrival_is_scoped_to_a_destination_and_uses_sequence_for_ties(self):
        with self.db:
            self.db.execute(
                """INSERT INTO deliveries (deal_id, target, at, version, stage, detail)
                   VALUES ('HG-010', 'ChurnZero', ?, 1, 'pending', 'Retry')""",
                (self.engine.now,))
        case = self.by_id()["HG-010"]
        self.assertEqual(case["decision"], "review")
        self.assertTrue(case["read_success"])
        self.assertFalse(case["read_marketing"])
        self.assertEqual(case["success_version"], 2)
        with self.assertRaises(ValueError):
            self.engine.review("HG-010", 2)
        with self.db:
            self.db.execute(
                """INSERT INTO deliveries (deal_id, target, at, version, stage, detail)
                   VALUES ('HG-010', 'ChurnZero', ?, 2, 'active', 'Fresh delivery')""",
                (self.engine.now,))
        self.assertEqual(self.by_id()["HG-010"]["decision"], "clear")

    def test_time_cutoff_and_grace_boundary(self):
        self.engine.now = "2026-06-12T10:29:59Z"
        self.assertEqual(self.by_id()["HG-004"]["decision"], "wait")
        self.engine.now = "2026-06-12T10:30:00Z"
        self.assertEqual(self.by_id()["HG-004"]["decision"], "repair")
        self.engine.now = "2026-06-12T10:03:00Z"
        cases = self.by_id()
        self.assertNotIn("HG-004", cases)
        self.assertIsNone(cases["HG-001"]["success_version"])
        self.assertEqual(len(cases["HG-001"]["events"]), 2)

    def test_conflicting_history_requires_review_even_if_latest_looks_valid(self):
        with self.db:
            self.db.execute(
                """INSERT INTO deliveries (deal_id, target, at, version, stage, detail)
                   VALUES ('HG-005', 'HubSpot', ?, 4, 'customer', 'Replayed')""",
                (self.engine.now,),
            )
        case = self.by_id()["HG-005"]
        self.assertEqual(case["marketing"], "customer")
        self.assertEqual(case["decision"], "review")
        self.assertFalse(case["repairable"])
        self.assertIn("conflicting states", case["reason"])

    def test_absent_deliveries_do_not_prove_absent_contacts(self):
        cases = self.by_id()
        self.assertIn("No HubSpot delivery", cases["HG-004"]["reason"])
        self.assertIn("No ChurnZero delivery", cases["HG-002"]["reason"])

    def test_unexpected_sale_stage_is_distinct_from_two_incompatible_deliveries(self):
        with self.db:
            self.db.execute("DELETE FROM deliveries WHERE deal_id='HG-005' AND stage='customer'")
            self.db.execute("UPDATE deliveries SET stage='pending' WHERE deal_id='HG-011' AND target='ChurnZero'")
        cases = self.by_id()
        for key, message in (("HG-005", "prospect"), ("HG-011", "pending")):
            with self.subTest(case=key):
                self.assertIn(message, cases[key]["reason"])
                self.assertNotIn("conflicting states", cases[key]["reason"])
                self.assertEqual(cases[key]["decision"], "review")
                self.assertFalse(cases[key]["repairable"])

    def test_only_stale_or_missing_destinations_are_replayed(self):
        for case_id, targets in (
            ("HG-001", ["HubSpot"]),
            ("HG-002", ["ChurnZero"]),
            ("HG-003", ["HubSpot", "ChurnZero"]),
            ("HG-004", ["HubSpot"]),
        ):
            with self.subTest(case_id=case_id):
                before = self.by_id()[case_id]
                after = self.engine.review(case_id, before["version"])
                self.assertEqual(after["decision"], "clear")
                self.assertFalse(after["repairable"])
                added = after["events"][len(before["events"]):]
                self.assertEqual([e["source"] for e in added], ["Guard", *targets])
                self.assertEqual(after, self.engine.review(case_id, before["version"]))

    def test_reject_unknown_nonrepairable_and_stale_submissions(self):
        before = self.engine.cases()
        with self.assertRaises(KeyError):
            self.engine.review("HG-999", 1)
        for case in before:
            if case["decision"] != "repair":
                with self.assertRaises(ValueError):
                    self.engine.review(case["id"], case["version"])
        for version in (7, 9, 8.0, "8", True, None):
            with self.assertRaises(ValueError):
                self.engine.review("HG-001", version)
        self.assertEqual(self.engine.cases(), before)

    def test_recheck_after_destination_changes(self):
        case = self.by_id()["HG-001"]
        with self.db:
            self.db.execute(
                """INSERT INTO deliveries (deal_id, target, at, version, stage, detail)
                   VALUES ('HG-001', 'HubSpot', ?, 9, 'customer', 'Newer record')""",
                (self.engine.now,),
            )
        with self.assertRaises(ValueError):
            self.engine.review(case["id"], case["version"])
        self.assertEqual(self.by_id()["HG-001"]["marketing_version"], 9)

    def test_rollback_if_second_target_write_fails(self):
        before = self.engine.cases()
        self.db.execute(
            """CREATE TRIGGER reject_second BEFORE INSERT ON deliveries
               WHEN NEW.target = 'ChurnZero'
               BEGIN SELECT RAISE(ABORT, 'Simulated failure'); END"""
        )
        with self.assertRaises(sqlite3.IntegrityError):
            self.engine.review("HG-003", 12)
        self.assertEqual(self.engine.cases(), before)

    def test_concurrent_retries_and_isolated_instances(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            attempts = list(pool.map(lambda _: self.engine.review("HG-001", 8), range(8)))
        self.assertTrue(all(case == attempts[0] for case in attempts))
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM approvals").fetchone()[0], 1)
        with closing(Engine()) as other:
            self.assertEqual(other.cases()[0]["decision"], "repair")
