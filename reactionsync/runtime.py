"""Cooperative cancellation for a desktop job, including its FFmpeg subprocess."""

import subprocess
from contextlib import contextmanager
from contextvars import ContextVar
from threading import Event, Lock


class Cancelled(Exception):
    pass


_current = ContextVar("current_job", default=None)


class Cancellation:
    def __init__(self):
        self.stopped = Event()
        self.lock = Lock()
        self.child = None

    @contextmanager
    def active(self):
        token = _current.set(self)
        try:
            checkpoint()
            yield
        finally:
            _current.reset(token)

    def cancel(self):
        self.stopped.set()
        with self.lock:
            if self.child is not None and self.child.poll() is None:
                self.child.terminate()


def checkpoint():
    job = _current.get()
    if job is not None and job.stopped.is_set():
        raise Cancelled("合成已取消")


@contextmanager
def subprocess_for_job(args, **kwargs):
    job = _current.get()
    checkpoint()
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    with subprocess.Popen(args, creationflags=flags, **kwargs) as proc:
        if job is not None:
            with job.lock:
                job.child = proc
                if job.stopped.is_set():
                    proc.terminate()
        try:
            yield proc
        except BaseException:
            if proc.poll() is None:
                proc.terminate()
            raise
        finally:
            if job is not None:
                with job.lock:
                    job.child = None
                checkpoint()
