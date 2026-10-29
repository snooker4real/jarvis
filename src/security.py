"""Blue-team check of this Mac, read-only and without sudo, with the tools Homebrew installed: the application firewall,
the TCP ports open to the network (osquery), launch agents that start by themselves, secrets in Jarvis's own git history (gitleaks).

Left out on purpose: Wireshark/TShark (a capture needs root and is not a spoken answer), Lynis (needs sudo, minutes of output), YARA
(no rules to match), Wazuh/Velociraptor/Zeek (stacks, not installed).
"""
import hashlib
import json
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

ROOT = Path(__file__).parent.parent
AGENTS = Path.home() / "Library" / "LaunchAgents"
FIREWALL = "/usr/libexec/ApplicationFirewall/socketfilterfw"
OSQUERY = shutil.which("osqueryi") or "/usr/local/bin/osqueryi"
GITLEAKS = shutil.which("gitleaks") or "/opt/homebrew/bin/gitleaks"
SYSTEM_PATHS = ("/System/", "/usr/libexec/")  # macOS's own listeners (AirPlay receiver, Handoff): not worth a warning. By path: a name is free to choose
STATE = Path(os.environ.get("JARVIS_SECURITY_FILE", Path.home() / ".jarvis-security.json"))  # what was there at the last pass
WATCH = 5 * 60  # between two passes of the watch
MIN_GAP = 10  # a forced check at most once every 10 s: osquery and gitleaks each time are not free
TTL = 10 * 60  # a check takes about a second; the dashboard and the voice share the last result
LISTEN = ("select distinct p.name as name, p.path as path, l.port as port from listening_ports l join processes p using(pid) "
          "where l.protocol = 6 and l.port > 0 and l.address not in ('127.0.0.1', '::1') order by l.port")

on_alert = None  # called with each alert text (the server keeps it in the history)
_cache = {"t": 0.0, "data": None}
_lock = threading.Lock()
now = time.time  # replaced in tests


def sh(*cmd, timeout=30):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout


def firewall():
    return "enabled" in sh(FIREWALL, "--getglobalstate")


def exposed():
    """Programs listening on all interfaces (not only on this Mac), as [{name, port}], macOS's own left out."""
    return [{"name": r["name"], "port": int(r["port"])} for r in json.loads(sh(OSQUERY, "--json", LISTEN)) if not r["path"].startswith(SYSTEM_PATHS)]


def leaks():
    """Secrets gitleaks finds in every commit of this repo, as [{file, rule}] (the secret itself is redacted and never kept)."""
    return [{"file": r["File"], "rule": r["RuleID"]} for r in json.loads(sh(GITLEAKS, "git", str(ROOT), "--no-banner", "--redact", "-f", "json", "-r", "-") or "[]")]


def agents():
    return sorted(p.stem for p in AGENTS.glob("*.plist") if not p.stem.startswith(("com.jarvis.", "com.apple.")))


WATCHED = [Path.home() / n for n in (".jarvis-token", ".ssh/authorized_keys", ".zshrc", ".zprofile")] + [Path("/etc/hosts")]  # where a persistence or a redirection hides


def hashes():
    """"fichier <name> <8 hex of its SHA-256>" for each watched file that exists and each launch agent plist: a changed file becomes a new item."""
    files = [*WATCHED, *sorted(AGENTS.glob("*.plist"))]
    return [f"fichier {p.name} {hashlib.sha256(p.read_bytes()).hexdigest()[:8]}" for p in files if p.is_file()]


def attempt(fn):
    try:
        return fn()
    except Exception:  # a tool missing or a changed output must not hide the other answers
        return None


def check(force=False):
    with _lock:
        age = now() - _cache["t"]
        if not _cache["data"] or age > (MIN_GAP if force else TTL):
            _cache.update(t=now(), data={"checked": now(), "firewall": attempt(firewall), "exposed": attempt(exposed), "leaks": attempt(leaks), "agents": attempt(agents), "files": attempt(hashes)})
        return _cache["data"]


def spoken(res):
    out = []
    if res["firewall"] is False:
        out.append("Le pare-feu est désactivé.")
    if res["exposed"]:
        out.append("Ouvert au réseau : " + ", ".join(f"{e['name']} sur le port {e['port']}" for e in res["exposed"]) + ".")
    if res["leaks"]:
        out.append(f"{len(res['leaks'])} secret{'s' if len(res['leaks']) > 1 else ''} dans l'historique de Jarvis.")
    blind = [n for n, k in (("le pare-feu", "firewall"), ("les ports", "exposed"), ("les secrets", "leaks")) if res[k] is None]
    if blind:
        out.append("Je n'ai pas pu vérifier " + " ni ".join(blind) + ".")
    return " ".join(out) or "Rien d'anormal, monsieur : pare-feu actif, aucun port inconnu, aucun secret dans l'historique."


def items(res):
    return sorted([*(f"port {e['name']} :{e['port']}" for e in res["exposed"]), *(f"agent {a}" for a in res["agents"]), *res["files"], *(["pare-feu désactivé"] if res["firewall"] is False else [])])


def fresh(res):
    """What was not there at the previous pass (the first pass only records). A tool that failed skips the pass: its items would look new on the next one."""
    if None in (res["firewall"], res["exposed"], res["agents"], res["files"]):
        return []
    now_items = items(res)
    try:
        before = set(json.loads(STATE.read_text()))
    except (OSError, ValueError):
        before = None
    STATE.touch(mode=0o600)
    STATE.write_text(json.dumps(now_items))
    return [] if before is None else [i for i in now_items if i not in before]


def notify(text):
    """A macOS notification; the text goes in as an argument, never into the script (process and file names are not ours)."""
    subprocess.run(["osascript", "-e", "on run argv", "-e", 'display notification (item 1 of argv) with title "Jarvis, sécurité"', "-e", "end run", text], timeout=10)


def watch_loop():
    while True:
        try:
            if new := fresh(check(force=True)):
                text = "Nouveau sur le Mac : " + ", ".join(new)
                notify(text)
                if on_alert:
                    on_alert(text)
        except Exception as e:  # one failed pass must not end the watch
            print("security watch:", e, flush=True)
        time.sleep(WATCH)
