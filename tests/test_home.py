import home

assert home.magic_packet("aa:bb:cc:dd:ee:ff") == b"\xff" * 6 + bytes.fromhex("aabbccddeeff") * 16 and len(home.magic_packet("aa:bb:cc:dd:ee:ff")) == 102

names = ["Cinéma mode", "Mode lecture", "Lire sur le HomePod", "Mode nuit"]
assert home.find_shortcut("cinema mode", names) == "Cinéma mode" and home.find_shortcut("lire homepod", names) == "Lire sur le HomePod"
assert home.find_shortcut("mode", names) is None and home.find_shortcut("zzz", names) is None  # ambiguous or unknown: never guess

import tempfile
from pathlib import Path
home.TV_TOKEN = Path(tempfile.mkdtemp(), "token")  # not there yet: no pairing, no connection (it would pop "Autoriser ?" on the TV)
assert home.do("tv", "vol", 3) == home.NO_TV
home.TV_TOKEN.write_text("t")
keys, ran = [], []
home.tv_key = lambda *k, times=1: keys.append((k, times))
home.cfg = lambda: {"tv": {"ip": "x", "macs": []}, "atv": {"ip": "y", "credentials": {}}, "homepod": {"ip": "z"}, "shortcuts": ["Cinéma mode", "Mode lecture", "Lire sur le HomePod", "Mode nuit"]}
home.tv_on = lambda: True
assert home.do("tv", "vol", 3) and keys[-1] == (("KEY_VOLUP",), 3) and home.do("tv", "vol", -2) and keys[-1] == (("KEY_VOLDOWN",), 2)
home.do("tv", "channel", 12); assert keys[-1] == (("KEY_1", "KEY_2", "KEY_ENTER"), 1)
home.do("tv", "channel", "+"); assert keys[-1] == (("KEY_CHUP",), 1)
home.do("tv", "vol", 10**9); assert keys[-1] == (("KEY_VOLUP",), 20)  # a huge request from the dashboard is capped
home.do("tv", "channel", 10**9); assert keys[-1] == (("KEY_9", "KEY_9", "KEY_9", "KEY_ENTER"), 1)
home.do("tv", "off"); assert keys[-1] == (("KEY_POWER",), 1)
home.tv_on = lambda: False
keys.clear(); assert "éteinte" in home.do("tv", "off") and not keys  # already off: no key that would turn it ON

home.shortcut_names = lambda: names
home.subprocess.run = lambda cmd, **k: ran.append(cmd)
assert "Cinéma mode" in home.do("shortcut", "run", "cinema mode") and ran[-1] == ["shortcuts", "run", "Cinéma mode"]
ran.clear(); assert "unique" in home.do("shortcut", "run", "mode") and not ran
names.append("Supprimer mes photos")  # on the Mac but not in the settings file: the voice may not run it, like the dashboard
assert "unique" in home.do("shortcut", "run", "supprimer mes photos") and not ran
names.pop()
assert home.do("atv", "pause") == home.NO_ATV  # not paired yet: say so instead of pretending
print("home ok")
