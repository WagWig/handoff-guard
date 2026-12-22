"""Expose the initial synthetic snapshot through a read-only MCP stdio server."""

from typing import Any, Literal

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from .engine import NOW
from .records import overview, read_snapshot


Decision = Literal["repair", "review", "wait", "clear"]
Destination = Literal["HubSpot", "ChurnZero"]
READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)


def build_server(data=None) -> MCPServer:
    cases, streams, readings = read_snapshot(data)
    server = MCPServer("Handoff Guard")

    def get_case(case_id):
        if case_id not in cases:
            raise ToolError("Unknown case ID. Use list_handoffs to find an ID.")
        return cases[case_id]

    @server.tool(annotations=READ_ONLY)
    def list_handoffs(decision: Decision) -> dict[str, Any]:
        """List synthetic closed sales by decision. Use the returned ID for evidence."""
        matches = [
            {key: row[key] for key in ("id", "name", "owner", "reason")}
            for row in cases.values()
            if row["decision"] == decision
        ]
        return {"as_of": NOW, "decision": decision, "cases": matches}

    @server.tool(annotations=READ_ONLY)
    def explain_handoff(case_id: str) -> dict[str, Any]:
        """Get one synthetic case, its CRM versions, timeline and proposed next step."""
        return overview(get_case(case_id), bool(readings.get(case_id)))

    @server.tool(annotations=READ_ONLY)
    def inspect_delivery(case_id: str, target: Destination) -> dict[str, Any]:
        """Read arrivals in chronological order, including duplicates and older retries."""
        get_case(case_id)
        return {
            "id": case_id, "as_of": NOW, "target": target,
            "deliveries": streams.get((case_id, target), []),
        }

    @server.tool(annotations=READ_ONLY)
    def read_crm_evidence(case_id: str) -> dict[str, Any]:
        """Read recorded Tryton sales stages. Contact status remains unverified."""
        get_case(case_id)
        reads = readings.get(case_id, [])
        return {
            "id": case_id, "as_of": NOW, "source": "Tryton",
            "kind": "recording" if reads else "unavailable", "reads": reads,
        }

    return server


if __name__ == "__main__":
    build_server().run(transport="stdio")
