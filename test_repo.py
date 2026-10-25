import re
from pathlib import Path

root = Path(__file__).parent
name = lambda line: re.split(r"[=<>\[ ;#]", line.strip(), maxsplit=1)[0].lower().replace("_", "-")

# setup.sh installs the pinned versions, and the lock covers everything requirements.txt asks for
assert "pip install -q -r requirements.lock" in (root / "setup.sh").read_text()
lock = [l for l in (root / "requirements.lock").read_text().splitlines() if l and not l.startswith("#")]
assert all("==" in l for l in lock), "every line of the lock is an exact version"
wanted = {name(l) for l in (root / "requirements.txt").read_text().splitlines() if l.strip() and not l.startswith("#")}
assert wanted <= {name(l) for l in lock}, wanted - {name(l) for l in lock}

# one command runs every test, and it really fails when one fails
import subprocess, tempfile, shutil
tmp = Path(tempfile.mkdtemp())
shutil.copy(root / "run_tests.sh", tmp)
(tmp / "test_a.py").write_text("print('a ok')\n")
assert subprocess.run(["./run_tests.sh"], cwd=tmp, capture_output=True).returncode == 0
(tmp / "test_b.py").write_text("raise SystemExit('boom')\n")
r = subprocess.run(["./run_tests.sh"], cwd=tmp, capture_output=True, text=True)
assert r.returncode == 1 and "test_b.py: FAILED" in r.stdout and "test_a.py: a ok" in r.stdout

# every image the README shows exists, and the themes it lists are the ones the page has
readme = (root / "README.md").read_text()
for img in re.findall(r"docs/[\w/.-]+\.png", readme):
    assert (root / img).is_file(), img
themes = re.findall(r"^  ([\wéèêîôûàç]+): \{ ui:", (root / "web" / "index.html").read_text(), re.M)
assert len(themes) == 8 and all(f"**{t}**" in readme for t in themes), themes
print("repo ok")
