"""Philips Hue lights through the bridge's local API (no cloud). Pair once; the key lives in ~/.jarvis-hue.json (JARVIS_HUE overrides).

Rooms are the bridge's own groups, so renaming a room in the Hue app is all it takes. One lamp per room today; a group action
drives any number of them. shortcut: bridge address is stored at pairing time, re-pair if the router hands it a new IP.
"""
import json
import os
import re
import subprocess
import unicodedata
from pathlib import Path

CFG = Path(os.environ.get("JARVIS_HUE", Path.home() / ".jarvis-hue.json"))
DEFAULT_ROOM = os.environ.get("JARVIS_HUE_ROOM", "salon")

# ct is in mireds (153 cold ... 500 warm), bri 1..254, xy is a CIE colour.
SCENES = {
    "film": ("Film / série", {"on": True, "bri": 45, "ct": 454}),
    "coder": ("Coder", {"on": True, "bri": 210, "ct": 260}),
    "jeux": ("Jeux vidéo", {"on": True, "bri": 110, "xy": [0.25, 0.10]}),
    "lecture": ("Lecture", {"on": True, "bri": 230, "ct": 370}),
    "detente": ("Détente", {"on": True, "bri": 120, "ct": 420}),
    "nuit": ("Nuit", {"on": True, "bri": 3, "ct": 500}),
    "plein": ("Plein feu", {"on": True, "bri": 254, "ct": 233}),
}


def api(method, path, body=None):
    c = json.loads(CFG.read_text())
    # curl, not urllib: macOS "Local Network" privacy blocks the launchd-run Python (No route to host) but lets Apple's curl through
    cmd = ["/usr/bin/curl", "-s", "-m", "4", "-X", method, f"http://{c['bridge']}/api/{c['key']}{path}"]
    if body is not None:
        cmd += ["-d", json.dumps(body)]
    out = json.loads(subprocess.run(cmd, capture_output=True, text=True, check=True).stdout)
    if isinstance(out, list) and out and "error" in out[0]:
        raise RuntimeError(out[0]["error"].get("description", "hue error"))
    return out


def norm(s):
    return unicodedata.normalize("NFD", s.lower()).encode("ascii", "ignore").decode()


def rooms():
    return [{"id": i, "name": g["name"], "on": g["state"]["any_on"], "bri": g["action"].get("bri", 0),
             "key": re.sub(r"s$", "", norm(g["name"]).split()[0])}
            for i, g in api("GET", "/groups").items() if g["type"] == "Room"]


def pick(text, all_rooms, fallback="default"):
    """Rooms named in the sentence; everywhere for "partout / toutes"; else the default room (or everywhere when fallback is "all")."""
    t = norm(text)
    if re.search(r"\bpartout\b|\btoutes?\b|\btout(?:e)? la maison\b", t):
        return all_rooms
    named = [r for r in all_rooms if re.search(rf"\b{re.escape(r['key'])}s?\b", t)]
    return named or (all_rooms if fallback == "all" else [r for r in all_rooms if r["key"] == DEFAULT_ROOM][:1])


def act(room_ids, state):
    for i in room_ids:
        api("PUT", f"/groups/{i}/action", state)


def level_state(pct):
    pct = max(0, min(100, pct))
    return {"on": False} if pct == 0 else {"on": True, "bri": max(1, round(pct * 2.54))}


def status():
    return {"rooms": rooms(), "scenes": [{"key": k, "label": v[0]} for k, v in SCENES.items()]}


def apply(room, on=None, level=None, scene=None):
    """Dashboard entry point. room is a group id or "all"."""
    rs = rooms()
    ids = [r["id"] for r in rs] if room == "all" else [r["id"] for r in rs if r["id"] == str(room)]
    if not ids:
        raise ValueError("unknown room")
    if scene is not None:
        state = SCENES[scene][1]
    elif level is not None:
        state = level_state(int(level))
    else:
        state = {"on": bool(on)}
    act(ids, state)


def spoken(cmd, text):
    """cmd comes from router.light_cmd: ("off",) | ("on",) | ("scene", key) | ("level", pct|"+"|"-")."""
    rs = rooms()
    targets = pick(text, rs, "all" if cmd[0] == "off" else "default")  # "éteins la lumière" turns everything off
    if not targets:
        return "Je ne trouve pas cette pièce, monsieur."
    everywhere = len(targets) == len(rs) and len(rs) > 1
    where = "partout" if everywhere else " et ".join(r["name"].lower() for r in targets)
    if cmd[0] == "scene":
        act([r["id"] for r in targets], SCENES[cmd[1]][1])
        return f"Ambiance {SCENES[cmd[1]][0].lower()}, {where}, monsieur."
    if cmd[0] == "level":
        for r in targets:
            pct = cmd[1] if isinstance(cmd[1], int) else round(r["bri"] / 2.54) + (25 if cmd[1] == "+" else -25)
            act([r["id"]], level_state(pct))
        return f"C'est réglé, {where}, monsieur."
    act([r["id"] for r in targets], {"on": cmd[0] == "on"})
    if everywhere:
        return f"Les lumières sont {'allumées' if cmd[0] == 'on' else 'éteintes'}, monsieur."
    return f"{where.capitalize()} : lumière {'allumée' if cmd[0] == 'on' else 'éteinte'}, monsieur."
