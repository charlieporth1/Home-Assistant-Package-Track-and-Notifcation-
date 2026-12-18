"""Turn spoken announcements on or off."""
from __future__ import annotations

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import PackageTrackerEntity


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities([AnnouncementSwitch(entry.runtime_data, "announcements", "enabled", "mdi:bullhorn-variant"),
                        AnnouncementSwitch(entry.runtime_data, "notifications", "notifications_enabled",
                                           "mdi:cellphone-message")])


class AnnouncementSwitch(PackageTrackerEntity, SwitchEntity):
    """Spoken announcements on/off, or package push notifications on/off."""

    def __init__(self, coordinator, key: str, attr: str, icon: str) -> None:
        super().__init__(coordinator, key)
        self._attr = attr
        self._attr_icon = icon

    @property
    def is_on(self) -> bool:
        return getattr(self.coordinator.announcer, self._attr)

    async def async_turn_on(self, **kwargs) -> None:
        self._set(True)

    async def async_turn_off(self, **kwargs) -> None:
        self._set(False)

    def _set(self, value: bool) -> None:
        setattr(self.coordinator.announcer, self._attr, value)
        self.coordinator.async_save_soon()
        self.coordinator.async_update_listeners()
