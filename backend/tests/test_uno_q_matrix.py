"""The LED matrix extra for the Arduino UNO Q: what it shows for each log entry."""

import importlib.util
import sqlite3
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
