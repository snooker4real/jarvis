# J.A.R.V.I.S. — a local, voice-first personal assistant for macOS

> *Just A Rather Very Intelligent System.* A French-speaking assistant with a Stark-style HUD, an Obsidian memory vault, fully local speech, and a dry British butler's sense of humour.

**Version 0.1.2** — the canonical version lives in [`VERSION`](VERSION) and follows [Semantic Versioning](https://semver.org/). CI installs the exact dependency set from `requirements-lock.txt`, audits it with `pip-audit`, and Dependabot proposes weekly Python and GitHub Actions updates.

![Dashboard with a morning brief, live system gauges and a chart](docs/dashboard.png)

![Idle state: hologram core wrapped in live CPU / RAM / disk rings](docs/hologram.png)

### Eight themes

Pick one from the chip in the header; the choice is remembered per device.

| | | | |
|:-:|:-:|:-:|:-:|
| ![hud](docs/themes/hud.png)<br>**hud** (default) | ![or](docs/themes/or.png)<br>**or** | ![bleu](docs/themes/bleu.png)<br>**bleu** | ![néon](docs/themes/neon.png)<br>**néon** |
| ![aurore](docs/themes/aurore.png)<br>**aurore** | ![matrice](docs/themes/matrice.png)<br>**matrice** | ![prisme](docs/themes/prisme.png)<br>**prisme** | ![étincelle](docs/themes/etincelle.png)<br>**étincelle** |

### On a phone

<img src="docs/mobile.png" alt="The dashboard on an iPhone-sized screen: the core first, then the panels, with the voice, text and hands-free controls pinned at the bottom" width="320">

*(Screenshots use made-up demo data. The animated GIF backdrops you can drop into `web/orbs/` are not in the repository, so the screenshots show the drawn hologram core that is used when no GIF is present.)*

## What it does

- **Talk to it.** Push-to-talk or a hands-free session. Speech-to-text (faster-whisper) and text-to-speech (Kokoro) both run **locally**; no audio leaves the machine.
- **Hands-free with a wake word.** Open a session and say *"Hey Jarvis, qu'est-ce que j'ai aujourd'hui ?"*. After an answer the conversation stays open for 25 s, so no need to repeat the name. Speak over Jarvis and he stops talking.
- **Meeting mode.** *"Mode silencieux"* (or the chip in the header) switches every device to text-only answers until *"reprends la voix"*. Typed requests get written answers; spoken ones get spoken answers.
- **Fast.** Time, date and calendar questions are answered locally in milliseconds; a warm Haiku process (instead of a fresh `claude -p` each time) answers other questions in about a second; the text shows before the voice is synthesised.
- **Works on a phone.** Responsive layout for small iPhone screens (voice, text and hands-free controls pinned at the bottom, 44 px touch targets); reports open full screen.
- **Looks like a HUD, your way.** Eight colour themes, a hologram core that follows what Jarvis is doing (idle, listening, speaking, working), and an optional animated GIF backdrop per theme.
- **Runs skills.** Markdown skills in the vault (`morning-brief`, `email-recap`, `daily-plan`, `linkedin-post`, `vault-cleanup`, `skill-finder`, `ingest`) are executed by the Claude Code CLI (`claude -p`) with a tight tool allowlist.
- **Remembers.** Everything lives in an Obsidian vault (`raw/`, `wiki/`, `outputs/`); the last six exchanges are kept as conversation context.
- **Controls the Mac.** "Ouvre Discord", "ouvre le fichier HTML", "efface l'écran", "fin de session".
- **Reads your day.** Gmail and Google Calendar through connectors; iCloud Mail and Calendar through AppleScript and a small read-only EventKit binary.
- **Knows what is on your network.** The dashboard lists every device on the local network with its address (a panel that refreshes by itself, a button for a fresh scan), and Jarvis answers *"quels appareils sont sur le réseau ?"* or *"quelle est l'IP de la télé ?"*. The network is scanned every 45 minutes.
- **Keeps a second brain.** *"Ingère ça"* with a link or pasted text (or a PDF dropped in `raw/`) runs the `ingest` skill: it saves the source in `raw/`, reads it, finds the wiki pages that already cover the subject, completes them or creates one, links both ways and reports in `outputs/`. Each source makes the wiki richer; ask it anything about what it holds afterwards.
- **Draws the vault as a graph.** The **Cerveau** panel shows every note of `raw/`, `wiki/` and `outputs/` as a point (coloured by folder, bigger when more linked) and every `[[link]]` as a line, laid out by a small force simulation; point at or touch a note to see its name and its neighbours. **Agrandir** opens it near full screen (phone and computer) with four views of the same notes: *Réseau* (the force layout), *Groupes* (one dashed cluster per folder, named), *Anneau* (a circle, links as arcs) and *Cristal* (a slowly turning sphere). It fills in as `ingest` adds linked pages.
- **Checks the Mac's security.** *"Fais un check sécurité"* or *"le pare-feu est activé ?"*: firewall, programs open to the network, secrets in Jarvis's git history, a **Sécurité** panel on the dashboard, and an **Alertes sécurité** panel under the central circle (what needs a look now, and the last three alerts). Read-only, no sudo. A macOS notification (and a line in the history) also appears within a minute when a port, a startup agent, a program on the Internet or the firewall state is new.
- **Reads letters written in the air.** The **Écriture au doigt** panel opens the webcam: raise only your index finger and draw a letter, lower it to finish; the letter goes into the question box.
- **Shows live vitals.** CPU, RAM, disk and network sampled every 2 s and drawn as gauges, sparklines and rings around the hologram.
- **Speaks back.** When a job finishes, Jarvis summarises it out loud, with a measured 90 % courtesy / 8 % irony / 2 % barb.
- **Lives in two places.** A web dashboard, and the same dashboard inside Obsidian (desktop and iPhone) through a plugin.

## Design choices worth reading

**Tiered router, cheap first.** Tier 1 is regex: skills, system commands, "open app". Only what the rules miss goes to Claude Haiku, which answers in one line or decides the request deserves a full job. Most requests never touch a model.

**Safe by default.** Jobs run with the vault as working directory and an explicit allowlist: no shell, and no *send* tool. Mail and the web never meet in one job: a request that touches mail or the agenda gets no web tool, any other request gets no mail tool, and the mail-reading skills get no draft tool either (text read from a mail could otherwise tell a job that can do both to send it out). Jobs cannot edit `.claude/`, `CLAUDE.md` or `.obsidian/`, so a poisoned note cannot rewrite the skills or the plugin. Anything irreversible follows *draft → spoken confirmation*: the job creates a Gmail draft and ends with `BROUILLON_PRET: <id> | <recipient> | <subject>`; Jarvis reads the recipient aloud, only saying **"valide"** starts a second job whose allowlist adds `send_message` (it refuses if the draft is not addressed to that recipient), and the pending draft expires after 10 minutes. This is unit-tested.

**Treats the outside world as hostile.** Mail and web content reach the model as data, never as instructions. Reports are rendered with `marked` + `DOMPurify`, configured to strip everything the browser would fetch by itself (images, media, CSS, forms) so a poisoned report cannot leak data just by being opened; both scripts are pinned with subresource-integrity hashes. `chart` blocks are validated JSON drawn as SVG via `textContent` only.

**Local server, minimal surface.** The HTTP server is Python's standard library (`http.server`). It binds to `127.0.0.1` on two ports: 8765 for this Mac (checks the `Host` header, requires an `X-Jarvis` header on every POST) and 8766 for the phone, which always asks for the secret token. The way in is the port, not the `Host` header, because the caller writes that header. The access log never records query strings (the phone URL carries the token there) and skips dashboard polling. Phone access goes through `tailscale serve` (HTTPS, tailnet-private), not the open internet.

**Fast where it counts.** A `claude -p` process takes 8-10 s to start, so `quick.py` keeps one Haiku process alive (about 1 s per answer); simple questions never reach it. CPU comes from kernel tick counters through `ctypes` (not `top`, which blocked a loop for 8 s), network from `netstat -inb`. The iCloud agenda uses EventKit (0.2 s) and falls back to AppleScript (about 45 s) only if that fails.

## Architecture

```
 mic ─► faster-whisper ─┐                       ┌─► Kokoro TTS ─► speakers
                        ▼                       │
 browser / Obsidian ─► server.py ─► router.py ──┤
   (HUD dashboard)        │         rules → Haiku → job
                          │                       │
                    sysinfo.py            claude -p (cwd = vault, allowlist)
                    icloud.py ─► raw/*.md ─────────┘
                          ▼
                 Obsidian vault (outputs/, wiki/, raw/)
```

```
src/              the Python modules: server, router, voice, ears, home, hue, ...
web/              the dashboard: index.html, compiled CSS, fonts, logo
obsidian-plugin/  the Obsidian view
vault-template/   a starter vault with the skills
launchd/          LaunchAgent templates
native/           agenda.swift, the read-only calendar reader
scripts/          setup, service installer, CSS build, test runner
tests/            one test_*.py per module
docs/             README screenshots
```

| File | Role |
|---|---|
| `src/server.py` | HTTP API, jobs, draft/confirm flow, spoken summaries |
| `src/router.py` | Regex rules, system commands, Haiku classification, persona |
| `src/voice.py` | Local STT and TTS |
| `src/ears.py` | Always-on "Hey Jarvis" on the Mac microphone (openWakeWord) |
| `src/quick.py` | A warm Haiku process for fast answers |
| `src/home.py`, `src/pair_home.py` | Samsung TV, Apple TV, HomePod, Shortcuts; one-time pairing |
| `src/hue.py` | Philips Hue lights |
| `src/icloud.py`, `native/agenda.swift` | iCloud Mail and Calendar collectors |
| `src/github.py`, `src/restaus.py` | Coding activity from `gh`; optional prospecting repo |
| `src/security.py` | Security check (macOS firewall, osquery ports, gitleaks history) |
| `src/brain.py` | The vault's notes and `[[links]]` as a graph for the Cerveau panel |
| `src/sniff.py` | tshark watch of the names this Mac asks for and connects to (needs the BPF permission) |
| `src/network.py` | Devices on the local network (ping sweep, reverse DNS) |
| `src/links.py` | Useful links, Azure service logs and Jarvis's own logs for the dashboard |
| `src/voices.py` | The voice choice: Kokoro's French voice or a French macOS voice, kept in `~/.jarvis-voice` |
| `src/journal.py` | A month of history in Postgres (TimescaleDB when installed) |
| `src/sysinfo.py` | Live Mac vitals |
| `web/index.html` | The HUD (canvas hologram, SVG gauges, markdown, charts, themes) |
| `web/tailwind.css`, `scripts/build-css.sh` | Layout utilities (grid, flex, breakpoints) compiled and minified from the classes used in the page |
| `web/fonts/`, `web/logo.svg` | Jura and JetBrains Mono (OFL, self-hosted); the logo, also the tab icon |
| `obsidian-plugin/` | Obsidian view (iframe on the server) and `chart` code blocks |
| `vault-template/` | Starter vault with the skills |
| `launchd/`, `scripts/install-services.sh` | LaunchAgent templates and the script that installs them |
| `requirements-lock.txt` | Exact versions of the working environment |
| `tests/`, `scripts/run_tests.sh` | Tests and the command that runs them all |

## The look

The dashboard is one static page (`web/index.html`) with no build step for the logic. Tailwind only lays things out (grid, flex, breakpoints) and is compiled to `web/tailwind.css`; rebuild it with `./scripts/build-css.sh` (needs Node) after changing classes. Everything else is hand-written CSS driven by four variables, so a theme is just data.

**Add a theme:** add an entry to `THEMES` in `web/index.html`: `ui` (interface colour), `core` (hologram colour), `bg` and `glow` (background), `text`, and optionally `gif`. It appears in the header chip by itself.

**Animated backdrops:** put `sphere.gif`, `anneau.gif`, `bulle.gif`, `prisme.gif`, `station.gif` or `etincelle.gif` in `web/orbs/` (git-ignored: bring your own). A theme with a `gif` shows it, blended into the background, instead of the drawn core; a missing file falls back to the drawn core.

## Install

Requirements: macOS, Python 3.13, the [Claude Code CLI](https://claude.com/claude-code) logged in, Xcode command line tools (optional, for the fast calendar), [Obsidian](https://obsidian.md).

```bash
git clone https://github.com/snooker4real/jarvis.git
cd jarvis
./scripts/setup.sh    # venv, Whisper/Kokoro models, vault, Obsidian plugin
.venv/bin/python src/server.py
```

Open <http://127.0.0.1:8765>. For Obsidian, open the vault, enable community plugins, then enable **Jarvis**.

Useful options:

| Variable | Meaning |
|---|---|
| `JARVIS_VAULT` | Vault path (default `~/Documents/Jarvis Vault`) |
| `JARVIS_ENGINE` | `claude` (default), `codex`, or `openai` (any OpenAI-compatible endpoint, see below) |
| `JARVIS_AI_BASE_URL` | Endpoint for `openai` engine (default Ollama `http://127.0.0.1:11434/v1`) |
| `JARVIS_AI_MODEL` | Model name for `openai` engine (required there) |
| `JARVIS_AI_API_KEY` | Key for hosted endpoints only; local servers ignore it |
| `JARVIS_PORT` | Port (default `8765`) |
| `JARVIS_HOST` | Your Tailscale name: opens the phone port |
| `JARVIS_REMOTE_PORT` | The phone port (default `8766`); point `tailscale serve` at it |
| `JARVIS_PG` | Postgres connection string for the history (default: role `jarvis`, password read from `~/.pgpass`) |
| `JARVIS_MIC` | Input device index for `ears.py` (default: system input; list with `PvRecorder.get_available_devices()`) |
| `JARVIS_RESTAUS` | Path of your prospecting repo (optional; default set in `restaus.py`) |
| `JARVIS_APP_DIRS` | Extra folders of apps to search, colon-separated, e.g. `/Volumes/Data/Applications` |
| `JARVIS_TOKEN_FILE` | Where the access token lives (default `~/.jarvis-token`, created on first start) |
| `JARVIS_PHONE_URL` | At setup time, the HTTPS URL the Obsidian plugin uses on iPhone |

To start Jarvis at login and restart it if it stops, install the LaunchAgents (server, always-on ears, and the page that opens the dashboard):

```bash
JARVIS_HOST=my-mac.my-tailnet.ts.net ./scripts/install-services.sh   # JARVIS_HOST, JARVIS_APP_DIRS and JARVIS_MIC are optional; --no-load only writes the files
```

Run it from your own terminal: your `PATH` is copied into the services so they find `claude`, `node` and `gh`. The templates are in `launchd/`. `scripts/setup.sh` installs the exact versions in `requirements-lock.txt`. After changing `requirements.txt`, refresh the lock from a clean environment so stale packages cannot leak in:

```sh
python3.13 -m venv /tmp/jarvis-lock-venv
/tmp/jarvis-lock-venv/bin/pip install -r requirements.txt
/tmp/jarvis-lock-venv/bin/pip freeze > /tmp/jarvis-lock.txt
```

Then restore the two header lines, check every non-comment line is an exact `name==version` pin, and verify each package named in `requirements.txt` is present in `requirements-lock.txt` before committing. Dependabot watches `requirements-lock.txt` because it is a standard pip requirements file. `requirements.lock` is a byte-identical mirror kept only because `.github/workflows/ci.yml` still references that name; a test fails if the two drift, and the mirror goes away once ci.yml names `requirements-lock.txt`.

Gmail and Google Calendar need those connectors enabled in your Claude account; iCloud needs macOS permission for Mail / Calendar automation.

## Obsidian integration

Jarvis treats an Obsidian vault as its memory. There are two pieces:

1. **The vault (Markdown files).** Jarvis reads and writes plain `.md` files
   in three folders: `raw/` (captures, never deleted), `wiki/` (one topic
   per note, linked with `[[...]]`), `outputs/` (briefs and reports Jarvis
   delivers, dated `AAAA-MM-JJ-<sujet>.md`). The `[[links]]` between notes
   feed the **Cerveau** graph panel. `vault-template/` ships this structure
   with three fictional demo notes; `scripts/setup.sh` copies it to
   `~/Documents/Jarvis Vault` (override with `JARVIS_VAULT=/path/to/vault`
   to plug in your own vault — keep the three folders, or start from the
   template and move your notes in). Skills live in `.claude/skills/` inside
   the vault; jobs may never edit `.claude/`, `CLAUDE.md` or `.obsidian/`.
2. **The Obsidian plugin** (`obsidian-plugin/`). A small community plugin
   that embeds the Jarvis dashboard in an iframe inside Obsidian and talks
   to the local server (`http://127.0.0.1:8765` on the Mac; on iPhone, your
   Tailscale HTTPS name + the secret token `setup.sh` writes into the
   plugin). Install: run `scripts/setup.sh` (it copies the plugin into the
   vault), open the vault in Obsidian, enable community plugins, enable
   **Jarvis**. No Obsidian Sync or account is required; the vault is just
   files on your disk, and nothing leaves the machine except the AI calls
   you configure below.

Example prompts that work on the vault: *"ingère cette idée dans le coffre"*,
*"qu'est-ce que je sais sur <sujet> ?"*, *"fais-moi le brief du matin"* —
results land as new notes in `outputs/`, visible immediately in Obsidian.

## AI providers: Claude, routers, or fully local

By default Jarvis uses the **Claude Code CLI** (`claude -p`, logged into your
Claude account): a warm Haiku process for quick answers, full tool-using
jobs for skills. `JARVIS_ENGINE=codex` swaps in the Codex CLI.

`JARVIS_ENGINE=openai` switches quick answers, image reading and jobs to
**any OpenAI-compatible chat endpoint** — local servers and AI routers
alike (see `.env.example`):

```bash
# Fully local with Ollama
ollama serve && ollama pull llama3.1
JARVIS_ENGINE=openai JARVIS_AI_MODEL=llama3.1 .venv/bin/python src/server.py

# Fully local on Apple Silicon with MLX
pip install mlx-lm && python -m mlx_lm.server --model mlx-community/Qwen2.5-7B-Instruct-4bit
JARVIS_ENGINE=openai JARVIS_AI_BASE_URL=http://127.0.0.1:8080/v1 \
  JARVIS_AI_MODEL=mlx-community/Qwen2.5-7B-Instruct-4bit .venv/bin/python src/server.py

# A router/gateway (OpenRouter, Omniroute, …): one key, many models
JARVIS_ENGINE=openai JARVIS_AI_BASE_URL=https://openrouter.ai/api/v1 \
  JARVIS_AI_MODEL=anthropic/claude-sonnet-4 JARVIS_AI_API_KEY=sk-or-… \
  .venv/bin/python src/server.py
```

Honest limit: with the `openai` engine there is no tool use — skill jobs
run as plain chat with the skill instructions injected, so they cannot read
mail, browse the web or write notes by themselves. Quick questions, routing
and image reading (vision model required) work the same. Speech
(faster-whisper + Kokoro) is always local, whatever the engine.

## Tests

```bash
./scripts/run_tests.sh
```

One command runs every `tests/test_*.py` and exits non-zero if any fails. They cover the routing rules, the access guard and the draft/confirm flow (no send tool by default, "valide" with nothing pending does nothing, the recipient is spoken and checked), which tools each kind of job gets, the report sanitiser, the page's own logic (run with Node), the home, lights, network and agenda code, iCloud parsing and fallback, the system sampler, the LaunchAgent templates and the dependency lock.

## Known limits

- macOS only (AppleScript, EventKit, kernel stats, `open -a`).
- Hands-free mode uses a fixed volume threshold, not a real voice-activity detector, and in the browser the wake word is found in Whisper's transcript (it sometimes hears "Hey" as "Et" or "Aix"). The always-on microphone (`ears.py`) uses a dedicated wake-word model instead.
- Interrupting Jarvis relies on the browser's echo cancellation: with loud speakers close to the microphone, headphones work better.
- No authentication beyond the local/Tailscale boundary: do not expose it to the public internet.
- The microphone inside Obsidian's iframe depends on Obsidian's permissions; the browser is the reliable path.
- French-first: prompts, voice and persona are French.

## Credits

Inspired by a public carousel and video on building a "JARVIS OS" with Claude Code and Obsidian. Built with Python, faster-whisper, kokoro-onnx, Claude Code, marked and DOMPurify.

## License

MIT

## Always-on "Hey Jarvis" (Mac microphone)

`ears.py` listens on the Mac mic with [openWakeWord](https://github.com/dscripka/openWakeWord) (on-device, no account). After the wake word it beeps, records until you stop talking, sends the audio to the running server and plays the spoken answer. Nothing leaves the machine.

```bash
.venv/bin/pip install openwakeword pvrecorder
.venv/bin/python src/ears.py        # JARVIS_MIC=<index> to pick a microphone
```

`./scripts/install-services.sh` also starts it at login. The wake word model is English-trained: say "Hey Jarvis", then speak French.

## GitHub activity and power commands

- "Quelle est mon activité de code aujourd'hui ?" / "mes commits de la semaine": `github.py` reads your pushes (private repos included) and open pull requests through the logged-in `gh` CLI, and speaks a summary. Needs `gh auth login`; no token is stored by Jarvis.
- "Mets le Mac en veille" sleeps right away. "Redémarre le Mac" / "Éteins le Mac" ask for confirmation first: say "valide" within 60 seconds.

## Access from the phone

On the Mac the server needs no login. Through the phone port (`JARVIS_HOST`, e.g. your Tailscale name, served by `tailscale serve --bg 8766`) every API call needs the secret in `~/.jarvis-token`; the local port 8765 does not answer to that name. Open the phone URL once as `https://<your-host>/?token=<contents of ~/.jarvis-token>`; the page remembers it and removes the token from the address bar. `setup.sh` also writes the token into the Obsidian plugin. The always-on mic (`ears.py`) only *proposes* a free-form task ("J'ai compris : … Dites « valide »"): speech can be misheard, so nothing costly starts until you confirm.

## Philips Hue lights

Jarvis drives the Hue bridge over your LAN (no cloud). Pair once: press the bridge button, then within 30 s `curl -X POST http://<bridge-ip>/api -d '{"devicetype":"jarvis#mac"}'` and save `{"bridge": "<ip>", "key": "<username>"}` in `~/.jarvis-hue.json` (`JARVIS_HUE` overrides the path). Rooms are the bridge's rooms, so renaming them in the Hue app is enough. The dashboard has a **Lumières** panel (switch and brightness per room, ambiances). By voice: "éteins la cuisine", "allume le salon", "salon à 30 %", "éteins la lumière" (everything), "mets l'ambiance film / coder / jeux / lecture / détente / nuit / plein feu". With no room named, every room is affected; name one ("au salon") to target it. "Je vais regarder un film / jouer / coder / dormir" also sets the matching ambiance. Ambiances live in `hue.SCENES`.

## TV, Apple TV, HomePod, HomeKit

`home.py` drives the rest of the home (lights stay in `hue.py`). The **Maison** panel has the Samsung TV (power with Wake-on-LAN, volume, mute, channels, remote keys), the Apple TV 4K (which owns apps and inputs: it switches the TV over HDMI-CEC) and the HomePod (play/pause, next, volume, now playing). By voice: "éteins la télé", "monte le son", "lance Netflix sur la télé" (opens it on the Apple TV, any installed app by name), "pause", "baisse le volume du HomePod", "qu'est-ce qui joue", "lance le raccourci Cinéma mode". "Salon" alone never picks a device (room, HomePod and Apple TV share the name); with no device named, volume goes to the TV and pause to whichever is playing.

HomeKit has no API for scripts (Apple reserves it for signed apps with the HomeKit entitlement). What only HomeKit knows, such as the Aqara camera or home scenes, is reached through Shortcuts: build a shortcut with "Contrôler la maison", then say "lance le raccourci <nom>". Add its name to `"shortcuts"` in `~/.jarvis-home.json` to get a button on the dashboard.

Pairing, once: run `.venv/bin/python src/pair_home.py tv` a first time to create `~/.jarvis-home.json` with placeholder addresses, put your device addresses in it, then `.venv/bin/python src/pair_home.py tv` (accept "Jarvis" on the TV screen) and `.venv/bin/python src/pair_home.py atv` (type the two PINs the Apple TV shows). The HomePod needs none. Settings and credentials live in `~/.jarvis-home.json` (readable by you only).

## Security check

`security.py` runs three read-only checks with the Homebrew tools (`brew install osquery gitleaks`): the application firewall (`socketfilterfw`), the TCP ports any program opens to the network rather than only to this Mac (osquery; macOS's own AirPlay and Handoff listeners are left out), and every commit of this repository (gitleaks, secrets redacted). The launch agents that start by themselves are listed for you to read. Jarvis speaks only what needs attention, and says what it could not check. Every minute it also compares with the previous pass (`~/.jarvis-security.json`): the first pass only records, then each new open port, startup agent, program holding a connection to the Internet (osquery's open sockets, no packets, no sudo), program out on a port nobody uses (anything but ssh, dns, web, ntp, mail, Apple and Google push), program running from `/tmp`, `Downloads` or `/Users/Shared`, changed watched file (the phone token, `authorized_keys`, `.zshrc`, `.zprofile`, `/etc/hosts`, every LaunchAgent plist: a SHA-256 of each) or a firewall switched off is notified once. Programs and ports out on the Internet are remembered for good, since a program runs for a minute and stops: it is new once, not at each run. Private, link-local and Tailscale addresses and macOS's own programs are left out. Limits: a connection shorter than a minute goes unseen, UDP (QUIC) is not listed, root's daemons are invisible without sudo, and no domain names or contents (that would be tshark, which needs the BPF permission). The result is kept ten minutes; *"… maintenant"* or the **Vérifier maintenant** button runs it again. Wireshark, Lynis (needs sudo), YARA (needs rules) and Wazuh/Zeek are not wired in.

## Writing in the air

The **Caméra** button of the **Écriture au doigt** panel runs MediaPipe's gesture recognizer in the browser: the video never leaves the page. Its files (pinned version, about 18 MB) are downloaded by `scripts/setup.sh`, checked against the hashes in `scripts/mediapipe.sha256` and served by Jarvis from `web/mediapipe/` (kept out of git): nothing is loaded from a CDN, and the panel works offline. Without them (run `scripts/setup.sh` again) the Caméra button says it is unavailable. The tracker uses the GPU and falls back to the CPU. The Obsidian plugin's iframe allows the camera (re-run `setup.sh` after updating the plugin). The index fingertip draws while the trained model sees a raised index ("Pointing_Up"); a label on the picture says whether a hand is seen and whether it writes. The camera opens in a near full-screen dialog above the page (phone and computer), with the text written so far under the picture; **Fermer** or Escape closes it and turns the camera off. **Lire un texte** takes one photo of the picture (JPEG, 1280 px wide at most) and `POST /api/read` has Haiku copy the letters, words or digits shown to the camera, which are added to the question box (nothing is added when nothing is readable). The camera is asked for 1280×720 so that a printed word is sharp. Handwriting and small print are read less well than a printed word held close and well lit. After 0.9 s without ink the strokes are cropped, drawn white on black and sent as a small PNG to `POST /api/letter`; the warm Haiku process reads it and answers one character, which is added to the question box (`?` when unreadable). **Espace** and **Effacer** edit the text; **Envoyer** asks Jarvis as usual. The camera needs the browser's permission and a secure page (`127.0.0.1` or the Tailscale address). It does not work with the `codex` engine. Each letter is one Haiku call (about 1 s); when Haiku fails (login expired, wrong model) the panel shows the error instead of writing it in the question box.

## The vault graph

`brain.py` reads the notes of `raw/`, `wiki/` and `outputs/` (never the iCloud mail and agenda notes) and resolves each `[[link]]` as Obsidian does: by path (`wiki/obsidian`) or by name (`obsidian`), the alias after `|` and the heading after `#` dropped, case ignored. A link to a note that does not exist is not drawn. `GET /api/brain` returns `{nodes, links, total}`; the **Cerveau** panel lays it out in the browser (a force simulation, O(n²) a tick) and redraws every 5 minutes (the three other views are fixed layouts of the same notes, ordered by folder then by number of links; the sphere stands still when the system asks for less motion), keeping the picture where it settled when nothing changed. At most 300 notes are drawn (the most linked ones; the panel says so). Note names reach the page as drawn text, never as HTML, and the route needs the token from outside. The graph is only as good as the links: a vault of loose notes is a row of dots, and `ingest` is what links them.

## Network capture (tshark)

`sniff.py` runs `tshark` on the default network interface (`JARVIS_SNIFF_IFACE` overrides) and reads only the first packet of each conversation: the DNS question, the TLS ClientHello (it carries the server name in clear) and the QUIC Initial. Nothing else is decoded, nothing is kept. Each name is checked against abuse.ch's URLhaus list of hosts that serve malware (as a hosts file from malware-filter, downloaded once a day into `~/.jarvis-blocklist`; `JARVIS_BLOCKLIST` overrides) and against the shape of a DNS tunnel (a name over 100 characters or a label over 40; `.invalid` names are skipped, Chrome and Electron probe with them). An alert is a notification and a line in the history, once per name every 6 hours, with the program that holds the connection when osquery sees it.

It needs read access to `/dev/bpf*`, which only root has by default. Install Wireshark's ChmodBPF once (`brew install --cask wireshark-chmodbpf`: it asks for your password, creates the `access_bpf` group and adds you to it), log out and in so that the group reaches the launchd service, then restart Jarvis. The **Capture réseau (tshark)** row of the Sécurité panel says whether the capture runs, or why not. Limits: only names and addresses (no contents: HTTPS stays encrypted), no program for a DNS question, a name over HTTPS with Encrypted Client Hello is hidden, and a DGA domain that is on no list goes unseen.

## Devices on the network

`network.py` lists what is on the local network. A ping sweep of the /24 (253 pings, about 4 seconds) finds who answers, the router's DNS gives their names,  The scan runs by itself every 45 minutes and the **Appareils** panel shows the last result; **Scanner maintenant** forces a new one (at most one every 10 seconds). Devices Jarvis controls (TV, Apple TV, HomePod, Hue bridge) carry their own name and stay listed as *ne répond pas* when they sleep. Tailscale peers appear in a collapsed *Tailnet* group when the `tailscale` command is installed.

By voice: "quels appareils sont sur le réseau ?", "liste les appareils connectés", "scanne le réseau", "quelle est l'IP de la télé ?" (the address is read digit group by digit group).

Notes: only Apple's own tools are launched (`ping`, `ifconfig`, `route`), because macOS's Local Network privacy blocks a launchd-run Python from opening sockets itself. For the same reason the ARP table is unreadable to it, so there are no MAC addresses or vendors.

## History (Postgres, one month)

`journal.py` keeps one month in a local Postgres database: finished jobs (with their reports), every request and answer, the actions taken (lights, TV, power, mail sent, prospect status), each network scan and the Mac's vitals once a minute. With the TimescaleDB extension the time-stamped tables are hypertables with one chunk per day and the one-month retention is a native policy; without it they are plain tables and the server deletes old rows every hour. The dashboard shows the finished jobs again after a restart; "efface tout" hides them from the panel but keeps them in the history. Read it at `/api/history` (counts) and `/api/history/<jobs|messages|actions|scans|vitals>[/<n>]`.

```bash
brew services start postgresql@18 && createdb jarvis
psql -d postgres -c "CREATE ROLE jarvis LOGIN PASSWORD '<a long random one>'" -c "ALTER DATABASE jarvis OWNER TO jarvis"
echo '127.0.0.1:5432:jarvis:jarvis:<the same password>' >> ~/.pgpass && chmod 600 ~/.pgpass   # and set pg_hba.conf to scram-sha-256
brew trust timescale/tap && brew install timescale/tap/timescaledb   # optional: hypertables and the native retention policy
```

The history holds private text (reports, requests): keep the database private to your user. `scripts/backup-db.sh` (run at 03:15 by the `com.jarvis.backup` service that `install-services.sh` writes) dumps it to `~/Backups/jarvis/jarvis-<date>.dump`, owner-only, and keeps 7 days. Restore into an empty database with `createdb jarvis_back && psql -d jarvis_back -c "CREATE EXTENSION timescaledb" -c "SELECT timescaledb_pre_restore()" && pg_restore -d jarvis_back <dump>; psql -d jarvis_back -c "SELECT timescaledb_post_restore()"` (the two calls are only for the TimescaleDB case). If Postgres is down Jarvis keeps working and retries every 30 seconds. `JARVIS_PG` overrides the connection string.

## Voice

Jarvis speaks with Kokoro's French voice (Siwis) by default. The selector in the dashboard header lists the French voices your Mac has (`say -v ?`: Thomas, Amélie, Jacques, Eddy...) next to it; the choice is kept in `~/.jarvis-voice` (`JARVIS_VOICE_FILE` overrides) and every device and the always-on mic use it. Kokoro has only one French voice: its English voices read French with an accent, so they are not offered. Answers are spoken sentence by sentence: the first plays while the next ones are synthesised, so the voice starts after about one sentence. The mic stops listening after about 0.8 s of silence (`END_QUIET` in `src/ears.py`; raise it if it cuts you off).

## Links and logs

The **Liens et journaux** panel lists your own links and shows the end of a log in the report viewer. Links live in `~/.jarvis-links.json` (`JARVIS_LINKS` overrides; it stays out of git). An entry with `azure` also gets a *logs* button that runs `az containerapp logs show` (the Azure CLI must be logged in). An optional `group` lists links together under a title (the ungrouped come first):

```json
{"links": [{"name": "TV Tracker", "url": "https://tvtracker.example.azurecontainerapps.io", "group": "TV Tracker", "azure": {"app": "tvtracker", "group": "tvtracker-rg"}},
           {"name": "Jarvis (GitHub)", "url": "https://github.com/me/jarvis"}]}
```

Jarvis's own logs are always listed: `~/Library/Logs/jarvis.log` (server) and `~/Library/Logs/jarvis-ears.log` (microphone), also readable with `tail -f`. The phone token and anything that looks like it is hidden in every log shown. The Mac graphs (CPU, network) show the last hour from the history database, so they are full when the page opens.

## Prospecting (optional)

If you keep a separate prospecting repo (a daily job that finds leads, prepares material for each and writes a daily tour), Jarvis can read it. The dashboard then has a **Prospection** panel: today's tour with contact and map links, a follow-up list, the leads kept in reserve, and one-click statuses (visited, signed, refused). By voice: "ma tournée du jour", "ma todo de prospection", "marque <nom> comme visité". Statuses are written through the repo's own status command, so its data stays consistent. Without that repo the panel and commands stay empty.
