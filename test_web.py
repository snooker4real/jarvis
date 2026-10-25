import re
from pathlib import Path

html = (Path(__file__).parent / "web" / "index.html").read_text()

# a report is LLM text built from untrusted mail: whatever the browser would fetch by itself must be stripped before it is shown
cfg = re.search(r"const SAFE = \{(.*?)\n\};", html, re.S).group(1)
for tag in ("img", "picture", "source", "video", "audio", "style", "form"):
    assert f'"{tag}"' in cfg.split("FORBID_ATTR")[0], tag
for attr in ("style", "srcset", "poster"):
    assert f'"{attr}"' in cfg.split("FORBID_ATTR")[1], attr
assert html.count("DOMPurify.sanitize(") == 1 and "DOMPurify.sanitize(marked.parse(part), SAFE)" in html  # no second, unconfigured call
print("web ok")
