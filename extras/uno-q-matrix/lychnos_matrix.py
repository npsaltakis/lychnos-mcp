"""Feeds the LED matrix from Lychnos: how each change of a light went, the time and the outdoor temperature.

Reads the database only. The matrix apps pick up the files it writes.
"""
import json
import math
import os
import sqlite3
import sys
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

DB = Path.home() / ".local/share/SmartHomeControl/smarthome.db"
APPS = [Path.home() / "ArduinoApps" / name for name in ("christmas-tree", "clock", "arduino-logo")]
KINDS = {"confirmed": "OK", "observed": "OK", "failed": "X", "mismatch": "X"}
HOLD_S = 3.0  # as long as the matrix shows it

CLOCK_SYNCED = Path("/run/systemd/timesync/synchronized")  # a board without a battery starts with the wrong time
NIGHT_FROM, NIGHT_TO = 22, 7  # hours in which the matrix is dimmed
WEATHER_URL = "https://api.open-meteo.com/v1/forecast"  # the same source as the dashboard
WEATHER_S, WEATHER_RETRY_S, WEATHER_VALID_S = 30 * 60, 5 * 60, 2 * 3600
NO_TEMPERATURE = 127


def query(db: Path, sql: str, *args: object) -> list[tuple]:
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=2)
    try:
        return conn.execute(sql, args).fetchall()
    finally:
        conn.close()


def newest(db: Path) -> int:
    return query(db, "SELECT COALESCE(MAX(id), 0) FROM activity")[0][0]


def result_since(db: Path, last: int) -> tuple[int, str | None]:
    """The newest id and what to show for the entries after `last`; a failure wins."""
    rows = query(db, "SELECT id, outcome FROM activity WHERE id > ? AND device_id IS NOT NULL ORDER BY id", last)
    kinds = {KINDS.get(outcome) for _, outcome in rows}
    kind = "X" if "X" in kinds else "OK" if "OK" in kinds else None
    return (rows[-1][0] if rows else last), kind


def changed_at(db: Path) -> tuple[int, ...]:
    """Changes whenever something was written, so the database is opened only then."""
    stamps = []
    for path in (db, db.with_name(db.name + "-wal")):
        try:
            stat = path.stat()
            stamps += [stat.st_ino, stat.st_mtime_ns, stat.st_size]
        except OSError:
            stamps.append(0)
    return tuple(stamps)


def write(name: str, text: str, apps: list[Path]) -> None:
    for app in apps:
        if app.is_dir():
            tmp = app / f"{name}.tmp"
            tmp.write_text(text)
            os.replace(tmp, app / name)


def show(kind: str, apps: list[Path]) -> None:
    write("result.txt", f"{kind} {time.time_ns()}", apps)


# ------------------------------------------------------------------ time and temperature


def info_line(now: time.struct_time, temperature: float | None) -> str:
    night = now.tm_hour >= NIGHT_FROM or now.tm_hour < NIGHT_TO
    shown = NO_TEMPERATURE if temperature is None else math.floor(temperature + 0.5)
    return f"{now.tm_hour * 60 + now.tm_min} {shown} {int(night)}"


def fetch_temperature(db: Path) -> float | None:
    """The temperature now at the location set in Lychnos; None if none is set."""
    rows = query(db, "SELECT value FROM settings WHERE key = 'location'")
    place = json.loads(rows[0][0]) if rows else None
    if not place or (place["latitude"] == 0 and place["longitude"] == 0):
        return None
    params = {"latitude": place["latitude"], "longitude": place["longitude"], "current": "temperature_2m"}
    with urllib.request.urlopen(f"{WEATHER_URL}?{urllib.parse.urlencode(params)}", timeout=15) as response:
        return float(json.load(response)["current"]["temperature_2m"])


def clock_loop() -> None:
    temperature: float | None = None
    read_at = next_at = float("-inf")
    while True:
        try:
            now = time.monotonic()
            if now >= next_at:
                next_at = now + WEATHER_RETRY_S
                try:
                    temperature = fetch_temperature(DB)
                    read_at, next_at = now, now + WEATHER_S
                except Exception as error:
                    print(f"no temperature: {type(error).__name__}", file=sys.stderr, flush=True)
            if now - read_at > WEATHER_VALID_S:
                temperature = None
            if CLOCK_SYNCED.exists():
                write("info.txt", info_line(time.localtime(), temperature), APPS)
        except OSError as error:
            print(f"cannot write the time: {error}", file=sys.stderr, flush=True)
        time.sleep(60 - time.time() % 60 + 0.05)  # the start of the next minute


# ------------------------------------------------------------------ results


def main() -> None:
    threading.Thread(target=clock_loop, daemon=True).start()
    last: int | None = None
    seen: tuple[int, ...] = ()
    failed_at = float("-inf")
    broken = False
    while True:
        try:
            stamp = changed_at(DB)
            if last is None or stamp != seen:
                top = newest(DB)
                if last is None or top < last:  # first look, or an older backup was restored
                    last = top
                elif top > last:
                    last, kind = result_since(DB, last)
                    last = max(last, top)
                    now = time.monotonic()
                    if kind == "X":
                        failed_at = now
                    if kind == "X" or (kind == "OK" and now - failed_at >= HOLD_S):
                        show(kind, APPS)
                seen = stamp
            broken = False
        except (sqlite3.Error, OSError) as error:
            if not broken:
                print(f"waiting: {error}", file=sys.stderr, flush=True)
            broken = True
            time.sleep(2)
        time.sleep(0.3)


if __name__ == "__main__":
    main()
