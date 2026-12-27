"""Windows process lifetime for the optional, application-owned Ollama server."""

import os
import subprocess

import win32con
import win32event
import win32job
import win32process


class LocalServer:
    def __init__(self, executable):
        # Assign a suspended process before it can start any model workers.
        # An already-running user's server never enters this job.
        self.job = win32job.CreateJobObject(None, "")
        info_class = win32job.JobObjectExtendedLimitInformation
        info = win32job.QueryInformationJobObject(self.job, info_class)
        info["BasicLimitInformation"]["LimitFlags"] |= (
            win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        )
        win32job.SetInformationJobObject(self.job, info_class, info)
        flags = (
            subprocess.CREATE_NO_WINDOW
            | win32con.CREATE_UNICODE_ENVIRONMENT
            | win32process.CREATE_SUSPENDED
        )
        env = dict(os.environ, OLLAMA_HOST="127.0.0.1:11434", OLLAMA_NO_CLOUD="1")
        env.setdefault("OLLAMA_MAX_LOADED_MODELS", "1")
        self.process, thread, self.pid, _ = win32process.CreateProcess(
            executable,
            subprocess.list2cmdline([executable, "serve"]),
            None,
            None,
            False,
            flags,
            env,
            None,
            win32process.STARTUPINFO(),
        )
        try:
            win32job.AssignProcessToJobObject(self.job, self.process)
            win32process.ResumeThread(thread)
        except Exception:
            win32process.TerminateProcess(self.process, 1)
            self.close()
            raise
        finally:
            thread.Close()

    def running(self):
        return (
            self.job is not None
            and win32event.WaitForSingleObject(self.process, 0)
            == win32event.WAIT_TIMEOUT
        )

    def close(self):
        if self.job is not None:
            self.job.Close()
            self.job = None
            win32event.WaitForSingleObject(self.process, 3000)
            self.process.Close()
