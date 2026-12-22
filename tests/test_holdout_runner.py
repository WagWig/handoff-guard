import unittest
from importlib.util import find_spec
from unittest.mock import AsyncMock, patch

from evaluation.holdout import inputs
from evaluation.holdout.baseline import minimal_baseline
from evaluation.holdout.run import holdout_client, observe, rules_only
from guard.agent import read
from guard.local_model import ModelError
from guard.records import read_snapshot


class InputTests(unittest.TestCase):
    def test_inputs_exclude_answers_and_keep_equal_timestamp_order(self):
        with patch.object(inputs, "load", wraps=inputs.load) as loader:
            data = inputs.inputs()
        self.assertEqual([call.args[0].name for call in loader.call_args_list],
                         ["cases.json", "fixtures.json"])
        self.assertEqual(len(data["deals"]), 36)
        self.assertEqual({row["detail"] for row in data["deliveries"]}, {"Delivery"})
        rows = [r["version"] for r in data["deliveries"]
                if r["deal_id"] == "HG-113" and r["target"] == "HubSpot"]
        self.assertEqual(rows, [40, 42, 41])

    def test_different_ids_cannot_mask_a_repeated_history(self):
        rows = inputs.load(inputs.ROOT / "cases.json")
        rows[-1] = dict(rows[0], id=rows[-1]["id"])
        with patch.object(inputs, "load", side_effect=[rows, {"deals": [], "deliveries": []}]):
            with self.assertRaisesRegex(ValueError, "Repeated history"):
                inputs.inputs()


@unittest.skipUnless(find_spec("mcp"), "Install requirements-mcp.txt to run the holdout server")
class RunnerTests(unittest.IsolatedAsyncioTestCase):
    async def test_minimal_plan_matches_actual_stdio_calls_on_every_holdout_case(self):
        snapshot = read_snapshot(inputs.inputs())
        calls = 0
        async with holdout_client() as session:
            for key in inputs.IDS:
                with self.subTest(case=key):
                    expected = minimal_baseline(snapshot, key)
                    with patch("evaluation.holdout.run.agent.read", wraps=read) as tool:
                        result = await rules_only(session, key, minimal=True)
                    trace = [call.kwargs.get("target", call.args[1]) for call in tool.await_args_list]
                    self.assertEqual(trace, expected["minimal_reads"])
                    self.assertEqual(result["rules_finding"], expected["minimal_finding"])
                    calls += len(trace)
        self.assertEqual(calls, 102)

    async def test_separate_snapshot_and_real_tool_trace(self):
        async with holdout_client() as session:
            self.assertTrue((await session.call_tool("explain_handoff", {"case_id": "HG-009"})).is_error)
            observed = await read(session, "inspect_delivery", case_id="HG-125", target="HubSpot")
            self.assertEqual(observed["deliveries"], [])
            model = AsyncMock()
            model.choose.side_effect = ["inspect_delivery:HubSpot", "finish", "missing", "late_retry"]
            record = await observe(session, model, "HG-113")
            self.assertEqual(record["choices"], ["missing", "late_retry"])
            self.assertEqual(record["finding"], "late_retry")
            self.assertEqual(record["reads"], ["explain_handoff", "HubSpot"])
            self.assertEqual(record["rules_finding"], "late_retry")
            for call in model.choose.await_args_list:
                self.assertNotIn("HG-113", call.args[0])
                self.assertNotIn("review", call.args[0])

    async def test_service_failure_counts_separately_from_abstention(self):
        async with holdout_client() as session:
            for last, status in ((ModelError("offline"), "error"), ("abstain", "abstained")):
                model = AsyncMock()
                model.choose.side_effect = ["inspect_delivery:HubSpot", "finish", last]
                row = await observe(session, model, "HG-113")
                self.assertEqual(row["status"], status)
                self.assertIsNone(row["finding"])
                self.assertEqual(row["rules_finding"], "late_retry")

    async def test_failed_second_request_is_still_an_attempt(self):
        async with holdout_client() as session:
            model = AsyncMock()
            model.choose.side_effect = ["inspect_delivery:HubSpot", "finish", "missing",
                                        ModelError("offline")]
            row = await observe(session, model, "HG-113")
            self.assertEqual(row["status"], "error")
            self.assertEqual(row["choices"], ["missing"])
            self.assertEqual(row["diagnosis_attempts"], 2)
