"""Telegram commands: only the owner's chat is obeyed; on/off/brightness/scenes/status work."""

import json
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from app.services.host_service import DiskStatus, HostStatus
from app.services.telegram_bot import _hours, domain_lines, host_lines
from tests.conftest import AUTH, register_all


def _power(client: TestClient, device_id: str) -> bool | None:
    return client.get(f"/api/devices/{device_id}", headers=AUTH).json()["runtime"]["state"]["power"]


def test_text_commands(client: TestClient) -> None:
    ids = register_all(client)
    bot = client.app.state.telegram_bot
    desk = ids["Desk Bar"]

    reply, _ = client.portal.call(bot.handle_text, "/off")
    assert "Έσβησαν: όλα τα φώτα" in reply and _power(client, desk) is False
    reply, _ = client.portal.call(bot.handle_text, "Άναψε desk")
    assert "Desk Bar" in reply and _power(client, desk) is True
    reply, _ = client.portal.call(bot.handle_text, "30% desk bar")
    assert client.get(f"/api/devices/{desk}", headers=AUTH).json()["runtime"]["state"]["brightness"] == 30
    reply, _ = client.portal.call(bot.handle_text, "κατάσταση")
    assert "Desk Bar: αναμμένο 30%" in reply
    reply, _ = client.portal.call(bot.handle_text, "άναψε κουζίνα")
    assert "Δεν βρήκα" in reply
    reply, kb = client.portal.call(bot.handle_text, "καλημέρα")
    assert "Δεν το κατάλαβα" in reply and kb is not None

    client.post("/api/scenes", json={"name": "Ταινία", "actions": [
        {"device_id": desk, "power": True, "brightness": 15}]}, headers=AUTH)
    reply, _ = client.portal.call(bot.handle_text, "σκηνή ταινια")
    assert "Ταινία" in reply and reply.startswith("✅")
    reply, kb = client.portal.call(bot.handle_text, "/scenes")
    assert kb["inline_keyboard"][0][0]["text"] == "🎬 Ταινία"
    log = client.get("/api/activity?limit=50", headers=AUTH).json()
    assert any(e["source"].startswith("telegram") for e in log)


def test_status_includes_the_board(client: TestClient) -> None:
    register_all(client)
    bot = client.app.state.telegram_bot
    host = client.app.state.host_service
    host._status = HostStatus()  # not a Linux board: lights only
    reply, _ = client.portal.call(bot.handle_text, "status")
    assert "Desk Bar" in reply and "CPU" not in reply

    host._status = HostStatus(
        available=True, model="Board", temperature_c=30.2, cpu_percent=0, memory_total_mb=1740, memory_used_mb=630,
        disks=[DiskStatus(path="/", total_bytes=10 * 1024**3, free_bytes=int(3.5 * 1024**3))],
        wifi_signal=89, uptime_s=86400 + 16 * 3600,
    )
    reply, _ = client.portal.call(bot.handle_text, "κατάσταση")
    for part in ("Desk Bar", "Board", "30,2°C", "CPU: 0%", "0,6 / 1,7 GB (36%)", "3,5 GB", "Wi-Fi: 89%", "1 μέρα 16 ώ."):
        assert part in reply


def test_status_shows_hours_on(client: TestClient) -> None:
    desk = register_all(client)["Desk Bar"]
    now = datetime.now().astimezone()
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    repo = client.app.state.usage_service._repo
    # On for 90 minutes yesterday; today's figure depends on the clock, so only its presence is checked
    client.portal.call(repo.add, desk, midnight - timedelta(hours=5), True)
    client.portal.call(repo.add, desk, midnight - timedelta(hours=3, minutes=30), False)
    reply, _ = client.portal.call(client.app.state.telegram_bot.handle_text, "status")
    lines = reply.splitlines()
    row = lines[next(i for i, line in enumerate(lines) if "Desk Bar" in line) + 1]
    assert "σήμερα" in row and row.endswith("χθες 1 ώ. 30 λ.")


def test_domain_list(client: TestClient, tmp_path: Path) -> None:
    register_all(client)
    bot = client.app.state.telegram_bot
    bot._domains_dir = tmp_path  # no watcher here: the command does not exist
    reply, kb = client.portal.call(bot.handle_text, "domains")
    assert "Δεν το κατάλαβα" in reply and "domain" not in reply and len(kb["inline_keyboard"]) == 2

    (tmp_path / "domains.json").write_text(json.dumps([
        {"name": "late.example", "manual": True, "expires": "2099-05-02"},
        {"name": "first.example", "manual": False, "expires": "2098-01-01T00:00:00Z"},
        {"name": "unknown.example", "manual": True, "expires": None},
    ]))
    (tmp_path / "state.json").write_text(json.dumps({"first.example": {"expires": "2099-01-01T05:00:00Z"}}))
    reply, _ = client.portal.call(bot.handle_text, "λίστα με όλα τα Domain πότε λήγουν")
    lines = reply.splitlines()
    assert "first.example: 01/01/2099" in lines[1]  # the looked-up date wins over the list
    assert "late.example: 02/05/2099" in lines[2] and "άγνωστη" in lines[3]
    _, kb = client.portal.call(bot.handle_text, "menu")
    assert kb["inline_keyboard"][-1][0]["callback_data"] == "domains"
    (tmp_path / "domains.json").write_text("not json")
    assert "Δεν υπάρχουν" in client.portal.call(bot.handle_text, "domains")[0]


def test_domain_lines_show_urgency() -> None:
    day = date(2027, 4, 1)
    dates = {"a": day - timedelta(days=1), "b": day, "c": day + timedelta(days=1), "d": day + timedelta(days=20), "e": day + timedelta(days=99)}
    text = [line.split(": ")[0][0] + line[line.index("("):] for line in domain_lines(dates, day)]
    assert text == ["🔴(έληξε)", "🔴(σήμερα)", "🔴(1 μέρα)", "🟡(20 μέρες)", "🟢(99 μέρες)"]


def test_hours_are_rounded_to_minutes() -> None:
    assert [_hours(h) for h in (0, 0.25, 1.999, 5.2, 24)] == ["0 λ.", "15 λ.", "2 ώ.", "5 ώ. 12 λ.", "24 ώ."]


def test_missing_board_readings_are_left_out() -> None:
    assert host_lines(HostStatus(available=True)) == []
    assert host_lines(HostStatus(available=True, uptime_s=59 * 60)) == ["", "🖥 Υπολογιστής", "⏱ Ανοιχτή: 59 λ."]


def test_poll_obeys_only_the_owner(client: TestClient) -> None:
    ids = register_all(client)
    desk = ids["Desk Bar"]
    client.portal.call(client.app.state.telegram_bot.handle_text, "on")
    sent: list[tuple[str, dict]] = []
    updates = [
        {"update_id": 10, "message": {"chat": {"id": 999}, "text": "off"}},  # stranger
        {"update_id": 11, "message": {"chat": {"id": 42}, "text": "/status"}},
        {"update_id": 12, "callback_query": {"id": "q1", "data": "off", "message": {"chat": {"id": 42}}}},
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/getUpdates"):
            return httpx.Response(200, json={"ok": True, "result": updates})
        sent.append((request.url.path.rsplit("/", 1)[-1], json.loads(request.content)))
        return httpx.Response(200, json={"ok": True, "result": {}})

    bot = client.app.state.telegram_bot
    bot._http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    client.portal.call(bot.poll_once, "123:T", "42", 0)

    messages = [body for method, body in sent if method == "sendMessage"]
    assert len(messages) == 2 and all(m["chat_id"] == "42" for m in messages)
    assert "Desk Bar" in messages[0]["text"]
    assert _power(client, desk) is False  # only the owner's "off" button counted
    assert bot._offset == 13
