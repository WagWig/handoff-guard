"""Expose the initial synthetic snapshot through a read-only MCP stdio server."""

from typing import Any, Literal

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from .engine import NOW, Engine


Decision = Literal["repair", "review", "wait", "clear"]
READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)
NEXT_STEP = {
    "repair": "Ask a human to approve replay of the current Salesforce version.",
    "review": "Have the owner resolve the version conflict before any replay.",
    "wait": "Recheck after the 15-minute sync window.",
    "clear": "No follow-up needed.",
}


def build_server() -> MCPServer:
    # Materialize the evidence once. No tool receives a database connection.
    engine = Engine()
    try:
        cases = {row["id"]: row for row in engine.cases()}
    finally:
        engine.close()

    server = MCPServer("Handoff Guard")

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
        if case_id not in cases:
            raise ToolError("Unknown case ID. Use list_handoffs to find an ID.")
        row = cases[case_id]
        return {
            "as_of": NOW,
            "id": case_id,
            "name": row["name"],
            "decision": row["decision"],
            "reason": row["reason"],
            "next_step": ("Check the saved destination record after the late event."
                          if row["read_marketing"] or row["read_success"]
                          else NEXT_STEP[row["decision"]]),
            "systems": {
                "Salesforce": {"stage": "closed won", "version": row["version"]},
                "HubSpot": {"stage": row["marketing"], "version": row["marketing_version"]},
                "ChurnZero": {"stage": row["success"], "version": row["success_version"]},
            },
            "events": row["events"],
        }

    return server


if __name__ == "__main__":
    build_server().run(transport="stdio")
