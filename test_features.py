import base64
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app
import router


class Features(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path = Path(d.name) / "profile.bin"
        c = router.initial()
        for k in ("a", "b", "c", "d"):
            c["models"][k] = {
                "kind": "ollama",
                "model": k,
                "key": "",
                "url": "http://127.0.0.1:11434",
                "name": k,
            }
        c.update(default="a", backup="b", vision="c", reference="d", context=2)
        app.save(c, self.path)
        self.b = app.Bridge(self.path)
        self.original = router._ask
        self.call = self.enterContext(
            patch.object(router, "_ask", return_value=("回答", 92))
        )

    def question(self):
        return self.b.prepare("你好", "", [], False, "")["token"]

    def test_image_only_routes_from_readout(self):
        payload = base64.b64encode(b"\xff\xd8\xfffixture").decode()
        self.call.return_value = ("请用 Python 写出冒泡排序", 36)
        read = self.b.read_image("截图.jpg", payload)
        self.assertEqual(self.call.call_args.args[1][0]["images"], [payload])
        d = self.b.prepare("", "", [], True, "", read["text"])
        self.assertEqual(d["cat"], "code")
        self.call.return_value = ("代码", 110)
        self.b.answer(d["token"], [], "")
        message = self.call.call_args.args[1][0]
        self.assertNotIn("images", message)
        self.assertIn("冒泡排序", message["content"])
        self.assertEqual(self.b.usage()["rows"]["c"]["识图"]["actual"], 36)

    def test_no_image_to_cloud(self):
        self.b._c["models"]["c"]["url"] = "https://example.org"
        self.assertIn("error", self.b.read_image("图", "bad"))
        self.call.assert_not_called()

    def test_fallback_counts_and_preserves_prompt(self):
        self.call.side_effect = [ValueError("断网"), ("完成", None)]
        r = self.b.answer(self.question(), [], "")
        self.assertEqual((r["actual"], r["fallback"]), ("b", "a"))
        self.assertEqual(self.call.call_args.args[1][0]["content"], "你好")
        rows = self.b.usage()["rows"]
        self.assertEqual(rows["a"]["回答"]["failed"], 1)
        self.assertGreater(rows["b"]["备用"]["estimated"], 0)
        self.assertEqual(app.Bridge(self.path).usage()["rows"], rows)
        self.assertEqual(self.b.usage(True)["rows"], {})

    def test_no_retry_manual(self):
        self.call.side_effect = ValueError("断网")
        self.assertIn("error", self.b.answer(self.question(), [], "", "", [], False))
        self.assertEqual(self.call.call_count, 1)

    def test_collaboration(self):
        self.call.side_effect = [("分析", 35), ("纠错", 42), ("最终结论", 52)]
        r = self.b.answer(self.question(), [], "", "", ["c", "d"])
        self.assertEqual(
            [item.args[0]["model"] for item in self.call.call_args_list],
            ["c", "d", "a"],
        )
        self.assertIn("纠错", self.call.call_args.args[1][0]["content"])
        self.assertEqual(len(r["drafts"]), 2)
        self.assertEqual(r["a"], "最终结论")
        self.assertIn("协作", self.b.usage()["rows"]["d"])

    def test_encrypted_history_resume_and_delete(self):
        r = self.b.answer(self.question(), [], "")
        t = dict(r, q="已经保存的原问题", id="a", ok=True, name="A")
        saved = self.b.history("save", "", [dict(t)])
        key = saved["key"]
        self.assertNotIn(t["q"].encode(), self.b._ledger.path(key).read_bytes())
        self.b = app.Bridge(self.path)
        self.b.history("rename", key, "新标题")
        self.assertEqual(self.b.history("list")[0]["title"], "新标题")
        hist = self.b.history("open", key)["turns"]
        self.assertEqual(self.b.answer(self.question(), hist, "")["turns"], 1)
        self.b.history("delete", key)
        self.assertEqual(self.b.history("list"), [])
        self.assertIn("error", self.b.history("delete", "../profile"))

    def test_disabled_history(self):
        self.b.options("c", "b", "a", False)
        self.assertFalse(self.b.history("save", "", [{"q": "不记录"}]))
        self.assertEqual(self.b.history("list"), [])

    def test_manual_or_changed_answer_never_retries(self):
        self.call.side_effect = ValueError("断网")
        manual = self.b.prepare("你好", "a", [], False, "")
        self.assertIn("error", self.b.answer(manual["token"], [], ""))
        self.assertIn("error", self.b.answer(self.question(), [], "c"))
        self.assertEqual(self.call.call_count, 2)

    def test_uncertain_muse_delivery_not_repeated(self):
        self.b._c["models"]["a"].update(kind="muse_web", threadMode="new", webAuto=True)
        self.call.side_effect = ValueError("已点击发送，暂未能取回完整回答。")
        self.assertIn("error", self.b.answer(self.question(), [], ""))
        self.assertEqual(self.call.call_count, 1)
        self.call.side_effect = [ValueError("未发送。"), ("备用", None)]
        self.assertEqual(self.b.answer(self.question(), [], "")["actual"], "b")

    def test_clean_ocr_and_classify_without_filename(self):
        payload = base64.b64encode(b"\xff\xd8\xfffixture").decode()
        self.call.return_value = (
            "\x60\x60\x60markdown\n已知函数 f(x)=3x+5，求 f(7) 的值\n\x60\x60\x60",
            42,
        )
        r = self.b.read_image("private.py.jpg", payload)
        self.assertTrue(r["text"].startswith("已知"))
        d = self.b.prepare("", "", [], True, "", r["text"])
        self.assertEqual(d["cat"], "study")
        self.b.answer(d["token"], [], "")
        self.assertNotIn("private.py.jpg", self.call.call_args.args[1][0]["content"])

    def test_dashboard_excludes_extra_drafts(self):
        self.b._c["reference"] = "a"
        self.b.answer(self.question(), [], "", "", ["c"])
        savings = self.b.usage()["savings"]
        self.assertLess(savings["net"], 0)
        self.assertEqual(savings["other"], 0)
        self.b._c["reference"] = "c"
        s = self.b.usage()["savings"]
        self.assertEqual(s["other"], 4)
        self.assertGreater(s["overhead"], 0)
        self.assertEqual(s["net"], s["other"] - s["overhead"])

    def test_collaboration_rejects_duplicate_or_no_answer(self):
        self.assertIn("error", self.b.answer(self.question(), [], "", "", ["a"]))
        self.call.assert_not_called()
        self.call.side_effect = ValueError("断网")
        self.assertIn(
            "协作模型", self.b.answer(self.question(), [], "", "", ["c"])["error"]
        )
        self.assertEqual(self.call.call_count, 1)

    def test_backup_no_private_context(self):
        self.call.side_effect = [ValueError("断线"), ("备用接手", 27)]
        hist = [
            {
                "q": "私密",
                "a": "秘密",
                "ok": True,
                "id": "a",
                "connection": self.b._versions["a"],
            }
        ]
        r = self.b.answer(self.question(), hist, "")
        self.assertEqual(r["turns"], 0)
        self.assertEqual(len(self.call.call_args_list[0].args[1]), 3)
        self.assertEqual(len(self.call.call_args_list[1].args[1]), 1)

    def test_no_history_replay_after_edit_and_private_gaps(self):
        r = self.b.answer(self.question(), [], "")
        t = dict(
            r, q="题目", id="a", ok=True, name="测试", readout="数学练习", image="原图"
        )
        key = self.b.history("save", "", [t, dict(t, private=True, q="未开启记录")])[
            "key"
        ]
        self.assertEqual(r["connection"], t["connection"])
        self.b._c["models"]["a"]["model"] = "changed"
        self.b._save(self.b._c)
        hist = self.b.history("open", key)["turns"]
        self.assertEqual(len(hist), 1)
        self.assertNotIn("image", hist[0])
        self.assertEqual(hist[0]["turns"], 0)
        self.assertEqual(hist[0]["readout"], "数学练习")
        self.assertEqual(self.b.answer(self.question(), hist, "")["turns"], 0)

    def test_reported_tokens(self):
        self.assertEqual(
            router.codex_usage(
                b'malformed\n{"type":"turn.completed","usage":{"input_tokens":70,"cached_input_tokens":45,"output_tokens":9}}\n'
            ),
            79,
        )
        self.assertIsNone(router.codex_usage(b'{"type":"unknown"}\n'))
        self.assertEqual(
            app.activity.reported(
                {"cache_read_input_tokens": 50, "input_tokens": 7, "output_tokens": 9}
            ),
            66,
        )
        self.assertEqual(
            app.activity.reported({"prompt_tokens": 13, "completion_tokens": 5}), 18
        )

    def test_local_relay_checks_model_before_sending_image(self):
        with (
            patch.object(router, "request") as request,
            patch.object(router, "ensure_local"),
        ):
            for meta in (
                {"remote_model": "remote", "capabilities": ["vision"]},
                {"capabilities": ["tools"]},
            ):
                request.return_value = meta
                with self.assertRaises(ValueError):
                    self.original(
                        self.b._c["models"]["a"],
                        [{"content": "图片", "images": ["never-post"]}],
                    )
                self.assertTrue(request.call_args.args[0].endswith("/api/show"))
                self.assertNotIn("never-post", str(request.call_args))
            self.assertEqual(request.call_count, 2)

    def test_inline_math_is_local_and_safe(self):
        html = app.MD.render(r"值为 $x_1$，步骤 $$3 \times 7$$ 和 \(n^2\)。")
        self.assertEqual(html.count('class="formula'), 3)
        self.assertIn('class="formula display"', html)
        self.assertNotIn("formula", app.MD.render("\x60$code$\x60 and $10 or $20"))
        self.assertNotIn("<img", app.MD.render("$<img src=x>$"))
        self.assertNotIn("<!-- local math -->", app.page())
        self.assertIn("img-src data: blob:", app.page())

    def test_numeric_homework_and_priority(self):
        self.assertEqual(router.heuristic("计算 27 + 15，验证结果。", "", ""), "study")
        self.assertEqual(router.heuristic("用 Python 计算 27 + 15", "", ""), "code")

    def test_progress_uses_current_id(self):
        d = self.question()
        self.call.side_effect = [ValueError("断线"), ("好", 32)]
        self.b.answer(d, [], "")
        self.assertIn("已切换到 b", self.b.stage(d))
        self.assertEqual(self.b.stage("other"), "")
