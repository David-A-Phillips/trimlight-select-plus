"""Shared CSV format and local pattern library. No controller writes."""
import asyncio
import csv
from io import StringIO

COLORS = {
    "red": "ff0000", "green": "00ff00", "blue": "0000ff", "white": "ffffff",
    "warmwhite": "ffb468", "black": "000000", "off": "000000",
    "orange": "ff6000", "amber": "ff9000", "yellow": "ffff00",
    "purple": "8000ff", "pink": "ff4080", "cyan": "00ffff",
    "teal": "00b090", "magenta": "ff00ff", "gold": "ffcc00",
}

DEFAULT_CSV = "red,2,green,3,blue,1"
DEFAULTS = {
    "Patio Test": dict(colors=DEFAULT_CSV, animation="STATIC", speed=100, brightness=120),
    "Warm Accents": dict(colors="warmwhite,1,off,2", animation="STATIC", speed=100, brightness=165),
    "Holiday Chase": dict(colors="red,2,warmwhite,1,green,2", animation="CHASE_FORWARD", speed=90, brightness=150),
}


def parse_colors(text):
    """Accept alternating color,count pairs or one pair per line."""
    segments = []
    for row in csv.reader(StringIO(text), skipinitialspace=True):
        if not row:
            continue
        if len(row) % 2:
            raise ValueError("Use color,count pairs, for example red,2,blue,1")
        for color, count in zip(row[::2], row[1::2]):
            key = color.strip().lower().replace(" ", "")
            code = COLORS.get(key, key.removeprefix("#"))
            if len(code) != 6 or any(ch not in "0123456789abcdef" for ch in code):
                raise ValueError(f"Unknown color {color!r}. Use a name or #RRGGBB")
            count = count.strip()
            if not count.isdecimal() or not 1 <= int(count) <= 30:
                raise ValueError("Each count must be an integer from 1 to 30")
            segments.append([*bytes.fromhex(code), int(count)])
    if not 1 <= len(segments) <= 7:
        raise ValueError("Use one to seven color,count pairs")
    return segments


class Library:
    """One persistent library shared by every controller in this installation."""
    def __init__(self, store):
        self.store = store
        self.items = {}
        self.lock = asyncio.Lock()
        self.listeners = set()
        self.controllers = {}

    async def load(self):
        items = await self.store.async_load()
        self.items = DEFAULTS.copy() if items is None else items

    async def update(self, name, pattern):
        async with self.lock:
            items = self.items.copy()
            if pattern is None:
                if name not in items:
                    raise ValueError(f"No pattern named {name}")
                del items[name]
            else:
                parse_colors(pattern["colors"])
                if items.get(name) == pattern:
                    return
                items[name] = pattern
            await self.store.async_save(items)
            self.items = items
            for listener in tuple(self.listeners):
                listener()


def format_colors(segments):
    """Canonical CSV for snapshots, including colors entered through the light."""
    names = {value: key for key, value in COLORS.items()}
    return ",".join(
        f"{names.get(code, '#' + code)},{count}"
        for red, green, blue, count in segments
        for code in [bytes([red, green, blue]).hex()]
    )
