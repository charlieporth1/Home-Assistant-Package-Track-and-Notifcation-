"""17TRACK tracking API v2.2 (api.17track.net): the only source of packages."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import logging
from typing import Any

import aiohttp

from .const import SEVENTEEN_STATUS

_LOGGER = logging.getLogger(__name__)
API = "https://api.17track.net/track/v2.2"
BATCH = 40  # the most numbers 17TRACK takes per request
MAX_PAGES = 25  # 1,000 numbers
ALREADY_REGISTERED = -18019901


class SeventeenTrackError(Exception):
    """17TRACK did not answer as expected."""


class SeventeenTrackAuthError(SeventeenTrackError):
    """17TRACK refused the API key."""


class SeventeenTrackConnectionError(SeventeenTrackError):
    """17TRACK could not be reached."""


@dataclass
class TrackInfo:
    """What 17TRACK knows about one tracking number."""

    number: str
    status: str | None = None
    name: str | None = None  # the number's tag in 17TRACK
    carrier: str | None = None
    detail: str | None = None
    location: str | None = None
    event_time: datetime | None = None
    eta: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


def _time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        when = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def parse_list_item(item: dict) -> TrackInfo | None:
    """One entry of gettracklist: number, tag and a summary status."""
    number = item.get("number")
    if not number:
        return None
    return TrackInfo(
        number=number,
        status=SEVENTEEN_STATUS.get(item.get("package_status") or ""),
        name=item.get("tag") or None,
        detail=item.get("latest_event_info") or None,
        event_time=_time(item.get("latest_event_time")),
    )


def parse_track_info(item: dict) -> TrackInfo | None:
    """One accepted entry of gettrackinfo: full status, carrier, last event and expected delivery."""
    number = item.get("number")
    if not number:
        return None
    info = item.get("track_info") or {}
    latest = info.get("latest_status") or {}
    event = info.get("latest_event") or {}
    estimate = (info.get("time_metrics") or {}).get("estimated_delivery_date") or {}
    providers = (info.get("tracking") or {}).get("providers") or []
    carrier = ((providers[0].get("provider") or {}).get("name")) if providers else None
    return TrackInfo(
        number=number,
        status=SEVENTEEN_STATUS.get(latest.get("status") or ""),
        name=item.get("tag") or None,
        carrier=carrier,
        detail=event.get("description") or None,
        location=event.get("location") or None,
        event_time=_time(event.get("time_utc") or event.get("time_iso")),
        eta=estimate.get("to") or estimate.get("from") or None,
        extra={"sub_status": latest.get("sub_status")},
    )


class SeventeenTrack:
    """The numbers registered with a 17TRACK API key, and their status."""

    def __init__(self, session: aiohttp.ClientSession, api_key: str) -> None:
        self._session = session
        self._key = api_key

    async def _post(self, path: str, body: Any) -> dict:
        try:
            async with self._session.post(
                f"{API}/{path}", json=body, headers={"17token": self._key, "Content-Type": "application/json"},
                timeout=aiohttp.ClientTimeout(total=30),
            ) as resp:
                if resp.status in (401, 403):
                    raise SeventeenTrackAuthError("17TRACK refused the API key")
                data = await resp.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise SeventeenTrackConnectionError(f"17TRACK could not be reached: {err}") from err
        if not isinstance(data, dict):
            raise SeventeenTrackError(f"17TRACK answered {data!r:.200}")
        code = data.get("code")
        if code not in (0, None):
            message = str((data.get("data") or {}).get("errors") or data)[:200]
            raise SeventeenTrackError(f"17TRACK error {code}: {message}")
        return data

    async def validate(self) -> dict:
        """Check the key with a one-page list. Any refusal here means the key is wrong or disabled."""
        try:
            data = await self._post("gettracklist", {"page_no": 1})
        except SeventeenTrackConnectionError:
            raise
        except SeventeenTrackError as err:
            raise SeventeenTrackAuthError(str(err)) from err
        return data.get("page") or {}

    async def list_numbers(self) -> list[TrackInfo]:
        """Every number registered with this key, newest first."""
        found: list[TrackInfo] = []
        page = 1
        while page <= MAX_PAGES:
            data = await self._post("gettracklist", {"page_no": page, "order_by": "RegisterTimeDesc"})
            for item in (data.get("data") or {}).get("accepted") or []:
                info = parse_list_item(item)
                if info:
                    found.append(info)
            meta = data.get("page") or {}
            if page >= int(meta.get("page_total") or 1):
                break
            page += 1
        return found

    async def track(self, numbers: list[str]) -> list[TrackInfo]:
        """Full details for registered numbers."""
        result = []
        for i in range(0, len(numbers), BATCH):
            data = await self._post("gettrackinfo", [{"number": n} for n in numbers[i:i + BATCH]])
            for item in (data.get("data") or {}).get("accepted") or []:
                info = parse_track_info(item)
                if info:
                    result.append(info)
        return result

    async def register(self, number: str, name: str | None = None, carrier: int | None = None) -> bool:
        """Start tracking a number. Returns False if it was already registered (its name is then updated)."""
        body: dict[str, Any] = {"number": number}
        if name:
            body["tag"] = name[:100]
        if carrier:
            body["carrier"] = carrier
        data = (await self._post("register", [body])).get("data") or {}
        if data.get("accepted"):
            return True
        for item in data.get("rejected") or []:
            error = item.get("error") or {}
            if error.get("code") == ALREADY_REGISTERED:
                if name:
                    await self.rename(number, name)
                return False
            raise SeventeenTrackError(error.get("message") or f"17TRACK refused {number}")
        raise SeventeenTrackError(f"17TRACK did not accept {number}")

    async def rename(self, number: str, name: str) -> None:
        """Set the number's tag, which is the package name shown and spoken."""
        data = (await self._post("changeinfo", [{"number": number, "items": {"tag": name[:100]}}])).get("data") or {}
        for item in data.get("rejected") or []:
            raise SeventeenTrackError((item.get("error") or {}).get("message") or f"17TRACK refused {number}")

    async def delete(self, numbers: list[str]) -> None:
        """Stop tracking and remove numbers from the 17TRACK account."""
        for i in range(0, len(numbers), BATCH):
            await self._post("deletetrack", [{"number": n} for n in numbers[i:i + BATCH]])
