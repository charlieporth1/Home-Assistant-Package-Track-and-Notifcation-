"""Keeps the package list in step with 17TRACK and triggers announcements."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .announce import Announcer, _parse_time
from .const import (
    CONF_ANNOUNCE_AFTER_QUIET,
    CONF_API_KEY,
    CONF_EMAIL_ALLOWED_SENDERS,
    CONF_EMAIL_ENABLED,
    CONF_EMAIL_FOLDER,
    CONF_EMAIL_HOST,
    CONF_EMAIL_PASSWORD,
    CONF_EMAIL_PORT,
    CONF_EMAIL_USERNAME,
    CONF_KEEP_DELIVERED_DAYS,
    CONF_SCAN_INTERVAL,
    DEFAULT_OPTIONS,
    DOMAIN,
    EMAIL_FIRST_DAYS,
    EMAIL_MAX_NEW_PER_CHECK,
    EVENT_EMAIL_IMPORTED,
    EVENT_PACKAGE_UPDATED,
    STATUS_DELIVERED,
)
from .email_import import parse_shipping_email, sender_allowed
from .mailbox import MailboxError, fetch_new
from .packages import Change, Package, PackageBook
from .seventeentrack import SeventeenTrack, SeventeenTrackError, TrackInfo

_LOGGER = logging.getLogger(__name__)
STORE_VERSION = 1
SOURCE = "17track"
EMAIL_SOURCE = "email"
# Carrier news older than this is added quietly, so a sync after a long outage does not read out old news.
ANNOUNCE_WINDOW = timedelta(hours=6)


class PackageTrackerCoordinator(DataUpdateCoordinator[PackageBook]):
    """One per config entry (one 17TRACK API key)."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.options: dict[str, Any] = {**DEFAULT_OPTIONS, **entry.data, **entry.options}
        super().__init__(
            hass, _LOGGER, name=f"{DOMAIN} {entry.title}", config_entry=entry,
            update_interval=timedelta(minutes=max(5, int(self.options[CONF_SCAN_INTERVAL]))),
        )
        self.book = PackageBook()
        self.sources: dict[str, dict[str, Any]] = {}
        self.announcer = Announcer(hass, self)
        self.tracker = SeventeenTrack(async_get_clientsession(hass), self.options[CONF_API_KEY])
        self._store: Store = Store(hass, STORE_VERSION, f"{DOMAIN}.{entry.entry_id}")
        self._synced = False
        self._email_state: dict[str, int] = {}
        self._unsubs: list = []

    # --- lifecycle -------------------------------------------------------------------------

    async def async_load(self) -> None:
        data = await self._store.async_load() or {}
        self.book = PackageBook(data)
        self._synced = bool(data.get("synced"))
        self.announcer.pending = list(data.get("pending", []))
        self.announcer.enabled = data.get("announcements_enabled", True)
        self.announcer.notifications_enabled = data.get("notifications_enabled", True)
        self._email_state = dict(data.get("email", {}))
        self.data = self.book

    @callback
    def async_start_listeners(self) -> None:
        end = _parse_time(self.options.get("quiet_hours_end"))
        if end and self.options.get(CONF_ANNOUNCE_AFTER_QUIET, True):
            self._unsubs.append(async_track_time_change(
                self.hass, self._after_quiet_hours, hour=end.hour, minute=end.minute, second=0))

    @callback
    def async_stop_listeners(self) -> None:
        while self._unsubs:
            self._unsubs.pop()()

    def _store_data(self) -> dict:
        return {
            **self.book.as_dict(),
            "synced": self._synced,
            "pending": self.announcer.pending,
            "announcements_enabled": self.announcer.enabled,
            "notifications_enabled": self.announcer.notifications_enabled,
            "email": self._email_state,
        }

    @callback
    def async_save_soon(self) -> None:
        self._store.async_delay_save(self._store_data, 2)

    # --- polling ----------------------------------------------------------------------------

    async def _async_update_data(self) -> PackageBook:
        try:
            changes = await self._async_sync()
        except SeventeenTrackError as err:
            self._source_error(str(err))
            return self.book  # keep showing what we had
        changes += await self._async_scan_email()
        first = not self._synced
        self._synced = True
        self.async_save_soon()
        # The first sync fills the list without reading out everything already in the account.
        await self._async_changes(changes, announce=not first)
        return self.book

    async def _async_sync(self) -> list[Change]:
        listed = await self.tracker.list_numbers()
        numbers = {i.number for i in listed}
        for gone in self.book.keep_only(numbers):
            _LOGGER.debug("%s was removed from 17TRACK", gone.tracking_number)
        merged: dict[str, TrackInfo] = {i.number: i for i in listed}
        keep_days = int(self.options[CONF_KEEP_DELIVERED_DAYS])
        # Full details only for what is still moving, or new to us.
        wanted = []
        for info in listed:
            pkg = self.book.by_number(info.number)
            if pkg is None or pkg.status != STATUS_DELIVERED or not self.book.hidden(pkg, keep_days):
                if not (pkg and pkg.status == STATUS_DELIVERED and info.status == STATUS_DELIVERED and pkg.carrier):
                    wanted.append(info.number)
        for detail in await self.tracker.track(wanted):
            base = merged.get(detail.number)
            if base:
                detail.name = detail.name or base.name
                detail.status = detail.status or base.status
                detail.detail = detail.detail or base.detail
                detail.event_time = detail.event_time or base.event_time
            merged[detail.number] = detail
        changes = [c for c in (self.book.apply(i) for i in merged.values()) if c]
        self._source_ok(f"{len(numbers)} tracking numbers, {len(wanted)} checked")
        return changes

    def _source_ok(self, detail: str, source: str = SOURCE) -> None:
        self.sources[source] = {"ok": True, "detail": detail, "at": dt_util.utcnow().isoformat()}

    def _source_error(self, detail: str, source: str = SOURCE) -> None:
        if self.sources.get(source, {}).get("detail") != detail:
            _LOGGER.warning("Package Tracker: %s", detail)
        self.sources[source] = {"ok": False, "detail": detail, "at": dt_util.utcnow().isoformat()}

    # --- email forwarding ---------------------------------------------------------------------

    async def _async_scan_email(self) -> list[Change]:
        """Register the tracking numbers in emails that arrived since the last check."""
        o = self.options
        if not o.get(CONF_EMAIL_ENABLED):
            self.sources.pop(EMAIL_SOURCE, None)
            return []
        account = (o.get(CONF_EMAIL_HOST) or "", o.get(CONF_EMAIL_USERNAME) or "")
        state = self._email_state
        if state.get("account") != "|".join(account):
            state = {"account": "|".join(account)}  # another mailbox: start over
        try:
            fetched = await self.hass.async_add_executor_job(
                fetch_new, account[0], int(o.get(CONF_EMAIL_PORT) or 993), account[1],
                o.get(CONF_EMAIL_PASSWORD) or "", o.get(CONF_EMAIL_FOLDER) or "INBOX",
                int(state.get("uidvalidity", 0)), int(state.get("last_uid", 0)), EMAIL_FIRST_DAYS)
        except MailboxError as err:
            self._source_error(str(err), EMAIL_SOURCE)
            return []
        state.update(uidvalidity=fetched.uidvalidity, last_uid=fetched.last_uid)
        self._email_state = state
        self.async_save_soon()

        allowed = o.get(CONF_EMAIL_ALLOWED_SENDERS) or []
        if isinstance(allowed, str):
            allowed = [a for a in allowed.replace(";", ",").split(",")]
        changes: list[Change] = []
        added = refused = 0
        for _uid, raw in fetched.messages:
            try:
                found = parse_shipping_email(raw)
            except Exception:  # noqa: BLE001 - one odd email must not stop the rest
                _LOGGER.debug("Could not read a forwarded email", exc_info=True)
                continue
            if found is None:
                continue
            if not sender_allowed(found, allowed):
                refused += 1
                _LOGGER.info("Package Tracker: ignored an email from %s (not in the allowed senders)",
                             ", ".join(sorted(found.senders)) or "an unknown sender")
                continue
            for number in found.numbers:
                if self.book.by_number(number):
                    continue  # tracked already; keep the name it has
                if added >= EMAIL_MAX_NEW_PER_CHECK:
                    _LOGGER.warning("Package Tracker: over %s new numbers in one check; the rest wait for the next",
                                    EMAIL_MAX_NEW_PER_CHECK)
                    break
                try:
                    await self.tracker.register(number, found.name)
                except SeventeenTrackError as err:
                    _LOGGER.warning("Package Tracker: 17TRACK did not take %s from an email: %s", number, err)
                    continue
                added += 1
                change = self.book.apply(TrackInfo(number=number, name=found.name))
                if change:
                    changes.append(change)
                self.hass.bus.async_fire(EVENT_EMAIL_IMPORTED, {
                    "config_entry_id": self.config_entry.entry_id,
                    "tracking_number": number,
                    "name": found.name,
                    "store": found.store,
                    "subject": found.subject,
                })
        detail = f"{len(fetched.messages)} new emails, {added} tracking numbers added"
        if refused:
            detail += f", {refused} from senders not allowed"
        self._source_ok(detail, EMAIL_SOURCE)
        return changes

    # --- changes -------------------------------------------------------------------------------

    async def _async_changes(self, changes: list[Change], announce: bool = True) -> None:
        """Fire an event for every change and announce the recent ones."""
        if not changes:
            return
        now = datetime.now(timezone.utc)
        latest: dict[str, Change] = {}
        for change in changes:
            self.hass.bus.async_fire(EVENT_PACKAGE_UPDATED, {
                "config_entry_id": self.config_entry.entry_id,
                "old_status": change.old_status,
                "new_status": change.new_status,
                **change.package.as_dict(),
            })
            if now - (change.when or datetime.fromisoformat(change.package.updated)) <= ANNOUNCE_WINDOW:
                latest[change.package.id] = change
        if announce and latest:
            await self.announcer.async_handle(list(latest.values()))

    async def _after_quiet_hours(self, now: datetime) -> None:
        await self.announcer.async_announce_pending()

    # --- actions ----------------------------------------------------------------------------------

    async def async_add(self, number: str, name: str | None = None, carrier: int | None = None) -> Package:
        """Register a number with 17TRACK (or rename it if it is there already) and track it."""
        number = "".join(number.split()).upper()
        if not number:
            raise HomeAssistantError("A tracking number is needed")
        try:
            await self.tracker.register(number, name, carrier)
        except SeventeenTrackError as err:
            raise HomeAssistantError(f"17TRACK did not take {number}: {err}") from err
        change = self.book.apply(TrackInfo(number=number, name=name))
        if name:
            self.book.by_number(number).name = name
        self.async_save_soon()
        if change:
            await self._async_changes([change])
        self.async_set_updated_data(self.book)
        await self.async_request_refresh()
        return self.book.by_number(number)

    async def async_rename(self, pkg: Package, name: str) -> None:
        try:
            await self.tracker.rename(pkg.tracking_number, name)
        except SeventeenTrackError as err:
            raise HomeAssistantError(f"17TRACK did not rename {pkg.tracking_number}: {err}") from err
        pkg.name = name
        self.async_save_soon()
        self.async_set_updated_data(self.book)

    async def async_remove(self, pkg: Package) -> None:
        """Stop tracking: deletes the number from the 17TRACK account."""
        try:
            await self.tracker.delete([pkg.tracking_number])
        except SeventeenTrackError as err:
            raise HomeAssistantError(f"17TRACK did not remove {pkg.tracking_number}: {err}") from err
        self.book.packages.pop(pkg.id, None)
        self.async_save_soon()
        self.async_set_updated_data(self.book)

    def find(self, ref: str) -> Package | None:
        """A package by its id or tracking number."""
        ref = (ref or "").strip()
        return self.book.packages.get(ref) or self.book.by_number("".join(ref.split()).upper())

    # --- for entities -----------------------------------------------------------------------------

    def visible(self) -> list[Package]:
        return self.book.visible(int(self.options[CONF_KEEP_DELIVERED_DAYS]))

    def delivered_today(self) -> list[Package]:
        today = dt_util.now().date()
        return [p for p in self.book.packages.values() if p.status == STATUS_DELIVERED and p.delivered_at
                and dt_util.as_local(datetime.fromisoformat(p.delivered_at)).date() == today]
