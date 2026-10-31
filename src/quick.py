"""A Haiku process kept alive between questions: a fresh `claude -p` costs 8-10 s of startup, a warm one answers in about 3 s."""
import json
import subprocess
import threading

CMD = ["claude", "-p", "--model", "haiku", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
       "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}', "--tools", "", "--no-session-persistence",
       "--setting-sources", "", "--disable-slash-commands"]
MAX_TURNS = 15  # the process remembers every turn: restart it now and then so the context stays small


class AnswerError(RuntimeError):
    """The model answered with an error. Not an OSError: the process is fine, asking again would only repeat it."""


class Quick:
    def __init__(self, cwd, cmd=CMD, timeout=60):
        self.cwd, self.cmd, self.timeout, self.proc, self.turns, self.lock = cwd, cmd, timeout, None, 0, threading.Lock()

    def _start(self):
        self.proc = subprocess.Popen(self.cmd, cwd=self.cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, text=True)
        self.turns = 0

    def ask(self, prompt):
        with self.lock:
            for attempt in (1, 2):  # a dead process (crash, CLI update) is restarted once
                try:
                    if not self.proc or self.proc.poll() is not None or self.turns >= MAX_TURNS:
                        self.close()
                        self._start()
                    self.proc.stdin.write(json.dumps({"type": "user", "message": {"role": "user", "content": prompt}}) + "\n")
                    self.proc.stdin.flush()
                    stuck = threading.Timer(self.timeout, self.proc.kill)  # a hung process would hold the lock, and every later question, forever
                    stuck.start()
                    try:
                        for line in self.proc.stdout:
                            e = json.loads(line)
                            if e.get("type") == "result":
                                self.turns += 1
                                text = e.get("result") or ""
                                if self.turns >= MAX_TURNS:  # replaced now, while nobody waits: the CLI takes 8-10 s to start, and the next question would pay for it
                                    self.close()
                                    self._start()
                                if e.get("is_error"):  # an expired login or a bad model come back as a "success" whose text is the error: never an answer
                                    raise AnswerError(text or "Haiku a échoué")
                                return text
                    finally:
                        stuck.cancel()
                    raise OSError("quick process closed")
                except (OSError, ValueError):
                    self.close()
                    if attempt == 2:
                        raise

    def close(self):
        if self.proc and self.proc.poll() is None:
            self.proc.kill()
        self.proc = None
