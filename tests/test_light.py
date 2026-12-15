"""Exercise the entity methods without importing Home Assistant."""
from enum import Enum
import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

from check_controllers import Controller
import protocol
import patterns


class Entity:
    def __init__(self, coordinator):
        self.coordinator = coordinator

    def async_write_ha_state(self):
        pass


def load_light():
    path = Path(protocol.__file__).with_name("light.py")
    spec = importlib.util.spec_from_file_location("fixture.light", path)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {
        "fixture": SimpleNamespace(DOMAIN="trimlight_select_plus"),
        "fixture.protocol": protocol,
        "fixture.patterns": patterns,
        "TrimPy": SimpleNamespace(Animation=Enum("Animation", {"STATIC": 0, "CHASE_FORWARD": 1})),
        "homeassistant.components.light": SimpleNamespace(
            LightEntity=object, ATTR_BRIGHTNESS="brightness", ATTR_EFFECT="effect",
            ATTR_RGB_COLOR="rgb_color", ColorMode=SimpleNamespace(RGB="rgb"),
            LightEntityFeature=SimpleNamespace(EFFECT=4)),
        "homeassistant.helpers.update_coordinator": SimpleNamespace(CoordinatorEntity=Entity),
        "homeassistant.exceptions": SimpleNamespace(HomeAssistantError=RuntimeError),
    }):
        spec.loader.exec_module(module)
    return module.SelectLight


class LightTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.coordinator = Mock()
        self.coordinator.library = SimpleNamespace(items=patterns.DEFAULTS.copy())
        self.coordinator.data = protocol.Identity("House", 600, None)
        self.coordinator.async_set_updated_data.side_effect = lambda info: setattr(self.coordinator, "data", info)

        async def respond(mode, *patterns):
            return protocol.Identity("House", 600, "timer" if mode == protocol.TIMER else "manual")

        self.exchange = self.coordinator.client.apply_mode = AsyncMock(spec=Controller("house", None).apply_mode, side_effect=respond)
        self.light = load_light()(SimpleNamespace(
            runtime_data=self.coordinator, unique_id="house", title="House"))

    async def test_first_on_uses_controller_selection(self):
        await self.light.async_turn_on()
        self.exchange.assert_awaited_once_with(protocol.MANUAL)

    async def test_off_first_never_enters_manual(self):
        await self.light.async_turn_off()
        self.exchange.assert_awaited_once_with(protocol.TIMER)
        self.assertFalse(self.light.is_on)
        self.assertEqual(self.light.extra_state_attributes, {"last_command": "timer", "controller_mode": "timer"})

    async def test_zero_brightness_releases_manual(self):
        await self.light.async_turn_on(brightness=0)
        self.exchange.assert_awaited_once_with(protocol.TIMER)

    async def test_failed_off_preserves_state(self):
        await self.light.async_play_saved(9)
        self.exchange.side_effect = TimeoutError()
        with self.assertRaises(RuntimeError):
            await self.light.async_turn_off()
        self.assertTrue(self.light.is_on)
        self.assertEqual(self.light.extra_state_attributes["slot"], 9)

    async def test_dim_and_restore(self):
        segments = [[40, 10, 30, 1], [20, 60, 80, 3]]
        await self.light.async_show_pattern(segments, "CHASE_FORWARD", 50, 100)
        await self.light.async_turn_on(brightness=35)
        await self.light.async_turn_off()
        self.exchange.assert_awaited_with(protocol.TIMER)
        self.assertFalse(self.light.is_on)
        await self.light.async_turn_on()
        self.exchange.assert_awaited_with(protocol.MANUAL, protocol.preview(segments, 1, 50, 35))

    async def test_saved_and_timer(self):
        await self.light.async_turn_on(effect="Christmas")
        self.exchange.assert_awaited_with(protocol.MANUAL, protocol.saved(9))
        await self.light.async_resume_timer()
        self.exchange.assert_awaited_with(protocol.TIMER)
        self.assertFalse(self.light.is_on)

    async def test_failed_command(self):
        self.exchange.side_effect = TimeoutError()
        with self.assertRaises(RuntimeError):
            await self.light.async_turn_on(rgb_color=(1, 2, 3))
        self.coordinator.async_set_update_error.assert_called_once()
        self.assertIsNone(self.light.is_on)

    async def test_still_manual_after_off(self):
        self.exchange.side_effect = None
        self.exchange.return_value = protocol.Identity("House", 600, "manual")
        with self.assertRaisesRegex(RuntimeError, "reported manual"):
            await self.light.async_turn_off()
        self.assertTrue(self.light.is_on)
        self.coordinator.async_set_update_error.assert_not_called()

    async def test_app_changes_mode(self):
        self.coordinator.data = protocol.Identity("House", 600, "manual")
        self.assertTrue(self.light.is_on)
        self.coordinator.data = protocol.Identity("House", 600, "timer")
        self.assertIs(self.light.is_on, False)
        self.assertEqual(self.light.extra_state_attributes["controller_mode"], "timer")

    async def test_scene_pattern_and_dimming(self):
        await self.light.async_turn_on(effect="HA: Patio Test")
        segments = [[255, 0, 0, 2], [0, 255, 0, 3], [0, 0, 255, 1]]
        self.exchange.assert_awaited_with(protocol.MANUAL, protocol.preview(segments, 0, 100, 120))
        await self.light.async_turn_on(brightness=80)
        self.assertEqual(self.light._attr_effect, "HA: Patio Test")
        self.exchange.assert_awaited_with(protocol.MANUAL, protocol.preview(segments, 0, 100, 80))

    async def test_invalid_csv_never_sends(self):
        with self.assertRaises(RuntimeError):
            await self.light.async_show_csv("red,500", "STATIC", 100, 100)
        self.exchange.assert_not_awaited()

    async def test_csv_pattern(self):
        await self.light.async_show_csv("blue,1,#ff8800,2", "CHASE_FORWARD", 40, 100)
        self.exchange.assert_awaited_with(protocol.MANUAL, protocol.preview(
            [[0, 0, 255, 1], [255, 136, 0, 2]], 1, 40, 100))

    async def test_saved_scene_after_restart(self):
        store = AsyncMock()
        store.async_load.return_value = {}
        library = patterns.Library(store)
        await library.load()
        self.light._library = library
        library.listeners.add(self.light._refresh_effects)
        await self.light.async_save_and_play("Candy", "red,2,white,1", "CHASE_FORWARD", 77, 160)
        self.assertIn("HA: Candy", self.light._attr_effect_list)
        self.assertEqual(self.light._attr_effect, "HA: Candy")
        original = self.exchange.await_args
        store.async_load.return_value = store.async_save.await_args.args[0]
        self.coordinator.library = patterns.Library(store)
        await self.coordinator.library.load()
        restored = load_light()(SimpleNamespace(
            runtime_data=self.coordinator, unique_id="house", title="House"))
        await restored.async_turn_on(effect="HA: Candy", brightness=160)
        self.assertEqual(original, self.exchange.await_args)
        self.assertEqual(restored._animation, "CHASE_FORWARD")
        self.assertEqual(restored._speed, 77)
        self.assertEqual(restored._level, 160)
        self.assertEqual(restored._segments, [[255, 0, 0, 2], [255, 255, 255, 1]])

    async def test_invalid_design_cannot_replace_scene(self):
        store = AsyncMock()
        self.light._library = library = patterns.Library(store)
        library.items = patterns.DEFAULTS.copy()
        with self.assertRaises(RuntimeError):
            await self.light.async_save_and_play("Patio Test", "invalid", "STATIC", 10, 100)
        self.assertEqual(library.items, patterns.DEFAULTS)
        store.async_save.assert_not_awaited()
        self.exchange.assert_not_awaited()
