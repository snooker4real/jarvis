import os
import re
import subprocess
import tempfile
from pathlib import Path

root = Path(__file__).parent.parent
out = tempfile.mkdtemp()
env = {**os.environ, "LAUNCH_DIR": out, "JARVIS_HOST": "jarvis-test.ts.net", "JARVIS_APP_DIRS": "/Volumes/A & B/Apps", "PATH": "/opt/x & y/bin:" + os.environ["PATH"]}
r = subprocess.run(["./scripts/install-services.sh", "--no-load"], cwd=root, env=env, capture_output=True, text=True)
assert r.returncode == 0, r.stderr

for name in ("server", "ears", "open", "backup", "clean"):
    f = Path(out, f"com.jarvis.{name}.plist")
    text = f.read_text()
    assert not re.search(r"__[A-Z_]+__", text), f"{name}: a placeholder is left"
    assert subprocess.run(["plutil", "-lint", str(f)], capture_output=True).returncode == 0  # valid even with an "&" in the PATH and a folder name
server = Path(out, "com.jarvis.server.plist").read_text()
assert str(root) in server and "jarvis-test.ts.net" in server and "/Volumes/A &amp; B/Apps" in server and "/opt/x &amp; y/bin" in server
assert "<string>src/server.py</string>" in server and "<string>src/ears.py</string>" in Path(out, "com.jarvis.ears.plist").read_text()  # the moved entry points
assert "<key>KeepAlive</key><true/>" in server and "jarvis.log" in server
assert "<string>-1</string>" in Path(out, "com.jarvis.ears.plist").read_text()  # no microphone given: the default one, never an empty string (int("") would crash ears.py)

assert "<string>%s/scripts/backup-db.sh</string>" % root in Path(out, "com.jarvis.backup.plist").read_text() and "StartCalendarInterval" in Path(out, "com.jarvis.backup.plist").read_text()

clean = Path(out, "com.jarvis.clean.plist").read_text()
assert "%s/scripts/clean-mac.sh</string><string>--if-over</string><string>95</string>" % root in clean and "<key>StartInterval</key><integer>1800</integer>" in clean
quiet = subprocess.run(["./scripts/clean-mac.sh", "--if-over", "101"], cwd=root, capture_output=True, text=True)  # a disk is never over 101 %: nothing runs, nothing is printed
assert quiet.returncode == 0 and quiet.stdout == "", quiet
assert subprocess.run(["./scripts/clean-mac.sh", "--if-over"], cwd=root, capture_output=True).returncode != 0  # no threshold: an error, not a silent clean

# nothing personal in the templates: no real host, no home folder
for f in (root / "launchd").glob("*.example"):
    assert "ts.net" not in f.read_text() and "/Users/" not in f.read_text(), f

# loading retries when launchd says "Input/output error" right after a bootout, and gives up with an error after 5 tries
script = (root / "scripts" / "install-services.sh").read_text()
assert "for try in 1 2 3 4 5" in script and 'launchctl bootstrap' in script and "exit 1" in script
print("launchd ok")
