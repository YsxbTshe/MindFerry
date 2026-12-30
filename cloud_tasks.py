"""Explicit handoffs. A draft or URL is never a remote execution receipt."""

import datetime
import os
import re
import subprocess as sp
import tempfile
import threading
import uuid
from urllib.parse import quote, urlsplit

import activity
import muse_web
import places
import router

DOT_HOME = "https://chatgpt.com/dots/"
CLOUD_HOME = "https://chatgpt.com/codex"
PROVIDERS = {
    "muse": "Muse",
    "dot": "Dot 网页",
    "mail": "Dot 邮件草稿",
    "outlook": "Dot · Outlook",
    "codex": "Codex Cloud",
}


def dot_address(value):
    if not re.fullmatch(
        r"[A-Za-z0-9_.+-]{1,80}@(?:[A-Za-z0-9-]{1,63}\.)*dotmail\.com", value, re.I
    ):
        raise ValueError("请在 Dot 资料页核对 @dotmail.com 或工作区子域地址。")
    return value


def dot_link(value):
    if not value:
        return DOT_HOME
    url = urlsplit(value)
    if (
        url.scheme != "https"
        or url.netloc != "chatgpt.com"
        or url.fragment
        or url.query
        or not re.fullmatch(r"/[A-Za-z0-9_/-]{1,220}", url.path)
    ):
        raise ValueError("请粘贴 chatgpt.com 下的 Dot 对话链接，不含查询参数。")
    return value


def create_prompt(q, repo, branch, ref):
    if not q.strip() or len(q) > 10000:
        raise ValueError("请输入 1 至 10,000 字的云端任务。")
    extra = ""
    if repo:
        url, b = places.repository(repo, branch)
        extra = (
            "\n目标仓库 "
            + url
            + "，分支 "
            + (b or "默认分支")
            + "。若没有该仓库权限，请先告诉我。"
        )
    return (
        ref
        + "\n请在云端独立执行下面的任务，不依赖我的本机。若需授权请暂停并说明。完成后给出结果及核验方式。"
        + extra
        + "\n\n"
        + q.strip()
    )


def outlook(sender, address, body):
    import pythoncom
    import win32com.client

    pythoncom.CoInitialize()
    try:
        client = win32com.client.Dispatch("Outlook.Application")
        account = next(
            (
                a
                for a in client.Session.Accounts
                if str(a.SmtpAddress).lower() == sender.lower() and sender
            ),
            None,
        )
        if account is None:
            raise ValueError(
                "经典 Outlook 未找到你的 ChatGPT 登录邮箱，请使用邮件草稿或网页。"
            )
        message = client.CreateItem(0)
        message.SendUsingAccount = account
        if str(message.SendUsingAccount.SmtpAddress).lower() != sender.lower():
            raise ValueError("未能核对发信账号，已停止。")
        message.To = dot_address(address)
        message.Subject = "知舟云端任务"
        message.Body = body
        message.Send()
    except ValueError:
        raise
    except Exception:
        raise ValueError(
            "无法确认 Outlook 发送状态，请先检查发件箱，避免重复发送。"
        ) from None
    finally:
        pythoncom.CoUninitialize()


def codex_task(env_id, branch, body):
    exe = router.executable("codex")
    if not exe or not re.fullmatch(r"[\w~-]{3,200}", env_id):
        raise ValueError("请确认 Codex 已安装，并填写已绑定目标仓库的云环境 ID。")
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("CODEX_THREAD", "CODEX_INTERNAL", "_PYI_", "PYTHONHOME"))
    }
    router.codex_proxy(env)
    args = [exe, "cloud", "exec", "--env", env_id]
    if branch:
        args += ["--branch", branch]
    with tempfile.TemporaryDirectory(prefix="MindFerryCloud-") as d:
        try:
            p = sp.run(
                [*args, "--", body],
                capture_output=True,
                stdin=sp.DEVNULL,
                creationflags=sp.CREATE_NO_WINDOW,
                cwd=d,
                env=env,
                timeout=90,
            )
        except sp.TimeoutExpired:
            raise ValueError(
                "云端提交超时。请先在 Codex Cloud 核对任务，避免重复提交。"
            ) from None
    if p.returncode:
        raise ValueError(
            "未能确认任务提交，请在 Codex Cloud 检查登录、环境 ID、分支和任务记录。"
        )
    url = re.search(
        r"https://chatgpt\.com/(?:codex/|s/)[a-zA-Z0-9_/-]+",
        (p.stdout + p.stderr).decode(errors="ignore"),
    )
    return url.group() if url else CLOUD_HOME


class Cloud:
    def __init__(self, ledger, copy):
        self.ledger = ledger
        self.copy = copy
        self.path = ledger.base / "cloud.bin"
        self.lock = threading.Lock()

    def read(self):
        return (
            self.ledger.load(self.path)
            if self.path.exists()
            else {"records": [], "prefs": {}}
        )

    def dispatch(self, action, data, config):
        if not self.lock.acquire(blocking=False):
            raise ValueError("已有任务正在交接，请稍候。")
        try:
            saved = self.read()
            if action == "state":
                return saved
            if action == "clear":
                saved["records"] = []
                self.ledger.save(saved, self.path)
                return saved
            if action == "view":
                row = next((r for r in saved["records"] if r["id"] == data), None)
                if not row or not row["url"]:
                    raise ValueError("请在服务方查看任务。")
                if row["kind"] == "muse":
                    os.startfile("microsoft-edge:" + muse_web.canonical(row["url"]))
                else:
                    os.startfile(dot_link(row["url"]))
                return True
            if action == "open":
                if data == "muse":
                    muse_web.open_chat()
                else:
                    os.startfile(
                        CLOUD_HOME
                        if data == "codex"
                        else dot_link(saved["prefs"].get("dot", ""))
                    )
                return True
            if action != "send":
                raise ValueError("操作无效。")
            d = {
                k: str(data.get(k, "")).strip()
                for k in ("repo", "branch", "dot", "email", "sender", "env")
            }
            service = data["kind"]
            name = PROVIDERS[service]
            if d["branch"] and not d["repo"]:
                raise ValueError("指定分支时请先填写仓库地址。")
            token = uuid.uuid4().hex[:12]
            marker = "知舟任务 " + token
            body = create_prompt(data["q"], d["repo"], d["branch"], marker)
            url = ""
            if service == "dot":
                url = dot_link(d["dot"])
                if self.copy(body) is not True:
                    raise ValueError("复制失败，请重试。")
                os.startfile(url)
                state = "待发送 · 已复制，请在 Dot 对话粘贴并发送"
            elif service in ("mail", "outlook"):
                address = dot_address(d["email"])
                if service == "outlook":
                    outlook(d["sender"], address, body)
                    state = "已交 Outlook · 等待 Dot 确认接收"
                else:
                    link = (
                        "mailto:"
                        + address
                        + "?subject="
                        + quote("知舟云端任务")
                        + "&body="
                        + quote(body, safe="")
                    )
                    if len(link) > 1950:
                        raise ValueError(
                            "任务超过系统邮件草稿长度限制，请改用 Dot 网页或经典 Outlook。"
                        )
                    os.startfile(link)
                    state = "待发送 · 请用 ChatGPT 登录邮箱检查并发送草稿"
            else:
                if service == "muse" and not any(
                    m["kind"] == "muse_web" and m.get("webAuto")
                    for m in config["models"].values()
                ):
                    raise ValueError("请先在模型管理开启 Muse 自动收发。")
                key = "codex" if service == "codex" else "muse"
                metering_kind = "codex" if service == "codex" else "muse_web"

                def send():
                    return (
                        codex_task(d["env"], d["branch"], body)
                        if service == "codex"
                        else muse_web.submit(body, marker)
                    ), None

                url, _ = self.ledger.gate.run(
                    key, metering_kind, send, lambda _: activity.estimate(body)
                )
                self.ledger.record(
                    key,
                    {"name": name},
                    "云端提交",
                    activity.estimate(body),
                    None,
                    False,
                )
                state = (
                    "已提交 · 请在 Codex Cloud 查看进度"
                    if service == "codex"
                    else "Muse 网页已显示消息 · 请在旁聊核对进度"
                )
            row = dict(
                id=token,
                kind=service,
                name=name,
                state=state,
                url=url,
                date=datetime.datetime.now().strftime("%m-%d %H:%M"),
            )
            saved["prefs"] = {k: d[k] for k in ("sender", "email", "env", "dot")}
            if config.get("history", True):
                saved["records"] = [row, *saved["records"]][:40]
            try:
                self.ledger.save(saved, self.path)
            except Exception:
                state += "。本机未保存交接记录，请勿重复发送。"
            return dict(status=state)
        finally:
            self.lock.release()
