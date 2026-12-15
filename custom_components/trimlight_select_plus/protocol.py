"""Select LAN transport. Wire format based on the TrimPy 1.1.0 protocol."""
import asyncio
from dataclasses import dataclass
from datetime import datetime
import random

PORT = 8189
ATTEMPT_TIMEOUT = 4
MAX_ATTEMPTS = 4
COMMAND_GAP = 0.2
PADDING = bytes(i for i in range(256) if i not in (90, 165))


@dataclass(frozen=True)
class Identity:
    name: str
    pixels: int
    mode: str | None


def frame(command: int, data: bytes) -> bytes:
    return b"\x5a" + bytes([command]) + len(data).to_bytes(2, "big") + data + b"\xa5"


def hello(now: datetime) -> bytes:
    padding = bytes(random.choices(PADDING, k=3))
    return frame(12, padding + bytes([
        now.year % 100, now.month, now.day, now.isoweekday() % 7 + 1,
        now.hour, now.minute, now.second,
    ]))


MANUAL = frame(13, b"\x01")
TIMER = frame(13, b"\x00")


def saved(slot: int) -> bytes:
    if not 1 <= slot <= 255:
        raise ValueError("Invalid pattern number")
    return frame(3, bytes([slot]))


def preview(segments, animation: int, speed: int, brightness: int) -> bytes:
    """Each segment is (red, green, blue, number of bulbs)."""
    if not 1 <= len(segments) <= 7:
        raise ValueError("Expected one to seven segments")
    payload = bytearray(32)
    payload[:3] = bytes([animation, speed, brightness])
    for i, (red, green, blue, count) in enumerate(segments):
        if not 1 <= count <= 30:
            raise ValueError("Invalid bulb count")
        payload[3 + i] = count
        payload[10 + i * 3:13 + i * 3] = bytes([red, green, blue])
    return frame(19, payload)


class Controller:
    def __init__(self, host: str, clock, port=PORT):
        self.host = host
        self.port = port
        self.clock = clock
        self.lock = asyncio.Lock()
        self.greeting = b""
        self.last_reply = b""

    async def exchange(self, *commands: bytes, on_retry=None) -> Identity:
        """Retry connection and greeting only, never replay a lighting command."""
        async with self.lock:
            return await self._session(commands, on_retry)

    async def apply_mode(self, mode: bytes, *patterns: bytes) -> Identity:
        """Keep the command and readback together. Never resend on mismatch."""
        if mode not in (MANUAL, TIMER):
            raise ValueError("Expected a mode command")
        async with self.lock:
            await self._session((mode, *patterns))
            # The initial greeting predates the command. The patio returned
            # no acknowledgement, but a fresh greeting reported its new mode.
            await asyncio.sleep(1)
            return await self._session(())

    async def read_slots(self, slots=range(1, 31), *, expected=None):
        """Read fixed-size records in one session, including empty slots."""
        async with self.lock:
            return await self._session((), slots=slots, expected=expected)

    async def write_slot(self, slot, record, previous, expected):
        """Guard against changes since backup and verify in a fresh session."""
        async with self.lock:
            await self._session((), slots=[slot], expected=expected, change=(record, previous))
            actual = await self._session((), slots=[slot], expected=expected)
            if actual.get(slot) != record:
                raise ValueError(f"Slot {slot} did not match after writing")

    async def _session(self, commands, on_retry=None, *, slots=None, expected=None, change=None):
        for attempt in range(1, MAX_ATTEMPTS + 1):
            writer = None
            connected = False
            try:
                async with asyncio.timeout(15 if slots is not None else ATTEMPT_TIMEOUT):
                    reader, writer = await asyncio.open_connection(self.host, self.port)
                    identity = await self._greet(reader, writer)
                    connected = True
                    if expected and (identity.name, identity.pixels) != (expected.name, expected.pixels):
                        raise ValueError("Controller identity changed, check the configured address")
                    if slots is not None:
                        return await self._records(reader, writer, slots, change)
                    self.last_reply = b""
                    for index, command in enumerate(commands):
                        if index:
                            # Give the controller time to enter manual mode.
                            await asyncio.sleep(COMMAND_GAP)
                        writer.write(command)
                        await writer.drain()
                        self.last_reply = await self._read_until_idle(reader, 0.5)
                    writer.close()
                    await writer.wait_closed()
                    return identity
            except (OSError, EOFError) as exc:
                if connected or attempt == MAX_ATTEMPTS:
                    raise
                if on_retry:
                    on_retry(attempt, exc)
            finally:
                if writer is not None and not writer.is_closing():
                    writer.close()
            await asyncio.sleep(attempt)

    async def _records(self, reader, writer, slots, change):
        records = {}
        for slot in slots:
            if not 1 <= slot <= 30:
                raise ValueError("Expected controller slot 1–30")
            writer.write(frame(22, bytes([slot])))
            await writer.drain()
            reply = await reader.readexactly(60)
            if reply != b"\x5a" + b"\xff" * 58 + b"\xa5":
                if reply[:2] != bytes([90, slot]) or reply[-1] != 165:
                    raise ValueError(f"Malformed response for slot {slot}")
                records[slot] = Record(reply[2:59])
            if change:
                record, previous = change
                if records.get(slot) != previous:
                    raise ValueError(f"Slot {slot} changed since backup")
                writer.write(frame(5 if previous else 6, bytes([slot]) + record.raw))
                await writer.drain()
                await self._read_until_idle(reader, 0.5)
            else:
                await asyncio.sleep(0.06)
        return records

    async def _greet(self, reader, writer) -> Identity:
        writer.write(hello(self.clock()))
        await writer.drain()
        header = await reader.readexactly(4)
        size = header[3]
        if size > 24:
            raise ValueError("Unexpected controller name length")
        info = await reader.readexactly(size + 4)
        # The identity is only a prefix. Allow trailing status data to arrive
        # before writing commands or closing the connection.
        self.greeting = header + info + await self._read_until_idle(reader, 0.2)
        name = info[:size].rstrip(b"\0").decode("ascii")
        pixels = int.from_bytes(info[-2:], "big")
        if not name.isprintable() or not 1 <= pixels <= 4096:
            raise ValueError("Unexpected controller response")
        return Identity(name, pixels, {0: "timer", 1: "manual"}.get(header[2]))

    @staticmethod
    async def _read_until_idle(reader, idle):
        """Bound optional responses by a quiet period and the session deadline."""
        data = bytearray()
        while len(data) < 4096:
            try:
                async with asyncio.timeout(idle):
                    chunk = await reader.read(4096 - len(data))
            except TimeoutError:
                break
            if not chunk:
                break
            data.extend(chunk)
        return bytes(data)


@dataclass(frozen=True)
class Record:
    """Preserve all 57 bytes, including padding and legacy animation formats."""
    raw: bytes

    def __post_init__(self):
        if len(self.raw) != 57 or not self.name.isprintable():
            raise ValueError("Invalid saved pattern")

    @property
    def name(self):
        return self.raw[:24].rstrip(b"\x00\xff").decode("ascii").strip()

    @classmethod
    def design(cls, name, segments, animation, speed, brightness):
        if not name.isascii() or not name.isprintable() or not 1 <= len(name.strip()) <= 24:
            raise ValueError("Use a printable ASCII name of 1–24 characters")
        body = preview(segments, animation, speed, brightness)[4:35]
        return cls(name.strip().encode().ljust(24, b"\0") + b"\0\x02" + body)

    def details(self):
        counts = self.raw[29:36]
        if self.raw[25] != 2 or max(counts) > 30 or not any(counts):
            return {"name": self.name}
        return dict(name=self.name, animation_id=self.raw[26], speed=self.raw[27],
                    brightness=self.raw[28], segments=[
                        [*self.raw[36+i*3:39+i*3], count]
                        for i, count in enumerate(counts) if count
                    ])


async def copy_records(client, identity, source, destination, backup, *, apply=False):
    """Copy populated slots only. Never erase destination-only records."""
    changed = {n: item for n, item in source.items() if destination.get(n) != item}
    report = {
        "changes": [{"slot": n, "before": destination[n].name if n in destination else None,
                     "after": item.name} for n, item in changed.items()],
        "unchanged": sorted(source.keys() - changed.keys()),
        "preserved": sorted(destination.keys() - source.keys()),
        "verified": [],
    }
    if not apply or not changed:
        return report
    report["backup"] = await backup(destination)
    for slot, record in changed.items():
        try:
            await client.write_slot(slot, record, destination.get(slot), identity)
        except (OSError, EOFError, ValueError) as exc:
            raise ValueError(
                f"Stopped at slot {slot} ({exc or type(exc).__name__}). "
                f"Verified {report['verified']}. Backup {report['backup']}. Refresh before retrying."
            ) from exc
        report["verified"].append(slot)
    return report
