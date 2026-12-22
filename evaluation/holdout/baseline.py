"""Choose evidence from the overview alone, before seeing a model choice or answer key."""

from guard.evidence import Evidence, ISSUES, TARGETS
from guard.records import overview, replay_reads


def minimal_targets(ev):
    # The validator requires at least one inspected stream even on a perfect pair.
    return [t for t in TARGETS if t in ev.required] or [next(iter(TARGETS))]


def first_supported(ev):
    return next((label for label in ISSUES if ev.supports(label)), None)


def minimal_baseline(snapshot, case_id):
    """Replay the proposed plan offline. Count logical MCP calls, never infer latency."""
    cases, _, recordings = snapshot
    detail = overview(cases[case_id], bool(recordings.get(case_id)))
    targets = minimal_targets(Evidence(case_id, detail))
    if detail["has_crm_recording"]:
        targets.append("Tryton")
    ev = replay_reads(snapshot, case_id, targets)
    return {"minimal_reads": ["explain_handoff", *targets], "minimal_finding": first_supported(ev)}
