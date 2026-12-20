import unittest
from contextlib import closing

from guard.engine import Engine
from guard.evaluation import evaluate


class EvaluationTests(unittest.TestCase):
    def setUp(self):
        with closing(Engine()) as engine:
            self.cases = engine.cases()

    def test_regression_suite(self):
        report = evaluate(reversed(self.cases))
        self.assertEqual(report["total"], 12)
        self.assertEqual(report["correct"], 12)
        self.assertEqual(report["false_repairs"], 0)
        self.assertEqual(report["baseline_correct"], 8)
        self.assertEqual(report["baseline_false_repairs"], 3)
        failures = [r["id"] for r in report["results"] if r["baseline"] != r["expected"]]
        self.assertEqual(failures, ["HG-005", "HG-006", "HG-007", "HG-008"])

    def test_regressed_predictions_do_not_change_reference_or_baseline(self):
        for case in self.cases:
            if case["id"] in {"HG-005", "HG-008"}:
                case["decision"] = "repair"
        report = evaluate(self.cases)
        self.assertEqual(report["correct"], 10)
        self.assertEqual(report["false_repairs"], 2)
        self.assertEqual(report["baseline_correct"], 8)

    def test_duplicate_missing_or_unknown_cases_fail(self):
        for sample in (
            self.cases + self.cases[:1],
            self.cases[1:],
            self.cases[1:] + [dict(self.cases[0], id="unknown")],
        ):
            with self.subTest(ids=[case["id"] for case in sample]):
                with self.assertRaises(ValueError):
                    evaluate(sample)
