"""Exercise real stdio requests without a model, credentials or network access."""

from importlib.util import find_spec
from pathlib import Path
import sys
import unittest


def open_client():
    from mcp import Client, StdioServerParameters

    params = StdioServerParameters(
        command=sys.executable,
        args=["-B", "-m", "guard.mcp_server"],
        cwd=Path(__file__).resolve().parents[1],
    )
    return Client(params)


@unittest.skipUnless(find_spec("mcp"), "Install requirements-mcp.txt for MCP tests")
class MCPTest(unittest.IsolatedAsyncioTestCase):
    async def test_read_only_tools_and_evidence(self):
        async with open_client() as client:
            tools = (await client.list_tools()).tools
            queue = await client.call_tool("list_handoffs", {"decision": "repair"})
            result = await client.call_tool("explain_handoff", {"case_id": "HG-001"})

        self.assertEqual({tool.name for tool in tools}, {
            "list_handoffs", "explain_handoff", "inspect_delivery", "read_crm_evidence",
        })
        for tool in tools:
            self.assertTrue(tool.annotations.read_only_hint)
            self.assertFalse(tool.annotations.open_world_hint)

        self.assertFalse(queue.is_error)
        ids = [item["id"] for item in queue.structured_content["cases"]]
        self.assertIn("HG-001", ids)

        self.assertFalse(result.is_error)
        detail = result.structured_content
        self.assertEqual(detail["decision"], "repair")
        self.assertEqual(detail["systems"]["Salesforce"]["version"], 8)
        self.assertEqual(detail["systems"]["HubSpot"]["version"], 7)
        self.assertEqual(detail["systems"]["ChurnZero"]["version"], 8)
        self.assertTrue(detail["events"])
        self.assertIn("approve", detail["next_step"])

    async def test_stream_order_duplicate_and_empty_destination(self):
        async with open_client() as client:
            async def deliveries(case_id, target):
                result = await client.call_tool(
                    "inspect_delivery", {"case_id": case_id, "target": target})
                self.assertFalse(result.is_error)
                content = result.structured_content
                self.assertEqual(content["id"], case_id)
                self.assertEqual(content["target"], target)
                self.assertEqual(content["as_of"], "2026-06-12T10:30:00Z")
                return content["deliveries"]

            late = await deliveries("HG-009", "HubSpot")
            duplicate = await deliveries("HG-010", "ChurnZero")
            missing = await deliveries("HG-002", "ChurnZero")

        self.assertEqual(late, [
            {"at": "2026-06-12T09:49:00Z", "stage": "customer", "version": 5},
            {"at": "2026-06-12T10:14:00Z", "stage": "prospect", "version": 4},
        ])
        self.assertEqual(len(duplicate), 2)
        self.assertEqual(duplicate[0], duplicate[1])
        self.assertEqual(missing, [])

    async def test_recorded_crm_reads_are_scoped_to_the_sale(self):
        async with open_client() as client:
            for case_id, stages in (
                ("HG-009", ["lead", "opportunity", "converted", "won"]),
                ("HG-001", []),
            ):
                result = await client.call_tool("read_crm_evidence", {"case_id": case_id})
                self.assertFalse(result.is_error)
                detail = await client.call_tool("explain_handoff", {"case_id": case_id})
                self.assertIs(detail.structured_content["has_crm_recording"], bool(stages))
                self.assertEqual(result.structured_content, {
                    "id": case_id, "as_of": "2026-06-12T10:30:00Z", "source": "Tryton",
                    "kind": "recording" if stages else "unavailable",
                    "reads": [{"field": "sale.opportunity.state", "observed": stage}
                              for stage in stages],
                })

    async def test_unknown_id_and_invalid_filter(self):
        async with open_client() as client:
            for tool, args in (
                ("explain_handoff", {"case_id": "HG-999"}),
                ("list_handoffs", {"decision": "approve"}),
                ("inspect_delivery", {"case_id": "HG-999", "target": "HubSpot"}),
                ("inspect_delivery", {"case_id": "HG-009", "target": "Salesforce"}),
                ("read_crm_evidence", {"case_id": "HG-999"}),
            ):
                with self.subTest(tool=tool, args=args):
                    result = await client.call_tool(tool, args)
                    self.assertTrue(result.is_error)
