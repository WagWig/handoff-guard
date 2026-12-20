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
