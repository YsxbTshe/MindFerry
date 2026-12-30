"""Installed command-line clients. Only native logins, no imported account data."""

import hashlib
import json
import os
import re
import subprocess as sp
import tempfile
from pathlib import Path

import activity
import muse_web
import trials

KINDS = ("doubao_cli", "muse_cli", "muse_web", "harness")
BIN = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "MindFerry" / "clients"
DSH_ENTRY = Path(
    "resources/app.asar/dsh/node_modules/@deepseek-ai/dsh-desktop-host/lib/cli.js"
)


def binary(m):
    if m["kind"] == "doubao_cli":
        return BIN / "doubao/doubao.exe"
    if m["kind"] == "muse_cli":
        return BIN / "muse.exe"
    exe = Path(m.get("client", ""))
    if exe.name.casefold() != "deepseek harness.exe" or not exe.is_absolute():
        raise ValueError("请先在知舟中绑定 DeepSeek Harness。")
    return exe


def available(m):
    if m["kind"] == "muse_web":
        return muse_web.available()
    try:
        x = binary(m)
        return x.is_file() and (
            m["kind"] != "harness"
            or bool(m.get("fingerprint"))
            and (x.parent / "resources/runtime/cli/bin/dsh.cmd").is_file()
        )
    except (ValueError, OSError):
        return False


def overlay():
    # Only reuse the two model settings. Leave desktop sessions, tools,
    # login data and all other plugins with DeepSeek Harness.
    settings = Path.home() / ".dsh/profiles/desktop/cordis.patch.yml"
    data = settings.read_text(encoding="utf-8-sig")
    parts = [
        i
        for i in re.split(r"(?m)(?=^- id: )", data)
        if i.startswith(("- id: llm-deepseek\n", "- id: agent-default-model\n"))
    ]
    if (
        len(parts) != 2
        or not parts[0].startswith("- id: llm-deepseek\n")
        or not parts[1].startswith("- id: agent-default-model\n")
    ):
        raise ValueError("请检查 DeepSeek Harness 的桌面模型配置。")
    clean = "".join(parts)
    if (
        re.search(
            r"(?im)^\s*(?:apiKey|token|authorization|secret|password|headers|accessKey)\s*:",
            clean,
        )
        or "provider: deepseek-official" not in clean
    ):
        raise ValueError("DeepSeek 连接已更改，请重新核对配置。")
    return (
        "- id: credentials\n  name: '@deepseek-ai/dsh-credentials-local'\n  disabled: false\n"
        + clean
    )


def fingerprint(data):
    return hashlib.sha256(data.encode("utf8")).hexdigest()


def environment(kind, system_network=False):
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(
            (
                "CODEX_THREAD",
                "CODEX_INTERNAL",
                "CLAUDECODE",
                "PYTHONHOME",
                "_PYI_",
                "ELECTRON_RUN_AS_NODE",
            )
        )
    }
    for k in (
        "ANTHROPIC_API_KEY",
        "ANTHROPIC_AUTH_TOKEN",
        "OPENAI_API_KEY",
        "GEMINI_API_KEY",
    ):
        env.pop(k, None)
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    if kind == "muse_cli" and system_network:
        # Opt-in per model. Use the same Windows loopback checks as Codex,
        # respecting proxy exceptions. Never alter os.environ or Windows.
        from router import codex_proxy

        codex_proxy(env, ("auth.meta.com", "api.meta.ai"))
    return env


def login(kind, system_network=False):
    if kind not in ("doubao_cli", "muse_cli"):
        raise ValueError("请选择豆包或 Muse。")
    x = binary({"kind": kind})
    if not x.is_file():
        raise ValueError("未找到登录客户端。")
    args = [str(x), "login"]
    if kind == "doubao_cli":
        args.append("--qr=small")
    login_dir = Path(os.environ["LOCALAPPDATA"]) / "MindFerry" / "signin"
    login_dir.mkdir(parents=True, exist_ok=True)
    task = sp.Popen(
        args,
        cwd=login_dir,
        creationflags=sp.CREATE_NEW_CONSOLE,
        env=environment(kind, system_network),
    )
    try:
        status = task.wait(timeout=240)
    except sp.TimeoutExpired:
        return "请完成官方授权后点击检查连接。"
    if status:
        raise ValueError("登录没有完成。请检查网络能否访问对应服务，再点击登录。")
    return "已完成登录，请检查连接。"


def check(m):
    if m["kind"] == "muse_web":
        target, label = muse_web.destination(m)
        muse_web.open_chat(target)
        return "已打开「" + label + "」，未发送任何内容。"
    if not available(m):
        raise ValueError("没有找到客户端，请检查安装。")
    kind = m["kind"]
    if kind == "harness":
        if fingerprint(overlay()) != m["fingerprint"]:
            raise ValueError("桌面服务地址或模型已变更，已暂停发送。")
        return "已关联桌面模型配置。实际连接需在提问时验证。"
    x = binary(m)
    args = ["auth", "status", "--verify"] if kind == "doubao_cli" else ["usage"]
    try:
        r = sp.run(
            [str(x)] + args,
            check=False,
            stdin=sp.DEVNULL,
            capture_output=True,
            cwd=x.parent,
            env=environment(kind, m.get("systemNetwork")),
            timeout=25,
            creationflags=sp.CREATE_NO_WINDOW,
        )
    except sp.TimeoutExpired:
        raise ValueError("连接超时，请检查网络。") from None
    if r.returncode == 0:
        return "已验证登录，可以发送问题。"
    diag = (r.stdout + r.stderr).decode("utf8", "ignore").casefold()
    if "not logged" in diag or "未登录" in diag:
        raise ValueError("尚未登录。请点击官方登录，在本机完成授权。")
    raise ValueError("暂时无法验证。请检查网络和登录状态。")


def ask(m, prompt):
    if m["kind"] == "muse_web":
        if m.get("webAuto") is not True:
            raise ValueError("手动网页模式不支持后台调用。")
        target, _ = muse_web.destination(m)
        if target == "new":
            return muse_web.answer(prompt), None
        return muse_web.answer(prompt, target), None
    x = binary(m)
    k = m["kind"]
    env = environment(k, m.get("systemNetwork"))
    model = m["model"]
    if model and not re.fullmatch(r"[a-zA-Z0-9][\w:./+-]*", model):
        raise ValueError("无效的客户端模型 ID。")
    with tempfile.TemporaryDirectory(
        prefix="MindFerry-", ignore_cleanup_errors=True
    ) as d:
        folder = Path(d)
        stdin = prompt.encode("utf8")
        if k == "doubao_cli":
            args = [
                str(x),
                "-p",
                "-",
                "--permission-mode",
                "ask_always",
                "--output-format",
                "json",
            ]
            if model:
                args += ["--model", model]
            if model == "seed-2-2-preview":
                args += ["--effort", "low"]
        elif k == "muse_cli":
            target = folder / "prompt.txt"
            target.write_text(prompt, encoding="utf8")
            args = [
                str(x),
                "exec",
                "--provider",
                "meta",
                "--preset",
                "empty",
                "--disable-write",
                "--disable-shell",
                "--no-session-log",
                "--no-foreign-personal-context",
                "--disable-web-tools",
                "--disable-reminders",
                "--disable-request-user-input",
                "--prompt-file",
                str(target),
            ]
            if model:
                args += ["--model", model]
            stdin = b""
        elif k == "harness":
            data = overlay()
            if fingerprint(data) != m.get("fingerprint"):
                raise ValueError(
                    "DeepSeek 桌面模型或服务地址已变更。为免误发，请先重新关联。"
                )
            patch = folder / "model.yml"
            patch.write_text(data, encoding="utf8")
            args = [
                str(x),
                "--expose-internals",
                str(x.parent / DSH_ENTRY),
                "headless",
                "--patch",
                str(patch),
                "--permission-mode",
                "read-only",
                "--approval-policy",
                "never",
                "-",
            ]
            env.update(ELECTRON_RUN_AS_NODE="1", NO_COLOR="1")
        else:
            raise ValueError("不支持的本机连接。")
        try:
            res = trials.run_client(
                args,
                input=stdin,
                cwd=d,
                timeout=300,
                creationflags=sp.CREATE_NO_WINDOW,
                env=env,
            )
        except sp.TimeoutExpired:
            raise ValueError(
                "客户端超过 5 分钟未返回，已停止等待。请检查网络和客户端。"
            ) from None
        finally:
            if k == "muse_cli":
                target.unlink(missing_ok=True)
        out = res.stdout.decode("utf-8-sig", "replace").strip()
        if not res.returncode and out:
            if k == "doubao_cli":
                data = json.loads(out)
                if not data.get("is_error"):
                    result = data.get("result")
                    text = result.get("content") if isinstance(result, dict) else result
                    if isinstance(text, str) and text.strip():
                        usage = (
                            result.get("usage") if isinstance(result, dict) else None
                        )
                        return text.strip(), activity.reported(
                            usage or data.get("usage")
                        )
            else:
                return out, None
        if k == "harness":
            raise ValueError(
                "DeepSeek Harness 未返回答案。请检查桌面版能否联网访问当前模型，或在右上角手选备用连接。"
            )
        if k == "muse_cli":
            raise ValueError(
                "Muse 未返回答案。请在模型管理里完成 Muse 官方授权并检查网络。也可点下方按钮转到 Muse 桌面版。"
            )
        raise ValueError("豆包没有返回答案。请检查模型 ID、登录状态和网络。")
