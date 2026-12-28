"""Passes what the hub writes for the LED matrix on to the sketch: "OK" / "X", time and temperature."""
import time
from pathlib import Path

from arduino.app_utils import App, Bridge

RESULT = Path("/app/result.txt")  # "<OK|X> <number>", written by lychnos-matrix.service
INFO = Path("/app/info.txt")  # "<minute of the day> <temperature, 127 = unknown> <1 at night>"
KINDS = {"OK": 1, "X": 2}
RETRY_S = 5.0


def read(path: Path, max_age_s: float | None = None) -> str:
    try:
        if max_age_s is not None and time.time() - path.stat().st_mtime > max_age_s:
            return ""
        return path.read_text().strip()
    except OSError:
        return ""


def call(method: str, *args: int) -> bool:
    try:
        return bool(Bridge.call(method, *args, timeout=3))
    except Exception as error:  # the picture must go on
        print(f"{method}: the matrix did not answer: {error}", flush=True)
        return False


last_result = read(RESULT)  # whatever happened before the start is old news
last_info = ""
retry_at = 0.0
has_info = Path("/app/sketch/info.h").exists()  # the Arduino logo has no place for the time


def loop() -> None:
    global last_result, last_info, retry_at
    time.sleep(0.15)
    result = read(RESULT)
    if result != last_result:
        last_result = result
        kind = KINDS.get(result.split(" ")[0])
        if kind and call("show_result", kind):
            print(f"shown: {result}", flush=True)
    if has_info and time.monotonic() >= retry_at:
        info = read(INFO, max_age_s=120)
        if info and info != last_info:
            try:
                sent = call("set_info", *(int(part) for part in info.split(" ")))
            except ValueError:
                sent = False
            if sent:
                last_info = info
            else:
                retry_at = time.monotonic() + RETRY_S


App.run(user_loop=loop)
