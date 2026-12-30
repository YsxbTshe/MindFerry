"""Cancellation, real transport shutdown and quota isolation for the routing preview."""

import json
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import app
import muse_web
import router
import trials
from test_categories import config

TEST = "对比运放的虚短与虚断。"
REPLY = '{"type":"study","level":2}'


class PreviewTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.b = app.Bridge(self.root / "settings.bin")
        c = config()
        c["judge"] = "j"
        c["routes"]["study"] = ["a", "b", "c"]
        self.b._save(c)
        self.s = self.b.state()
        self.gate = self.b._ledger.gate
        self.manager = self.b._trials
        self.addCleanup(self.manager.close)

    def start(self, q=TEST):
        reply = self.b.start_preview(self.s, q)
        self.assertIn("ticket", reply)
        return reply["ticket"], self.manager.active

    def finish(self, ticket, trial):
        self.assertTrue(trial.done.wait(3))
        return self.b.preview_status(ticket)

    def protected(self):
        reply = self.b.quota(
            "save",
            {
                "on": True,
                "official": False,
                "keep": 20,
                "minutes": 30,
                "cap": 10,
                "scope": "*",
            },
        )
        self.assertNotIn("error", reply)

    def await_condition(self, fn, seconds=2):
        end = time.monotonic() + seconds
        while not fn() and time.monotonic() < end:
            time.sleep(0.01)
        self.assertTrue(fn())

    def test_classifier_runs_once_no_chat(self):
        with patch.object(router, "_ask", return_value=(REPLY, 5)) as fn:
            ticket, trial = self.start()
            r = self.finish(ticket, trial)
        self.assertEqual(r["state"], "done")
        self.assertEqual(r["result"]["id"], "b")
        self.assertIsNone(self.manager.active)
        fn.assert_called_once()
        self.assertFalse(self.b._pending)
        self.assertEqual(self.b.history("list"), [])
        self.assertEqual(self.b._ledger.totals()["j"]["试分"]["calls"], 1)

    def test_validation_before_request(self):
        with patch.object(router, "_ask") as fn:
            ticket, trial = self.start(" ")
            self.assertIn("error", self.finish(ticket, trial)["result"])
            fn.assert_not_called()

    def test_slow_prior_result_cannot_overwrite_retry(self):
        first = threading.Event()
        release = threading.Event()

        def delayed(*args, **kwargs):
            first.set()
            release.wait(4)
            return '{"type":"code","level":3}', 3

        with patch.object(router, "_ask", side_effect=delayed):
            a, old = self.start()
            self.assertTrue(first.wait(2))
            self.assertEqual(self.b.preview_status(a)["state"], "running")
            self.assertEqual(self.b.cancel_preview(a)["state"], "cancelled")
        with patch.object(router, "_ask", return_value=(REPLY, 5)):
            b, new = self.start()
            self.assertNotEqual(a, b)
            self.b.cancel_preview(a)
            release.set()
            self.assertTrue(old.done.wait(2))
            self.assertIsNone(old.result)
            self.assertEqual(self.finish(b, new)["result"]["id"], "b")

    def test_cancel_during_protected_queue_never_submits_later(self):
        self.protected()
        with patch.object(router, "_ask") as fn:
            with self.gate.serial:
                ticket, trial = self.start()
                self.await_condition(lambda: "前一项" in trial.phase)
                self.b.cancel_preview(ticket)
                self.assertTrue(trial.done.wait(0.8))
            fn.assert_not_called()
        self.assertEqual(self.b._ledger.totals(), {})

    def test_does_not_cancel_another_conversations_quota_wait(self):
        self.protected()
        self.gate.settings.update(start=time.time(), spent=11)
        done = threading.Event()

        def other_chat():
            self.gate.task.id = "chat"
            try:
                self.gate.run("a", "chat", lambda: ("ok", 2), len)
            except trials.Cancelled:
                done.set()

        t = threading.Thread(target=other_chat, daemon=True)
        t.start()
        try:
            self.await_condition(lambda: self.b.quota("waiting", "chat").get("until"))
            ticket, trial = self.start()
            self.assertFalse(self.b.preview_status(ticket)["waiting"])
            self.b.cancel_preview(ticket)
            self.assertTrue(trial.done.wait(1))
            self.assertFalse(done.is_set())
            self.assertEqual(self.b.quota("waiting")["owner"], "chat")
        finally:
            self.b.quota("cancel", "chat")
            t.join(1)
        self.assertTrue(done.is_set())

    def test_own_quota_wait_cancellable_and_not_provider_timeout(self):
        self.protected()
        self.gate.settings.update(start=time.time(), spent=11)
        self.manager.timeout = 0.2
        with patch.object(router, "_ask") as fn:
            ticket, trial = self.start()
            self.await_condition(lambda: self.b.quota("waiting", ticket).get("until"))
            time.sleep(0.35)
            self.assertTrue(self.b.preview_status(ticket)["waiting"]["until"])
            self.assertEqual(self.b.cancel_preview(ticket)["state"], "cancelled")
            self.assertTrue(trial.done.wait(1))
            self.assertFalse(self.b.quota("waiting"))
            fn.assert_not_called()
        self.assertFalse(self.gate.serial.locked())

    def test_cancel_wait_for_muse_never_opens_browser(self):
        with muse_web.LOCK, patch.object(muse_web, "Page") as page:
            ticket = self.manager.start(lambda: muse_web.answer("无隐私试题"))["ticket"]
            trial = self.manager.active
            self.await_condition(lambda: "上一条 Muse" in trial.phase)
            self.b.cancel_preview(ticket)
            self.assertTrue(trial.done.wait(1))
            page.assert_not_called()

    def test_cancel_during_muse_loading_releases_page_lock(self):
        opened = threading.Event()
        with (
            patch.object(muse_web, "open_chat", side_effect=lambda: opened.set()),
            patch.object(muse_web.Page, "__init__", return_value=None),
            patch.object(muse_web.Page, "current_page", return_value=None),
        ):
            ticket = self.manager.start(lambda: muse_web.answer("普通测试"))["ticket"]
            trial = self.manager.active
            self.assertTrue(opened.wait(2))
            self.b.cancel_preview(ticket)
            self.assertTrue(trial.done.wait(1))
            self.assertFalse(muse_web.LOCK.locked())

    def run_server(self, body_started=False):
        connected = threading.Event()
        disconnected = threading.Event()
        calls = []

        class Stall(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(handler):
                handler.rfile.read(int(handler.headers["Content-Length"]))
                calls.append(handler.path)
                if len(calls) == 1:
                    if body_started:
                        handler.send_response(200)
                        handler.send_header("Content-Length", "2048")
                        handler.end_headers()
                        handler.wfile.write(b'{"choices":')
                        handler.wfile.flush()
                    connected.set()
                    handler.connection.settimeout(4)
                    try:
                        if not handler.connection.recv(1):
                            disconnected.set()
                    except (ConnectionResetError, ConnectionAbortedError):
                        disconnected.set()
                    except TimeoutError:
                        pass
                    return
                answer = json.dumps(
                    {"choices": [{"message": {"content": REPLY}}]}
                ).encode()
                handler.send_response(200)
                handler.send_header("Content-Length", str(len(answer)))
                handler.end_headers()
                handler.wfile.write(answer)

        server = ThreadingHTTPServer(("127.0.0.1", 0), Stall)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True).start()
        self.b._c["models"]["j"]["url"] = f"http://127.0.0.1:{server.server_port}/v1"
        return connected, disconnected, calls

    def stalled(self, body=False):
        sent, closed, calls = self.run_server(body)
        self.protected()
        ticket, trial = self.start()
        self.assertTrue(sent.wait(2))
        if body:
            time.sleep(0.1)
        status = self.b.cancel_preview(ticket)
        self.assertEqual(status["state"], "cancelled")
        self.assertTrue(status["sent"])
        self.assertTrue(closed.wait(1), "provider did not observe a disconnect")
        self.assertTrue(trial.done.wait(1))
        self.assertFalse(self.gate.serial.locked())
        self.assertNotIn("j", self.b._ledger.totals())
        b, new = self.start()
        self.assertEqual(self.finish(b, new)["result"]["id"], "b")
        self.assertEqual(len(calls), 2)

    def test_cancel_before_http_headers_and_immediate_retry(self):
        self.stalled()

    def test_cancel_during_http_body_and_immediate_retry(self):
        self.stalled(True)

    def test_timeout_actually_closes_connection(self):
        sent, closed, calls = self.run_server()
        self.manager.timeout = 0.45
        ticket, trial = self.start()
        self.assertTrue(sent.wait(1))
        self.assertTrue(closed.wait(1.5))
        self.assertEqual(self.finish(ticket, trial)["state"], "timeout")
        self.assertEqual(len(calls), 1)

    def test_shutdown_stops_active_preview(self):
        sent, closed, _ = self.run_server()
        _, trial = self.start()
        self.assertTrue(sent.wait(2))
        self.manager.close()
        self.assertTrue(closed.wait(1))
        self.assertTrue(trial.done.wait(1))

    def test_cli_scoped_termination_and_standard_io(self):
        marker = self.root / "ready"

        def call(program):
            return trials.run_client(
                [sys.executable, "-c", program],
                input=b"sample",
                cwd=self.root,
                timeout=6,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )

        code = "import sys,time,pathlib; pathlib.Path('ready').write_bytes(sys.stdin.buffer.read());time.sleep(5)"
        ticket = self.manager.start(lambda: call(code))["ticket"]
        trial = self.manager.active
        self.await_condition(
            lambda: marker.is_file() and marker.read_bytes() == b"sample"
        )
        self.b.cancel_preview(ticket)
        self.assertTrue(trial.done.wait(1))
        self.assertIsNone(trial.result)
        code2 = "import sys;print(sys.stdin.read())"
        ticket = self.manager.start(lambda: call(code2).stdout.strip())["ticket"]
        self.assertEqual(self.finish(ticket, self.manager.active)["result"], b"sample")
