"""Watches the Lychnos log and tells the LED matrix how each change of a light went.

Reads the database only. The matrix apps pick up the file and show "OK" or "X".
"""
import os
import sqlite3
import sys
import time
from pathlib import Path

DB = Path.home() / ".local/share/SmartHomeControl/smarthome.db"
APPS = [Path.home() / "ArduinoApps" / name for name in ("christmas-tree", "arduino-logo")]
KINDS = {"confirmed": "OK", "observed": "OK", "failed": "X", "mismatch": "X"}
HOLD_S = 3.0  # as long as the matrix shows it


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


def show(kind: str, apps: list[Path]) -> None:
    for app in apps:
        if app.is_dir():
            tmp = app / "result.tmp"
            tmp.write_text(f"{kind} {time.time_ns()}")
            os.replace(tmp, app / "result.txt")


def main() -> None:
    last: int | None = None
    failed_at = float("-inf")
    broken = False
    while True:
        try:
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
            broken = False
        except (sqlite3.Error, OSError) as error:
            if not broken:
                print(f"waiting: {error}", file=sys.stderr, flush=True)
            broken = True
            time.sleep(2)
        time.sleep(0.3)


if __name__ == "__main__":
    main()
