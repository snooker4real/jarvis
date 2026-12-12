"""Jarvis backend: one local API for the web dashboard and the Obsidian plugin."""
import base64
import hmac
import json
import os
import random
import re
import secrets
import subprocess
import threading
import time
import uuid
from collections import deque
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import brain
import github
import journal
import links
import home
import hue
import icloud
import network
import security
import sniff
import providers
import quick
import restaus
import router
import sysinfo
import voices

ROOT = Path(__file__).parent.parent  # src/ sits one level under the project root
VAULT = Path(os.environ.get("JARVIS_VAULT", Path.home() / "Documents" / "Jarvis Vault"))
ENGINE = os.environ.get("JARVIS_ENGINE", "claude")  # claude | codex | openai (any OpenAI-compatible endpoint: Ollama, MLX, OpenRouter, Omniroute… see providers.py)
PORT = int(os.environ.get("JARVIS_PORT", "8765"))
ALLOWED_HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
REMOTE_HOST = os.environ.get("JARVIS_HOST")  # e.g. the Tailscale name when exposed with `tailscale serve`
REMOTE_PORT = int(os.environ.get("JARVIS_REMOTE_PORT", "8766"))  # `tailscale serve` points here: this port always asks for the token, whatever the Host header says
MAX_BODY = 20 * 1024 * 1024  # a long voice clip is a few MB
MAX_JOBS = 50
TOKEN_FILE = Path(os.environ.get("JARVIS_TOKEN_FILE", Path.home() / ".jarvis-token"))


def load_token():
    """Secret for requests that come in through the remote name (phone, tailnet). Local requests do not need it."""
    if not TOKEN_FILE.exists() or not TOKEN_FILE.read_text().strip():  # an empty file (a crash between create and write) would let a request with no token in
        TOKEN_FILE.touch(mode=0o600)
        TOKEN_FILE.write_text(secrets.token_hex(24))
    return TOKEN_FILE.read_text().strip()


TOKEN = load_token()
GMAIL, CAL = "mcp__claude_ai_Gmail__", "mcp__claude_ai_Google_Calendar__"
CLAUDE_TOOLS = (  # no Bash and no send tool on purpose: sending needs the "valide" confirmation job
    ["Read", "Write", "Edit", "Glob", "Grep", "WebSearch", "WebFetch"]
    + [GMAIL + t for t in ("search_threads", "get_thread", "get_message", "get_draft", "list_drafts", "create_draft")]
    + [CAL + t for t in ("list_events", "search_events", "get_event", "list_calendars", "suggest_time")]
)
PRIVATE_JOBS = {"email-recap", "daily-plan"}  # they always read mail bodies and events (untrusted text)
MAIL_WORDS = re.compile(r"mails?|brouillon|gmail|agenda|calendrier|rendez-vous|r[ée]union", re.I)
WEB_TOOLS = {"WebSearch", "WebFetch"}
NO_EDIT = ["Edit(.claude/**)", "Edit(CLAUDE.md)", "Edit(.obsidian/**)"]  # a job must not rewrite the skills, the vault rules or the Obsidian plugin (it holds the phone token); an Edit rule also covers Write
NO_READ = ["Read(~/.*)", "Read(~/.*/**)", "Read(.obsidian/**)"]  # a job with the web must not read the Mac's secrets (gh, Azure, ssh, ~/.jarvis-*) nor the phone token copied into the plugin: a hostile page could send them out with WebFetch
SEND_TOOL = GMAIL + "send_message"
REPEATABLE = {"linkedin-post", "ingest"}  # a new request means a new topic or a new source: never answer with today's old note
ICLOUD_SKILLS = {"email-recap": ("mail",), "daily-plan": ("agenda",)}  # source each skill refreshes right before it runs

jobs = {}
jobs_lock = threading.Lock()  # start_job checks then adds: two devices at once must not both start the same job
history = deque(maxlen=6)  # last (request, reply) pairs: gives Jarvis the thread of the conversation
voice_job = None  # a free-form task heard by the always-on mic, waiting for "valide" (60 s)
power = {"cmd": None, "t": 0.0}  # reboot/shutdown waiting for "valide" (60 s)
pending = None  # an email draft waiting for the user to say "valide"
agenda_down = 0.0  # when EventKit last failed
silent = False  # meeting mode: text only, shared by every device
_voice = None


def tools_for(label, request=""):
    """Never mail and web together: text read from a mail could tell a job that has both to send it out.
    A request that touches mail or agenda gets no web (and a mail-reading skill no draft either); any other request gets no mail or agenda."""
    if label in PRIVATE_JOBS:
        return [t for t in CLAUDE_TOOLS if t not in WEB_TOOLS and t != GMAIL + "create_draft"]
    if MAIL_WORDS.search(request):
        return [t for t in CLAUDE_TOOLS if t not in WEB_TOOLS]
    return [t for t in CLAUDE_TOOLS if not t.startswith((GMAIL, CAL))]


def clean():  # the "Nettoyer" button: the same script the 95 % service runs
    p = subprocess.run([str(ROOT / "scripts" / "clean-mac.sh")], capture_output=True, text=True, timeout=600)
    return {"out": p.stdout.strip(), "ok": p.returncode == 0}


def clean_say(r):
    m = re.search(r"libéré : (-?\d+) Mo, disque à (\d+) %", r["out"])
    return f"J'ai libéré {max(int(m[1]), 0)} mégaoctets, monsieur. Le disque est à {m[2]} pour cent." if r["ok"] and m else "Le nettoyage a échoué, monsieur."


def work_cmd(prompt, extra=(), tools=CLAUDE_TOOLS):
    if ENGINE == "codex":  # shortcut: codex has no per-path deny list, only its workspace sandbox; the protections above are claude-only
        return ["codex", "exec", "--sandbox", "workspace-write", prompt]
    return ["claude", "-p", prompt, "--permission-mode", "acceptEdits", "--allowedTools", *tools, *extra, "--disallowedTools", *NO_EDIT, *NO_READ]


def context():
    if not history:
        return ""
    return "Contexte récent :\n" + "\n".join(f"- Demande : {q} | Réponse : {a}" for q, a in history) + "\n\n"


quick_worker = quick.Quick(VAULT)


def ask_quick(prompt):
    if ENGINE == "openai":
        return providers.ask(prompt if isinstance(prompt, str) else prompt[-1]["text"])
    if ENGINE == "codex":
        return subprocess.run(["codex", "exec", prompt], cwd=VAULT, capture_output=True, text=True, timeout=120).stdout
    return quick_worker.ask(prompt)


LETTER = ("Une seule lettre ou un seul chiffre est tracé en blanc sur cette image, écrit au doigt devant une caméra. "
          "Réponds uniquement par ce caractère, en majuscule, ou par ? s'il est illisible.")


READ = ("Cette photo vient d'une caméra. Recopie exactement les lettres, mots ou chiffres écrits qu'on y présente, "
        "sur une seule ligne, sans commentaire ni guillemets. S'il n'y a rien de lisible, réponds uniquement ?")


def ask_image(img, media_type, prompt):
    """One question about one picture, to the warm Haiku process."""
    if ENGINE == "openai":  # needs a vision-capable model (llava, qwen2-vl…)
        return providers.ask_image(img, media_type, prompt)
    if ENGINE == "codex":  # shortcut: `codex exec` takes text only; a picture needs the Haiku process
        return ""
    return ask_quick([{"type": "image", "source": {"type": "base64", "media_type": media_type, "data": base64.b64encode(img).decode()}},
                      {"type": "text", "text": prompt}]).strip()


def image_type(img):
    return "image/png" if img.startswith(b"\x89PNG") else "image/jpeg" if img.startswith(b"\xff\xd8\xff") else None


def read_letter(png):
    """The character a finger wrote in the air (the dashboard sends the drawn path as a PNG), or "?"."""
    answer = ask_image(png, "image/png", LETTER)
    return answer.upper() if len(answer) == 1 and answer.isalnum() else "?"


def read_text(img, media_type):
    """The letters, words or digits shown to the camera, or "" when nothing is readable."""
    answer = " ".join(ask_image(img, media_type, READ).split())[:200]  # one line, whatever Haiku adds
    return "" if answer in ("", "?") else answer


def skill_prompt(skill, request=""):
    if ENGINE == "codex":
        return f"Suis les instructions de .claude/skills/{skill}/SKILL.md. Demande : {request}".strip()
    return f"/{skill} {request}".strip()


# Closing line of a drafting job. Id and recipient are validated (a strict address, no free text) because they end up in the later "send" prompt.
DRAFT = re.compile(r"BROUILLON_PRET:\s*([A-Za-z0-9_-]{1,64})\s*\|\s*([\w.+'-]+@[\w-]+(?:\.[\w-]+)+)\s*\|[ \t]*([^\n]{0,120})")


def draft_info(out):
    """(draft id, recipient, subject) from a job's output, or None: Jarvis says who gets the mail before "valide" can send it."""
    m = DRAFT.search(out or "")
    return m.groups() if m else None


def start_job(label, prompt, extra=()):
    global pending
    with jobs_lock:
        for j in jobs.values():
            if j["label"] == label and j["status"] == "running":
                return j["id"]  # a double tap or a repeated request joins the job already running instead of paying for a second one
        job_id = uuid.uuid4().hex[:8]
        jobs[job_id] = {"id": job_id, "label": label, "status": "running", "output": "", "started": time.time(), "announced": False}
        for k in sorted((k for k, j in jobs.items() if j["status"] != "running"), key=lambda k: jobs[k]["started"])[:max(0, len(jobs) - MAX_JOBS)]:
            del jobs[k]  # keep memory flat: only the newest MAX_JOBS stay
    journal.save_job(jobs[job_id])  # saved as running: a restart before the end leaves a trace instead of nothing

    def run():
        global pending
        try:
            if label in ICLOUD_SKILLS:
                icloud.collect(VAULT, ICLOUD_SKILLS[label])
            if ENGINE == "openai":  # no tool use: the skill text is injected, the model answers in chat only
                skill_file = VAULT / ".claude" / "skills" / label / "SKILL.md"
                instructions = skill_file.read_text() if skill_file.exists() else ""
                out = providers.ask((instructions + "\n\n" + prompt).strip())[-4000:]
                jobs[job_id].update(status="done", output=out)
            else:
                p = subprocess.run(work_cmd(prompt, extra, tools_for(label, prompt)), cwd=VAULT, capture_output=True, text=True, timeout=1800)
                out = (p.stdout or p.stderr)[-4000:]
                jobs[job_id].update(status="done" if p.returncode == 0 else "error", output=out)
            if d := draft_info(out):
                pending = {"draft": d[0], "to": d[1], "subject": d[2], "label": label, "t": time.time()}
        except Exception as e:  # timeout or missing CLI: surface it in the jobs panel
            jobs[job_id].update(status="error", output=str(e))
        journal.save_job(jobs[job_id])

    threading.Thread(target=run, daemon=True).start()
    return job_id


def list_skills():
    out = []
    for f in sorted((VAULT / ".claude" / "skills").glob("*/SKILL.md")):
        desc = next((l.split(":", 1)[1].strip() for l in f.read_text().splitlines() if l.startswith("description:")), "")
        out.append({"name": f.parent.name, "description": desc})
    return out


def list_outputs(limit=20):
    files = sorted((VAULT / "outputs").glob("*.md"), key=lambda f: f.stat().st_mtime, reverse=True)[:limit]
    return [{"name": f.stem, "path": str(f.relative_to(VAULT)), "content": f.read_text()} for f in files]


def status():
    notes = {d: sum(1 for _ in (VAULT / d).rglob("*.md")) for d in ("raw", "wiki", "outputs")}
    return {"engine": ENGINE, "vault": VAULT.name, "skills": len(list_skills()), "notes": notes,
            "running": sum(j["status"] == "running" for j in list(jobs.values())), "jobs": len(jobs), "silent": silent, "system": dict(sysinfo.latest)}


APP_DIRS = [Path("/Applications"), Path.home() / "Applications", Path("/System/Applications"),
            *map(Path, filter(None, os.environ.get("JARVIS_APP_DIRS", "").split(":")))]  # extra folders, e.g. an apps disk
SITES = {  # web services that have no desktop app; extend as needed
    "instagram": "https://www.instagram.com", "linkedin": "https://www.linkedin.com",
    "youtube": "https://www.youtube.com", "discord": "https://discord.com/app", "emails": "https://mail.google.com", "mails": "https://mail.google.com",
    "gmail": "https://mail.google.com", "mail": "https://mail.google.com", "calendrier": "https://calendar.google.com",
}


def open_thing(name):
    """Open an installed app (exact name match) or a known site. No shell: name never reaches a command line."""
    apps = [a for d in APP_DIRS for a in [*d.glob("*.app"), *d.glob("*/*.app")]]  # one folder deep: "DaVinci Resolve/DaVinci Resolve.app"
    words = set(name.split())
    exact = [a for a in apps if a.stem.lower() == name]
    loose = sorted((a for a in apps if words <= set(a.stem.lower().split()) and "uninstall" not in a.stem.lower()), key=lambda a: len(a.stem))
    if app := (exact or loose or [None])[0]:  # "resolve" or "davinci" finds DaVinci Resolve
        subprocess.run(["open", "-a", str(app)])
        return True
    if name in SITES:
        subprocess.run(["open", SITES[name]])
        return True
    return False


def butler(plain, ironic, pique):
    """JARVIS's dry wit: 90% courteous, 8% discreet irony, 2% a well-placed barb."""
    return random.choices([plain, random.choice(ironic), random.choice(pique)], weights=[90, 8, 2])[0]


def summary(job):
    """What Jarvis says when a job ends: the first two sentences of its final message, cleaned for speech."""
    if job["status"] == "error":
        return f"La tâche {job['label']} a échoué, monsieur."
    if d := draft_info(job["output"]):
        return f"Le brouillon pour {d[1]}, objet {d[2] or 'sans objet'}, est prêt, monsieur. Dites « valide » pour l'envoyer."
    if "BROUILLON_PRET" in job["output"]:  # no readable recipient: nothing is armed, so nobody can say "valide" to it
        return "Un brouillon est prêt, mais je ne peux pas lire son destinataire, monsieur. Ouvrez Gmail pour l'envoyer."
    text = re.sub(r"\s+", " ", re.sub(r"https?://\S+|[`*_#>|]", "", job["output"])).strip()
    done = f"{job['label']} est terminé" if job["label"] in {k["name"] for k in list_skills()} else "C'est terminé"  # free requests have no short name
    return f"{done}, monsieur. " + " ".join(re.split(r"(?<=[.!?])\s+", text)[:2])[:300]


def latest_html():
    files = sorted((VAULT / "outputs").glob("*.html"), key=lambda f: f.stat().st_mtime, reverse=True)
    return files[0] if files else None


def agenda_say(offset):
    global agenda_down
    if time.time() - agenda_down < 300:  # EventKit failed a moment ago (no calendar permission): do not wait 30 s again
        return None
    day = "aujourd'hui" if offset == 0 else "demain"
    try:
        ev = icloud.day_events(offset)
    except Exception:  # EventKit unavailable: the skill does the slow way
        agenda_down = time.time()
        return None
    if not ev:
        return {"tier": 1, "say": f"Vous n'avez rien de prévu {day}, monsieur."}
    items = ", ".join(t if when == "toute la journée" else f"{t} à {when}" for t, when in ev[:6])
    n = len(ev)
    return {"tier": 1, "say": f"{day.capitalize()}, vous avez {n} événement{'s' if n > 1 else ''} : {items}."}


def system(cmd):
    global pending, silent, voice_job
    if cmd == "silent":
        silent = True
        return {"tier": 1, "say": "Mode silencieux activé, monsieur. Je n'écrirai plus qu'à l'écran.", "ui": "silent"}
    if cmd == "voice":
        silent = False
        return {"tier": 1, "say": "La voix est de retour, monsieur.", "ui": "voice"}
    if cmd == "time":
        return {"tier": 1, "say": time.strftime("Il est %H heures %M, monsieur.")}
    if cmd == "date":
        d = date.today()
        return {"tier": 1, "say": f"Nous sommes {icloud.DAYS[d.weekday()]} {d.day} {icloud.MONTHS[d.month - 1]}, monsieur."}
    if cmd == "sleep":
        threading.Timer(4, subprocess.run, [["pmset", "sleepnow"]]).start()  # after the answer has been sent
        return {"tier": 1, "say": "Je mets le Mac en veille, monsieur. À tout à l'heure."}
    if cmd in ("reboot", "shutdown"):
        power["cmd"], power["t"] = cmd, time.time()
        return {"tier": 1, "say": f"{'Redémarrer' if cmd == 'reboot' else 'Éteindre'} le Mac mini, monsieur ? Dites « valide » pour confirmer."}
    if cmd == "confirm" and power["cmd"] and time.time() - power["t"] < 60:
        what, power["cmd"] = power["cmd"], None
        journal.action("power", what)
        threading.Timer(4, subprocess.run, [["osascript", "-e", f'tell application "System Events" to {"restart" if what == "reboot" else "shut down"}']]).start()
        return {"tier": 1, "say": "Entendu, monsieur. Redémarrage dans quelques secondes." if what == "reboot" else "Entendu, monsieur. Extinction dans quelques secondes. Bonne soirée."}
    if cmd == "confirm" and voice_job and time.time() - voice_job["t"] < 60:
        task, voice_job = voice_job, None
        return {"tier": 3, "say": "Entendu, monsieur. C'est lancé.", "job": start_job(task["label"], task["prompt"])}
    if cmd == "end":
        return {"tier": 1, "say": "À bientôt, monsieur.", "ui": "end"}
    if cmd == "clear":
        with jobs_lock:
            for k in [k for k, j in jobs.items() if j["status"] != "running"]:
                del jobs[k]
        journal.hide_jobs()  # the panel is emptied, the history keeps them
        return {"tier": 1, "say": "Tout est effacé, monsieur.", "ui": "clear"}
    if cmd == "html":
        f = latest_html()
        if not f:
            return {"tier": 1, "say": "Je ne trouve aucun fichier HTML dans outputs, monsieur."}
        subprocess.run(["open", "-a", "Google Chrome", str(f)])
        return {"tier": 1, "say": f"{f.stem} est ouvert dans Chrome, monsieur."}
    # confirm: the only way an email leaves; a fresh pending draft and a dedicated job that alone may send
    if not pending or time.time() - pending["t"] > 600:
        pending = None
        return {"tier": 1, "say": "Rien en attente de validation, monsieur."}
    journal.action("mail", f"{pending['to']} | {pending['subject']}")
    job = start_job("envoi " + pending["draft"],  # the draft id, not the skill name: two sends must never merge into one running job
                    f"Lis le brouillon Gmail d'id {pending['draft']} avec get_draft. S'il n'est pas adressé exactement à {pending['to']} (et à personne d'autre), "
                    "n'envoie rien et dis pourquoi. Sinon envoie-le tel quel avec send_message, puis termine par une phrase de confirmation.", extra=[SEND_TOOL])
    to, pending = pending["to"], None
    return {"tier": 1, "say": f"Entendu, monsieur. J'envoie à {to}.", "job": job}


def handle_text(text, strict=False):
    res = route(text, strict)
    if res.get("ui") == "end":
        history.clear()
    else:
        history.append((text[:200], res.get("say", "")[:200]))
    journal.message(text, res.get("say", ""), res.get("tier"))
    return res


def network_say(nc):
    try:
        res = network.scan(force=nc[0] == "scan")
        if res.get("error"):
            raise OSError(res["error"])
        if nc[0] == "ip":
            return network.spoken_ip(res, nc[1])
        return ("Scan terminé. " if nc[0] == "scan" else "") + network.spoken(res)
    except Exception:  # no route, a tool missing
        return "Je n'arrive pas à lire le réseau, monsieur."


def prospect_say(pc):
    try:
        if pc[0] == "tour":
            return {"tier": 1, "say": restaus.spoken_tour()}
        if pc[0] == "todo":
            return {"tier": 1, "say": restaus.spoken_todo()}
        p = restaus.find(pc[1])
        if not p:
            return {"tier": 1, "say": f"Je ne trouve pas un restaurant unique nommé {pc[1]}, monsieur."}
        restaus.set_status(p["slug"], pc[2])
        return {"tier": 1, "say": f"{p['nom']} est noté comme {pc[2]}, monsieur."}
    except Exception:  # repo missing, git sync failed
        return {"tier": 1, "say": "Je n'arrive pas à lire ou mettre à jour la prospection, monsieur."}


def route(text, strict=False):
    """strict: the text comes from the always-on mic. Speech can be misheard, so a free-form job waits for "valide"."""
    global voice_job
    cmd = router.system_command(text)
    if cmd:
        return system(cmd)
    if router.clean_cmd(text):
        return {"tier": 1, "say": clean_say(clean())}
    if router.security_cmd(text):
        return {"tier": 1, "say": security.spoken(security.check(force="maintenant" in text.lower()))}
    if nc := router.network_cmd(text):
        return {"tier": 1, "say": network_say(nc)}
    if mc := router.media_cmd(text):  # before the lights: "lance le raccourci Mode lecture" is a shortcut, not a lamp scene
        try:
            return {"tier": 1, "say": home.do(*mc)}
        except Exception:  # device asleep or unreachable, shortcut failed
            return {"tier": 1, "say": "Je n'arrive pas à joindre cet appareil, monsieur."}
    if lc := router.light_cmd(text):
        try:
            return {"tier": 1, "say": hue.spoken(lc, text)}
        except Exception:  # bridge unreachable or not paired
            return {"tier": 1, "say": "Je n'arrive pas à joindre les lumières, monsieur."}
    target = router.open_target(text)
    target = router.ALIASES.get(target, target)
    if target and open_thing(target):
        say = butler(f"{target.capitalize()} est ouvert, monsieur.",
                     [f"{target.capitalize()} est ouvert, monsieur. Votre configuration est en place."],
                     [f"{target.capitalize()} est ouvert. Je précise, au cas où vous douteriez de l'écran."])
        return {"tier": 1, "say": say}
    if target:  # never hand "open X" to an LLM job: jobs have no shell, so it could only fail with a confusing "approval" message
        return {"tier": 1, "say": f"Je ne trouve pas {target} sur ce Mac, monsieur."}
    if pc := router.prospect_cmd(text):
        return prospect_say(pc)
    gdays = router.github_days(text)
    if gdays:
        try:
            return {"tier": 1, "say": github.spoken(gdays)}
        except Exception:  # gh missing, logged out or offline
            return {"tier": 1, "say": "Je n'arrive pas à joindre GitHub, monsieur."}
    day = router.agenda_day(text)
    if day is not None and (res := agenda_say(day)):
        return res
    skill = router.rule_match(text)
    if skill:
        today = VAULT / "outputs" / f"{date.today()}-{skill}.md"
        if today.exists() and skill not in REPEATABLE:
            say = butler(f"Voici {skill}, monsieur.",
                         ["Le voici, monsieur, exactement là où il était hier."],
                         ["Voici, monsieur. Vous aviez déjà demandé ceci ce matin, mais je ne juge pas."])
            return {"tier": 1, "skill": skill, "say": say, "open": str(today.relative_to(VAULT))}
        say = butler(f"Je lance {skill}, monsieur.",
                     ["Immédiatement, monsieur, dans la mesure où l'ordinateur y consent."],
                     ["Avec plaisir, monsieur. Je n'avais de toute façon rien d'autre de prévu."])
        return {"tier": 1, "skill": skill, "say": say, "job": start_job(skill, skill_prompt(skill, text))}
    r = router.classify(context() + "Demande actuelle : " + text, ask_quick)
    if r["tier"] == 2:
        return {"tier": 2, "p": r["p"], "say": r["answer"]}
    if strict:
        voice_job = {"label": text[:60], "prompt": context() + text, "t": time.time()}
        return {"tier": 3, "p": r["p"], "say": f"J'ai compris : « {text[:120]} ». Dites « valide » pour que je lance cette tâche."}
    say = butler("C'est lancé, monsieur. Je vous préviens dès que c'est prêt.",
                 ["C'est lancé, monsieur. Je me permets de supposer que c'était pour hier."],
                 ["C'est lancé. Je vous déconseille de fixer l'écran : cela ne l'accélère pas."])
    return {"tier": 3, "p": r["p"], "say": say, "job": start_job(text[:60], context() + text)}


def speak(text):
    """WAV bytes in the chosen voice (Kokoro: about a quarter of the speech's length; a macOS voice: 0.6 to 1.5 s for a short sentence)."""
    who = voices.current()
    return voices.say_wav(text, who[4:]) if who.startswith("say:") else voice().speak(text)


def voice():
    global _voice
    if _voice is None:
        import voice as v  # heavy: loads Whisper and Kokoro
        _voice = v
    return _voice


STATIC = {"/": ("index.html", "text/html; charset=utf-8"), "/tailwind.css": ("tailwind.css", "text/css"), "/logo.svg": ("logo.svg", "image/svg+xml")}
ASSETS = [(re.compile(r"/orbs/([a-z0-9-]+\.gif)"), "orbs", "image/gif", 86400),  # animated backgrounds, kept out of git (not mine to publish)
          (re.compile(r"/fonts/([A-Za-z-]+\.ttf)"), "fonts", "font/ttf", 604800),  # Jura and JetBrains Mono, both OFL, self-hosted so the HUD never waits on a CDN
          # the camera panel's hand tracker (downloaded and checked by setup.sh, kept out of git): a script imported from a CDN would run with the phone token in reach
          (re.compile(r"/mediapipe/(vision_bundle\.mjs|wasm/vision_wasm_internal\.js)"), "mediapipe", "text/javascript", 604800),
          (re.compile(r"/mediapipe/(wasm/vision_wasm_internal\.wasm)"), "mediapipe", "application/wasm", 604800),
          (re.compile(r"/mediapipe/(gesture_recognizer\.task)"), "mediapipe", "application/octet-stream", 604800)]


class Handler(BaseHTTPRequestHandler):
    remote = False  # True on the port `tailscale serve` points to
    timeout = 60  # a client that opens a connection and says nothing must not keep a thread forever

    def send_json(self, data, code=200):
        body = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_bytes(self, body, ctype, max_age=None):
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        if max_age:
            self.send_header("Cache-Control", f"max-age={max_age}")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_request(self, code="-", size="-"):
        path = urlparse(self.path).path  # never the query string: the phone URL carries the token there
        if (self.command == "GET" and path.startswith(("/api/", "/fonts/", "/orbs/"))) or path in ("/tailwind.css", "/logo.svg"):
            return  # dashboard polling and static files: thousands of lines a day and nothing to learn
        self.log_message('"%s %s" %s', self.command, path, code)

    def guard(self):
        # Local port: blocks DNS rebinding (Host) and cross-site POSTs (a custom header forces a CORS preflight we never answer).
        # Remote port (what the phone reaches): the way in is the port, not the Host header, which the caller writes. Every API call needs
        # the secret token; the page itself, its stylesheet, fonts and decorative images are public and harmless.
        host = self.headers.get("Host")
        key = self.headers.get("X-Jarvis") or ""
        path = urlparse(self.path).path
        if not self.remote:
            return host in ALLOWED_HOSTS and (self.command == "GET" or bool(key))
        if host != REMOTE_HOST:
            return False
        if path in STATIC or path.startswith(("/orbs/", "/fonts/", "/mediapipe/")):  # a module import cannot carry the token header
            return self.command == "GET" or bool(key)
        return hmac.compare_digest(key.encode(), TOKEN.encode())  # bytes: str with a non-ASCII character would raise

    def do_GET(self):
        if not self.guard():
            return self.send_json({"error": "forbidden"}, 403)
        try:
            self.get()
        except Exception as e:  # an iCloud file not downloaded, a bridge that does not answer: an error answer, not a dropped connection
            self.send_json({"error": str(e)}, 500)

    def get(self):
        path = urlparse(self.path).path
        if path in STATIC:
            name, ctype = STATIC[path]
            return self.send_bytes((ROOT / "web" / name).read_bytes(), ctype)
        for rx, folder, ctype, age in ASSETS:
            m = rx.fullmatch(path)
            if m and (f := ROOT / "web" / folder / m[1]).is_file():
                return self.send_bytes(f.read_bytes(), ctype, age)
        if m := re.fullmatch(r"/api/jobs/(\w+)", path):  # the report of one job: the list leaves the text out, it is polled every 3 s
            job = jobs.get(m[1])
            return self.send_json({"output": job["output"]} if job else {"error": "no such job"}, 200 if job else 404)
        if path == "/api/voices":
            return self.send_json({"voices": voices.listing(), "current": voices.current()})
        if path == "/api/links":
            return self.send_json(links.listing())
        if m := re.fullmatch(r"/api/logs/([\w-]+)(?:/(\d+))?", path):  # the end of a Jarvis log or of a linked Azure service
            text = links.logs(m[1], m[2] or 200)
            return self.send_json({"text": text} if text is not None else {"error": "no such log"}, 200 if text is not None else 404)
        if m := re.fullmatch(r"/api/history(?:/(\w+)(?:/(\d+))?)?", path):  # a month of jobs, messages, actions, scans and vitals
            if not m[1]:
                return self.send_json(journal.summary())
            if m[1] not in journal.TABLES:
                return self.send_json({"error": "not found"}, 404)
            return self.send_json(journal.recent(m[1], m[2] or 100))
        routes = {"/api/status": status, "/api/skills": list_skills, "/api/outputs": list_outputs,
                  "/api/lights": hue.status, "/api/network": network.scan, "/api/security": lambda: {**security.check(), "capture": sniff.status()}, "/api/brain": lambda: brain.graph(VAULT), "/api/home": home.status, "/api/prospects": lambda: restaus.summary() if restaus.DIR.exists() else {"error": "no repo"},
                  "/api/jobs": lambda: [{k: v for k, v in j.items() if k != "output"} for j in sorted(list(jobs.values()), key=lambda j: -j["started"])]}
        if path in routes:
            return self.send_json(routes[path]())
        self.send_json({"error": "not found"}, 404)

    def do_POST(self):
        if not self.guard():
            return self.send_json({"error": "forbidden"}, 403)
        try:
            size = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            size = -1
        if not 0 <= size <= MAX_BODY:
            return self.send_json({"error": "bad body size"}, 413)
        body = self.rfile.read(size)
        try:
            if urlparse(self.path).path == "/api/voice":  # not startswith: /api/voices is the voice picker
                return self.post_voice(body)
            data = json.loads(body or b"{}")
            route = self.POST_ROUTES.get(self.path)
            return getattr(self, route)(data) if route else self.send_json({"error": "not found"}, 404)
        except Exception as e:
            self.send_json({"error": str(e)}, 500)

    def post_voice(self, body):
        text = voice().transcribe(body)
        if not text:
            return self.send_json({"text": "", "say": "Je n'ai rien entendu."})
        # hands-free: ignore speech unless it starts with the wake word or the conversation is still open (awake)
        q = parse_qs(urlparse(self.path).query)
        woke, request = router.strip_wake(text)
        # strict (the always-on mic) always needs the name in the words: its detector also fires on TV and conversation
        if (q.get("wake") == ["1"] or q.get("strict") == ["1"]) and not woke and q.get("awake") != ["1"]:
            return self.send_json({"ignored": True, "text": text})
        if not request:
            if q.get("strict") == ["1"]:  # the always-on mic cannot answer a "yes?" and nobody listens to the next words
                return self.send_json({"ignored": True, "text": text})
            return self.send_json({"text": text, "say": "Oui, monsieur ?", "listening": True})
        return self.send_json({"text": text, **handle_text(request, q.get("strict") == ["1"])})

    def post_tts(self, data):  # the text goes out first, the voice follows: the answer shows without waiting for the synthesis
        say = data.get("text", "")[:400]
        return self.send_json({"audio": base64.b64encode(speak(say)).decode()} if say and not silent else {})

    def post_voices(self, data):  # the voice picker: only a name from the list
        try:
            voices.choose(data.get("voice"))
        except ValueError:
            return self.send_json({"error": "unknown voice"}, 400)
        return self.send_json({"voices": voices.listing(), "current": voices.current()})

    def post_silent(self, data):
        global silent
        silent = bool(data.get("on"))
        return self.send_json({"silent": silent})

    def post_run(self, data):
        skill = data.get("skill")
        if skill and skill not in {s["name"] for s in list_skills()}:
            return self.send_json({"error": "unknown skill"}, 400)
        prompt = skill_prompt(skill) if skill else data.get("prompt", "").strip()
        if not prompt:
            return self.send_json({"error": "skill or prompt required"}, 400)
        return self.send_json({"job": start_job(skill or prompt[:60], prompt)})

    def post_letter(self, data):  # writing in the air: one letter drawn by the fingertip
        try:
            png = base64.b64decode(data.get("png") or "", validate=True)
        except (ValueError, TypeError):
            png = b""
        if not png.startswith(b"\x89PNG"):
            return self.send_json({"error": "png required"}, 400)
        return self.send_json({"letter": read_letter(png)})

    def post_read(self, data):  # a word, letters or digits shown to the camera: a photo of the picture
        try:
            img = base64.b64decode(data.get("image") or "", validate=True)
        except (ValueError, TypeError):
            img = b""
        if not image_type(img):
            return self.send_json({"error": "png or jpeg required"}, 400)
        return self.send_json({"text": read_text(img, image_type(img))})

    def post_security(self, data):  # the "Vérifier maintenant" button
        return self.send_json({**security.check(force=True), "capture": sniff.status()})

    def post_clean(self, data):
        return self.send_json(clean())

    def post_network(self, data):  # the "Scanner" button
        return self.send_json(network.scan(force=True))

    def post_home(self, data):
        dev, action, arg = data.get("device"), data.get("action"), data.get("arg")
        if dev not in ("tv", "atv", "homepod", "shortcut") or (dev == "shortcut" and arg not in home.cfg().get("shortcuts", [])):
            return self.send_json({"error": "bad home request"}, 400)  # shortcuts: only the ones listed in the settings file
        try:
            journal.action("home", f"{dev} {action} {arg if arg is not None else ''}".strip())
            return self.send_json({"say": home.do(dev, action, arg)})
        except (KeyError, TypeError, ValueError):
            return self.send_json({"error": "bad home request"}, 400)

    def post_light(self, data):
        try:
            journal.action("light", f"room {data.get('room')} on={data.get('on')} level={data.get('level')} scene={data.get('scene')}")
            hue.apply(data.get("room"), data.get("on"), data.get("level"), data.get("scene"))
        except (ValueError, KeyError, TypeError):
            return self.send_json({"error": "bad light request"}, 400)
        return self.send_json(hue.status())

    def post_prospect(self, data):
        try:
            restaus.set_status(data.get("slug"), data.get("statut"))
        except ValueError:
            return self.send_json({"error": "unknown prospect or status"}, 400)
        journal.action("prospect", f"{data.get('slug')} -> {data.get('statut')}")
        return self.send_json(restaus.summary())

    def post_say(self, data):
        job = jobs.get(data.get("job"))
        if not job or job["status"] == "running":
            return self.send_json({"error": "no finished job"}, 400)
        if job["announced"]:
            return self.send_json({"already": True})
        job["announced"] = True  # before speaking: two devices polling must not both announce
        say = summary(job)
        try:
            audio = {} if silent else {"audio": base64.b64encode(speak(say)).decode()}
        except Exception:
            job["announced"] = False  # the voice failed: let the next poll try again instead of losing the announcement
            raise
        return self.send_json({"say": say, **audio})

    def post_ask(self, data):
        text = data.get("text", "").strip()
        return self.send_json(handle_text(text) if text else {"error": "text required"}, 200 if text else 400)

    POST_ROUTES = {
        "/api/tts": "post_tts", "/api/voices": "post_voices", "/api/silent": "post_silent",
        "/api/run": "post_run", "/api/letter": "post_letter", "/api/read": "post_read",
        "/api/security": "post_security", "/api/clean": "post_clean", "/api/network": "post_network",
        "/api/home": "post_home", "/api/light": "post_light", "/api/prospect": "post_prospect",
        "/api/say": "post_say", "/api/ask": "post_ask",
    }


class RemoteHandler(Handler):
    remote = True


if __name__ == "__main__":
    print(f"Jarvis sur http://127.0.0.1:{PORT}  (vault: {VAULT}, moteur: {ENGINE})")
    # iCloud may have evicted vault files to free disk; Python cannot read those directly, `cat` makes the system download them.
    def fetch_vault():  # in the background: a slow iCloud download must not keep the server down
        try:
            subprocess.run(["find", str(VAULT) + "/", "-type", "f", "-name", "*.md", "-exec", "cat", "{}", "+"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=600)
        except subprocess.TimeoutExpired:
            pass
    threading.Thread(target=fetch_vault, daemon=True).start()
    threading.Thread(target=sysinfo.sample_loop, daemon=True).start()
    jobs.update({j["id"]: j for j in journal.load_jobs(MAX_JOBS)})  # the panel after a restart
    network.on_scan = journal.scan
    security.on_alert = lambda text: journal.action("security", text)
    threading.Thread(target=security.watch_loop, daemon=True).start()  # a notification when a port, a startup agent or the firewall state changes
    sniff.on_alert = lambda text: journal.action("security", text)
    threading.Thread(target=sniff.loop, daemon=True).start()  # tshark: the names asked for and connected to, once the BPF permission is given
    threading.Thread(target=journal.loop, args=(sysinfo.latest,), daemon=True).start()  # vitals every minute, anything older than a month deleted
    threading.Thread(target=network.scan_loop, daemon=True).start()  # a scan now, then one every 45 minutes
    threading.Thread(target=lambda: ask_quick("ok"), daemon=True).start()  # warm the Haiku process: the first question is not slow
    threading.Thread(target=lambda: home.refresh_apps() if not home.app_names() else None, daemon=True).start()  # the Apple TV's app names, once
    threading.Thread(target=voice, daemon=True).start()  # same for Whisper and Kokoro
    if REMOTE_HOST:  # the phone's way in: always the token, whatever Host says
        threading.Thread(target=ThreadingHTTPServer(("127.0.0.1", REMOTE_PORT), RemoteHandler).serve_forever, daemon=True).start()
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
