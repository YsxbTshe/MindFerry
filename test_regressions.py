"""Regression tests with temporary documents, simulated adapters and loopback HTTP."""

import json
import subprocess
import tempfile
import threading
import unittest
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import Mock, patch
from zipfile import ZipFile

from pypdf import PdfWriter

import app
import router


class StateTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "settings.bin"
        self.b = app.Bridge(self.path)
        self.data = dict(
            name="demo",
            kind="chat",
            url="http://127.0.0.1:3232/v1",
            key="",
            model="model-1",
        )
        self.b.setmodel("doubao", self.data)
        self.b._c.update(default="doubao", judge="", confirm=False)
        self.ask = patch.object(router, "ask", return_value=("ok", 1))
        self.call = self.ask.start()
        self.addCleanup(self.ask.stop)

    def prepare(self, q="hello"):
        return self.b.prepare(q, "", [], False, "")

    def test_cancel_does_not_dispatch(self):
        token = self.prepare()["token"]
        self.assertTrue(self.b.discard(token))
        self.assertFalse(self.b.discard(token))
        self.assertIn("error", self.b.answer(token, [], ""))
        self.call.assert_not_called()

    def test_config_change_cancels_stale_confirmation(self):
        token = self.prepare()["token"]
        self.b.setmodel("doubao", dict(self.data, model="model-2"))
        self.assertIn("error", self.b.answer(token, [], ""))
        self.call.assert_not_called()

    def test_one_turn_one_send(self):
        token = self.prepare()["token"]
        self.assertEqual(self.b.answer(token, [], "")["a"], "ok")
        self.assertIn("error", self.b.answer(token, [], ""))
        self.call.assert_called_once()

    def history(self):
        a = self.b.answer(self.prepare()["token"], [], "")
        return dict(
            id="doubao", q="H" * 3500, a="A" * 6000, ok=True, connection=a["connection"]
        )

    def test_same_connection_only(self):
        for change in (
            dict(model="v2"),
            dict(key="new-key"),
            dict(url="http://127.0.0.1:4321"),
        ):
            with self.subTest(change=change):
                self.assertNotIn(
                    "error", self.b.setmodel("doubao", dict(self.data, clear=True))
                )
                h = self.history()
                self.assertNotIn(
                    "error", self.b.setmodel("doubao", {**self.data, **change})
                )
                a = self.b.answer(self.prepare()["token"], [h], "")
                self.assertEqual(a["turns"], 0)
                self.assertNotIn("HHH", str(self.call.call_args))

    def test_turn_limits_and_truncation(self):
        h = self.history()
        for n in [4, 2, 1, 0]:
            self.b._c["context"] = n
            a = self.b.answer(self.prepare()["token"], [h] * 5, "")
            self.assertEqual(a["turns"], n)
            sent = self.call.call_args.args[1]
            if n:
                self.assertEqual([len(m["content"]) for m in sent[:2]], [3000, 5000])

    def test_independent_task_boundary(self):
        h = self.history()
        self.assertEqual(
            self.b.answer(self.prepare()["token"], [h, dict(h, isolated=True)], "")[
                "turns"
            ],
            1,
        )
        self.assertEqual(
            self.b.answer(self.prepare()["token"], [h, dict(h, ok=False)], "")["turns"],
            0,
        )

    def test_skill_label_uses_final_choice(self):
        self.b._skills = {"x": dict(name="polish", text="EDIT", size=4)}
        for src, dest, uses_name in [
            ("doubao", "codex", True),
            ("codex", "doubao", False),
        ]:
            d = self.b.prepare("Q", src, ["x"], False, "")
            self.b.answer(d["token"], [], dest)
            prompt = self.call.call_args.args[1][-1]["content"]
            self.assertIn("EDIT", prompt)
            self.assertEqual("$polish" in prompt, uses_name)

    def test_keyword_match_on_attachment(self):
        self.b._file = ("example.ipynb", "print(2)")
        self.b._c.update(judge="deepseek", extras=[{"words": ".IPYNB", "id": "doubao"}])
        d = self.b.prepare("Q", "", [], True, "")
        self.assertEqual(d["id"], "doubao")
        self.call.assert_not_called()

    def test_judge_receives_only_preview(self):
        self.b._c["judge"] = "deepseek"
        self.call.return_value = ('{"type":"other","level":1}', 1)
        self.prepare("x" * 1600 + "hidden_tail")
        self.assertNotIn("hidden_tail", self.call.call_args.args[1][0]["content"])

    def test_model_in_use_cannot_be_removed(self):
        saved = self.b.setmodel("", dict(self.data, name="copy"))
        self.b._c["routes"]["daily"][1] = saved["id"]
        self.assertIn("error", self.b.remove(saved["id"]))

    def test_extension_blocked_if_in_use(self):
        self.b.addon(True)
        self.b._c["judge"] = "coder"
        self.assertIn("error", self.b.addon(False))
        self.assertIn("local", self.b.state()["models"])

    def test_corrupt_state_retained(self):
        self.path.write_bytes(b"bad-data")
        with self.assertRaises(Exception):
            app.Bridge(self.path)
        self.assertEqual(self.path.read_bytes(), b"bad-data")

    def test_no_silent_key_reuse(self):
        self.b.setmodel("doubao", dict(self.data, key="fake"))
        self.assertIn(
            "error", self.b.setmodel("doubao", dict(self.data, kind="responses"))
        )
        result = self.b.setmodel("doubao", dict(self.data, clear=True))
        self.assertFalse(result["config"]["models"]["doubao"]["hasKey"])


class Attachments(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.p = Path(t.name)

    def test_text_encodings(self):
        p = self.p / "示例.cpp"
        for encoding in ("utf-8-sig", "gb18030"):
            p.write_text("示例代码", encoding=encoding)
            self.assertEqual(app.filetext(p), "示例代码")

    def test_docx(self):
        p = self.p / "课程论文.docx"
        with ZipFile(p, "w") as z:
            z.writestr(
                "word/document.xml",
                '<w:document xmlns:w="urn:w"><w:p><w:r><w:t>标题</w:t></w:r></w:p><w:p><w:t>原文</w:t></w:p></w:document>'.encode(),
            )
        self.assertEqual(app.filetext(p), "标题\n原文")

    def test_binary_blank_and_length(self):
        p = self.p / "file.txt"
        for raw in (b"\x00\x01", b"  ", b"x" * 60001):
            p.write_bytes(raw)
            with self.assertRaises(ValueError):
                app.filetext(p)
        p.write_bytes(b"x" * 60000)
        self.assertEqual(len(app.filetext(p)), 60000)

    def test_maximum_file_size(self):
        p = self.p / "oversize.bin"
        with p.open("wb") as fp:
            fp.truncate(20 * 1024**2 + 1)
        with self.assertRaisesRegex(ValueError, "20 MB"):
            app.filetext(p)

    def test_scan_and_page_limit(self):
        p = self.p / "scan.pdf"
        for n, reason in [(1, "OCR"), (81, "80")]:
            writer = PdfWriter()
            for _ in range(n):
                writer.add_blank_page(20, 20)
            writer.write(p)
            with self.assertRaisesRegex(ValueError, reason):
                app.filetext(p)

    def test_skill_file(self):
        p = self.p / "SKILL.md"
        p.write_text(
            '---\nname: alpha\ndescription: "beta"\n---\nbody', encoding="utf-8-sig"
        )
        parsed = app.readskill(p)
        self.assertEqual((parsed["name"], parsed["desc"]), ("alpha", "beta"))


class Loopback(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def respond(self, code, data):
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())

    def do_GET(self):
        data = (
            {"models": [{"name": "A"}]}
            if self.path.endswith("/api/tags")
            else {"data": [{"id": "C"}, {"id": "B"}]}
        )
        self.respond(200, data)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.calls.append((self.path, self.headers, body))
        if body["model"] == "bad":
            self.respond(429, {"error": "internal message"})
        elif self.path.endswith("/responses"):
            self.respond(
                200, {"output": [{"type": "message", "content": [{"text": "ok"}]}]}
            )
        elif self.path.endswith("/messages"):
            self.respond(200, {"content": [{"type": "text", "text": "ok"}]})
        elif self.path.endswith("/api/chat"):
            self.respond(
                200,
                {"message": {"content": "ok"}, "eval_count": 4, "prompt_eval_count": 3},
            )
        else:
            self.respond(200, {"choices": [{"message": {"content": "ok"}}]})


class Protocols(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.http = ThreadingHTTPServer(("127.0.0.1", 0), Loopback)
        cls.http.calls = []
        cls.base = "http://127.0.0.1:" + str(cls.http.server_port)
        cls.thread = threading.Thread(target=cls.http.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.http.server_close()
        cls.thread.join()

    def test_all_cloud_presets_over_loopback(self):
        seen = 0
        for name, m in router.initial()["models"].items():
            if m["kind"] in router.CLI:
                continue
            with self.subTest(name=name):
                seen += 1
                router.validate(m["url"])
                prefix = urllib.parse.urlsplit(m["url"]).path
                m.update(url=self.base + prefix, key="mock", model="id")
                self.assertEqual(router.listing(m), ["B", "C"])
                self.assertEqual(
                    router.ask(m, [{"role": "user", "content": "问题"}])[0], "ok"
                )
                path, headers, body = self.http.calls[-1]
                suffix = {
                    "anthropic": "/messages",
                    "chat": "/chat/completions",
                    "responses": "/responses",
                }[m["kind"]]
                self.assertEqual(path, prefix + suffix)
                if m["kind"] == "anthropic":
                    self.assertEqual(headers["x-api-key"], "mock")
                    self.assertEqual(headers["anthropic-version"], "2023-06-01")
                else:
                    self.assertEqual(headers["Authorization"], "Bearer mock")
                if m["kind"] == "responses":
                    self.assertFalse(body["store"])
                self.assertIn("问题", str(body))
        self.assertEqual(seen, 15)

    def test_ollama_classification_schema_only_for_judge(self):
        m = dict(kind="ollama", url=self.base, key="", model="qwen3.5:test")
        self.assertEqual(router.listing(m), ["A"])
        for judge in (True, False):
            self.assertEqual(router.ask(m, [], classification=judge), ("ok", 7))
            payload = self.http.calls[-1][2]
            self.assertEqual("format" in payload, judge)
            self.assertFalse(payload["think"])

    def test_rate_limit_not_retried(self):
        size = len(self.http.calls)
        with self.assertRaisesRegex(ValueError, "429"):
            router.ask(dict(kind="chat", url=self.base, key="", model="bad"), [])
        self.assertEqual(len(self.http.calls), size + 1)

    def test_invalid_port(self):
        for port in (":0", ":", ":xyz", ":66000"):
            with self.assertRaises(ValueError):
                router.validate("http://127.0.0.1" + port)

    def test_caller_proxy_preserved(self):
        env = {"HTTPS_PROXY": "http://localhost:5678"}
        router.codex_proxy(env)
        self.assertEqual(env, {"HTTPS_PROXY": "http://localhost:5678"})

    def test_windows_proxy_scope(self):
        env = {}
        with (
            patch.object(
                router.u, "getproxies", return_value={"https": "http://127.0.0.1:3210"}
            ),
            patch.object(router.u, "proxy_bypass", return_value=False),
        ):
            router.codex_proxy(env)
        self.assertEqual(env["HTTPS_PROXY"], "http://127.0.0.1:3210")
        self.assertIn("localhost", env["NO_PROXY"])

    def test_existing_server_not_owned(self):
        with (
            patch.object(router, "managed", None),
            patch.object(router, "request", return_value={"models": []}),
            patch("worker.LocalServer") as start,
        ):
            router.ensure_local({"url": "http://127.0.0.1:11434"})
            router.shutdown()
            start.assert_not_called()

    def test_shutdown_idempotent(self):
        owned = Mock()
        with patch.object(router, "managed", owned):
            router.shutdown()
            router.shutdown()
        owned.close.assert_called_once()

    def test_classification_fences(self):
        c = router.initial()
        c.update(judge="openai", default="doubao")
        with patch.object(
            router,
            "ask",
            return_value=(
                chr(96) * 3 + 'json\n{"type":"paper","level":2}\n' + chr(96) * 3,
                0,
            ),
        ):
            d = router.route(c, "paper")
            self.assertEqual((d["cat"], d["level"], d["failed"]), ("paper", 2, False))

    def test_regular_algorithm_not_high_by_word_alone(self):
        c = router.initial()
        c.update(default="doubao")
        self.assertEqual(
            router.route(c, "写一个二分查找算法并分析时间复杂度")["level"], 2
        )

    def test_cli_args_and_io(self):
        def fake(args, **kw):
            self.assertIsInstance(kw["input"], bytes)
            self.assertIn("中文", kw["input"].decode())
            if "exec" in args:
                self.assertIn("--ephemeral", args)
                self.assertIn("read-only", args)
                Path(args[args.index("-o") + 1]).write_text("ok", encoding="utf8")
                return subprocess.CompletedProcess(args, 0, b"", b"")
            self.assertEqual(args[args.index("--tools") + 1], "")
            self.assertIn("--no-session-persistence", args)
            return subprocess.CompletedProcess(args, 0, b'{"result":"ok"}', b"")

        with (
            patch.object(router, "executable", return_value="client.exe"),
            patch.object(router.sp, "run", side_effect=fake),
        ):
            for kind in router.CLI:
                self.assertEqual(
                    router.cli(
                        dict(kind=kind, model="demo"),
                        [dict(role="user", content="中文")],
                    ),
                    ("ok", None),
                )


if __name__ == "__main__":
    unittest.main()
