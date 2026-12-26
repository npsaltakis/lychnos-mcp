"""Health of the computer Lychnos runs on."""

from __future__ import annotations

from pathlib import Path

from app.services.host_service import HostService, parse_wifi_signal
from tests.conftest import AUTH


def _write(root: Path, path: str, text: str) -> None:
    file = root / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8")


def _board(root: Path) -> None:
    _write(root, "proc/stat", "cpu  100 0 100 700 100 0 0 0 0 0\ncpu0 1 2 3 4\n")
    _write(root, "proc/meminfo", "MemTotal:        2048000 kB\nMemFree: 1 kB\nMemAvailable:    1024000 kB\n")
    _write(root, "proc/self/status", "Name:\tpython\nVmRSS:\t  102400 kB\n")
    _write(root, "proc/uptime", "3661.50 7000.00\n")
    _write(root, "proc/device-tree/model", "Test Board\x00")
    _write(root, "sys/class/thermal/thermal_zone0/temp", "30500\n")
    _write(root, "sys/class/thermal/thermal_zone1/temp", "41250\n")
    _write(root, "sys/class/thermal/thermal_zone2/temp", "0\n")


async def test_reads_the_board(tmp_path):
    _board(tmp_path)
    service = HostService(root=tmp_path, disk_paths=[tmp_path, tmp_path / "proc"], supported=True)

    first = await service.sample()
    assert first.available and first.model == "Test Board"
    assert first.temperature_c == 41.2  # the hottest sensor; the one at 0 is ignored
    assert first.cpu_percent is None  # needs two readings
    assert (first.memory_total_mb, first.memory_used_mb, first.app_memory_mb) == (2000, 1000, 100)
    assert first.uptime_s == 3661
    assert len(first.disks) == 1  # both folders are on the same disk
    assert 0 < first.disks[0].free_bytes <= first.disks[0].total_bytes

    # 200 more ticks, 150 of them idle
    _write(tmp_path, "proc/stat", "cpu  125 0 125 850 100 0 0 0 0 0\n")
    second = await service.sample()
    assert second.cpu_percent == 25
    assert second.cpu_history == [25]
    assert second.temperature_history == [41.2, 41.2]


async def test_missing_readings_are_none(tmp_path):
    status = await HostService(root=tmp_path, disk_paths=[tmp_path / "gone"], supported=True).sample()
    assert status.available
    assert status.temperature_c is None and status.cpu_percent is None and status.uptime_s is None
    assert status.memory_total_mb is None and status.disks == []


async def test_unsupported_system_stays_unavailable(tmp_path):
    service = HostService(root=tmp_path, supported=False)
    await service.start()
    await service.stop()
    assert service.status().available is False


def test_wifi_signal():
    assert parse_wifi_signal(" :40\n*:87\n :12\n") == 87
    assert parse_wifi_signal(" :40\n") is None
    assert parse_wifi_signal("") is None


def test_endpoint_needs_login(client):
    assert client.get("/api/system/host").status_code == 401
    body = client.get("/api/system/host", headers=AUTH).json()
    assert isinstance(body["available"], bool)
