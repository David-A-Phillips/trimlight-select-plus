import asyncio
from datetime import datetime
import unittest
from unittest.mock import AsyncMock, Mock, patch

from check_controllers import Controller
from protocol import MANUAL, TIMER, hello, preview, saved

NOW = datetime(2026, 12, 13, 18, 30, 4)


class Frames(unittest.TestCase):
    def test_clock(self):
        packet = hello(NOW)
        self.assertEqual(packet[:4], bytes.fromhex("5a0c000a"))
        self.assertEqual(packet[7:], bytes([26, 12, 13, 1, 18, 30, 4, 165]))

    def test_modes_and_saved(self):
        self.assertEqual(MANUAL.hex(), "5a0d000101a5")
        self.assertEqual(TIMER.hex(), "5a0d000100a5")
        self.assertEqual(saved(9).hex(), "5a03000109a5")

    def test_segments(self):
        pattern = preview([(255, 0, 0, 2), (0, 255, 0, 3)], 1, 90, 180)
        self.assertEqual(pattern, bytes.fromhex("5a130020 015ab4 02030000000000 ff0000 00ff00")
                         + bytes(16) + b"\xa5")

    def test_limits(self):
        for segments in ([], [(0, 0, 0, 1)] * 8, [(0, 0, 0, 31)], [(256, 0, 0, 1)]):
            with self.assertRaises(ValueError):
                preview(segments, 0, 0, 1)
        for slot in (0, 256):
            with self.assertRaises(ValueError):
                saved(slot)


class Sessions(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.received = asyncio.Queue()
        self.reply = b"\x00\x00\x00\x05House\x00\x00\x01\x2c"
        self.client = Controller("house", lambda: NOW)
        transport = patch("asyncio.open_connection", side_effect=self.connect)
        transport.start()
        self.addCleanup(transport.stop)

    async def connect(self, host, port):
        self.assertEqual((host, port), ("house", 8189))
        reader = asyncio.StreamReader()
        writer = Mock(drain=AsyncMock(), wait_closed=AsyncMock())
        sent = bytearray()

        def write(packet):
            if len(packet) == 15 and packet[:2] == bytes.fromhex("5a0c"):
                reader.feed_data(self.reply[:4])
                loop = asyncio.get_running_loop()
                loop.call_soon(reader.feed_data, self.reply[4:])
                loop.call_soon(reader.feed_eof)
            else:
                sent.extend(packet)

        writer.is_closing.return_value = False
        writer.write.side_effect = write
        def close():
            writer.is_closing.return_value = True
            self.received.put_nowait(bytes(sent))

        writer.close.side_effect = close
        return reader, writer

    async def test_fragmented_identity_and_commands(self):
        result = await self.client.exchange(MANUAL, saved(8))
        self.assertEqual((result.name, result.pixels), ("House", 300))
        self.assertEqual(await asyncio.wait_for(self.received.get(), 1), MANUAL + saved(8))

    async def test_poll_and_timer(self):
        await asyncio.gather(self.client.exchange(), self.client.exchange(TIMER))
        self.assertEqual(await asyncio.wait_for(self.received.get(), 1), b"")
        self.assertEqual(await asyncio.wait_for(self.received.get(), 1), TIMER)

    @patch("asyncio.sleep", new_callable=AsyncMock)
    async def test_incomplete(self, sleep):
        self.reply = self.reply[:7]
        with self.assertRaises(EOFError):
            await self.client.exchange()

    async def test_invalid(self):
        self.reply = self.reply[:-2] + b"\xff\xff"
        with self.assertRaises(ValueError):
            await self.client.exchange()
        self.assertFalse(await asyncio.wait_for(self.received.get(), 1))

    @patch("asyncio.sleep", new_callable=AsyncMock)
    async def test_only_retry_missing_controller(self, sleep):
        import check_controllers
        calls = []

        async def flaky(host, port):
            calls.append(host)
            if host == "house" and calls.count("house") == 1:
                raise OSError(113, "No route to host")
            return await self.connect("house", port)

        with patch("asyncio.open_connection", side_effect=flaky), \
             patch("sys.argv", ["check_controllers.py", "house", "patio"]), \
             patch("builtins.print") as output:
            self.assertTrue(await check_controllers.main())
        self.assertEqual(calls.count("house"), 2)
        self.assertEqual(calls.count("patio"), 1)
        sleep.assert_awaited_once_with(1)
        self.assertIn("Retrying", output.call_args_list[0].args[0])

    @patch("asyncio.sleep", new_callable=AsyncMock)
    async def test_timeout_limit(self, sleep):
        async def hang(*args):
            await asyncio.Future()

        with patch("protocol.ATTEMPT_TIMEOUT", 0.001), \
             patch("asyncio.open_connection", side_effect=hang) as connect:
            with self.assertRaises(TimeoutError):
                await self.client.exchange()
        self.assertEqual(connect.await_count, 4)
        self.assertEqual([call.args[0] for call in sleep.await_args_list], [1, 2, 3])

    @patch("asyncio.sleep", new_callable=AsyncMock)
    async def test_manual_then_separate_pattern(self, sleep):
        reader, writer = await self.connect("house", 8189)
        pattern = preview([(255, 0, 0, 1)], 0, 100, 120)
        with patch("asyncio.open_connection", return_value=(reader, writer)):
            await self.client.exchange(MANUAL, pattern)
        self.assertEqual([call.args[0] for call in writer.write.call_args_list[1:]],
                         [MANUAL, pattern])
        sleep.assert_awaited_once_with(0.2)

    async def test_no_command_replay(self):
        reader, writer = await self.connect("house", 8189)
        writer.drain.side_effect = [None, ConnectionResetError()]
        with patch("asyncio.open_connection", return_value=(reader, writer)) as connect:
            with self.assertRaises(ConnectionResetError):
                await self.client.exchange(TIMER)
        connect.assert_awaited_once()
        self.assertEqual(writer.write.call_count, 2)
        writer.close.assert_called_once()

    async def test_status_tail_and_delayed_reply(self):
        reader = asyncio.StreamReader()
        writer = Mock(drain=AsyncMock(), wait_closed=AsyncMock())
        loop = asyncio.get_running_loop()

        def write(data):
            if data == TIMER:
                self.assertEqual(self.client.greeting, self.reply + b"status")
                loop.call_later(0.01, reader.feed_data, b"reply")
                loop.call_later(0.02, reader.feed_eof)
            else:
                reader.feed_data(self.reply)
                loop.call_later(0.01, reader.feed_data, b"status")

        writer.write.side_effect = write
        with patch("asyncio.open_connection", return_value=(reader, writer)):
            await self.client.exchange(TIMER)
        self.assertEqual(self.client.last_reply, b"reply")

    async def test_no_reply_is_bounded(self):
        reader = asyncio.StreamReader()
        reply = await Controller._read_until_idle(reader, 0.01)
        self.assertEqual(reply, b"")

    async def test_comparison(self):
        from compare_modes import differences
        samples = [self.reply + bytes([mode, i]) for i, mode in enumerate([1, 1, 1, 1, 0, 0])]
        self.assertEqual(list(differences(samples)), [(len(self.reply), (1, 1, 0))])

    @patch("asyncio.sleep", new_callable=AsyncMock)
    async def test_patio_timer_readback_without_ack(self, sleep):
        # Synthetic 20-byte replies matching the observed mode transition.
        self.reply = b"\x00\x00\x01\x09Roofline1\x00\x00\x02\x58\x00\x00\x00"
        def switch_mode(delay):
            self.reply = self.reply[:2] + b"\x00" + self.reply[3:]
        sleep.side_effect = switch_mode
        result = await self.client.apply_mode(TIMER)
        self.assertEqual((result.name, result.pixels, result.mode), ("Roofline1", 600, "timer"))
        sleep.assert_awaited_once_with(1)
        self.assertEqual(self.received.get_nowait(), TIMER)
        self.assertEqual(self.received.get_nowait(), b"")
        self.assertTrue(self.received.empty())

    async def test_greeting_modes(self):
        for code, expected in [(1, "manual"), (0, "timer"), (2, None)]:
            self.reply = self.reply[:2] + bytes([code]) + self.reply[3:]
            self.assertEqual((await self.client.exchange()).mode, expected)
