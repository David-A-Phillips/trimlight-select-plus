"""Native animation selector."""
from homeassistant.components.select import SelectEntity
from TrimPy import Animation
from .control import PatternControl

PARALLEL_UPDATES = 0


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([AnimationSelect(entry, "animation")])


class AnimationSelect(PatternControl, SelectEntity):
    _attr_name = "Animation"
    _attr_icon = "mdi:motion-play-outline"
    _attr_options = list(Animation.__members__)

    @property
    def current_option(self):
        return self.light.animation

    async def async_select_option(self, option):
        await self.light.async_edit(animation=option)
