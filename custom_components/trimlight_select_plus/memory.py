"""Home Assistant actions for controller pattern memory."""
import asyncio
from uuid import uuid4

from TrimPy import Animation
import voluptuous as vol

from homeassistant.core import SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv, service
from homeassistant.helpers.storage import Store

from .patterns import parse_colors
from .protocol import Record, copy_records


def register(hass, domain, library):
    lock = asyncio.Lock()

    def resolve(entity_id):
        for entry in hass.config_entries.async_entries(domain):
            coordinator = getattr(entry, "runtime_data", None)
            if getattr(getattr(coordinator, "light", None), "entity_id", None) == entity_id:
                return coordinator
        raise HomeAssistantError(f"Select a loaded Trimlight light instead of {entity_id}")

    async def handle(call):
        async with lock:
            try:
                result = await run(call.service, call.data)
            except (OSError, EOFError, ValueError, KeyError) as exc:
                raise HomeAssistantError(f"Controller memory: {exc or type(exc).__name__}") from exc
            return result if call.return_response else None

    async def run(action, data):
        if action == "sync_children":
            primary = resolve(data["source"])
            children = primary.followers()
            if not children or any(child is None for _, child in children):
                raise ValueError("Connect all configured children before syncing")
            source = await primary.scan()
            if not source:
                raise ValueError("Source has no saved patterns")
            return {"children": [
                {"name": title, **await transfer(child, source, data["apply"])}
                for title, child in children
            ]}
        dest = resolve(data["destination"])
        if action == "read_patterns":
            records = await dest.scan()
            return {"patterns": [{"slot": n, **item.details()} for n, item in records.items()]}
        if action == "sync_patterns":
            src = resolve(data["source"])
            if src.client.host == dest.client.host:
                raise ValueError("Source and destination must be different")
            source = await src.scan()
            if not source:
                raise ValueError("Source has no saved patterns")
        else:
            name = data["name"]
            item = library.items.get(name)
            if not item:
                raise ValueError(f"No Home Assistant design named {name}")
            source = {data["slot"]: Record.design(
                name, parse_colors(item["colors"]), Animation[item["animation"]].value,
                item["speed"], item["brightness"]
            )}

        return await transfer(dest, source, data["apply"])

    async def transfer(dest, source, apply):
        identity = dest.data
        current = await dest.scan()

        async def backup(records):
            key = f"{domain}.backup.{uuid4().hex}"
            await Store(hass, 1, key).async_save({
                "controller": identity.name,
                "slots": {str(n): item.raw.hex() for n, item in records.items()},
            })
            return key

        result = await copy_records(dest.client, identity, source, current, backup,
                                    apply=apply)
        if result["verified"] and dest.light:
            dest.light.set_records({**current, **source})
        return result

    target = {vol.Required("destination"): cv.entity_id}
    write = {**target, vol.Optional("apply", default=False): cv.boolean}
    for name, schema in {
        "read_patterns": target,
        "sync_children": {vol.Required("source"): cv.entity_id,
                          vol.Optional("apply", default=False): cv.boolean},
        "sync_patterns": {**write, vol.Required("source"): cv.entity_id},
        "write_pattern": {**write, vol.Required("name"): str,
                          vol.Required("slot"): vol.All(vol.Coerce(int), vol.Range(min=1, max=30))},
    }.items():
        service.async_register_admin_service(
            hass, domain, name, handle, schema=vol.Schema(schema),
            supports_response=SupportsResponse.OPTIONAL,
        )
