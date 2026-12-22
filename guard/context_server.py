"""Isolated read-only MCP service for the synthetic onboarding exercise."""

from typing import Any

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from .context_notes import snapshot


def build_server():
    records = snapshot()
    server = MCPServer("Onboarding context")

    @server.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False))
    def read_onboarding_notes(case_id: str) -> dict[str, Any]:
        """Read dated account notes known at the fixed cutoff for one synthetic sale."""
        if case_id not in records:
            raise ToolError("No onboarding file for this synthetic case.")
        return records[case_id]

    return server


if __name__ == "__main__":
    build_server().run(transport="stdio")
