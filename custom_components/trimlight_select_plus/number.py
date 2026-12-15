"""Native animation speed slider."""
from homeassistant.components.number import NumberEntity, NumberMode
from .control import PatternControl

PARALLEL_UPDATES = 0


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([Speed(entry, "speed")])


class Speed(PatternControl, NumberEntity):
    _attr_name = "Speed"
    _attr_icon = "mdi:speedometer"
    _attr_native_min_value = 0
    _attr_native_max_value = 255
    _attr_native_step = 1
    _attr_mode = NumberMode.SLIDER

    @property
    def native_value(self):
        return self.light.speed

    async def async_set_native_value(self, value):
        await self.light.async_edit(speed=int(value))
