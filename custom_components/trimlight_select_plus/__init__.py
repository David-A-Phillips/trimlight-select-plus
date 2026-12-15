"""Home Assistant integration for legacy Trimlight controllers."""
import logging
from datetime import timedelta

from TrimPy import Animation
import voluptuous as vol

from homeassistant.const import Platform
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.storage import Store
from homeassistant.helpers import config_validation as cv, service
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .protocol import Controller
from .patterns import Library

DOMAIN = "trimlight_select_plus"
PLATFORMS = [Platform.LIGHT, Platform.BINARY_SENSOR]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
BYTE = vol.All(vol.Coerce(int), vol.Range(min=0, max=255))
SEGMENT = vol.ExactSequence([BYTE, BYTE, BYTE, vol.All(vol.Coerce(int), vol.Range(min=1, max=30))])


async def async_setup(hass, config):
    library = Library(Store(hass, 1, DOMAIN + ".patterns"))
    await library.load()
    hass.data[DOMAIN] = library

    async def edit_library(call):
        fields = dict(call.data)
        name = fields.pop("name")
        try:
            await library.update(name, fields if call.service == "save_pattern" else None)
        except ValueError as exc:
            raise HomeAssistantError(str(exc)) from exc

    name_schema = {vol.Required("name"): vol.All(str, str.strip, vol.Length(min=1, max=48))}
    options = {
        vol.Optional("animation", default="STATIC"): vol.In(list(Animation.__members__)),
        vol.Optional("speed", default=100): BYTE,
        vol.Optional("brightness", default=255): vol.All(BYTE, vol.Range(min=1)),
    }
    csv_schema = {vol.Required("colors"): str, **options}
    hass.services.async_register(
        DOMAIN, "save_pattern", edit_library, schema=vol.Schema({**name_schema, **csv_schema})
    )
    hass.services.async_register(
        DOMAIN, "delete_pattern", edit_library, schema=vol.Schema(name_schema)
    )
    actions = {
        "save_and_play": {**name_schema, **csv_schema},
        "show_csv": csv_schema,
        "show_pattern": {
            **options,
            vol.Required("segments"): vol.All([SEGMENT], vol.Length(min=1, max=7)),
        },
        "play_saved": {vol.Required("slot"): vol.All(BYTE, vol.Range(min=1))},
        "resume_timer": {},
    }
    for action, schema in actions.items():
        service.async_register_platform_entity_service(
            hass, DOMAIN, action, entity_domain=Platform.LIGHT,
            schema=schema, func=f"async_{action}",
        )
    return True


class Coordinator(DataUpdateCoordinator):
    def __init__(self, hass, entry):
        super().__init__(
            hass, logging.getLogger(__name__), name=entry.title,
            config_entry=entry, update_interval=timedelta(minutes=2),
        )
        self.library = hass.data[DOMAIN]
        self.client = Controller(entry.data["host"], dt_util.now)

    async def _async_update_data(self):
        try:
            return await self.client.exchange()
        except (OSError, EOFError, ValueError) as exc:
            raise UpdateFailed(f"Select Plus handshake failed: {exc}") from exc


async def async_setup_entry(hass, entry):
    entry.runtime_data = coordinator = Coordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass, entry):
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
