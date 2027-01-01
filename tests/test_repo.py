import re
from pathlib import Path

root = Path(__file__).parent.parent
name = lambda line: re.split(r"[=<>\[ ;#]", line.strip(), maxsplit=1)[0].lower().replace("_", "-")

# setup.sh installs the pinned versions, and the lock covers everything requirements.txt asks for
assert "pip install -q -r requirements-lock.txt" in (root / "scripts" / "setup.sh").read_text()
lock = [l for l in (root / "requirements-lock.txt").read_text().splitlines() if l and not l.startswith("#")]
assert all("==" in l for l in lock), "every line of the lock is an exact version"
wanted = {name(l) for l in (root / "requirements.txt").read_text().splitlines() if l.strip() and not l.startswith("#")}
assert wanted <= {name(l) for l in lock}, wanted - {name(l) for l in lock}

# one command runs every test, from any folder, and it really fails when one fails
import subprocess, tempfile, shutil
tmp = Path(tempfile.mkdtemp())
(tmp / "scripts").mkdir(); (tmp / "tests").mkdir()
shutil.copy(root / "scripts" / "run_tests.sh", tmp / "scripts")
(tmp / "tests" / "test_a.py").write_text("print('a ok')\n")
assert subprocess.run([str(tmp / "scripts" / "run_tests.sh")], cwd="/", capture_output=True).returncode == 0
(tmp / "tests" / "test_b.py").write_text("raise SystemExit('boom')\n")
r = subprocess.run([str(tmp / "scripts" / "run_tests.sh")], cwd="/", capture_output=True, text=True)
assert r.returncode == 1 and "test_b.py: FAILED" in r.stdout and "test_a.py: a ok" in r.stdout

# the repo root stays tidy: code lives in src/, tests in tests/, shell scripts in scripts/
tracked = subprocess.run(["git", "ls-files"], cwd=root, capture_output=True, text=True).stdout.split()
loose = [f for f in tracked if "/" not in f and f.endswith((".py", ".sh", ".swift"))]
assert not loose, loose
assert all(f.startswith("src/") for f in tracked if f.endswith(".py") and not f.startswith("tests/"))

# the camera panel's hand tracker is pinned by hash, downloaded by setup.sh and kept out of git; the Obsidian iframe may use the camera
setup = (root / "scripts" / "setup.sh").read_text()
pinned = [l.split() for l in (root / "scripts" / "mediapipe.sha256").read_text().splitlines()]
assert [name for _, name in pinned] == ["vision_bundle.mjs", "wasm/vision_wasm_internal.js", "wasm/vision_wasm_internal.wasm", "gesture_recognizer.task"]
assert all(re.fullmatch(r"[0-9a-f]{64}", h) for h, _ in pinned) and all(name in setup for _, name in pinned if "/" not in name or name.endswith(".js"))
assert "shasum -a 256 -c ../../scripts/mediapipe.sha256" in setup and "web/mediapipe/" in (root / ".gitignore").read_text().splitlines()
assert 'allow: "microphone; camera; autoplay"' in (root / "obsidian-plugin" / "main.js").read_text()

# every image the README shows exists, and the themes it lists are the ones the page has
readme = (root / "README.md").read_text()
for img in re.findall(r"docs/[\w/.-]+\.png", readme):
    assert (root / img).is_file(), img
themes = re.findall(r"^  ([\wéèêîôûàç]+): \{ ui:", (root / "web" / "index.html").read_text(), re.M)
assert len(themes) == 8 and all(f"**{t}**" in readme for t in themes), themes
# maintenance stays reproducible: one semver, CI installs/audits the lock, Dependabot watches Python and Actions
version = (root / "VERSION").read_text().strip()
assert re.fullmatch(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)", version), version
assert f"**Version {version}**" in readme
ci = (root / ".github" / "workflows" / "ci.yml").read_text()
# ci.yml still names requirements.lock (workflow edits need the workflows permission);
# requirements.lock is a byte-identical mirror of the Dependabot-visible lock until ci.yml is updated
assert "requirements.lock" in ci or "requirements-lock.txt" in ci
dependabot = (root / ".github" / "dependabot.yml").read_text()
assert "package-ecosystem: pip" in dependabot and "package-ecosystem: github-actions" in dependabot

# Dependabot-visible lock name and clean refresh procedure
assert (root / "requirements.lock").read_bytes() == (root / "requirements-lock.txt").read_bytes(), "lock mirror drifted"
assert "clean environment" in readme and "exact `name==version` pin" in readme
print("repo ok")
