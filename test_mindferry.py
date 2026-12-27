"""Offline tests. No credentials, installed models or network required."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app
import router as r


class Routing(unittest.TestCase):
    def setUp(self):
        self.c = r.initial()

    def test_clean_install(self):
        self.assertFalse(self.c["judge"] or self.c["default"] or self.c["addon"])
        self.assertNotIn("local", self.c["models"])
        with self.assertRaises(ValueError):
            r.route(self.c, "hello")

    def test_matrix(self):
        self.c.update(judge="deepseek", default="other")
        for cat in r.NAMES:
            self.c["routes"][cat] = ["doubao", "claude", "codex"]
            for level, expected in enumerate(self.c["routes"][cat], 1):
                raw = json.dumps(dict(type=cat, level=level, reason="test"))
                with patch.object(r, "ask", return_value=(raw, 1)) as call:
                    d = r.route(self.c, "test")
                    self.assertEqual(
                        (d["id"], d["cat"], d["level"]), (expected, cat, level)
                    )
                    call.assert_called_once()

    def test_manual_and_keywords_skip_judge(self):
        self.c.update(
            judge="deepseek", extras=[{"words": "翻译，润色", "id": "doubao"}]
        )
        with patch.object(r, "ask") as call:
            self.assertEqual(r.route(self.c, "润色", "codex")["id"], "codex")
            self.assertEqual(r.route(self.c, "润色")["id"], "doubao")
            call.assert_not_called()

    def test_untrusted_classifier(self):
        self.c.update(default="doubao", judge="deepseek")
        for raw in [
            '{"type":"override","level":3}',
            '{"type":"code","level":0}',
            "[]",
            "bad",
        ]:
            with patch.object(r, "ask", return_value=(raw, 1)):
                d = r.route(self.c, "Python 代码")
                self.assertTrue(d["failed"])
                self.assertEqual(d["id"], "doubao")

    def test_rules(self):
        self.c.update(default="doubao")
        self.c["routes"]["paper"] = ["codex"] * 3
        for q, cat in [
            ("晚饭吃什么", "daily"),
            ("论文摘要", "paper"),
            ("写个 Python 脚本", "code"),
            ("集合是什么", "other"),
        ]:
            d = r.route(self.c, q)
            self.assertEqual(d["cat"], cat)
            self.assertEqual(d["id"], "codex" if cat == "paper" else "doubao")

    def test_endpoint(self):
        for url in [
            "http://example.com",
            "https://bad@example.com",
            "https://api.example.com/v1?key=s",
            "https://api.example.com/chat/completions",
        ]:
            with self.assertRaises(ValueError):
                r.validate(url)

    def test_clients(self):
        for id, path, res in [
            (
                "doubao",
                "/chat/completions",
                {"choices": [{"message": {"content": "ok"}}]},
            ),
            ("anthropic", "/messages", {"content": [{"type": "text", "text": "ok"}]}),
            (
                "openai",
                "/responses",
                {"output": [{"type": "message", "content": [{"text": "ok"}]}]},
            ),
        ]:
            m = self.c["models"][id]
            m.update(model="test", key="test-key")
            with patch.object(r, "request", return_value=res) as req:
                a, _ = r.ask(m, [dict(role="user", content="Hi")])
                self.assertEqual(a, "ok")
                self.assertTrue(req.call_args.args[0].endswith(path))
                self.assertNotIn("test-key", str(req.call_args.args[2]))

    def test_ollama(self):
        m = {
            "kind": "ollama",
            "name": "test",
            "key": "",
            "model": "test",
            "url": "http://localhost:11434",
        }
        with patch.object(
            r, "request", return_value={"message": {"content": "ok"}}
        ) as req:
            self.assertEqual(r.ask(m, [])[0], "ok")
            self.assertTrue(req.call_args.args[0].endswith("/api/chat"))


class Desktop(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "test.bin"
        self.b = app.Bridge(self.path)

    def test_addon(self):
        self.assertIn("local", self.b.addon(True)["models"])
        self.assertFalse(self.b.state()["default"])
        self.assertNotIn("local", self.b.addon(False)["models"])

    def test_dpapi(self):
        data = dict(
            name="Test",
            kind="chat",
            url="https://example.org/v1",
            model="test",
            key="dummy-local-only",
        )
        self.b.setmodel("doubao", data)
        self.assertNotIn(data["key"].encode(), self.path.read_bytes())
        self.assertNotIn(data["key"], str(self.b.state()))
        self.assertEqual(app.load(self.path)["models"]["doubao"]["key"], data["key"])
        data.update(key="", url="https://another.example.org")
        self.assertIn("error", self.b.setmodel("doubao", data))

    def test_skill_and_isolation(self):
        self.b._skills = {"s": dict(name="sample", text="private instruction", size=19)}
        self.b._file = ("test.py", "private content")
        self.b._c.update(judge="deepseek", default="codex")
        with patch.object(
            r, "ask", side_effect=[('{"type":"code","level":2}', 1), ("ok", 2)]
        ) as call:
            d = self.b.prepare("hello", "", ["s"], True, "")
            p = self.b.answer(
                d["token"], [dict(id="doubao", q="other history", a="a", ok=True)], ""
            )
            self.assertEqual(p["a"], "ok")
            self.assertEqual(p["turns"], 0)
            a, b = [str(x.args[1]) for x in call.call_args_list]
            self.assertNotIn("private", a)
            self.assertNotIn("other history", b)
            for v in ["$sample", "private content", "private instruction"]:
                self.assertIn(v, b)
            self.assertIn("error", self.b.answer(d["token"], [], ""))
            self.assertEqual(call.call_count, 2)

    def test_answer_no_retry(self):
        with patch.object(r, "ask", side_effect=ValueError("failed")) as call:
            d = self.b.prepare("hello", "codex", [], False, "")
            self.assertIn("error", self.b.answer(d["token"], [], ""))
            call.assert_called_once()

    def test_no_html(self):
        self.assertNotIn("<script>", app.MD.render("<script>alert(1)</script>"))
        self.assertNotIn("<img", app.MD.render("![x](https://example.org/)"))


if __name__ == "__main__":
    unittest.main()
