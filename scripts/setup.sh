#!/usr/bin/env bash
# Install Jarvis: Python env, Kokoro voice models, vault, Obsidian plugin. Safe to re-run.
set -euo pipefail
cd "$(dirname "$0")/.."
VAULT="${JARVIS_VAULT:-$HOME/Documents/Jarvis Vault}"
KOKORO="https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0"

[ -d .venv ] || python3.13 -m venv .venv
.venv/bin/pip install -q -r requirements-lock.txt  # exact versions that work; requirements.txt only says what Jarvis needs

mkdir -p bin models
# read-only calendar reader (needs Xcode command line tools); without it the agenda falls back to slower AppleScript
swiftc -O -o bin/agenda native/agenda.swift || echo "swiftc indisponible : l'agenda iCloud utilisera AppleScript (plus lent)"
# the same binary inside an .app: macOS asks for calendar access once for the app, which also covers launchd (a bare binary gets none)
if [ -x bin/agenda ]; then
  APP=bin/JarvisAgenda.app; rm -rf "$APP"; mkdir -p "$APP/Contents/MacOS"; cp bin/agenda "$APP/Contents/MacOS/JarvisAgenda"
  cat > "$APP/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleIdentifier</key><string>local.jarvis.agenda</string>
<key>CFBundleExecutable</key><string>JarvisAgenda</string>
<key>CFBundleName</key><string>JarvisAgenda</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>LSUIElement</key><true/>
<key>NSCalendarsFullAccessUsageDescription</key><string>Jarvis lit votre agenda du jour pour vous répondre.</string>
<key>NSCalendarsUsageDescription</key><string>Jarvis lit votre agenda du jour pour vous répondre.</string>
</dict></plist>
PLIST
  codesign --force --sign - "$APP"
fi
for f in kokoro-v1.0.onnx voices-v1.0.bin; do
  [ -f "models/$f" ] || curl -fL --progress-bar -o "models/$f" "$KOKORO/$f"
done

# the hand tracker of the camera panel is served by Jarvis, not loaded from a CDN: the page that runs it holds the phone token.
# The hashes pin the files that were checked; a mismatch stops the install.
MP=https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.14
mkdir -p web/mediapipe/wasm
for f in vision_bundle.mjs wasm/vision_wasm_internal.js wasm/vision_wasm_internal.wasm; do
  [ -f "web/mediapipe/$f" ] || curl -fsSL -o "web/mediapipe/$f" "$MP/$f"
done
[ -f web/mediapipe/gesture_recognizer.task ] || curl -fsSL -o web/mediapipe/gesture_recognizer.task \
  https://storage.googleapis.com/mediapipe-models/gesture_recognizer/gesture_recognizer/float16/1/gesture_recognizer.task
(cd web/mediapipe && shasum -a 256 -c ../../scripts/mediapipe.sha256 >/dev/null) || { echo "web/mediapipe : empreintes différentes, supprime le dossier et relance"; exit 1; }

# -n: never overwrite notes or skills already in the vault
mkdir -p "$VAULT"
cp -Rn vault-template/. "$VAULT/" || true  # exits 1 when it skips existing files

mkdir -p "$VAULT/.obsidian/plugins"
# copy, not symlink: iCloud / Obsidian Sync do not follow links (re-run setup.sh after editing the plugin)
rm -rf "$VAULT/.obsidian/plugins/jarvis"; mkdir "$VAULT/.obsidian/plugins/jarvis"
cp obsidian-plugin/{manifest.json,main.js,styles.css} "$VAULT/.obsidian/plugins/jarvis/"
# secret for the phone: the server asks for it on the remote name; kept in ~/.jarvis-token (readable by you only)
[ -f ~/.jarvis-token ] || (umask 077; openssl rand -hex 24 > ~/.jarvis-token)
sed -i '' "s|YOUR-TOKEN|$(cat ~/.jarvis-token)|" "$VAULT/.obsidian/plugins/jarvis/main.js"
# phone access: JARVIS_PHONE_URL=https://my-mac.my-tailnet.ts.net ./scripts/setup.sh
[ -z "${JARVIS_PHONE_URL:-}" ] || sed -i '' "s|https://YOUR-MAC.your-tailnet.ts.net|$JARVIS_PHONE_URL|" "$VAULT/.obsidian/plugins/jarvis/main.js"

echo "Téléphone : ouvre une fois  \$JARVIS_PHONE_URL/?token=\$(cat ~/.jarvis-token)  (la page s'en souvient)."
echo "OK. Lance : .venv/bin/python src/server.py  puis ouvre http://127.0.0.1:8765"
echo "Obsidian : ouvre le vault « $VAULT », active les plugins communautaires puis « Jarvis »."
