import io

import numpy as np
import soundfile as sf

import ears
from ears import utterance_end, streak, listen, QUIET, END_QUIET, MAX_SEC, RATE, FRAME, THRESHOLD, HITS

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
print("ears ok")
