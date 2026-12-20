import unittest

from guard.evaluation import benchmark_cases, evaluate


class EvaluationTests(unittest.TestCase):
    def setUp(self):
        self.cases = benchmark_cases()

    def test_regression_suite(self):
        report = evaluate(reversed(self.cases))
        self.assertEqual(report["total"], 12)
        self.assertEqual(report["correct"], 12)
        self.assertEqual(report["repairs"], {
            "baseline": {"proposed": 7, "incorrect": 3, "missed": 0},
            "policy": {"proposed": 4, "incorrect": 0, "missed": 0},
        })
        # A missed conflict is a routing error. Both policies withheld repair.
        self.assertEqual(report["results"][5]["baseline"], "clear")
        self.assertEqual(report["results"][5]["expected"], "review")

    def test_regressed_predictions_do_not_change_reference_or_baseline(self):
        for case in self.cases:
            if case["id"] in {"HG-005", "HG-008"}:
                case["decision"] = "repair"
        report = evaluate(self.cases)
        self.assertEqual(report["correct"], 10)
        self.assertEqual(report["repairs"]["policy"]["incorrect"], 2)
        self.assertEqual(report["repairs"]["baseline"]["incorrect"], 3)

    def test_abstaining_on_every_case_does_not_hide_missed_repairs(self):
        report = evaluate([dict(case, decision="wait") for case in self.cases])
        self.assertEqual(report["repairs"]["policy"],
                         {"proposed": 0, "incorrect": 0, "missed": 4})

    def test_duplicate_missing_or_unknown_cases_fail(self):
        for sample in (
            self.cases + self.cases[:1],
            self.cases[1:],
            self.cases + [dict(self.cases[0], id="HG-013")],
            self.cases[1:] + [dict(self.cases[0], id="unknown")],
        ):
            with self.subTest(ids=[case["id"] for case in sample]):
                with self.assertRaises(ValueError):
                    evaluate(sample)
