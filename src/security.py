"""Blue-team check of this Mac, read-only and without sudo, with the tools Homebrew installed: the application firewall,
the TCP ports open to the network (osquery), launch agents that start by themselves, secrets in Jarvis's own git history (gitleaks).

Left out on purpose: Wireshark/TShark (a capture needs root and is not a spoken answer), Lynis (needs sudo, minutes of output), YARA
(no rules to match), Wazuh/Velociraptor/Zeek (stacks, not installed).
"""
import json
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
MIN_GAP = 10  # a forced check at most once every 10 s: osquery and gitleaks each time are not free
TTL = 10 * 60  # a check takes about a second; the dashboard and the voice share the last result
LISTEN = ("select distinct p.name as name, p.path as path, l.port as port from listening_ports l join processes p using(pid) "
          "where l.protocol = 6 and l.port > 0 and l.address not in ('127.0.0.1', '::1') order by l.port")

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


def attempt(fn):
    try:
        return fn()
    except Exception:  # a tool missing or a changed output must not hide the other answers
        return None


def check(force=False):
    with _lock:
        age = now() - _cache["t"]
        if not _cache["data"] or age > (MIN_GAP if force else TTL):
            _cache.update(t=now(), data={"checked": now(), "firewall": attempt(firewall), "exposed": attempt(exposed), "leaks": attempt(leaks), "agents": attempt(agents)})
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
