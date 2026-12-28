"""The LED matrix extra for the Arduino UNO Q: what it shows for each log entry."""

import importlib.util
import sqlite3
import time
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[2] / "extras" / "uno-q-matrix" / "lychnos_matrix.py"
spec = importlib.util.spec_from_file_location("lychnos_matrix", SCRIPT)
matrix = importlib.util.module_from_spec(spec)
spec.loader.exec_module(matrix)


@pytest.mark.parametrize(
    ("entries", "shown"),
    [
        ([("confirmed", "a"), ("confirmed", "b")], "OK"),
        ([("observed", "a")], "OK"),
        ([("confirmed", "a"), ("failed", "b")], "X"),
        ([("mismatch", "a")], "X"),
        ([("unconfirmed", "a"), ("offline", "b"), ("online", "b")], None),
        ([("observed", None)], None),  # a person who left or arrived
    ],
)
def test_what_the_matrix_shows(tmp_path, entries, shown):
    db = tmp_path / "test.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE activity (id INTEGER PRIMARY KEY AUTOINCREMENT, outcome TEXT, device_id TEXT)")
    conn.execute("INSERT INTO activity (outcome, device_id) VALUES ('failed', 'old')")
    conn.commit()
    last = matrix.newest(db)
    conn.executemany("INSERT INTO activity (outcome, device_id) VALUES (?, ?)", entries)
    conn.commit()
    conn.close()
    assert matrix.result_since(db, last)[1] == shown


def test_result_goes_only_to_installed_apps(tmp_path):
    app = tmp_path / "app"
    app.mkdir()
    matrix.show("OK", [app, tmp_path / "missing"])
    assert (app / "result.txt").read_text().startswith("OK ")
    assert not (tmp_path / "missing").exists()


@pytest.mark.parametrize(
    ("hour", "minute", "temperature", "line"),
    [
        (17, 45, 11.4, "1065 11 0"),
        (0, 5, -0.6, "5 -1 1"),
        (21, 59, 11.5, "1319 12 0"),
        (22, 0, None, "1320 127 1"),
        (6, 59, -12.0, "419 -12 1"),
        (7, 0, 0.0, "420 0 0"),
    ],
)
def test_time_and_temperature_line(hour, minute, temperature, line):
    now = time.struct_time((2026, 12, 28, hour, minute, 0, 0, 362, 0))
    assert matrix.info_line(now, temperature) == line


def test_a_write_is_noticed_without_opening_the_database(tmp_path):
    db = tmp_path / "test.db"
    before = matrix.changed_at(db)  # missing files are fine
    db.write_bytes(b"x")
    created = matrix.changed_at(db)
    (tmp_path / "test.db-wal").write_bytes(b"y")
    assert len({before, created, matrix.changed_at(db)}) == 3


def test_no_temperature_without_a_location(tmp_path):
    db = tmp_path / "test.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE settings (key TEXT, value TEXT)")
    conn.commit()
    assert matrix.fetch_temperature(db) is None
    conn.execute("INSERT INTO settings VALUES ('location', '{\"latitude\": 0, \"longitude\": 0, \"label\": \"\"}')")
    conn.commit()
    conn.close()
    assert matrix.fetch_temperature(db) is None
