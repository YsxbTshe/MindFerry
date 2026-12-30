"""Tests for continuing a pinned Muse chat. No browser or real account required."""

import itertools
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import app
import muse_web as mw
import router

TOKEN = "test-chat-123"
LINK = "https://muse.ai/thread/" + TOKEN
NAME = "测试旁聊"


def bubbles(*texts):
    return [item for text in texts for item in (("text", text), ("button", "更多选项"))]


class ThreadSettings(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "config.bin"
        self.enterContext(patch.object(mw, "available", return_value=True))
        self.launch = self.enterContext(patch.object(mw.os, "startfile"))
        self.copy = self.enterContext(
            patch.object(app.Bridge, "copytext", return_value=True)
        )
        config = router.initial()
        config.update(default="doubao", context=3)
        config["models"]["muse"] = {
            "name": "Muse",
            "kind": "muse_web",
            "key": "",
            "model": "",
            "url": "",
            "webAuto": False,
        }
        config["routes"]["ml"] = ["muse"] * 3
        app.save(config, self.path)
        self.bridge = app.Bridge(self.path)

    def pin(self):
        return self.bridge.thread_settings("muse", "continue", NAME, LINK)["models"][
            "muse"
        ]

    def send(self, mode="", manual="muse", override=""):
        question = "机器学习的常见问题"
        d = self.bridge.prepare(question, manual, [], False, "")
        self.assertEqual(d["id"], manual or "muse")
        prior = {
            "id": "muse",
            "q": "以前的问题",
            "a": "以前的答案",
            "ok": True,
            "connection": self.bridge._versions["muse"],
        }
        return self.bridge.answer(d["token"], [prior], override, mode)

    def test_legacy_and_missing_binding(self):
        m = self.bridge.state()["models"]["muse"]
        self.assertFalse(m["threadBound"])
        self.assertEqual(m["threadMode"], "new")
        self.assertIn("error", self.send("continue"))
        self.assertIn(
            "error", self.bridge.thread_settings("muse", "continue", NAME, "")
        )
        self.copy.assert_not_called()
        self.launch.assert_not_called()

    def test_classifier_is_private_persistent_and_isolated(self):
        self.pin()
        config = app.load(self.path)
        config["models"]["muse"]["webAuto"] = True
        self.bridge._save(config)
        config.update(judge="muse", default="muse", context=2)
        target = "https://muse.ai/thread/classify-only"
        with patch.object(mw, "create_classifier", return_value=target) as create:
            state = self.bridge.rules(config)
            self.assertEqual(state["judge"], "muse")
            self.assertNotIn(target, str(state))
            self.bridge = app.Bridge(self.path)
            self.bridge.rules(state)
            create.assert_called_once()
        self.assertIn(
            "error", self.bridge.thread_settings("muse", "continue", NAME, target)
        )
        with patch.object(mw, "answer", side_effect=["11", "22", "已回复"]) as answer:
            for q in ["晚上吃什么", "解释深度学习"]:
                d = self.bridge.prepare(q, "", [], False, "")
                self.assertFalse(d["failed"])
                self.assertEqual(answer.call_args.args[1], "classify-only")
            self.bridge.answer(d["token"], [], "")
            self.assertEqual(answer.call_args.args[1], TOKEN)
            self.assertEqual(answer.call_count, 3)

    def test_config_roundtrip_and_private_link(self):
        before = app.load(self.path)
        m = self.pin()
        self.assertNotIn("threadUrl", m)
        self.assertTrue(m["threadBound"])
        self.assertNotIn(LINK.encode(), self.path.read_bytes())
        self.assertEqual(m, app.Bridge(self.path).state()["models"]["muse"])
        before["models"]["muse"].update(
            threadMode="continue", threadLabel=NAME, threadUrl=LINK
        )
        self.assertEqual(app.load(self.path), before)

    def test_invalid_links_never_replace_pinned(self):
        self.pin()
        old = self.path.read_bytes()
        for invalid in (
            mw.NEW_CHAT,
            "https://muse.ai/",
            LINK + "?share=1",
            LINK + "#main",
            LINK + "/extra",
            "https://muse.ai.example/thread/aaaaaa",
            "https://muse.ai@invalid.example/thread/xxyyzz",
            "http://muse.ai/thread/abc-def",
        ):
            with self.subTest(invalid=invalid):
                self.assertIn(
                    "error",
                    self.bridge.thread_settings("muse", "continue", NAME, invalid),
                )
        self.assertIn("error", self.bridge.thread_settings("muse", "auto", NAME, LINK))
        self.assertIn(
            "error", self.bridge.thread_settings("muse", "new", "a" * 41, LINK)
        )
        self.assertIn(
            "error", self.bridge.thread_settings("doubao", "continue", NAME, LINK)
        )
        self.assertEqual(old, self.path.read_bytes())
        self.launch.assert_not_called()

    def test_new_once_then_pinned_auto_route(self):
        self.pin()
        for choice, url in [("new", mw.NEW_CHAT), ("", LINK), ("continue", LINK)]:
            self.launch.reset_mock()
            self.copy.reset_mock()
            result = self.send(choice, manual="")
            self.assertTrue(result["handoff"])
            self.assertEqual(result["turns"], 0)
            self.assertNotIn(LINK, result["html"])
            self.copy.assert_called_once_with("机器学习的常见问题")
            self.launch.assert_called_once_with("microsoft-edge:" + url)
        self.assertEqual(
            app.load(self.path)["models"]["muse"]["threadMode"], "continue"
        )

    def test_new_default_keeps_binding_and_allows_one_off_continue(self):
        self.pin()
        self.bridge.thread_settings("muse", "new", NAME, "")
        self.bridge = app.Bridge(self.path)
        self.bridge.open_thread("muse")
        self.launch.assert_called_once_with("microsoft-edge:" + mw.NEW_CHAT)
        self.copy.assert_not_called()
        self.send("continue", "doubao", "muse")
        self.launch.assert_called_with("microsoft-edge:" + LINK)
        self.send()
        self.launch.assert_called_with("microsoft-edge:" + mw.NEW_CHAT)
        self.bridge.thread_settings("muse", "continue", NAME, "")
        self.send()
        self.launch.assert_called_with("microsoft-edge:" + LINK)

    def test_auto_mode_is_separate_and_keeps_the_pin(self):
        self.pin()
        c = app.load(self.path)
        m = self.bridge._model(
            "muse", dict(c["models"]["muse"], webAuto=True, threadUrl="")
        )
        self.assertEqual(m["threadUrl"], LINK)
        c["models"]["muse"] = m
        self.bridge._save(c)
        with patch.object(mw, "answer", return_value="测试回复") as answer:
            self.assertEqual(self.send()["turns"], 0)
            answer.assert_called_once_with("机器学习的常见问题", TOKEN)
            self.assertEqual(self.send("new")["turns"], 0)
            answer.assert_called_with("机器学习的常见问题")
        self.copy.assert_not_called()

    def test_pin_change_invalidates_pending_question(self):
        d = self.bridge.prepare("问题", "muse", [], False, "")
        self.pin()
        self.assertIn("error", self.bridge.answer(d["token"], [], ""))
        self.launch.assert_not_called()
        self.copy.assert_not_called()


class ThreadHistory(unittest.TestCase):
    def test_same_question_does_not_replay_old_answer(self):
        history = bubbles("提问", "旧答案")
        boundary = mw.old_boundary(history)
        self.assertFalse(mw.after_boundary(history, boundary))
        rendered = bubbles("更早的消息") + history + bubbles("提问", "新答案")
        self.assertEqual(
            mw.parse_reply(mw.after_boundary(rendered, boundary), "提问"), "新答案"
        )
        self.assertFalse(mw.after_boundary(history + rendered, boundary))
        self.assertFalse(mw.after_boundary(bubbles("其他消息", "新答案"), boundary))
        self.assertFalse(
            mw.after_boundary(rendered + [("status", "正在输入")], boundary)
        )

    def test_page_change_stops_before_writing(self):
        page = object.__new__(mw.Page)
        page.field = Mock(return_value=Mock())
        page.value = Mock(return_value="")
        page.current_page = Mock(
            side_effect=[(5, Mock(), TOKEN, 1), (5, Mock(), "wrong-id", 1)]
        )
        page.nodes = Mock(return_value=bubbles("老问题", "老答案"))
        with (
            patch.object(mw, "open_chat"),
            patch.object(mw.time, "sleep"),
            self.assertRaisesRegex(ValueError, "页面或草稿已变化"),
        ):
            page.run("提问", TOKEN)
        page.field.return_value.GetCurrentPattern.assert_not_called()

    def test_continue_only_returns_new_content(self):
        page = object.__new__(mw.Page)
        box, send = Mock(), Mock()
        page.C = Mock()
        page.value_pattern = "value"
        page.invoke_pattern = "invoke"
        value = box.GetCurrentPattern.return_value
        value.Current.Value = ""
        value.SetValue.side_effect = lambda x: setattr(value.Current, "Value", x)
        page.value = lambda elem: value.Current.Value
        page.foreground = lambda: 5
        page.field = lambda doc: box
        click = send.GetCurrentPattern.return_value.Invoke
        page.by_name = lambda *args: send
        page.current_page = lambda *args: (5, Mock(), TOKEN, 1)
        page.nodes = lambda doc: (
            bubbles("问题", "旧回答")
            + (bubbles("问题", "新回答") if click.called else [])
        )
        with (
            patch.object(mw, "open_chat") as launch,
            patch.object(mw.time, "sleep"),
            patch.object(mw.time, "monotonic", side_effect=itertools.count()),
        ):
            self.assertEqual(page.run("问题", TOKEN), "新回答")
            launch.assert_called_once_with(TOKEN)
            click.assert_called_once()

    def test_only_scan_the_chat_area(self):
        page = object.__new__(mw.Page)
        page.scope, page.E, page.cond, page.C = Mock(), Mock(), Mock(), Mock()
        page.either, page.typed, page.request = Mock(), Mock(), Mock()
        doc = Mock()
        doc.FindFirst.return_value = None
        self.assertEqual(list(page.nodes(doc)), [])
        doc.FindAll.assert_not_called()
        chat = Mock()
        doc.FindFirst.return_value = chat
        message = Mock()
        message.Cached.ControlType = page.C.Text
        message.Cached.Name = "新回答"
        chat.FindAll.return_value = [message]
        self.assertEqual(list(page.nodes(doc)), [("text", "新回答")])
        doc.FindAll.assert_not_called()
        page.cond.assert_called_with(page.E.AutomationIdProperty, "hatch-chat-scroll")

    def loading_page(self, messages):
        page = object.__new__(mw.Page)
        page.field = Mock(return_value=Mock())
        page.value = Mock(return_value="")
        active = (5, Mock(), TOKEN, 1)
        page.current_page = Mock(return_value=active)
        page.nodes = Mock(side_effect=messages)
        self.enterContext(patch.object(mw.time, "sleep"))
        self.enterContext(
            patch.object(mw.time, "monotonic", side_effect=itertools.count())
        )
        return page, active

    def test_editor_before_history_waits_for_stable_tail(self):
        history = bubbles("老问题", "旧回复")
        page, active = self.loading_page([[], [], bubbles("老问题"), history, history])
        self.assertEqual(page.wait_history(active, 12), mw.old_boundary(history))
        self.assertEqual(page.nodes.call_count, 5)
        page.field.return_value.GetCurrentPattern.assert_not_called()

    def test_loading_never_sends_when_timeout_or_draft_arrives(self):
        page, active = self.loading_page(itertools.repeat([]))
        with self.assertRaisesRegex(ValueError, "未发送"):
            page.wait_history(active, 3)
        page.value.return_value = "新草稿"
        with self.assertRaisesRegex(ValueError, "草稿"):
            page.wait_history(active, 10)
        page.field.return_value.GetCurrentPattern.assert_not_called()

    def test_focus_is_best_effort_without_interrupting_another_window(self):
        window = Mock()
        window.native.Handle.ToInt64.return_value = 7
        page = object.__new__(mw.Page)
        page.foreground = Mock(return_value=9)
        page.field, page.value = Mock(), Mock(return_value="")
        with (
            patch.object(app.webview, "windows", [window]),
            patch("ctypes.windll.user32.IsIconic", return_value=False) as minimized,
        ):
            page.return_to_app(5, Mock())
            window.show.assert_not_called()
            page.foreground.return_value = 5
            minimized.return_value = True
            page.return_to_app(5, Mock())
            window.show.assert_not_called()
            minimized.return_value = False
            page.return_to_app(5, Mock())
            window.show.assert_called_once()
            window.show.side_effect = OSError()
            page.return_to_app(5, Mock())
