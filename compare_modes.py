"""Compare repeated Select Plus greetings after changing modes in the phone app."""
import asyncio
from datetime import datetime
import sys

from check_controllers import Controller, local_settings
from protocol import TIMER


def differences(samples):
    """Report only stable differences outside the name, never entire replies."""
    size = samples[0][3]
    for index, values in enumerate(zip(*samples)):
        if 4 <= index < 4 + size:
            continue
        if values[::2] == values[1::2] and len(set(values)) > 1:
            yield index, values[::2]


async def main(host):
    client = Controller(host, datetime.now)
    samples = []

    async def sample(label):
        for _ in range(2):
            identity = await client.exchange()
            samples.append(client.greeting)
            await asyncio.sleep(0.5)
        print(f"{label}: {identity.name}, reply lengths {len(samples[-2])}, {len(samples[-1])}")

    print(f"Testing {host}. This will send one Timer request.")
    input("Start with the lights on in Manual. Close the phone app and press Enter. ")
    await sample("Manual")
    await client.exchange(TIMER)
    print(f"Timer sent. Received {len(client.last_reply)} reply bytes.")
    await asyncio.sleep(1)
    await sample("After request")
    if input("Did the lights go dark? [y/N] ").strip().lower() not in ("y", "yes"):
        input("Select Timer in the app, close the app, then press Enter. ")
        await sample("App Timer")
    changes = list(differences(samples))
    for index, values in changes[:12]:
        print(f"Byte {index}, in tested order: {list(values)}")
    if not changes:
        print("No stable differences found. The greeting may omit mode.")


if __name__ == "__main__":
    try:
        host = sys.argv[1] if len(sys.argv) > 1 else local_settings().get("test_host")
        if not host:
            sys.exit("Usage: python3 compare_modes.py HOST")
        asyncio.run(main(host))
    except (OSError, EOFError, ValueError) as exc:
        sys.exit(f"Could not complete comparison: {type(exc).__name__} {exc}")
