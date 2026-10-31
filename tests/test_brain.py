import tempfile
from pathlib import Path

import brain

v = Path(tempfile.mkdtemp())
for d in ("raw", "wiki", "outputs", "wiki/sub", "private"):
    (v / d).mkdir(parents=True, exist_ok=True)


def note(path, text):
    (v / path).write_text(text)


note("wiki/obsidian.md", "# Obsidian\nvoir [[second-cerveau]] et [[raw/2026-10-31-source|la source]]\n")
note("wiki/second-cerveau.md", "[[Obsidian]] [[obsidian#Usages]] [[obsidian.md]] [[ghost]] [[second-cerveau]]\n")  # case, a heading, an extension, a missing note, itself
note("raw/2026-10-31-source.md", "texte sans lien\n")
note("raw/icloud-mail.md", "[[obsidian]]\n")  # mail and agenda notes are never read
note("raw/obsidian.md", "[[wiki/second-cerveau]]\n")  # same name as a wiki note: [[obsidian]] means the wiki one, a path means exactly that one
note("outputs/2026-10-31-ingest.md", "[[second-cerveau]] [[wiki/sub/deep]]\n")
note("wiki/sub/deep.md", "[[../obsidian]] [[]] [[ | ]]\n")
note("private/secret.md", "[[obsidian]]\n")  # not a vault folder
note("wiki/not-a-note.txt", "[[obsidian]]")

g = brain.graph(v)
ids = {n["id"] for n in g["nodes"]}
assert ids == {"wiki/obsidian", "wiki/second-cerveau", "wiki/sub/deep", "raw/2026-10-31-source", "raw/obsidian", "outputs/2026-10-31-ingest"}, ids
assert g["total"] == 6
assert g["broken"] == 2 and g["orphans"] == 0, (g["broken"], g["orphans"])  # [[ghost]] and [[../obsidian]]; [[]] and itself are not links to a missing note
assert g["links"] == [["outputs/2026-10-31-ingest", "wiki/second-cerveau"], ["outputs/2026-10-31-ingest", "wiki/sub/deep"],
                      ["raw/2026-10-31-source", "wiki/obsidian"], ["raw/obsidian", "wiki/second-cerveau"], ["wiki/obsidian", "wiki/second-cerveau"]], g["links"]
deg = {n["id"]: n["n"] for n in g["nodes"]}
assert deg == {"wiki/second-cerveau": 3, "wiki/obsidian": 2, "outputs/2026-10-31-ingest": 2, "wiki/sub/deep": 1, "raw/2026-10-31-source": 1, "raw/obsidian": 1}, deg
assert {n["id"]: (n["name"], n["folder"]) for n in g["nodes"]}["wiki/sub/deep"] == ("deep", "wiki")

# an empty vault, a vault with no folders, an unreadable note: a graph, never an error
assert brain.graph(Path(tempfile.mkdtemp())) == {"nodes": [], "links": [], "total": 0, "broken": 0, "orphans": 0}
(v / "raw" / "bin.md").write_bytes(b"\xff\xfe[[obsidian]]\x00")
g = brain.graph(v)
assert "raw/bin" in {n["id"] for n in g["nodes"]} and g["orphans"] == 1  # the unreadable note links nothing

# past the cap the least connected notes are left out, and the links to them with them; "total" still says how many notes there are
brain.MAX_NODES = 3
g = brain.graph(v)
assert len(g["nodes"]) == 3 and g["total"] == 7 and all(a in {n["id"] for n in g["nodes"]} and b in {n["id"] for n in g["nodes"]} for a, b in g["links"])
assert "wiki/second-cerveau" in {n["id"] for n in g["nodes"]}  # the most linked one stays
print("brain ok")
