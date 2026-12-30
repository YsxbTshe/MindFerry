"""Cancellable routing trials. No preview input, output or credentials are persisted."""

import contextlib
import contextvars
import http.client
import socket
import subprocess as sp
import threading
import time
import urllib.request as urlrequest
import uuid

_active = contextvars.ContextVar("routing_trial", default=None)


class Cancelled(ValueError):
    """Never retry a cancelled request or use it to produce a rule-based result."""


class Trial:
    def __init__(self, gate, timeout):
        self.id = "trial-" + uuid.uuid4().hex
        self.gate = gate
        self.timeout = timeout
        self.stop = threading.Event()
        self.done = threading.Event()
        self.lock = threading.RLock()
        self.abort = None
        self.state = "running"
        self.phase = "正在检查分配表"
        self.result = None
        self.started = time.monotonic()
        self.sent = False

    def check(self):
        if self.stop.is_set():
            raise Cancelled("试分已停止。")

    @contextlib.contextmanager
    def interrupt(self, abort):
        # Register under the same lock used by stop, before sending any data.
        with self.lock:
            self.check()
            self.abort = abort
        try:
            yield
        finally:
            with self.lock:
                self.abort = None

    def cancel(self, state="cancelled"):
        with self.lock:
            if self.state != "running":
                return
            self.state = state
            self.stop.set()
            if self.abort:
                with contextlib.suppress(OSError, RuntimeError):
                    self.abort()
        # Match only this trial. A normal chat may be waiting on the same model.
        self.gate.cancel(self.id)

    def waiting(self):
        wait = self.gate.state()["waiting"]
        return wait if wait.get("owner") == self.id else {}

    def watch(self):
        # Pause the provider deadline during deliberate quota waits.
        remaining = self.timeout
        last = time.monotonic()
        while not self.done.wait(min(0.25, max(0.01, remaining))):
            if self.stop.is_set():
                return
            now = time.monotonic()
            if not self.waiting():
                remaining -= now - last
            last = now
            if remaining <= 0:
                self.cancel("timeout")
                return

    def perform(self, fn):
        token = _active.set(self)
        self.gate.task.id = self.id
        try:
            self.check()
            result = fn()
            with self.lock:
                if not self.stop.is_set():
                    self.state = "done"
                    self.result = result
        except Cancelled:
            self.cancel()
        except Exception:  # noqa: BLE001 - never expose provider error text or credentials
            with self.lock:
                if not self.stop.is_set():
                    self.state = "done"
                    self.result = {
                        "error": "试分未完成，请检查模型连接，或改用本地试分。"
                    }
        finally:
            _active.reset(token)
            self.gate.task.id = ""
            self.done.set()

    def status(self):
        wait = self.waiting()
        with self.lock:
            status = {
                "state": self.state,
                "sent": self.sent,
                "phase": self.phase,
                "elapsed": int(time.monotonic() - self.started),
                "timeout": self.timeout,
                "waiting": wait,
            }
            if self.state == "done":
                status["result"] = self.result
            return status


class Manager:
    """One preview pane per bridge. Older replies cannot overwrite a new trial."""

    def __init__(self, gate, timeout=60):
        self.gate = gate
        self.timeout = timeout
        self.lock = threading.Lock()
        self.active = None

    def start(self, fn):
        trial = Trial(self.gate, self.timeout)
        with self.lock:
            previous = self.active
            self.active = trial
        if previous:
            previous.cancel()
        threading.Thread(
            target=trial.perform, args=(fn,), name="MindFerry-preview", daemon=True
        ).start()
        threading.Thread(
            target=trial.watch, name="MindFerry-preview-timeout", daemon=True
        ).start()
        return {"ticket": trial.id}

    def status(self, ticket, stop=False):
        with self.lock:
            trial = self.active
            if not trial or trial.id != ticket:
                return {"state": "cancelled"}
        if stop:
            trial.cancel()
        result = trial.status()
        if result["state"] != "running":
            with self.lock:
                if self.active is trial:
                    self.active = None
        return result

    def close(self):
        with self.lock:
            trial, self.active = self.active, None
        if trial:
            trial.cancel()


def check():
    if trial := _active.get():
        trial.check()


def phase(message, *, sent=False):
    if trial := _active.get():
        with trial.lock:
            trial.check()
            trial.phase = message
            if sent:
                trial.sent = True


def sleep(seconds):
    if trial := _active.get():
        trial.stop.wait(seconds)
        trial.check()
    else:
        time.sleep(seconds)


@contextlib.contextmanager
def claim(lock, message, timeout=-1):
    trial = _active.get()
    if not trial:
        acquired = lock.acquire(timeout=timeout)
    else:
        phase(message)
        end = time.monotonic() + timeout if timeout >= 0 else None
        acquired = False
        while end is None or time.monotonic() < end:
            trial.check()
            if lock.acquire(timeout=0.1):
                acquired = True
                break
    if not acquired:
        raise ValueError("等待上一项任务超时，请稍后再试。")
    try:
        check()
        yield
    finally:
        lock.release()


def run_client(args, *, input, timeout, **kwargs):
    """Only interrupt the CLI instance launched by this preview."""
    trial = _active.get()
    if not trial:
        return sp.run(
            args,
            check=False,
            input=input,
            capture_output=True,
            timeout=timeout,
            **kwargs,
        )
    import win32job

    phase("正在启动本机分类客户端")
    with sp.Popen(
        args, stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.PIPE, **kwargs
    ) as proc:
        job = None
        try:
            # The CLI reads the question from stdin only after job assignment.
            # Never use process names to find or terminate model processes.
            try:
                job = win32job.CreateJobObject(None, "")
                win32job.AssignProcessToJobObject(job, proc._handle)
            except win32job.error:
                if job is not None:
                    job.Close()
                job = None

            def abort():
                if job is not None:
                    try:
                        win32job.TerminateJobObject(job, 1)
                        return
                    except win32job.error:
                        pass
                proc.kill()

            with trial.interrupt(abort):
                phase("正在等待分类客户端返回", sent=True)
                out, err = proc.communicate(input, timeout=timeout)
                trial.check()
                return sp.CompletedProcess(args, proc.returncode, out, err)
        finally:
            if proc.poll() is None:
                if job is not None:
                    with contextlib.suppress(win32job.error):
                        win32job.TerminateJobObject(job, 1)
                proc.kill()
            if job is not None:
                job.Close()


@contextlib.contextmanager
def network():
    """Keep an interrupt handle while urllib reads headers *and* the response body."""
    trial = _active.get()
    if not trial:
        yield ()
        return
    phase("正在连接分类服务")
    channel = None

    def abort():
        if channel is not None:
            channel.shutdown(socket.SHUT_RDWR)

    class Connection:
        def connect(self):
            nonlocal channel
            trial.check()
            super().connect()
            channel = self.sock
            trial.check()

        def send(self, data):
            # Never send a queued request after a cancellation during DNS/TLS.
            phase("正在等待分类服务返回", sent=True)
            return super().send(data)

    class Plain(Connection, http.client.HTTPConnection):
        pass

    class Secure(Connection, http.client.HTTPSConnection):
        pass

    class HTTPHandler(urlrequest.HTTPHandler):
        def http_open(self, req):
            return self.do_open(Plain, req)

    class HTTPSHandler(urlrequest.HTTPSHandler):
        def https_open(self, req):
            return self.do_open(Secure, req, context=self._context)

    with trial.interrupt(abort):
        yield (HTTPHandler(), HTTPSHandler())
