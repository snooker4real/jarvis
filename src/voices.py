"""Jarvis's voice, chosen on the dashboard: Kokoro's French voice, or one of the French voices of macOS (`say`: nothing to load, about as fast as Kokoro on a short sentence).

The choice is kept in ~/.jarvis-voice (JARVIS_VOICE_FILE overrides): every device and the always-on mic speak with the same voice.
"""
import os
import re
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path

FILE = Path(os.environ.get("JARVIS_VOICE_FILE", Path.home() / ".jarvis-voice"))
KOKORO = "kokoro"
LINE = re.compile(r"^(.+?)\s+fr_(\w+)\s+#")  # "Thomas (Français (France))    fr_FR    # Bonjour…"


@lru_cache
def mac_voices():
    """((name for `say`, label), ...) of the French voices this Mac has."""
    try:
        out = subprocess.run(["say", "-v", "?"], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ()
    found = {}
    for l in out.splitlines():
        if m := LINE.match(l):
            found[m[1]] = f"{re.sub(r'\s*\(Français.*\)$', '', m[1])}, {'Canada' if m[2] == 'CA' else 'France'}"
    return tuple(found.items())


def listing():
    return [{"id": KOKORO, "name": "Siwis (naturelle)"}, *({"id": "say:" + n, "name": f"{label} (Mac)"} for n, label in mac_voices())]


def current():
    try:
        saved = FILE.read_text().strip()
    except OSError:
        return KOKORO
    return saved if saved in {v["id"] for v in listing()} else KOKORO


def choose(id):
    if id not in {v["id"] for v in listing()}:
        raise ValueError("unknown voice")
    FILE.touch(mode=0o600)
    FILE.write_text(id)


def say_wav(text, name):
    """WAV bytes of `text` spoken by the macOS voice `name` (a name from mac_voices, text on stdin: it never reaches the command line)."""
    with tempfile.TemporaryDirectory() as d:
        out = Path(d, "say.wav")
        subprocess.run(["say", "-v", name, "-o", str(out), "--file-format=WAVE", "--data-format=LEI16@22050", "-f", "-"], input=text, text=True, check=True, timeout=30)
        return out.read_bytes()
