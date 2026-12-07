"""Restarts the backend when its event loop freezes or its startup never finishes.

A thread of its own asks the event loop every few seconds to answer. If the loop does not answer
within ``stall_s``, or startup has not finished within ``startup_s``, the process starts a fresh copy
of itself and exits. Task Scheduler only restarts a backend that exits, not one that hangs; this
covers the hang (seen after Windows resumed from hibernation, with Bluetooth not ready yet).
"""

from __future__ import annotations

import asyncio
import logging
import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable

log = logging.getLogger(__name__)

STALL_S = 60.0
STARTUP_S = 180.0
INTERVAL_S = 5.0


class LoopWatchdog:
    def __init__(
        self,
        loop: asyncio.AbstractEventLoop,
        on_stall: Callable[[str], None] | None = None,
        *,
        stall_s: float = STALL_S,
        startup_s: float = STARTUP_S,
        interval_s: float = INTERVAL_S,
    ) -> None:
        self._loop = loop
        self._on_stall = on_stall or restart_process
        self._stall_s = stall_s
        self._startup_s = startup_s
        self._interval_s = interval_s
        self._started = threading.Event()
        self._stopped = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="loop-watchdog", daemon=True)
        self._thread.start()

    def mark_started(self) -> None:
        """Startup finished: from now on only a frozen loop counts."""
        self._started.set()

    def stop(self) -> None:
        self._stopped.set()

    def _run(self) -> None:
        began = time.monotonic()
        while not self._stopped.is_set():
            answered = threading.Event()
            try:
                self._loop.call_soon_threadsafe(answered.set)
            except RuntimeError:  # the loop is closed: the backend is shutting down
                return
            if not answered.wait(self._stall_s):
                if not self._stopped.is_set():
                    self._on_stall(f"event loop did not answer for {self._stall_s:.0f} s")
                return
            if not self._started.is_set() and time.monotonic() - began > self._startup_s:
                if not self._stopped.is_set():
                    self._on_stall(f"startup did not finish within {self._startup_s:.0f} s")
                return
            self._stopped.wait(self._interval_s)


def restart_process(reason: str) -> None:
    """Start a fresh backend with the same command line, then exit this one at once."""
    log.critical("backend stuck, restarting", extra={"ctx": {"reason": reason}})
    for handler in logging.getLogger().handlers:
        try:
            handler.flush()
        except Exception:  # noqa: BLE001 - best effort before exiting
            pass
    cmd = [sys.executable, *sys.orig_argv[1:]]
    kwargs: dict = {
        "cwd": os.getcwd(),
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "close_fds": True,
    }
    if sys.platform == "win32":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
        try:  # outlive this process even if Task Scheduler runs it in a job
            subprocess.Popen(cmd, creationflags=flags | subprocess.CREATE_BREAKAWAY_FROM_JOB, **kwargs)
        except OSError:
            subprocess.Popen(cmd, creationflags=flags, **kwargs)
    else:
        subprocess.Popen(cmd, start_new_session=True, **kwargs)
    os._exit(3)
