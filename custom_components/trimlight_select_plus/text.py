"""Native CSV color editor."""
from homeassistant.components.text import TextEntity
from .control import PatternControl

PARALLEL_UPDATES = 0


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([Colors(entry, "color_pattern")])


class Colors(PatternControl, TextEntity):
    _attr_name = "Color pattern"
    _attr_icon = "mdi:palette-outline"
    _attr_native_min = 1
    _attr_native_max = 255

    @property
    def native_value(self):
        return self.light.colors

    async def async_set_value(self, value):
        await self.light.async_edit(colors=value)
