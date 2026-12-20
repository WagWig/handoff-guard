import unittest
from unittest.mock import patch

from evaluation.holdout.inputs import IDS, digest, inputs
from evaluation.holdout.score import score


def fake_batch():
    rows = [
        dict(id=key, choices=["abstain"], status="abstained", finding=None,
             reads=["explain_handoff", "HubSpot"], actual_route="review",
             comparison="old", elapsed_ms=i, rules_ms=3, rules_finding="late_retry")
        for i, key in enumerate(IDS, 1)
    ]
    return dict(inputs_sha256=digest(inputs()), development_comparisons=["old"], predictions=rows)


class ScoringTests(unittest.TestCase):
    def test_key_overrules_the_guard_and_errors_stay_in_denominator(self):
        batch = fake_batch()
        rows = batch["predictions"]
        rows[0].update(choices=["stale"], finding="stale", status="verified")
        rows[1].update(choices=["stale", "missing"], finding="missing", status="verified",
                       actual_route="wait", comparison="new")
        rows[2].update(choices=[], finding=None, status="error")
        rows[14].update(choices=["status_conflict"], finding="status_conflict", status="verified")
        report = score(batch)
        self.assertFalse(report["results"][0]["correct"])
        metrics = report["metrics"]
        self.assertEqual(metrics["total"], 36)
        self.assertEqual(metrics["verified"], 3)
        self.assertEqual(metrics["first_correct"], 1)
        self.assertEqual(metrics["correct"], 2)
        self.assertEqual(metrics["wrong_accepted"], 1)
        self.assertEqual(metrics["abstained"], 32)
        self.assertEqual(metrics["errors"], 1)
        self.assertEqual(metrics["recovered"], 1)
        self.assertEqual(metrics["novel_total"], 1)
        self.assertEqual(metrics["novel_correct"], 1)
        self.assertEqual(metrics["median_ms"], 18.5)
        self.assertEqual(metrics["p90_ms"], 33)

    def test_failed_retry_counts_as_attempted_but_never_recovered(self):
        batch = fake_batch()
        batch["predictions"][0].update(status="error", choices=["missing"], diagnosis_attempts=2)
        metrics = score(batch)["metrics"]
        self.assertEqual(metrics["retried"], 1)
        self.assertEqual(metrics["recovered"], 0)
        self.assertEqual(metrics["errors"], 1)

    def test_missing_duplicate_extra_or_mismatched_data_cannot_improve_the_score(self):
        batch = fake_batch()
        rows = batch["predictions"]
        for invalid in (rows[:-1], rows + [rows[0]], rows[1:] + [rows[1]],
                        [*rows[:-1], dict(rows[-1], id="HG-900")]):
            with self.assertRaisesRegex(ValueError, "IDs"):
                score(dict(batch, predictions=invalid))
        with self.assertRaisesRegex(ValueError, "different inputs"):
            score(dict(batch, inputs_sha256="changed"))

    def test_impossible_attempts_and_duplicate_tool_reads_are_rejected(self):
        batch = fake_batch()
        row = batch["predictions"][0]
        for change in (dict(choices=["abstain", "missing"]), dict(choices=["stale"] * 2),
                       dict(choices=["stale", "missing", "late_retry"]), dict(status="verified"),
                       dict(reads=["explain_handoff", "HubSpot", "HubSpot"])):
            with patch.dict(row, change), self.assertRaises(ValueError):
                score(batch)
