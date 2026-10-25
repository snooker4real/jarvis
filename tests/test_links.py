import json
import tempfile
from pathlib import Path

import links

d = Path(tempfile.mkdtemp())
links.CFG = d / "links.json"
assert links.load() == [] and links.listing()["links"] == []  # no file: no links, never an error
links.CFG.write_text(json.dumps({"links": [
    {"name": "TV Tracker", "url": "https://tv.example.com", "azure": {"app": "tv", "group": "tv-rg"}},
    {"name": "Docs", "url": "https://docs.example.com"},
    {"name": "Évil", "url": "javascript:alert(1)"},  # only https links are shown
    {"name": "Plain", "url": "http://plain.example.com"},  # http to somewhere else is not shown
    {"name": "Kibana", "url": "http://localhost:5601"}, {"name": "Trick", "url": "http://localhost.evil.example"},
    {"url": "https://x.example.com"}]}))
got = links.listing()
assert [(l["id"], l["logs"]) for l in got["links"]] == [("tv-tracker", True), ("docs", False), ("kibana", False)]  # "localhost.evil.example" is not localhost
assert [l["group"] for l in got["links"]] == ["", "", ""]  # no group: listed without a title
assert [l["id"] for l in got["logs"]] == ["jarvis", "ears"]
links.CFG.write_text(json.dumps({"links": [{"name": "A", "url": "https://a.example", "group": "TV Tracker"}]}))
assert links.listing()["links"][0]["group"] == "TV Tracker"
links.CFG.write_text(json.dumps({"links": [{"name": "A", "url": "https://a.example", "group": "X"}, {"name": "B", "url": "https://b.example"}, {"name": "C", "url": "https://c.example", "group": "X"}]}))
assert [l["name"] for l in links.listing()["links"]] == ["B", "A", "C"]  # a group stays together whatever the file order
links.CFG.write_text("not json"); assert links.load() == []
links.CFG.write_text(json.dumps({"links": [{"name": "TV Tracker", "url": "https://tv.example.com", "azure": {"app": "tv", "group": "tv-rg"}}, {"name": "Docs", "url": "https://d.example.com"}]}))

# the secrets that once leaked into the log are hidden, wherever they stand
tok = "ab" * 24
assert links.redact(f'GET /?token={tok} x-jarvis: {tok} again {tok}') == "GET /?token=REDACTED x-jarvis: REDACTED again REDACTED"

# a Jarvis log: the last lines only, secrets hidden; a missing file is a message, not an error
links.LOG_DIR = d
(d / "jarvis.log").write_text("\n".join(f"line {i}" for i in range(500)) + f"\nleak token={tok}\n")
out = links.logs("jarvis", 3)
assert out.splitlines() == ["line 499", "leak token=REDACTED"][-3:] or out.splitlines()[-2:] == ["line 499", "leak token=REDACTED"]
assert len(links.logs("jarvis", 10 ** 9).splitlines()) == 501 and "illisible" in links.logs("ears")

# an Azure service: only the names from the file reach the command, as separate arguments; its output is cleaned too
seen = []
links.subprocess.run = lambda cmd, **k: seen.append(cmd) or type("P", (), {"returncode": 0, "stdout": f"ok token={tok}\n", "stderr": ""})()
assert links.logs("tv-tracker", 50) == "ok token=REDACTED\n"
assert seen[0][1:] == ["containerapp", "logs", "show", "--name", "tv", "--resource-group", "tv-rg", "--tail", "50", "--format", "text"]
assert links.logs("docs") is None and links.logs("nope; rm -rf /") is None and len(seen) == 1  # no logs for a plain link, nothing for an unknown id
links.subprocess.run = lambda cmd, **k: type("P", (), {"returncode": 1, "stdout": "", "stderr": "WARN x\nERROR: please az login\n"})()
assert links.logs("tv-tracker") == "Azure : ERROR: please az login"
print("links ok")
