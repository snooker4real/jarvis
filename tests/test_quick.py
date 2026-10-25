import sys
from quick import Quick

# fake "claude": answers every stream-json line with a result event, dies on "crash"
FAKE = [sys.executable, "-u", "-c", """
import json, sys, time
for line in sys.stdin:
    q = json.loads(line)["message"]["content"]
    if q == "crash": sys.exit(1)
    if q == "hang": time.sleep(60)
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

# a process that stops answering is killed, the question fails, and the next one is not stuck behind it
import time
slow = Quick(".", FAKE, timeout=1)
t0 = time.time()
try:
    slow.ask("hang")
    raise SystemExit("should have failed")
except OSError:
    pass
assert time.time() - t0 < 8 and slow.ask("after") == "re:after"
slow.close()
print("quick ok")
