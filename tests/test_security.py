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

# one broken tool leaves the other answers; the result is cached ten minutes and "force" skips the cache
calls = []
security.firewall = lambda: calls.append(1) or False
security.exposed = lambda: [{"name": "Python", "port": 8080}]
security.leaks = lambda: (_ for _ in ()).throw(FileNotFoundError("gitleaks"))
security.agents = lambda: ["com.tvtracker.server"]
t = [1000.0]; security.now = lambda: t[0]
res = security.check()
assert res["firewall"] is False and res["leaks"] is None and res["agents"] == ["com.tvtracker.server"]
security.check(); assert len(calls) == 1
t[0] += security.TTL + 1; security.check(); assert len(calls) == 2
security.check(force=True); assert len(calls) == 2  # a forced check right after another is the cached one
t[0] += security.MIN_GAP + 1; security.check(force=True); assert len(calls) == 3

# what is spoken: only what needs attention, and what could not be checked is said
say = security.spoken(res)
assert "pare-feu est désactivé" in say and "Python sur le port 8080" in say and "pas pu vérifier les secrets" in say and "Rien d'anormal" not in say
clean = {"firewall": True, "exposed": [], "leaks": [], "agents": []}
assert security.spoken(clean).startswith("Rien d'anormal")
assert "2 secrets" in security.spoken({**clean, "leaks": [1, 2]})
print("security ok")
