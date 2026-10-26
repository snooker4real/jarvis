import io
import json

import numpy as np
import soundfile as sf

import ears
from ears import sentences, utterance_end, streak, listen, QUIET, END_QUIET, MAX_SEC, RATE, FRAME, THRESHOLD, HITS

loud, quiet = QUIET * 5, 0.0
assert not utterance_end([quiet] * 30, started=False)  # waiting for speech: keep listening
assert not utterance_end([loud] * 5 + [quiet] * (END_QUIET - 1), started=True)
assert utterance_end([loud] * 5 + [quiet] * END_QUIET, started=True)
assert utterance_end([loud] * (MAX_SEC * RATE // FRAME), started=True)  # hard cap

# one loud frame is not a wake word: TV and conversation fire the detector for a moment, only a held score counts
assert HITS >= 2 and THRESHOLD >= 0.6
n = 0
for score in (0.9, THRESHOLD - 0.01, 0.9):  # a spike, a dip, a spike: never HITS in a row
    n = streak(n, score)
    assert n < HITS or score == 0.9 and n == 1
assert [n := streak(n, 0.9) for _ in range(HITS)][-1] >= HITS
assert streak(5, THRESHOLD - 0.01) == 0 and streak(0, THRESHOLD) == 1

# the recording starts with what was heard before the detection (the name), then the command
class Rec:
    def __init__(self):
        self.n = 0
    def read(self):
        self.n += 1
        return [8000 if self.n <= 3 else 0] * FRAME  # 3 loud frames, then silence
before = [np.full(FRAME, 1234, dtype=np.int16)] * 2
data, _ = sf.read(io.BytesIO(listen(Rec(), before)), dtype="int16")
assert list(data[:FRAME * 2]) == [1234] * (FRAME * 2) and data[FRAME * 2] == 8000  # the pre-roll comes first
assert len(data) == FRAME * (2 + 3 + END_QUIET)

# speech goes out piece by piece: a short piece joins the next one, and the pieces play in order
assert sentences("Il est dix-neuf heures quinze, monsieur. Vous avez deux événements aujourd'hui : un rendez-vous à quatorze heures.") == [
    "Il est dix-neuf heures quinze, monsieur.", "Vous avez deux événements aujourd'hui : un rendez-vous à quatorze heures."]
assert sentences("Oui. Entendu, monsieur !") == ["Oui. Entendu, monsieur !"]  # "Oui." alone is too short to be its own piece
assert sentences("3.5 Mo reçus, monsieur.") == ["3. 5 Mo reçus, monsieur."] or len(sentences("3.5 Mo reçus, monsieur.")) == 1
assert sentences("Rien à signaler") == ["Rien à signaler"] and sentences("") == [""]
import base64
played, asked = [], []
ears.post = lambda path, body, ctype: asked.append(json.loads(body)["text"]) or {"audio": base64.b64encode(json.loads(body)["text"].encode()).decode()}
ears.play = lambda wav: played.append(wav)
ears.speak("Première phrase assez longue pour rester seule. Deuxième phrase tout aussi longue que la première.")
assert asked == ["Première phrase assez longue pour rester seule.", "Deuxième phrase tout aussi longue que la première."] and played == [t.encode() for t in asked]
print("ears ok")
