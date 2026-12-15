"""Run on the home LAN with Python 3.11+ and a correct local time zone."""
import asyncio
import json
from datetime import datetime
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent / "custom_components/trimlight_select_plus"))
from protocol import Controller, MAX_ATTEMPTS


def local_settings():
    path = Path(__file__).with_name("local_controllers.json")
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


async def check(host):
    def retry(attempt, error):
        print(f"{host}: attempt {attempt}/{MAX_ATTEMPTS} failed "
              f"({str(error) or type(error).__name__}). Retrying in {attempt}s...", flush=True)

    try:
        info = await Controller(host, datetime.now).exchange(on_retry=retry)
    except (OSError, EOFError, ValueError) as exc:
        print(f"{host}: {type(exc).__name__} {exc}")
        return False
    print(f"{host}: {info.name} ({info.pixels} pixels, mode={info.mode or 'unknown'})", flush=True)
    return True


async def main():
    hosts = sys.argv[1:] or local_settings().get("hosts", [])
    if not hosts:
        sys.exit("Usage: python3 check_controllers.py HOST [HOST ...]")
    return all(await asyncio.gather(*(check(host) for host in hosts)))


if __name__ == "__main__":
    sys.exit(0 if asyncio.run(main()) else 1)
