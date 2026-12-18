"""Buttons. Exposed to Google Assistant they work as scenes: "Hey Google, activate package update"."""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import PackageTrackerEntity


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    c = entry.runtime_data
    async_add_entities([
        TrackerButton(c, "announce_summary", "mdi:account-voice", lambda: c.announcer.async_announce_summary()),
        TrackerButton(c, "announce_pending", "mdi:bell-ring", lambda: c.announcer.async_announce_pending()),
        TrackerButton(c, "refresh", "mdi:refresh", lambda: c.async_request_refresh()),
    ])


class TrackerButton(PackageTrackerEntity, ButtonEntity):
    def __init__(self, coordinator, key: str, icon: str, action) -> None:
        super().__init__(coordinator, key)
        self._attr_icon = icon
        self._action = action

    async def async_press(self) -> None:
        await self._action()
