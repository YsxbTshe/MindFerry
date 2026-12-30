"""End-to-end routing contract for user-defined categories, without external services."""

import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app
import categories
import limits
import router


def model(name):
    return {
        "kind": "chat",
        "url": "http://127.0.0.1:1/v1",
        "name": name,
        "model": "test",
        "key": "",
    }


def circuit(**values):
    return dict(
        {
            "name": "电路题讲解",
            "description": "分析放大器的增益和电路原理",
            "include": "运放，虚短，虚断，基尔霍夫",
            "exclude": "写代码，Python，论文，仿真脚本",
            "yes": "请一步步分析这个反相放大器的增益。",
            "no": "用程序画出放大器的曲线。",
            "route": ["a", "b", "c"],
        },
        **values,
    )


def config():
    c = router.initial()
    c.update(default="d", models={i: model("模拟助手" + i) for i in "abcdj"})
    c["routes"]["code"] = ["b"] * 3
    return c


def validated(c, *rows):
    return categories.validate(
        list(rows), c["models"], router.NAMES.values(), router.ready
    )


class Routes(unittest.TestCase):
    def setUp(self):
        self.c = config()
        self.c["categories"] = validated(self.c, circuit())
        self.entry = self.c["categories"][0]

    def test_local_tutorial(self):
        for q, level, id in [
            ("虚短是什么意思？", 1, "a"),
            ("对比运放的虚短与虚断。", 2, "b"),
            ("请严格推导运放闭环增益并分析误差来源。", 3, "c"),
        ]:
            with self.subTest(q):
                d = router.route(self.c, q)
                self.assertEqual(
                    (d["level"], d["id"], d["label"]), (level, id, "电路题讲解")
                )
                self.assertFalse(d["usedJudge"])
        d = router.route(self.c, "用 Python 写代码模拟运放输出。")
        self.assertEqual((d["cat"], d["id"]), ("code", "b"))

    def test_terms_and_filename(self):
        self.entry["include"] = " FET、BJT; OpAmp；运放\n虚短，Mux"
        for x in ["fet", "BJT", "opAMP", "运放", "虚短", "MUX"]:
            self.assertEqual(
                router.route(self.c, "解释附件", filename=x + ".txt")["label"],
                self.entry["name"],
            )
        self.assertNotEqual(
            router.route(self.c, "BJT", filename="pythON.txt")["cat"], self.entry["key"]
        )

    def test_first_match_with_exclusion(self):
        other = validated(
            self.c, circuit(name="程序仿真", exclude="", route=["c"] * 3)
        )[0]
        self.c["categories"].append(other)
        self.assertEqual(router.route(self.c, "运放")["id"], "a")
        self.assertEqual(router.route(self.c, "用 Python 模拟运放")["id"], "c")
        self.c["categories"].reverse()
        self.assertEqual(router.route(self.c, "运放")["id"], "c")
        other["enabled"] = False
        self.assertEqual(router.route(self.c, "运放")["id"], "a")

    def test_manual_overrides_and_shortcuts(self):
        self.c.update(judge="j", extras=[{"words": "运放", "id": "d"}])
        choice = {"key": self.entry["key"], "level": 3}
        with patch.object(router, "ask") as ask:
            self.assertEqual(
                router.route(self.c, "运放", manual="b", choice=choice)["id"], "b"
            )
            self.assertEqual(
                router.route(self.c, "运放，写代码", choice=choice)["id"], "c"
            )
            self.assertEqual(router.route(self.c, "运放")["id"], "d")
            self.assertEqual(
                router.route(self.c, "运放", choice={"key": "code", "level": 0})["id"],
                "b",
            )
            ask.assert_not_called()

    def test_keyword_only_same_actual_model_skips_classification(self):
        self.c["judge"] = "j"
        self.entry.update(route=["", "d", ""])
        with patch.object(router, "ask") as ask:
            d = router.route(self.c, "虚短")
            self.assertTrue(d["followDefault"])
            self.assertFalse(d["usedJudge"])
            self.assertFalse(d["failed"])
            ask.assert_not_called()
        self.c.update(default="c", judge="")
        self.assertEqual(router.route(self.c, "虚短")["id"], "c")

    def test_chosen_or_matched_type_cannot_be_overridden_by_judge(self):
        self.c["judge"] = "j"
        with patch.object(
            router, "ask", return_value=('{"type":"daily","level":3}', 6)
        ) as ask:
            for kwargs in ({}, {"choice": {"key": self.entry["key"], "level": 0}}):
                d = router.route(self.c, "虚短", **kwargs)
                self.assertEqual((d["cat"], d["id"]), (self.entry["key"], "c"))
                self.assertNotIn(
                    self.entry["description"], ask.call_args.args[1][-1]["content"]
                )
            self.assertEqual(ask.call_count, 2)

    def test_semantic_classification_prompt_and_mapping(self):
        self.c["judge"] = "j"
        self.entry["include"] = "仅用于本地"
        extra = validated(
            self.c, circuit(name="不应发送", description="内部专用", enabled=False)
        )[0]
        self.c["categories"].insert(0, extra)
        with patch.object(
            router, "ask", return_value=('{"type":"u0","level":2}', 6)
        ) as ask:
            d = router.route(self.c, "解释放大器的增益")
            self.assertEqual(
                (d["id"], d["cat"], d["usedJudge"]), ("b", self.entry["key"], True)
            )
            prompt = ask.call_args.args[1][0]["content"]
            for k in ["name", "description", "yes", "no"]:
                self.assertIn(self.entry[k], prompt)
            for k in [
                "内部专用",
                "不应发送",
                "仅用于本地",
                "仿真脚本",
                "模拟助手",
                self.entry["key"],
            ]:
                self.assertNotIn(k, prompt)
            self.assertTrue(ask.call_args.kwargs["classification"])

    def test_keyword_only_and_excluded_never_sent_to_judge(self):
        self.c["judge"] = "j"
        self.c["categories"] += validated(
            self.c, circuit(name="仅关键词", description="", yes="私人正例")
        )
        with patch.object(
            router, "ask", return_value=('{"type":"code","level":2}', 1)
        ) as ask:
            result = router.route(self.c, "Python 脚本")
            self.assertEqual(result["id"], "b")
            prompt = ask.call_args.args[1][0]["content"]
            for value in [self.entry["name"], "私人正例", "仅关键词"]:
                self.assertNotIn(value, prompt)

    def test_compact_and_three_digit_categories(self):
        self.c["judge"] = "j"
        self.c["models"]["j"]["kind"] = "ollama"
        self.c["categories"] = validated(
            self.c, *[circuit(name="专题" + str(i)) for i in range(24)]
        )
        for result, idx, level in [(71, 0, 1), (103, 3, 3), (302, 23, 2)]:
            with patch.object(router, "ask", return_value=(str(result), 4)) as ask:
                d = router.route(self.c, "测试")
                self.assertEqual(
                    (d["cat"], d["level"]), (self.c["categories"][idx]["key"], level)
                )
                self.assertEqual(ask.call_args.args[0]["_topic_count"], 24)
        self.assertNotIn("_topic_count", self.c["models"]["j"])

    def test_compact_schema_contains_category_numbers(self):
        m = dict(self.c["models"]["j"], kind="ollama", _topic_count=4)
        reply = {"message": {"content": "103"}}
        with (
            patch.object(router, "ensure_local"),
            patch.object(router, "request", return_value=reply) as http,
        ):
            router._ask(m, [{"role": "user", "content": "测试"}], classification=True)
            self.assertEqual(
                http.call_args.args[2]["format"]["enum"][-3:], [101, 102, 103]
            )

    def test_followup_old_rule_and_new_question(self):
        prev = self.entry["key"]
        self.assertEqual(router.route(self.c, "继续", previous=prev)["cat"], prev)
        self.assertEqual(router.route(self.c, "请写代码", previous=prev)["cat"], "code")
        self.entry["enabled"] = False
        self.assertNotEqual(router.route(self.c, "继续", previous=prev)["cat"], prev)
        self.c["categories"] = []
        self.assertNotEqual(router.route(self.c, "继续", previous=prev)["cat"], prev)

    def test_invalid_classifier_response_never_selects_model(self):
        self.c["judge"] = "j"
        for code in ["a", "u1", "u-1", self.entry["key"], "https://invalid.invalid"]:
            with patch.object(
                router, "ask", return_value=(json.dumps({"type": code, "level": 2}), 5)
            ):
                d = router.route(self.c, "今天天气")
                self.assertTrue(d["failed"])
                self.assertEqual(d["id"], "d")
        with patch.object(router, "ask", return_value=("not-json", 0)):
            d = router.route(self.c, "对比运放的虚短与虚断")
            self.assertTrue(d["failed"])
            self.assertEqual(d["id"], "b")

    def test_quota_cancellation_is_not_a_fallback(self):
        self.c["judge"] = "j"
        with (
            patch.object(router, "ask", side_effect=limits.Cancelled("已取消")),
            self.assertRaises(limits.Cancelled),
        ):
            router.route(self.c, "运放")

    def test_disabled_builtin_and_invalid_selection(self):
        self.c["disabledBase"] = ["code"]
        self.assertEqual(router.route(self.c, "帮我写代码")["cat"], "other")
        self.entry["enabled"] = False
        for key, n in [
            ("code", 1),
            (self.entry["key"], 1),
            ("unknown", 1),
            ("other", 4),
            ("ml", True),
        ]:
            with self.assertRaises(ValueError):
                router.route(self.c, "测试", choice={"key": key, "level": n})

    def test_validate_bad_data(self):
        invalid = [
            [circuit(name="代码开发")],
            [circuit(name="机器学习")],
            [circuit(name=" ")],
            [circuit(name="a" * 33)],
            [circuit(name="Case"), circuit(name=" CASE ")],
            [circuit(include=" ,， ", description="")],
            [circuit(key="daily")],
            [circuit(route=["a", "b"])],
            [circuit(route=["a", "b", "unknown"])],
            [circuit(name=str(i)) for i in range(25)],
            [self.entry, dict(self.entry, name="重复标识")],
        ]
        for rows in invalid:
            with self.assertRaises(ValueError):
                validated(self.c, *rows)
        self.c["models"]["b"]["model"] = ""
        with self.assertRaises(ValueError):
            validated(self.c, circuit())
        self.assertFalse(validated(self.c, circuit(enabled=False))[0]["enabled"])


class CategoryBridge(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "settings.bin"
        c = config()
        c["judge"] = "j"
        c.update(backup="b", reference="a", museJudgeUrl="private", history=False)
        del c["categories"], c["disabledBase"]
        app.save(c, self.path)
        self.b = app.Bridge(self.path)
        self.draft = self.b.state()
        self.draft["categories"] = [circuit()]

    def test_preview_local_is_isolated_and_no_model_call(self):
        before = self.path.read_bytes()
        with patch.object(router, "ask") as ask:
            d = self.b.preview_route(self.draft, "虚短是什么？")
            self.assertEqual(d["model"], "模拟助手a")
            self.assertTrue(d["notes"])
            e = self.b.preview_route(self.draft, "python运放")
            self.assertIn("排除词", e["notes"][0])
            ask.assert_not_called()
        self.assertEqual(self.b.state()["categories"], [])
        self.assertEqual(self.path.read_bytes(), before)
        self.assertFalse(self.b._pending)
        self.assertEqual(self.b._ledger.totals(), {})

    def test_first_run_can_try_tutorial_without_binding_models(self):
        draft = router.initial()
        draft["judge"] = "unset"
        draft["categories"] = [circuit(route=["", "", ""])]
        with patch.object(router, "ask") as ask:
            d = self.b.preview_route(draft, "对比运放的虚短与虚断。")
            self.assertEqual(
                (d["level"], d["model"], d["ready"]), (2, "待选默认模型", False)
            )
            self.assertIn("error", self.b.rules(draft))
            self.assertIn("error", self.b.preview_route(draft, "虚短", True))
            with self.assertRaises(ValueError):
                router.route(router.initial(), "对比运放的虚短与虚断。")
            ask.assert_not_called()

    def test_real_preview_counts_judge_only(self):
        with patch.object(
            router, "_ask", return_value=('{"type":"u0","level":3}', 17)
        ) as ask:
            d = self.b.preview_route(self.draft, "解释放大器", True)
            self.assertEqual((d["id"], d["level"]), ("c", 3))
            ask.assert_called_once()
            self.assertTrue(ask.call_args.kwargs["classification"])
        totals = self.b._ledger.totals()
        self.assertEqual(list(totals), ["j"])
        self.assertEqual(totals["j"]["试分"]["calls"], 1)
        self.assertFalse(self.b._pending)
        self.assertEqual(self.b._c["categories"], [])

    def test_no_preview_judge_if_forced(self):
        self.draft["categories"][0]["route"] = ["c"] * 3
        with patch.object(router, "ask") as ask:
            d = self.b.preview_route(self.draft, "虚短", True)
            self.assertEqual(d["id"], "c")
            ask.assert_not_called()

    def test_persist_rename_and_reopen(self):
        self.assertEqual(self.b.state()["disabledBase"], [])
        self.assertNotIn("museJudgeUrl", self.b.state())
        versions = copy.deepcopy(self.b._versions)
        a = self.b.rules(self.draft)
        key = a["categories"][0]["key"]
        a["categories"][0]["name"] = "电路课"
        a["disabledBase"] = ["daily"]
        self.assertNotIn("error", self.b.rules(a))
        reopened = app.Bridge(self.path)
        self.assertEqual(reopened._c["categories"][0]["key"], key)
        self.assertEqual(reopened._c["museJudgeUrl"], "private")
        self.assertEqual(reopened._c["backup"], "b")
        self.assertFalse(reopened._c["history"])
        self.assertEqual(reopened._c["disabledBase"], ["daily"])
        self.assertEqual(versions, self.b._versions)
        d = reopened.prepare(
            "临时指定", "", [], False, "", None, "", {"key": key, "level": 3}
        )
        self.assertEqual((d["label"], d["id"]), ("电路课", "c"))
        self.assertTrue(reopened.discard(d["token"]))
        a["categories"] = []
        self.assertEqual(reopened.rules(a)["categories"], [])
        self.assertIn(
            "error",
            reopened.prepare(
                "无效", "", [], False, "", None, "", {"key": key, "level": 2}
            ),
        )

    def test_settings_validation_and_old_call_preserves_categories(self):
        self.draft["disabledBase"] = ["other"]
        self.assertIn("error", self.b.rules(self.draft))
        self.assertIn("error", self.b.preview_route(self.draft, ""))
        self.assertIn("error", self.b.preview_route(self.draft, "多" * 1601))
        self.draft["disabledBase"] = ["study"]
        first = self.b.rules(self.draft)
        del self.draft["categories"], self.draft["disabledBase"]
        second = self.b.rules(self.draft)
        self.assertEqual(first["categories"], second["categories"])
        self.assertEqual(first["disabledBase"], second["disabledBase"])

    def test_manual_or_image_or_attachment(self):
        self.draft["judge"] = ""
        self.b.rules(self.draft)
        self.b._image = True
        d = self.b.prepare("", "", [], True, "", "虚短是什么意思？")
        self.assertEqual(d["label"], "电路题讲解")
        self.b._file = ("运放.txt", "图文")
        d = self.b.prepare("请解释", "", [], True, "")
        self.assertEqual(d["label"], "电路题讲解")
        d = self.b.prepare("虚短", "d", [], False, "")
        self.assertEqual(d["id"], "d")

    def test_protect_in_use_model_and_addon(self):
        key = "d" * 32
        cfg = copy.deepcopy(self.b._c)
        cfg["models"][key] = model("临时模型")
        self.b._save(cfg)
        self.assertNotIn("error", self.b.addon(True))
        self.draft["categories"] = [circuit(route=[key, "local", ""])]
        self.assertNotIn("error", self.b.rules(self.draft))
        self.assertIn("error", self.b.remove(key))
        self.assertIn("error", self.b.addon(False))
        self.draft["categories"] = []
        self.assertNotIn("error", self.b.rules(self.draft))
        self.assertNotIn("error", self.b.remove(key))
        self.assertNotIn("error", self.b.addon(False))

    def test_tutorial_and_assets_in_page(self):
        page = app.page()
        for s in [
            "设置教程",
            "电路题讲解",
            "指定分类",
            "categoryGuide",
            "preview_route",
            "function rules(",
            ".starterGrid",
        ]:
            self.assertIn(s, page)
        self.assertEqual(page.count("function rules("), 1)
        self.assertNotIn("<!-- category", page)
        guide = (app.BASE / "docs/categories-guide.html").read_text(encoding="utf8")
        self.assertIn(guide[guide.index("<article") : guide.index("</article>")], page)
        self.assertNotIn("http", guide)


if __name__ == "__main__":
    unittest.main()
