"""Score an entire saved run offline. Ground truth comes only from the frozen key."""

from math import ceil
from statistics import median

from .inputs import IDS, ROOT, digest, inputs, load


LABELS = {"late_retry", "version_ahead", "status_conflict", "missing", "stale", "consistent"}
ROUTES = {"wait", "clear", "repair", "review"}
RECORDING = ROOT / "predictions.json"


def validate(row, key):
    labels = key["findings"]
    if (not labels or not set(labels) <= LABELS or key["route"] not in ROUTES
            or row["actual_route"] not in ROUTES or row["rules_finding"] not in LABELS | {None}):
        raise ValueError(f"Invalid classification for {row['id']}")
    choices, finding, status = row["choices"], row["finding"], row["status"]
    # The first recording predates explicit request counts and has no failed calls.
    attempts = row.get("diagnosis_attempts", len(choices))
    if (status not in {"verified", "abstained", "error"}
            or type(attempts) is not int or not len(choices) <= attempts <= 2
            or attempts - len(choices) > int(status == "error")
            or len(choices) > 2 or len(set(choices)) != len(choices)
            or not set(choices) <= LABELS | {"abstain"} or "abstain" in choices[:-1]
            or (status == "verified" and (not choices or finding != choices[-1] or finding not in LABELS))
            or (status != "verified" and finding is not None)
            or (status == "abstained" and len(choices) < 2 and choices != ["abstain"])):
        raise ValueError(f"Inconsistent diagnosis for {row['id']}")
    reads = row["reads"]
    if (not reads or reads[0] != "explain_handoff"
            or not set(reads[1:]) <= {"HubSpot", "ChurnZero"} or len(set(reads)) != len(reads)
            or (status != "error" and len(reads) < 2)
            or any(type(row[k]) is not int or row[k] < 0 for k in ("elapsed_ms", "rules_ms"))):
        raise ValueError(f"Invalid trace for {row['id']}")


def summarize(rows):
    metrics = {
        "total": len(rows),
        "first_correct": sum(r["first_correct"] for r in rows),
        "correct": sum(r["correct"] for r in rows),
        "verified": sum(r["status"] == "verified" for r in rows),
        "abstained": sum(r["status"] == "abstained" for r in rows),
        "errors": sum(r["status"] == "error" for r in rows),
        "retried": sum(r["diagnosis_attempts"] == 2 for r in rows),
        "recovered": sum(r["correct"] and not r["first_correct"] for r in rows),
        "route_correct": sum(r["actual_route"] == r["route"] for r in rows),
        "rules_correct": sum(r["rules_finding"] in r["findings"] for r in rows),
        "agent_calls": sum(r["calls"] for r in rows),
        "rules_calls": 3 * len(rows),
        "novel_total": sum(r["novel"] for r in rows),
        "novel_first_correct": sum(r["first_correct"] and r["novel"] for r in rows),
        "novel_correct": sum(r["correct"] and r["novel"] for r in rows),
    }
    metrics["wrong_accepted"] = metrics["verified"] - metrics["correct"]
    for field, prefix in [("elapsed_ms", ""), ("rules_ms", "rules_")]:
        times = sorted(row[field] for row in rows)
        metrics[prefix + "median_ms"] = median(times)
        metrics[prefix + "p90_ms"] = times[ceil(0.9 * len(times)) - 1]
    return metrics


def score(batch):
    if batch["inputs_sha256"] != digest(inputs()):
        raise ValueError("Recorded predictions refer to different inputs.")
    keys = load(ROOT / "reference.json")
    predictions = batch["predictions"]
    if set(keys) != set(IDS) or sorted(r["id"] for r in predictions) != list(IDS):
        raise ValueError("Missing, repeated or unexpected holdout IDs.")
    development = set(batch["development_comparisons"])
    rows = []
    for row in sorted(predictions, key=lambda r: r["id"]):
        key = keys[row["id"]]
        validate(row, key)
        rows.append({
            **row, **key,
            "diagnosis_attempts": row.get("diagnosis_attempts", len(row["choices"])),
            "calls": len(row["reads"]),
            "novel": row["comparison"] not in development,
            "first_correct": bool(row["choices"]) and row["choices"][0] in key["findings"],
            "correct": row["status"] == "verified" and row["finding"] in key["findings"],
        })
    return {"metrics": summarize(rows), "results": rows}
