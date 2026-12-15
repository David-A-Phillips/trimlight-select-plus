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


class PatternMemory(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from protocol import Record
        self.item = Record.design("XMAS", [[255, 0, 1, 3], [20, 70, 80, 2]], 1, 75, 145)

    async def test_exact_saved_layout(self):
        from protocol import Record
        raw = b"XMAS" + b"\xff" * 21 + bytes.fromhex("02 014b91 03020000000000 ff0001 144650") + bytes(15)
        self.assertEqual(Record(raw).details(), self.item.details())
        self.assertEqual(self.item.details()["segments"], [[255, 0, 1, 3], [20, 70, 80, 2]])
        self.assertEqual(self.item.raw[26:], raw[26:])
        with self.assertRaises(ValueError):
            Record.design("X" * 25, [[1, 2, 3, 4]], 0, 100, 150)

    async def test_empty_record_and_wrong_slot(self):
        client = Controller("house", None)
        reader = asyncio.StreamReader()
        writer = Mock(drain=AsyncMock())
        reader.feed_data(b"\x5a" + b"\xff" * 58 + b"\xa5")
        reader.feed_data(b"\x5a\x09" + self.item.raw + b"\xa5")
        self.assertEqual(await client._records(reader, writer, [8, 9], None), {9: self.item})
        self.assertEqual(writer.write.call_args.args[0].hex(), "5a16000109a5")
        reader.feed_data(b"\x5a\x08" + self.item.raw + b"\xa5")
        with self.assertRaises(ValueError):
            await client._records(reader, writer, [9], None)

    async def test_backup_then_write_only_differences(self):
        from protocol import copy_records
        client = AsyncMock()
        backup = AsyncMock(return_value="backup")
        source, target = {2: self.item, 4: self.item}, {4: self.item, 5: self.item}
        report = await copy_records(client, "house", source, target, backup)
        self.assertEqual(report["preserved"], [5])
        backup.assert_not_awaited()
        client.write_slot.assert_not_awaited()
        report = await copy_records(client, "house", source, target, backup, apply=True)
        backup.assert_awaited_once_with(target)
        client.write_slot.assert_awaited_once_with(2, self.item, None, "house")
        self.assertEqual(report["verified"], [2])

    async def test_create_update_and_guard(self):
        from protocol import frame
        client = Controller("house", None)
        for previous, opcode in [(None, 6), (self.item, 5)]:
            reader = asyncio.StreamReader()
            writer = Mock(drain=AsyncMock())
            payload = b"\x09" + self.item.raw if previous else b"\xff" * 58
            reader.feed_data(b"\x5a" + payload + b"\xa5")
            reader.feed_eof()
            await client._records(reader, writer, [9], (self.item, previous))
            self.assertEqual(writer.write.call_args.args[0], frame(opcode, b"\x09" + self.item.raw))
        reader = asyncio.StreamReader()
        reader.feed_data(b"\x5a" + b"\xff" * 58 + b"\xa5")
        writer.reset_mock()
        with self.assertRaisesRegex(ValueError, "changed"):
            await client._records(reader, writer, [9], (self.item, self.item))
        writer.write.assert_called_once_with(frame(22, b"\x09"))

    async def test_failed_verification_stops_copy(self):
        from protocol import copy_records
        client = Controller("house", None)
        client._session = AsyncMock(side_effect=[{}, {}])
        with self.assertRaisesRegex(ValueError, "Stopped at slot 9.*Backup test"):
            await copy_records(client, "house", {9: self.item, 10: self.item}, {},
                               AsyncMock(return_value="test"), apply=True)
        self.assertEqual(client._session.await_count, 2)
