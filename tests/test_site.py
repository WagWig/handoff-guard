import json
import unittest
from contextlib import closing, redirect_stderr
from http.client import HTTPConnection
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch

from guard.__main__ import main, read_queue
from guard.engine import Engine, NOW, RECONCILE
from guard.evaluation import benchmark, evaluate
from guard.site import ROOT, DemoServer, Handler, render, snapshot


def dataset(page):
    marker = '<script id="dataset" type="application/json">'
    return json.loads(page.split(marker, 1)[1].split("</script>", 1)[0])


class ExportTests(unittest.TestCase):
    def test_offline_demo_is_current(self):
        exported = (ROOT / "demo.html").read_text(encoding="utf-8")
        self.assertEqual(exported, render(), "Regenerate demo.html with python -m guard --export")

    def test_portable_snapshot_contains_only_independent_approved_results(self):
        data = snapshot()
        self.assertEqual(data["now"], NOW)
        self.assertEqual(data["sql"], RECONCILE)
        self.assertEqual(data["evaluation"], benchmark())
        eligible = {row["id"]: row["version"] for row in data["cases"] if row["repairable"]}
        self.assertEqual(len(eligible), 4)
        self.assertEqual(set(data["repairs"]), set(eligible))
        for case_id, version in eligible.items():
            with self.subTest(case_id=case_id), closing(Engine()) as engine:
                self.assertEqual(data["repairs"][case_id], engine.review(case_id, version))
        self.assertEqual(dataset(render()), data)

    def test_live_render_does_not_preapprove_repairs(self):
        with patch.object(Engine, "review", side_effect=AssertionError("Unexpected replay")):
            data = dataset(render(live=True))
        self.assertTrue(any(case["repairable"] for case in data["cases"]))

    def test_empty_queue_keeps_named_benchmark_results(self):
        data = dataset(render(live=True, data={"deals": [], "deliveries": []}))
        self.assertEqual(data["cases"], [])
        self.assertNotIn("crm", data)
        self.assertEqual(data["evaluation"]["total"], 12)
        self.assertEqual(data["evaluation"]["results"][0]["name"], "Cedar Labs")

    def test_dashboard_labels_frozen_and_fresh_crm_runs_separately(self):
        bundled = dataset(render())["crm"]
        self.assertFalse(bundled["fresh"])
        self.assertEqual([row["observed"] for row in bundled["reads"]],
                         ["lead", "opportunity", "converted", "won"])
        fresh = dataset(render(live=True, crm_reads=bundled["reads"]))["crm"]
        self.assertTrue(fresh["fresh"])
        self.assertEqual(fresh["reads"], bundled["reads"])


class QueueInputTests(unittest.TestCase):
    def test_custom_queue_cannot_overwrite_offline_export(self):
        with patch("sys.argv", ["guard", "--data", "custom.json", "--export"]), \
                patch("guard.__main__.export") as export, redirect_stderr(StringIO()):
            with self.assertRaises(SystemExit) as err:
                main()
        self.assertEqual(err.exception.code, 2)
        export.assert_not_called()

    def test_invalid_queue_fields_are_rejected(self):
        data = read_queue(ROOT / "guard" / "fixtures.json")
        with TemporaryDirectory() as temp:
            path = Path(temp) / "in.json"
            for table, key, value in (
                ("deals", "amount", "47000"),
                ("deals", "version", True),
                ("deals", "updated", "2026-01-01"),
                ("deliveries", "version", 2**53),
                ("deliveries", "target", None),
            ):
                with self.subTest(table=table, key=key):
                    with patch.dict(data[table][0], {key: value}):
                        path.write_text(json.dumps(data), encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, rf"{table}\[0\]\.{key}"):
                        read_queue(path)


class SiteTests(unittest.TestCase):
    def start_server(self, data=None):
        quiet = patch.object(Handler, "log_message", return_value=None)
        quiet.start()
        self.addCleanup(quiet.stop)
        self.server = DemoServer(0, data=data)
        self.addCleanup(self.server.server_close)
        thread = Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)

    def request(self, path, body=None, status=200, mime="application/json", origin=None):
        headers = {"Content-Type": mime, "Origin": origin or self.server.origin}
        if body is not None and not isinstance(body, bytes):
            body = json.dumps(body).encode()
        with closing(HTTPConnection(*self.server.server_address, timeout=3)) as conn:
            conn.request("GET" if body is None else "POST", path, body, headers)
            response = conn.getresponse()
            raw = response.read().decode("utf-8")
            self.assertEqual(response.status, status, raw[:200])
            if response.headers.get_content_type() == "text/html":
                return raw
            data = json.loads(raw)
            if status >= 400:
                self.assertTrue(data["error"])
            return data

    def test_live_page_uses_api_instead_of_precomputed_repairs(self):
        self.start_server()
        initial = dataset(self.request("/"))
        self.assertNotIn("repairs", initial)
        self.assertEqual(initial["cases"], self.request("/api/cases"))

    def test_unlabeled_sale_stays_in_queue_and_out_of_benchmark(self):
        data = read_queue(ROOT / "guard" / "fixtures.json")
        data["deals"].append(dict(data["deals"][0], id="HG-013", name="New sale"))
        data["deals"][0]["name"] = "Literal /*APP*/ and </script>"
        self.start_server(data)
        page = dataset(self.request("/"))
        queue = self.request("/api/cases")
        self.assertEqual(page["cases"], queue)
        self.assertEqual(len(queue), 13)
        self.assertEqual(queue[0]["name"], data["deals"][0]["name"])
        self.assertEqual(page["evaluation"], benchmark())
        self.assertEqual(page["evaluation"]["total"], 12)
        self.assertEqual(page["evaluation"]["results"][0]["name"], "Cedar Labs")
        with self.assertRaisesRegex(ValueError, "HG-013"):
            evaluate(queue)
        action = {"id": "HG-013", "version": queue[-1]["version"]}
        self.assertEqual(self.request("/api/review", action)[-1]["decision"], "clear")
        self.assertEqual(self.request("/api/reset", {}), queue)

    def test_review_retry_and_reset(self):
        self.start_server()
        initial = self.request("/api/cases")
        action = {"id": "HG-001", "version": 8}
        changed = self.request("/api/review", action)
        self.assertEqual(changed[0], snapshot()["repairs"]["HG-001"])
        self.assertEqual(changed[1:], initial[1:])
        self.assertEqual(self.request("/api/review", action), changed)
        self.assertEqual(self.request("/api/cases"), changed)
        self.assertEqual(self.request("/api/reset", {}), initial)
        self.assertEqual(self.request("/api/cases"), initial)

    def test_invalid_reviews_do_not_change_state(self):
        self.start_server()
        initial = self.request("/api/cases")
        for status, body in (
            (409, {"id": "HG-001", "version": 7}),
            (409, {"id": "HG-005", "version": 4}),
            (404, {"id": "HG-999", "version": 1}),
            (400, {"id": "HG-001"}),
            (400, {"id": 1, "version": 8}),
            (400, {"id": "HG-001", "version": 8, "extra": True}),
            (400, b"[]"),
            (400, b"{"),
        ):
            with self.subTest(body=body):
                self.request("/api/review", body, status)
        self.assertEqual(self.request("/api/cases"), initial)

    def test_only_expected_json_routes_accept_local_changes(self):
        self.start_server()
        action = {"id": "HG-001", "version": 8}
        self.request("/api/review", action, 415, mime="text/plain")
        self.request("/api/review", action, 403, origin="https://example.test")
        self.request("/unavailable", status=404)
        self.request("/unavailable", {}, 404)
        self.assertEqual(self.request("/api/cases")[0]["decision"], "repair")
