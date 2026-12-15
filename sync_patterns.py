"""One-way Select Plus copy. Identify controllers by their hardware names."""
import argparse
import asyncio
from datetime import datetime
import json
import os
from pathlib import Path

from check_controllers import Controller, local_settings
from protocol import copy_records


async def sync(args):
    if args.source == args.destination:
        raise ValueError("Select two different controllers")

    async def identify(host):
        client = Controller(host, datetime.now)
        info = await client.exchange()
        return info.name, (client, info)

    devices = await asyncio.gather(*(identify(host) for host in set(args.hosts)))
    controllers = dict(devices)
    if len(controllers) != len(devices) or not {args.source, args.destination} <= controllers.keys():
        raise ValueError(f"Expected unique controller names. Found {list(controllers)}")
    source, primary = controllers[args.source]
    target, child = controllers[args.destination]
    original, current = await asyncio.gather(
        source.read_slots(expected=primary), target.read_slots(expected=child)
    )
    if not original:
        raise ValueError("Source library is empty")

    async def backup(records):
        folder = Path(__file__).resolve().parent / "controller-backups"
        folder.mkdir(mode=0o700, exist_ok=True)
        path = folder / datetime.now().strftime("%Y%m%d-%H%M%S-%f.json")
        data = {"controller": child.name, "slots": {n: r.raw.hex() for n, r in records.items()}}
        with path.open("x") as stream:
            json.dump(data, stream, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        print(f"Saved {path}", flush=True)
        return str(path)

    print(f"{primary.name} ({len(original)}) → {child.name} ({len(current)})", flush=True)
    result = await copy_records(target, child, original, current, backup, apply=args.apply)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source")
    parser.add_argument("destination")
    parser.add_argument("--hosts", nargs="+", default=local_settings().get("hosts", []))
    parser.add_argument("--apply", action="store_true", help="Back up and overwrite matching slots")
    asyncio.run(sync(parser.parse_args()))
