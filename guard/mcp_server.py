"""Expose the initial synthetic snapshot through a read-only MCP stdio server."""

from collections import defaultdict
from contextlib import closing
import json
from pathlib import Path
from typing import Any, Literal

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from .engine import NOW, Engine
from .verification import CASE_ID, STAGES


Decision = Literal["repair", "review", "wait", "clear"]
Destination = Literal["HubSpot", "ChurnZero"]
READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)
RECORDING = Path(__file__).resolve().parents[1] / "docs" / "tryton-run.json"
NEXT_STEP = {
    "repair": "Ask a human to approve replay of the current Salesforce version.",
    "review": "Have the owner resolve the version conflict before any replay.",
    "wait": "Recheck after the 15-minute sync window.",
    "clear": "No follow-up needed.",
}


def _recorded_reads():
    """Expose only the stored opportunity state, never a verdict or customer data."""
    try:
        records = json.loads(RECORDING.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(records, list) or not all(
        isinstance(r, dict) and r.get("case_id") == CASE_ID and r.get("source") == "Tryton"
        and r.get("field") == "sale.opportunity.state"
        and isinstance(r.get("observed"), str) and r["observed"] in STAGES["Tryton"]
        for r in records
    ):
        return []
    return [{"field": r["field"], "observed": r["observed"]} for r in records]


def build_server(data=None) -> MCPServer:
    # Materialize the evidence once. No tool receives a database connection.
    streams = defaultdict(list)
    with closing(Engine(data)) as engine:
        cases = {row["id"]: row for row in engine.cases()}
        for row in engine.db.execute(
            """SELECT deal_id, target, at, version, stage
               FROM deliveries WHERE at <= ?
               ORDER BY deal_id, target, at, seq""", (NOW,)
        ):
            streams[row["deal_id"], row["target"]].append(
                {key: row[key] for key in ("at", "version", "stage")}
            )
    readings = {CASE_ID: _recorded_reads()} if data is None else {}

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
        row = get_case(case_id)
        return {
            "as_of": NOW,
            "id": case_id,
            "name": row["name"],
            "has_crm_recording": bool(readings.get(case_id)),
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
