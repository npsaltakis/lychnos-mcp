"""Health of the computer Lychnos runs on: temperature, CPU, memory, disks, Wi-Fi, uptime.

Meant for small always-on Linux boards, so the dashboard can show how the board is doing without any
other tool. Everything is read from /proc and /sys (read-only); the Wi-Fi signal comes from ``nmcli``
when it is installed. On other systems, or when a reading is missing, the value is simply None.
"""

from __future__ import annotations

import asyncio
import logging
import os
import shutil
import sys
from collections import deque
from pathlib import Path

from pydantic import BaseModel, Field

log = logging.getLogger(__name__)

TICK_S = 30.0
FIRST_TICK_S = 3.0  # CPU use needs two readings; do not wait half a minute for the second one
KEEP = 120  # one hour of history


class DiskStatus(BaseModel):
    path: str
    total_bytes: int
    free_bytes: int


class HostStatus(BaseModel):
    available: bool = False
    model: str | None = None
    temperature_c: float | None = None
    cpu_percent: int | None = None
    memory_total_mb: int | None = None
    memory_used_mb: int | None = None
    app_memory_mb: int | None = None
    disks: list[DiskStatus] = Field(default_factory=list)
    wifi_signal: int | None = None
    uptime_s: int | None = None
    temperature_history: list[float] = Field(default_factory=list)
    cpu_history: list[int] = Field(default_factory=list)
    interval_s: float = TICK_S


def _read(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


class HostService:
    def __init__(
        self,
        *,
        root: Path = Path("/"),
        disk_paths: list[Path] | None = None,
        supported: bool | None = None,
        tick_s: float = TICK_S,
    ) -> None:
        self._root = root
        self._disk_paths = disk_paths if disk_paths is not None else [Path("/"), Path.home()]
        self._supported = sys.platform == "linux" if supported is None else supported
        self._tick_s = tick_s
        self._cpu: tuple[int, int] | None = None  # (idle, total) of the previous reading
        self._temps: deque[float] = deque(maxlen=KEEP)
        self._cpus: deque[int] = deque(maxlen=KEEP)
        self._status = HostStatus(interval_s=tick_s)
        self._task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        if self._supported:
            self._task = asyncio.create_task(self._loop(), name="host")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass

    def status(self) -> HostStatus:
        return self._status

    async def _loop(self) -> None:
        first = True
        while True:
            try:
                await self.sample()
            except Exception:
                log.exception("reading the host status failed")
            await asyncio.sleep(min(FIRST_TICK_S, self._tick_s) if first else self._tick_s)
            first = False

    async def sample(self) -> HostStatus:
        status = await asyncio.to_thread(self._read_all)
        status.wifi_signal = await self._wifi_signal()
        self._status = status
        return status

    # ------------------------------------------------------------------ readings

    def _read_all(self) -> HostStatus:
        cpu = self._cpu_percent()
        temp = self._temperature()
        if cpu is not None:
            self._cpus.append(cpu)
        if temp is not None:
            self._temps.append(temp)
        memory = self._kb_fields("proc/meminfo")
        total, free = memory.get("MemTotal"), memory.get("MemAvailable")
        rss = self._kb_fields("proc/self/status").get("VmRSS")
        uptime = _read(self._root / "proc/uptime")
        model = _read(self._root / "proc/device-tree/model")
        return HostStatus(
            available=True,
            model=(model or "").replace("\x00", "").strip() or None,
            temperature_c=temp,
            cpu_percent=cpu,
            memory_total_mb=total // 1024 if total else None,
            memory_used_mb=(total - free) // 1024 if total and free is not None else None,
            app_memory_mb=rss // 1024 if rss else None,
            disks=self._disks(),
            uptime_s=int(float(uptime.split()[0])) if uptime else None,
            temperature_history=list(self._temps),
            cpu_history=list(self._cpus),
            interval_s=self._tick_s,
        )

    def _temperature(self) -> float | None:
        """The hottest sensor, in °C."""
        values = []
        for file in self._root.glob("sys/class/thermal/thermal_zone*/temp"):
            try:
                milli = int((_read(file) or "").strip())
            except ValueError:
                continue
            if 0 < milli < 150_000:  # a sleeping sensor reports 0 or nonsense
                values.append(milli)
        return round(max(values) / 1000, 1) if values else None

    def _cpu_percent(self) -> int | None:
        """CPU use since the previous reading (None on the first one)."""
        text = _read(self._root / "proc/stat")
        if not text or not text.startswith("cpu "):
            return None
        ticks = [int(x) for x in text.splitlines()[0].split()[1:9]]
        now = (ticks[3] + ticks[4], sum(ticks))
        before, self._cpu = self._cpu, now
        if before is None or now[1] <= before[1]:
            return None
        busy = 1 - (now[0] - before[0]) / (now[1] - before[1])
        return max(0, min(100, round(busy * 100)))

    def _kb_fields(self, path: str) -> dict[str, int]:
        """``Name:  123 kB`` lines."""
        fields = {}
        for line in (_read(self._root / path) or "").splitlines():
            parts = line.split()
            if len(parts) == 3 and parts[2] == "kB" and parts[1].isdigit():
                fields[parts[0].rstrip(":")] = int(parts[1])
        return fields

    def _disks(self) -> list[DiskStatus]:
        disks, seen = [], set()
        for path in self._disk_paths:
            try:
                device = os.stat(path).st_dev
                usage = shutil.disk_usage(path)
            except OSError:
                continue
            if device not in seen:  # the home folder is often on the same disk
                seen.add(device)
                disks.append(DiskStatus(path=str(path), total_bytes=usage.total, free_bytes=usage.free))
        return disks

    async def _wifi_signal(self) -> int | None:
        if not shutil.which("nmcli"):
            return None
        proc = None
        try:
            proc = await asyncio.create_subprocess_exec(
                "nmcli", "-t", "-f", "IN-USE,SIGNAL", "dev", "wifi", "list", "--rescan", "no",
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
            )
            out, _ = await asyncio.wait_for(proc.communicate(), timeout=5)
        except (OSError, TimeoutError):
            if proc is not None and proc.returncode is None:
                proc.kill()
            return None
        return parse_wifi_signal(out.decode(errors="replace"))


def parse_wifi_signal(text: str) -> int | None:
    """Signal (0-100) of the connected network, from ``nmcli -t -f IN-USE,SIGNAL``."""
    for line in text.splitlines():
        in_use, _, signal = line.partition(":")
        if in_use == "*" and signal.isdigit():
            return int(signal)
    return None
