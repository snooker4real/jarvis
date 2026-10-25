import re
import subprocess
from pathlib import Path

html = (Path(__file__).parent / "web" / "index.html").read_text()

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
print("web ok")
