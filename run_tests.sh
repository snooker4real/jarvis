#!/bin/sh
# Runs every test_*.py with the project's Python; stops with a non-zero exit code if any fails.
cd "$(dirname "$0")" || exit 1
PY=.venv/bin/python; [ -x "$PY" ] || PY=python3
fail=0
for t in test_*.py; do
  printf '%s: ' "$t"
  out=$("$PY" "$t" 2>&1) && echo "$out" | tail -1 || { echo "FAILED"; echo "$out" | tail -8; fail=1; }
done
exit $fail
