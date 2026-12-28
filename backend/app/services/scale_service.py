"""Bathroom scales read over Bluetooth, locally, without any cloud.

Scales broadcast BLE advertisements while someone stands on them; nothing has to be paired. They
are found with the same "Search" as the lights (stand on the scale while it searches) and then
added. Only the final (locked) weight of each weighing is stored.

Supported formats:

* Eufy Smart Scale C20 (T9130), tested. Manufacturer data, after the 2-byte company id
  (really the first byte of the MAC):
      0-4 rest of the MAC · 5 0x00 · 6-9 scale clock (unix, LE) · 10 flags
      11 0x80 = final, 0x40 = stepped off · 12-13 weight in 1/100 kg (LE)
* Xiaomi Mi Body Composition Scale 2 (service data 0x181B) and Mi Smart Scale
  (service data 0x181D), from the published format (as used by openScale); not tested here.
"""

from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, tzinfo
from typing import Any, Coroutine, Literal

from pydantic import BaseModel, Field

from app.core.errors import CommandFailedError, NotFoundError
from app.domain.models import Weighing, utcnow
from app.persistence.repositories import SettingsRepository, WeighingRepository
from app.services.events import EventBus, EventType

log = logging.getLogger(__name__)

SETTINGS_KEY = "scale"
RETRY_S = 60.0
SCAN_START_TIMEOUT_S = 30.0  # the scanner must be listening by then, else it counts as stuck
SAME_WEIGHING_S = 120.0  # a second "final" packet within this window is the same weighing
XIAOMI_V2_UUID = "0000181b-0000-1000-8000-00805f9b34fb"
XIAOMI_V1_UUID = "0000181d-0000-1000-8000-00805f9b34fb"

# address, name, manufacturer data, service data
AdvCallback = Callable[[str, str, dict[int, bytes], dict[str, bytes]], None]
ScanFn = Callable[[AdvCallback], Awaitable[None]]


@dataclass(frozen=True)
class Reading:
    kg: float
    final: bool
    stepped_off: bool = False


# --------------------------------------------------------------------------- decoders


def parse_eufy(data: bytes) -> Reading | None:
    if len(data) < 14 or data[5] != 0:
        return None
    kg = int.from_bytes(data[12:14], "little") / 100
    if kg > 250:
        return None
    return Reading(kg=kg, final=bool(data[11] & 0x80) and kg > 0, stepped_off=bool(data[11] & 0x40))


# Kept for the C20 tests and callers that only have manufacturer data.
parse_advertisement = parse_eufy


def _xiaomi_kg(raw: int, lbs: bool, catty: bool) -> float:
    if lbs:
        return round(raw / 100 * 0.45359237, 2)
    if catty:
        return round(raw / 100 * 0.5, 2)
    return round(raw / 200, 2)


def parse_xiaomi_v2(data: bytes) -> Reading | None:
    """Mi Body Composition Scale 2: ctrl0 ctrl1 · date (7) · impedance (2) · weight (2)."""
    if len(data) < 13:
        return None
    ctrl0, ctrl1 = data[0], data[1]
    removed = bool(ctrl1 & 0x80)
    kg = _xiaomi_kg(int.from_bytes(data[11:13], "little"), bool(ctrl0 & 0x01), bool(ctrl1 & 0x40))
    return Reading(kg=kg, final=bool(ctrl1 & 0x20) and not removed and kg > 0, stepped_off=removed)


def parse_xiaomi_v1(data: bytes) -> Reading | None:
    """Mi Smart Scale (1st gen): ctrl · weight (2) · date..."""
    if len(data) < 3:
        return None
    ctrl = data[0]
    removed = bool(ctrl & 0x80)
    kg = _xiaomi_kg(int.from_bytes(data[1:3], "little"), bool(ctrl & 0x01), bool(ctrl & 0x10))
    return Reading(kg=kg, final=bool(ctrl & 0x20) and not removed and kg > 0, stepped_off=removed)


@dataclass(frozen=True)
class ScaleModel:
    key: str
    label: str
    decode: Callable[[str, dict[int, bytes], dict[str, bytes]], Reading | None]


def _eufy(name: str, mfr: dict[int, bytes], svc: dict[str, bytes]) -> Reading | None:
    if not name.lower().startswith("eufy t913"):
        return None
    return next((r for r in map(parse_eufy, mfr.values()) if r is not None), None)


def _xiaomi2(name: str, mfr: dict[int, bytes], svc: dict[str, bytes]) -> Reading | None:
    data = svc.get(XIAOMI_V2_UUID)
    return parse_xiaomi_v2(data) if data else None


def _xiaomi1(name: str, mfr: dict[int, bytes], svc: dict[str, bytes]) -> Reading | None:
    data = svc.get(XIAOMI_V1_UUID)
    return parse_xiaomi_v1(data) if data else None


MODELS: dict[str, ScaleModel] = {
    m.key: m
    for m in (
        ScaleModel("eufy_c20", "Eufy Smart Scale C20", _eufy),
        ScaleModel("xiaomi_body2", "Xiaomi Mi Body Composition Scale 2", _xiaomi2),
        ScaleModel("xiaomi_scale", "Xiaomi Mi Smart Scale", _xiaomi1),
    )
}


def identify(name: str, mfr: dict[int, bytes], svc: dict[str, bytes]) -> tuple[ScaleModel, Reading] | None:
    for model in MODELS.values():
        reading = model.decode(name, mfr, svc)
        if reading is not None:
            return model, reading
    return None


# --------------------------------------------------------------------------- daily report

MORNING_FROM_H = 4  # a weighing just after midnight belongs to the evening before, not to this morning


class DayWeight(BaseModel):
    """A day with its weighings. The first of the morning is the one that days and weeks are compared by."""

    day: date
    weighing: Weighing
    change: float | None = None  # since the previous day with a weighing
    others: list[Weighing] = Field(default_factory=list)  # the rest of the same day, by time


class WeekWeight(BaseModel):
    start: date  # Monday
    kg: float  # average of the days
    days: int
    change: float | None = None  # since the previous week with weighings


class WeightReport(BaseModel):
    days: list[DayWeight]  # newest first
    weeks: list[WeekWeight]  # newest first


def daily(weighings: list[Weighing], tz: tzinfo | None = None) -> list[DayWeight]:
    """The weighings by local day, oldest first. `tz` None = the computer's own time zone."""
    by_day: dict[date, list[Weighing]] = {}
    for w in sorted(weighings, key=lambda w: w.ts):
        by_day.setdefault(w.ts.astimezone(tz).date(), []).append(w)
    result: list[DayWeight] = []
    for day, rows in by_day.items():
        chosen = next((w for w in rows if w.ts.astimezone(tz).hour >= MORNING_FROM_H), rows[0])
        change = round(chosen.kg - result[-1].weighing.kg, 2) if result else None
        result.append(DayWeight(day=day, weighing=chosen, change=change, others=[w for w in rows if w is not chosen]))
    return result


def weekly(days: list[DayWeight]) -> list[WeekWeight]:
    """Average per week (Monday to Sunday), oldest first."""
    by_week: dict[date, list[float]] = {}
    for d in days:
        by_week.setdefault(d.day - timedelta(days=d.day.weekday()), []).append(d.weighing.kg)
    result: list[WeekWeight] = []
    for start, kgs in by_week.items():
        kg = round(sum(kgs) / len(kgs), 2)
        change = round(kg - result[-1].kg, 2) if result else None
        result.append(WeekWeight(start=start, kg=kg, days=len(kgs), change=change))
    return result


def report(weighings: list[Weighing], days: int, today: date, tz: tzinfo | None = None) -> WeightReport:
    """The last `days` days. Older weighings only serve as the starting point of the first change."""
    first = today - timedelta(days=days - 1)
    all_days = daily(weighings, tz)
    shown = [d for d in all_days if first <= d.day <= today]
    return WeightReport(days=shown[::-1], weeks=weekly(shown)[::-1])


# --------------------------------------------------------------------------- models


class ScaleEntry(BaseModel):
    address: str = Field(max_length=40)
    name: str = Field(max_length=60)
    model: str = Field(max_length=40)
    room_id: str | None = None


class ScaleSettings(BaseModel):
    scales: list[ScaleEntry] = Field(default_factory=list)


class ScaleView(ScaleEntry):
    model_label: str
    last_seen: datetime | None = None
    last_kg: float | None = None


class ScaleCandidate(BaseModel):
    address: str
    name: str
    model: str
    model_label: str
    kg: float | None = None


class ScaleStatus(BaseModel):
    scales: list[ScaleView]
    bluetooth: Literal["off", "listening", "unavailable"]
    error: str | None = None
    latest: Weighing | None = None


class AddScale(BaseModel):
    address: str = Field(max_length=40)
    name: str | None = Field(None, max_length=60)


class ScaleUpdate(BaseModel):
    """Only the fields that are sent are changed; room_id null = no room."""

    name: str | None = Field(None, min_length=1, max_length=60)
    room_id: str | None = None


ScanSession = Callable[[AdvCallback, Callable[[], None], asyncio.Event], Coroutine[Any, Any, None]]


async def _bleak_session(emit: AdvCallback, started: Callable[[], None], stop: asyncio.Event) -> None:
    """Runs on the scan thread: listen to BLE advertisements until ``stop`` is set."""
    from bleak import BleakScanner

    def on_adv(device: Any, adv: Any) -> None:
        emit(
            device.address, adv.local_name or device.name or "",
            dict(adv.manufacturer_data), {k.lower(): v for k, v in adv.service_data.items()},
        )

    async with BleakScanner(on_adv):
        started()
        await stop.wait()


_scan_thread: threading.Thread | None = None


async def bleak_scan(
    callback: AdvCallback,
    *,
    session: ScanSession = _bleak_session,
    start_timeout: float = SCAN_START_TIMEOUT_S,
) -> None:
    """Listen to BLE advertisements forever (raises if there is no Bluetooth adapter).

    The scanner runs on a thread of its own with its own event loop. Right after Windows resumes
    from hibernation the Bluetooth adapter may not be ready, and a WinRT call can then hang
    without ever returning; on the backend's loop that froze the whole backend before it opened
    its port. Here only the scale stops: a scanner that is not listening within ``start_timeout``
    raises, and no new one starts while the stuck thread is still alive.
    """
    global _scan_thread
    if _scan_thread is not None and _scan_thread.is_alive():
        raise RuntimeError("the previous Bluetooth scan is still stuck")

    main = asyncio.get_running_loop()
    loop = asyncio.new_event_loop()
    stop = asyncio.Event()
    started = asyncio.Event()
    done: asyncio.Future[None] = main.create_future()
    done.add_done_callback(lambda f: f.cancelled() or f.exception())  # never "not retrieved"

    def to_main(fn: Callable[..., object], *args: object) -> None:
        try:
            main.call_soon_threadsafe(fn, *args)
        except RuntimeError:  # the backend's loop is already closed
            pass

    def finish(exc: BaseException | None) -> None:
        if done.done():
            return
        if exc is None:
            done.set_result(None)
        else:
            done.set_exception(exc)

    def run() -> None:
        exc: BaseException | None = None
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(
                session(lambda *a: to_main(callback, *a), lambda: to_main(started.set), stop)
            )
        except BaseException as error:  # noqa: BLE001 - handed to the waiting coroutine
            exc = error
        finally:
            loop.close()
        to_main(finish, exc)

    thread = threading.Thread(target=run, name="ble-scan", daemon=True)
    _scan_thread = thread
    thread.start()
    try:
        waiter = asyncio.ensure_future(started.wait())
        await asyncio.wait({waiter, done}, timeout=start_timeout, return_when=asyncio.FIRST_COMPLETED)
        waiter.cancel()
        if not started.is_set() and not done.done():
            raise TimeoutError(f"the Bluetooth scanner did not start within {start_timeout:.0f} s")
        await done
    finally:
        try:
            loop.call_soon_threadsafe(stop.set)
        except RuntimeError:  # the scan thread already finished
            pass


@dataclass
class _Seen:
    name: str
    model: ScaleModel
    at: datetime
    kg: float | None


class ScaleService:
    def __init__(self, settings_repo: SettingsRepository, repo: WeighingRepository, bus: EventBus, scan: ScanFn | None = None) -> None:
        self._settings_repo = settings_repo
        self._repo = repo
        self._bus = bus
        self._scan = scan or bleak_scan
        self._settings = ScaleSettings()
        self._task: asyncio.Task[None] | None = None
        self._bluetooth: Literal["off", "listening", "unavailable"] = "off"
        self._error: str | None = None
        self._seen: dict[str, _Seen] = {}
        self._latest: Weighing | None = None
        self._stored: dict[str, Weighing] = {}  # last saved weighing of each scale, for after a restart
        self._last_final_at: dict[str, datetime] = {}
        self._discovering = 0
        self.room_exists: Callable[[str], Awaitable[bool]] | None = None
        self._tasks: set[asyncio.Task[None]] = set()

    async def start(self) -> None:
        raw = await self._settings_repo.get(SETTINGS_KEY)
        if isinstance(raw, dict):
            if raw.get("address"):  # first version: one scale, {"enabled", "address", "name"}
                raw = {"scales": [{"address": raw["address"], "name": raw.get("name") or "Ζυγαριά", "model": "eufy_c20"}]}
            self._settings = ScaleSettings.model_validate({"scales": raw.get("scales", [])})
        await self._load_latest()
        self._apply()

    async def _load_latest(self) -> None:
        self._latest = await self._repo.latest()
        self._stored = {}
        for s in self._settings.scales:
            if (weighing := await self._repo.latest(s.address)) is not None:
                self._stored[s.address] = weighing

    async def stop(self) -> None:
        await self._stop_scan()
        if self._tasks:
            await asyncio.gather(*list(self._tasks), return_exceptions=True)

    def status(self) -> ScaleStatus:
        views = []
        for s in self._settings.scales:
            seen = self._seen.get(s.address)
            stored = self._stored.get(s.address)
            at, kg = (seen.at, seen.kg) if seen else (None, None)
            if kg is None and stored is not None:
                at, kg = stored.ts, stored.kg
            model = MODELS.get(s.model)
            views.append(ScaleView(
                **s.model_dump(), model_label=model.label if model else s.model,
                last_seen=at, last_kg=kg,
            ))
        return ScaleStatus(scales=views, bluetooth=self._bluetooth, error=self._error, latest=self._latest)

    # ------------------------------------------------------------------ managing scales

    def _added(self, address: str) -> ScaleEntry | None:
        return next((s for s in self._settings.scales if s.address == address.upper()), None)

    async def _save(self) -> None:
        await self._settings_repo.set(SETTINGS_KEY, self._settings.model_dump())
        self._apply()
        self._bus.publish(EventType.WEIGHT_RECORDED, {"scales_changed": True})

    async def discover(self, timeout_s: float) -> list[ScaleCandidate]:
        """Listen for `timeout_s` and return scales that sent a reading and are not added yet."""
        started = utcnow()
        self._discovering += 1
        self._apply()
        try:
            await asyncio.sleep(timeout_s)
        finally:
            self._discovering -= 1
            if not self._settings.scales and not self._discovering:
                await self._stop_scan()
        if self._bluetooth == "unavailable":
            raise CommandFailedError(f"Bluetooth is not available: {self._error}", code="bluetooth_unavailable")
        return [
            ScaleCandidate(address=a, name=s.name or s.model.label, model=s.model.key, model_label=s.model.label, kg=s.kg)
            for a, s in self._seen.items()
            if s.at >= started - timedelta(seconds=60) and not self._added(a)
        ]

    async def add(self, body: AddScale) -> ScaleStatus:
        address = body.address.upper()
        if not self._added(address):
            seen = self._seen.get(address)
            if seen is None:
                raise NotFoundError("Scale not found; search again while standing on it", details={"address": address})
            self._settings.scales.append(ScaleEntry(address=address, name=body.name or seen.name or seen.model.label, model=seen.model.key))
            await self._save()
        return self.status()

    async def update(self, address: str, body: ScaleUpdate) -> ScaleStatus:
        entry = self._added(address)
        if entry is None:
            raise NotFoundError("Scale not found", details={"address": address})
        if body.name is not None:
            entry.name = body.name.strip()
        if "room_id" in body.model_fields_set:
            if body.room_id is not None and self.room_exists is not None and not await self.room_exists(body.room_id):
                raise NotFoundError("Room not found", details={"room_id": body.room_id})
            entry.room_id = body.room_id
        await self._save()
        return self.status()

    async def remove(self, address: str) -> ScaleStatus:
        if self._added(address) is None:
            raise NotFoundError("Scale not found", details={"address": address})
        self._settings.scales = [s for s in self._settings.scales if s.address != address.upper()]
        await self._save()
        return self.status()

    # ------------------------------------------------------------------ weighings

    async def weighings(self, days: int) -> list[Weighing]:
        return await self._repo.since(utcnow() - timedelta(days=days))

    async def report(self, days: int) -> WeightReport:
        now = utcnow()
        rows = await self._repo.since(now - timedelta(days=days * 2 + 1))
        return report(rows, days, now.astimezone().date())

    async def delete(self, weighing_id: int) -> bool:
        deleted = await self._repo.delete(weighing_id)
        if deleted:
            await self._load_latest()
            self._bus.publish(EventType.WEIGHT_RECORDED, {"deleted": weighing_id})
        return deleted

    # ------------------------------------------------------------------ scanning

    def _apply(self) -> None:
        wanted = bool(self._settings.scales) or self._discovering > 0
        if wanted and self._task is None:
            self._task = asyncio.create_task(self._loop(), name="scale")
        elif not wanted and self._task is not None:
            self._spawn(self._stop_scan())

    async def _stop_scan(self) -> None:
        if self._task is not None:
            task, self._task = self._task, None
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):
                pass
        self._bluetooth = "off"

    async def _loop(self) -> None:
        while True:
            try:
                self._bluetooth, self._error = "listening", None
                await self._scan(self.on_advertisement)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self._bluetooth, self._error = "unavailable", str(exc) or exc.__class__.__name__
                log.warning("scale bluetooth unavailable", extra={"ctx": {"error": self._error}})
            await asyncio.sleep(RETRY_S)

    def on_advertisement(
        self, address: str, name: str, manufacturer: dict[int, bytes], service_data: dict[str, bytes] | None = None,
        now: datetime | None = None,
    ) -> None:
        found = identify(name, manufacturer, service_data or {})
        if found is None:
            return
        model, reading = found
        address = address.upper()
        now = now or utcnow()
        previous = self._seen.get(address)
        self._seen[address] = _Seen(
            name=name or (previous.name if previous else ""), model=model, at=now,
            kg=reading.kg if reading.kg > 0 else (previous.kg if previous else None),
        )
        if not reading.final or self._added(address) is None:
            return
        last = self._last_final_at.get(address)
        if last is not None and (now - last).total_seconds() < SAME_WEIGHING_S:
            return
        self._last_final_at[address] = now
        self._spawn(self._record(now, reading.kg, address))

    async def _record(self, ts: datetime, kg: float, scale: str) -> None:
        previous = self._latest
        weighing = await self._repo.add(ts, kg, scale)
        self._latest = weighing
        log.info("weight recorded", extra={"ctx": {"kg": kg}})
        self._bus.publish(
            EventType.WEIGHT_RECORDED,
            {
                "weighing": weighing.model_dump(mode="json"),
                "previous": previous.model_dump(mode="json") if previous else None,
            },
        )

    def _spawn(self, coro: Coroutine[Any, Any, None]) -> None:
        task = asyncio.get_running_loop().create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._done)

    def _done(self, task: asyncio.Task[None]) -> None:
        self._tasks.discard(task)
        if not task.cancelled() and task.exception() is not None:
            log.error("scale task failed", exc_info=task.exception())

    async def flush(self) -> None:
        if self._tasks:
            await asyncio.gather(*list(self._tasks), return_exceptions=True)
