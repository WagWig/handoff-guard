"""Export a portable replay, or run a local, in-memory review desk."""

from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from threading import Lock

from evaluation.destinations import audit
from evaluation.holdout.inputs import load
from evaluation.holdout.score import RECORDING, score

from .context import review as note_review
from .engine import Engine, RECONCILE
from .evidence import require
from .evaluation import benchmark
from .records import read_snapshot, replay_reads
from .verification import CASE_ID, tryton_history

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"


def recorded_reports(crm_history):
    """Keep the original model choices and rebuild the evidence display offline."""
    reports = load(ROOT / "docs" / "agent-runs.json")
    records = read_snapshot()
    # A saved investigation only applies to the opportunity it inspected.
    stages = [row["observed"] for row in crm_history]
    if (not stages or stages[-1] != "won"
            or stages != [row["observed"] for row in records[2][CASE_ID]]):
        reports.pop(CASE_ID, None)
    for key, report in reports.items():
        if report["status"] != "verified":
            continue
        targets = [c["target"] for c in report["calls"][1:]]
        ev = replay_reads(records, key, targets)
        require((key, ev.cutoff, ev.route) == (report["id"], report["as_of"], report["route"]))
        report.update(ev.describe(report["finding"]))
    return reports


def snapshot(data=None, *, live=False, crm_reads=None, agent=False):
    """Only the offline demo needs precomputed replays."""
    with closing(Engine(data)) as engine:
        before = engine.cases()
        holdout = score(load(RECORDING))
        payload = {
            "now": engine.now,
            "cases": before,
            "evaluation": benchmark(),
            "agentEvaluation": holdout,
            "destinationAudit": audit(holdout["results"]),
            "sql": RECONCILE,
        }
        if data is None:
            payload["context"] = note_review()
            if live and agent and crm_reads is not None:
                raise ValueError("The local MCP server reads only the recorded Tryton scenario.")
            history = tryton_history(crm_reads if crm_reads is not None else load(ROOT / "docs" / "tryton-run.json"))
            payload["agent"] = {
                "enabled": bool(live and agent),
                "reports": {} if live and agent else recorded_reports(history),
            }
            if history:
                payload["crm"] = {"fresh": crm_reads is not None, "reads": history}
        if not live:
            payload["repairs"] = {c["id"]: engine.review(c["id"], c["version"])
                                  for c in before if c["repairable"]}
        return payload


def render(live=False, *, data=None, crm_reads=None, agent=False):
    payload = snapshot(data, live=live, crm_reads=crm_reads, agent=agent)
    encoded = json.dumps(payload, separators=(",", ":")).replace("<", r"\u003c")
    return (WEB.joinpath("index.html").read_text(encoding="utf-8")
            .replace("/*STYLES*/", WEB.joinpath("style.css").read_text(encoding="utf-8"))
            .replace("/*APP*/", WEB.joinpath("app.js").read_text(encoding="utf-8"))
            .replace("/*DATA*/", encoded))


def export():
    (ROOT / "demo.html").write_text(render(), encoding="utf-8", newline="\n")


class Handler(BaseHTTPRequestHandler):
    """Serve only the app and its known API routes, never the repository."""

    def reply(self, code, body, mime="application/json"):
        if mime == "application/json":
            body = json.dumps(body)
        raw = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path == "/":
            return self.reply(200, self.server.page, "text/html")
        if self.path == "/api/cases":
            with self.server.lock:
                cases = self.server.engine.cases()
            return self.reply(200, cases)
        self.reply(404, {"error": "Unknown route."})

    def do_POST(self):
        # Consume bounded input before replying, including rejected submissions.
        # Closing a socket with unread data can reset the connection on Windows.
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 1024:
                raise ValueError
            self.connection.settimeout(5)
            raw = self.rfile.read(size)
        except (ValueError, TimeoutError):
            return self.reply(400, {"error": "Invalid request body."})
        origin = self.headers.get("Origin")
        if origin and origin != self.server.origin:
            return self.reply(403, {"error": "Local origin required."})
        if self.headers.get_content_type() != "application/json":
            return self.reply(415, {"error": "Send JSON."})
        try:
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ValueError
        except ValueError:
            return self.reply(400, {"error": "Invalid JSON object."})
        if self.path == "/api/investigate" and self.server.agent_port is not None:
            code, body = self.investigate(data)
            return self.reply(code, body)
        with self.server.lock:
            code, body = self.apply_action(data)
        self.reply(code, body)

    def investigate(self, data):
        from .agent import live_report
        from .local_model import ModelError

        if (set(data) != {"id", "version"} or not isinstance(data["id"], str)
                or type(data["version"]) is not int):
            return 400, {"error": "Expected a case ID and integer sale version."}
        case_id = data["id"]
        conflict = 409, {"error": "The handoff changed. Refresh the queue to inspect its history."}
        with self.server.lock:
            expected = self.server.original.get(case_id)
            if not expected:
                return 404, {"error": "Unknown case."}
            if data["version"] != expected["version"] or not self.server.unchanged(expected):
                return conflict
        if not self.server.inference.acquire(blocking=False):
            return 429, {"error": "An investigation is already running. Try again shortly."}
        try:
            # Never hold the queue lock across model or MCP calls.
            report = live_report(case_id, self.server.agent_port)
        except ModelError as error:
            return 503, {"error": str(error)}
        except Exception:
            return 503, {"error": "Could not verify the MCP records. Check the local agent setup."}
        finally:
            self.server.inference.release()
        with self.server.lock:
            if (not self.server.unchanged(expected) or report["id"] != case_id
                    or report["as_of"] != self.server.engine.now
                    or report["route"] != expected["decision"]):
                return conflict
        return 200, report

    def apply_action(self, data):
        if self.path == "/api/reset" and not data:
            self.server.engine.close()
            self.server.engine = Engine(self.server.initial_data)
        elif self.path == "/api/review":
            if set(data) != {"id", "version"} or not isinstance(data["id"], str):
                return 400, {"error": "Expected id and version."}
            try:
                self.server.engine.review(data["id"], data["version"])
            except KeyError:
                return 404, {"error": "Unknown case."}
            except ValueError as err:
                return 409, {"error": str(err)}
        else:
            return 404, {"error": "Unknown route."}
        return 200, self.server.engine.cases()


class DemoServer(ThreadingHTTPServer):
    """Serialize state changes without blocking on a browser's idle sockets."""

    def __init__(self, port, *, data=None, crm_reads=None, agent_port=None):
        if agent_port is not None and data is not None:
            raise ValueError("The MCP agent only covers the bundled handoffs.")
        self.agent_port = agent_port
        self.inference = Lock()
        self.page = render(live=True, data=data, crm_reads=crm_reads, agent=agent_port is not None)
        super().__init__(("127.0.0.1", port), Handler)
        self.origin = f"http://127.0.0.1:{self.server_port}"
        self.lock = Lock()
        self.initial_data = data
        self.engine = Engine(data)
        self.original = {row["id"]: row for row in self.engine.cases()} if agent_port is not None else {}

    def unchanged(self, expected):
        return any(row == expected for row in self.engine.cases())

    def server_close(self):
        with self.lock:
            self.engine.close()
        super().server_close()
