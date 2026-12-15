"""Assumed-state light. Keep previews in memory so dimming preserves the design."""
from TrimPy import Animation
from homeassistant.components.light import (
    ATTR_BRIGHTNESS, ATTR_EFFECT, ATTR_RGB_COLOR, ColorMode, LightEntity, LightEntityFeature,
)
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import DOMAIN
from .patterns import parse_colors
from .protocol import MANUAL, TIMER, preview, saved

PARALLEL_UPDATES = 0
EFFECTS = ["New Year", "Valentine's Day", "St Patrick's Day", "Mother's Day",
           "Independence Day", "Default", "Halloween", "Thanksgiving", "Christmas"]


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([SelectLight(entry)])


class SelectLight(CoordinatorEntity, LightEntity):
    _attr_has_entity_name = True
    _attr_name = None
    _attr_assumed_state = True
    _attr_supported_color_modes = {ColorMode.RGB}
    _attr_color_mode = ColorMode.RGB
    _attr_supported_features = LightEntityFeature.EFFECT

    def __init__(self, entry):
        super().__init__(entry.runtime_data)
        self._attr_unique_id = entry.unique_id
        self._attr_device_info = {"identifiers": {(DOMAIN, entry.unique_id)},
                                  "name": entry.title, "manufacturer": "Trimlight",
                                  "model": "Select Plus"}
        self._library = self.coordinator.library
        self._slots = {}
        self._named = None
        self._refresh_effects()
        self._segments = None
        self._animation = "STATIC"
        self._speed = 100
        self._level = 255
        self._slot = None
        self._mode = None

    def _refresh_effects(self):
        self._attr_effect_list = EFFECTS + list(self._slots) + [
            f"HA: {name}" for name in sorted(self._library.items)
        ]

    async def async_added_to_hass(self):
        await super().async_added_to_hass()

        def changed():
            self._refresh_effects()
            if self._named and self._named not in self._attr_effect_list:
                self._named = self._attr_effect = None
            self.async_write_ha_state()

        self._library.listeners.add(changed)
        self.async_on_remove(lambda: self._library.listeners.discard(changed))

    @property
    def is_on(self):
        # Report manual control. Scheduled illumination is not observable.
        mode = self.coordinator.data.mode
        return None if mode is None else mode == "manual"

    @property
    def extra_state_attributes(self):
        attrs = {"last_command": self._mode, "controller_mode": self.coordinator.data.mode}
        if self._mode == "preview":
            attrs.update(segments=self._segments, animation=self._animation, speed=self._speed)
        elif self._mode == "saved":
            attrs["slot"] = self._slot
        return attrs

    async def _send(self, *frames):
        try:
            info = await self.coordinator.client.apply_mode(*frames)
        except (OSError, EOFError, ValueError) as exc:
            self.coordinator.async_set_update_error(exc)
            raise HomeAssistantError(f"Trimlight command failed: {exc}") from exc
        self.coordinator.async_set_updated_data(info)
        expected = "timer" if frames[0] == TIMER else "manual"
        if info.mode != expected:
            raise HomeAssistantError(
                f"{info.name} reported {info.mode or 'unknown'} after requesting {expected} mode"
            )

    async def async_save_and_play(self, name, colors, animation, speed, brightness):
        """Store the complete pattern before playback so scenes can recall it."""
        pattern = dict(colors=colors, animation=animation, speed=speed, brightness=brightness)
        try:
            await self._library.update(name, pattern)
        except ValueError as exc:
            raise HomeAssistantError(str(exc)) from exc
        await self.async_turn_on(effect=f"HA: {name}")

    async def async_show_csv(self, colors, animation, speed, brightness):
        try:
            segments = parse_colors(colors)
        except ValueError as exc:
            raise HomeAssistantError(str(exc)) from exc
        await self.async_show_pattern(segments, animation, speed, brightness)

    async def async_show_pattern(self, segments, animation, speed, brightness, *, named=None):
        command = preview(segments, Animation[animation].value, speed, brightness)
        await self._send(MANUAL, command)
        self._segments, self._animation, self._speed = segments, animation, speed
        self._level = self._attr_brightness = brightness
        self._slot = None
        self._named = self._attr_effect = named
        self._attr_rgb_color = tuple(segments[0][:3]) if len(segments) == 1 else None
        self._mode = "preview"
        self.async_write_ha_state()

    async def async_play_saved(self, slot):
        await self._send(MANUAL, saved(slot))
        self._named = None
        self._slot = slot
        self._attr_effect = EFFECTS[slot - 1] if slot <= len(EFFECTS) else f"Slot {slot}"
        if self._attr_effect not in self._attr_effect_list:
            self._slots[self._attr_effect] = slot
            self._refresh_effects()
        self._attr_brightness = self._attr_rgb_color = None
        self._mode = "saved"
        self.async_write_ha_state()

    async def async_resume_timer(self):
        await self._send(TIMER)
        self._attr_effect = None
        self._attr_brightness = self._attr_rgb_color = None
        self._mode = "timer"
        self.async_write_ha_state()

    async def async_turn_on(self, **kwargs):
        effect = kwargs.get(ATTR_EFFECT)
        level = kwargs.get(ATTR_BRIGHTNESS, self._level)
        if level == 0:
            await self.async_turn_off()
            return
        if effect and effect.startswith("HA: "):
            item = self._library.items.get(effect[4:])
            if item is None:
                raise HomeAssistantError(f"Unknown pattern {effect}")
            await self.async_show_pattern(
                parse_colors(item["colors"]), item["animation"], item["speed"],
                kwargs.get(ATTR_BRIGHTNESS, item["brightness"]), named=effect,
            )
        elif effect in self._attr_effect_list:
            slot = EFFECTS.index(effect) + 1 if effect in EFFECTS else self._slots[effect]
            await self.async_play_saved(slot)
        elif ATTR_RGB_COLOR in kwargs:
            await self.async_show_pattern([(*kwargs[ATTR_RGB_COLOR], 1)], "STATIC", 100, level)
        elif self._slot is not None:
            if ATTR_BRIGHTNESS in kwargs:
                raise HomeAssistantError("Saved patterns use their stored brightness. Choose an RGB color or custom pattern to dim.")
            await self.async_play_saved(self._slot)
        elif self._segments is None and ATTR_BRIGHTNESS not in kwargs:
            await self._send(MANUAL)
            self._mode = "manual"
            self.async_write_ha_state()
        else:
            segments = self._segments or [(255, 255, 255, 1)]
            await self.async_show_pattern(segments, self._animation, self._speed, level, named=self._named)

    async def async_turn_off(self, **kwargs):
        # Timer is the app's way to exit Manual. Its physical output is unknown.
        await self.async_resume_timer()
