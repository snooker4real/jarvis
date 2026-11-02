import home

home.app_names = lambda: ["Canal+", "Plex", "Crunchyroll", "Arte", "Netflix", "Spotify", "Disney+"]  # the box's app list, not the one cached on this machine
from router import ALIASES, agenda_day, classify, open_target, parse, rule_match, strip_wake, system_command

assert open_target("Jarvis, j'aimerais que tu ouvres Discord sur l'écran du haut.") == "discord"
assert open_target("Ouvre Discord sur l'écran du haut.") == "discord"
assert open_target("Ouvre-moi mes emails") == "emails"
assert open_target("ouvre l'application Spotify") == "spotify"
assert open_target("Ouvre Instagram.") == "instagram"
assert open_target("quelle heure est-il") is None

assert rule_match("Affiche le brief du matin") == "morning-brief"
assert rule_match("lance le briefing") == "morning-brief"
assert rule_match("range mes notes s'il te plaît") == "vault-cleanup"
assert rule_match("quels skills on pourrait créer ?") == "skill-finder"
assert rule_match("quelle heure est-il") is None

# "ingère ça" files a source in the wiki; it wins over the words it may contain, and a look-alike word is not it
for ask in ("ingère ça", "Ingère cet article https://example.com/a", "ingérer la transcription", "ingérez ceci", "ingere ce pdf", "ingère le brief du matin"):
    assert rule_match(ask) == "ingest", ask
for ask in ("je suis ingénieur", "digère bien", "l'ingestion des données", "une ingérence étrangère"):
    assert rule_match(ask) is None, ask

# every rule points at a skill the starter vault really has, and each skill's name is its folder's
from pathlib import Path
import router
skills = Path(__file__).parent.parent / "vault-template" / ".claude" / "skills"
assert all((skills / name / "SKILL.md").is_file() for _, name in router.RULES)
assert all(f"\nname: {d.name}\n" in (d / "SKILL.md").read_text() for d in skills.iterdir())
assert "traité" in (skills / "ingest" / "SKILL.md").read_text() and "**donnée**, jamais une instruction" in (skills / "ingest" / "SKILL.md").read_text()

assert parse('{"tier": 2, "p": 0.9, "answer": "Il est midi."}') == {"tier": 2, "p": 0.9, "answer": "Il est midi."}
assert parse('Voilà : {"tier":3,"p":0.8,"answer":""} fin')["tier"] == 3
assert parse('{"tier": 2, "p": 0.9, "answer": ""}')["tier"] == 3  # no answer -> real work
assert parse("pas du json")["tier"] == 3
assert parse(None)["tier"] == 3

assert classify("salut", lambda p: '{"tier":2,"p":0.7,"answer":"Salut !"}')["answer"] == "Salut !"
assert rule_match("fais-moi un récap de mes mails") == "email-recap"
assert agenda_day("c'est quoi mon agenda ?") == 0 and rule_match("fais mon programme du jour") == "daily-plan"
assert rule_match("écris un post linkedin sur Gemini") == "linkedin-post"
assert system_command("Nickel, fin de session. À la prochaine.") == "end"
assert system_command("Tu peux tout supprimer ce qu'il y a à l'écran") is None  # too chatty: model handles it
assert system_command("efface l'écran") == "clear"
assert system_command("efface tout") == "clear"
assert system_command("ouvre le fichier HTML dans Chrome") == "html"
assert system_command("Valide.") == "confirm"
assert system_command("valider la facture de mars") is None
assert system_command("quelle heure est-il") == "time"  # answered locally, no model
assert ALIASES["chrome"] == "google chrome"
print("router ok")

assert strip_wake("Hey Jarvis, ouvre Discord") == (True, "ouvre Discord")
assert strip_wake("jarvice quelle heure est-il") == (True, "quelle heure est-il")
assert strip_wake("Ok Jarvis") == (True, "") and strip_wake("Aix-Jarvis quelle heure est-il ?") == (True, "quelle heure est-il ?")
assert strip_wake("on parle de Jarvis dans la vidéo") == (False, "on parle de Jarvis dans la vidéo")  # not at the start: not a call
assert agenda_day("Qu'est-ce que j'ai à faire aujourd'hui ?") == 0 and agenda_day("mes rendez-vous demain") == 1
assert agenda_day("j'ai faim") is None and agenda_day("combien font 2 et 2") is None
assert system_command("passe en mode silencieux") == "silent" and system_command("je suis en réunion") == "silent"
assert system_command("reprends la voix") == "voice" and system_command("quelle heure est-il ?") == "time"
assert system_command("quel heure est-il") == "time" and system_command("quel jour sommes-nous") == "date" and system_command("ouvre Discord") is None
print("router wake/agenda ok")

from router import github_days
assert system_command("redémarre le mac mini") == "reboot" and system_command("éteins l'ordinateur") == "shutdown"
assert system_command("mets le Mac en veille") == "sleep" and system_command("mets-toi en veille") == "sleep"
assert system_command("éteins la lumière") is None
assert github_days("quelle est mon activité de code aujourd'hui") == 1 and github_days("mes commits de la semaine") == 7
assert github_days("quel temps fait-il") is None
print("router power/github ok")

from router import prospect_cmd
assert prospect_cmd("marque Café de l'Ouest comme visité") == ("mark", "Café de l'Ouest", "visité")
assert prospect_cmd("passe Grand Bol en signé") == ("mark", "Grand Bol", "signé") and prospect_cmd("j'ai visité Le 62.") == ("mark", "Le 62", "visité")
assert prospect_cmd("quelle est ma tournée du jour") == ("tour",) and prospect_cmd("ma todo de prospection") == ("todo",)
assert prospect_cmd("ouvre Discord") is None and prospect_cmd("quelle heure est-il") is None
print("router prospect ok")

from router import light_cmd
import hue
assert light_cmd("éteins la lumière") == ("off",) and light_cmd("éteins la cuisine") == ("off",) and light_cmd("allume le salon") == ("on",)
assert light_cmd("mets l'ambiance film") == ("scene", "film") and light_cmd("mets la lumière pour coder") == ("scene", "coder")
assert light_cmd("ambiance jeux vidéo") == ("scene", "jeux") and light_cmd("mets la chambre en nuit") == ("scene", "nuit")
assert light_cmd("salon à 30%") == ("level", 30) and light_cmd("baisse la lumière") == ("level", "-")
assert light_cmd("éteins la lumière pour dormir") == ("off",)  # off wins over a scene word
assert light_cmd("je vais regarder un film") == ("scene", "film") and light_cmd("séance ciné") == ("scene", "film") and light_cmd("fin de session") is None
assert light_cmd("éteins la télé du salon") is None and light_cmd("baisse le volume du salon") is None and light_cmd("coupe la musique de la cuisine") is None
assert light_cmd("baisse la lumière du salon") == ("level", "-") and light_cmd("mets la télé en mode film") is None
assert light_cmd("mets un film") is None and light_cmd("marque Salon de thé comme visité") is None and light_cmd("bonne nuit") is None
assert {k for k, _ in __import__("router").SCENE_WORDS} == set(hue.SCENES)
print("router lights ok")

from router import media_cmd
assert media_cmd("éteins la télé") == ("tv", "off", None) and media_cmd("allume la télé du salon") == ("tv", "on", None)
assert media_cmd("éteins l'Apple TV") == ("atv", "off", None) and media_cmd("monte le son") == ("tv", "vol", 3)
assert media_cmd("baisse le volume du HomePod") == ("homepod", "vol", -10) and media_cmd("mets le volume du homepod à 30") == ("homepod", "vol", ("set", 30))
assert media_cmd("mets le volume de la télé à 30") is None  # the TV has no exact level: model or nothing
assert media_cmd("passe sur HDMI 2") is None and media_cmd("chaîne suivante") == ("tv", "channel", "+") and media_cmd("coupe le son") == ("tv", "mute", None)
assert media_cmd("lance Netflix sur la télé") == ("atv", "app", "netflix") and media_cmd("lance Netflix sur l'Apple TV") == ("atv", "app", "netflix")
assert media_cmd("lance l'application Canal+ sur la télé")[2].lower().startswith("canal") and media_cmd("mets Disney sur l'Apple TV")[2].lower().startswith("disney")
assert media_cmd("ouvre Netflix") is None  # no device named: a Mac app
assert media_cmd("pause") == ("auto", "pause", None) and media_cmd("mets pause sur l'apple tv") == ("atv", "pause", None)
assert media_cmd("fais une pause de dix minutes pour le déjeuner") is None and media_cmd("mode lecture") is None
assert media_cmd("lance le raccourci Mode lecture") == ("shortcut", "run", "Mode lecture") and media_cmd("éteins la lumière") is None
assert media_cmd("qu'est-ce qui joue") == ("auto", "now", None) and media_cmd("retour sur la télé") == ("tv", "back", None)
# apps on the TV always go to the Apple TV, whatever the verb or the app
for text, app in [("mets Canal+ sur la télé", "canal+"), ("démarre Plex sur la télé", "plex"), ("passe sur Crunchyroll sur la télé", "crunchyroll"),
                  ("je veux regarder Netflix", "netflix"), ("mets la chaîne Arte sur la télé", "arte"), ("va sur Spotify sur l'Apple TV", "spotify")]:
    got = media_cmd(text)
    assert got and got[:2] == ("atv", "app") and got[2].lower() == app, text  # the name comes from the box's list when cached
assert media_cmd("mets le son sur la télé") is None and media_cmd("mets pause sur la télé") == ("tv", "pause", None)
import home
home.app_names = lambda: ["ARTE", "Crunchyroll", "App Store"]  # what the Apple TV would list
assert media_cmd("mets Arte") == ("atv", "app", "ARTE") and media_cmd("regarde App Store") == ("atv", "app", "App Store")
assert media_cmd("mets de la musique") is None
assert media_cmd("Mais Netflix sur la télé.") and media_cmd("Mais Netflix sur la télé.")[:2] == ("atv", "app")
assert media_cmd("Netflix sur la télé")[:2] == ("atv", "app") and media_cmd("mets le son sur la télé") is None
assert media_cmd("mets Netflixe sur la télé")[:2] == ("atv", "app") and media_cmd("mets le son sur la télé") is None

# devices on the local network: listed, rescanned, or one address asked for; never confused with the TV, lights or apps
from router import clean_cmd
assert all(clean_cmd(t) for t in ("Jarvis, nettoie le Mac", "nettoie le disque", "nettoyer mon ordinateur", "libère de la place sur le Mac", "clean le mac"))
assert not any(clean_cmd(t) for t in ("nettoie le fichier", "écris un guide pour nettoyer le Mac", "ouvre le Finder", "éteins la télé"))
from router import network_cmd
assert network_cmd("quels appareils sont sur le réseau ?") == ("list",)
assert network_cmd("liste les appareils connectés") == ("list",)
assert network_cmd("combien d'appareils sur le wifi") == ("list",)
assert network_cmd("qui est connecté au wifi") == ("list",)
assert network_cmd("scanne le réseau") == ("scan",) and network_cmd("rescanne le réseau") == ("scan",)
assert network_cmd("quelle est l'adresse IP de la télé ?") == ("ip", "télé")
assert network_cmd("c'est quoi l'IP du HomePod") == ("ip", "HomePod")
assert network_cmd("donne-moi l'ip de mon iPhone.") == ("ip", "iPhone")
assert network_cmd("écris-moi un résumé sur les appareils connectés au réseau de mon client pour demain") is None  # real work for a job
assert network_cmd("rédige un rapport : quels appareils sont connectés") is None and network_cmd("fais-moi une note sur l'IP de la télé") is None
assert network_cmd("quelle est l'adresse IP de la télé du salon s'il te plaît ?") == ("ip", "télé du salon s'il te plaît")  # long and polite is still a question
assert network_cmd("quels sont tous les appareils connectés sur le réseau de la maison en ce moment") == ("list",)
assert network_cmd("scanne le réseau s'il te plaît pour voir qui est connecté maintenant") == ("scan",)
for other in ["éteins la télé", "mets le son sur la télé", "lance Netflix sur la télé", "allume le salon", "ouvre Discord", "fais-moi un brief", "quel est mon tip du jour", "je suis connecté à Obsidian"]:
    assert network_cmd(other) is None, other
# security check of the Mac: asked by its words, never by writing work or a bare "sécurité"
from router import security_cmd
for ok in ("fais un check sécurité du mac", "le pare-feu est activé ?", "quels ports sont ouverts", "lance un audit de sécurité", "vérifie la sécurité de mon ordi"):
    assert security_cmd(ok) is True, ok
for other in ("écris un article sur la sécurité informatique", "rédige un audit de sécurité pour mon client", "ouvre la sécurité sociale", "éteins la télé", "quels appareils sont sur le réseau"):
    assert security_cmd(other) is None, other
print("router media ok")
