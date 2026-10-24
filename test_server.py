import server

assert not any("send" in t for t in server.CLAUDE_TOOLS)  # sending must go through the "valide" job only
assert server.SEND_TOOL.endswith("send_message") and server.SEND_TOOL not in server.CLAUDE_TOOLS

server.pending = None
assert server.system("confirm")["say"].startswith("Rien en attente")  # nothing pending: nothing runs
server.pending = {"draft": "r123", "label": "x", "t": 0}  # stale (epoch): expired
assert server.system("confirm")["say"].startswith("Rien en attente") and server.pending is None

j = {"label": "morning-brief", "status": "done", "output": "Voici **le brief** : https://x.fr/a. Deux. Trois."}
assert server.summary(j) == "morning-brief est terminé, monsieur. Voici le brief : Deux. Trois."
assert server.summary({"label": "Fais-moi un truc long", "status": "done", "output": "Ok."}) == "C'est terminé, monsieur. Ok."
assert "échoué" in server.summary({"label": "x", "status": "error", "output": ""})

server.history.clear()
server.history.append(("salut", "bonjour"))
assert "Demande : salut | Réponse : bonjour" in server.context()
assert server.handle_text("fin de session")["ui"] == "end" and not server.history
assert server.handle_text("efface l'écran")["ui"] == "clear"
st = server.status()
assert set(st) == {"engine", "vault", "skills", "notes", "running", "jobs", "silent", "system"} and set(st["notes"]) == {"raw", "wiki", "outputs"} and set(st["system"]) >= {"cpu", "ram", "disk", "net_down", "net_up"}
print("server ok")
