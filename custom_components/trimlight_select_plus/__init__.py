"""Home Assistant integration for legacy Trimlight controllers."""
import logging
from pathlib import Path
from datetime import timedelta

from TrimPy import Animation
import voluptuous as vol

from homeassistant.components import frontend
from homeassistant.components.http import StaticPathConfig
from homeassistant.const import Platform
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.storage import Store
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers import config_validation as cv, service
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from . import memory
from .protocol import Controller
from .patterns import Library

DOMAIN = "trimlight_select_plus"
CONTROLS = [Platform.BINARY_SENSOR, Platform.SELECT, Platform.NUMBER, Platform.TEXT]
PLATFORMS = [Platform.LIGHT, *CONTROLS]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
BYTE = vol.All(vol.Coerce(int), vol.Range(min=0, max=255))
SEGMENT = vol.ExactSequence([BYTE, BYTE, BYTE, vol.All(vol.Coerce(int), vol.Range(min=1, max=30))])


async def async_setup(hass, config):
    url = "/trimlight_select_plus/trimlight-status.js"
    await hass.http.async_register_static_paths([
        StaticPathConfig(url, str(Path(__file__).with_name("trimlight-status.js")), False)
    ])
    frontend.add_extra_js_url(hass, url)
    library = Library(Store(hass, 1, DOMAIN + ".patterns"))
    await library.load()
    hass.data[DOMAIN] = library
    memory.register(hass, DOMAIN, library)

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
        "play_named": name_schema,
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
        self.entry_id = entry.entry_id
        self.parent = entry.options.get("parent")
        self.light = None
        self.client = Controller(entry.data["host"], dt_util.now)

        self.history = Store(hass, 1, f"{DOMAIN}.last.{entry.entry_id}")
        self.last_pattern = None

    def followers(self):
        return [(entry.title, self.library.controllers.get(entry.entry_id))
                for entry in self.hass.config_entries.async_entries(DOMAIN)
                if entry.options.get("parent") == self.entry_id and not entry.disabled_by]

    def notify_parent(self):
        parent = self.library.controllers.get(self.parent)
        if parent and parent.light:
            parent.light.async_write_ha_state()

    def remember(self, snapshot):
        self.last_pattern = snapshot
        self.history.async_delay_save(lambda: self.last_pattern, 1)

    async def scan(self):
        records = await self.client.read_slots(expected=self.data)
        if self.light:
            self.light.set_records(records)
        return records

    async def discover(self, now=None):
        try:
            await self.scan()
        except (OSError, EOFError, ValueError) as exc:
            logging.getLogger(__name__).warning("Pattern discovery failed for %s: %r", self.data.name, exc)

    async def _async_update_data(self):
        try:
            return await self.client.exchange()
        except (OSError, EOFError, ValueError) as exc:
            raise UpdateFailed(f"Select Plus handshake failed: {exc}") from exc


async def async_setup_entry(hass, entry):
    entry.runtime_data = coordinator = Coordinator(hass, entry)
    coordinator.last_pattern = await coordinator.history.async_load()
    await coordinator.async_config_entry_first_refresh()
    coordinator.library.controllers[entry.entry_id] = coordinator

    def remove():
        coordinator.library.controllers.pop(entry.entry_id, None)
        coordinator.notify_parent()

    entry.async_on_unload(remove)
    if coordinator.parent:
        await hass.config_entries.async_forward_entry_setups(entry, [Platform.BINARY_SENSOR])
        entry.async_on_unload(coordinator.async_add_listener(coordinator.notify_parent))
        coordinator.notify_parent()
        return True
    # Set up the shared light before its companion controls.
    await hass.config_entries.async_forward_entry_setups(entry, [Platform.LIGHT])
    await hass.config_entries.async_forward_entry_setups(entry, CONTROLS)
    entry.async_on_unload(async_track_time_interval(hass, coordinator.discover, timedelta(minutes=10)))
    entry.async_create_background_task(hass, coordinator.discover(), "Read Trimlight patterns")
    return True


async def async_unload_entry(hass, entry):
    platforms = [Platform.BINARY_SENSOR] if entry.runtime_data.parent else PLATFORMS
    return await hass.config_entries.async_unload_platforms(entry, platforms)
