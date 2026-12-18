"""On while delivery news is waiting to be announced, like Alexa's yellow ring."""
from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import PackageTrackerEntity


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities([PendingSensor(entry.runtime_data)])


class PendingSensor(PackageTrackerEntity, BinarySensorEntity):
    _attr_icon = "mdi:bell-badge"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "announcement_pending")

    @property
    def is_on(self) -> bool:
        return bool(self.coordinator.announcer.pending)

    @property
    def extra_state_attributes(self) -> dict:
        return {"messages": list(self.coordinator.announcer.pending)}
