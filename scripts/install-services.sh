#!/usr/bin/env bash
# Starts Jarvis at login: writes the five LaunchAgents (server and ears restart by themselves, "open" shows the dashboard, "backup" copies the history database at 03:15, "clean" empties rebuildable caches when the disk reaches 95 %) from launchd/*.plist.example.
# Run it from your own terminal: your PATH is copied into the services so they find `claude`, `node` and `gh`.
# Optional: JARVIS_HOST=<tailscale name> JARVIS_APP_DIRS=/Volumes/Data/Applications JARVIS_MIC=<index>. LAUNCH_DIR overrides ~/Library/LaunchAgents. --no-load only writes the files.
set -euo pipefail
cd "$(dirname "$0")/.."
LAUNCH_DIR="${LAUNCH_DIR:-$HOME/Library/LaunchAgents}"
mkdir -p "$LAUNCH_DIR" "$HOME/Library/Logs"
for name in server ears open backup clean; do
  python3 - "$name" "$LAUNCH_DIR/com.jarvis.$name.plist" <<'PY'
import os, sys
from xml.sax.saxutils import escape  # a PATH or a folder may hold an "&"
name, out = sys.argv[1:3]
values = {"__DIR__": os.getcwd(), "__HOME__": os.path.expanduser("~"), "__PATH__": os.environ["PATH"], "__HOST__": os.environ.get("JARVIS_HOST", ""),
          "__APP_DIRS__": os.environ.get("JARVIS_APP_DIRS", ""), "__MIC__": os.environ.get("JARVIS_MIC", "-1")}  # -1: the system's default microphone
text = open(f"launchd/com.jarvis.{name}.plist.example").read()
for key, value in values.items():
    text = text.replace(key, escape(value))
open(out, "w").write(text)
PY
  plutil -lint "$LAUNCH_DIR/com.jarvis.$name.plist" > /dev/null
  echo "écrit : $LAUNCH_DIR/com.jarvis.$name.plist"
done
[ "${1:-}" = "--no-load" ] && exit 0
for name in server ears open backup clean; do
  launchctl bootout "gui/$(id -u)" "$LAUNCH_DIR/com.jarvis.$name.plist" 2>/dev/null || true  # already loaded: replace it
  for try in 1 2 3 4 5; do  # right after bootout the old process may still be stopping: "Input/output error", the next try works
    launchctl bootstrap "gui/$(id -u)" "$LAUNCH_DIR/com.jarvis.$name.plist" 2>/dev/null && break
    [ "$try" = 5 ] && { echo "échec : launchctl bootstrap com.jarvis.$name" >&2; exit 1; }
    sleep 1
  done
done
echo "Services chargés. Journal : ~/Library/Logs/jarvis.log"
