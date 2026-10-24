import sys
from quick import Quick

# fake "claude": answers every stream-json line with a result event, dies on "crash"
FAKE = [sys.executable, "-u", "-c", """
import json, sys
for line in sys.stdin:
    q = json.loads(line)["message"]["content"]
    if q == "crash": sys.exit(1)
    print(json.dumps({"type": "result", "result": "re:" + q}))
"""]
q = Quick(".", FAKE)
assert q.ask("a") == "re:a" and q.ask("b") == "re:b" and q.turns == 2  # one process, several questions
q.proc.kill(); q.proc.wait()
assert q.ask("c") == "re:c"  # dead process restarted
try:
    q.ask("crash")
    raise SystemExit("should have failed")
except OSError:
    pass
assert q.ask("d") == "re:d"
q.close()
print("quick ok")
