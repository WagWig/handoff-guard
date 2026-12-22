"""Collect predictions without reading reference answers or changing the live agent."""

import argparse
import asyncio
import json
from pathlib import Path
import sys
from time import monotonic

from guard import agent
from guard.evidence import Evidence, TARGETS
from guard.local_model import LocalModel, ModelError

from .baseline import first_supported, minimal_targets
from .inputs import IDS, ROOT, digest, inputs, load


def holdout_client():
    from mcp import Client, StdioServerParameters

    return Client(StdioServerParameters(
        command=sys.executable, args=["-B", "-m", "evaluation.holdout.server"],
        cwd=ROOT.parents[1],
    ), read_timeout_seconds=12)


class Trace:
    """Observe model outputs and actual tool requests without changing their values."""

    def __init__(self, session, model):
        self.session = session
        self.model = model
        self.name = model.name
        self.reads = []
        self.choices = []
        self.attempts = 0
        self.first_prompt = None

    async def call_tool(self, name, args):
        self.reads.append(args.get("target", name))
        return await self.session.call_tool(name, args)

    async def choose(self, task, options):
        if "abstain" not in options:
            return await self.model.choose(task, options)
        self.attempts += 1
        if self.attempts == 1:
            self.first_prompt = task
        answer = await self.model.choose(task, options)
        self.choices.append(answer)
        return answer


async def rules_only(session, key, *, minimal=False):
    """Keep exhaustive reads for the original experiment, optionally test the smaller plan."""
    started = monotonic()
    detail = await agent.read(session, "explain_handoff", case_id=key)
    ev = Evidence(key, detail)
    targets = minimal_targets(ev) if minimal else TARGETS
    for target in targets:
        history = await agent.read(session, "inspect_delivery", case_id=key, target=target)
        ev.observe(target, history)
    if ev.crm_available:
        ev.observe("Tryton", await agent.read(session, "read_crm_evidence", case_id=key))
    label = first_supported(ev)
    return {"rules_finding": label, "rules_ms": round((monotonic() - started) * 1000),
            "comparison": ev.comparison(), "actual_route": ev.route}


async def observe(session, model, key):
    trace = Trace(session, model)
    started = monotonic()
    try:
        report = await agent.investigate(trace, trace, key)
    except (ValueError, ModelError):
        report = {"status": "error", "finding": None}
    elapsed = round((monotonic() - started) * 1000)
    baseline = await rules_only(session, key)
    if trace.first_prompt and not trace.first_prompt.endswith(
            "\nInput: " + baseline["comparison"] + "\nOutput:"):
        raise ValueError(f"Different comparison in the first diagnosis for {key}")
    if "route" in report and report["route"] != baseline["actual_route"]:
        raise ValueError(f"Inconsistent SQL route for {key}")
    return {"id": key, **baseline, "reads": trace.reads, "choices": trace.choices,
            "diagnosis_attempts": trace.attempts,
            "finding": report["finding"], "status": report["status"], "elapsed_ms": elapsed}


async def collect(port):
    data = inputs()
    model = LocalModel(port)
    rows = []
    async with holdout_client() as session:
        for key in IDS:
            rows.append(await observe(session, model, key))
            print(f"{key} recorded ({len(rows)}/{len(IDS)})", file=sys.stderr, flush=True)
    # Derive exact-text overlap only after the last holdout prediction.
    development = load(ROOT.parents[1] / "guard" / "fixtures.json")
    async with agent.client() as session:
        comparisons = [(await rules_only(session, sale["id"]))["comparison"]
                       for sale in development["deals"]]
    return {"inputs_sha256": digest(data), "model_alias": model.name,
            "development_comparisons": sorted(set(comparisons)), "predictions": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New JSON file for this batch")
    parser.add_argument("--model-port", type=int, default=8941)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Select a new path to preserve the existing run.")
    try:
        batch = asyncio.run(collect(args.model_port))
    except ImportError:
        parser.error("Install requirements-mcp.txt before collecting predictions.")
    with args.output.open("x", encoding="utf-8", newline="\n") as output:
        json.dump(batch, output, indent=2)
        output.write("\n")
    return int(any(row["status"] == "error" for row in batch["predictions"]))


if __name__ == "__main__":
    raise SystemExit(main())
