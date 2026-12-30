import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import app
import cloud_tasks
import limits
import places
import router


class Controls(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path = Path(d.name) / "settings.bin"
        self.b = app.Bridge(self.path)
        c = router.initial()
        c["models"]["a"] = {
            "kind": "chat",
            "url": "http://localhost:1200",
            "model": "test",
            "name": "test",
            "key": "",
        }
        c.update(default="codex", backup="a")
        self.b._save(c)
        self.gate = self.b._ledger.gate
        self.now = 100000
        self.gate.clock = lambda: self.now
        self.opts = dict(on=True, official=True, keep=20, cap=0, scope="*", minutes=300)
        self.setlimit()

    def setlimit(self, **opts):
        result = self.b.quota("save", dict(self.opts, **opts))
        self.assertNotIn("error", result)

    def live(self, used=80, week=15):
        return {
            "five": {"used": used, "reset": 100120},
            "week": {"used": week, "reset": 101200},
        }

    def task(self, work):
        out = []
        t = threading.Thread(target=lambda: out.append(work()), daemon=True)
        t.start()
        for _ in range(100):
            if self.gate.state()["waiting"] or not t.is_alive():
                break
            time.sleep(0.01)
        self.assertTrue(self.gate.state()["waiting"], out)
        return out, t

    def resume(self, worker, seconds):
        with self.gate.cv:
            self.now += seconds
            self.gate.cv.notify_all()
        worker.join(2)
        self.assertFalse(worker.is_alive())

    def test_gets_correct_window_from_codex(self):
        data = {
            "rateLimitsByLimitId": {
                "codex": {
                    "secondary": {
                        "windowDurationMins": 300,
                        "usedPercent": 80,
                        "resetsAt": 1212,
                    }
                }
            }
        }
        self.assertEqual(limits.snapshot(data)["five"]["used"], 80)
        with self.assertRaises(ValueError):
            limits.snapshot({"rateLimits": {}})

    def test_no_probe_when_switched_off(self):
        self.setlimit(on=False)
        self.gate.probe = lambda: self.fail("unexpected")
        self.assertEqual(
            self.gate.run("codex", "codex", lambda: ("x", 7), len), ("x", 7)
        )

    def test_actual_threshold_and_auto_resume(self):
        self.gate.probe = lambda: (
            self.live() if self.now < 100120 else {"five": {"used": 0, "reset": 120000}}
        )
        with patch.object(router, "_ask", return_value=("done", 17)) as call:
            token = self.b.prepare("题目", "codex", [], False, "")["token"]
            out, t = self.task(lambda: self.b.answer(token, [], ""))
            self.assertEqual(call.call_count, 0)
            self.resume(t, 120)
            self.assertEqual(out[0]["a"], "done")
            self.assertEqual(call.call_count, 1)

    def test_week_blocks(self):
        self.gate.probe = lambda: self.live(1, 100)
        out, t = self.task(
            lambda: self.b.answer(
                self.b.prepare("讲讲", "", [], False, "")["token"], [], ""
            )
        )
        self.assertEqual(self.b.quota("waiting")["until"], 101200)
        self.b.quota("cancel")
        t.join(2)
        self.assertIn("取消", out[0]["error"])
        self.assertEqual(self.b.usage()["rows"], {})

    def test_probe_failed_cannot_trigger_backup(self):
        self.gate.probe = lambda: 1 / 0
        with patch.object(router, "_ask") as call:
            out, t = self.task(
                lambda: self.b.answer(
                    self.b.prepare("题目", "", [], False, "")["token"], [], ""
                )
            )
            self.b.quota("cancel")
            t.join(1)
            self.assertIn("取消", out[0]["error"])
            call.assert_not_called()

    def test_judge_cancel_not_replaced_by_heuristic(self):
        self.b._c["judge"] = "codex"
        self.gate.probe = lambda: self.live()
        out, t = self.task(lambda: self.b.prepare("计算", "", [], False, ""))
        self.b.quota("cancel")
        t.join(2)
        self.assertIn("取消", out[0]["error"])

    def test_custom_estimate_and_persistence(self):
        self.setlimit(official=False, cap=5, scope="a", minutes=1)
        self.gate.run("a", "chat", lambda: ("hello", None), len)
        self.assertEqual(app.Bridge(self.path)._ledger.gate.settings["spent"], 5)
        self.gate.run("other", "chat", lambda: ("hello", 23), len)
        self.assertEqual(self.gate.settings["spent"], 5)
        out, t = self.task(
            lambda: self.gate.run("a", "chat", lambda: ("again", 4), len)
        )
        self.resume(t, 60)
        self.assertEqual(out, [("again", 4)])
        self.assertEqual(self.gate.settings["spent"], 4)

    def test_estimated_reference_uses_same_window(self):
        it = iter([self.live(23), self.live(25)])
        self.gate.probe = lambda: next(it)
        self.gate.run("codex", "codex", lambda: ("reply", 800), len)
        self.assertEqual(self.gate.settings["points"], 2)
        self.assertEqual(self.gate.settings["sampled"], 800)

    def test_invalid_budget(self):
        for k, v in (
            ("scope", "bad"),
            ("keep", 100),
            ("cap", -2),
            ("minutes", 0),
            ("official", False),
        ):
            self.assertIn("error", self.b.quota("save", dict(self.opts, **{k: v})))

    def test_project_selection(self):
        folder = self.path.parent / "demo"
        folder.mkdir()
        (folder / "code.py").write_text("selected", encoding="utf-8")
        (folder / "unused.py").write_text("never-send", encoding="utf-8")
        (folder / ".env").write_text("secret", encoding="utf-8")
        (folder / "credentials.json").write_text("secret", encoding="utf-8")
        loc = places.Place(folder)
        self.b._places[loc.key] = loc
        self.assertEqual(loc.files, ["code.py", "unused.py"])
        self.b.location("select", {"key": loc.key, "chosen": [0]})
        self.b._c["judge"] = "a"
        with patch.object(
            router, "_ask", side_effect=[('{"type":"study","level":1}', 11), ("ok", 10)]
        ) as fn:
            self.setlimit(on=False)
            token = self.b.prepare("分析", "", [], False, "", None, loc.key)["token"]
            self.b.answer(token, [], "")
            self.assertNotIn("selected", str(fn.call_args_list[0]))
            self.assertIn("selected", str(fn.call_args))
            self.assertNotIn("never-send", str(fn.call_args))
            self.assertEqual(fn.call_args.args[0]["workdir"], str(folder))
        with self.assertRaises(ValueError):
            loc.material([-1])

    def test_repo_validation(self):
        self.assertEqual(
            places.repository("https://github.com/a/b.git", "dev/x"),
            ("https://github.com/a/b", "dev/x"),
        )
        for a in (
            "file:///C:/users",
            "https://github.com@other.example/u/p",
            "https://github.com/a/b?key=bad",
        ):
            with self.assertRaises(ValueError):
                places.repository(a)
        with self.assertRaises(ValueError):
            places.repository("https://github.com/a/b", "--config")

    def test_cloud_links_and_emails(self):
        self.assertEqual(
            cloud_tasks.dot_address("me@work.dotmail.com"), "me@work.dotmail.com"
        )
        for e in ("x@dotmail.com.xx", "x@dotmail.com\nBcc:test", "x@other.org"):
            with self.assertRaises(ValueError):
                cloud_tasks.dot_address(e)
        for url in (
            "https://chatgpt.com@other.org",
            "file:///x",
            "https://chatgpt.com/dot?token=x",
        ):
            with self.assertRaises(ValueError):
                cloud_tasks.dot_link(url)

    def test_cloud_isolated_muse_handoff(self):
        self.b._c["models"]["muse"] = dict(kind="muse_web", webAuto=True)
        with patch.object(
            cloud_tasks.muse_web,
            "submit",
            return_value="https://muse.ai/thread/test01234",
        ) as post:
            r = self.b.cloud(
                "send",
                dict(
                    q="private test prompt",
                    kind="muse",
                    repo="https://github.com/u/repo",
                    branch="main",
                ),
            )
            self.assertIn("网页已显示", r["status"])
            self.assertIn("https://github.com/u/repo", post.call_args.args[0])
            self.assertNotIn("private test prompt", json.dumps(self.b.cloud("state")))

    def test_dot_draft_not_sent(self):
        with patch.object(cloud_tasks.os, "startfile") as openapp:
            r = self.b.cloud(
                "send", dict(q="case", kind="mail", email="me@dotmail.com")
            )
            self.assertIn("待发送", r["status"])
            self.assertTrue(
                openapp.call_args.args[0].startswith("mailto:me@dotmail.com?")
            )

    def test_cloud_codex_uses_gate(self):
        self.gate.probe = lambda: self.live()
        with patch.object(cloud_tasks, "codex_task") as call:
            out, t = self.task(
                lambda: self.b.cloud(
                    "send", dict(q="task", kind="codex", env="env_demo")
                )
            )
            self.b.quota("cancel")
            t.join(2)
            call.assert_not_called()
            self.assertIn("取消", out[0]["error"])
