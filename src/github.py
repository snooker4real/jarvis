"""Coding activity from the GitHub CLI (already logged in): pushes per repo from the events feed, plus open pull requests."""
import json
import subprocess
from datetime import datetime, timedelta


def gh(*args):
    return json.loads(subprocess.run(["gh", *args], capture_output=True, text=True, timeout=30, check=True).stdout)


def since(days):
    """Local midnight, `days` - 1 days back: days=1 is today, 7 is the last week."""
    return datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days - 1)


def summarize(events, prs, start):
    pushes = {}
    for e in events:
        if e["type"] == "PushEvent" and datetime.fromisoformat(e["created_at"].replace("Z", "+00:00")) >= start:
            repo = e["repo"]["name"].split("/")[-1]
            pushes[repo] = pushes.get(repo, 0) + 1
    mine = [p for p in prs if not p["title"].startswith("[Snyk]")]  # the bot's security PRs would drown the real ones
    return pushes, len(mine), len(prs) - len(mine)


def spoken(days):
    user = subprocess.run(["gh", "api", "user", "--jq", ".login"], capture_output=True, text=True, timeout=15, check=True).stdout.strip()
    pages = gh("api", "--paginate", "--slurp", f"users/{user}/events?per_page=100")  # authenticated: includes private repos; GitHub serves at most 300 events
    events = [e for page in pages for e in page]
    prs = gh("search", "prs", "--author", "@me", "--state", "open", "--json", "title", "--limit", "100")
    pushes, mine, bots = summarize(events, prs, since(days))
    when = "Aujourd'hui" if days == 1 else f"Sur {days} jours"
    if pushes:
        top = ", ".join(f"{r} ({n})" for r, n in sorted(pushes.items(), key=lambda x: -x[1])[:4])
        out = f"{when}, {sum(pushes.values())} push sur {len(pushes)} dépôt{'s' if len(pushes) > 1 else ''} : {top}."
    else:
        out = f"{when}, aucun push, monsieur."
    out += f" {mine} pull request{'s' if mine > 1 else ''} ouverte{'s' if mine > 1 else ''}"
    return out + (f", plus {'de 100' if bots >= 100 else bots} de Snyk à traiter." if bots else ".")
