"""Model-directed, read-only investigations over a local MCP stdio session."""

import argparse
import asyncio
import json
from pathlib import Path
import re
import sys
from time import monotonic

from .evidence import Evidence, ISSUES, TARGETS, require
from .local_model import LocalModel, ModelError


ROOT = Path(__file__).resolve().parents[1]
TOOLS = {"list_handoffs", "explain_handoff", "inspect_delivery", "read_crm_evidence"}
ROUTES = ("repair", "review", "wait", "clear")
PLAN = """Choose the next read-only tool. Focus on the destination with missing, older,
newer or repeated deliveries. Inspect its arrivals first. If available, check the
independent sales recording too. When those checks are complete, choose finish.
Do not repeat a tool on the same destination."""
DIAGNOSE = """Choose the label for this observation. Give priority to a backwards arrival or contradictory records.
Examples:
Input: CRM: no deliveries recorded by the cutoff.
Output: {"choice":"missing"}
Input: CRM: behind by 3 revisions.
Output: {"choice":"stale"}
Input: ahead by 2 revisions.
Output: {"choice":"version_ahead"}
Input: different statuses at the same revision.
Output: {"choice":"status_conflict"}
Input: arrival order goes backwards.
Output: {"choice":"late_retry"}
Input: versions and statuses agree.
Output: {"choice":"consistent"}
Use missing for an absent record. Use abstain only for ambiguous evidence."""


def client():
    from mcp import Client, StdioServerParameters

    server = StdioServerParameters(command=sys.executable, args=["-B", "-m", "guard.mcp_server"],
                                   cwd=ROOT)
    return Client(server, read_timeout_seconds=12)


async def read(session, name, **kwargs):
    # The endpoint, method, case ID and all parameters are bound by the host.
    require(name in TOOLS)
    reply = await session.call_tool(name, kwargs)
    require(not reply.is_error and isinstance(reply.structured_content, dict))
    return reply.structured_content


def prompt(instruction, evidence):
    # No account name, free-text note, SQL verdict or reference label enters a prompt.
    return instruction + "\nRecords: " + json.dumps(evidence.model_data(), separators=(",", ":"))


async def collect(session, model, ev, trace):
    remaining = {"inspect_delivery:" + t: t for t in TARGETS}
    if ev.crm_available:
        remaining["read_crm_evidence"] = "Tryton"
    while remaining:
        choices = list(remaining)
        if ev.ready:
            choices.append("finish")
        selection = await model.choose(prompt(PLAN, ev), choices)
        require(selection in choices)
        if selection == "finish":
            break
        target = remaining.pop(selection)
        name = selection.split(":")[0]
        args = {} if target == "Tryton" else {"target": target}
        data = await read(session, name, case_id=ev.case_id, **args)
        result = ev.observe(target, data)
        trace.append({"tool": name, "target": target, "result": result})
    require(ev.ready)


async def diagnose(model, ev):
    options = [*ISSUES, "abstain"]
    for attempt in (1, 2):
        instruction = DIAGNOSE
        if attempt == 2:
            instruction += "\nThe previous choice failed validation. Recheck the actual versions and stages."
        chosen = await model.choose(instruction + "\nInput: " + ev.comparison() + "\nOutput:", options)
        require(chosen in options)
        if chosen == "abstain":
            return None, attempt
        if ev.supports(chosen):
            return chosen, attempt
        # One retry, without revealing the expected answer to the model.
        options.remove(chosen)
    return None, 2


async def investigate(session, model, case_id):
    """Each case gets fresh context, at most four tool reads and five model turns."""
    if not isinstance(case_id, str) or not re.fullmatch(r"HG-[0-9]{3}", case_id):
        raise ValueError("Expected a case ID such as HG-009.")
    started = monotonic()
    detail = await read(session, "explain_handoff", case_id=case_id)
    ev = Evidence(case_id, detail)
    trace = [{"tool": "explain_handoff", "target": case_id, "result": "Compared three delivery histories."}]
    await collect(session, model, ev, trace)
    finding, attempts = await diagnose(model, ev)
    if finding:
        report = {"status": "verified", **ev.describe(finding)}
    else:
        report = {
            "status": "abstained", "finding": None, "title": "No verified diagnosis",
            "summary": "The model did not provide a conclusion supported by the checks.",
            "next_step": "Ask the owner to review the original records.",
            "limitations": ["No model recommendation was accepted."], "evidence": ev.facts(),
        }
    return {**report, "id": case_id, "as_of": ev.cutoff, "model": model.name, "route": ev.route,
            "calls": trace, "diagnosis_attempts": attempts,
            "elapsed_ms": round(1000 * (monotonic() - started))}


async def investigate_queue(session, model, route):
    reports = []
    seen = set()
    for group in (ROUTES if route == "all" else (route,)):
        require(group in ROUTES)
        queue = await read(session, "list_handoffs", decision=group)
        require(queue["decision"] == group)
        for row in queue["cases"]:
            require(row["id"] not in seen)
            seen.add(row["id"])
            report = await investigate(session, model, row["id"])
            require(report["route"] == group and report["as_of"] == queue["as_of"])
            reports.append(report)
    return reports


async def run(model, *, case_id=None, route=None):
    """Use one server session for a batch, with independent model requests per case."""
    # Close the SDK task group before surfacing an expected model or evidence error.
    try:
        async with client() as session:
            try:
                if case_id is not None:
                    return [await investigate(session, model, case_id)]
                return await investigate_queue(session, model, route)
            except (ModelError, ValueError) as exc:
                problem = exc
    except ImportError:
        raise
    except Exception:
        raise ModelError("MCP session failed. Check the SDK and local server.") from None
    raise problem


def live_report(case_id, port=8941):
    """Entry point for the optional dashboard. No recorded fallback on failure."""
    return asyncio.run(run(LocalModel(port), case_id=case_id))[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("case_id", nargs="?", help="Example: HG-009")
    mode.add_argument("--queue", choices=(*ROUTES, "all"))
    parser.add_argument("--model-port", type=int, default=8941)
    parser.add_argument("--record", action="store_true", help="Refresh the bundled evidence for all cases")
    args = parser.parse_args()
    if args.record and args.queue != "all":
        parser.error("Use --queue all when refreshing the recordings.")
    try:
        reports = asyncio.run(run(LocalModel(args.model_port), case_id=args.case_id, route=args.queue))
    except ImportError:
        parser.error("Install requirements-mcp.txt first.")
    except (ModelError, ValueError) as exc:
        parser.error(str(exc))
    if args.record:
        path = ROOT / "docs" / "agent-runs.json"
        payload = {r["id"]: r for r in reports}
        path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(reports[0] if args.case_id else reports, indent=2))
    return 0 if all(r["status"] == "verified" for r in reports) else 2


if __name__ == "__main__":
    raise SystemExit(main())
