import unittest

from guard.evidence import EvidenceError
from guard.records import read_snapshot, replay_reads


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.snapshot = read_snapshot()

    def test_only_the_recorded_targets_are_replayed(self):
        ev = replay_reads(self.snapshot, "HG-001", ["HubSpot"])
        self.assertEqual(list(ev.reads), ["HubSpot"])
        self.assertTrue(ev.supports("stale"))
        with self.assertRaises(EvidenceError):
            replay_reads(self.snapshot, "HG-003", ["ChurnZero"])

    def test_no_invented_or_repeated_sales_checks(self):
        for targets in (["HubSpot", "Tryton"], ["HubSpot", "HubSpot"], ["Other"]):
            with self.subTest(targets=targets), self.assertRaises(EvidenceError):
                replay_reads(self.snapshot, "HG-001", targets)
        with self.assertRaises(EvidenceError):
            replay_reads(self.snapshot, "HG-009", ["HubSpot", "ChurnZero"])
        ev = replay_reads(self.snapshot, "HG-009", ["HubSpot", "Tryton"])
        self.assertEqual(ev.crm[-1], "won")
        self.assertTrue(ev.supports("late_retry"))
