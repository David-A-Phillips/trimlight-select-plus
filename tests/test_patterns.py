import asyncio
import unittest
from unittest.mock import AsyncMock, Mock, call, patch

import patio_pattern
from patterns import Library, DEFAULTS, parse_colors
from protocol import Identity, TIMER, MANUAL


class PatternTests(unittest.IsolatedAsyncioTestCase):
    def test_csv(self):
        self.assertEqual(parse_colors("Warm White, 3\n#123456,1,off,2"),
                         [[255, 180, 104, 3], [18, 52, 86, 1], [0, 0, 0, 2]])
        for item in DEFAULTS.values():
            parse_colors(item["colors"])

    def test_bad_input(self):
        for text in ("", "red", "blue,-1", "orange,0", "blue,31", "zzz,1", "red,1.2",
                     "#GGGGGG,1", ",".join(["blue,1"] * 8)):
            with self.assertRaises(ValueError, msg=text):
                parse_colors(text)

    async def test_library_persistence(self):
        store = AsyncMock()
        store.async_load.return_value = None
        lib = Library(store)
        await lib.load()
        changed = Mock()
        lib.listeners.add(changed)
        await lib.update("New", DEFAULTS["Patio Test"])
        changed.assert_called_once()
        store.async_load.return_value = store.async_save.await_args.args[0]
        again = Library(store)
        await again.load()
        self.assertIn("New", again.items)
        await again.update("New", None)
        self.assertNotIn("New", again.items)
        with self.assertRaises(ValueError):
            await again.update("New", {"colors": "invalid"})
        self.assertEqual(store.async_save.await_count, 2)

    async def test_avoid_wrong_controller(self):
        client = AsyncMock()
        client.exchange.return_value = Identity("House", 600, "timer")
        with self.assertRaises(ValueError):
            await patio_pattern.run(client, b"preview", 1, "Outdoor")
        client.apply_mode.assert_not_awaited()

    @patch("builtins.print")
    @patch("asyncio.sleep", side_effect=asyncio.CancelledError)
    async def test_interrupt_restores_timer(self, sleep, output):
        client = AsyncMock()
        timer = Identity("Outdoor", 600, "timer")
        client.exchange.return_value = timer
        client.apply_mode.side_effect = [Identity("Outdoor", 600, "manual"), timer]
        with self.assertRaises(asyncio.CancelledError):
            await patio_pattern.run(client, b"preview", 30, "Outdoor")
        self.assertEqual(client.apply_mode.await_args_list, [call(MANUAL, b"preview"), call(TIMER)])


class AnimationTests(unittest.TestCase):
    @patch("patio_pattern.animation_codes", return_value=({"CHASE_FORWARD": 17}, False))
    @patch("sys.argv", ["patio_pattern.py", "--animation", "chase-forward", "--speed", "85", "--dry-run"])
    @patch("builtins.print")
    def test_animation_and_speed(self, output, codes):
        patio_pattern.main()
        packet = bytes.fromhex(output.call_args.args[0])
        self.assertEqual(packet[4:7], bytes([17, 85, 120]))

    @patch("sys.argv", ["patio_pattern.py", "--speed", "256"])
    @patch("sys.stderr")
    def test_bad_speed(self, stderr):
        with self.assertRaises(SystemExit):
            patio_pattern.main()

    def test_fallback(self):
        with patch.dict("sys.modules", {"TrimPy": None}):
            codes, fallback = patio_pattern.animation_codes()
        self.assertTrue(fallback)
        self.assertEqual(codes["CHASE_FORWARD"], 1)
