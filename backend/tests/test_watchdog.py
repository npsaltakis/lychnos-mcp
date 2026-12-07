"""A frozen event loop must not take the backend down: the BLE scan runs on its own thread and
a watchdog restarts the process when the loop stops answering."""

import asyncio
import threading
import time
from collections.abc import Callable

import pytest

from app.core.watchdog import LoopWatchdog
from app.services import scale_service
from app.services.scale_service import bleak_scan


# ------------------------------------------------------------------ BLE scan thread


async def test_scan_delivers_advertisements_on_the_backend_loop() -> None:
    received: list[tuple[str, str]] = []

    async def session(emit, started, stop) -> None:  # type: ignore[no-untyped-def]
        started()
        emit("AA:BB", "eufy T9130", {}, {})
        await stop.wait()

    def callback(address: str, name: str, *_: object) -> None:
        received.append((address, threading.current_thread().name))

    task = asyncio.create_task(bleak_scan(callback, session=session, start_timeout=2))
    for _ in range(100):
        if received:
            break
        await asyncio.sleep(0.01)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert received == [("AA:BB", threading.current_thread().name)]
    scale_service._scan_thread.join(2)  # type: ignore[union-attr]
    assert not scale_service._scan_thread.is_alive()  # type: ignore[union-attr]


async def test_scanner_that_hangs_does_not_freeze_the_loop() -> None:
    release = threading.Event()

    async def session(emit, started, stop) -> None:  # type: ignore[no-untyped-def]
        release.wait(10)  # a blocking WinRT call that never returns

    ticks = 0

    async def ticker() -> None:
        nonlocal ticks
        while True:
            await asyncio.sleep(0.01)
            ticks += 1

    tick_task = asyncio.create_task(ticker())
    try:
        with pytest.raises(TimeoutError):
            await bleak_scan(lambda *a: None, session=session, start_timeout=0.3)
        assert ticks > 5  # the loop kept running while the scanner was stuck
        with pytest.raises(RuntimeError, match="still stuck"):
            await bleak_scan(lambda *a: None, session=session, start_timeout=0.3)
    finally:
        tick_task.cancel()
        release.set()
        scale_service._scan_thread.join(2)  # type: ignore[union-attr]


async def test_scanner_error_is_raised() -> None:
    async def session(emit, started, stop) -> None:  # type: ignore[no-untyped-def]
        raise OSError("No Bluetooth adapter found")

    with pytest.raises(OSError, match="No Bluetooth adapter"):
        await bleak_scan(lambda *a: None, session=session, start_timeout=2)


# ------------------------------------------------------------------ loop watchdog


def _run_loop_in_thread() -> tuple[asyncio.AbstractEventLoop, threading.Thread]:
    loop = asyncio.new_event_loop()
    thread = threading.Thread(target=loop.run_forever, daemon=True)
    thread.start()
    return loop, thread


def _stop_loop(loop: asyncio.AbstractEventLoop, thread: threading.Thread) -> None:
    loop.call_soon_threadsafe(loop.stop)
    thread.join(2)
    loop.close()


def _wait(predicate: Callable[[], bool], timeout: float = 3) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(0.01)
    return False


def test_watchdog_fires_when_the_loop_freezes() -> None:
    loop, thread = _run_loop_in_thread()
    reasons: list[str] = []
    dog = LoopWatchdog(loop, reasons.append, stall_s=0.2, startup_s=60, interval_s=0.02)
    dog.mark_started()
    dog.start()
    loop.call_soon_threadsafe(time.sleep, 0.6)  # blocks the loop
    assert _wait(lambda: bool(reasons))
    assert "did not answer" in reasons[0]
    _stop_loop(loop, thread)


def test_watchdog_fires_when_startup_never_finishes() -> None:
    loop, thread = _run_loop_in_thread()
    reasons: list[str] = []
    dog = LoopWatchdog(loop, reasons.append, stall_s=1, startup_s=0.1, interval_s=0.02)
    dog.start()
    assert _wait(lambda: bool(reasons))
    assert "startup did not finish" in reasons[0]
    _stop_loop(loop, thread)


def test_watchdog_quiet_on_a_healthy_loop_and_after_stop() -> None:
    loop, thread = _run_loop_in_thread()
    reasons: list[str] = []
    dog = LoopWatchdog(loop, reasons.append, stall_s=0.2, startup_s=0.3, interval_s=0.02)
    dog.start()
    dog.mark_started()
    time.sleep(0.6)
    assert reasons == []
    dog.stop()
    loop.call_soon_threadsafe(time.sleep, 0.5)
    time.sleep(0.7)
    assert reasons == []
    _stop_loop(loop, thread)
