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
assert 'id="clean-btn"' in html and 'post("/api/clean", "{}")' in html  # the Nettoyer button
assert 'KEY = "jarvis-layout"' in html and "resize:vertical" not in html and "max-height:175px" not in html and 'class="grip"' not in html  # the grips are added by the script, one per movable panel
assert ".center { position:sticky; top:14px; align-self:start;" in html  # on a computer the whole centre column is pinned, so no panel scrolls over the orb
# the security panel: asked at load and every 5 minutes, the button posts a fresh check; the list of macOS's own listeners lives only in security.py
assert "security(); setInterval(security, 60000);" in html and 'get("/api/security")' in html and 'post("/api/security", "{}")' in html and html.count("/api/security") == 2
assert "SYSTEM_LISTENERS" not in html
assert 'row("Capture réseau (tshark)", s.capture && s.capture.running ? true : null' in html  # the row says whether tshark runs, or why not
# the brain graph: the real forceLayout() on two triangles and an orphan. Linked notes end up closer than unlinked ones, everything stays inside the
# picture, and awkward inputs (nothing, one note, links to unknown notes, many notes on one spot) neither crash nor give NaN
src = re.search(r"function forceLayout\(.*?\n\}\n", html, re.S).group(0)
r = subprocess.run(["node", "-e", src + """
const assert = require("assert");
const settle = (lay) => { let t = 0.1; for (let i = 0; i < 400; i++) { lay.step(t); t *= 0.97; } return lay; };
const ids = ["a", "b", "c", "d", "e", "f", "lonely"], nodes = ids.map((id) => ({ id }));
const lay = settle(forceLayout(nodes, [["a", "b"], ["b", "c"], ["a", "c"], ["d", "e"], ["e", "f"], ["d", "f"], ["a", "ghost"]]));
const dist = (i, j) => Math.hypot(lay.x[i] - lay.x[j], lay.y[i] - lay.y[j]);
const mean = (l) => l.reduce((s, v) => s + v, 0) / l.length;
const inside = mean([dist(0, 1), dist(1, 2), dist(0, 2), dist(3, 4), dist(4, 5), dist(3, 5)]);
const between = mean([0, 1, 2].flatMap((i) => [3, 4, 5].map((j) => dist(i, j))));
assert(inside < between * 0.7, `linked ${inside} vs unlinked ${between}`);
assert([...lay.x, ...lay.y].every((v) => Number.isFinite(v) && Math.abs(v) <= 1));
assert(Math.min(...[0, 1, 2, 3, 4, 5].map((i) => dist(6, i))) > 0.05);  // the unlinked note sits on nobody
const again = settle(forceLayout(nodes, [["a", "b"]]));  // the same vault always settles the same way
assert.deepStrictEqual([...again.x], [...settle(forceLayout(nodes, [["a", "b"]])).x]);
for (const [n, l] of [[[], []], [[{ id: "x" }], []], [[{ id: "x" }, { id: "y" }], [["x", "nobody"]]]]) {
  const e = settle(forceLayout(n, l)); assert([...e.x, ...e.y].every(Number.isFinite));
}
const pile = forceLayout([{ id: "p" }, { id: "q" }], []); pile.x[0] = pile.x[1] = 1; pile.y[0] = pile.y[1] = 1;  // pinned on the same corner
settle(pile); assert(Math.hypot(pile.x[0] - pile.x[1], pile.y[0] - pile.y[1]) > 0.05);
"""], capture_output=True, text=True)
assert r.returncode == 0, r.stderr
# the big brain dialog: three fixed layouts and the turning sphere, the real functions on a small vault. Every note gets a place inside the picture,
# the same vault always gives the same picture, notes of one folder sit together, and empty or one-note vaults do not crash
src = ""
for name in ("brainGroup", "brainOrder"):
    src += re.search(r"const " + name + r" = .*?\n", html).group(0)
for name in ("groupLayout", "ringLayout", "sphereLayout", "sphereTurn"):
    src += re.search(r"function " + name + r"\(.*?\n\}\n", html, re.S).group(0)
r = subprocess.run(["node", "-e", src + """
const assert = require("assert");
const nodes = [["wiki/moi/a", 3], ["wiki/moi/b", 1], ["wiki/c", 2], ["raw/d", 0], ["raw/e", 5], ["outputs/f", 1]].map(([id, n]) => ({ id, n }));
assert.strictEqual(brainGroup(nodes[0]), "wiki/moi"); assert.strictEqual(brainGroup(nodes[3]), "raw");
for (const lay of [groupLayout(nodes), ringLayout(nodes), sphereLayout(nodes), sphereTurn(sphereLayout(nodes), 1.3)]) {
  assert.strictEqual(lay.x.length, 6); assert.strictEqual(lay.y.length, 6);
  assert([...lay.x, ...lay.y].every((v) => Number.isFinite(v) && Math.abs(v) <= 1), "inside the picture");
}
assert.deepStrictEqual(groupLayout(nodes), groupLayout(nodes));  // nothing random
const gl = groupLayout(nodes), d = (i, j) => Math.hypot(gl.x[i] - gl.x[j], gl.y[i] - gl.y[j]);
assert(d(0, 1) < d(0, 3) && d(3, 4) < d(3, 5), "one folder, one cluster");
assert.deepStrictEqual(gl.labels.map((l) => l.text).sort(), ["outputs", "raw", "wiki", "wiki/moi"]);
const ring = ringLayout(nodes); assert(nodes.every((_, i) => Math.abs(Math.hypot(ring.x[i], ring.y[i]) - 0.9) < 1e-9), "on a circle");
const sph = sphereLayout(nodes); assert(nodes.every((_, i) => Math.abs(Math.hypot(sph.x[i], sph.y[i], sph.z[i]) - 1) < 1e-9), "on a sphere");
const half = sphereTurn(sph, Math.PI); assert(nodes.every((_, i) => Math.abs(half.z[i] + sph.z[i]) < 1e-9), "after half a turn the near side is the far side");
for (const n of [[], [{ id: "x/y", n: 0 }]]) for (const f of [groupLayout, ringLayout, sphereLayout]) { const l = f(n); assert([...l.x, ...l.y].every(Number.isFinite)); }
"""], capture_output=True, text=True)
assert r.returncode == 0, r.stderr
# the dialog is opened by its button only, has one tab per view, and the sphere stops turning when it closes (Escape included)
assert 'id="brain-dlg"' in html and '$("brain-big-btn").onclick' in html and 'for (const v of Object.keys(VIEWS))' in html and '$("brain-dlg").onclose = () => cancelAnimationFrame(brain.spin)' in html
assert html.count("prefers-reduced-motion: reduce") >= 3 and 'brain.view !== "cristal"' in html
# motion/radius tokens keep the HUD coherent; reduced-motion also neutralises transitions and smooth scrolling
assert all(token in html for token in ("--radius:", "--radius-pill:", "--motion-fast:", "--motion:", "--motion-slow:", "--ease:"))
assert "transition-duration:.01ms !important" in html and "transition-delay:0s !important" in html and "animation-delay:0s !important" in html and "scroll-behavior:auto !important" in html
# the panel is loaded at start and every 5 minutes, asks one route, and draws names with fillText (never as HTML: note names are not ours)
assert "brainLoad(); setInterval(brainLoad, 300000);" in html and html.count("/api/brain") == 1
assert "innerHTML" not in html.split("function brainDraw")[1].split("// Your useful links")[0]
# the alerts panel sits under the stage, shows the live verdict and the last security alerts, and writes them as text (names and paths are not ours)
assert html.index('id="alerts-panel"') > html.index('id="stage"') and 'a.kind === "security"' in html and "innerHTML" not in html.split("function alerts(")[1].split("security(); setInterval")[0]
assert 'row("Sorties inhabituelles", s.unusual ? !s.unusual.length : null' in html  # the connections row reads the server's own verdict, no second rule in the page
# writing in the air: the hand tracker is a pinned version, the camera is opened only by the button and every track stops with it
# the tracker comes from Jarvis itself, never from a CDN (a script imported there would run with the phone token in reach), and falls back to the CPU
assert 'const VISION = "/mediapipe";' in html and "jsdelivr" not in html and "storage.googleapis.com" not in html
assert 'make("GPU").catch(() => make("CPU"))' in html
assert html.count("getUserMedia({ video") == 1 and '$("air-on").onclick = airToggle;' in html
assert "stream.getTracks().forEach((t) => t.stop())" in html and html.count("/api/letter") == 1
# the camera opens in a modal dialog (above the page, Escape closes it) and every way of closing it turns the camera off
assert '<dialog id="air-dlg"' in html and "dlg.showModal()" in html and '$("air-dlg").onclose = () => air?.stop();' in html
assert 'if (!dlg.open) { stream.getTracks().forEach' in html  # closed while the model was still loading: the camera must not stay on
# a flickering label must not move the pen: run the real penFilter() on a noisy sequence
src = re.search(r"function penFilter\(.*?\n\}\n", html, re.S).group(0)
r = subprocess.run(["node", "-e", src + """
const assert = require("assert");
const run = (bits, f = penFilter()) => [...bits].map((b) => +f(b === "1")).join("");
assert.strictEqual(run("0101010101"), "0000000000");  // a label flashing on and off never puts the pen down
assert.strictEqual(run("1110000000"), "0011111000");  // down at the 3rd picture, up at the 5th miss
assert.strictEqual(run("11101110111"), "00111111111");  // one missed picture inside a stroke does not lift the pen
assert.strictEqual(run("1110100001"), "0011111111");  // four misses are still not enough to lift it
assert.strictEqual(run("11"), "00");  // two pictures are a twitch
"""], capture_output=True, text=True)
assert r.returncode == 0, r.stderr
# reading a text held up to the camera: one photo, sent once, in the same queue as the letters; the button is off unless the camera is on
assert html.count("/api/read") == 1 and 'post("/api/read", JSON.stringify({ image }))' in html and "queue = queue.then(() => post(\"/api/read\"" in html
assert '$("air-read").disabled = true;\n  dlg.showModal();' in html and "btn.disabled = !air" in html
# the pen is the trained gesture "Pointing_Up", nothing else: a hand-made rule on joint positions took a fist for a raised finger
assert 'filter(seenGesture?.categoryName === "Pointing_Up" && seenGesture.score >= MIN_SCORE)' in html and "fingerOut" not in html

# the graphs are filled from the history database before the first live sample: run the real addLive() with stubs
src = re.search(r"let histMinute = null, live = null;\nfunction addLive\(\) \{.*?\n\}\n", html, re.S).group(0)
r = subprocess.run(["node", "-e", f"""
const assert = require("assert");
const hist = {{ cpu: [1, 2, 3], net: [10, 20, 30] }};
{src}
const T = 60000 * 1000;
Date.now = () => T;
live = {{ cpu: 50, net: 500 }}; addLive();                       // first live value of a new minute: a new point
assert.deepStrictEqual(hist.cpu, [1, 2, 3, 50]);
Date.now = () => T + 2000; live = {{ cpu: 60, net: 600 }}; addLive();  // 2 s later, same minute: the last point follows
assert.deepStrictEqual(hist.cpu, [1, 2, 3, 60]); assert.deepStrictEqual(hist.net, [10, 20, 30, 600]);
Date.now = () => T + 61000; addLive();                           // next minute: one more point
assert.strictEqual(hist.cpu.length, 5);
for (let i = 0; i < 100; i++) {{ Date.now = () => T + 120000 + i * 60000; addLive(); }}
assert.strictEqual(hist.cpu.length, 60);                         // an hour at most
hist.cpu.length = 0; hist.net.length = 0; histMinute = null; live = {{ cpu: 5, net: 5 }}; addLive();
assert.deepStrictEqual(hist.cpu, [5]);                           // no database: the graph starts from live values, as before
"""], capture_output=True, text=True)
assert r.returncode == 0, r.stderr
# the graphs have axes (minutes ago on x, a written scale on y), one scale each, and a readout under the pointer; the network top is a round number
src = re.search(r"const NET_STEPS = .*?\nconst niceMax = [^\n]*\n", html, re.S).group(0)
r = subprocess.run(["node", "-e", src + """
const assert = require("assert");
assert.strictEqual(niceMax(0), 102400); assert.strictEqual(niceMax(90000), 102400);   // quiet: 100 Ko/s at the top
assert.strictEqual(niceMax(100000), 204800);                                           // 10 % headroom: a peak never sits on the frame
assert.strictEqual(niceMax(3e6), 5 * 1048576); assert.strictEqual(niceMax(2e12), 2e12); // beyond the table: the value itself
"""], capture_output=True, text=True)
assert r.returncode == 0, r.stderr
assert all(t in html for t in ('"−60 min"', '"−30"', '"maintenant"', "c.onpointermove", "c.onpointerleave", 'series: [["cpu", "CPU", 0], ["ram", "RAM", 1]]', 'series: [["down", "Réception", 0], ["up", "Envoi", 1]]'))
assert "dual" not in html and html.count("g.setLineDash(dash ? [5, 3] : [])") == 1  # a second series is told apart by its dash too, not by colour alone
assert 'get("/api/history/vitals/60")' in html  # asked as soon as the script runs, not after the first status
assert "get(\"/api/links\")" in html and "get(\"/api/logs/\" + id)" in html and 'id="links"' in html

# cancelling a prospect asks first, tells why it failed, and a signed client has no such button
assert "if (!confirm(" in html and 'statut: "annulé"' in html and "Annulation impossible, rien n'est supprimé" in html and 'c.statut !== "signé"' in html
# the voice speaks sentence by sentence (the first one plays while the next is synthesised), a new interrupt() cancels the rest, and the picker lists the voices
src = re.search(r"const sentences = [^\n]*\n", html).group(0)
r = subprocess.run(["node", "-e", src + """
const assert = require("assert");
assert.deepStrictEqual(sentences("Il est dix-neuf heures quinze, monsieur. Vous avez deux événements aujourd'hui."), ["Il est dix-neuf heures quinze, monsieur.", "Vous avez deux événements aujourd'hui."]);
assert.deepStrictEqual(sentences("Oui. Entendu, monsieur !"), ["Oui. Entendu, monsieur !"]);   // a short piece joins the next
assert.deepStrictEqual(sentences("Rien à signaler"), ["Rien à signaler"]);
"""], capture_output=True, text=True)
assert r.returncode == 0, r.stderr
assert "(?<=" not in html  # no look-behind: it is a syntax error on older iPhones and would stop the whole script
assert "if (mine !== epoch) return;" in html and 'get("/api/voices")' in html and 'post("/api/voices"' in html and 'id="voicepick"' in html
assert html.count('post("/api/tts"') == 1  # one speech path: the sentence runner
assert "Annulés, pas de vrais restaurants" in html
print("web ok")
