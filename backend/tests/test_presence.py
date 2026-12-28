"""Presence: phones on the Wi-Fi decide whether anyone is home; leaving/arriving runs actions."""

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.services.presence_service import Neighbor, PresenceService, normalize_mac
from tests.conftest import AUTH, register_all

PHONE = "AA-BB-CC-11-22-33"


class FakeScanner:
    def __init__(self) -> None:
        self.present = True
        self.probed: list[list[str]] = []
        self.pings = 0
        self.wake_on_ping: int | None = None  # answer only on this ping (a sleeping phone)

    async def ping(self, ip: str) -> bool:
        self.pings += 1
        if self.wake_on_ping is not None:
            return self.pings == self.wake_on_ping
        return self.present and ip == "192.168.1.50"

    async def probe(self, ips: list[str]) -> None:
        self.probed.append(ips)

    async def neighbors(self) -> list[Neighbor]:
        state = "reachable" if self.present else "probe"  # an unanswered lookup is not presence
        return [Neighbor(ip="192.168.1.50", mac="aa:bb:cc:11:22:33", state=state),
                Neighbor(ip="192.168.1.1", mac="f0:0c:51:da:ec:7c", state="reachable")]

    def subnet_ips(self) -> list[str]:
        return [f"192.168.1.{i}" for i in range(1, 255)]


def _power(client: TestClient, device_id: str) -> bool | None:
    return client.get(f"/api/devices/{device_id}", headers=AUTH).json()["runtime"]["state"]["power"]


def test_mac_normalization_and_validation(client: TestClient) -> None:
    assert normalize_mac("AA-BB-CC-11-22-33") == "aa:bb:cc:11:22:33"
    body = {"enabled": True, "people": [{"name": "Νίκος", "mac": "nope"}]}
    assert client.put("/api/settings/presence", json=body, headers=AUTH).status_code == 422
    body["people"][0]["mac"] = PHONE
    status = client.put("/api/settings/presence", json=body, headers=AUTH).json()
    assert status["settings"]["people"][0]["mac"] == "aa:bb:cc:11:22:33"


def test_leave_switches_off_and_arrive_switches_on(client: TestClient) -> None:
    ids = register_all(client)
    desk = ids["Desk Bar"]
    service = client.app.state.presence_service
    scanner = FakeScanner()
    service._scanner = scanner
    service._confirm_wait_s = 0
    client.put("/api/settings/presence", json={
        "enabled": True, "people": [{"name": "Νίκος", "mac": PHONE}], "away_after_min": 10,
        "on_leave": "all_off", "on_arrive": "all_on", "arrive_only_dark": False,
    }, headers=AUTH)
    client.post(f"/api/devices/{desk}/commands", json={"type": "set_power", "on": True}, headers=AUTH)
    t0 = datetime(2026, 11, 8, 18, tzinfo=timezone.utc)

    client.portal.call(service.scan, t0)  # first reading: learn only
    assert service.status(t0).anyone_home is True and _power(client, desk) is True
    assert len(scanner.probed[0]) == 254  # first scan sweeps the subnet

    scanner.present = False
    client.portal.call(service.scan, t0 + timedelta(minutes=2))
    assert scanner.probed[-1] == ["192.168.1.50"]  # later scans poke only the phone
    client.portal.call(service.scan, t0 + timedelta(minutes=5))
    assert len(scanner.probed[-1]) == 254  # unseen for a while: its IP may have changed
    assert _power(client, desk) is True  # not away yet
    client.portal.call(service.scan, t0 + timedelta(minutes=11))
    assert service.status(t0 + timedelta(minutes=11)).anyone_home is False
    assert _power(client, desk) is False

    scanner.present = True
    client.portal.call(service.scan, t0 + timedelta(minutes=30))
    assert _power(client, desk) is True
    log = client.get("/api/activity?limit=50", headers=AUTH).json()
    assert any(e["source"] == "presence" for e in log)


def test_since_tracks_arrival_and_leaving(client: TestClient) -> None:
    service = client.app.state.presence_service
    scanner = FakeScanner()
    service._scanner = scanner
    service._confirm_wait_s = 0
    client.put("/api/settings/presence", json={
        "enabled": True, "people": [{"name": "Νίκος", "mac": PHONE}], "away_after_min": 10, "on_leave": "nothing",
    }, headers=AUTH)
    t0 = datetime(2026, 11, 8, 18, tzinfo=timezone.utc)
    client.portal.call(service.scan, t0)
    client.portal.call(service.scan, t0 + timedelta(minutes=5))
    assert service.status().people[0].since == t0  # stays at arrival, not "now"
    scanner.present = False
    client.portal.call(service.scan, t0 + timedelta(minutes=20))
    person = service.status(t0 + timedelta(minutes=20)).people[0]
    assert not person.home and person.since == t0 + timedelta(minutes=5)  # left after last sighting


def _people_log(client: TestClient) -> list[tuple[str, str]]:
    """Arrivals and departures in the change log, oldest first."""
    rows = client.get("/api/activity?limit=50", headers=AUTH).json()
    return [(e["device_name"], e["command"]) for e in reversed(rows) if e["command"].startswith(("left", "arrived"))]


def test_log_says_when_someone_really_left(client: TestClient) -> None:
    t0 = datetime(2026, 12, 28, 9, 30, tzinfo=timezone.utc)
    _, scanner = _home_with_actions(client, t0)
    service = client.app.state.presence_service
    assert _people_log(client) == []  # the first reading is not an arrival
    name = service.status(t0).people[0].name

    scanner.present = False
    client.portal.call(service.scan, t0 + timedelta(minutes=5))
    assert _people_log(client) == []  # may only be asleep
    client.portal.call(service.scan, t0 + timedelta(minutes=20))
    left = (name, f"left {t0.isoformat()}")  # when the phone was last seen, not when the lights went off
    assert _people_log(client) == [left]

    scanner.present = True
    client.portal.call(service.scan, t0 + timedelta(minutes=40))
    client.portal.call(service.scan, t0 + timedelta(minutes=41))
    assert _people_log(client) == [left, (name, "arrived")]


def test_log_has_no_time_when_someone_left_during_a_restart(client: TestClient) -> None:
    t0 = datetime(2026, 12, 28, 9, 30, tzinfo=timezone.utc)
    _, scanner = _home_with_actions(client, t0)
    scanner.present = False
    service = _restarted(client, scanner, t0 + timedelta(minutes=5))
    client.portal.call(service.scan, t0 + timedelta(minutes=60))
    assert [command for _, command in _people_log(client)] == ["left"]


def test_sleeping_phone_is_checked_again_before_lights_go_off(client: TestClient) -> None:
    ids = register_all(client)
    desk = ids["Desk Bar"]
    service = client.app.state.presence_service
    scanner = FakeScanner()
    service._scanner = scanner
    service._confirm_wait_s = 0
    client.put("/api/settings/presence", json={
        "enabled": True, "people": [{"name": "Νίκος", "mac": PHONE}], "away_after_min": 10, "on_leave": "all_off",
    }, headers=AUTH)
    client.post(f"/api/devices/{desk}/commands", json={"type": "set_power", "on": True}, headers=AUTH)
    t0 = datetime(2026, 11, 11, 17, 55, tzinfo=timezone.utc)
    client.portal.call(service.scan, t0)
    scanner.present = False
    client.portal.call(service.scan, t0 + timedelta(minutes=5))
    assert _power(client, desk) is True

    # 16 minutes unseen, but the phone answers the 5th final check (the scan itself pings once first): still home, lights stay on
    scanner.pings = 0
    scanner.wake_on_ping = 6
    client.portal.call(service.scan, t0 + timedelta(minutes=16))
    assert service.status(t0 + timedelta(minutes=16)).anyone_home is True
    assert _power(client, desk) is True

    # really gone: no answer to any check → lights off
    scanner.wake_on_ping = None
    client.portal.call(service.scan, t0 + timedelta(minutes=40))
    assert service.status(t0 + timedelta(minutes=40)).anyone_home is False
    assert _power(client, desk) is False


def test_unseen_phone_triggers_a_subnet_sweep(client: TestClient) -> None:
    service = client.app.state.presence_service
    scanner = FakeScanner()
    service._scanner = scanner
    service._confirm_wait_s = 0
    client.put("/api/settings/presence", json={
        "enabled": True, "people": [{"name": "Νίκος", "mac": PHONE}], "on_leave": "nothing",
    }, headers=AUTH)
    t0 = datetime(2026, 11, 11, 18, tzinfo=timezone.utc)
    client.portal.call(service.scan, t0)
    scanner.present = False
    client.portal.call(service.scan, t0 + timedelta(minutes=1))
    assert scanner.probed[-1] == ["192.168.1.50"]
    client.portal.call(service.scan, t0 + timedelta(minutes=4))  # unseen 4 min: the IP may have changed
    assert len(scanner.probed[-1]) == 254


def _restarted(client: TestClient, scanner: FakeScanner, now: datetime) -> PresenceService:
    """A new service on the same database, as after a restart."""
    old = client.app.state.presence_service
    new = PresenceService(
        old._repo, old._devices, old._scenes, old._bus, old._location, scanner, tick_s=3600, confirm_wait_s=0,
        activity=old._activity,
    )
    new._settings = old._settings
    client.portal.call(new.restore, now)
    return new


def _home_with_actions(client: TestClient, t0: datetime) -> tuple[str, FakeScanner]:
    ids = register_all(client)
    service = client.app.state.presence_service
    service._scanner = scanner = FakeScanner()
    service._confirm_wait_s = 0
    client.put("/api/settings/presence", json={
        "enabled": True, "people": [{"name": "Νίκος", "mac": PHONE}], "away_after_min": 15,
        "on_leave": "all_off", "on_arrive": "all_on", "arrive_only_dark": False,
    }, headers=AUTH)
    client.portal.call(service.scan, t0)
    return ids["Desk Bar"], scanner


def _switch(client: TestClient, device_id: str, on: bool) -> None:
    client.post(f"/api/devices/{device_id}/commands", json={"type": "set_power", "on": on}, headers=AUTH)


def test_restart_while_the_phone_sleeps_does_not_switch_lights_on(client: TestClient) -> None:
    t0 = datetime(2026, 12, 27, 1, tzinfo=timezone.utc)
    desk, scanner = _home_with_actions(client, t0)
    _switch(client, desk, False)  # asleep, lights off

    t1 = t0 + timedelta(hours=2)  # power cut at night
    scanner.present = False
    service = _restarted(client, scanner, t1)
    assert service.anyone_home() is True
    client.portal.call(service.scan, t1 + timedelta(minutes=1))
    assert service.anyone_home() is True
    scanner.present = True  # the phone wakes up: not an arrival
    client.portal.call(service.scan, t1 + timedelta(minutes=10))
    assert service.anyone_home() is True
    assert _power(client, desk) is False


def test_restart_still_notices_that_someone_left_or_arrives(client: TestClient) -> None:
    t0 = datetime(2026, 12, 27, 9, tzinfo=timezone.utc)
    desk, scanner = _home_with_actions(client, t0)
    _switch(client, desk, True)

    scanner.present = False
    service = _restarted(client, scanner, t0)
    client.portal.call(service.scan, t0 + timedelta(minutes=14))
    assert _power(client, desk) is True
    client.portal.call(service.scan, t0 + timedelta(minutes=16))  # no answer for the whole limit: left
    assert service.anyone_home() is False and _power(client, desk) is False

    service = _restarted(client, scanner, t0 + timedelta(hours=1))  # restarted while away
    assert service.anyone_home() is False
    scanner.present = True
    client.portal.call(service.scan, t0 + timedelta(hours=1, minutes=1))
    assert service.anyone_home() is True and _power(client, desk) is True


def test_first_start_with_a_sleeping_phone_waits_before_deciding(client: TestClient) -> None:
    t0 = datetime(2026, 12, 27, 1, tzinfo=timezone.utc)
    desk, scanner = _home_with_actions(client, t0)
    _switch(client, desk, False)
    service = client.app.state.presence_service
    client.portal.call(service._repo.set, "presence_state", None)  # nothing remembered
    scanner.present = False
    service = _restarted(client, scanner, t0)
    client.portal.call(service.scan, t0)
    assert service.anyone_home() is None
    scanner.present = True
    client.portal.call(service.scan, t0 + timedelta(minutes=5))
    assert service.anyone_home() is True and _power(client, desk) is False


def test_clock_correction_after_boot_does_not_count_as_absence(client: TestClient) -> None:
    t0 = datetime(2026, 12, 27, 1, tzinfo=timezone.utc)
    desk, scanner = _home_with_actions(client, t0)
    _switch(client, desk, True)
    scanner.present = False
    service = _restarted(client, scanner, t0)
    jump = timedelta(hours=3)
    service.shift_clock(jump)
    client.portal.call(service.scan, t0 + jump + timedelta(minutes=5))
    assert service.anyone_home() is True and _power(client, desk) is True


def test_light_with_a_new_address_is_still_switched_off_on_leave(client: TestClient, provider) -> None:
    t0 = datetime(2026, 12, 27, 9, tzinfo=timezone.utc)
    desk, scanner = _home_with_actions(client, t0)
    _switch(client, desk, True)
    provider.lights["aa:01"].address = "10.0.0.77"  # the router handed out new addresses
    scanner.present = False
    client.portal.call(client.app.state.presence_service.scan, t0 + timedelta(minutes=16))
    assert provider.lights["aa:01"].state.power is False


def test_unreachable_light_is_switched_off_later_when_it_answers(client: TestClient, provider) -> None:
    t0 = datetime(2026, 12, 27, 9, tzinfo=timezone.utc)
    desk, scanner = _home_with_actions(client, t0)
    _switch(client, desk, True)
    service, light = client.app.state.presence_service, provider.lights["aa:01"]
    light.online = False
    scanner.present = False
    client.portal.call(service.scan, t0 + timedelta(minutes=16))
    assert service.anyone_home() is False and light.state.power is True
    client.portal.call(service.scan, t0 + timedelta(minutes=17))
    assert light.state.power is True

    light.online, light.address = True, "10.0.0.78"
    devices = client.app.state.device_service
    devices._located_at.clear()
    client.portal.call(devices._safe_refresh, desk)  # second failure in a row: offline
    client.portal.call(devices._find_lost)
    client.portal.call(service.scan, t0 + timedelta(minutes=20))
    assert light.state.power is False

    _switch(client, desk, True)  # switched on remotely afterwards: left alone
    client.portal.call(service.scan, t0 + timedelta(minutes=21))
    assert light.state.power is True
