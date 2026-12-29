import unittest
import os
import tempfile
import subprocess as sp
from pathlib import Path
from unittest.mock import patch
import router, app, clients

class TestLocal(unittest.TestCase):
    def test_classifier(self):
        c=router.initial()
        c['models']['judge']=dict(name='本机',kind='ollama')
        c.update(default='doubao',judge='judge')
        for category, val in [('daily', 'doubao'), ('study','ds'), ('ml','muse'), ('paper','codex'), ('code','codex')]:
            c["routes"][category]=[val]*3
        samples=[
            ("明天的午餐怎么搭配",11,"doubao"),
            ("帮我写个 Python 程序实现逻辑回归",22,"codex"),
            ("请解释反向传播的原理",52,"muse"),
            ("训练模型时怎么避免过拟合",41,"muse"),
            ("什么是支持向量机",51,"muse"),
            ("详细讲讲线性代数",61,"ds"),
            ("深度学习的论文消融实验如何做",22,"codex"),
            ("请评审我的论文实验方案",32,"codex"),
            ("生活问题可以问你吗",11,"doubao"),
            ("这道物理电路题怎么做",61,"ds"),
            ("继续",11,"muse")
        ]
        for q,value,dest in samples:
            with self.subTest(q=q),patch.object(router,'ask',return_value=(str(value),2)) as mock:
                result=router.route(c,q,previous="ml")
                self.assertEqual(result['id'],dest)
                self.assertFalse(result["failed"])
                mock.assert_called_once()
    def test_doubao_prompt(self):
        def fake(argv,**kw):
            self.assertNotIn("问题",str(argv))
            self.assertIn("ask_always",argv)
            self.assertEqual(kw["input"].decode(),"问题")
            return sp.CompletedProcess(argv,0,b'{"result":{"content":"ok"},"is_error":false}',b"")
        with patch.object(clients.sp,'run',side_effect=fake):
            self.assertEqual(clients.ask(dict(kind="doubao_cli",model="seed-2-2-preview"),"问题"),("ok",None))
    def test_muse_privacy(self):
        def fake(argv,**kw):
            self.assertIn("--disable-shell",argv)
            self.assertIn("--no-session-log",argv)
            self.assertIn("--disable-write",argv)
            self.assertNotIn("问题",str(argv))
            self.target=Path(argv[-1])
            self.assertEqual(self.target.read_text(encoding="utf8"),"问题")
            return sp.CompletedProcess(argv,0,b"ok",b"")
        with patch.object(clients.sp,'run',side_effect=fake):
            self.assertEqual(clients.ask(dict(kind="muse_cli",model=""),"问题"),("ok",None))
        self.assertFalse(self.target.exists())
    def test_dsh_pin(self):
        with patch.object(clients,'overlay',return_value="changed"),patch.object(clients.sp,'run') as mock:
            with self.assertRaises(ValueError):
                clients.ask(dict(kind="harness",model="",client="D:/mock/DeepSeek Harness.exe",fingerprint="old"),"Q")
            mock.assert_not_called()
    def test_proxy_scope(self):
        with patch.object(router,"codex_proxy") as mirror:
            clients.environment("muse_cli",False)
            clients.environment("doubao_cli",True)
            clients.environment("harness",True)
            mirror.assert_not_called()
            clients.environment("muse_cli",True)
            mirror.assert_called_once()
    def test_migrate(self):
        c=router.initial()
        del c['routes']['ml'],c['routes']['study']
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"state"
            app.save(c,path)
            b=app.Bridge(path)
            self.assertIn("ml", b.state()["routes"])
            self.assertIn("study", b.state()["routes"])
    def test_native_login_allowlist(self):
        with self.assertRaises(ValueError):
            clients.login("evil.exe")
