"""Jarvis's request router (a simplified "Jev"): tier 1 = rules, tiers 2/3 = Haiku decides."""
import json
import re

# Tier 1: no model, a phrase maps straight to a skill.
RULES = [
    (re.compile(r"\bbrief(ing)?\b", re.I), "morning-brief"),
    (re.compile(r"\b(range|nettoie|nettoyer|ranger)\b.*\b(vault|notes?)\b", re.I), "vault-cleanup"),
    (re.compile(r"\b(nouveaux?|quels?|trouve)\b.*\bskills?\b", re.I), "skill-finder"),
    (re.compile(r"\b(r[ée]cap|r[ée]sum[ée]e?|lis)\b.*\be?-?mails?\b", re.I), "email-recap"),
    (re.compile(r"\b(agenda|programme du jour|planning|mon programme)\b", re.I), "daily-plan"),
    (re.compile(r"\bpost\b.*\blinkedin\b|\blinkedin\b.*\bpost\b", re.I), "linkedin-post"),
]

# System commands handled without a model: name -> pattern
SYSTEM = {
    "end": re.compile(r"\b(fin de session|[àa] bient[ôo]t|[àa] la prochaine)\b", re.I),
    "clear": re.compile(r"\befface\b.*\b(tout|[ée]cran)\b|\bsupprime tout\b", re.I),
    "html": re.compile(r"\bouvr\w*\b.*\bfichier html\b", re.I),
    "confirm": re.compile(r"^\W*(valide|c'est bon,? envoie|envoie[- ]le)\b", re.I),
}

ALIASES = {"chrome": "google chrome", "code": "visual studio code", "vs code": "visual studio code"}


def system_command(text):
    return next((k for k, rx in SYSTEM.items() if rx.search(text)), None)

OPEN = re.compile(
    r"\bouvr(?:e|es|ez)(?:-moi|\s+moi)?\s+(?:l'application\s+|l'appli\s+|l'|le\s+|la\s+|les\s+|mon\s+|ma\s+|mes\s+)?"
    r"(.+?)(?:\s+(?:sur|dans|en)\s.*)?[.!?\s]*$", re.I)


def open_target(text):
    """'Ouvre Discord sur l'écran du haut' -> 'discord'; the caller decides if it is a real app or site."""
    m = OPEN.search(text)
    return m.group(1).strip().lower() if m else None


PROMPT = """Tu es Jarvis, majordome britannique et routeur. Classe la requête de l'utilisateur.
Ton de "answer" : courtois, efficace, appelle l'utilisateur « monsieur ». Humour pince-sans-rire très rare :
environ 8 % du temps une remarque ironique discrète, 2 % une petite pique bien placée, jamais de blague ni d'emoji, et jamais au détriment de la réponse.
- tier 2 : question simple, réponse courte possible tout de suite (2 phrases max).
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
