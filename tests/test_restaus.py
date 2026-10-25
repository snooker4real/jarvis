import json, tempfile
from pathlib import Path

import restaus

d = Path(tempfile.mkdtemp())
restaus.DIR = d
ps = {i: {"id": i, "slug": s, "nom": n, "commune": "Lyon", "statut": st, "nb_avis": v, "maquette": f"https://x.io/maquettes/{s}/"}
      for i, (s, n, st, v) in enumerate([("irmao-lyon", "IRMAO", "visité", 9), ("le-62-brindas", "Le 62", "prêt", 5),
                                         ("cafe-de-l-ouest", "Café de l'Ouest", "prêt", 50), ("autre", "Autre", "prêt", 70)])}
ps["x"] = {"id": "x", "nom": "Nouveau sans slug", "commune": "Lyon", "statut": "nouveau"}
(d / "prospects.json").write_text(json.dumps({"prospects": ps}))
(d / "tournee-2026-10-24.md").write_text("[m](https://x.io/maquettes/le-62-brindas/)\nhttps://x.io/maquettes/cafe-de-l-ouest/")
s = restaus.summary()
assert [c["slug"] for c in s["tour"]] == ["le-62-brindas", "cafe-de-l-ouest"] and s["day"] == "2026-10-24"
assert [c["nom"] for c in s["followup"]] == ["IRMAO"] and [c["slug"] for c in s["reserve"]] == ["autre"]
assert restaus.find("cafe de l ouest")["slug"] == "cafe-de-l-ouest" and restaus.find("irmao")["nom"] == "IRMAO" and restaus.find("zzz") is None
assert "IRMAO" in restaus.spoken_todo() and "Le 62" in restaus.spoken_tour()
try:
    restaus.set_status("irmao-lyon", "n'importe quoi")
    raise SystemExit("bad status accepted")
except ValueError:
    pass

OK = type("P", (), {"returncode": 0, "stderr": ""})()

# two taps at once: prospection.py never runs twice at the same time
import threading, time
running, worst = [0], [0]
def slow(*a, **k):
    running[0] += 1; worst[0] = max(worst[0], running[0]); time.sleep(0.05); running[0] -= 1
    return OK
restaus.subprocess.run = slow
ts = [threading.Thread(target=restaus.set_status, args=("autre", "visité")) for _ in range(4)]
[t.start() for t in ts]; [t.join() for t in ts]
assert worst[0] == 1

# annuler: the repo's own command does it; a cancelled restaurant stays on the list and is nowhere else
cmds = []
restaus.subprocess.run = lambda cmd, **k: cmds.append(cmd[2:]) or OK
restaus.set_status("autre", "annulé"); restaus.set_status("autre", "visité")
assert cmds == [["annuler", "autre"], ["statut", "autre", "visité"]]
# the repo refuses (a signed restaurant): the dashboard gets its reason, not "exit status 1"
restaus.subprocess.run = lambda cmd, **k: type("P", (), {"returncode": 1, "stderr": "bruit\nun restaurant signé ne s'annule pas\n"})()
try:
    restaus.set_status("autre", "annulé")
    raise SystemExit("a refusal passed")
except RuntimeError as e:
    assert str(e) == "un restaurant signé ne s'annule pas"
ps[3].update(statut="annulé", raison="pas un vrai restaurant", annule_le="2026-10-25")
(d / "prospects.json").write_text(json.dumps({"prospects": ps}))
s = restaus.summary()
assert s["annules"] == [{"nom": "Autre", "commune": "Lyon", "raison": "pas un vrai restaurant", "quand": "2026-10-25"}]
assert "autre" not in [c["slug"] for c in s["reserve"] + s["followup"] + s["tour"]] and s["counts"]["annulé"] == 1
assert "Autre" not in restaus.spoken_todo() and restaus.find("autre") is None  # not found by name either: no site left to update
print("restaus ok")
