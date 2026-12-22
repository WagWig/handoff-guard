"""Check the boundary between the archived investigation and fresh CRM reads."""

import unittest

from guard.evidence import EvidenceError
from guard.records import read_snapshot, replay_reads
from guard.site import snapshot
from guard.verification import CASE_ID, STAGES, check, tryton_history


class CRMConsistencyTests(unittest.TestCase):
    def test_a_non_won_last_read_invalidates_the_closed_sale_premise(self):
        records = read_snapshot()
        for stage in STAGES["Tryton"] - {"won"}:
            with self.subTest(stage=stage):
                records[2][CASE_ID][-1]["observed"] = stage
                evidence = replay_reads(records, CASE_ID, ["HubSpot", "Tryton"])
                self.assertTrue(evidence.ready)
                self.assertEqual(evidence.route, "review")
                self.assertFalse(evidence.supports("late_retry"))
                with self.assertRaises(EvidenceError):
                    evidence.describe("late_retry")
                self.assertIn("Confirm the sale", evidence.facts()[-1]["text"])

    def test_fresh_mismatches_never_inherit_a_previous_confirmation(self):
        archive = snapshot()
        for stage in ("converted", "lost", "cancelled"):
            with self.subTest(stage=stage):
                fresh = archive["crm"]["reads"][:-1] + [dict(check("Tryton", "won"), observed=stage)]
                page = snapshot(live=True, crm_reads=fresh)
                last = page["crm"]["reads"][-1]
                self.assertEqual(last["observed"], stage)
                self.assertEqual(last["result"], "mismatch")
                self.assertTrue(page["crm"]["fresh"])
                self.assertNotIn(CASE_ID, page["agent"]["reports"])
                self.assertIn("HG-001", page["agent"]["reports"])
                case = next(c for c in page["cases"] if c["id"] == CASE_ID)
                self.assertEqual(case["decision"], "review")
                self.assertFalse(case["repairable"])
        self.assertIn(CASE_ID, archive["agent"]["reports"])

    def test_same_end_state_does_not_imply_same_history(self):
        page = snapshot(live=True, crm_reads=[check("Tryton", "won")])
        self.assertEqual(len(page["crm"]["reads"]), 1)
        self.assertNotIn(CASE_ID, page["agent"]["reports"])
        empty = snapshot(live=True, crm_reads=[])
        self.assertNotIn("crm", empty)
        self.assertNotIn(CASE_ID, empty["agent"]["reports"])

    def test_unknown_sources_and_mixed_sessions_are_rejected(self):
        valid = check("Tryton", "won")
        for change in ({"field": "other"}, {"case_id": "HG-010"},
                       {"source": "HubSpot"}, {"observed": "customer"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                tryton_history([dict(valid, **change)])
        with self.assertRaisesRegex(ValueError, "recorded Tryton"):
            snapshot(live=True, agent=True, crm_reads=[valid])
