"""Compare an independent CRM read with the same synthetic handoff each time."""

from contextlib import closing

from .engine import Engine


CASE_ID = "HG-009"
STAGES = {
    "Tryton": {"lead", "opportunity", "converted", "won", "lost", "cancelled"},
    "HubSpot": {"lead", "opportunity", "customer"},
}


def handoff():
    """Pin the walkthrough to its bundled example, never a user's custom queue."""
    with closing(Engine()) as engine:
        case = next((c for c in engine.cases() if c["id"] == CASE_ID), None)
    if not case or not case["read_marketing"] or case["decision"] != "review":
        raise ValueError("The example requires an unresolved late marketing delivery.")
    return case


def check(source: str, stage: str) -> dict:
    """A stage match is evidence for a single field. It grants no write access."""
    if source not in STAGES or not isinstance(stage, str) or stage not in STAGES[source]:
        raise ValueError("Unknown CRM or unsupported stage.")
    return _comparison(handoff(), source, stage)


def _comparison(case, source, stage):
    # Every source opportunity in this demo is closed won. Tryton verifies the
    # sale itself. HubSpot independently verifies the projected contact stage.
    expected = "won" if source == "Tryton" else case["marketing"]
    return {
        "case_id": case["id"],
        "source": source,
        "field": "sale.opportunity.state" if source == "Tryton" else "lifecyclestage",
        "expected": expected,
        "observed": stage,
        "result": "match" if stage == expected else "mismatch",
        "queue_decision": case["decision"],
    }


def tryton_history(rows):
    """Bind every read to the synthetic opportunity and recompute any cached verdict."""
    if not isinstance(rows, list) or len(rows) > 20:
        raise ValueError("Invalid Tryton history.")
    case = handoff()
    history = []
    for row in rows:
        if (not isinstance(row, dict) or row.get("source") != "Tryton"
                or row.get("case_id") != CASE_ID or row.get("field") != "sale.opportunity.state"
                or not isinstance(row.get("observed"), str) or row["observed"] not in STAGES["Tryton"]):
            raise ValueError("Unexpected Tryton observation.")
        history.append(_comparison(case, "Tryton", row["observed"]))
    return history
