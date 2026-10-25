"""Devices on the local network: a ping sweep of the /24 says who is alive, the router's DNS and Jarvis's own settings give the names.

The scan runs by itself every 45 minutes (and on request); everything else reads the last result. Only Apple's own tools are
launched (ping, route, ifconfig): macOS "Local Network" privacy blocks a launchd-run Python that opens sockets itself, and it also
hides the ARP table from such a process, so there are no MAC addresses or vendors here.
"""
import difflib
import ipaddress
import json
import re
import shutil
import socket
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import home
import hue
from hue import norm

TTL = 45 * 60  # between two automatic scans (30 to 60 minutes was asked)
MIN_GAP = 10  # a forced scan ("Scanner") at most once every 10 s: 254 pings are not free
WORKERS = 64
PING = ["/sbin/ping", "-c1", "-W", "400", "-t", "1"]
TAILSCALE = shutil.which("tailscale") or "/Applications/Tailscale.app/Contents/MacOS/Tailscale"

_cache = {"t": 0.0, "data": None}
_lock = threading.Lock()
now = time.time  # replaced in tests
on_scan = None  # called with each real scan (the server keeps it in the history)


def sh(*cmd, timeout=20):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout


def ping(ip):
    return subprocess.run([*PING, ip], capture_output=True, timeout=5).returncode == 0  # the attempt also fills the ARP table


def lookup(ip):
    """Name the router's DNS gives this address ("samsung.home" -> "samsung"), or "" ("ecb5fabe390f" is just a MAC: no name)."""
    try:
        host = socket.gethostbyaddr(ip)[0].split(".")[0]
    except OSError:
        return ""
    return "" if host == ip or re.fullmatch(r"[0-9a-f]{12}", host, re.I) else host


def subnet():
    """(network, own address, gateway): the default interface's /24 (a wider mask is cut to the /24 around us: never sweep a /16)."""
    route = sh("route", "-n", "get", "default")
    iface = re.search(r"interface:\s*(\S+)", route).group(1)
    gateway = (re.search(r"gateway:\s*([\d.]+)", route) or [None, ""])[1]
    conf = sh("ifconfig", iface)
    ip, mask = re.search(r"inet ([\d.]+) netmask (0x[0-9a-f]+)", conf).groups()
    prefix = max(24, bin(int(mask, 16)).count("1"))
    return ipaddress.ip_network(f"{ip}/{prefix}", strict=False), ip, gateway


def sweep(net, own, ping=ping):
    """Addresses that answered a ping."""
    hosts = [str(h) for h in net.hosts() if str(h) != own]
    with ThreadPoolExecutor(WORKERS) as ex:
        return {h for h, alive in zip(hosts, ex.map(ping, hosts)) if alive}


def labels():
    """What Jarvis already calls its own devices, by address."""
    out = {}
    try:
        c = home.cfg()
        for key, label in (("tv", "Télé Samsung"), ("atv", "Apple TV 4K"), ("homepod", "HomePod")):
            if c.get(key, {}).get("ip"):
                out[c[key]["ip"]] = label
    except (OSError, ValueError):
        pass  # no home settings yet
    try:
        out[json.loads(hue.CFG.read_text())["bridge"]] = "Pont Hue"
    except (OSError, ValueError, KeyError):
        pass
    return out


def tailnet():
    """Tailscale peers (name, address, system, online), or [] when the CLI is missing or logged out."""
    try:
        status = json.loads(sh(TAILSCALE, "status", "--json", timeout=10))
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return []
    peers = []
    for p in [status.get("Self") or {}, *(status.get("Peer") or {}).values()]:
        ips = [i for i in p.get("TailscaleIPs") or [] if "." in i]
        if ips:
            peers.append({"name": p.get("HostName", ""), "ip": ips[0], "os": p.get("OS", ""), "online": bool(p.get("Online")), "self": p is status.get("Self")})
    return sorted(peers, key=lambda p: (not p["online"], p["name"].lower()))


def _scan():
    net, own, gateway = subnet()
    ips = sorted(sweep(net, own) | {own}, key=ipaddress.ip_address)
    with ThreadPoolExecutor(WORKERS) as ex:
        names = dict(zip(ips, ex.map(lookup, ips)))
    known = {**labels(), own: "Ce Mac", gateway: "Box"}
    devices = [{"ip": ip, "name": names[ip], "label": known.get(ip, ""), "known": ip in known, "online": True} for ip in ips]
    for ip, label in known.items():  # a device Jarvis controls that does not answer (TV in standby, Apple TV asleep) stays in the list, marked offline
        if ip and ip not in ips and ipaddress.ip_address(ip) in net:
            devices.append({"ip": ip, "name": "", "label": label, "known": True, "online": False})
    devices.sort(key=lambda d: ipaddress.ip_address(d["ip"]))
    return {"scanned": int(now()), "subnet": str(net), "devices": devices, "tailnet": tailnet()}


def scan(force=False):
    """The last scan, or a new one when there is none, it is older than TTL, or `force` (not twice within MIN_GAP seconds)."""
    with _lock:
        age = now() - _cache["t"]
        if _cache["data"] and age < (MIN_GAP if force else TTL):
            return _cache["data"]
        try:
            data = _scan()
        except Exception as e:  # no route, a tool missing: the dashboard shows the reason, the last good list stays
            return _cache["data"] or {"scanned": int(now()), "subnet": "", "devices": [], "tailnet": [], "error": str(e)[:120]}
        _cache.update(t=now(), data=data)
    if on_scan:  # outside the lock: a slow database must not hold up the next question
        on_scan(data)
    return data


def scan_loop():
    while True:
        scan(force=True)
        time.sleep(TTL)


def title(d):
    return d["label"] or d["name"] or d["ip"]


def spoken(res):
    devs = [d for d in res["devices"] if d["online"]]
    off = [title(d) for d in res["devices"] if not d["online"]]
    if not devs:
        return "Je ne vois aucun appareil sur le réseau, monsieur."
    named = sorted(devs, key=lambda d: (not d["known"], not (d["name"] or d["label"])))
    names = [title(d) for d in named[:6] if d["label"] or d["name"]]
    rest = len(devs) - len(names)
    out = f"Je vois {len(devs)} appareil{'s' if len(devs) > 1 else ''} sur le réseau" + (f" : {', '.join(names)}" + (f", et {rest} autre{'s' if rest > 1 else ''}" if rest else "") if names else "")
    return out + (f". Ne répond pas : {', '.join(off)}" if off else "") + ", monsieur."


def say_ip(ip):
    return ip.replace(".", " point ")  # read digit group by digit group, not as a date


def spoken_ip(res, query):
    words = [w for w in norm(query).replace("'", " ").split() if w not in ("la", "le", "les", "l", "du", "de", "des", "ma", "mon", "mes", "d")]
    hits = [d for d in res["devices"] if words and all(w in norm(f"{d['label']} {d['name']}") for w in words)]
    if not hits:
        close = difflib.get_close_matches(" ".join(words), [norm(title(d)) for d in res["devices"]], n=1, cutoff=0.7)
        hits = [d for d in res["devices"] if close and norm(title(d)) == close[0]]
    if not hits:
        return f"Je ne trouve pas d'appareil nommé {query} sur le réseau, monsieur."
    return " ; ".join(f"{title(d)} est en {say_ip(d['ip'])}" + ("" if d["online"] else " mais ne répond pas") for d in hits[:3]) + ", monsieur."
