"""Local usage totals and encrypted, per-conversation text records."""

import contextlib
import contextvars
import datetime
import re
import threading
import uuid

import limits
import trials

_capture = contextvars.ContextVar("usage", default=None)


def estimate(text):
    # A consistent comparison basis, not a provider tokenizer.
    n = len(re.findall(r"[\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff]", text))
    return n + (len(text) - n + 3) // 4


def reported(usage):
    if not isinstance(usage, dict):
        return None

    def count(k):
        n = usage.get(k)
        return n if type(n) is int and n > 0 else 0

    return (
        count("total_tokens")
        or count("input_tokens")
        + count("output_tokens")
        + count("cache_creation_input_tokens")
        + count("cache_read_input_tokens")
        or count("prompt_tokens") + count("completion_tokens")
        or None
    )


def savings(rows, reference):
    other = overhead = 0
    for key, parts in rows.items():
        for role, value in parts.items():
            if role in ("回答", "备用"):
                if key != reference:
                    other += value["equivalent"] - value.get("extra", 0)
                else:
                    overhead += value.get("extra", 0)
            elif key == reference:
                overhead += value["equivalent"]
    return {"other": other, "overhead": overhead, "net": other - overhead}


def measured(fn, model, messages, classification):
    context = _capture.get()
    if not context:
        return fn(model, messages, classification=classification)
    ledger, key, purpose, extra = context
    size = sum(estimate(m["content"]) for m in messages)
    try:
        text, tokens = ledger.gate.run(
            key,
            model.get("kind"),
            lambda: fn(model, messages, classification=classification),
            lambda answer: size + estimate(answer),
        )
        if not isinstance(text, str) or not text.strip():
            raise ValueError("服务没有返回有效文字。")
    except limits.Cancelled:
        raise
    except Exception:
        trials.check()
        ledger.record(key, model, purpose, 0, None, True)
        raise
    ledger.record(key, model, purpose, size + estimate(text), tokens, False, extra)
    return text, tokens


class Ledger:
    def __init__(self, path, load, save):
        self.base = path.parent / (path.stem + "-activity")
        self.load, self.save = load, save
        self.lock = threading.RLock()
        self.stats = self.base / "usage.bin"
        self.warning = ""
        self.gate = limits.Gate(self)

    @contextlib.contextmanager
    def track(self, key, purpose, extra=0):
        token = _capture.set((self, key, purpose, extra))
        try:
            yield
        finally:
            _capture.reset(token)

    def totals(self):
        with self.lock:
            return self.load(self.stats) if self.stats.exists() else {}

    def record(self, key, model, purpose, estimate_count, tokens, failed, extra=0):
        # Failure to persist metrics must not cause a model to be called again.
        try:
            with self.lock:
                stats = self.totals()
                row = stats.setdefault(key, {}).setdefault(
                    purpose,
                    {
                        "name": model["name"],
                        "calls": 0,
                        "failed": 0,
                        "actual": 0,
                        "reported": 0,
                        "estimated": 0,
                        "equivalent": 0,
                    },
                )
                row["calls"] += 1
                if failed:
                    row["failed"] += 1
                elif type(tokens) is int and tokens > 0:
                    row["actual"] += tokens
                    row["reported"] += 1
                else:
                    row["estimated"] += estimate_count
                row["equivalent"] += estimate_count
                row["extra"] = row.get("extra", 0) + max(0, min(extra, estimate_count))
                self.save(stats, self.stats)
        except Exception:  # noqa: BLE001 - preserve paid answers if local storage fails
            self.warning = "未能保存用量。请检查本机存储空间。"

    def path(self, key):
        if not re.fullmatch("[0-9a-f]{32}", key):
            raise ValueError("请选择已有对话。")
        return self.base / ("chat-" + key + ".bin")

    def history(self, action, key="", data=None):
        with self.lock:
            if action == "list":
                rows = []
                for p in self.base.glob("chat-*.bin"):
                    try:
                        rec = self.load(p)
                        rows.append({k: rec[k] for k in ("key", "title", "date")})
                    except Exception:  # noqa: BLE001 - keep other conversations readable
                        self.warning = "部分历史记录读取失败，已保留原文件。"
                return sorted(rows, key=lambda r: r["date"], reverse=True)
            new = action == "save" and not key
            if new:
                key = uuid.uuid4().hex
            p = self.path(key)
            if action == "delete":
                p.unlink(missing_ok=True)
                return True
            if not new and not p.exists():
                raise ValueError("此对话已不存在。")
            rec = self.load(p) if p.exists() else {"key": key}
            if action == "open":
                return rec
            if action == "save":
                fields = [
                    "q",
                    "a",
                    "id",
                    "name",
                    "ok",
                    "route",
                    "extra",
                    "cat",
                    "isolated",
                    "handoff",
                    "connection",
                    "museChoice",
                    "usage",
                    "drafts",
                    "turns",
                    "readout",
                    "place",
                ]
                rec["turns"] = [{k: t[k] for k in fields if k in t} for t in data]
                title = data[0].get("readout") or data[0]["q"]
                rec.setdefault("title", " ".join(title.split())[:48])
                rec["date"] = datetime.datetime.now().isoformat(timespec="seconds")
            elif action == "rename" and str(data).strip():
                rec["title"] = str(data).strip()[:64]
            else:
                raise ValueError("名称不能为空。")
            self.save(rec, p)
            return {"key": key, "title": rec["title"]}
