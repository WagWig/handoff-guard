"""Check findings against the SQLite snapshot without an MCP SDK or a model."""

import unittest

from guard.engine import Engine
from guard.evidence import Evidence, EvidenceError


EXPECTED = {
    "HG-001": "stale", "HG-002": "missing", "HG-003": "stale",
    "HG-004": "missing", "HG-005": "status_conflict", "HG-006": "version_ahead",
    "HG-007": "missing", "HG-008": "stale", "HG-009": "late_retry",
    "HG-010": "consistent", "HG-011": "consistent", "HG-012": "consistent",
}


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.engine = Engine()
        self.addCleanup(self.engine.close)
        self.cases = {row["id"]: row for row in self.engine.cases()}

    def detail(self, key):
        row = self.cases[key]
        return {
            "id": key, "as_of": self.engine.now, "decision": row["decision"],
            "events": row["events"], "has_crm_recording": key == "HG-009",
            "systems": {
                "Salesforce": {"version": row["version"], "stage": "closed won"},
                "HubSpot": {"version": row["marketing_version"], "stage": row["marketing"]},
                "ChurnZero": {"version": row["success_version"], "stage": row["success"]},
            },
        }

    def observation(self, key, target):
        common = {"id": key, "as_of": self.engine.now}
        if target == "Tryton":
            return dict(common, source=target, kind="recording", reads=[
                {"field": "sale.opportunity.state", "observed": stage}
                for stage in ("lead", "opportunity", "converted", "won")])
        rows = self.engine.db.execute(
            """SELECT at, version, stage FROM deliveries
               WHERE deal_id = ? AND target = ? AND at <= ? ORDER BY at, seq""",
            (key, target, self.engine.now))
        return dict(common, target=target, deliveries=[dict(r) for r in rows])

    def with_deliveries(self, key, *rows):
        """Append events to this test's private snapshot, then read it in reverse tool order."""
        self.engine.db.executemany(
            """INSERT INTO deliveries (deal_id, target, at, version, stage, detail)
               VALUES (?, ?, ?, ?, ?, 'Untrusted event note')""",
            [(key, target, f"2026-06-12T{at}Z", version, stage)
             for target, at, version, stage in rows])
        self.cases = {row["id"]: row for row in self.engine.cases()}
        ev = Evidence(key, self.detail(key))
        for target in ("ChurnZero", "HubSpot"):
            ev.observe(target, self.observation(key, target))
        return ev

    def test_model_choice_does_not_hide_a_second_problem(self):
        ev = self.with_deliveries("HG-009", ("ChurnZero", "10:29:55", 5, "pending"))
        with self.assertRaises(EvidenceError):
            ev.destination_checks()  # Tryton is required for this case.
        ev.observe("Tryton", self.observation("HG-009", "Tryton"))
        report = ev.describe("late_retry")
        self.assertEqual(report["finding"], "late_retry")
        checks = report["destinations"]
        self.assertEqual([(c["target"], c["finding"]) for c in checks],
                         [("HubSpot", "late_retry"), ("ChurnZero", "status_conflict")])
        self.assertEqual(checks[0]["refs"], ["E1", "E2", "E3"])
        self.assertEqual(checks[1]["refs"], ["E1", "E4", "E5"])
        self.assertIn("10:29:55 UTC", report["evidence"][4]["text"])
        self.assertIn("v5 before v4", checks[0]["detail"])
        self.assertIn("active and pending at v5", checks[1]["detail"])
        self.assertNotIn("Untrusted event note", str(report))
        for check in checks:
            self.assertIn(check["detail"], report["summary"])
            self.assertIn(check["target"], report["next_step"])
        self.assertIn("blocked", report["next_step"])
        alternative = ev.describe("status_conflict")
        self.assertEqual(alternative["destinations"], checks)
        self.assertEqual(alternative["summary"], report["summary"])
        with self.assertRaises(EvidenceError):
            ev.describe("abstain")

    def test_both_versions_are_reported_even_with_the_same_finding(self):
        ev = self.with_deliveries("HG-006", ("HubSpot", "10:25:00", 12, "customer"),
                                 ("HubSpot", "10:25:00", 9, "customer"))
        report = ev.describe("version_ahead")
        self.assertEqual([c["finding"] for c in report["destinations"]], ["version_ahead"] * 2)
        self.assertIn("HubSpot reached v12", report["summary"])
        self.assertIn("last arrival was v9", report["summary"])
        self.assertIn("ChurnZero reached v10", report["summary"])
        self.assertIn("HubSpot and ChurnZero", report["next_step"])

    def test_matching_retries_can_disagree_with_the_expected_sale_status(self):
        ev = self.with_deliveries("HG-004", ("HubSpot", "10:18:00", 6, "prospect"),
                                 ("HubSpot", "10:19:00", 6, "prospect"))
        report = ev.describe("status_conflict")
        self.assertIn("prospect", report["summary"])
        self.assertIn("expected status is customer", report["summary"])
        self.assertNotIn("both", report["summary"])
        self.assertNotIn("ChurnZero", report["next_step"])

    def test_missing_and_stale_share_a_precise_recheck_time(self):
        self.engine.db.execute("UPDATE deals SET updated = '2026-06-12T10:15:01Z' WHERE id = 'HG-008'")
        self.engine.db.execute("DELETE FROM deliveries WHERE deal_id = 'HG-008' AND target = 'HubSpot'")
        ev = self.with_deliveries("HG-008")
        report = ev.describe("missing")
        self.assertEqual([c["finding"] for c in report["destinations"]], ["missing", "stale"])
        self.assertIn("10:15:01 UTC", report["evidence"][0]["text"])
        self.assertIn("HubSpot and ChurnZero at 10:30:01 UTC", report["next_step"])
        self.assertIn("v6", report["summary"])
        self.assertIn("v7", report["summary"])

    def test_untouched_clean_destination_is_attributed_to_the_overview(self):
        ev = Evidence("HG-001", self.detail("HG-001"))
        ev.observe("HubSpot", self.observation("HG-001", "HubSpot"))
        report = ev.describe("stale")
        clean = report["destinations"][1]
        self.assertEqual(clean["finding"], "consistent")
        self.assertEqual(clean["refs"], ["E1", "E4"])
        self.assertIn("overview", clean["detail"])
        self.assertIn("not inspected", clean["detail"])
        self.assertIn("HubSpot", report["next_step"])
        self.assertNotIn("ChurnZero", report["next_step"])

    def test_only_the_supported_finding_can_be_published(self):
        for key, expected in EXPECTED.items():
            with self.subTest(case=key):
                ev = Evidence(key, self.detail(key))
                self.assertFalse(ev.supports(expected))
                for target in ("HubSpot", "ChurnZero"):
                    ev.observe(target, self.observation(key, target))
                if key == "HG-009":
                    self.assertFalse(ev.ready)
                    ev.observe("Tryton", self.observation(key, "Tryton"))
                supported = {f for f in set(EXPECTED.values()) if ev.supports(f)}
                self.assertEqual(supported, {expected})
                with self.assertRaises(EvidenceError):
                    ev.describe("customer_contacted")
                report = ev.describe(expected)
                self.assertTrue(report["title"])
                self.assertIn("campaign", report["limitations"][0])
                if key == "HG-009":
                    self.assertIn("lower version", report["title"])
                    self.assertIn("v5 before v4", report["summary"])
                    self.assertIn("No live HubSpot", report["limitations"][1])
                    self.assertIn("won", report["evidence"][-1]["text"])
                if key == "HG-007":
                    self.assertIn("10:43 UTC", report["next_step"])

    def test_both_affected_destinations_are_required_and_notes_are_excluded(self):
        detail = self.detail("HG-003")
        detail["events"][0]["detail"] = "Untrusted event note"
        ev = Evidence("HG-003", detail)
        ev.observe("ChurnZero", self.observation("HG-003", "ChurnZero"))
        self.assertFalse(ev.supports("stale"))
        ev.observe("HubSpot", self.observation("HG-003", "HubSpot"))
        self.assertTrue(ev.supports("stale"))
        self.assertNotIn("decision", ev.model_data())
        self.assertNotIn("Untrusted event note", str(ev.model_data()))
        self.assertNotIn("Untrusted event note", str(ev.facts()))

    def test_wait_is_invalid_at_exactly_fifteen_minutes(self):
        detail = self.detail("HG-004")
        detail["decision"] = "wait"
        ev = Evidence("HG-004", detail)
        ev.observe("HubSpot", self.observation("HG-004", "HubSpot"))
        self.assertTrue(ev.ready)
        self.assertFalse(ev.supports("missing"))

    def test_duplicate_deliveries_cannot_be_silently_dropped(self):
        ev = Evidence("HG-010", self.detail("HG-010"))
        data = self.observation("HG-010", "ChurnZero")
        self.assertEqual([d["version"] for d in data["deliveries"]], [2, 2])
        with self.assertRaises(EvidenceError):
            ev.observe("ChurnZero", dict(data, deliveries=data["deliveries"][:1]))
        self.assertFalse(ev.ready)
        ev.observe("ChurnZero", data)
        self.assertTrue(ev.supports("consistent"))

    def test_inconsistent_observations_never_complete_a_case(self):
        detail = self.detail("HG-008")
        detail["systems"]["HubSpot"]["version"] = True
        with self.assertRaises(EvidenceError):
            Evidence("HG-008", detail)
        with self.assertRaises(EvidenceError):
            Evidence("HG-002", self.detail("HG-001"))
        ev = Evidence("HG-009", self.detail("HG-009"))
        delivery = self.observation("HG-009", "HubSpot")
        crm = self.observation("HG-009", "Tryton")
        for target, data in (
            ("HubSpot", dict(delivery, id="HG-001")),
            ("HubSpot", dict(delivery, as_of="2026-06-12T10:31:00Z")),
            ("HubSpot", dict(delivery, deliveries=[])),
            ("Tryton", dict(crm, kind="unavailable")),
            ("Tryton", dict(crm, reads=[])),
            ("Tryton", dict(crm, reads=[{"field": "lifecyclestage", "observed": "won"}])),
        ):
            with self.assertRaises(EvidenceError):
                ev.observe(target, data)
        self.assertFalse(ev.ready)
