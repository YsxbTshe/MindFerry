import unittest
from unittest.mock import patch

import muse_web as mw


class MusePage(unittest.TestCase):
    def test_origin(self):
        self.assertEqual(mw.thread_url(mw.NEW_CHAT), "new")
        self.assertEqual(mw.thread_url("https://muse.ai/thread/abc-def_1"), "abc-def_1")
        for url in (
            "https://evil.example/thread/new",
            "https://muse.ai#thread/new",
            "https://muse.ai.evil.example/thread/new",
            "http://muse.ai/thread/new",
            "https://muse.ai/",
            "https://user@muse.ai/thread/new",
            "https://muse.ai/login",
            "https://muse.ai/thread/new?x=1",
            "https://muse.ai/thread/new/more",
            "https://muse.ai/thread/%6eew",
        ):
            self.assertFalse(mw.thread_url(url), url)

    def test_boundary(self):
        more = ("button", "更多选项")
        messages = [
            ("text", "敏感侧栏"),
            more,
            ("text", "问题"),
            more,
            ("text", "回答"),
            more,
            ("text", "回答"),
            more,
            ("button", "关闭面板"),
            ("text", "无关内容"),
            more,
        ]
        self.assertEqual(mw.parse_reply(messages, "问题"), "回答")
        self.assertEqual(mw.parse_reply(messages, "别的问题"), "")
        self.assertEqual(mw.parse_reply(messages[:5], "问题"), "")
        self.assertEqual(
            mw.parse_reply(messages[:6] + [("status", "Assistant 正在输入")], "问题"),
            "",
        )
        self.assertEqual(mw.parse_reply(messages[:6] + [("text", "后文")], "问题"), "")
        self.assertEqual(
            mw.parse_reply(
                [
                    ("text", "问题"),
                    more,
                    ("text", "一"),
                    ("text", "二"),
                    more,
                    ("text", "三"),
                    more,
                    ("edit", "消息"),
                    ("text", "私有"),
                    more,
                ],
                "问题",
            ),
            "一\n二\n\n三",
        )
        self.assertEqual(
            mw.parse_reply(
                [("text", "甲"), ("text", "乙"), more, ("text", "回复"), more],
                "甲\r\n乙",
            ),
            "回复",
        )

    def test_launch(self):
        with (
            patch.object(mw, "available", return_value=True),
            patch.object(mw.os, "startfile") as launch,
        ):
            mw.open_chat()
            launch.assert_called_once_with("microsoft-edge:https://muse.ai/thread/new")

    def test_opt_in(self):
        import clients

        with patch.object(mw, "answer", return_value="过拟合") as answer:
            with self.assertRaises(ValueError):
                clients.ask({"kind": "muse_web", "webAuto": False}, "问题")
            answer.assert_not_called()
            self.assertEqual(
                clients.ask({"kind": "muse_web", "webAuto": True}, "问题"),
                ("过拟合", None),
            )
            answer.assert_called_once_with("问题")

    def test_web_flow_uses_correct_message(self):
        import tempfile
        from pathlib import Path

        import app
        import router

        with (
            tempfile.TemporaryDirectory() as d,
            patch.object(mw, "available", return_value=True),
            patch.object(mw, "answer", return_value="过拟合") as delegate,
        ):
            path = Path(d) / "settings.bin"
            state = router.initial()
            state.update(default="doubao")
            state["models"]["muse"] = dict(
                name="Muse 网页",
                kind="muse_web",
                webAuto=True,
                key="",
                model="",
                url="",
            )
            state["routes"]["ml"] = ["muse"] * 3
            app.save(state, path)
            bridge = app.Bridge(path)
            q = "机器学习的常见问题"
            decision = bridge.prepare(q, "", [], False, "")
            self.assertEqual(decision["id"], "muse")
            result = bridge.answer(
                decision["token"],
                [{"id": "doubao", "q": "不是要发送的内容", "a": "无关", "ok": True}],
                "",
            )
            self.assertIn("过拟合", result["html"])
            delegate.assert_called_once_with(q)
            state["models"]["muse"]["webAuto"] = False
            bridge._save(state)
            with patch.object(bridge, "muse_link", return_value="已复制") as link:
                decision = bridge.prepare(q, "", [], False, "")
                result = bridge.answer(decision["token"], [], "")
                self.assertTrue(result["handoff"])
                link.assert_called_once_with(q)
                self.assertEqual(delegate.call_count, 1)

    def test_stop_on_prior_draft(self):
        from unittest.mock import Mock

        p = object.__new__(mw.Page)
        p.field = Mock(return_value=Mock())
        p.value = Mock(return_value="之前的草稿")
        p.current_page = Mock(return_value=(5, Mock(), "new", (1, 2)))
        with patch.object(mw, "open_chat"), patch.object(mw.time, "sleep"):
            with self.assertRaisesRegex(ValueError, "草稿"):
                p.run("不会发出的问题")
            p.field.return_value.GetCurrentPattern.assert_not_called()

    def test_too_long(self):
        with patch.object(mw, "open_chat") as method:
            with self.assertRaisesRegex(ValueError, "24,000"):
                mw.answer("a" * 24001)
            method.assert_not_called()

    def test_single_click_verify_return_loop(self):
        from unittest.mock import Mock

        def fake_ui(changed=False):
            page = object.__new__(mw.Page)
            page.foreground = lambda: 42
            page.C = Mock()
            page.value_pattern = "value"
            page.invoke_pattern = "invoke"
            box, button = Mock(), Mock()
            value = box.GetCurrentPattern.return_value
            value.Current.Value = ""

            def write(txt):
                value.Current.Value = txt + ("!" if changed else "")

            value.SetValue.side_effect = write
            page.value = lambda field: field.GetCurrentPattern("value").Current.Value
            page.field = lambda doc: box
            page.by_name = lambda *args: button
            window = Mock()

            def active(handle=None):
                key = (
                    "user-thread"
                    if button.GetCurrentPattern.return_value.Invoke.called
                    else "new"
                )
                return (42, window, key, (1, 2))

            page.current_page = active
            page.nodes = lambda doc: [
                ("text", "提问"),
                ("button", "更多选项"),
                ("text", "过拟合"),
                ("button", "更多选项"),
            ]
            return page, button.GetCurrentPattern.return_value.Invoke

        import itertools

        with (
            patch.object(mw, "open_chat"),
            patch.object(mw.time, "monotonic", side_effect=itertools.count()),
            patch.object(mw.time, "sleep"),
        ):
            page, click = fake_ui()
            self.assertEqual(page.run("提问"), "过拟合")
            click.assert_called_once()
            page, click = fake_ui(True)
            with self.assertRaisesRegex(ValueError, "与原文不符"):
                page.run("提问")
            click.assert_not_called()
