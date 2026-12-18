"""The 17TRACK v2.2 client against recorded-shape answers."""
import json

import pytest

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from custom_components.package_tracker.seventeentrack import (
    API,
    SeventeenTrack,
    SeventeenTrackAuthError,
    SeventeenTrackError,
    parse_track_info,
)

TRACK_INFO = {
    "number": "1Z999AA10123456784",
    "carrier": 100002,
    "tag": "New headphones",
    "track_info": {
        "latest_status": {"status": "OutForDelivery", "sub_status": "OutForDelivery_Other"},
        "latest_event": {"time_iso": "2026-12-18T08:01:00-05:00", "time_utc": "2026-12-18T13:01:00Z",
                         "description": "Out For Delivery Today", "location": "Louisville, KY, US"},
        "time_metrics": {"estimated_delivery_date": {"source": "UPS", "from": "2026-12-18T00:00:00-05:00",
                                                     "to": "2026-12-18T23:59:00-05:00"}},
        "tracking": {"providers": [{"provider": {"key": 100002, "name": "UPS"}}]},
    },
}


def test_parse_track_info() -> None:
    info = parse_track_info(TRACK_INFO)
    assert info.status == "out_for_delivery"
    assert info.name == "New headphones" and info.carrier == "UPS"
    assert info.detail == "Out For Delivery Today" and info.location == "Louisville, KY, US"
    assert info.event_time.isoformat() == "2026-12-18T13:01:00+00:00"
    assert info.eta == "2026-12-18T23:59:00-05:00"


def test_parse_handles_empty_track_info() -> None:
    info = parse_track_info({"number": "X1", "track_info": None})
    assert info.number == "X1" and info.status is None and info.carrier is None


async def test_list_pages_and_track(hass: HomeAssistant, aioclient_mock) -> None:
    def page(n, items):
        return {"code": 0, "data": {"accepted": items}, "page": {"data_total": 41, "page_total": 2, "page_no": n}}

    calls = []

    async def tracklist(method, url, data):
        body = json.loads(data) if isinstance(data, (str, bytes)) else data
        calls.append(body)
        from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMockResponse
        items = [{"number": f"N{i}", "package_status": "InTransit", "tag": "t"} for i in range(40)] \
            if body["page_no"] == 1 else [{"number": "N40", "package_status": "Delivered"}]
        return AiohttpClientMockResponse(method, url, json=page(body["page_no"], items))

    aioclient_mock.post(f"{API}/gettracklist", side_effect=tracklist)
    aioclient_mock.post(f"{API}/gettrackinfo", json={"code": 0, "data": {"accepted": [TRACK_INFO], "rejected": []}})
    client = SeventeenTrack(async_get_clientsession(hass), "key")

    listed = await client.list_numbers()
    assert [c["page_no"] for c in calls] == [1, 2]  # an object, not an array
    assert len(listed) == 41 and listed[-1].status == "delivered" and listed[0].name == "t"

    tracked = await client.track([f"N{i}" for i in range(41)])
    assert aioclient_mock.mock_calls[-1][2] == [{"number": "N40"}]  # sent in batches of 40
    assert len(tracked) == 2
    assert aioclient_mock.mock_calls[-1][3]["17token"] == "key"


async def test_register_already_registered_renames(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.post(f"{API}/register", json={"code": 0, "data": {"accepted": [], "rejected": [
        {"number": "N1", "error": {"code": -18019901, "message": "already registered"}}]}})
    aioclient_mock.post(f"{API}/changeinfo", json={"code": 0, "data": {"accepted": [{"number": "N1"}],
                                                                       "rejected": []}})
    client = SeventeenTrack(async_get_clientsession(hass), "key")
    assert await client.register("N1", "Lamp") is False
    assert aioclient_mock.mock_calls[-1][2] == [{"number": "N1", "items": {"tag": "Lamp"}}]


async def test_register_rejected(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.post(f"{API}/register", json={"code": 0, "data": {"accepted": [], "rejected": [
        {"number": "N1", "error": {"code": -18019903, "message": "The carrier cannot be detected."}}]}})
    client = SeventeenTrack(async_get_clientsession(hass), "key")
    with pytest.raises(SeventeenTrackError, match="carrier cannot be detected"):
        await client.register("N1")


async def test_bad_key(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.post(f"{API}/gettracklist", json={"code": -18010002, "data": {"errors": [
        {"code": -18010002, "message": "Invalid access key."}]}})
    client = SeventeenTrack(async_get_clientsession(hass), "nope")
    with pytest.raises(SeventeenTrackAuthError):
        await client.validate()
