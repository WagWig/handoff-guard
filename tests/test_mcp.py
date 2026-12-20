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

        self.assertEqual({tool.name for tool in tools}, {"list_handoffs", "explain_handoff"})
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

    async def test_unknown_id_and_invalid_filter(self):
        async with open_client() as client:
            unknown = await client.call_tool("explain_handoff", {"case_id": "HG-999"})
            invalid = await client.call_tool("list_handoffs", {"decision": "approve"})
        self.assertTrue(unknown.is_error)
        self.assertTrue(invalid.is_error)
