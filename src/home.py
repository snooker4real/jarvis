"""The rest of the home, next to hue.py (lights stay there): Samsung TV, Apple TV 4K, HomePod, and any Shortcuts shortcut.

HomeKit itself has no API a script can call (Apple reserves it for apps signed with the HomeKit entitlement), so what only
HomeKit knows, like the Aqara camera, is reached through Shortcuts: build a shortcut with "Contrôler la maison" in the Shortcuts app
and Jarvis runs it by name. Settings live in ~/.jarvis-home.json (JARVIS_HOME overrides), readable by you only:
{"tv": {"ip", "macs"}, "atv": {"ip", "credentials"}, "homepod": {"ip"}, "shortcuts": ["names shown on the dashboard"]}
shortcut: device addresses are stored, not discovered on every call; edit the file (or re-run pair_home.py) if the router changes an IP.
"""
import asyncio
import difflib
import json
import os
import socket
import subprocess
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from hue import norm

CFG = Path(os.environ.get("JARVIS_HOME", Path.home() / ".jarvis-home.json"))
TV_NAME = "Jarvis Mac"  # a new name starts fresh: the TV remembers a refused "Jarvis" and stays silent about it
TV_TOKEN = CFG.with_name(".jarvis-tv-token")  # the TV hands it out once you accept "Jarvis" on its screen
# apps and inputs belong to the Apple TV (it wakes the TV and switches its input over HDMI-CEC), so the TV only gets power, volume, channels and keys
ATV_APPS = {"netflix": "com.netflix.Netflix", "youtube": "com.google.ios.youtube", "prime": "com.amazon.aiv.AIVApp",
            "disney": "com.disney.disneyplus", "spotify": "com.spotify.client", "plex": "com.plexapp.plex",
            "canal": "", "arte": "", "crunchyroll": "", "twitch": ""}  # no bundle id here: those are found by name in the box's own app list
TV_KEYS = {"home": "KEY_HOME", "back": "KEY_RETURN", "menu": "KEY_MENU", "ok": "KEY_ENTER", "up": "KEY_UP", "down": "KEY_DOWN",
           "left": "KEY_LEFT", "right": "KEY_RIGHT", "play": "KEY_PLAY", "pause": "KEY_PAUSE", "next": "KEY_FF", "previous": "KEY_REWIND"}
ATV_KEYS = {"home": "home", "back": "menu", "menu": "menu", "ok": "select", "up": "up", "down": "down", "left": "left", "right": "right",
            "play": "play", "pause": "pause", "toggle": "play_pause", "next": "next", "previous": "previous"}
APPS_CACHE = CFG.with_name(".jarvis-apps.json")  # names of every app on the Apple TV, so the voice router can recognise them without asking the box
NO_ATV = "L'Apple TV n'est pas encore appairée avec Jarvis, monsieur."


def cfg():
    return json.loads(CFG.read_text())


# ---------- Samsung TV (its websocket remote API on port 8002)

NO_TV = "La télé n'est pas appairée avec Jarvis, monsieur."


def tv_client():
    """No token yet means no pairing: connecting anyway would pop "Autoriser ?" on the screen at every button press."""
    if not TV_TOKEN.exists():
        raise PermissionError(NO_TV)
    from samsungtvws import SamsungTVWS
    return SamsungTVWS(host=cfg()["tv"]["ip"], port=8002, token_file=str(TV_TOKEN), name=TV_NAME, timeout=5)


def tv_key(*keys, times=1):
    tv = tv_client()
    try:
        for k in keys:
            tv.send_key(k, times=times)
    finally:
        tv.close()


def tv_on():
    try:
        with urllib.request.urlopen(f"http://{cfg()['tv']['ip']}:8001/api/v2/", timeout=2) as r:
            return json.load(r)["device"]["PowerState"] == "on"
    except (OSError, ValueError, KeyError):
        return False  # standby: the TV answers nothing


def magic_packet(mac):
    raw = bytes.fromhex(mac.replace(":", ""))
    return b"\xff" * 6 + raw * 16


def wake_tv():
    """Wake-on-LAN, then (if the TV stays dark) wake the Apple TV: its HDMI-CEC "one touch play" switches the TV on."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        for mac in cfg()["tv"].get("macs", []):
            s.sendto(magic_packet(mac), ("255.255.255.255", 9))
    for step in range(2):
        for _ in range(8):
            if tv_on():
                return True
            time.sleep(1)
        if step == 0:
            try:
                atv("power", "on")
            except Exception:  # Apple TV unreachable or not paired: nothing else to try
                break
    return tv_on()


def tv(action, arg=None):
    if action != "on" and not TV_TOKEN.exists():
        return NO_TV
    if action == "on":
        return "La télé est allumée, monsieur." if tv_on() or wake_tv() else "La télé ne répond pas, monsieur."
    if not tv_on():
        return "La télé est éteinte, monsieur."
    if action == "off":
        tv_key("KEY_POWER")
        return "La télé est éteinte, monsieur."
    if action == "vol":
        n = int(arg)  # the dashboard sends this number as is: cap the key presses
        tv_key("KEY_VOLUP" if n > 0 else "KEY_VOLDOWN", times=min(abs(n), 20))
        return "C'est réglé, monsieur."
    if action == "mute":
        tv_key("KEY_MUTE")
        return "Son coupé ou rétabli, monsieur."
    if action == "channel":
        if arg in ("+", "-"):
            tv_key("KEY_CHUP" if arg == "+" else "KEY_CHDOWN")
        else:
            tv_key(*[f"KEY_{d}" for d in str(max(0, min(999, int(arg))))], "KEY_ENTER")
        return "Chaîne changée, monsieur."
    tv_key(TV_KEYS[action])
    return "C'est fait, monsieur."


# ---------- Apple TV and HomePod (pyatv, one short connection per command)

def run_pyatv(dev, fn):
    import pyatv
    from pyatv.const import Protocol
    c = cfg()[dev]

    async def go():
        loop = asyncio.get_running_loop()
        conf = (await pyatv.scan(loop, hosts=[c["ip"]], timeout=5))[0]
        for proto, cred in c.get("credentials", {}).items():
            conf.set_credentials(Protocol[proto], cred)
        box = await pyatv.connect(conf, loop)
        try:
            return await fn(box)
        finally:
            box.close()
    return asyncio.run(go())


def playing(dev):
    async def fn(box):
        p = await box.metadata.playing()
        return {"state": p.device_state.name.lower(), "title": p.title or "", "artist": p.artist or ""}
    return run_pyatv(dev, fn)


def app_names():
    try:
        return json.loads(APPS_CACHE.read_text())
    except (OSError, ValueError):
        return []


def match_app(name):
    """The installed app a spoken name means: exact, else contained, else a near miss of the transcription ("Netflixe", "you tube")."""
    flat = {norm(n): n for n in app_names() + list(ATV_APPS) if len(n) > 2}
    want = norm(name).strip().replace(" plus", "+")  # spoken "Canal plus", "Disney plus"
    if want in flat:
        return flat[want]
    if hit := difflib.get_close_matches(want, flat, n=1, cutoff=0.82):
        return flat[hit[0]]
    return next((n for k, n in flat.items() if want and len(want) > 2 and want in k), None)


def refresh_apps():
    async def fn(box):
        return sorted({a.name.replace("\xa0", " ") for a in await box.apps.app_list()}, key=str.lower)
    names = run_pyatv("atv", fn)
    APPS_CACHE.write_text(json.dumps(names, ensure_ascii=False))
    return names


def atv(action, arg=None, dev="atv"):
    if dev == "atv" and not cfg()["atv"].get("credentials"):
        return NO_ATV  # unpaired, pyatv would accept the command and do nothing
    from pyatv.exceptions import NotSupportedError

    async def fn(box):
        if action == "on":
            await box.power.turn_on()
        elif action == "off":
            await box.power.turn_off()
        elif action == "vol":  # arg: percent points, or ("set", percent) for an exact level
            level = arg[1] if isinstance(arg, tuple) else max(0, min(100, box.audio.volume + arg))
            await box.audio.set_volume(level)
        elif action == "app":  # any installed app by name, else the usual ones by bundle id
            wanted = norm(match_app(arg) or arg)
            listed = await box.apps.app_list()
            APPS_CACHE.write_text(json.dumps(sorted({a.name.replace("\xa0", " ") for a in listed}, key=str.lower), ensure_ascii=False))
            found = next((a for a in listed if norm(a.name.replace("\xa0", " ")) == wanted), None) or next((a for a in listed if wanted in norm(a.name.replace("\xa0", " "))), None)
            bundle = found.identifier if found else ATV_APPS.get(wanted)
            if not bundle:
                return f"Je ne trouve pas l'application {arg} sur l'Apple TV, monsieur."
            await box.apps.launch_app(bundle)
            return f"{arg.capitalize()} est lancé sur l'Apple TV, monsieur."
        elif action == "now":
            p = await box.metadata.playing()
            return f"{p.title} de {p.artist}." if p.title and p.device_state.name == "Playing" else "Rien ne joue, monsieur."
        else:
            await getattr(box.remote_control, ATV_KEYS[action])()
        return "C'est fait, monsieur."
    try:
        return run_pyatv(dev, fn)
    except NotSupportedError:
        return NO_ATV if dev == "atv" else "Le HomePod ne sait pas faire ça, monsieur."


def auto_device(action):
    """"Pause" with no device named: whichever one is playing, the HomePod first."""
    for dev in ("homepod", "atv"):
        try:
            if playing(dev)["state"] == "playing":
                return dev
        except Exception:  # unreachable: try the next one
            pass
    return "atv"


# ---------- Shortcuts (HomeKit scenes, the Aqara camera, anything built with "Contrôler la maison")

def shortcut_names():
    return subprocess.run(["shortcuts", "list"], capture_output=True, text=True, timeout=15).stdout.splitlines()


def find_shortcut(name, names):
    """Exact name (accents and case ignored), else the one shortcut containing every word."""
    want = norm(name).split()
    exact = [n for n in names if norm(n).split() == want]
    loose = [n for n in names if want and all(w in norm(n).split() for w in want)]
    hits = exact or loose
    return hits[0] if len(hits) == 1 else None


def shortcut(name):
    listed = cfg().get("shortcuts", [])  # the dashboard only runs these, so the voice may not run others
    found = find_shortcut(name, [n for n in shortcut_names() if n in listed])
    if not found:
        return f"Je ne trouve pas un raccourci unique « {name} », monsieur."
    subprocess.run(["shortcuts", "run", found], capture_output=True, timeout=120, check=True)  # list args: no shell
    return f"Le raccourci {found} est lancé, monsieur."


# ---------- entry points: the voice router and the dashboard speak the same (device, action, arg)

def do(dev, action, arg=None):
    if dev == "auto":
        dev = auto_device(action)
    if dev == "shortcut":
        return shortcut(arg)
    if dev == "tv":
        return tv(action, arg)
    return atv(action, arg, dev)


def status():
    """What the dashboard shows; each device is asked in parallel and a silent one just shows as unreachable."""
    c = cfg()

    def ask(name, fn):
        try:
            return name, fn()
        except Exception:
            return name, None
    jobs = [("tv", lambda: {"on": tv_on()}), ("homepod", lambda: playing("homepod")),
            ("atv", lambda: {**playing("atv"), "paired": bool(c["atv"].get("credentials"))})]
    with ThreadPoolExecutor(3) as ex:
        out = dict(ex.map(lambda j: ask(*j), jobs))
    return {**out, "shortcuts": c.get("shortcuts", []), "apps": sorted(ATV_APPS), "all_apps": app_names()}
