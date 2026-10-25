"""Restaurant prospecting, read from the Restaus repo (prospection.py runs it every morning at 9:00 and keeps prospects.json).

Statuses come from that repo: prêt (site made, not yet visited), visité, signé, refus, écarté, nouveau (no site made yet).
Changing a status goes through the repo's own `prospection.py statut` command so its CSV and the GitHub sync stay consistent.
"""
import json
import os
import re
import subprocess
import threading
from pathlib import Path

from hue import norm

REPO = Path(os.environ.get("JARVIS_RESTAUS", Path.home() / "Restaurants" / "Restaus"))
DIR = REPO / "prospects"
STATUSES = ("prêt", "visité", "signé", "refus", "annulé")  # annulé: not a real restaurant, see set_status
_lock = threading.Lock()  # prospection.py rewrites the same files: two taps must not run it twice at once


def load():
    return json.loads((DIR / "prospects.json").read_text(encoding="utf-8"))["prospects"]


def card(p):
    base = DIR / p["slug"]
    return {"slug": p["slug"], "nom": p["nom"], "commune": p["commune"], "telephone": p.get("telephone") or "",
            "note": p.get("note"), "avis": p.get("nb_avis"), "statut": p["statut"], "maquette": p.get("maquette", ""),
            "quand": p.get("quand_passer", ""), "approche": (base / "approche.md").exists(),
            "devis": bool(p.get("devis")), "lien_google": p.get("lien_google", "")}


def tour_slugs():
    """The latest tournée file lists the day's prospects through their mockup URLs. Returns (date, [slug])."""
    files = sorted(DIR.glob("tournee-*.md"))
    if not files:
        return None, []
    return files[-1].stem[8:], re.findall(r"maquettes/([^/\s)]+)/", files[-1].read_text(encoding="utf-8"))


def summary():
    ps = load()
    day, slugs = tour_slugs()
    by_slug = {p["slug"]: p for p in ps.values() if p.get("slug")}  # "nouveau" prospects have no site yet, hence no slug
    tour = [card(by_slug[s]) for s in slugs if s in by_slug]
    counts = {}
    for p in ps.values():
        counts[p["statut"]] = counts.get(p["statut"], 0) + 1
    ready = sorted((p for p in ps.values() if p["statut"] == "prêt" and p["slug"] not in slugs), key=lambda p: -(p.get("nb_avis") or 0))
    gone = sorted((p for p in ps.values() if p["statut"] == "annulé"), key=lambda p: p.get("annule_le", ""), reverse=True)
    return {"counts": counts, "day": day, "tour": tour,
            "annules": [{"nom": p["nom"], "commune": p.get("commune", ""), "raison": p.get("raison", ""), "quand": p.get("annule_le", "")} for p in gone],
            "followup": [card(p) for p in ps.values() if p["statut"] == "visité"],
            "reserve": [card(p) for p in ready]}


def find(name):
    """The prospect whose name or slug contains every word of `name` (accents ignored); None unless exactly one matches."""
    words = norm(name).replace("'", " ").split()
    hits = [p for p in load().values() if words and p["statut"] != "annulé" and all(w in norm(p["nom"] + " " + p.get("slug", "")) for w in words)]  # a cancelled one has no site to update
    exact = [p for p in hits if norm(p["nom"]).strip() == " ".join(words)]
    hits = exact or hits
    return hits[0] if len(hits) == 1 else None


def set_status(slug, statut):
    """"annulé" runs `prospection.py annuler`: the site leaves GitHub Pages, the folder goes, the card stays on the cancelled list."""
    if statut not in STATUSES or slug not in {p.get("slug") for p in load().values()}:
        raise ValueError("unknown prospect or status")
    py = REPO / ".venv" / "bin" / "python"
    args = ["annuler", slug] if statut == "annulé" else ["statut", slug, statut]
    with _lock:
        p = subprocess.run([str(py) if py.exists() else "python3", "prospection.py", *args], cwd=REPO, timeout=180, capture_output=True, text=True)
    if p.returncode:  # the repo explains its refusals (a signed restaurant cannot be cancelled): say it, not "exit status 1"
        raise RuntimeError(p.stderr.strip().splitlines()[-1] if p.stderr.strip() else "prospection.py a échoué")


def spoken_tour():
    s = summary()
    if not s["tour"]:
        return "Pas de tournée préparée, monsieur."
    names = ", ".join(f"{c['nom']} à {c['commune']}" for c in s["tour"])
    left = [c for c in s["tour"] if c["statut"] == "prêt"]
    out = f"Tournée du {s['day'][8:]}/{s['day'][5:7]} : {names}."
    out += f" {len(left)} à visiter." if len(left) != len(s["tour"]) else ""
    return out + f" {len(s['reserve'])} autres sites sont prêts en réserve."


def spoken_todo():
    s = summary()
    done = s["counts"].get("visité", 0) + s["counts"].get("signé", 0) + s["counts"].get("refus", 0)
    todo = [c for c in s["tour"] if c["statut"] == "prêt"]
    out = f"{done} restaurant{'s' if done > 1 else ''} prospecté{'s' if done > 1 else ''}. "
    if s["followup"]:
        out += "À relancer : " + ", ".join(c["nom"] for c in s["followup"][:4]) + ". "
    out += ("Aujourd'hui, à visiter : " + ", ".join(c["nom"] for c in todo) + ".") if todo else "Rien à visiter aujourd'hui."
    return out + f" {len(s['reserve'])} sites en réserve."
