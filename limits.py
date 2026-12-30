"""Opt-in admission checks at model-call boundaries. No account secrets stored."""

import json
import os
import queue
import subprocess as sp
import tempfile
import threading
import time

import trials
from trials import Cancelled


def snapshot(data):
    group = (
        (data.get("rateLimitsByLimitId") or {}).get("codex")
        or data.get("rateLimits")
        or {}
    )
    out = {"plan": group.get("planType") or "Codex"}
    for k in ("primary", "secondary"):
        w = group.get(k) or {}
        field = {300: "five", 10080: "week"}.get(w.get("windowDurationMins"))
        if (
            field
            and type(w.get("usedPercent")) in (float, int)
            and 0 <= w["usedPercent"] <= 100
            and type(w.get("resetsAt")) in (float, int)
        ):
            out[field] = {"used": w["usedPercent"], "reset": int(w["resetsAt"])}
    if "five" not in out:
        raise ValueError("未取得五小时窗口，请检查 Codex 登录与套餐。")
    return out


def account():
    import router

    exe = router.executable("codex")
    if not exe:
        raise ValueError("请先安装并登录 Codex 客户端。")
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("CODEX_THREAD", "CODEX_INTERNAL", "_PYI_", "PYTHONHOME"))
    }
    router.codex_proxy(env)
    with tempfile.TemporaryDirectory(prefix="MindFerryQuota-") as d:
        p = sp.Popen(
            [exe, "app-server", "--listen", "stdio://"],
            cwd=d,
            stdin=sp.PIPE,
            stdout=sp.PIPE,
            stderr=sp.DEVNULL,
            creationflags=sp.CREATE_NO_WINDOW,
            env=env,
        )
        lines = queue.SimpleQueue()

        def reader():
            try:
                for line in p.stdout:
                    lines.put(line)
            finally:
                lines.put(None)

        t = threading.Thread(target=reader, daemon=True)
        t.start()

        def send(obj):
            p.stdin.write((json.dumps(obj) + "\n").encode())
            p.stdin.flush()

        try:
            send(
                dict(
                    id=1,
                    method="initialize",
                    params=dict(clientInfo=dict(name="mindferry", version="0.4.2")),
                )
            )
            deadline = time.monotonic() + 18
            while time.monotonic() < deadline:
                trials.check()
                try:
                    line = lines.get(timeout=0.2)
                except queue.Empty:
                    continue
                if not line:
                    break
                obj = json.loads(line)
                if "error" in obj:
                    break
                if obj.get("id") == 1:
                    send(dict(method="initialized"))
                    send(dict(id=2, method="account/rateLimits/read", params={}))
                elif obj.get("id") == 2:
                    return snapshot(obj["result"])
        except (queue.Empty, OSError, json.JSONDecodeError, KeyError):
            pass
        finally:
            if p.poll() is None:
                p.kill()
            p.wait()
            t.join(timeout=1)
            p.stdin.close()
            p.stdout.close()
    raise ValueError("无法读取 Codex 额度，请检查客户端登录和网络。")


def defaults():
    return dict(
        on=False,
        official=True,
        keep=20,
        cap=0,
        minutes=300,
        scope="*",
        start=0,
        spent=0,
        sampled=0,
        points=0,
    )


class Gate:
    def __init__(self, ledger, probe=account, clock=time.time):
        self.ledger = ledger
        self.file = ledger.base / "limits.bin"
        self.probe = probe
        self.clock = clock
        self.cv = threading.Condition()
        self.serial = threading.Lock()
        self.task = threading.local()
        self.waiting = {}
        self.cancelled = False
        self.live = {}
        self.issue = ""
        self.settings = defaults()
        if self.file.exists():
            self.settings.update(ledger.load(self.file))

    def persist(self):
        self.ledger.save(self.settings, self.file)

    def configure(self, x, models):
        with self.cv:
            c = self.settings
            keep, cap, mins = x["keep"], x["cap"], x["minutes"]
            if not all(type(v) is int for v in (keep, cap, mins)) or not (
                0 <= keep <= 99 and 1 <= mins <= 43200 and 0 <= cap <= 10**10
            ):
                raise ValueError(
                    "保留比例为 0–99%，周期为 1–43,200 分钟，预算为非负整数。"
                )
            if x["scope"] != "*" and x["scope"] not in models:
                raise ValueError("请选择现有的模型。")
            if x["on"] and not (x["official"] or cap):
                raise ValueError("请设置 Token 预算或开启 Codex 额度保护。")
            new = dict(
                c,
                on=x["on"] is True,
                official=x["official"] is True,
                keep=keep,
                minutes=mins,
                cap=cap,
                scope=x["scope"],
            )
            if (new["scope"], mins) != (c["scope"], c["minutes"]):
                new.update(start=0, spent=0)
            self.ledger.save(new, self.file)
            self.settings = new
            self.cv.notify_all()

    def refresh(self):
        try:
            trials.phase("正在核对 Codex 额度")
            live = self.probe()
        except Cancelled:
            raise
        except Exception:
            live = {}
        with self.cv:
            self.live = live
            self.issue = (
                ""
                if live
                else "无法读取五小时额度。请检查本机 Codex 登录、套餐和网络。"
            )
            return live

    def state(self):
        with self.cv:
            c = dict(self.settings)
            if self.clock() >= c["start"] + 60 * c["minutes"]:
                c.update(spent=0, start=0)
            return dict(
                config=c, live=self.live, issue=self.issue, waiting=self.waiting
            )

    def cancel(self, owner=None):
        with self.cv:
            if self.waiting and (
                owner is None or self.waiting.get("owner", "") == owner
            ):
                self.cancelled = True
                self.cv.notify_all()
                return True
            return False

    def _check(self, key, kind):
        while True:
            with self.cv:
                trials.check()
                if self.cancelled:
                    raise Cancelled("已取消等待，尚未开始的调用已停止。")
                c = self.settings
                if not c["on"]:
                    return None
                custom = c["cap"] and c["scope"] in ("*", key)
                official = kind == "codex" and c["official"]
                if not (custom or official):
                    return None
                now = self.clock()
                end = c["start"] + 60 * c["minutes"]
                if custom and c["spent"] >= c["cap"] and now < end:
                    self._wait("已用完本周期的自定 Token 预算", end)
                    continue
                if self.waiting.get("reason") == "已用完本周期的自定 Token 预算":
                    self.waiting = {}
            live = self.refresh() if official else {}
            with self.cv:
                if c is not self.settings or self.cancelled:
                    continue
                now = self.clock()
                if official:
                    w = live.get("five", {})
                    week = live.get("week", {})
                    if not w or w["reset"] <= now and w["used"] >= 100 - c["keep"]:
                        self._wait("正在等待读取新的 Codex 额度", now + 45)
                        continue
                    if week.get("used", 0) >= 100:
                        self._wait("Codex 周额度已用完", max(week["reset"], now + 45))
                        continue
                    if w["used"] >= 100 - c["keep"]:
                        self._wait("Codex 已到五小时保留线", w["reset"])
                        continue
                if custom and (not c["start"] or now >= end):
                    c.update(start=now, spent=0)
                    self.persist()
                return (custom, c["start"], live.get("five"))

    def _wait(self, reason, end):
        self.waiting = dict(
            reason=reason, until=end, owner=getattr(self.task, "id", "")
        )
        while not self.cancelled and end > self.clock():
            trials.check()
            if self.cv.wait(timeout=min(15, max(0.02, end - self.clock()))):
                break

    def run(self, key, kind, call, estimate):
        # Only calls that consume a protected budget must wait for prior usage.
        with self.cv:
            c = self.settings
            protected = c["on"] and (
                (kind == "codex" and c["official"])
                or (c["cap"] and c["scope"] in ("*", key))
            )
        if not protected:
            return call()
        with trials.claim(self.serial, "等待前一项受额度保护的任务结束"):
            with self.cv:
                self.cancelled = False
            try:
                ticket = self._check(key, kind)
            finally:
                with self.cv:
                    self.waiting = {}
            trials.check()
            text, tokens = call()
            if ticket:
                custom, start, before = ticket
                count = tokens if type(tokens) is int and tokens > 0 else estimate(text)
                after = self.refresh().get("five") if before and tokens else None
                with self.cv:
                    c = self.settings
                    if custom and c["start"] == start:
                        c["spent"] += count
                    if (
                        before
                        and after
                        and after["reset"] == before["reset"]
                        and after["used"] > before["used"]
                    ):
                        c["sampled"] += count
                        c["points"] += after["used"] - before["used"]
                    try:
                        self.persist()
                    except Exception:
                        self.ledger.warning = "本次用量未能写入磁盘。"
            return text, tokens
