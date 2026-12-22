from importlib.util import find_spec
import unittest
from unittest.mock import AsyncMock

from evaluation.destinations import measure, reconstruct
from evaluation.holdout.inputs import ROOT, load
from evaluation.holdout.run import holdout_client
from evaluation.holdout.score import RECORDING, score
from guard.agent import investigate
from guard.evidence import TARGETS


class CoverageTests(unittest.TestCase):
    def setUp(self):
        self.rows = score(load(RECORDING))["results"]
        self.reports = reconstruct(self.rows)
        self.key = load(ROOT.parent / "destination_key.json")

    def totals(self):
        return measure(self.rows, self.reports, self.key)

    def test_single_labels_can_match_the_original_key_and_still_omit_a_finding(self):
        self.assertTrue(all(r["correct"] for r in self.rows))
        self.assertEqual(self.totals(), {
            "cases": 36, "affected": 46, "both_affected": 16, "distinct_issues": 11,
            "agent_label_hits": 35, "rules_label_hits": 35, "check_hits": 46,
            "correct_destinations": 72, "complete_cases": 36, "false_alarms": 0, "no_report": 0,
        })
        case = self.reports["HG-136"]
        self.assertEqual(case["route"], "review")
        self.assertEqual([d["finding"] for d in case["destinations"]],
                         ["late_retry", "status_conflict"])
        self.assertIn("HubSpot and ChurnZero", case["next_step"])
        self.assertIn("blocked", case["next_step"])

    def test_swapping_the_systems_costs_two_hits_even_if_the_label_set_is_identical(self):
        a, b = self.reports["HG-136"]["destinations"]
        a["finding"], b["finding"] = b["finding"], a["finding"]
        self.assertEqual(self.totals()["check_hits"], 44)
        self.assertEqual(self.totals()["complete_cases"], 35)

    def test_missing_report_stays_in_the_denominator_and_false_alarm_is_counted(self):
        self.rows[-1].update(status="abstained", finding=None)
        self.reports = reconstruct(self.rows)
        self.assertIsNone(self.reports["HG-136"])
        self.reports["HG-111"]["destinations"][1]["finding"] = "missing"
        result = self.totals()
        self.assertEqual(result["affected"], 46)
        self.assertEqual(result["check_hits"], 44)
        self.assertEqual(result["false_alarms"], 1)
        self.assertEqual(result["complete_cases"], 34)
        self.assertEqual(result["no_report"], 1)

    def test_raw_events_respect_cutoff_and_ties(self):
        self.assertTrue(all(event["at"] <= "2026-06-12T10:30:00Z"
                            for r in self.reports.values() for events in r["events"].values()
                            for event in events))
        events = self.reports["HG-135"]["events"]["ChurnZero"]
        self.assertEqual([event["version"] for event in events], [99, 100, 99])
        self.assertEqual(events[-2]["at"], events[-1]["at"])

    def test_reject_duplicate_destination_and_incomplete_key(self):
        checks = self.reports["HG-119"]["destinations"]
        checks[1]["target"] = checks[0]["target"]
        with self.assertRaisesRegex(ValueError, "HG-119"):
            self.totals()
        del self.key["HG-112"]
        with self.assertRaisesRegex(ValueError, "IDs"):
            self.totals()

    def test_reject_mismatched_comparison_and_missing_required_read(self):
        self.rows[-1]["comparison"] = "Different evidence"
        with self.assertRaisesRegex(ValueError, "HG-136"):
            reconstruct(self.rows)
        self.rows[-1]["reads"] = ["explain_handoff", "HubSpot"]
        with self.assertRaises(ValueError):
            reconstruct(self.rows)


@unittest.skipUnless(find_spec("mcp"), "Install requirements-mcp.txt for stdio replay")
class ReplayParityTests(unittest.IsolatedAsyncioTestCase):
    async def test_browser_checks_agree_with_real_mcp_reads_for_every_recorded_choice(self):
        rows = score(load(RECORDING))["results"]
        offline = reconstruct(rows)
        async with holdout_client() as session:
            for row in rows:
                key = row["id"]
                with self.subTest(case=key):
                    # Replay the model's saved choices only. The MCP transport, SQLite
                    # query, evidence checks, retry loop and report renderer are real.
                    plan = ["inspect_delivery:" + t for t in row["reads"][1:]]
                    if len(plan) < len(TARGETS):
                        plan.append("finish")
                    model = AsyncMock()
                    model.choose.side_effect = plan + row["choices"]
                    live = await investigate(session, model, key)
                    self.assertEqual(model.choose.await_count, len(plan) + len(row["choices"]))
                    self.assertEqual(len(live["calls"]), row["calls"])
                    self.assertEqual(live["finding"], row["finding"])
                    for field in ("route", "destinations", "next_step"):
                        self.assertEqual(live[field], offline[key][field])
