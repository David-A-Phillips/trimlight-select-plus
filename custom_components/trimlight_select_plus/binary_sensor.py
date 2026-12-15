"""Connection health independent of the last lighting command."""
from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import DOMAIN


async def async_setup_entry(hass, entry, async_add_entities):
    child_light = None
    if entry.runtime_data.parent:
        child_light = er.async_get(hass).async_get_entity_id("light", DOMAIN, entry.unique_id)
    async_add_entities([Connection(entry, child_light)])


class Connection(CoordinatorEntity, BinarySensorEntity):
    _attr_has_entity_name = True
    _attr_name = "Connection"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY

    def __init__(self, entry, child_light):
        self._child_light = child_light
        super().__init__(entry.runtime_data)
        self._attr_unique_id = f"{entry.unique_id}_connection"
        self._attr_device_info = {"identifiers": {(DOMAIN, entry.unique_id)},
                                  "name": entry.title, "manufacturer": "Trimlight",
                                  "model": "Select Plus"}

    @property
    def available(self):
        return True

    @property
    def is_on(self):
        return self.coordinator.last_update_success

    @property
    def extra_state_attributes(self):
        data = self.coordinator.data
        return {"trimlight_child_light": self._child_light, "controller_name": data.name, "pixel_count": data.pixels,
                "controller_mode": data.mode if self.is_on else None,
                "host": self.coordinator.client.host}
