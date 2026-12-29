"""Presence: is anyone home? Decided by whether the phones are on the home Wi-Fi.

Every minute Lychnos pokes each address of the local network with one tiny UDP packet (so the
computer asks "who has this address?" on the LAN) and then reads the computer's neighbour table
(Windows: Get-NetNeighbor, Linux: ip neigh). A phone counts as home while its MAC address answers.
Phones put Wi-Fi to sleep, so someone counts as away only after ``away_after_min`` minutes
without an answer.

A sleeping phone (seen on an Android phone) can take 5+ seconds to answer the ARP lookup and ignores
ICMP ping, so a phone that is not "reachable" gets a stronger check: a wake-up packet to mDNS
(5353), a TCP connect (a refusal also proves the phone is there) and a second look at the
neighbour table. Before "everyone left" switches the lights off, the missing phones are checked
again a few times over about a minute.

Who was home is remembered across restarts. After a restart (or a power cut) a phone that was home
gets the full ``away_after_min`` to answer, so a phone that happens to be asleep is not mistaken for
someone who left and then "arrived", which would switch the lights on in the middle of the night.

Actions (both optional):
- the last person leaves → switch every light off
- the first person arrives → switch the lights on or run a scene (optionally only when it is dark)
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import socket
import subprocess
import sys
import time
from datetime import datetime, timedelta
from typing import Literal, Protocol

from pydantic import BaseModel, Field, field_validator

from app.core.net import local_subnet_ips
from app.core.errors import AppError
from app.domain.models import Availability, BatchResult, CommandOutcome, SetPower, utcnow
from app.persistence.repositories import ActivityRepository, SettingsRepository
from app.services.device_service import DeviceService
from app.services.events import EventBus, EventType
from app.services.scene_service import SceneService
from app.services.sun import sun_event

log = logging.getLogger(__name__)

SETTINGS_KEY = "presence"
STATE_KEY = "presence_state"  # who was home, to survive a restart
CLOCK_JUMP = timedelta(seconds=5)  # boards without a clock battery jump when the time is synced after boot
SOURCE = "presence"
TICK_S = 60.0
SWEEP_EVERY = timedelta(minutes=10)
MISSING_SWEEP_AFTER = timedelta(minutes=3)  # unseen this long: its IP may have changed, sweep again
CONFIRM_TRIES = 5  # extra checks before "everyone left" acts
CONFIRM_WAIT_S = 20.0
PROBE_WAIT_S = 6.0  # a sleeping phone can take 5+ s to answer the ARP lookup
WAKE_PORTS = (9, 5353)  # discard + mDNS: phones (Android and iPhone) wake their Wi-Fi for mDNS
TCP_PORTS = (62078, 80)  # closed ports on Android, lockdown on iPhone; any answer (even "refused") means the phone is there
_MAC_RE = re.compile(r"^([0-9a-f]{2}:){5}[0-9a-f]{2}$")
# Windows: run powershell/ping without flashing a console window every minute.
_NO_WINDOW: dict = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
PRESENT_STATES = {"reachable"}  # "probe"/"delay" only mean the PC is still asking


def normalize_mac(value: str) -> str:
    hexes = re.sub(r"[^0-9a-fA-F]", "", value).lower()
    if len(hexes) != 12:
        return value.strip().lower()
    return ":".join(hexes[i : i + 2] for i in range(0, 12, 2))


class Person(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    mac: str

    @field_validator("mac")
    @classmethod
    def _mac(cls, value: str) -> str:
        mac = normalize_mac(value)
        if not _MAC_RE.match(mac):
            raise ValueError("MAC address must look like aa:bb:cc:dd:ee:ff")
        return mac


class PresenceSettings(BaseModel):
    enabled: bool = False
    people: list[Person] = Field(default_factory=list, max_length=10)
    away_after_min: int = Field(15, ge=3, le=120)
    on_leave: Literal["nothing", "all_off"] = "all_off"
    on_arrive: Literal["nothing", "all_on", "scene"] = "nothing"
    arrive_scene_id: str | None = None
    arrive_only_dark: bool = True


class PersonStatus(BaseModel):
    name: str
    mac: str
    home: bool
    last_seen: datetime | None
    since: datetime | None = None  # when this person last arrived / left (as far as Lychnos saw)
    ip: str | None


class PresenceStatus(BaseModel):
    settings: PresenceSettings
    anyone_home: bool | None
    people: list[PersonStatus]


class Neighbor(BaseModel):
    ip: str
    mac: str
    state: str


class NeighborScanner(Protocol):
    async def ping(self, ip: str) -> bool: ...
    async def probe(self, ips: list[str]) -> None: ...
    async def neighbors(self) -> list[Neighbor]: ...
    def subnet_ips(self) -> list[str]: ...


class SystemScanner:
    """Uses ping and the operating system's ARP / neighbour table."""

    async def ping(self, ip: str) -> bool:
        """Is the phone at ``ip`` there? ICMP ping, TCP connect and the neighbour table, together.

        A sleeping phone ignores ping and answers ARP only after several seconds, so a refused
        TCP connect or a "reachable" neighbour entry after the wait count as well.
        """
        self._send_udp([ip])
        results = await asyncio.gather(self._icmp(ip), *(self._tcp(ip, p) for p in TCP_PORTS))
        if any(results):
            return True
        try:
            rows = await self.neighbors()
        except (OSError, TimeoutError, ValueError):
            return False
        return any(n.ip == ip and n.state in PRESENT_STATES for n in rows)

    @staticmethod
    async def _tcp(ip: str, port: int) -> bool:
        try:
            _, writer = await asyncio.wait_for(asyncio.open_connection(ip, port), timeout=4)
        except ConnectionRefusedError:
            return True  # the phone itself answered "nothing here"
        except (OSError, TimeoutError):
            return False
        writer.close()
        return True

    @staticmethod
    def _send_udp(ips: list[str]) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setblocking(False)
        try:
            for ip in ips:
                for port in WAKE_PORTS:
                    try:
                        sock.sendto(b"", (ip, port))  # only the ARP lookup / wake-up matters
                    except OSError:
                        pass
        finally:
            sock.close()

    @staticmethod
    async def _icmp(ip: str) -> bool:
        """Two pings, 1.5 s each: a sleeping phone may take a moment to wake its Wi-Fi."""
        if sys.platform == "win32":
            cmd = ["ping", "-n", "2", "-w", "1500", ip]
        else:
            cmd = ["ping", "-c", "2", "-W", "2", ip]
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL, **_NO_WINDOW
            )
            out, _ = await asyncio.wait_for(proc.communicate(), timeout=10)
        except (OSError, TimeoutError):
            return False
        # Windows ping exits 0 on "Destination host unreachable" too: require a TTL in a reply line.
        return proc.returncode == 0 and b"TTL=" in out.upper()

    async def probe(self, ips: list[str]) -> None:
        self._send_udp(ips)
        await asyncio.sleep(PROBE_WAIT_S)

    async def neighbors(self) -> list[Neighbor]:
        if sys.platform == "win32":
            cmd = [
                "powershell", "-NoProfile", "-NonInteractive", "-Command",
                "Get-NetNeighbor -AddressFamily IPv4 | Select-Object IPAddress,LinkLayerAddress,"
                "@{n='State';e={\"$($_.State)\"}} | ConvertTo-Json -Compress",
            ]
        else:
            cmd = ["ip", "-j", "-4", "neigh"]
        proc = await asyncio.create_subprocess_exec(
            *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL, **_NO_WINDOW
        )
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=15)
        data = json.loads(out.decode(errors="replace") or "[]")
        if isinstance(data, dict):
            data = [data]
        result = []
        for row in data:
            if sys.platform == "win32":
                ip, mac, state = row.get("IPAddress"), row.get("LinkLayerAddress"), row.get("State", "")
            else:
                ip, mac = row.get("dst"), row.get("lladdr")
                state = (row.get("state") or [""])[0]
            if ip and mac and normalize_mac(mac) != "00:00:00:00:00:00":
                result.append(Neighbor(ip=ip, mac=normalize_mac(mac), state=str(state).lower()))
        return result

    def subnet_ips(self) -> list[str]:
        return local_subnet_ips()


# Lights that did not obey are tried again when they answer, for this long after leaving / arriving.
RETRY_OFF_FOR = timedelta(hours=12)
RETRY_ON_FOR = timedelta(minutes=5)


class PresenceService:
    def __init__(
        self,
        settings_repo: SettingsRepository,
        devices: DeviceService,
        scenes: SceneService,
        bus: EventBus,
        location_getter,
        scanner: NeighborScanner | None = None,
        *,
        tick_s: float = TICK_S,
        confirm_wait_s: float = CONFIRM_WAIT_S,
        activity: ActivityRepository | None = None,
    ) -> None:
        self._activity = activity
        self._confirm_wait_s = confirm_wait_s
        self._repo = settings_repo
        self._devices = devices
        self._scenes = scenes
        self._bus = bus
        self._location = location_getter
        self._scanner = scanner or SystemScanner()
        self._tick_s = tick_s
        self._settings = PresenceSettings()
        self._last_seen: dict[str, datetime] = {}
        self._ip: dict[str, str] = {}
        self._person_home: dict[str, bool] = {}
        self._since: dict[str, datetime] = {}
        self._anyone_home: bool | None = None
        self._last_sweep: datetime | None = None
        self._assumed_home: dict[str, datetime] = {}  # after a restart: home until this moment
        self._learn_until: datetime | None = None
        self._saved: dict | None = None
        self._unfinished: set[str] = set()  # lights that did not obey the last leave / arrive
        self._unfinished_on = False
        self._unfinished_until: datetime | None = None
        self._task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        raw = await self._repo.get(SETTINGS_KEY)
        if raw:
            self._settings = PresenceSettings.model_validate(raw)
        await self.restore(utcnow())
        self._task = asyncio.create_task(self._loop(), name="presence")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass

    async def restore(self, now: datetime) -> None:
        """Continue from what was known before the restart."""
        state = await self._repo.get(STATE_KEY)
        if not self._settings.enabled or not isinstance(state, dict):
            return
        known = {p.mac: state[p.mac] for p in self._settings.people if isinstance(state.get(p.mac), dict)}
        if len(known) < len(self._settings.people) or not known:
            return
        for mac, row in known.items():
            self._person_home[mac] = bool(row.get("home"))
            if row.get("since"):
                self._since[mac] = datetime.fromisoformat(row["since"])
            if row.get("ip"):
                self._ip[mac] = row["ip"]
            if row.get("home"):
                self._assumed_home[mac] = now + timedelta(minutes=self._settings.away_after_min)
        self._anyone_home = any(self._person_home[mac] for mac in known)
        self._saved = state

    async def _save(self) -> None:
        """Store who is home; written only when it changes."""
        state = {
            p.mac: {
                "home": self._person_home.get(p.mac, False),
                "since": since.isoformat() if (since := self._since.get(p.mac)) else None,
                "ip": self._ip.get(p.mac),
            }
            for p in self._settings.people
        }
        if state != self._saved:
            await self._repo.set(STATE_KEY, state)
            self._saved = state

    def shift_clock(self, jump: timedelta) -> None:
        """The computer's clock was corrected: no time really passed, so move the timers with it."""
        self._last_seen = {m: t + jump for m, t in self._last_seen.items()}
        self._assumed_home = {m: t + jump for m, t in self._assumed_home.items()}
        if self._learn_until is not None:
            self._learn_until += jump
        self._last_sweep = None

    # ------------------------------------------------------------------ API

    def status(self, now: datetime | None = None) -> PresenceStatus:
        now = now or utcnow()
        people = [
            PersonStatus(
                name=p.name, mac=p.mac, home=self._is_home(p.mac, now),
                last_seen=self._last_seen.get(p.mac), since=self._since.get(p.mac), ip=self._ip.get(p.mac),
            )
            for p in self._settings.people
        ]
        return PresenceStatus(settings=self._settings, anyone_home=self._anyone_home, people=people)

    def anyone_home(self) -> bool | None:
        """True / False, or None when presence is off or has not been measured yet."""
        if not self._settings.enabled or not self._settings.people:
            return None
        return self._anyone_home

    async def update(self, settings: PresenceSettings) -> PresenceStatus:
        if settings.on_arrive == "scene":
            if not settings.arrive_scene_id:
                from app.core.errors import InvalidCommandError

                raise InvalidCommandError("Choose the scene to run on arrival")
            await self._scenes.get(settings.arrive_scene_id)
        await self._repo.set(SETTINGS_KEY, settings.model_dump())
        self._settings = settings
        self._anyone_home = None  # re-learn without firing actions
        self._learn_until = None
        await self._repo.set(STATE_KEY, None)
        self._saved = None
        self._last_sweep = None
        self._bus.publish(EventType.AUTOMATIONS_CHANGED)
        return self.status()

    async def network(self) -> list[Neighbor]:
        """Devices currently on the LAN, to help pick the phone's MAC address."""
        await self._scanner.probe(self._scanner.subnet_ips())
        rows = await self._scanner.neighbors()
        return sorted(
            (n for n in rows if n.state in PRESENT_STATES | {"stale"}),
            key=lambda n: tuple(int(x) for x in n.ip.split(".")),
        )

    # ------------------------------------------------------------------ loop

    async def _loop(self) -> None:
        first = True
        wall, mono = utcnow(), time.monotonic()
        while True:
            # First check soon after start, so the status is not "unknown" for a whole minute
            await asyncio.sleep(min(5.0, self._tick_s) if first else self._tick_s)
            first = False
            wall_now, mono_now = utcnow(), time.monotonic()
            jump = (wall_now - wall) - timedelta(seconds=mono_now - mono)
            wall, mono = wall_now, mono_now
            if abs(jump) > CLOCK_JUMP:
                log.info("presence: clock corrected", extra={"ctx": {"seconds": round(jump.total_seconds())}})
                self.shift_clock(jump)
            if not self._settings.enabled or not self._settings.people:
                continue
            try:
                await self.scan(utcnow())
            except Exception:
                log.exception("presence scan failed")

    async def scan(self, now: datetime) -> None:
        macs = {p.mac for p in self._settings.people}
        missing = any(
            m not in self._ip or now - self._last_seen.get(m, now) >= MISSING_SWEEP_AFTER for m in macs
        )
        if self._last_sweep is None or now - self._last_sweep >= SWEEP_EVERY or missing:
            targets = self._scanner.subnet_ips()
            self._last_sweep = now
        else:
            targets = [self._ip[m] for m in macs if m in self._ip]
        await self._scanner.probe(targets)
        seen: set[str] = set()
        for n in await self._scanner.neighbors():
            if n.mac in macs:
                self._ip[n.mac] = n.ip
                if n.state in PRESENT_STATES:
                    seen.add(n.mac)
        for mac in macs - seen:  # not answered yet: a ping to its address also counts as home
            ip = self._ip.get(mac)
            if ip and await self._scanner.ping(ip):
                seen.add(mac)
        for mac in seen:
            self._last_seen[mac] = now
            self._assumed_home.pop(mac, None)
        if self._anyone_home and not any(self._is_home(m, now) for m in macs):
            await self._confirm_away(macs, now)
        await self.evaluate(now)

    async def _confirm_away(self, macs: set[str], now: datetime) -> None:
        """Everyone looks gone: check the phones a few more times before acting on it."""
        for attempt in range(CONFIRM_TRIES):
            if attempt:
                await asyncio.sleep(self._confirm_wait_s)
            for mac in macs:
                ip = self._ip.get(mac)
                if ip and await self._scanner.ping(ip):
                    log.info("presence: phone answered the final check", extra={"ctx": {"mac": mac, "try": attempt + 1}})
                    self._last_seen[mac] = now
                    return

    def _is_home(self, mac: str, now: datetime) -> bool:
        if (until := self._assumed_home.get(mac)) is not None and now < until:
            return True
        seen = self._last_seen.get(mac)
        return seen is not None and now - seen < timedelta(minutes=self._settings.away_after_min)

    async def evaluate(self, now: datetime) -> None:
        if self._anyone_home is None and not any(self._is_home(p.mac, now) for p in self._settings.people):
            # Nothing known yet: a sleeping phone is not an empty home, give it time to answer
            if self._learn_until is None:
                self._learn_until = now + timedelta(minutes=self._settings.away_after_min)
            if now < self._learn_until:
                return
        for p in self._settings.people:
            here = self._is_home(p.mac, now)
            if (was := self._person_home.get(p.mac)) != here:
                self._person_home[p.mac] = here
                # Leaving counts from the last moment the phone was seen
                self._since[p.mac] = now if here else (self._last_seen.get(p.mac) or now)
                if was is not None and self._anyone_home is not None:  # not on the first reading
                    await self._log_person(p, here, now)
        home = any(self._is_home(p.mac, now) for p in self._settings.people)
        before = self._anyone_home
        self._anyone_home = home
        await self._save()
        if before == home:
            await self._retry_unfinished(now)
        if before is None or before == home:
            return  # first reading after start/change: learn only, do nothing
        log.info("presence changed", extra={"ctx": {"anyone_home": home}})
        self._bus.publish(EventType.AUTOMATIONS_CHANGED)
        s = self._settings
        self._unfinished = set()
        batch: BatchResult | None = None
        if not home and s.on_leave == "all_off":
            batch = await self._switch_all(False, now)
        elif home and s.on_arrive != "nothing" and (not s.arrive_only_dark or self._is_dark(now)):
            if s.on_arrive == "scene" and s.arrive_scene_id:
                batch = await self._scenes.activate(s.arrive_scene_id, source=SOURCE)
            elif s.on_arrive == "all_on":
                batch = await self._switch_all(True, now)
        self._announce(home, batch, now)

    def _announce(self, home: bool, batch: BatchResult | None, now: datetime) -> None:
        """Tell the notifications who is home and which lights did (not) confirm."""
        results = batch.results if batch else []
        lights = {r.device_id for r in results}
        problems = {r.device_id for r in results if r.outcome is not CommandOutcome.CONFIRMED}
        self._bus.publish(EventType.PRESENCE_CHANGED, {
            "home": home,
            "people": [p.name for p in self._settings.people if self._is_home(p.mac, now)],
            "lights": len(lights),
            "problems": sorted(problems),
        })

    async def _log_person(self, person: Person, home: bool, now: datetime) -> None:
        """Note in the change log who arrived, or left and when their phone was last seen."""
        if self._activity is None:
            return
        seen = self._last_seen.get(person.mac)  # unknown when it left while Lychnos was restarting
        command = "arrived" if home else f"left {seen.isoformat()}" if seen else "left"
        try:
            await self._activity.add(
                ts=now, source=SOURCE, device_id=None, device_name=person.name, command=command, outcome="observed"
            )
        except Exception:  # the lights matter more than the log
            log.exception("activity log write failed")
            return
        self._bus.publish(EventType.ACTIVITY_ADDED)

    async def _switch_all(self, on: bool, now: datetime) -> BatchResult:
        batch = await self._devices.execute_on_group(SetPower(on=on), room_id=None, source=SOURCE)
        self._unfinished = {r.device_id for r in batch.results if r.outcome is CommandOutcome.FAILED}
        self._unfinished_on = on
        self._unfinished_until = now + (RETRY_ON_FOR if on else RETRY_OFF_FOR)
        return batch

    async def _retry_unfinished(self, now: datetime) -> None:
        """A light was unreachable when everyone left (or arrived): finish the job once it answers."""
        if not self._unfinished:
            return
        if self._unfinished_until is None or now >= self._unfinished_until:
            self._unfinished = set()
            return
        for device_id in list(self._unfinished):
            try:
                runtime = self._devices.get_view(device_id).runtime
                if runtime.availability is not Availability.ONLINE:
                    continue  # DeviceService keeps looking for it
                if runtime.state.power is not self._unfinished_on:
                    result = await self._devices.execute(
                        device_id, SetPower(on=self._unfinished_on), source=SOURCE
                    )
                    if result.outcome is CommandOutcome.FAILED:
                        continue
                    if not self._unfinished_on and result.outcome is CommandOutcome.CONFIRMED:
                        self._bus.publish(EventType.PRESENCE_CHANGED, {"home": False, "late_off": device_id})
            except AppError:
                pass  # the light was removed meanwhile
            self._unfinished.discard(device_id)

    def _is_dark(self, now: datetime) -> bool:
        loc = self._location()
        local = now.astimezone()
        if loc is None:
            return local.hour >= 18 or local.hour < 7
        rise = sun_event(local.date(), loc.latitude, loc.longitude, "sunrise")
        sset = sun_event(local.date(), loc.latitude, loc.longitude, "sunset")
        if rise is None or sset is None:
            return False
        return now < rise or now >= sset - timedelta(minutes=30)
