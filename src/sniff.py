"""Live look at the names this Mac asks for and connects to, with tshark (the one part that needs the BPF permission, see README).

Only the first packet of each conversation is read: the DNS question, the TLS ClientHello (it carries the server name in clear) and
the QUIC Initial. Nothing else is decoded and nothing is kept. Each name is checked against a list of hosts that serve malware
(abuse.ch's URLhaus through malware-filter, refreshed once a day) and against the shape of a DNS tunnel (a name or a label far longer than any real one).
An alert is a notification and a line in the history, like the security watch's.
"""
import ipaddress
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

import security

TSHARK = shutil.which("tshark") or "/opt/homebrew/bin/tshark"
BLOCKLIST = Path(os.environ.get("JARVIS_BLOCKLIST", Path.home() / ".jarvis-blocklist"))
BLOCKLIST_URL = "https://malware-filter.gitlab.io/malware-filter/urlhaus-filter-hosts.txt"  # abuse.ch's URLhaus, as a hosts file (URLhaus's own was withdrawn)
# DNS questions, TLS ClientHellos (record type 22, handshake type 1: IPv4 and IPv6 each have their own offsets) and QUIC Initials (padded to 1200 bytes or more)
FILTER = ("udp port 53 or (tcp dst port 443 and ((ip and tcp[((tcp[12] & 0xf0) >> 2)] = 0x16 and tcp[((tcp[12] & 0xf0) >> 2) + 5] = 0x01) "
          "or (ip6 and ip6[40 + ((ip6[52] & 0xf0) >> 2)] = 0x16 and ip6[45 + ((ip6[52] & 0xf0) >> 2)] = 0x01))) or (udp dst port 443 and greater 1200)")
DISPLAY = "dns.flags.response == 0 || tls.handshake.type == 1"
FIELDS = ("ip.dst", "ipv6.dst", "dns.qry.name", "tls.handshake.extensions_server_name")
LONG_NAME, LONG_LABEL = 100, 40  # a real name rarely passes 60 characters, a label 30: a tunnel carries data in them
NOT_HOSTS = {"localhost", "localhost.localdomain", "local", "broadcasthost", "ip6-localhost", "ip6-loopback", "0.0.0.0", "127.0.0.1", "::1"}
RETRY = 5 * 60  # without the permission, look again in 5 minutes
CHECK = 30  # seconds between two looks at the default network interface
AGAIN = 6 * 3600  # the same alert at most every 6 hours
DAY = 86400

on_alert = None  # called with each alert text (the server keeps it in the history)
state = {"running": False, "detail": "pas démarré", "seen": 0}
_listed = {"mtime": None, "names": set()}
_told = {}


def norm(ip):
    try:
        return str(ipaddress.ip_address(ip))
    except ValueError:
        return ip


def entries(text):
    """Names and addresses of a hosts-style list ("127.0.0.1 name", or one name per line), comments and localhost lines left out."""
    out = set()
    for l in text.splitlines():
        words = l.split("#")[0].split()
        if words and re.fullmatch(r"[a-z0-9._:-]+", words[-1].lower()) and words[-1].lower() not in NOT_HOSTS:
            out.add(norm(words[-1].lower()))
    return out


def blocklist():
    try:
        mtime = BLOCKLIST.stat().st_mtime
    except OSError:
        return set()
    if mtime != _listed["mtime"]:
        _listed.update(mtime=mtime, names=entries(BLOCKLIST.read_text(errors="ignore")))
    return _listed["names"]


def refresh_blocklist():
    """The malware hosts list once a day. An empty or failed download never replaces a list that works."""
    try:
        if time.time() - BLOCKLIST.stat().st_mtime < DAY:
            return
    except OSError:
        pass
    try:
        names = entries(urllib.request.urlopen(BLOCKLIST_URL, timeout=30).read(5_000_000).decode("utf-8", "ignore"))
    except (OSError, ValueError):
        return
    if names:
        BLOCKLIST.write_text("\n".join(sorted(names)) + "\n")


def verdict(name, ip=""):
    """Why this name or address is worth an alert, or None."""
    bad, parts = blocklist(), name.lower().rstrip(".").split(".") if name else []
    if parts[-1:] == ["invalid"]:  # reserved (RFC 6761) and never answered: Chrome and Electron probe with "this-url-does-not-exist-<uuid>.invalid"; a tunnel needs a name that resolves
        return None
    if any(".".join(parts[i:]) in bad for i in range(len(parts))):  # the name itself or any parent domain
        return "hôte de la liste noire (logiciels malveillants)"
    if ip and norm(ip) in bad:
        return "adresse de la liste noire (logiciels malveillants)"
    if parts and (len(name) > LONG_NAME or max(map(len, parts)) > LONG_LABEL):
        return "nom démesuré (tunnel DNS ?)"
    return None


def owner(ip):
    """The program holding a connection to this address right now, if osquery sees it."""
    try:
        names = sorted({c["name"] for c in security.outbound() if norm(c["ip"]) == norm(ip)})
    except Exception:
        names = []
    return ", ".join(names) or "programme inconnu"


def line(text):
    """One tshark line: the addresses, then the DNS question and the TLS server name. A DNS line's address is the resolver's: not checked."""
    ip4, ip6, question, sni = (text.rstrip("\n").split("\t") + ["", "", "", ""])[:4]
    name, ip = question or sni, "" if question else ip4 or ip6
    state["seen"] += 1
    reason = verdict(name, ip)
    if reason is None or time.time() - _told.get((reason, name or ip), 0) < AGAIN:
        return
    _told[(reason, name or ip)] = time.time()
    text = f"Réseau : {reason} : {name or ip}" + ("" if question else f" ({owner(ip)})")
    security.notify(text)
    if on_alert:
        on_alert(text)


def command(iface):
    return [TSHARK, "-i", iface, "-l", "-n", "-f", FILTER, "-Y", DISPLAY, "-T", "fields", *(a for f in FIELDS for a in ("-e", f)), "-E", "separator=/t", "-E", "occurrence=f"]


def interface():
    m = re.search(r"interface:\s*(\S+)", security.sh("route", "-n", "get", "default"))
    return os.environ.get("JARVIS_SNIFF_IFACE") or (m[1] if m else None)


def read(proc):
    for text in proc.stdout:
        try:
            line(text)
        except Exception as e:  # one odd line or a failed notification must not end the capture
            print("sniff:", e, flush=True)


def loop():
    """Runs tshark on the default interface and restarts it when it stops or the interface changes. Without the BPF permission it says so and tries again later."""
    while True:
        iface = interface()
        if not iface or not Path(TSHARK).exists():
            state.update(running=False, detail="tshark ou réseau introuvable")
            time.sleep(RETRY)
            continue
        started = time.time()
        proc = subprocess.Popen(command(iface), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        state.update(running=True, detail=f"capture sur {iface}")
        threading.Thread(target=read, args=(proc,), daemon=True).start()
        look = 0
        while True:
            try:
                proc.wait(timeout=1)  # a tshark that cannot capture exits at once: the panel must not say "running" for long
                break
            except subprocess.TimeoutExpired:
                pass
            if time.time() >= look:
                look = time.time() + CHECK
                if interface() != iface:  # the default route moved (Wi-Fi to Ethernet): follow it
                    break
                refresh_blocklist()
        if proc.poll() is None:
            proc.kill()
        err = [l for l in proc.stderr.read().splitlines() if l.strip() and "packets captured" not in l]
        why = next((l for l in err if l.startswith("tshark:")), err[-1] if err else "tshark s'est arrêté")  # tshark says "tshark: <reason>", then a long how-to
        state.update(running=False, detail=why[:200])
        time.sleep(RETRY if time.time() - started < 10 else 5)  # a quick exit is the missing permission, not worth a loop


def status():
    return {**state, "blocklist": len(blocklist())}
