"""Assumed-state light. Keep previews in memory so dimming preserves the design."""
import asyncio

from TrimPy import Animation
from homeassistant.components.light import (
    ATTR_BRIGHTNESS, ATTR_EFFECT, ATTR_RGB_COLOR, ColorMode, LightEntity, LightEntityFeature,
)
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import DOMAIN
from .patterns import format_colors, parse_colors
from .protocol import MANUAL, TIMER, preview, saved

PARALLEL_UPDATES = 0
CUSTOM = "Custom pattern"
MANUAL_EFFECT = "Manual"
EFFECTS = ["New Year", "Valentine's Day", "St Patrick's Day", "Mother's Day",
           "Independence Day", "Default", "Halloween", "Thanksgiving", "Christmas"]


async def async_setup_entry(hass, entry, async_add_entities):
    entry.runtime_data.light = SelectLight(entry)
    async_add_entities([entry.runtime_data.light])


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
        self._records = {}
        self._played_record = None
        self._named = None
        self._refresh_effects()
        self._segments = None
        self._animation = "STATIC"
        self._speed = 100
        self._level = 255
        self._slot = None
        self._mode = None
        self._attr_effect = MANUAL_EFFECT
        self._attr_color_mode = ColorMode.ONOFF
        self._pending = {}
        self._batch = None
        self._edit_lock = asyncio.Lock()
        self._command_lock = asyncio.Lock()

    @property
    def animation(self):
        return self._animation

    @property
    def speed(self):
        return self._speed

    @property
    def colors(self):
        return format_colors(self._segments or [(255, 255, 255, 1)])

    async def async_edit(self, **fields):
        """Coalesce parallel scene writes and serialize later edits per light."""
        if "colors" in fields:
            try:
                fields["segments"] = parse_colors(fields.pop("colors"))
            except ValueError as exc:
                raise HomeAssistantError(str(exc)) from exc
        self._pending.update(fields)
        if self._batch is None:
            self._batch = asyncio.create_task(self._flush())
        await asyncio.shield(self._batch)

    async def _flush(self):
        await asyncio.sleep(0.12)
        fields, self._pending, self._batch = self._pending, {}, None
        async with self._edit_lock:
            await self._apply(fields)

    async def _apply(self, fields):
        power = fields.pop("power", None)
        light_args = fields.pop("light_args", {})
        if power is False:
            await self.async_resume_timer()
        if power is False or (power is None and not self.is_on):
            # Editing a scene while dark should not wake the controller.
            if fields:
                self._segments = fields.get("segments", self._segments or [(255, 255, 255, 1)])
                self._animation = fields.get("animation", self._animation)
                self._speed = fields.get("speed", self._speed)
                self._named = self._slot = None
                self.coordinator.async_update_listeners()
            return
        effect = light_args.get(ATTR_EFFECT)
        rgb = light_args.get(ATTR_RGB_COLOR)
        level = light_args.get(ATTR_BRIGHTNESS, self._level)
        if effect in EFFECTS:
            await self.async_play_saved(EFFECTS.index(effect) + 1)
            return
        if effect and effect.startswith("Slot "):
            number, _, name = effect[5:].partition(": ")
            if number.isdecimal() and 1 <= int(number) <= 255:
                await self.async_play_saved(int(number), expected_name=name)
                return
            raise HomeAssistantError(f"Unknown controller effect {effect}")
        if effect and effect not in (CUSTOM, MANUAL_EFFECT, "off") and not effect.startswith("HA: "):
            await self.async_play_named(effect)
            return
        if not fields and not effect and rgb is None and self._slot is not None:
            if ATTR_BRIGHTNESS in light_args:
                raise HomeAssistantError("Choose a custom pattern to dim a controller preset.")
            await self.async_play_saved(self._slot)
            return
        if not fields and (effect == MANUAL_EFFECT or (
            not light_args and self._segments is None
        )):
            errors = await self._send(MANUAL)
            self._mode = "manual"
            self._slot = self._named = None
            self._attr_effect = MANUAL_EFFECT
            self._attr_color_mode = ColorMode.ONOFF
            self._attr_brightness = self._attr_rgb_color = None
            self.async_write_ha_state()
            self._check_children(errors)
            return

        segments = self._segments or [(255, 255, 255, 1)]
        animation, speed = self._animation, self._speed
        named = self._named if not fields and not effect else None
        if effect and effect.startswith("HA: "):
            item = self._library.items.get(effect[4:])
            if not item:
                raise HomeAssistantError(f"Unknown pattern {effect}")
            segments = parse_colors(item["colors"])
            animation, speed = item["animation"], item["speed"]
            level = light_args.get(ATTR_BRIGHTNESS, item["brightness"])
            named = effect
        elif rgb is not None:
            segments, animation, named = [[*rgb, 1]], "STATIC", None
        # Explicit scene controls take precedence over the base preset.
        selected = (fields.get("segments", segments), fields.get("animation", animation),
                    fields.get("speed", speed))
        if selected != (segments, animation, speed):
            named = None
        await self.async_show_pattern(*selected, level, named=named)

    def set_records(self, records):
        self._records = records
        self._slots = {f"Slot {n}: {item.name}": n for n, item in sorted(records.items())}
        self._refresh_effects()
        self.async_write_ha_state()

    def _remember(self):
        snapshot = self.extra_state_attributes
        snapshot.pop("mirrors", None)
        snapshot["effect"] = self._attr_effect
        snapshot["brightness"] = self._attr_brightness
        self.coordinator.remember(snapshot)

    def _refresh_effects(self):
        self._attr_effect_list = [CUSTOM, MANUAL_EFFECT] + EFFECTS + list(self._slots) + [
            f"HA: {name}" for name in sorted(self._library.items)
        ]

    async def async_added_to_hass(self):
        await super().async_added_to_hass()

        def changed():
            self._refresh_effects()
            if self._named and self._named not in self._attr_effect_list:
                self._named = None
                if self._mode == "preview":
                    self._attr_effect = CUSTOM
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
        attrs = {"trimlight_select_plus": True, "last_command": self._mode, "controller_mode": self.coordinator.data.mode}
        children = self.coordinator.followers()
        if children:
            attrs["mirrors"] = [
                {"name": title, "mode": child.data.mode if child and child.last_update_success else "offline"}
                for title, child in children
            ]
        if self._mode == "preview":
            attrs.update(segments=self._segments, color_pattern=self.colors, animation=self._animation, speed=self._speed)
        elif self._mode == "saved":
            attrs["slot"] = self._slot
            if self._played_record:
                details = self._played_record.details()
                attrs["pattern_name"] = details["name"]
                if "segments" in details:
                    attrs.update(segments=details["segments"], speed=details["speed"],
                                 pattern_brightness=details["brightness"])
                    try:
                        attrs["animation"] = Animation(details["animation_id"]).name
                    except ValueError:
                        pass
        elif self.is_on and self.coordinator.last_pattern:
            attrs["last_pattern"] = self.coordinator.last_pattern
        return attrs

    async def _send(self, *frames):
        async with self._command_lock:
            return await self._dispatch(frames)

    @staticmethod
    def _check_children(errors):
        if errors:
            raise HomeAssistantError("Trimlight command failed: " + ", ".join(errors))

    async def _dispatch(self, frames, mirror=None):
        expected = "timer" if frames[0] == TIMER else "manual"

        async def apply(title, controller, commands):
            if controller is None:
                return f"{title} is unavailable"
            try:
                info = await controller.client.apply_mode(*commands)
            except (OSError, EOFError, ValueError) as exc:
                controller.async_set_update_error(exc)
                return f"{title}: {exc or type(exc).__name__}"
            controller.async_set_updated_data(info)
            if info.mode != expected:
                return f"{info.name} reported {info.mode or 'unknown'} after requesting {expected} mode"
            return None

        results = await asyncio.gather(
            apply(self.coordinator.data.name, self.coordinator, frames),
            *(apply(title, child, mirror or frames) for title, child in self.coordinator.followers()),
        )
        errors = [message for message in results if message]
        if results[0]:
            raise HomeAssistantError("Trimlight command failed: " + ", ".join(errors))
        return errors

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
        errors = await self._send(MANUAL, command)
        self._segments, self._animation, self._speed = segments, animation, speed
        self._level = self._attr_brightness = brightness
        self._slot = None
        self._named = named
        # Scene reproduction requires an RGB value whenever color_mode is RGB.
        solid = not named and animation == "STATIC" and len(segments) == 1 and segments[0][3] == 1
        self._attr_effect = "off" if solid else named or CUSTOM
        self._attr_color_mode = ColorMode.RGB if solid else ColorMode.BRIGHTNESS
        self._attr_rgb_color = tuple(segments[0][:3]) if solid else None
        self._mode = "preview"
        self._remember()
        self.coordinator.async_update_listeners()
        self._check_children(errors)

    async def async_play_named(self, name):
        """Resolve newly created app patterns without waiting for discovery."""
        try:
            records = await self.coordinator.scan()
        except (OSError, EOFError, ValueError) as exc:
            raise HomeAssistantError(f"Cannot read primary patterns: {exc}") from exc
        matches = [n for n, item in records.items() if item.name.casefold() == name.strip().casefold()]
        if not matches:
            raise HomeAssistantError(f"No primary pattern named {name}")
        if len(matches) > 1:
            raise HomeAssistantError(f"Multiple patterns named {name}. Use play_saved with slot {matches}")
        await self.async_play_saved(matches[0], expected_name=name)

    async def async_play_saved(self, slot, expected_name=None):
        async with self._command_lock:
            mirror = item = None
            if slot <= 30:
                try:
                    records = await self.coordinator.client.read_slots([slot], expected=self.coordinator.data)
                except (OSError, EOFError, ValueError) as exc:
                    raise HomeAssistantError(f"Cannot read primary slot {slot}: {exc}") from exc
                item = records.get(slot)
                if not item or (expected_name and item.name.casefold() != expected_name.strip().casefold()):
                    raise HomeAssistantError(f"Primary slot {slot} is empty or renamed. Refresh patterns.")
                self.set_records({**self._records, slot: item})
                if self.coordinator.followers():
                    details = item.details()
                    if "segments" not in details:
                        raise HomeAssistantError(f"Cannot mirror legacy pattern in slot {slot}")
                    mirror = (MANUAL, preview(details["segments"], details["animation_id"],
                                              details["speed"], details["brightness"]))
            elif self.coordinator.followers():
                raise HomeAssistantError("Mirroring requires a primary slot from 1 to 30")
            errors = await self._dispatch((MANUAL, saved(slot)), mirror)

        self._named = None
        self._slot = slot
        self._played_record = item
        if item:
            self._attr_effect = f"Slot {slot}: {item.name}"
        else:
            self._attr_effect = EFFECTS[slot - 1] if slot <= len(EFFECTS) else f"Slot {slot}"
        if self._attr_effect not in self._attr_effect_list:
            self._slots[self._attr_effect] = slot
            self._refresh_effects()
        self._attr_brightness = self._attr_rgb_color = None
        self._attr_color_mode = ColorMode.ONOFF
        self._mode = "saved"
        self._remember()
        self.async_write_ha_state()
        self._check_children(errors)

    async def async_resume_timer(self):
        errors = await self._send(TIMER)
        self._attr_effect = MANUAL_EFFECT
        self._attr_color_mode = ColorMode.ONOFF
        self._attr_brightness = self._attr_rgb_color = None
        self._mode = "timer"
        self.async_write_ha_state()
        self._check_children(errors)

    async def async_turn_on(self, **kwargs):
        await self.async_edit(power=kwargs.get(ATTR_BRIGHTNESS) != 0, light_args=kwargs)

    async def async_turn_off(self, **kwargs):
        # Timer is the app's way to exit Manual. Its physical output is unknown.
        await self.async_edit(power=False)
