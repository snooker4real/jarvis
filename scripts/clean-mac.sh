#!/usr/bin/env bash
# Frees disk space by emptying caches that rebuild themselves (Homebrew, Xcode DerivedData, npm, uv, pip). Never touches documents, the Trash, models or browsers.
# `--if-over 95` runs only when the home disk is at least 95 % full: the com.jarvis.clean service calls it that way every 30 minutes.
set -uo pipefail
used() { df -P "$HOME" | awk 'NR==2 {gsub("%",""); print $5}'; }
free_mb() { df -Pm "$HOME" | awk 'NR==2 {print $4}'; }
if [ "${1:-}" = "--if-over" ]; then
  [ "$(used)" -ge "${2:?seuil manquant}" ] || exit 0
  echo "$(date '+%F %T') disque à $(used) %, nettoyage"
fi
before=$(free_mb)
command -v brew >/dev/null && brew cleanup --prune=all -s >/dev/null 2>&1
rm -rf "$HOME"/Library/Developer/Xcode/DerivedData/* 2>/dev/null
command -v npm >/dev/null && npm cache clean --force >/dev/null 2>&1
command -v uv >/dev/null && uv cache clean >/dev/null 2>&1
command -v pip3 >/dev/null && pip3 cache purge >/dev/null 2>&1
echo "libéré : $(( $(free_mb) - before )) Mo, disque à $(used) %"
echo "corbeille (non vidée) : $(du -sh "$HOME/.Trash" 2>/dev/null | cut -f1)"
