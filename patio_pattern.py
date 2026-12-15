"""Temporary, single-controller CSV pattern test. Uses the integration's LAN client."""
import argparse
import asyncio
from datetime import datetime
import sys

from check_controllers import Controller, local_settings
from patterns import DEFAULT_CSV, parse_colors
from protocol import MANUAL, TIMER, preview



def animation_codes():
    try:
        from TrimPy import Animation
    except ModuleNotFoundError as exc:
        if exc.name != "TrimPy":
            raise
        # Experimental for a standalone installation without Home Assistant.
        return {"STATIC": 0, "CHASE_FORWARD": 1, "CHASE_BACKWARD": 2}, True
    return {name: member.value for name, member in Animation.__members__.items()}, False


def normalize(value):
    return value.strip().upper().replace("-", "_").replace(" ", "_")


async def run(client, pattern, seconds, expected_name):
    identity = await client.exchange()
    if identity.name.strip().casefold() != expected_name.strip().casefold():
        raise ValueError(f"Expected {expected_name!r}, got {identity.name!r}. No light command sent.")
    print(f"{identity.name} started in {identity.mode} mode.", flush=True)
    try:
        if pattern is not None:
            result = await client.apply_mode(MANUAL, pattern)
            if result.mode != "manual":
                raise ValueError(f"Expected manual, got {result.mode}")
            print(f"Manual confirmed. Check the colors for {seconds} seconds.", flush=True)
            await asyncio.sleep(seconds)
    finally:
        print("Returning controller to Timer...", flush=True)
        result = await client.apply_mode(TIMER)
        if result.mode != "timer":
            raise ValueError(f"Expected timer, got {result.mode}. Check the phone app.")
        print("Timer confirmed.")


def main():
    codes, fallback = animation_codes()
    parser = argparse.ArgumentParser(description=__doc__)
    settings = local_settings()
    parser.add_argument("--host", help="Controller IP address")
    parser.add_argument("--name", help="Exact controller name from check_controllers.py")
    parser.add_argument("--animation", type=normalize, default="STATIC",
                        help="Animation name, e.g. chase-forward")
    parser.add_argument("--speed", type=int, default=100, help="Animation speed 0–255")
    parser.add_argument("--list-animations", action="store_true", help="List available names and exit")
    parser.add_argument("--colors", default=DEFAULT_CSV)
    parser.add_argument("--brightness", type=int, default=120)
    parser.add_argument("--seconds", type=int, default=30)
    parser.add_argument("--timer", action="store_true", help="Only request Timer")
    parser.add_argument("--dry-run", action="store_true", help="No network access")
    args = parser.parse_args()
    if args.list_animations:
        print(", ".join(codes))
        if fallback:
            print("Experimental standalone codes. Install TrimPy==1.1.0 for the full list.")
        return
    if not 0 <= args.speed <= 255:
        parser.error("Speed must be 0–255")
    if not 1 <= args.seconds <= 600 or not 1 <= args.brightness <= 255:
        parser.error("Choose seconds 1–600 and brightness 1–255")
    pattern = None
    if not args.timer:
        if args.animation not in codes:
            hint = " Install TrimPy==1.1.0 for the full list." if fallback else ""
            parser.error(f"Choose from {', '.join(codes)}.{hint}")
        code = codes[args.animation]
        if fallback:
            print(f"TrimPy unavailable. Assuming {args.animation} code {code}.")
        segments = parse_colors(args.colors)
        pattern = preview(segments, code, args.speed, args.brightness)
        print(f"Preview {args.animation} speed {args.speed}, brightness {args.brightness}, "
              f"repeating RGB + count: {segments}")
    if args.dry_run:
        print((pattern or TIMER).hex(" "))
        return
    host = args.host or settings.get("test_host")
    name = args.name or (settings.get("test_name") if not args.host else None)
    if not host or not name:
        parser.error("Provide --host and --name from check_controllers.py")
    asyncio.run(run(Controller(host, datetime.now), pattern, args.seconds, name))


if __name__ == "__main__":
    try:
        main()
    except (OSError, EOFError, ValueError) as exc:
        sys.exit(f"Test failed: {type(exc).__name__} {exc}")
    except KeyboardInterrupt:
        sys.exit("Interrupted. Check Timer in the app if unconfirmed.")
