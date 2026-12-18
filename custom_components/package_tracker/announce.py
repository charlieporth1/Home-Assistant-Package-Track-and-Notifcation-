"""Speak package news on Google Home (Cast) speakers, local speakers and voice satellites."""
from __future__ import annotations

from datetime import datetime, time
import logging
from typing import TYPE_CHECKING

from homeassistant.components import persistent_notification
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util

from .const import (
    CONF_ANNOUNCE_DELIVERED,
    CONF_ANNOUNCE_OUT_FOR_DELIVERY,
    CONF_ANNOUNCE_SHIPPED,
    CONF_MEDIA_PLAYERS,
    CONF_NOTIFY_SERVICES,
    CONF_NOTIFY_STATUSES,
    CONF_PERSISTENT_NOTIFICATION,
    CONF_QUIET_END,
    CONF_QUIET_START,
    CONF_SATELLITES,
    CONF_SAY_ITEM_NAMES,
    CONF_TTS_ENTITY,
    CONF_VOLUME,
    DOMAIN,
    EVENT_ANNOUNCEMENT,
    STATUS_AVAILABLE_FOR_PICKUP,
    STATUS_DELIVERED,
    STATUS_EXCEPTION,
    STATUS_INFO_RECEIVED,
    STATUS_IN_TRANSIT,
    STATUS_NOT_FOUND,
    STATUS_OUT_FOR_DELIVERY,
)
from .messages import change_sentence, join_sentences, notification_title, summary_sentence, tracking_link
from .packages import Change

if TYPE_CHECKING:
    from .coordinator import PackageTrackerCoordinator

_LOGGER = logging.getLogger(__name__)
MAX_PENDING = 20


def _parse_time(value: str | None) -> time | None:
    if not value:
        return None
    try:
        return time.fromisoformat(value)
    except ValueError:
        return None


def shipped(change: Change) -> bool:
    """The first sign that a package left: label created or moving, coming from nothing or 'not found'."""
    return change.new_status in (STATUS_INFO_RECEIVED, STATUS_IN_TRANSIT) and change.old_status in (
        None, STATUS_NOT_FOUND)


class Announcer:
    """Decides what to say and where, and keeps news heard during quiet hours for later."""

    def __init__(self, hass: HomeAssistant, coordinator: PackageTrackerCoordinator) -> None:
        self.hass = hass
        self.coordinator = coordinator
        self.enabled = True
        self.notifications_enabled = True
        self.pending: list[str] = []
        self.last_message: str | None = None
        self.last_announced: str | None = None

    @property
    def options(self) -> dict:
        return self.coordinator.options

    def in_quiet_hours(self, now: datetime | None = None) -> bool:
        start, end = _parse_time(self.options.get(CONF_QUIET_START)), _parse_time(self.options.get(CONF_QUIET_END))
        if start is None or end is None or start == end:
            return False
        current = (now or dt_util.now()).time()
        if start < end:
            return start <= current < end
        return current >= start or current < end

    def wants(self, change: Change) -> bool:
        opts = self.options
        return (
            (change.new_status == STATUS_DELIVERED and opts.get(CONF_ANNOUNCE_DELIVERED, True))
            or (change.new_status in (STATUS_OUT_FOR_DELIVERY, STATUS_AVAILABLE_FOR_PICKUP)
                and opts.get(CONF_ANNOUNCE_OUT_FOR_DELIVERY))
            or (shipped(change) and opts.get(CONF_ANNOUNCE_SHIPPED))
            or (change.new_status == STATUS_EXCEPTION and opts.get(CONF_ANNOUNCE_DELIVERED, True))
        )

    async def async_notify(self, changes: list[Change]) -> None:
        """Push a Home Assistant notification for each wanted change (phones, or any notify service).

        Pushes are not held for quiet hours: phones have their own do-not-disturb.
        """
        services = list(self.options.get(CONF_NOTIFY_SERVICES) or [])
        statuses = set(self.options.get(CONF_NOTIFY_STATUSES) or [])
        if not services or not self.notifications_enabled:
            return
        say_items = self.options.get(CONF_SAY_ITEM_NAMES, True)
        for change in changes:
            if change.new_status in (STATUS_INFO_RECEIVED, STATUS_IN_TRANSIT):
                if not (shipped(change) and "shipped" in statuses):
                    continue
            elif change.new_status not in statuses:
                continue
            pkg = change.package
            link = tracking_link(pkg)
            data = {
                "title": notification_title(change),
                "message": change_sentence(change, say_items),
                "data": {
                    "tag": f"package_tracker_{pkg.id}",  # replaces the earlier push about the same package
                    "group": "package_tracker",
                    "url": link,  # iOS
                    "clickAction": link,  # Android
                    "notification_icon": "mdi:package-variant-closed",
                    "channel": "Packages",
                },
            }
            for service in services:
                name = service.removeprefix("notify.")
                await self._call("notify", name, data if name.startswith("mobile_app") else
                                 {"title": data["title"], "message": data["message"]})

    async def async_handle(self, changes: list[Change]) -> None:
        """Push notifications, then announce the changes that are wanted, now or after quiet hours."""
        await self.async_notify(changes)
        say_items = self.options.get(CONF_SAY_ITEM_NAMES, True)
        sentences = [change_sentence(c, say_items) for c in changes if self.wants(c)]
        if not sentences:
            return
        if not self.enabled:
            return
        if self.in_quiet_hours():
            self.pending = (self.pending + sentences)[-MAX_PENDING:]
            self.coordinator.async_save_soon()
            self.coordinator.async_update_listeners()
            return
        await self.async_speak(join_sentences(sentences))

    async def async_announce_pending(self) -> bool:
        """Say what was held back. Returns False when nothing was waiting."""
        if not self.pending:
            return False
        sentences, self.pending = self.pending, []
        count = len(sentences)
        intro = "You have one delivery update." if count == 1 else f"You have {count} delivery updates."
        await self.async_speak(join_sentences([intro, *sentences]))
        self.coordinator.async_save_soon()
        self.coordinator.async_update_listeners()
        return True

    async def async_announce_summary(self, media_players: list[str] | None = None) -> str:
        message = summary_sentence(
            self.coordinator.visible(), self.options.get(CONF_SAY_ITEM_NAMES, True), dt_util.now()
        )
        await self.async_speak(message, media_players=media_players)
        return message

    async def async_speak(self, message: str, media_players: list[str] | None = None,
                          satellites: list[str] | None = None) -> None:
        """Say a message on the configured speakers. Each speaker failing is logged, not raised."""
        opts = self.options
        players = media_players if media_players is not None else list(opts.get(CONF_MEDIA_PLAYERS) or [])
        sats = satellites if satellites is not None else (
            [] if media_players is not None else list(opts.get(CONF_SATELLITES) or []))
        tts_entity = opts.get(CONF_TTS_ENTITY)
        self.last_message = message
        self.last_announced = dt_util.utcnow().isoformat()
        self.hass.bus.async_fire(EVENT_ANNOUNCEMENT, {"message": message, "media_players": players,
                                                      "assist_satellites": sats})
        if opts.get(CONF_PERSISTENT_NOTIFICATION):
            persistent_notification.async_create(self.hass, message, "Packages", f"{DOMAIN}_last")

        if players and not tts_entity:
            _LOGGER.warning("Package Tracker: choose a text-to-speech engine in the options to speak on %s", players)
        volume = opts.get(CONF_VOLUME) or 0
        if players and tts_entity:
            if volume:
                await self._call("media_player", "volume_set",
                                 {"entity_id": players, "volume_level": round(float(volume) / 100, 2)})
            await self._call("tts", "speak", {
                "entity_id": tts_entity,
                "media_player_entity_id": players,
                "message": message,
                "cache": True,
            })
        for sat in sats:
            await self._call("assist_satellite", "announce", {"entity_id": sat, "message": message})
        self.coordinator.async_update_listeners()

    async def _call(self, domain: str, service: str, data: dict) -> None:
        if not self.hass.services.has_service(domain, service):
            _LOGGER.warning("Package Tracker: %s.%s is not available", domain, service)
            return
        try:
            await self.hass.services.async_call(domain, service, data, blocking=True)
        except (HomeAssistantError, ValueError) as err:
            _LOGGER.warning("Package Tracker: %s.%s failed: %s", domain, service, err)
