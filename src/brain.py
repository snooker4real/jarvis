"""The vault as a graph: every note is a point, every [[link]] between two notes a line (what Obsidian's graph view draws).

Only raw/, wiki/ and outputs/ are read, never the iCloud mail and agenda notes (rewritten by jobs, full of untrusted text and linking nothing).
A link resolves like Obsidian's: by path ("wiki/obsidian") or by note name ("obsidian"), the alias after | and the heading after # dropped,
case ignored. A link to a note that does not exist is not drawn.
"""
import re
from pathlib import Path

FOLDERS = ("wiki", "raw", "outputs")  # a name that exists in two folders goes to the first
MAX_NODES = 300  # shortcut: the page lays the graph out in O(n²); past this the least connected notes are left out, upgrade when a vault really grows beyond it
MAX_READ = 200_000  # characters read per note: links sit in the text, not in a pasted book
LINK = re.compile(r"\[\[([^\]\n]+)\]\]")


def target(raw):
    return raw.split("|")[0].split("#")[0].strip().removesuffix(".md").lower()


def graph(vault):
    """{nodes: [{id, name, folder, n}], links: [[id, id]], total, broken, orphans} with n the number of links of a note,
    broken the links to a note that does not exist and orphans the notes with no link (what a lint checks, no model needed)."""
    vault, files = Path(vault), []
    for folder in FOLDERS:
        files += sorted(f for f in (vault / folder).rglob("*.md") if not (folder == "raw" and f.name.startswith("icloud-")))
    ids = {f: f.relative_to(vault).with_suffix("").as_posix() for f in files}
    by_path = {i.lower(): i for i in ids.values()}
    by_name = {}
    for i in ids.values():
        by_name.setdefault(i.rsplit("/", 1)[-1].lower(), i)  # files are in folder order: the first one keeps the name
    links, broken = set(), 0
    for f, a in ids.items():
        try:
            text = f.read_text(encoding="utf-8", errors="ignore")[:MAX_READ]
        except OSError:  # a file iCloud has not downloaded
            continue
        for raw in LINK.findall(text):
            t = target(raw)
            b = by_path.get(t) or by_name.get(t)
            if b and b != a:
                links.add(tuple(sorted((a, b))))
            elif t and not b:
                broken += 1
    degree = {i: 0 for i in ids.values()}
    for a, b in links:
        degree[a] += 1
        degree[b] += 1
    keep = set(sorted(degree, key=lambda i: (-degree[i], i))[:MAX_NODES])
    nodes = [{"id": i, "name": i.rsplit("/", 1)[-1], "folder": i.split("/")[0], "n": degree[i]} for i in ids.values() if i in keep]
    return {"nodes": nodes, "links": [list(l) for l in sorted(links) if l[0] in keep and l[1] in keep], "total": len(ids),
            "broken": broken, "orphans": sum(1 for d in degree.values() if not d)}
