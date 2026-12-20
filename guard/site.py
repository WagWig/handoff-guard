"""Export a portable replay, or run a local, in-memory review desk."""

from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from threading import Lock

from .engine import Engine, RECONCILE
from .evaluation import benchmark

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"


def snapshot(data=None, *, live=False, crm_reads=None):
    """Only the offline demo needs precomputed replays."""
    with closing(Engine(data)) as engine:
        before = engine.cases()
        payload = {
            "now": engine.now,
            "cases": before,
            "evaluation": benchmark(),
            "sql": RECONCILE,
        }
        if data is None:
            payload["crm"] = {
                "fresh": crm_reads is not None,
                "reads": crm_reads if crm_reads is not None else json.loads(
                    (ROOT / "docs" / "tryton-run.json").read_text(encoding="utf-8")),
            }
        if not live:
            payload["repairs"] = {c["id"]: engine.review(c["id"], c["version"])
                                  for c in before if c["repairable"]}
        return payload


def render(live=False, *, data=None, crm_reads=None):
    payload = snapshot(data, live=live, crm_reads=crm_reads)
    encoded = json.dumps(payload, separators=(",", ":")).replace("<", r"\u003c")
    return (WEB.joinpath("index.html").read_text(encoding="utf-8")
            .replace("/*STYLES*/", WEB.joinpath("style.css").read_text(encoding="utf-8"))
            .replace("/*APP*/", WEB.joinpath("app.js").read_text(encoding="utf-8"))
            .replace("/*DATA*/", encoded))


def export():
    (ROOT / "demo.html").write_text(render(), encoding="utf-8", newline="\n")


class Handler(BaseHTTPRequestHandler):
    """Serve only the app and its three known API routes, never the repository."""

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
        with self.server.lock:
            code, body = self.apply_action(data)
        self.reply(code, body)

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

    def __init__(self, port, *, data=None, crm_reads=None):
        self.page = render(live=True, data=data, crm_reads=crm_reads)
        super().__init__(("127.0.0.1", port), Handler)
        self.origin = f"http://127.0.0.1:{self.server_port}"
        self.lock = Lock()
        self.initial_data = data
        self.engine = Engine(data)

    def server_close(self):
        with self.lock:
            self.engine.close()
        super().server_close()
