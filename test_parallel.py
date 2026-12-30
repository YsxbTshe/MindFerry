import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

import app
import router
from test_categories import config


class Parallel(unittest.TestCase):
    def test_overlapping_answers_keep_their_own_files(self):
        with tempfile.TemporaryDirectory() as folder:
            b = app.Bridge(Path(folder) / "settings.bin")
            b._save(config())
            b._files = {k: (k + ".txt", "file-" + k) for k in "ab"}
            tasks = [b.prepare("task-" + k, k, [], k, "")["token"] for k in "ab"]
            barrier = Barrier(2, timeout=3)

            def reply(m, msg, **kw):
                barrier.wait()
                return msg[-1]["content"], 3

            with (
                patch.object(router, "_ask", side_effect=reply),
                ThreadPoolExecutor(2) as pool,
            ):
                results = list(pool.map(lambda token: b.answer(token, [], ""), tasks))
            for k, other, result in zip("ab", "ba", results, strict=True):
                self.assertIn("file-" + k, result["a"])
                self.assertNotIn("file-" + other, result["a"])
                self.assertIn("task-" + k, result["a"])

    def test_classification_with_explanation(self):
        c = config()
        c["judge"] = "j"
        with patch.object(
            router,
            "ask",
            return_value=('判断结果 {"type":"学科问题","level":"中等"}', 4),
        ):
            d = router.route(c, "解释交流电")
            self.assertEqual((d["cat"], d["level"], d["failed"]), ("study", 2, False))
