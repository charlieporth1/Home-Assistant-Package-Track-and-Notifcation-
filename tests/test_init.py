"""Setup, config flow, actions, entities, notifications and announcements inside Home Assistant.

17TRACK is replaced by an in-memory fake account (FakeTrack); test_seventeentrack.py covers the HTTP side.
"""
from dataclasses import replace
from datetime import datetime, time, timedelta, timezone
from unittest.mock import patch

import pytest

from homeassistant import config_entries
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.package_tracker.const import DEFAULT_OPTIONS, DOMAIN
from custom_components.package_tracker.seventeentrack import SeventeenTrackAuthError, TrackInfo

OPTIONS = {
    **DEFAULT_OPTIONS,
    "tts_entity": "tts.test",
    "media_players": ["media_player.kitchen_speaker"],
    "announce_out_for_delivery": True,
    "quiet_hours_start": "00:00:00",
    "quiet_hours_end": "00:00:00",
}
NUMBER = "1Z999AA10123456784"


class FakeTrack:
    """A 17TRACK account in memory."""

    accounts: dict[str, TrackInfo] = {}

    def __init__(self, session, key) -> None:
        self.key = key

    async def validate(self):
        if self.key != "good":
            raise SeventeenTrackAuthError("bad key")
        return {}

    async def list_numbers(self):
        return [TrackInfo(number=i.number, status=i.status, name=i.name) for i in self.accounts.values()]

    async def track(self, numbers):
        return [replace(self.accounts[n]) for n in numbers if n in self.accounts]

    async def register(self, number, name=None, carrier=None):
        new = number not in self.accounts
        self.accounts.setdefault(number, TrackInfo(number=number, status="not_found"))
        if name:
            self.accounts[number].name = name
        return new

    async def rename(self, number, name):
        self.accounts[number].name = name

    async def delete(self, numbers):
        for n in numbers:
            self.accounts.pop(n, None)


def carrier_says(number: str, status: str, **kw) -> None:
    info = FakeTrack.accounts[number]
    info.status = status
    info.event_time = datetime.now(timezone.utc)
    for k, v in kw.items():
        setattr(info, k, v)


@pytest.fixture(autouse=True)
def fake_17track():
    FakeTrack.accounts = {}
    with patch("custom_components.package_tracker.coordinator.SeventeenTrack", FakeTrack), \
            patch("custom_components.package_tracker.config_flow.SeventeenTrack", FakeTrack):
        yield


async def _setup(hass: HomeAssistant, options=None):
    await async_setup_component(hass, "http", {})
    spoken: list[ServiceCall] = []

    async def speak(call: ServiceCall) -> None:
        spoken.append(call)

    hass.services.async_register("tts", "speak", speak)
    entry = MockConfigEntry(domain=DOMAIN, title="Package Tracker", data={"api_key": "good"},
                            options=options or OPTIONS)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry, spoken


async def _poll(hass: HomeAssistant, entry) -> None:
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()


async def test_config_flow_checks_the_key(hass: HomeAssistant) -> None:
    await async_setup_component(hass, "http", {})
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["step_id"] == "user"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"api_key": "wrong"})
    assert result["errors"] == {"api_key": "invalid_key"}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"api_key": " good "})
    assert result["step_id"] == "announce"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"say_item_names": False})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {"api_key": "good"}
    assert result["options"]["say_item_names"] is False
    assert result["result"].unique_id.startswith("17track:") and "good" not in result["result"].unique_id

    again = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    again = await hass.config_entries.flow.async_configure(again["flow_id"], {"api_key": "good"})
    assert again["type"] is FlowResultType.ABORT and again["reason"] == "already_configured"


async def test_first_sync_is_quiet(hass: HomeAssistant) -> None:
    FakeTrack.accounts = {NUMBER: TrackInfo(number=NUMBER, status="delivered", name="Old boots",
                                            event_time=datetime.now(timezone.utc))}
    entry, spoken = await _setup(hass)
    assert hass.states.get("sensor.package_tracker_packages").attributes["packages"][0]["name"] == "Old boots"
    assert not spoken


async def test_add_package_track_and_announce(hass: HomeAssistant) -> None:
    entry, spoken = await _setup(hass)
    resp = await hass.services.async_call(
        DOMAIN, "add_package", {"tracking_number": "1z999aa1 0123456784", "name": "New headphones"},
        blocking=True, return_response=True)
    assert resp["tracking_number"] == NUMBER
    assert FakeTrack.accounts[NUMBER].name == "New headphones"
    await hass.async_block_till_done()

    packages = hass.states.get("sensor.package_tracker_packages")
    assert packages.state == "1"
    assert packages.attributes["package_tracker"] is True
    assert hass.states.get("sensor.package_tracker_waiting_for_carrier").state == "1"
    assert not spoken

    carrier_says(NUMBER, "in_transit", carrier="UPS", location="Louisville, KY", eta="2026-12-20")
    await _poll(hass, entry)
    assert hass.states.get("sensor.package_tracker_on_the_way").state == "1"
    pkg = hass.states.get("sensor.package_tracker_packages").attributes["packages"][0]
    assert pkg["carrier"] == "UPS" and pkg["location"] == "Louisville, KY" and pkg["eta"] == "2026-12-20"
    assert not spoken  # shipments are not announced by default

    carrier_says(NUMBER, "out_for_delivery")
    await _poll(hass, entry)
    assert spoken[-1].data["message"] == "New headphones is out for delivery and should arrive today."
    assert spoken[-1].data["media_player_entity_id"] == ["media_player.kitchen_speaker"]

    carrier_says(NUMBER, "delivered")
    await _poll(hass, entry)
    assert spoken[-1].data["message"] == "Your delivery has arrived. New headphones was delivered."
    assert hass.states.get("sensor.package_tracker_delivered_today").state == "1"
    assert hass.states.get("sensor.package_tracker_packages").state == "0"

    await hass.services.async_call(DOMAIN, "announce_summary", {}, blocking=True, return_response=True)
    assert spoken[-1].data["message"].startswith("One package delivered today: New headphones.")


async def test_names_can_be_left_out(hass: HomeAssistant) -> None:
    entry, spoken = await _setup(hass, {**OPTIONS, "say_item_names": False})
    await hass.services.async_call(DOMAIN, "add_package", {"tracking_number": NUMBER, "name": "A gift"},
                                   blocking=True, return_response=True)
    carrier_says(NUMBER, "delivered", carrier="UPS")
    await _poll(hass, entry)
    assert spoken[-1].data["message"] == "Your delivery has arrived. A UPS package was delivered."


async def test_rename_and_remove(hass: HomeAssistant) -> None:
    entry, _ = await _setup(hass)
    await hass.services.async_call(DOMAIN, "add_package", {"tracking_number": NUMBER},
                                   blocking=True, return_response=True)
    await hass.services.async_call(DOMAIN, "rename_package", {"package": NUMBER, "name": "Lamp"}, blocking=True)
    assert FakeTrack.accounts[NUMBER].name == "Lamp"
    assert hass.states.get("sensor.package_tracker_packages").attributes["packages"][0]["name"] == "Lamp"
    await hass.services.async_call(DOMAIN, "remove_package", {"package": NUMBER}, blocking=True)
    assert NUMBER not in FakeTrack.accounts
    assert hass.states.get("sensor.package_tracker_packages").attributes["packages"] == []


async def test_removed_in_17track_leaves_the_list(hass: HomeAssistant) -> None:
    FakeTrack.accounts = {NUMBER: TrackInfo(number=NUMBER, status="in_transit")}
    entry, _ = await _setup(hass)
    assert hass.states.get("sensor.package_tracker_packages").state == "1"
    FakeTrack.accounts.clear()
    await _poll(hass, entry)
    assert hass.states.get("sensor.package_tracker_packages").state == "0"


async def test_17track_error_keeps_the_list(hass: HomeAssistant) -> None:
    FakeTrack.accounts = {NUMBER: TrackInfo(number=NUMBER, status="in_transit")}
    entry, _ = await _setup(hass)
    with patch.object(FakeTrack, "list_numbers", side_effect=SeventeenTrackAuthError("refused")):
        await _poll(hass, entry)
    state = hass.states.get("sensor.package_tracker_packages")
    assert state.state == "1"
    assert state.attributes["sources"]["17track"]["ok"] is False


async def test_quiet_hours_hold_news(hass: HomeAssistant) -> None:
    FakeTrack.accounts = {NUMBER: TrackInfo(number=NUMBER, status="in_transit", name="Rug")}
    entry, spoken = await _setup(hass)
    carrier_says(NUMBER, "delivered")
    with patch.object(type(entry.runtime_data.announcer), "in_quiet_hours", return_value=True):
        await _poll(hass, entry)
    assert not spoken
    assert hass.states.get("binary_sensor.package_tracker_announcement_pending").state == "on"
    await hass.services.async_call("button", "press",
                                   {"entity_id": "button.package_tracker_play_held_announcements"}, blocking=True)
    assert "Rug was delivered" in spoken[-1].data["message"]
    assert hass.states.get("binary_sensor.package_tracker_announcement_pending").state == "off"


async def test_switch_turns_announcements_off(hass: HomeAssistant) -> None:
    FakeTrack.accounts = {NUMBER: TrackInfo(number=NUMBER, status="in_transit")}
    entry, spoken = await _setup(hass)
    await hass.services.async_call("switch", "turn_off",
                                   {"entity_id": "switch.package_tracker_package_announcements"}, blocking=True)
    carrier_says(NUMBER, "delivered")
    await _poll(hass, entry)
    assert not spoken


async def test_old_news_is_not_announced(hass: HomeAssistant) -> None:
    FakeTrack.accounts = {NUMBER: TrackInfo(number=NUMBER, status="in_transit")}
    entry, spoken = await _setup(hass)
    carrier_says(NUMBER, "delivered")
    FakeTrack.accounts[NUMBER].event_time = datetime.now(timezone.utc) - timedelta(days=1)
    await _poll(hass, entry)
    assert not spoken


def test_quiet_hours_span_midnight(hass: HomeAssistant) -> None:
    from custom_components.package_tracker.announce import Announcer

    class C:
        options = {**DEFAULT_OPTIONS, "quiet_hours_start": "22:00:00", "quiet_hours_end": "08:00:00"}

    a = Announcer(hass, C())
    day = datetime(2026, 12, 18)
    assert a.in_quiet_hours(datetime.combine(day, time(23, 0)))
    assert a.in_quiet_hours(datetime.combine(day, time(7, 59)))
    assert not a.in_quiet_hours(datetime.combine(day, time(8, 0)))
    assert not a.in_quiet_hours(datetime.combine(day, time(12, 0)))


async def test_frontend_files_served(hass: HomeAssistant, hass_client) -> None:
    await _setup(hass)
    client = await hass_client()
    for name in ("package-tracker-card.js", "package-tracker-panel.js"):
        resp = await client.get(f"/package_tracker_static/{name}")
        assert resp.status == 200
    assert "package-tracker" in hass.data.get("frontend_panels", {})


async def test_phone_notifications(hass: HomeAssistant) -> None:
    pushes: list[ServiceCall] = []

    async def push(call: ServiceCall) -> None:
        pushes.append(call)

    hass.services.async_register("notify", "mobile_app_pixel", push)
    FakeTrack.accounts = {NUMBER: TrackInfo(number=NUMBER, status="in_transit", name="Rug"),
                          "9400100000000000000000": TrackInfo(number="9400100000000000000000", status="in_transit")}
    entry, spoken = await _setup(hass, {**OPTIONS, "notify_services": ["notify.mobile_app_pixel"],
                                        "notify_statuses": ["delivered"]})
    # out for delivery is not in notify_statuses: spoken, not pushed
    carrier_says(NUMBER, "out_for_delivery")
    await _poll(hass, entry)
    assert spoken and not pushes

    carrier_says(NUMBER, "delivered")
    await _poll(hass, entry)
    assert len(pushes) == 1
    assert pushes[0].data["title"] == "Package delivered"
    assert pushes[0].data["data"]["tag"].startswith("package_tracker_")
    assert pushes[0].data["data"]["url"] == f"https://t.17track.net/en#nums={NUMBER}"

    # Switch off: no more pushes.
    await hass.services.async_call("switch", "turn_off",
                                   {"entity_id": "switch.package_tracker_package_notifications"}, blocking=True)
    carrier_says("9400100000000000000000", "delivered")
    await _poll(hass, entry)
    assert len(pushes) == 1
