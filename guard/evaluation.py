"""Score a fresh reconciliation snapshot against hand-labeled scenarios."""

import json
from contextlib import closing
from pathlib import Path

from .engine import Engine


SUITE = Path(__file__).resolve().parents[1] / "evaluation"
REFERENCE = SUITE / "reference.json"


def benchmark_cases():
    """Run the current SQL on a frozen input, independent of the review queue."""
    data = json.loads((SUITE / "fixtures.json").read_text(encoding="utf-8"))
    with closing(Engine(data)) as engine:
        return engine.cases()


def benchmark():
    return evaluate(benchmark_cases())


def _stage_only(case):
    if case["marketing"] == "customer" and case["success"] == "active":
        return "clear"
    return "repair"


def evaluate(cases):
    """Require the complete benchmark so missing rows cannot inflate accuracy."""
    reference = json.loads(REFERENCE.read_text(encoding="utf-8"))
    observed = {}
    for case in cases:
        key = case["id"]
        if key in observed:
            raise ValueError(f"Duplicate case: {key}")
        observed[key] = case
    if observed.keys() != reference.keys():
        missing = sorted(reference.keys() - observed.keys())
        extra = sorted(observed.keys() - reference.keys())
        raise ValueError(f"Case set mismatch. Missing {missing}, unexpected {extra}")

    results = [
        {
            "id": key,
            "name": observed[key]["name"],
            "expected": label["expected"],
            "actual": observed[key]["decision"],
            "baseline": _stage_only(observed[key]),
            "why": label["why"],
        }
        for key, label in reference.items()
    ]

    def false_repairs(field):
        return sum(r[field] == "repair" and r["expected"] != "repair" for r in results)

    return {
        "total": len(results),
        "correct": sum(r["actual"] == r["expected"] for r in results),
        "baseline_correct": sum(r["baseline"] == r["expected"] for r in results),
        "false_repairs": false_repairs("actual"),
        "baseline_false_repairs": false_repairs("baseline"),
        "results": results,
    }


def main():
    report = benchmark()
    print(json.dumps(report, indent=2))
    return int(report["correct"] != report["total"])


if __name__ == "__main__":
    raise SystemExit(main())
