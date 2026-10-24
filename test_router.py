from router import ALIASES, classify, open_target, parse, rule_match, system_command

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

assert parse('{"tier": 2, "p": 0.9, "answer": "Il est midi."}') == {"tier": 2, "p": 0.9, "answer": "Il est midi."}
assert parse('Voilà : {"tier":3,"p":0.8,"answer":""} fin')["tier"] == 3
assert parse('{"tier": 2, "p": 0.9, "answer": ""}')["tier"] == 3  # no answer -> real work
assert parse("pas du json")["tier"] == 3
assert parse(None)["tier"] == 3

assert classify("salut", lambda p: '{"tier":2,"p":0.7,"answer":"Salut !"}')["answer"] == "Salut !"
assert rule_match("fais-moi un récap de mes mails") == "email-recap"
assert rule_match("c'est quoi mon agenda ?") == "daily-plan"
assert rule_match("écris un post linkedin sur Gemini") == "linkedin-post"
assert system_command("Nickel, fin de session. À la prochaine.") == "end"
assert system_command("Tu peux tout supprimer ce qu'il y a à l'écran") is None  # too chatty: model handles it
assert system_command("efface l'écran") == "clear"
assert system_command("efface tout") == "clear"
assert system_command("ouvre le fichier HTML dans Chrome") == "html"
assert system_command("Valide.") == "confirm"
assert system_command("valider la facture de mars") is None
assert system_command("quelle heure est-il") is None
assert ALIASES["chrome"] == "google chrome"
print("router ok")
