"""Tells the LED matrix to show "OK" or "X" when the hub writes a new result file."""
import time
from pathlib import Path

from arduino.app_utils import App, Bridge

SIGNAL = Path("/app/result.txt")  # "<OK|X> <number>", written by lychnos-matrix.service
KINDS = {"OK": 1, "X": 2}


def read() -> str:
    try:
        return SIGNAL.read_text().strip()
    except OSError:
        return ""


last = read()  # whatever happened before the start is old news


def loop() -> None:
    global last
    time.sleep(0.1)
    now = read()
    if now == last:
        return
    last = now
    kind = KINDS.get(now.split(" ")[0])
    if kind:
        try:
            Bridge.call("show_result", kind, timeout=3)
            print(f"shown: {now}", flush=True)
        except Exception as error:  # the picture must go on
            print(f"matrix did not answer: {error}", flush=True)


App.run(user_loop=loop)
