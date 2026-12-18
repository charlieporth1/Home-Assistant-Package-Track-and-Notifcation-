"""Set up Package Tracker: a 17TRACK API key, then announcements and notifications."""
from __future__ import annotations

import hashlib
import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
    TimeSelector,
)

from .const import (
    CONF_ANNOUNCE_AFTER_QUIET,
    CONF_ANNOUNCE_DELIVERED,
    CONF_ANNOUNCE_OUT_FOR_DELIVERY,
    CONF_ANNOUNCE_SHIPPED,
    CONF_API_KEY,
    CONF_EXPOSE_GOOGLE,
    CONF_KEEP_DELIVERED_DAYS,
    CONF_MEDIA_PLAYERS,
    CONF_NOTIFY_SERVICES,
    CONF_NOTIFY_STATUSES,
    CONF_PERSISTENT_NOTIFICATION,
    CONF_QUIET_END,
    CONF_QUIET_START,
    CONF_SATELLITES,
    CONF_SAY_ITEM_NAMES,
    CONF_SCAN_INTERVAL,
    CONF_TTS_ENTITY,
    CONF_VOLUME,
    DEFAULT_OPTIONS,
    DOMAIN,
    NAME,
)
from .seventeentrack import SeventeenTrack, SeventeenTrackAuthError, SeventeenTrackError

_LOGGER = logging.getLogger(__name__)

ANNOUNCE_KEYS = (CONF_TTS_ENTITY, CONF_MEDIA_PLAYERS, CONF_SATELLITES, CONF_ANNOUNCE_DELIVERED,
                 CONF_ANNOUNCE_OUT_FOR_DELIVERY, CONF_ANNOUNCE_SHIPPED, CONF_SAY_ITEM_NAMES, CONF_QUIET_START,
                 CONF_QUIET_END, CONF_ANNOUNCE_AFTER_QUIET, CONF_VOLUME, CONF_EXPOSE_GOOGLE,
                 CONF_PERSISTENT_NOTIFICATION, CONF_NOTIFY_SERVICES, CONF_NOTIFY_STATUSES)
TRACKING_KEYS = (CONF_SCAN_INTERVAL, CONF_KEEP_DELIVERED_DAYS)


def _num(low: float, high: float, step: float = 1, slider: bool = False, unit: str | None = None) -> NumberSelector:
    config = NumberSelectorConfig(min=low, max=high, step=step,
                                  mode=NumberSelectorMode.SLIDER if slider else NumberSelectorMode.BOX)
    if unit:
        config["unit_of_measurement"] = unit
    return NumberSelector(config)


def key_schema() -> vol.Schema:
    return vol.Schema({vol.Required(CONF_API_KEY): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))})


def tracking_schema() -> vol.Schema:
    return vol.Schema({
        vol.Optional(CONF_API_KEY): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
        vol.Optional(CONF_SCAN_INTERVAL): _num(5, 240, unit="min"),
        vol.Optional(CONF_KEEP_DELIVERED_DAYS): _num(1, 30, unit="days"),
    })


NOTIFY_STATUS_OPTIONS = ["shipped", "out_for_delivery", "available_for_pickup", "delivered", "exception"]


def notify_targets(hass) -> list[SelectOptionDict]:
    """notify.* actions that can take a message: phones (mobile_app_*) first, then the rest."""
    names = sorted(hass.services.async_services_for_domain("notify"),
                   key=lambda n: (not n.startswith("mobile_app_"), n))
    skip = {"send_message", "persistent_notification"}
    return [SelectOptionDict(value=f"notify.{n}", label=f"notify.{n}") for n in names if n not in skip]


def announce_schema(hass=None) -> vol.Schema:
    targets = notify_targets(hass) if hass else []
    return vol.Schema({
        vol.Optional(CONF_TTS_ENTITY): EntitySelector(EntitySelectorConfig(domain="tts")),
        vol.Optional(CONF_MEDIA_PLAYERS):
            EntitySelector(EntitySelectorConfig(domain="media_player", multiple=True)),
        vol.Optional(CONF_SATELLITES):
            EntitySelector(EntitySelectorConfig(domain="assist_satellite", multiple=True)),
        vol.Optional(CONF_ANNOUNCE_DELIVERED): BooleanSelector(),
        vol.Optional(CONF_ANNOUNCE_OUT_FOR_DELIVERY): BooleanSelector(),
        vol.Optional(CONF_ANNOUNCE_SHIPPED): BooleanSelector(),
        vol.Optional(CONF_SAY_ITEM_NAMES): BooleanSelector(),
        vol.Optional(CONF_QUIET_START): TimeSelector(),
        vol.Optional(CONF_QUIET_END): TimeSelector(),
        vol.Optional(CONF_ANNOUNCE_AFTER_QUIET): BooleanSelector(),
        vol.Optional(CONF_VOLUME): _num(0, 100, 5, slider=True, unit="%"),
        vol.Optional(CONF_EXPOSE_GOOGLE): BooleanSelector(),
        vol.Optional(CONF_PERSISTENT_NOTIFICATION): BooleanSelector(),
        vol.Optional(CONF_NOTIFY_SERVICES): SelectSelector(SelectSelectorConfig(
            options=targets, multiple=True, custom_value=True, mode=SelectSelectorMode.DROPDOWN)),
        vol.Optional(CONF_NOTIFY_STATUSES): SelectSelector(SelectSelectorConfig(
            options=NOTIFY_STATUS_OPTIONS, multiple=True, translation_key="notify_status",
            mode=SelectSelectorMode.LIST)),
    })


def _merge(current: dict, keys: tuple, user_input: dict) -> dict:
    """Current options with this form's fields replaced; a field left empty goes back to its default."""
    return {**current, **{k: DEFAULT_OPTIONS[k] for k in keys}, **_clean(user_input)}


def _clean(user_input: dict) -> dict:
    out = dict(user_input)
    for key in (CONF_SCAN_INTERVAL, CONF_KEEP_DELIVERED_DAYS, CONF_VOLUME):
        if key in out and out[key] is not None:
            out[key] = int(out[key])
    if isinstance(out.get(CONF_API_KEY), str):
        out[CONF_API_KEY] = out[CONF_API_KEY].strip()
    return out


def key_id(key: str) -> str:
    """The entry's unique id: a hash, so the key itself is not shown anywhere."""
    return "17track:" + hashlib.sha256(key.encode()).hexdigest()[:16]


async def validate_key(hass, key: str) -> str | None:
    """An error code, or None when 17TRACK takes the key."""
    try:
        await SeventeenTrack(async_get_clientsession(hass), key).validate()
    except SeventeenTrackAuthError:
        return "invalid_key"
    except SeventeenTrackError:
        return "cannot_connect"
    return None


class PackageTrackerFlowHandler(ConfigFlow, domain=DOMAIN):
    """Config flow."""

    VERSION = 1

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}
        self._options: dict[str, Any] = dict(DEFAULT_OPTIONS)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return PackageTrackerOptionsFlow()

    async def async_step_user(self, user_input: dict | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            key = user_input[CONF_API_KEY].strip()
            await self.async_set_unique_id(key_id(key))
            self._abort_if_unique_id_configured()
            error = await validate_key(self.hass, key)
            if error is None:
                self._data = {CONF_API_KEY: key}
                return await self.async_step_announce()
            errors["base" if error == "cannot_connect" else CONF_API_KEY] = error
        return self.async_show_form(step_id="user", data_schema=key_schema(), errors=errors,
                                    description_placeholders={"url": "https://api.17track.net/en/admin/settings"})

    async def async_step_announce(self, user_input: dict | None = None) -> ConfigFlowResult:
        if user_input is not None:
            self._options = _merge(self._options, ANNOUNCE_KEYS, user_input)
            return self.async_create_entry(title=NAME, data=self._data, options=self._options)
        return self.async_show_form(step_id="announce", data_schema=self.add_suggested_values_to_schema(
            announce_schema(self.hass), self._options))


class PackageTrackerOptionsFlow(OptionsFlow):
    """Change the key, polling and announcements later."""

    @property
    def _current(self) -> dict:
        return {**DEFAULT_OPTIONS, **self.config_entry.options}

    async def async_step_init(self, user_input: dict | None = None) -> ConfigFlowResult:
        return self.async_show_menu(step_id="init", menu_options=["tracking", "announce"])

    async def async_step_tracking(self, user_input: dict | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            values = _merge(self._current, TRACKING_KEYS, user_input)
            key = values.pop(CONF_API_KEY, None)
            if key and key != self.config_entry.data.get(CONF_API_KEY):
                error = await validate_key(self.hass, key)
                if error:
                    errors["base" if error == "cannot_connect" else CONF_API_KEY] = error
                else:
                    self.hass.config_entries.async_update_entry(
                        self.config_entry, data={**self.config_entry.data, CONF_API_KEY: key})
            if not errors:
                return self.async_create_entry(data=values)
        shown = {k: v for k, v in (user_input or self._current).items() if k != CONF_API_KEY}
        return self.async_show_form(step_id="tracking", errors=errors,
                                    data_schema=self.add_suggested_values_to_schema(tracking_schema(), shown))

    async def async_step_announce(self, user_input: dict | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=_merge(self._current, ANNOUNCE_KEYS, user_input))
        return self.async_show_form(step_id="announce", data_schema=self.add_suggested_values_to_schema(
            announce_schema(self.hass), self._current))
