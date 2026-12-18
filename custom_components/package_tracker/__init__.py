"""Package Tracker: 17TRACK package tracking with spoken delivery announcements and phone notifications."""
from __future__ import annotations

import logging
from pathlib import Path

import voluptuous as vol

from homeassistant.components import panel_custom
from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .const import (
    CONF_EXPOSE_GOOGLE,
    DOMAIN,
    PANEL_URL,
    STATIC_URL,
    STATUS_DELIVERED,
    VERSION,
)
from .coordinator import PackageTrackerCoordinator

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.BINARY_SENSOR, Platform.BUTTON, Platform.SENSOR, Platform.SWITCH]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type PackageTrackerConfigEntry = ConfigEntry[PackageTrackerCoordinator]

ENTRY = vol.Optional("config_entry_id")


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Serve the card and the Packages panel, and register actions."""
    await hass.http.async_register_static_paths(
        [StaticPathConfig(STATIC_URL, str(Path(__file__).parent / "frontend"), cache_headers=False)]
    )
    add_extra_js_url(hass, f"{STATIC_URL}/package-tracker-card.js?v={VERSION}")
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PANEL_URL,
        webcomponent_name="package-tracker-panel",
        module_url=f"{STATIC_URL}/package-tracker-panel.js?v={VERSION}",
        sidebar_title="Packages",
        sidebar_icon="mdi:package-variant-closed",
        require_admin=False,
        config={},
    )
    _register_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: PackageTrackerConfigEntry) -> bool:
    coordinator = PackageTrackerCoordinator(hass, entry)
    await coordinator.async_load()
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    coordinator.async_start_listeners()
    entry.async_on_unload(coordinator.async_stop_listeners)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    if coordinator.options.get(CONF_EXPOSE_GOOGLE):
        _expose_to_google(hass, entry)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: PackageTrackerConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_reload(hass: HomeAssistant, entry: PackageTrackerConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


def _expose_to_google(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Expose the announce buttons and the announcement switch to Google Assistant (Home Assistant Cloud).

    Google lists buttons as scenes: "Hey Google, activate package update".
    """
    try:
        from homeassistant.components.homeassistant.exposed_entities import async_expose_entity
        from homeassistant.helpers import entity_registry as er
    except ImportError:
        return
    registry = er.async_get(hass)
    for reg in er.async_entries_for_config_entry(registry, entry.entry_id):
        if reg.domain in ("button", "switch"):
            try:
                async_expose_entity(hass, "cloud.google_assistant", reg.entity_id, True)
            except (KeyError, ValueError, AttributeError) as err:
                _LOGGER.debug("Could not expose %s to Google: %s", reg.entity_id, err)


# --- actions -----------------------------------------------------------------------------------

def _coordinators(hass: HomeAssistant, call: ServiceCall) -> list[PackageTrackerCoordinator]:
    entries = [e for e in hass.config_entries.async_loaded_entries(DOMAIN)]
    wanted = call.data.get("config_entry_id")
    if wanted:
        entries = [e for e in entries if e.entry_id == wanted]
    if not entries:
        raise ServiceValidationError("No Package Tracker entry is loaded" + (f" with id {wanted}" if wanted else ""))
    return [e.runtime_data for e in entries]


def _register_services(hass: HomeAssistant) -> None:
    async def refresh(call: ServiceCall) -> None:
        for coordinator in _coordinators(hass, call):
            await coordinator.async_request_refresh()

    async def announce_summary(call: ServiceCall) -> ServiceResponse:
        messages = []
        for coordinator in _coordinators(hass, call)[:1]:
            messages.append(await coordinator.announcer.async_announce_summary(call.data.get("media_player")))
        return {"message": " ".join(messages)}

    async def announce_pending(call: ServiceCall) -> None:
        for coordinator in _coordinators(hass, call):
            await coordinator.announcer.async_announce_pending()

    async def test_announcement(call: ServiceCall) -> None:
        coordinator = _coordinators(hass, call)[0]
        await coordinator.announcer.async_speak(
            call.data.get("message") or "This is a test of package announcements.",
            media_players=call.data.get("media_player"),
        )

    async def add_package(call: ServiceCall) -> ServiceResponse:
        coordinator = _coordinators(hass, call)[0]
        pkg = await coordinator.async_add(call.data["tracking_number"], call.data.get("name"),
                                          call.data.get("carrier"))
        return {"package_id": pkg.id if pkg else None, "tracking_number": pkg.tracking_number if pkg else None}

    def _find(call: ServiceCall):
        ref = call.data["package"]
        for coordinator in _coordinators(hass, call):
            pkg = coordinator.find(ref)
            if pkg:
                return coordinator, pkg
        raise ServiceValidationError(f"No package with id or tracking number {ref}")

    async def rename_package(call: ServiceCall) -> None:
        coordinator, pkg = _find(call)
        await coordinator.async_rename(pkg, call.data["name"])

    async def remove_package(call: ServiceCall) -> None:
        if call.data.get("package"):
            coordinator, pkg = _find(call)
            await coordinator.async_remove(pkg)
        if call.data.get("all_delivered"):
            for coordinator in _coordinators(hass, call):
                for pkg in [p for p in coordinator.book.packages.values() if p.status == STATUS_DELIVERED]:
                    await coordinator.async_remove(pkg)

    async def clear_pending(call: ServiceCall) -> None:
        for coordinator in _coordinators(hass, call):
            coordinator.announcer.pending = []
            coordinator.async_save_soon()
            coordinator.async_update_listeners()

    players = vol.All(cv.ensure_list, [cv.entity_id])
    hass.services.async_register(DOMAIN, "refresh", refresh, vol.Schema({ENTRY: str}))
    hass.services.async_register(DOMAIN, "announce_summary", announce_summary,
                                 vol.Schema({ENTRY: str, vol.Optional("media_player"): players}),
                                 supports_response=SupportsResponse.OPTIONAL)
    hass.services.async_register(DOMAIN, "announce_pending", announce_pending, vol.Schema({ENTRY: str}))
    hass.services.async_register(DOMAIN, "clear_pending", clear_pending, vol.Schema({ENTRY: str}))
    hass.services.async_register(DOMAIN, "test_announcement", test_announcement, vol.Schema({
        ENTRY: str, vol.Optional("message"): str, vol.Optional("media_player"): players}))
    hass.services.async_register(DOMAIN, "add_package", add_package, vol.Schema({
        ENTRY: str,
        vol.Required("tracking_number"): cv.string,
        vol.Optional("name"): cv.string,
        vol.Optional("carrier"): vol.Coerce(int),
    }), supports_response=SupportsResponse.OPTIONAL)
    hass.services.async_register(DOMAIN, "rename_package", rename_package, vol.Schema({
        ENTRY: str, vol.Required("package"): cv.string, vol.Required("name"): cv.string}))
    hass.services.async_register(DOMAIN, "remove_package", remove_package, vol.Schema({
        ENTRY: str, vol.Optional("package"): cv.string, vol.Optional("all_delivered", default=False): bool}))
