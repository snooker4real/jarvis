"""Useful links and logs for the dashboard: your own services (a link, and the logs of an Azure Container App) and Jarvis's own log files.

~/.jarvis-links.json (JARVIS_LINKS overrides) is yours and stays out of git:
{"links": [{"name": "TV Tracker", "url": "https://...", "group": "TV Tracker", "azure": {"app": "tvtracker", "group": "tvtracker-rg"}}]}
`group` is optional: links with the same group are listed together under its title.
`azure` is optional: it adds a "logs" button that runs `az containerapp logs show` (the Azure CLI must be logged in). Only names from this
file reach a command line, as separate arguments.
"""
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

CFG = Path(os.environ.get("JARVIS_LINKS", Path.home() / ".jarvis-links.json"))
LOG_DIR = Path.home() / "Library" / "Logs"
OWN = {"jarvis": ("Journal de Jarvis", "jarvis.log"), "ears": ("Journal du micro", "jarvis-ears.log")}  # id -> (title, file)
AZ = shutil.which("az") or "/opt/homebrew/bin/az"
SAFE = ("https://", "http://localhost:", "http://localhost/", "http://127.0.0.1:", "http://127.0.0.1/")  # a plain http link is only fine for a service on this Mac (Kibana)
SECRET = re.compile(r"(token=|X-Jarvis[:=]\s*)\S+|\b[0-9a-f]{48}\b", re.I)  # the phone token, in a URL, a header or alone


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def load():
    try:
        return [l for l in json.loads(CFG.read_text()).get("links", []) if l.get("name") and str(l.get("url", "")).startswith(SAFE)]
    except (OSError, ValueError):
        return []


def listing():
    return {"links": [{"id": slug(l["name"]), "name": l["name"], "url": l["url"], "logs": bool(l.get("azure")), "group": str(l.get("group", ""))} for l in sorted(load(), key=lambda l: str(l.get("group", "")))],  # stable: the ungrouped first, a group never split in two
            "logs": [{"id": k, "name": v[0]} for k, v in OWN.items()]}


def redact(text):
    return SECRET.sub(lambda m: (m.group(1) or "") + "REDACTED", text)


def tail(path, n):
    with open(path, "rb") as f:
        f.seek(0, 2)
        f.seek(max(0, f.tell() - 256 * 1024))  # the last quarter megabyte is plenty for n lines
        return b"\n".join(f.read().splitlines()[-n:]).decode("utf-8", "replace")


def logs(id, n=200):
    """The last n lines (at most 1000) of a Jarvis log or of a linked Azure service, secrets hidden. None when the id is unknown."""
    n = max(1, min(int(n), 1000))
    if id in OWN:
        try:
            return redact(tail(LOG_DIR / OWN[id][1], n))
        except OSError as e:
            return f"Journal illisible : {e}"
    link = next((l for l in load() if slug(l["name"]) == id and l.get("azure")), None)
    if not link:
        return None
    az = link["azure"]
    try:  # az refuses a --tail above 300
        p = subprocess.run([AZ, "containerapp", "logs", "show", "--name", az["app"], "--resource-group", az["group"], "--tail", str(min(n, 300)), "--format", "text"],
                           capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as e:
        return f"Azure ne répond pas : {e}"
    return redact(p.stdout) if p.returncode == 0 else f"Azure : {p.stderr.strip().splitlines()[-1] if p.stderr.strip() else 'erreur'}"
