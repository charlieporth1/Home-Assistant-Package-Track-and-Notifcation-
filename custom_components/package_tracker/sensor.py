"""Package count sensors. The 'packages' sensor carries the full list for the card."""
from __future__ import annotations

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    ACTIVE_STATUSES,
    STATUS_AVAILABLE_FOR_PICKUP,
    STATUS_EXCEPTION,
    STATUS_INFO_RECEIVED,
    STATUS_IN_TRANSIT,
    STATUS_NOT_FOUND,
    STATUS_OUT_FOR_DELIVERY,
)
from .messages import describe
from .entity import PackageTrackerEntity


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    coordinator = entry.runtime_data
    entities = [
        PackagesSensor(coordinator),
        CountSensor(coordinator, "in_transit", {STATUS_INFO_RECEIVED, STATUS_IN_TRANSIT}, "mdi:truck-fast"),
        CountSensor(coordinator, "out_for_delivery", {STATUS_OUT_FOR_DELIVERY}, "mdi:truck-delivery"),
        CountSensor(coordinator, "ready_for_pickup", {STATUS_AVAILABLE_FOR_PICKUP}, "mdi:store-marker"),
        CountSensor(coordinator, "not_found", {STATUS_NOT_FOUND}, "mdi:package-variant"),
        CountSensor(coordinator, "problems", {STATUS_EXCEPTION}, "mdi:package-variant-remove"),
        DeliveredTodaySensor(coordinator),
        LastAnnouncementSensor(coordinator),
    ]
    async_add_entities(entities)


def _label(pkg) -> str:
    return pkg.name or f"{describe(pkg, False)[0].upper()}{describe(pkg, False)[1:]} ({pkg.tracking_number})"


class PackagesSensor(PackageTrackerEntity, SensorEntity):
    """Open packages; the attributes list every package, for the card and templates."""

    _attr_icon = "mdi:package-variant-closed"
    _attr_native_unit_of_measurement = "packages"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _unrecorded_attributes = frozenset({"packages", "sources", "pending_announcements"})

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "packages")

    @property
    def native_value(self) -> int:
        return sum(1 for p in self.coordinator.visible() if p.status in ACTIVE_STATUSES)

    @property
    def extra_state_attributes(self) -> dict:
        c = self.coordinator
        return {
            "package_tracker": True,
            "config_entry_id": c.config_entry.entry_id,
            "packages": [p.as_dict() for p in c.visible()],
            "sources": c.sources,
            "pending_announcements": list(c.announcer.pending),
            "announcements_enabled": c.announcer.enabled,
            "notifications_enabled": c.announcer.notifications_enabled,
            "quiet_hours": c.announcer.in_quiet_hours(),
        }


class CountSensor(PackageTrackerEntity, SensorEntity):
    _attr_native_unit_of_measurement = "packages"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator, key: str, statuses: set[str], icon: str) -> None:
        super().__init__(coordinator, key)
        self._statuses = statuses
        self._attr_icon = icon

    def _matching(self):
        return [p for p in self.coordinator.visible() if p.status in self._statuses]

    @property
    def native_value(self) -> int:
        return len(self._matching())

    @property
    def extra_state_attributes(self) -> dict:
        return {"items": [_label(p) for p in self._matching()]}


class DeliveredTodaySensor(PackageTrackerEntity, SensorEntity):
    _attr_icon = "mdi:package-variant-closed-check"
    _attr_native_unit_of_measurement = "packages"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "delivered_today")

    @property
    def native_value(self) -> int:
        return len(self.coordinator.delivered_today())

    @property
    def extra_state_attributes(self) -> dict:
        return {"items": [_label(p) for p in self.coordinator.delivered_today()]}


class LastAnnouncementSensor(PackageTrackerEntity, SensorEntity):
    _attr_icon = "mdi:bullhorn"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "last_announcement")

    @property
    def native_value(self) -> str | None:
        msg = self.coordinator.announcer.last_message
        return msg[:250] if msg else None

    @property
    def extra_state_attributes(self) -> dict:
        return {"announced_at": self.coordinator.announcer.last_announced}
