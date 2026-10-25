"""One-time pairing for home.py. `pair_home.py tv` (accept "Jarvis Mac" on the TV screen) and
`pair_home.py atv` (type the PIN the Apple TV shows, twice: Companion, then AirPlay). On the first run it only creates ~/.jarvis-home.json with placeholder addresses to edit."""
import asyncio
import json
import sys
import time
from pathlib import Path

import home

DEFAULT = {"tv": {"ip": "192.168.1.20", "macs": ["00:00:00:00:00:00"]},  # placeholders: the real addresses live in ~/.jarvis-home.json, never in git
           "atv": {"ip": "192.168.1.21", "credentials": {}}, "homepod": {"ip": "192.168.1.22"}, "shortcuts": []}


def save(c):
    home.CFG.touch(mode=0o600)
    home.CFG.write_text(json.dumps(c, indent=1))


def pair_tv(c):
    from samsungtvws import SamsungTVWS
    tv = SamsungTVWS(host=c["tv"]["ip"], port=8002, token_file=str(home.TV_TOKEN), name=home.TV_NAME, timeout=60)
    tv.open()  # the TV shows "Autoriser ?": the token arrives once you accept
    tv.close()
    home.TV_TOKEN.chmod(0o600)  # the library writes it world-readable
    print("TV paired")


def ask_pin(name):
    """At a terminal: type it. Otherwise (run by an assistant): write it into /tmp/jarvis-pin-<protocol>."""
    if sys.stdin.isatty():
        return input(f"PIN {name}: ")
    f = Path(f"/tmp/jarvis-pin-{name}")
    print(f"waiting for {f}", flush=True)
    for _ in range(300):
        if f.exists():
            pin = f.read_text().strip()
            f.unlink()
            return pin
        time.sleep(1)
    raise TimeoutError("no PIN")


async def pair_atv(c):
    import pyatv
    from pyatv.const import Protocol
    loop = asyncio.get_running_loop()
    conf = (await pyatv.scan(loop, hosts=[c["atv"]["ip"]], timeout=5))[0]
    for proto in (Protocol.Companion, Protocol.AirPlay):
        p = await pyatv.pair(conf, proto, loop)
        await p.begin()
        pin = ask_pin(proto.name)
        p.pin(pin)
        await p.finish()
        if p.has_paired:
            c["atv"]["credentials"][proto.name] = p.service.credentials
            save(c)
            print(proto.name, "paired")
        await p.close()


if __name__ == "__main__":
    if not home.CFG.exists():
        save(DEFAULT)
        sys.exit(f"Created {home.CFG} with placeholder addresses: put your TV, Apple TV and HomePod addresses (and the TV's MAC) in it, then run this again.")
    c = home.cfg()
    pair_tv(c) if sys.argv[1] == "tv" else asyncio.run(pair_atv(c))
