"""Test the control loop with a scripted model and the actual MCP transport."""

from importlib.util import find_spec
import unittest
from unittest.mock import AsyncMock, patch

from guard.agent import client, investigate, read, run
from guard.evidence import EvidenceError
from guard.local_model import ModelError


class ScriptedModel:
    name = "scripted-test"

    def __init__(self, *choices):
        self.actions = iter(choices)
        self.prompts = []

    async def choose(self, task, options):
        self.prompts.append((task, list(options)))
        return next(self.actions)


class BoundsTests(unittest.IsolatedAsyncioTestCase):
    async def test_forbids_write_tools_and_invalid_ids_before_dispatch(self):
        session = AsyncMock()
        with self.assertRaises(EvidenceError):
            await read(session, "approve", case_id="HG-001")
        with self.assertRaises(ValueError):
            await investigate(session, ScriptedModel(), "other")
        session.call_tool.assert_not_called()


@unittest.skipUnless(find_spec("mcp"), "Install requirements-mcp.txt for stdio investigations")
class AgentTests(unittest.IsolatedAsyncioTestCase):
    async def test_unavailable_model_is_a_clean_failure_not_a_recorded_result(self):
        model = AsyncMock()
        model.choose.side_effect = ModelError("unavailable")
        with self.assertRaisesRegex(ModelError, "unavailable"):
            await run(model, case_id="HG-009")

    async def test_model_can_start_from_independent_evidence_and_finish_early(self):
        model = ScriptedModel("read_crm_evidence", "inspect_delivery:HubSpot", "finish", "late_retry")
        result, = await run(model, case_id="HG-009")
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["route"], "review")
        self.assertEqual([c["tool"] for c in result["calls"]],
                         ["explain_handoff", "read_crm_evidence", "inspect_delivery"])
        self.assertEqual(result["evidence"][-1]["source"], "Tryton")
        self.assertNotIn("finish", model.prompts[1][1])
        self.assertNotIn("read_crm_evidence", model.prompts[1][1])
        for task, _ in model.prompts:
            self.assertNotIn("Drift Orchard", task)
            self.assertNotIn("queue_decision", task)
            self.assertNotIn("Prior prospect event", task)
            self.assertNotIn("HubSpot received an older version last.", task)

    async def test_second_attempt_is_bounded_and_has_no_answer_key(self):
        async with client() as session:
            model = ScriptedModel("inspect_delivery:HubSpot", "finish", "missing", "stale")
            report = await investigate(session, model, "HG-001")
            self.assertEqual(report["diagnosis_attempts"], 2)
            self.assertEqual(report["finding"], "stale")
            self.assertNotIn("missing", model.prompts[-1][1])
            wrong = ScriptedModel("inspect_delivery:HubSpot", "finish", "missing", "consistent")
            report = await investigate(session, wrong, "HG-001")
            self.assertEqual(report["status"], "abstained")
            self.assertIsNone(report["finding"])
            self.assertEqual(len(wrong.prompts), 4)
            uncertain = ScriptedModel("inspect_delivery:HubSpot", "finish", "abstain")
            report = await investigate(session, uncertain, "HG-001")
            self.assertEqual(report["status"], "abstained")
            self.assertEqual(report["diagnosis_attempts"], 1)

    async def test_arbitrary_tool_or_repeat_never_reaches_server(self):
        async with client() as session:
            for second in ("write_contact", "inspect_delivery:HubSpot", "finish"):
                model = ScriptedModel("inspect_delivery:HubSpot", second)
                with patch("guard.agent.read", wraps=read) as tool:
                    with self.assertRaises(EvidenceError):
                        await investigate(session, model, "HG-003")
                    self.assertEqual(tool.await_count, 2)

    async def test_queue_uses_list_tool_and_isolates_case_evidence(self):
        model = ScriptedModel("inspect_delivery:ChurnZero", "inspect_delivery:HubSpot", "missing",
                              "inspect_delivery:ChurnZero", "finish", "stale")
        with patch("guard.agent.read", wraps=read) as tool:
            results = await run(model, route="wait")
            self.assertEqual(tool.await_args_list[0].args[1], "list_handoffs")
        self.assertEqual([r["id"] for r in results], ["HG-007", "HG-008"])
        self.assertTrue(all(r["status"] == "verified" for r in results))
        self.assertNotIn("10:43", str(results[1]["evidence"]))
