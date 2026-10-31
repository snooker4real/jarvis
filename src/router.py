"""Jarvis's request router (a simplified "Jev"): tier 1 = rules, tiers 2/3 = Haiku decides."""
import json
import re

# Tier 1: no model, a phrase maps straight to a skill.
RULES = [
    (re.compile(r"\bing[éèe]r(?:e|er|ez)\b", re.I), "ingest"),  # first: "ingère le brief" is a source to file, not the morning brief
    (re.compile(r"\bbrief(ing)?\b", re.I), "morning-brief"),
    (re.compile(r"\b(range|nettoie|nettoyer|ranger)\b.*\b(vault|notes?)\b", re.I), "vault-cleanup"),
    (re.compile(r"\b(nouveaux?|quels?|trouve)\b.*\bskills?\b", re.I), "skill-finder"),
    (re.compile(r"\b(r[ée]cap|r[ée]sum[ée]e?|lis)\b.*\be?-?mails?\b", re.I), "email-recap"),
    (re.compile(r"\b(programme du jour|planning|mon programme)\b", re.I), "daily-plan"),
    (re.compile(r"\bpost\b.*\blinkedin\b|\blinkedin\b.*\bpost\b", re.I), "linkedin-post"),
]

# System commands handled without a model: name -> pattern
SYSTEM = {
    "end": re.compile(r"\b(fin de session|[àa] bient[ôo]t|[àa] la prochaine)\b", re.I),
    "clear": re.compile(r"\befface\b.*\b(tout|[ée]cran)\b|\bsupprime tout\b", re.I),
    "html": re.compile(r"\bouvr\w*\b.*\bfichier html\b", re.I),
    "silent": re.compile(r"\b(mode (silencieux|r[ée]union|discret)|je suis en r[ée]union|chut|tais[- ]toi)\b", re.I),
    "voice": re.compile(r"\b(mode (vocal|normal)|reprends la voix|r[ée]union (termin[ée]e|finie)|fin de (la )?r[ée]union|tu peux parler)\b", re.I),
    "time": re.compile(r"\bquel(?:le)? heure\b|\bil est quelle heure\b", re.I),
    "date": re.compile(r"\bquel jour (sommes|est)[- ]|\bquelle est la date\b|\bon est quel jour\b", re.I),
    "reboot": re.compile(r"\b(red[ée]marre|reboot|relance)\b.*\b(mac|ordinateur|machine)\b|\bred[ée]marre[- ]toi\b", re.I),
    "shutdown": re.compile(r"\b([ée]teins|arr[êe]te)\b.*\b(mac|ordinateur|machine)\b|\b[ée]teins[- ]toi\b", re.I),
    "sleep": re.compile(r"\b(mets?|passe)\b.*\b(mac|ordinateur|machine)\b.*\b(veille|dormir)\b|\bmets[- ]toi en veille\b", re.I),
    "confirm": re.compile(r"^\W*(valide|c'est bon,? envoie|envoie[- ]le)\b", re.I),
}

# "qu'est-ce que j'ai aujourd'hui ?": answered straight from the calendar, no model. Returns 0 (today), 1 (tomorrow) or None.
AGENDA = re.compile(r"\b(j'ai|ai-je|on a|mes (rendez-vous|r[ée]unions|[ée]v[ée]nements)|mon agenda|[àa] faire)\b", re.I)


def agenda_day(text):
    if not AGENDA.search(text):
        return None
    if re.search(r"\bdemain\b", text, re.I):
        return 1
    return 0 if re.search(r"\b(aujourd'hui|ce (matin|soir)|cet apr[èe]s-midi|agenda)\b|\bà faire\b", text, re.I) else None


# Wake word, as Whisper may spell it ("Jarvis", "Jarvice", "Djarvis"), after at most one short word that may be a mangled "Hey" ("Aix-Jarvis").
# Only the start of the sentence counts.
WAKE = re.compile(r"^\W*(?:\w{1,6}\W+)?d?j[ae]rv[iy][sc]e?\b[\s,.!?:;-]*", re.I)


def strip_wake(text):
    """(heard_wake_word, the request without it)."""
    m = WAKE.match(text)
    return (True, text[m.end():].strip()) if m else (False, text)


ALIASES = {"chrome": "google chrome", "code": "visual studio code", "vs code": "visual studio code"}


def system_command(text):
    return next((k for k, rx in SYSTEM.items() if rx.search(text)), None)

# "mon activité de code aujourd'hui / cette semaine": answered from the GitHub CLI. Returns days (1 or 7) or None.
GITHUB = re.compile(r"\bgithub\b|\bmes (commits|pushs?)\b|\bcombien de (commits|pushs?)\b|\bactivit[ée]\b.*\b(code|coding|d[ée]veloppement)\b|\bcod[ée]\b.*\b(aujourd'hui|semaine)\b", re.I)


def github_days(text):
    if not GITHUB.search(text):
        return None
    return 7 if re.search(r"\bsemaine\b|\b7 jours\b", text, re.I) else 1


# restaurant prospecting (restaus.py): ("mark", name, status) | ("tour",) | ("todo",) | None
MARK = re.compile(r"\b(?:marque|passe|mets)\s+(.+?)\s+(?:comme|en)\s+(visit[ée]e?|sign[ée]e?|refus[ée]e?)\b|\bj'ai\s+(visit[ée]|prospect[ée])\s+(.+?)[.!?\s]*$", re.I)
TOUR = re.compile(r"\bma tourn[ée]e\b|\btourn[ée]e du jour\b|\bquels? restaus? (?:je dois|dois-je) (?:visiter|voir)\b", re.I)
TODO = re.compile(r"\bprospection\b|\bmes prospects\b|\b(?:todo|to-do|liste)\b.*\b(?:prospect|restau)", re.I)


def prospect_cmd(text):
    if m := MARK.search(text):
        name, word = (m.group(1), m.group(2)) if m.group(1) else (m.group(4), "visité")
        word = word.lower()
        return ("mark", name.strip(), "signé" if word.startswith("sign") else "refus" if word.startswith("refus") else "visité")
    if TOUR.search(text):
        return ("tour",)
    return ("todo",) if TODO.search(text) else None


# Devices on the local network (network.py): ("list",) | ("scan",) | ("ip", name) | None. Asked before the TV rules: "l'IP de la télé" is about the network.
NETWORK = re.compile(r"\b(appareils?|p[ée]riph[ée]riques?)\b.*\b(r[ée]seau|wi-?fi|connect[ée]s?)\b|\bqui est (?:connect[ée]|sur le (?:r[ée]seau|wi-?fi))\b", re.I)
RESCAN = re.compile(r"\b(?:scanne|rescanne|actualise)\b.*\br[ée]seau\b|\br[ée]seau\b.*\b(?:scanne|rescanne)\b", re.I)
IP_OF = re.compile(r"\bip\s+(?:de|du|des|d')\s*(?:la\s+|le\s+|l'|ma\s+|mon\s+)?(.+?)[?.!\s]*$", re.I)


WRITING = re.compile(r"\W*(?:écris|ecris|rédige|redige|prépare|prepare|génère|genere|crée|cree|fais|résume|resume)\b", re.I)


def network_cmd(text):
    if WRITING.match(text):  # "écris un résumé sur les appareils connectés de mon client" is real work, however it mentions devices
        return None
    if RESCAN.search(text):
        return ("scan",)
    if m := IP_OF.search(text):
        return ("ip", m.group(1).strip())
    return ("list",) if NETWORK.search(text) else None


# Disk cleanup (scripts/clean-mac.sh): True | None. Needs the Mac, the disk or space: "nettoie le fichier" is not it.
CLEAN = re.compile(r"\b(?:nettoi\w*|nettoy\w*|clean\w*)\b.*\b(?:mac|disque|ordi\w*)\b|\b(?:lib[èe]re|fais)\b.*\bplace\b.*\b(?:mac|disque|ordi\w*)\b", re.I)


def clean_cmd(text):
    return bool(CLEAN.search(text)) and not WRITING_ONLY.match(text) or None


# Security check of the Mac (security.py): True | None. "écris un article sur la sécurité" is real work, not a check.
SECURITY = re.compile(r"\bpare-?feu\b|\bfirewall\b|\bports? (?:sont |est )?ouverts?\b|\b(?:check|contr[ôo]le|v[ée]rifi\w*|audit\w*|scan\w*|analyse\w*|bilan)\b.*\bs[ée]curit[ée]\b", re.I)


WRITING_ONLY = re.compile(r"\W*(?:écris|ecris|rédige|redige|prépare|prepare|génère|genere|crée|cree|résume|resume)\b", re.I)  # not "fais": "fais un check" is the request


def security_cmd(text):
    return bool(SECURITY.search(text)) and not WRITING_ONLY.match(text) or None


# Hue lights (hue.py): ("off",) | ("on",) | ("scene", key) | ("level", pct | "+" | "-") | None
LIGHT = re.compile(r"\blumi[èe]res?\b|\blampes?\b|\b[ée]clairage\b|\bampoules?\b|\bsalon\b|\bcuisine\b|\bchambre\b|\btoilettes?\b", re.I)
SCENE_WORDS = [  # keys match hue.SCENES
    ("film", r"films?|s[ée]ries?|cin[ée](?:ma)?|netflix"), ("coder", r"cod(?:er|ing|e)|programm\w+|travail(?:ler)?|concentration"),
    ("jeux", r"jeux?|jouer|gaming|gamer|console"), ("lecture", r"lire|lecture"), ("detente", r"d[ée]tente|d[ée]tendre|relax\w*"),
    ("nuit", r"nuit|dormir|sommeil"), ("plein", r"plein feu|pleine lumi[èe]re|[àa] fond")]
SCENE_CTX = re.compile(r"\bsc[èe]nes?\b|\bambiances?\b|\bmode\b|\blumi[èe]res?\b|\blampes?\b|\b[ée]clairage\b|\bsoir[ée]e\b|\bs[ée]ance\b|\bsession\b"
                       r"|\bje (?:vais|veux|vas) (?:regarder|jouer|coder|programmer|travailler|lire|dormir|me (?:d[ée]tendre|coucher))\b", re.I)


# "éteins la télé du salon" is about the TV, not the lamps: another object without a light word means this is not ours
OTHER_OBJECT = re.compile(r"\bt[ée]l[ée]\w*|\bmusique\b|\bvolume\b|\bson\b|\benceintes?\b|\bradio\b|\bchauffage\b|\bporte\b|\bfen[êe]tre\b|\bvolets?\b", re.I)
LIGHT_WORD = re.compile(r"\blumi[èe]res?\b|\blampes?\b|\b[ée]clairage\b|\bampoules?\b|\bambiances?\b|\bsc[èe]nes?\b", re.I)


def light_cmd(text):
    if not LIGHT.search(text) and not SCENE_CTX.search(text):
        return None
    if OTHER_OBJECT.search(text) and not LIGHT_WORD.search(text):
        return None
    if re.search(r"\bsession\b", text, re.I) and not re.search(r"\bsession\b.*\b(?:film|s[ée]rie|jeu|jeux|code|coding|lecture)", text, re.I):
        return None  # "fin de session" is not a scene
    if re.search(r"\b[ée]teins?\b|\bcoupe\b", text, re.I) and LIGHT.search(text):
        return ("off",)
    if SCENE_CTX.search(text) or (LIGHT.search(text) and re.search(r"\b(?:mets|passe)\b", text, re.I)):
        for key, words in SCENE_WORDS:
            if re.search(rf"\b(?:{words})\b", text, re.I):
                return ("scene", key)
    if m := re.search(r"\b(\d{1,3})\s*(?:%|pour ?cent)", text):
        return ("level", int(m.group(1))) if LIGHT.search(text) else None
    if re.search(r"\ballume\b", text, re.I) and LIGHT.search(text):
        return ("on",)
    if LIGHT.search(text):
        if re.search(r"\bplus (?:fort|lumineux|clair)\b|\baugmente\b", text, re.I):
            return ("level", "+")
        if re.search(r"\bplus (?:faible|sombre)\b|\bbaisse\b|\bdiminue\b|\btamise\b", text, re.I):
            return ("level", "-")
    return None


# TV / Apple TV / HomePod / Shortcuts (home.py): (device, action, arg) | None. Device: tv, atv, homepod, auto (whichever plays), shortcut.
# Lights stay in light_cmd; "salon" alone is ambiguous (room, HomePod and Apple TV all carry the name) so it never picks a device.
D_TV = re.compile(r"\bt[ée]l[ée]\w*|\btv\b", re.I)
D_ATV = re.compile(r"\bapple ?tv\b", re.I)
D_POD = re.compile(r"\bhome ?pod\b|\benceintes?\b|\bmusique\b", re.I)
APPS = r"netflix|youtube|prime(?: video)?|disney\+?|spotify|plex|canal\+?|arte|crunchyroll|twitch|tf1\+?|hbo(?: max)?|molotov|france ?tv|paramount\+?|deezer"
def home_name(name):
    import home
    return home.match_app(name) or name.strip().lower()


def app_before_device(text):
    """"Mais Netflix sur la télé": whatever the verb became in transcription, an installed app name right before "sur la télé" is enough."""
    import home
    m = re.search(r"(.+?)\s+(?:sur|dans)\s+(?:la\s+|le\s+|l')?(?:tele\w*|tv\b|apple ?tv)", home.norm(text))
    if not m:
        return None
    names = sorted(home.app_names() + list(home.ATV_APPS), key=len, reverse=True)
    head = m.group(1).strip()
    exact = next((n for n in names if len(n) > 2 and re.search(rf"(?:^|\s){re.escape(home.norm(n))}$", head)), None)
    words = head.split()
    return exact or home.match_app(" ".join(words[-2:])) or (home.match_app(words[-1]) if words else None)


def installed_app(text):
    """The longest Apple TV app name (accents and case ignored) right after a watch verb, from the cached list plus the usual ones."""
    import home
    t = home.norm(text)
    m = re.search(r"\b(?:mets|met|regarde|regarder|joue|passe sur|va sur)\s+(?:l'appli(?:cation)?\s+|la chaine\s+)?(.+)$", t)
    if not m:
        return None
    rest = m.group(1).strip()
    names = sorted(home.app_names() + list(home.ATV_APPS), key=len, reverse=True)
    return next((n for n in names if len(n) > 2 and re.match(rf"{re.escape(home.norm(n))}(?:\s|$)", rest)), None)


APP_VERB = r"(?:lance|ouvre|d[ée]marre|mets|met|mais|mes|passe(?: sur)?|va sur|regarde|joue)"  # "mais"/"mes": how Whisper often hears "mets"
NOT_APP = re.compile(r"^(?:le\s+)?(?:son|volume|pause|lecture|muet|silence|t[ée]l[ée]\w*|tv|apple ?tv|la t[ée]l[ée]\w*)$|^\d+$", re.I)
SHORTCUT = re.compile(r"\b(?:lance|ex[ée]cute|d[ée]clenche)\s+(?:le\s+)?raccourci\s+(.+?)[.!?\s]*$", re.I)
TRANSPORT = {"pause": r"pause", "play": r"play|reprends(?: la lecture)?|relance la musique", "next": r"suivante?|piste suivante|morceau suivant",
             "previous": r"pr[ée]c[ée]dente?|piste pr[ée]c[ée]dente|morceau pr[ée]c[ée]dent"}
NAV = {"home": r"accueil|home", "back": r"retour", "menu": r"menu", "ok": r"ok", "up": r"haut", "down": r"bas", "left": r"gauche", "right": r"droite"}


def media_cmd(text):
    if m := SHORTCUT.search(text):
        return ("shortcut", "run", m.group(1).strip())
    dev = "atv" if D_ATV.search(text) else "homepod" if D_POD.search(text) else "tv" if D_TV.search(text) else None
    on, off = re.search(r"\ballum(?:e|er)\b", text, re.I), re.search(r"\b[ée]teins?\b|\b[ée]teindre\b", text, re.I)
    if (on or off) and dev:
        return (dev, "on" if on else "off", None)
    if re.search(r"\bqu'?est-ce qui (?:joue|passe)\b|\bquelle musique\b|\bqui chante\b", text, re.I):
        return ("homepod" if dev == "homepod" else "auto", "now", None)
    if re.search(r"\bcoupe le son\b|\bmute\b|\bsourdine\b|\bmuet\b|\bremets le son\b", text, re.I):
        return ("tv", "mute", None)
    if re.search(r"\b(?:son|volume)\b|\bplus fort\b|\bmoins fort\b", text, re.I):
        if m := re.search(r"\b(?:[àa]|sur)\s+(\d{1,3})\b", text):
            return ("homepod", "vol", ("set", min(100, int(m.group(1))))) if dev == "homepod" else None  # the TV only has up and down
        step = 1 if re.search(r"\b(?:monte|augmente|plus fort)\b", text, re.I) else -1 if re.search(r"\b(?:baisse|diminue|moins fort)\b", text, re.I) else 0
        if step:
            return ("homepod", "vol", 10 * step) if dev == "homepod" else ("tv", "vol", 3 * step)
    if m := re.search(r"\bcha[iî]ne\s+(suivante|pr[ée]c[ée]dente|\d{1,3})\b", text, re.I):
        w = m.group(1).lower()
        return ("tv", "channel", "+" if w.startswith("suiv") else "-" if w.startswith("pr") else int(w))
    # apps always go to the Apple TV and never to the model: any name is tried against the box's own app list
    m = None
    if dev in ("tv", "atv"):
        m = re.search(rf"\b{APP_VERB}\s+(?:moi\s+)?(?:l'appli(?:cation)?\s+|la cha[iî]ne\s+)?(.+?)\s+(?:sur|dans)\s+(?:la\s+|le\s+|l'|ma\s+|mon\s+)", text, re.I)
        m = m if m and not NOT_APP.match(m.group(1).strip()) else None
        if not m and (name := app_before_device(text)):
            return ("atv", "app", name)
    if not m and (name := installed_app(text)):  # any app installed on the Apple TV, named after mets / regarde / joue / passe sur
        return ("atv", "app", name)
    if m:
        return ("atv", "app", home_name(m.group(1)))
    short = len(text.split()) <= 4  # a bare "pause" or "suivant" is a command; "fais une pause" in a long sentence is not
    for action, words in TRANSPORT.items():
        if re.search(rf"\b(?:{words})\b", text, re.I) and (dev or short):
            return (dev or "auto", action, None)
    if dev in ("tv", "atv"):
        for action, words in NAV.items():
            if re.search(rf"\b(?:{words})\b", text, re.I):
                return (dev, action, None)
    return None


OPEN = re.compile(
    r"\bouvr(?:e|es|ez)(?:-moi|\s+moi)?\s+(?:l'application\s+|l'appli\s+|l'|le\s+|la\s+|les\s+|mon\s+|ma\s+|mes\s+)?"
    r"(.+?)(?:\s+(?:sur|dans|en)\s.*)?[.!?\s]*$", re.I)


def open_target(text):
    """'Ouvre Discord sur l'écran du haut' -> 'discord'; the caller decides if it is a real app or site."""
    m = OPEN.search(text)
    return m.group(1).strip().lower() if m else None


PROMPT = """Tu es Jarvis, majordome britannique et routeur. Classe la requête de l'utilisateur.
Tu parles à voix haute : réponds comme à l'oral, naturellement, en phrases courtes, sans liste ni mise en forme.
La conversation récente t'est donnée : comprends « et demain ? », « le deuxième » ou « fais-le » grâce à elle.
Ton de "answer" : courtois, efficace, appelle l'utilisateur « monsieur ». Humour pince-sans-rire très rare :
environ 8 % du temps une remarque ironique discrète, 2 % une petite pique bien placée, jamais de blague ni d'emoji, et jamais au détriment de la réponse.
Pas de formule de remplissage (« Certainement », « Bonne question »). Donne le résultat, pas l'intention. Si l'utilisateur se trompe, dis-le en une phrase.
- tier 2 : question simple, réponse courte possible tout de suite (3 phrases max).
- tier 3 : vrai travail (créer un document, coder, recherche approfondie, modifier des fichiers).
Réponds UNIQUEMENT avec ce JSON, sans texte autour :
{"tier": 2 ou 3, "p": probabilité entre 0 et 1, "answer": "réponse courte en français si tier 2, sinon chaîne vide"}

Requête : """


def rule_match(text):
    for rx, skill in RULES:
        if rx.search(text):
            return skill
    return None


def parse(raw):
    """Pull the JSON object out of the model's reply; anything unreadable becomes real work (tier 3)."""
    m = re.search(r"\{.*\}", raw or "", re.S)
    try:
        data = json.loads(m.group(0))
        tier = 2 if int(data.get("tier")) == 2 else 3
        answer = str(data.get("answer") or "")
        if tier == 2 and not answer:
            tier = 3
        return {"tier": tier, "p": float(data.get("p", 0.5)), "answer": answer}
    except (AttributeError, TypeError, ValueError):
        return {"tier": 3, "p": 0.0, "answer": ""}


def classify(text, ask):
    """ask(prompt) -> str calls the small model; injected so tests need no network."""
    return parse(ask(PROMPT + text))
