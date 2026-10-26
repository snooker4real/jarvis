import tempfile
from pathlib import Path

import voices

SAY = """Amélie              fr_CA    # Bonjour! Je m’appelle Amélie.
Eddy (Français (France)) fr_FR    # Bonjour, je m’appelle Eddy.
Eddy (Français (Canada)) fr_CA    # Bonjour! Je m’appelle Eddy.
Thomas              fr_FR    # Bonjour, je m’appelle Thomas.
Thomas              fr_FR    # Bonjour, je m’appelle Thomas.
Alex                en_US    # Hello, my name is Alex.
"""
calls = []
voices.subprocess.run = lambda cmd, **k: calls.append((cmd, k)) or type("P", (), {"stdout": SAY})()
voices.mac_voices.cache_clear()
assert [n for n, _ in voices.mac_voices()] == ["Amélie", "Eddy (Français (France))", "Eddy (Français (Canada))", "Thomas"]  # French only, no duplicate
got = {v["id"]: v["name"] for v in voices.listing()}
assert got["kokoro"].startswith("Siwis") and got["say:Thomas"] == "Thomas, France (Mac)" and got["say:Eddy (Français (Canada))"] == "Eddy, Canada (Mac)"
assert "say:Alex" not in got

voices.FILE = Path(tempfile.mkdtemp()) / "voice"
assert voices.current() == "kokoro"  # nothing chosen yet
voices.choose("say:Thomas")
assert voices.current() == "say:Thomas" and oct(voices.FILE.stat().st_mode & 0o777) == "0o600"
for bad in ("say:Alex", "say:; rm -rf ~", "", None):
    try:
        voices.choose(bad)
        raise SystemExit(f"accepted {bad!r}")
    except ValueError:
        pass
assert voices.current() == "say:Thomas"  # a refused choice changes nothing
voices.FILE.write_text("say:Gone")  # a voice that was removed from the Mac: back to the default
assert voices.current() == "kokoro"

# the text goes in on stdin, never on the command line (a text starting with "-" or holding shell characters is only speech)
calls.clear()
voices.tempfile.TemporaryDirectory = lambda: type("D", (), {"__enter__": lambda s: tempfile.mkdtemp(), "__exit__": lambda s, *a: None})()
real_read = Path.read_bytes
Path.read_bytes = lambda self: b"RIFFwav"
assert voices.say_wav("-v evil; $(x)", "Thomas") == b"RIFFwav"
cmd, k = calls[0]
assert cmd[:3] == ["say", "-v", "Thomas"] and "-v evil; $(x)" not in cmd and k["input"] == "-v evil; $(x)" and "-f" in cmd and cmd[-1] == "-"
Path.read_bytes = real_read
print("voices ok")
