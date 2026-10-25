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

# two taps at once: prospection.py never runs twice at the same time
import threading, time
running, worst = [0], [0]
def slow(*a, **k):
    running[0] += 1; worst[0] = max(worst[0], running[0]); time.sleep(0.05); running[0] -= 1
restaus.subprocess.run = slow
ts = [threading.Thread(target=restaus.set_status, args=("autre", "visité")) for _ in range(4)]
[t.start() for t in ts]; [t.join() for t in ts]
assert worst[0] == 1
print("restaus ok")
