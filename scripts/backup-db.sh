#!/usr/bin/env bash
# Nightly copy of the Jarvis history (Postgres): one dump a day in ~/Backups/jarvis, the last 7 kept. The password comes from ~/.pgpass.
# JARVIS_BACKUPS moves the folder; PGHOST, PGUSER and PGDATABASE (libpq's own variables) point it elsewhere. The dumps hold private text: owner only.
set -euo pipefail
umask 077
export PGHOST="${PGHOST-127.0.0.1}" PGUSER="${PGUSER-jarvis}" PGDATABASE="${PGDATABASE-jarvis}" PGCONNECT_TIMEOUT=10
DIR="${JARVIS_BACKUPS:-$HOME/Backups/jarvis}"
# the newest brew pg_dump: one older than the server refuses to run (an old postgresql@14 can sit first in PATH), a newer one dumps older servers
PG_DUMP="${PG_DUMP:-$(ls /opt/homebrew/opt/postgresql@*/bin/pg_dump 2>/dev/null | sort -V | tail -1)}"
PG_DUMP="${PG_DUMP:-$(command -v pg_dump)}"
mkdir -p "$DIR"
out="$DIR/jarvis-$(date +%F).dump"
trap 'rm -f "$out.tmp"' EXIT  # a failed dump leaves no half file, and yesterday's copy stays
"$PG_DUMP" -Fc -f "$out.tmp"  # on its own line: in an && chain set -e would not stop on a failure
mv "$out.tmp" "$out"
find "$DIR" -name 'jarvis-*.dump' -mtime +7 -delete
echo "sauvegarde : $out"
