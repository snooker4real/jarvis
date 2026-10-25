import json
import re
import subprocess
from pathlib import Path

html = (Path(__file__).parent.parent / "web" / "index.html").read_text()

# a report is LLM text built from untrusted mail: whatever the browser would fetch by itself must be stripped before it is shown
cfg = re.search(r"const SAFE = \{(.*?)\n\};", html, re.S).group(1)
for tag in ("img", "picture", "source", "video", "audio", "style", "form"):
    assert f'"{tag}"' in cfg.split("FORBID_ATTR")[0], tag
for attr in ("style", "srcset", "poster"):
    assert f'"{attr}"' in cfg.split("FORBID_ATTR")[1], attr
assert html.count("DOMPurify.sanitize(") == 1 and "DOMPurify.sanitize(marked.parse(part), SAFE)" in html  # no second, unconfigured call

# a failed request must not freeze the page or end a hands-free session: run the real send() with stubs
src = re.search(r"async function send\(.*?\n\}\n", html, re.S).group(0)
js = f"""
const assert = require("assert");
const box = {{ textContent: "" }}, $ = () => box;
let got = null, boom = false;
const answer = async (res, spoken) => {{ if (boom) throw new Error("render"); got = [res, spoken]; }};
{src}
(async () => {{
  assert.strictEqual(await send(Promise.resolve({{ say: "x" }}), true), true);
  assert.deepStrictEqual(got, [{{ say: "x" }}, true]);
  assert.strictEqual(await send(Promise.reject(new Error("offline")), true), false);  // fetch failed
  assert.match(box.textContent, /ne répond pas/);
  box.textContent = ""; boom = true;
  assert.strictEqual(await send(Promise.resolve({{}}), false), false);  // answer() itself failed
  assert.match(box.textContent, /ne répond pas/);
}})();
"""
r = subprocess.run(["node", "-e", js], capture_output=True, text=True)
assert r.returncode == 0, r.stderr
# every place that sends a request to Jarvis goes through send(); none of them may bypass it
assert not re.search(r"answer\((?:await post|r,)", html), "a call site bypasses send()"
assert len(re.findall(r"\bsend\(post\(", html)) == 3  # typed text, push-to-talk, hands-free

# third-party scripts only run if their bytes match the pinned hash
for tag in re.findall(r"<script [^>]*src=\"https://[^>]*>", html):
    assert re.search(r'integrity="sha384-[A-Za-z0-9+/=]{64}"', tag) and 'crossorigin="anonymous"' in tag, tag

# reports are fetched when a job finishes, on demand, or every 30 s: never on each 3 s tick
src = re.search(r"const outState = .*?\n\}\n", html, re.S).group(0)
r = subprocess.run(["node", "-e", f"""
const assert = require("assert");
{src}
const run = (id) => ({{ id, status: "running" }}), done = (id) => ({{ id, status: "done" }});
assert.strictEqual(needOutputs([run("a")], 0, false), true);          // first load
assert.strictEqual(needOutputs([run("a")], 3000, false), false);      // quiet tick: no download
assert.strictEqual(needOutputs([done("a")], 6000, false), true);      // a job just finished
assert.strictEqual(needOutputs([done("a")], 9000, false), false);
assert.strictEqual(needOutputs([done("a")], 9100, true), true);       // asked for (after a reply)
assert.strictEqual(needOutputs([done("a")], 9100 + 31000, false), true); // the 30 s safety net
"""], capture_output=True, text=True)
assert r.returncode == 0, r.stderr

# the Maison message is given to home() so the panel rebuild cannot wipe it
assert 'home(r.say || r.error || "")' in html and "box.lastChild.textContent = say" in html

# the token from the phone URL is remembered, then removed from the address bar; if it cannot be remembered it stays there
src = re.search(r'let T = "1";.*?\n\} catch.*?\n', html, re.S).group(0)
def run_token(search, stored, storage_ok=True):
    js = f"""
const assert = require("assert");
const calls = [], store = {json.dumps(stored)};
const location = {{ search: {json.dumps(search)}, pathname: "/" }};
const localStorage = {{ getItem: (k) => store[k] ?? null, setItem: (k, v) => {{ if (!{json.dumps(storage_ok)}) throw new Error("blocked"); store[k] = v; }} }};
const history = {{ replaceState: (...a) => calls.push(a) }};
{src}
console.log(JSON.stringify({{ T, calls, store }}));
"""
    r = subprocess.run(["node", "-e", js], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)
a = run_token("?token=abc", {})
assert a["T"] == "abc" and a["store"]["jarvis-token"] == "abc" and a["calls"] == [[None, "", "/"]]  # remembered, then cleaned
b = run_token("", {"jarvis-token": "old"})
assert b["T"] == "old" and b["calls"] == []  # nothing in the address: nothing to clean
c = run_token("?token=abc", {}, storage_ok=False)
assert c["T"] == "abc" and c["calls"] == []  # not remembered: the address keeps it, or the next reload would lose it

# the devices panel: asked once at load and every 2 minutes (the server scans every 45), and a click on "Scanner" posts a forced scan
assert 'id="net"' in html and "devices(); setInterval(devices, 120000);" in html
assert 'get("/api/network")' in html and 'post("/api/network", "{}")' in html and html.count("/api/network") == 2
assert 'button.onclick = () => devices(true)' in html
print("web ok")
