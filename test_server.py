import time
import server

assert not any("send" in t for t in server.CLAUDE_TOOLS)  # sending must go through the "valide" job only
assert server.SEND_TOOL.endswith("send_message") and server.SEND_TOOL not in server.CLAUDE_TOOLS

# mail and web never meet in one job: text read from a mail could tell a job that has both to send it out
web, mail = {"WebFetch", "WebSearch"}, lambda t: any(x.startswith((server.GMAIL, server.CAL)) for x in t)
for job in server.PRIVATE_JOBS:  # the mail-reading skills: no web, and no draft to leak into either
    t = server.tools_for(job)
    assert not web & set(t) and not any(x.endswith("create_draft") for x in t) and mail(t)
for text in ["Quels sont mes derniers emails ?", "écris un email à Paul", "mon agenda de demain", "résume ma boîte Gmail", "prépare ma réunion de 14h", "cherche l'actu IA et envoie-la par mail"]:
    t = server.tools_for(text[:60], text)
    assert not web & set(t) and mail(t), text  # a request about mail may read it, but cannot reach the web
assert any(x.endswith("create_draft") for x in server.tools_for("x", "écris un email à Paul"))  # drafting still works
for text in ["cherche l'actu IA", "fais-moi un brief", "écris un poème", "/morning-brief"]:
    t = server.tools_for(text[:60], text)
    assert web <= set(t) and not mail(t), text  # any other request has the web but cannot read mail or agenda
assert server.tools_for("envoi x", "Lis le brouillon Gmail d'id r1 avec get_draft") and web.isdisjoint(server.tools_for("envoi x", "Lis le brouillon Gmail d'id r1"))
# a job can neither rewrite the skills / vault rules nor the Obsidian plugin, and the deny list comes after the allowed tools
cmd = server.work_cmd("x", [server.SEND_TOOL], server.tools_for("email-recap"))
assert "WebFetch" not in cmd and any(x.endswith("get_thread") for x in cmd)
deny = cmd[cmd.index("--disallowedTools") + 1:]
assert deny == server.NO_EDIT and {"Edit(.claude/**)", "Edit(CLAUDE.md)", "Edit(.obsidian/**)"} <= set(deny)
assert server.SEND_TOOL in cmd[:cmd.index("--disallowedTools")] and "WebFetch" not in cmd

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

# --- lights through route(), job pruning, always-on mic confirmation, and the access guard
import http.client
import threading

server.hue.spoken = lambda cmd, text: f"hue {cmd[0]}"
assert server.route("éteins la lumière")["say"] == "hue off"
server.hue.spoken = lambda cmd, text: (_ for _ in ()).throw(OSError("bridge down"))
assert "joindre les lumières" in server.route("éteins la lumière")["say"]  # a dead bridge never becomes a 500

# one running job per name: a double tap must not start (and pay for) a second claude run
import threading as _th
gate, real_run = _th.Event(), server.subprocess.run
server.subprocess.run = lambda *a, **k: gate.wait(5) and type("P", (), {"stdout": "ok", "stderr": "", "returncode": 0})()
server.jobs.clear()
j1 = server.start_job("morning-brief", "/morning-brief"); j2 = server.start_job("morning-brief", "/morning-brief")
assert j1 == j2 and len(server.jobs) == 1  # joins the running one
assert server.start_job("daily-plan", "/daily-plan") != j1  # another name is another job
gate.set()
for _ in range(50):
    if all(j["status"] != "running" for j in server.jobs.values()):
        break
    time.sleep(0.05)
assert server.start_job("morning-brief", "/morning-brief") != j1  # finished: asking again starts a new one
server.subprocess.run = real_run

server.jobs.clear()
for i in range(server.MAX_JOBS + 5):
    server.jobs[f"old{i}"] = {"label": f"old{i}", "status": "done", "started": i}
server.subprocess.run = lambda *a, **k: None  # start_job's thread must not call the real claude
server.work_cmd = lambda *a, **k: ["true"]
server.start_job("x", "x")
assert len(server.jobs) == server.MAX_JOBS  # oldest finished jobs went first
assert "old0" not in server.jobs and f"old{server.MAX_JOBS + 4}" in server.jobs
server.jobs.clear()

started = []
server.start_job = lambda label, prompt, extra=(): started.append(label) or "j1"
server.ask_quick = lambda p: '{"tier":3,"p":0.9,"answer":""}'
r = server.route("fais-moi un résumé du marché", strict=True)
assert not started and "valide" in r["say"]  # speech from the always-on mic only proposes the job
assert server.system("confirm")["job"] == "j1" and started == ["fais-moi un résumé du marché"]
assert "Rien en attente" in server.system("confirm")["say"]  # one "valide", one job
server.route("fais-moi un résumé du marché")
assert len(started) == 2  # typed text is not strict: it runs at once

server.REMOTE_HOST, server.TOKEN = "phone.test", "s3cret"
server.ALLOWED_HOSTS.add("phone.test")
httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
threading.Thread(target=httpd.serve_forever, daemon=True).start()


def call(method, path, host, key=None, body=None, length=None):
    c = http.client.HTTPConnection("127.0.0.1", httpd.server_port)
    h = {"Host": host, **({"X-Jarvis": key} if key else {}), **({"Content-Length": length} if length else {})}
    c.request(method, path, body, h)
    return c.getresponse().status


local = f"127.0.0.1:{server.PORT}"
assert call("GET", "/api/status", "evil.example") == 403  # DNS rebinding
assert call("GET", "/api/status", local) == 200 and call("POST", "/api/silent", local, None, "{}") == 403  # a POST needs the header
assert call("POST", "/api/silent", local, "1", '{"on": false}') == 200
assert call("GET", "/api/status", "phone.test") == 403 and call("GET", "/api/status", "phone.test", "wrong") == 403  # remote: token or nothing
assert call("GET", "/api/status", "phone.test", "s3cret") == 200 and call("GET", "/?token=s3cret", "phone.test") == 200  # the page itself is public
assert call("POST", "/api/silent", local, "1", "x", str(server.MAX_BODY + 1)) == 413 and call("POST", "/api/silent", local, "1", "x", "abc") == 413
httpd.shutdown()
print("server guard ok")
