"""Devices on the local network: a ping sweep of the /24 fills the ARP table, then the table is read.

The scan runs by itself every 45 minutes (and on request); everything else reads the last result. Only Apple's own tools are
launched (ping, arp, ifconfig, route): macOS "Local Network" privacy blocks a launchd-run Python that opens sockets itself.
Who is alive comes from the pings, names from the router's DNS (reverse lookup) and from what Jarvis already knows (TV, Apple TV,
HomePod, Hue bridge). The ARP table adds MAC and vendor (oui.txt) when macOS lets this process read it; under the same privacy rule it
can come back empty, and the list is then simply without MACs.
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
from pathlib import Path

import home
import hue
from hue import norm

TTL = 45 * 60  # between two automatic scans (30 to 60 minutes was asked)
MIN_GAP = 10  # a forced scan ("Scanner") at most once every 10 s: 254 pings are not free
WORKERS = 64
PING = ["/sbin/ping", "-c1", "-W", "400", "-t", "1"]
TAILSCALE = shutil.which("tailscale") or "/Applications/Tailscale.app/Contents/MacOS/Tailscale"
ARP = re.compile(r"^(\S+) \(([\d.]+)\) at ([0-9a-f:]+) on ", re.I | re.M)  # "(incomplete)" has no MAC: it never matches
OUI = {}
for line in (Path(__file__).parent / "oui.txt").read_text().splitlines():
    if line and not line.startswith("#"):
        OUI[line[:6]] = line[7:]

_cache = {"t": 0.0, "data": None}
_lock = threading.Lock()
now = time.time  # replaced in tests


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
    """(network, own address, gateway, own MAC): the default interface's /24 (a wider mask is cut to the /24 around us: never sweep a /16)."""
    route = sh("route", "-n", "get", "default")
    iface = re.search(r"interface:\s*(\S+)", route).group(1)
    gateway = (re.search(r"gateway:\s*([\d.]+)", route) or [None, ""])[1]
    conf = sh("ifconfig", iface)
    ip, mask = re.search(r"inet ([\d.]+) netmask (0x[0-9a-f]+)", conf).groups()
    prefix = max(24, bin(int(mask, 16)).count("1"))
    mac = (re.search(r"ether ([0-9a-f:]+)", conf) or [None, ""])[1]
    mac = "" if mac == "02:00:00:00:00:00" else mac  # what macOS shows a process without the local-network permission
    return ipaddress.ip_network(f"{ip}/{prefix}", strict=False), ip, gateway, mac


def sweep(net, own, ping=ping):
    """Addresses that answered a ping."""
    hosts = [str(h) for h in net.hosts() if str(h) != own]
    with ThreadPoolExecutor(WORKERS) as ex:
        return {h for h, alive in zip(hosts, ex.map(ping, hosts)) if alive}


def fix_mac(mac):
    """arp prints 18:df:26:cb:d:b0: every part padded to two digits."""
    return ":".join(p.zfill(2) for p in mac.lower().split(":"))


def vendor(mac):
    if not mac:
        return ""
    if int(mac[:2], 16) & 2:  # "locally administered": a phone hiding its real address, no vendor to read
        return "adresse privée"
    return OUI.get(mac[:8].replace(":", ""), "")


def parse_arp(text, net):
    out, hosts = {}, set(net.hosts())
    for name, ip, mac in ARP.findall(text):
        a = ipaddress.ip_address(ip)
        if a not in hosts or mac.lower() == "ff:ff:ff:ff:ff:ff":
            continue
        host = name.split(".")[0] if name != "?" else ""
        out[ip] = {"ip": ip, "name": "" if re.fullmatch(r"[0-9a-f]{12}", host, re.I) else host, "mac": fix_mac(mac)}  # a hostname that is just the MAC says nothing
    return out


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
    net, own, gateway, own_mac = subnet()
    alive = sweep(net, own)
    try:
        table = sh("arp", "-a", timeout=15)
    except subprocess.TimeoutExpired:  # the router's DNS is slow: addresses without names are better than no list
        table = sh("arp", "-an")
    seen = parse_arp(table, net)  # may be empty: see the top of the file
    ips = sorted(alive | set(seen) | {own}, key=ipaddress.ip_address)
    with ThreadPoolExecutor(WORKERS) as ex:
        names = dict(zip(ips, ex.map(lookup, ips)))
    known = {**labels(), own: "Ce Mac", gateway: "Box"}
    devices = []
    for ip in ips:
        mac = fix_mac(own_mac) if ip == own and own_mac else seen.get(ip, {}).get("mac", "")
        devices.append({"ip": ip, "name": seen.get(ip, {}).get("name") or names[ip], "mac": mac, "vendor": vendor(mac), "label": known.get(ip, ""), "known": ip in known, "online": True})
    for ip, label in known.items():  # a device Jarvis controls that does not answer (TV in standby, Apple TV asleep) stays in the list, marked offline
        if ip and ip not in ips and ipaddress.ip_address(ip) in net:
            devices.append({"ip": ip, "name": "", "mac": "", "vendor": "", "label": label, "known": True, "online": False})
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
        return data


def scan_loop():
    while True:
        scan(force=True)
        time.sleep(TTL)


def title(d):
    return d["label"] or d["name"] or d["vendor"] or d["ip"]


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
    hits = [d for d in res["devices"] if words and all(w in norm(f"{d['label']} {d['name']} {d['vendor']}") for w in words)]
    if not hits:
        close = difflib.get_close_matches(" ".join(words), [norm(title(d)) for d in res["devices"]], n=1, cutoff=0.7)
        hits = [d for d in res["devices"] if close and norm(title(d)) == close[0]]
    if not hits:
        return f"Je ne trouve pas d'appareil nommé {query} sur le réseau, monsieur."
    return " ; ".join(f"{title(d)} est en {say_ip(d['ip'])}" + ("" if d["online"] else " mais ne répond pas") for d in hits[:3]) + ", monsieur."
