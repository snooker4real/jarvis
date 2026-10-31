// Obsidian shows the very same dashboard as the web app: the view is an iframe on the local Jarvis server (server.py).
const { Plugin, ItemView, Notice, Platform, requestUrl } = require("obsidian");

// shortcut: phone URL is a placeholder that setup.sh replaces with $JARVIS_PHONE_URL (your Tailscale HTTPS name); make it a setting if it changes.
const API = Platform.isMobile ? "https://YOUR-MAC.your-tailnet.ts.net" : "http://127.0.0.1:8765";
// shortcut: same for the secret token (setup.sh copies it from ~/.jarvis-token); the phone needs it, the Mac does not.
const TOKEN = "YOUR-TOKEN";
const VIEW = "jarvis-view";

async function api(path, body) {
  const res = await requestUrl({
    url: API + path,
    method: body === undefined ? "GET" : "POST",
    headers: { "X-Jarvis": TOKEN },
    contentType: "application/json",
    body,
    throw: false,
  });
  return res.json;
}

const NS = "http://www.w3.org/2000/svg";
function svgEl(tag, attrs, text) {
  const e = document.createElementNS(NS, tag);
  for (const k in attrs) e.setAttribute(k, attrs[k]);
  if (text != null) e.textContent = text;
  return e;
}

// ```chart blocks come from an LLM: validate the spec and only set text via textContent.
function drawChart(spec) {
  const { type, title, labels, values } = spec || {};
  if (!["bar", "line"].includes(type) || !Array.isArray(labels) || !Array.isArray(values)
      || labels.length !== values.length || labels.length < 1 || labels.length > 12
      || !values.every((v) => Number.isFinite(v))) return null;
  const W = 480, H = 220, L = 40, B = 40, T = 28, max = Math.max(...values, 1);
  const muted = "fill:var(--text-muted);font:10px sans-serif";
  const svg = svgEl("svg", { viewBox: `0 0 ${W} ${H}`, style: "width:100%;max-width:520px;height:auto" });
  svg.append(svgEl("text", { x: L, y: 16, style: "fill:var(--text-normal);font:12px sans-serif" }, String(title || "")));
  svg.append(svgEl("line", { x1: L, y1: H - B, x2: W - 8, y2: H - B, style: "stroke:var(--background-modifier-border)" }));
  svg.append(svgEl("text", { x: 4, y: T + 4, style: muted }, String(max)), svgEl("text", { x: 4, y: H - B, style: muted }, "0"));
  const step = (W - L - 8) / labels.length, y = (v) => H - B - (v / max) * (H - B - T);
  const pts = values.map((v, i) => [L + step * i + step / 2, y(v)]);
  const accent = "var(--interactive-accent)";
  if (type === "bar") pts.forEach(([x, py]) => svg.append(svgEl("rect", { x: x - step * 0.3, y: py, width: step * 0.6, height: H - B - py, style: `fill:${accent}` })));
  else svg.append(svgEl("polyline", { points: pts.map((p) => p.join(",")).join(" "), style: `fill:none;stroke:${accent};stroke-width:2` }));
  labels.forEach((l, i) => svg.append(svgEl("text", { x: pts[i][0], y: H - B + 14, "text-anchor": "middle", style: muted }, String(l).slice(0, 10))));
  return svg;
}

class JarvisView extends ItemView {
  getViewType() { return VIEW; }
  getDisplayText() { return "Jarvis"; }
  getIcon() { return "mic"; }

  async onOpen() {
    const root = this.contentEl;
    root.empty();
    root.addClass("jarvis-view");
    this.frame = root.createEl("iframe", { attr: { src: API + "/?token=" + TOKEN, allow: "microphone; camera; autoplay", title: "Jarvis" } });
    this.frame.addEventListener("load", () => { this.loaded = true; });
  }

  talk() { this.frame.contentWindow?.postMessage({ jarvis: "toggleMic" }, API); }
}

module.exports = class JarvisPlugin extends Plugin {
  async onload() {
    this.registerView(VIEW, (leaf) => new JarvisView(leaf));
    this.registerMarkdownCodeBlockProcessor("chart", (src, el) => {
      let svg = null;
      try { svg = drawChart(JSON.parse(src)); } catch (e) { /* bad JSON */ }
      if (svg) el.appendChild(svg); else el.setText("Graphique invalide");
    });
    // Jarvis tells you when a job ends; jobs finished before the plugin loaded are not announced.
    this.seen = new Set();
    this.firstPoll = true;
    this.registerInterval(window.setInterval(() => this.poll(), 3000));
    this.addRibbonIcon("mic", "Jarvis", () => this.openView());
    this.addCommand({ id: "open", name: "Ouvrir le dashboard", callback: () => this.openView() });
    this.addCommand({
      id: "talk",
      name: "Parler à Jarvis",
      hotkeys: [{ modifiers: ["Ctrl", "Alt"], key: "j" }],
      callback: () => this.talk(),
    });
  }

  async openView() {
    let leaf = this.app.workspace.getLeavesOfType(VIEW)[0];
    if (!leaf) { leaf = this.app.workspace.getLeaf("tab"); await leaf.setViewState({ type: VIEW, active: true }); }
    this.app.workspace.revealLeaf(leaf);
    return leaf.view;
  }

  async talk() {
    const v = await this.openView();
    if (!v.loaded) await new Promise((r) => v.frame.addEventListener("load", r, { once: true }));
    v.talk();
  }

  // The open dashboard announces jobs itself; this only covers the times it is closed.
  async poll() {
    let jobs;
    try { jobs = await api("/api/jobs"); } catch (e) { return; }
    const open = this.app.workspace.getLeavesOfType(VIEW).length > 0;
    for (const j of jobs) {
      if (j.status === "running" || this.seen.has(j.id)) continue;
      this.seen.add(j.id);
      if (this.firstPoll || open) continue;
      const res = await api("/api/say", JSON.stringify({ job: j.id }));
      if (!res.say) continue;
      new Notice(res.say);
      if (res.audio) new Audio("data:audio/wav;base64," + res.audio).play().catch(() => {}); // meeting mode sends no audio; autoplay refused: the notice still shows
    }
    this.firstPoll = false;
  }
};
