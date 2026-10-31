import sys
from quick import Quick

# fake "claude": answers every stream-json line with a result event, dies on "crash"
FAKE = [sys.executable, "-u", "-c", """
import json, sys, time
for line in sys.stdin:
    q = json.loads(line)["message"]["content"]
    if q == "crash": sys.exit(1)
    if q == "hang": time.sleep(60)
    print(json.dumps({"type": "result", "result": "re:" + q, "is_error": q == "bad"}))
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

# an error the model reports as a result is raised, not returned as an answer, and the process is kept (no pointless restart)
from quick import AnswerError
pid = q.proc.pid
try:
    q.ask("bad")
    raise SystemExit("an error result was returned as an answer")
except AnswerError as e:
    assert "re:bad" in str(e)
assert q.proc.pid == pid and q.ask("e") == "re:e"
q.close()

# after MAX_TURNS the replacement is started right away: the next question finds a process already starting, and the last answer is still returned
import quick
quick.MAX_TURNS = 2
r = Quick(".", FAKE)
assert r.ask("a") == "re:a"
first = r.proc.pid
assert r.ask("b") == "re:b" and r.proc.pid != first and r.proc.poll() is None and r.turns == 0
assert r.ask("c") == "re:c"
r.close()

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
