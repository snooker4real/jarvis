import json

import security

# the pieces: firewall text, osquery rows (macOS's own listeners dropped), gitleaks report, launch agents
security.sh = lambda *cmd, **k: "Firewall is disabled. (State = 0)" if cmd[0] == security.FIREWALL else "Firewall is enabled. (State = 1)"
assert security.firewall() is False
security.sh = lambda *cmd, **k: "Firewall is enabled. (State = 1)"
assert security.firewall() is True
rows = [{"name": "ControlCenter", "path": "/System/Library/CoreServices/ControlCenter.app/Contents/MacOS/ControlCenter", "port": "5000"},
        {"name": "rapportd", "path": "/Users/jo/Downloads/rapportd", "port": "9999"},  # a system name from a user folder is not macOS
        {"name": "Python", "path": "/opt/homebrew/bin/python3", "port": "8080"}]
security.sh = lambda *cmd, **k: json.dumps(rows)
assert security.exposed() == [{"name": "rapportd", "port": 9999}, {"name": "Python", "port": 8080}]
security.sh = lambda *cmd, **k: json.dumps([{"File": "a.env", "RuleID": "aws-key", "Secret": "REDACTED"}])
assert security.leaks() == [{"file": "a.env", "rule": "aws-key"}]  # the secret itself is never kept
security.sh = lambda *cmd, **k: ""  # gitleaks prints nothing on stdout when it finds nothing
assert security.leaks() == []

# the connections to the Internet: private, link-local, Tailscale and macOS's own are not worth a line; the rest is listed with its path
conns = [{"name": "claude", "path": "/usr/local/bin/claude", "ip": "160.79.104.10", "port": "443"},
         {"name": "nc", "path": "/usr/bin/nc", "ip": "8.8.8.8", "port": "4444"},
         {"name": "x", "path": "/tmp/x", "ip": "1.2.3.4", "port": "443"},
         {"name": "rapportd", "path": "/usr/libexec/rapportd", "ip": "1.1.1.1", "port": "443"},  # macOS's own, by path
         {"name": "rapportd", "path": "/usr/libexec/rapportd", "ip": "fe80::1%en1", "port": "49668"},  # link-local
         {"name": "tv", "path": "/opt/homebrew/bin/tv", "ip": "192.168.1.11", "port": "8002"},  # this network
         {"name": "tailscaled", "path": "/usr/local/bin/tailscaled", "ip": "100.64.1.2", "port": "41641"},  # the tailnet
         {"name": "weird", "path": "/x", "ip": "not an address", "port": "1"}]
security.sh = lambda *cmd, **k: json.dumps(conns)
got = security.outbound()
assert [(c["name"], c["port"]) for c in got] == [("claude", 443), ("nc", 4444), ("x", 443)]
assert security.unusual(got) == ["nc vers le port 4444", "x lancé depuis /tmp/x"]  # a usual port from a normal place says nothing
assert security.unusual([{"name": "dl", "path": str(security.Path.home() / "Downloads" / "dl"), "ip": "1.2.3.4", "port": 443}]) == [f"dl lancé depuis {security.Path.home()}/Downloads/dl"]
assert security.unusual([]) == []

# one broken tool leaves the other answers; the result is cached ten minutes and "force" skips the cache
calls = []
security.firewall = lambda: calls.append(1) or False
security.exposed = lambda: [{"name": "Python", "port": 8080}]
security.leaks = lambda: (_ for _ in ()).throw(FileNotFoundError("gitleaks"))
security.agents = lambda: ["com.tvtracker.server"]
security.outbound = lambda: [{"name": "nc", "path": "/usr/bin/nc", "ip": "8.8.8.8", "port": 4444}]
t = [1000.0]; security.now = lambda: t[0]
res = security.check()
assert res["firewall"] is False and res["leaks"] is None and res["agents"] == ["com.tvtracker.server"] and res["unusual"] == ["nc vers le port 4444"]
security.check(); assert len(calls) == 1
t[0] += security.TTL + 1; security.check(); assert len(calls) == 2
security.check(force=True); assert len(calls) == 2  # a forced check right after another is the cached one
t[0] += security.MIN_GAP + 1; security.check(force=True); assert len(calls) == 3

# what is spoken: only what needs attention, and what could not be checked is said
say = security.spoken(res)
assert "pare-feu est désactivé" in say and "Python sur le port 8080" in say and "pas pu vérifier les secrets" in say and "Rien d'anormal" not in say
assert "Sorties inhabituelles : nc vers le port 4444" in say
clean = {"firewall": True, "exposed": [], "leaks": [], "agents": [], "outbound": [], "unusual": []}
assert "pas pu vérifier les connexions sortantes" in security.spoken({**clean, "outbound": None, "unusual": None})
assert security.spoken(clean).startswith("Rien d'anormal")
assert "2 secrets" in security.spoken({**clean, "leaks": [1, 2]})
# the watch: the first pass only records, then only what is new is returned; a failed tool skips the pass
import tempfile
from pathlib import Path
security.STATE = Path(tempfile.mkdtemp()) / "state.json"
base = {"firewall": True, "exposed": [{"name": "Python", "port": 8080}], "leaks": [], "agents": ["a"], "files": ["fichier .zshrc 11111111"],
        "outbound": [{"name": "claude", "path": "/usr/local/bin/claude", "ip": "1.2.3.4", "port": 443}]}
assert security.fresh(base) == [] and security.STATE.stat().st_mode & 0o777 == 0o600
assert security.fresh(base) == []
assert security.fresh({**base, "agents": ["a", "evil"], "exposed": base["exposed"] + [{"name": "nc", "port": 4444}]}) == ["agent evil", "port nc :4444"]
assert security.fresh({**base, "agents": ["a", "evil"], "exposed": base["exposed"] + [{"name": "nc", "port": 4444}]}) == []  # said once
assert security.fresh({**base, "exposed": None}) == [] and security.fresh(base) == []  # a broken osquery is not "everything left, then came back"
assert security.fresh({**base, "firewall": False}) == ["pare-feu désactivé"]
assert security.fresh({**base, "files": ["fichier .zshrc 22222222"]}) == ["fichier .zshrc 22222222"]  # a changed file is a new item

# programs on the Internet: a new one is said once, and one that runs for a minute, stops and runs again is not "new" each time
nc = {"name": "nc", "path": "/usr/bin/nc", "ip": "8.8.8.8", "port": 4444}
security.fresh(base)  # back to the plain state (the last check changed a file's hash)
assert security.fresh({**base, "outbound": base["outbound"] + [nc]}) == ["internet nc", "sortie nc vers le port 4444"]
assert security.fresh(base) == []  # it stopped
assert security.fresh({**base, "outbound": base["outbound"] + [nc]}) == []  # and ran again: already known
assert security.fresh({**base, "outbound": None}) == []  # a failed osquery skips the pass
assert security.fresh({**base, "outbound": base["outbound"] + [{**nc, "port": 5555}]}) == ["sortie nc vers le port 5555"]  # same program, another odd port

# the hashes: a watched file and a plist, the content decides, a missing file is skipped
d = Path(tempfile.mkdtemp()); (d / "LaunchAgents").mkdir()
security.WATCHED = [d / ".zshrc", d / "absent"]; security.AGENTS = d / "LaunchAgents"
(d / ".zshrc").write_text("a"); (d / "LaunchAgents" / "x.plist").write_text("p")
one = security.hashes()
assert len(one) == 2 and one[0].startswith("fichier .zshrc ") and one[1].startswith("fichier x.plist ")
(d / ".zshrc").write_text("b")
assert security.hashes()[0] != one[0] and security.hashes()[1] == one[1]
sent = []
security.notify = sent.append
security.check = lambda force=False: {**base, "agents": ["a", "new1"]}
security.WATCH = 0
alerts = []; security.on_alert = alerts.append
class Stop(Exception): pass
security.time.sleep = lambda s: (_ for _ in ()).throw(Stop())
try: security.watch_loop()
except Stop: pass
assert alerts and "agent new1" in alerts[0] and sent == alerts
print("security ok")
