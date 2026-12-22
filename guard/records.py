"""Read the same bounded snapshot for MCP and offline replay, without an SDK dependency."""

from collections import defaultdict
from contextlib import closing
import json
from pathlib import Path

from .engine import NOW, Engine
from .evidence import Evidence, TARGETS, require
from .verification import CASE_ID, STAGES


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


def read_snapshot(data=None):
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
    return cases, streams, readings


def overview(row, has_crm):
    case_id = row["id"]
    return {
        "as_of": NOW,
        "id": case_id,
        "name": row["name"],
        "has_crm_recording": has_crm,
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


def replay_reads(snapshot, case_id, targets):
    """Reconstruct only reads present in a trace. Never fill in a missing tool call."""
    cases, streams, recordings = snapshot
    recorded = recordings.get(case_id, [])
    ev = Evidence(case_id, overview(cases[case_id], bool(recorded)))
    seen = set()
    for target in targets:
        require(target not in seen)
        seen.add(target)
        if target == "Tryton":
            ev.observe(target, dict(id=case_id, as_of=NOW, source=target,
                                    kind="recording", reads=recorded))
        else:
            require(target in TARGETS)
            ev.observe(target, dict(id=case_id, as_of=NOW, target=target,
                                    deliveries=streams.get((case_id, target), [])))
    require(ev.ready)
    return ev
