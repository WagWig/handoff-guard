"""Retrospective coverage of the archived single-label run, using standard Python."""

import json

from guard.evidence import ISSUES, TARGETS
from guard.records import read_snapshot, replay_reads

from .holdout.inputs import IDS, ROOT, inputs, load
from .holdout.score import RECORDING, score


def reconstruct(rows):
    """Use the exact destinations inspected in each successful investigation."""
    snapshot = read_snapshot(inputs())
    reports = {}
    for row in rows:
        key = row["id"]
        if row["status"] != "verified":
            reports[key] = None
            continue
        ev = replay_reads(snapshot, key, row["reads"][1:])
        if ev.route != row["actual_route"] or ev.comparison() != row["comparison"]:
            raise ValueError(f"Evidence drift for {key}")
        report = ev.describe(row["finding"])
        reports[key] = {
            "sale": ev.version, "sold": ev.sold, "route": ev.route,
            "destinations": report["destinations"], "next_step": report["next_step"],
            "events": {t: snapshot[1].get((key, t), []) for t in TARGETS},
        }
    return reports


def measure(rows, reports, key):
    """The key is unavailable to the component that generates the reports."""
    if (sorted(r["id"] for r in rows) != list(IDS)
            or set(reports) != set(IDS) or set(key) != set(IDS)):
        raise ValueError("Incomplete or repeated case IDs.")
    totals = dict(cases=len(rows), affected=0, both_affected=0, distinct_issues=0,
                  agent_label_hits=0, rules_label_hits=0, check_hits=0,
                  correct_destinations=0, complete_cases=0, false_alarms=0, no_report=0)
    for row in rows:
        case_id = row["id"]
        expected = key[case_id]
        if set(expected) != set(TARGETS) or not set(expected.values()) <= ISSUES.keys():
            raise ValueError(f"Invalid destination key for {case_id}")
        affected = {t: label for t, label in expected.items() if label != "consistent"}
        totals["affected"] += len(affected)
        totals["both_affected"] += len(affected) == 2
        totals["distinct_issues"] += len(set(affected.values())) == 2
        # Upper bound only. Neither headline explicitly identifies a destination.
        totals["agent_label_hits"] += sum(v == row["finding"] for v in affected.values())
        totals["rules_label_hits"] += sum(v == row["rules_finding"] for v in affected.values())
        report = reports[case_id]
        if report is None:
            totals["no_report"] += 1
            continue
        checks = report["destinations"]
        actual = {c["target"]: c["finding"] for c in checks}
        if len(checks) != 2 or set(actual) != set(TARGETS) or not set(actual.values()) <= ISSUES.keys():
            raise ValueError(f"Invalid destination checks for {case_id}")
        totals["complete_cases"] += actual == expected
        totals["correct_destinations"] += sum(actual[t] == v for t, v in expected.items())
        totals["check_hits"] += sum(actual[t] == v for t, v in affected.items())
        totals["false_alarms"] += sum(actual[t] != "consistent" for t in TARGETS if t not in affected)
    return totals


def audit(rows):
    reports = reconstruct(rows)
    totals = measure(rows, reports, load(ROOT.parent / "destination_key.json"))
    return {"metrics": totals, "reports": reports}


if __name__ == "__main__":
    saved = score(load(RECORDING))
    print(json.dumps(audit(saved["results"])["metrics"], indent=2))
