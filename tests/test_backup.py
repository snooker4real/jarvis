"""Needs a running Postgres (it creates and drops its own `jarvis_backup_test` database); without one the file says so and passes nothing."""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import psycopg

try:
    admin = psycopg.connect("dbname=postgres connect_timeout=2", autocommit=True)
except psycopg.Error:
    sys.exit("backup: SKIPPED, no Postgres to talk to")
admin.execute("DROP DATABASE IF EXISTS jarvis_backup_test WITH (FORCE)")
admin.execute("CREATE DATABASE jarvis_backup_test")
root = Path(__file__).parent.parent
folder = Path(tempfile.mkdtemp()) / "b"
env = {**os.environ, "JARVIS_BACKUPS": str(folder), "PGHOST": "", "PGUSER": "", "PGDATABASE": "jarvis_backup_test"}  # empty: the local socket and the current user


def run():
    return subprocess.run([str(root / "scripts" / "backup-db.sh")], env=env, capture_output=True, text=True)


try:
    with psycopg.connect("dbname=jarvis_backup_test", autocommit=True) as c:
        c.execute("CREATE TABLE messages (request text)")
        c.execute("INSERT INTO messages VALUES ('salut')")
    old = folder / "jarvis-2000-01-01.dump"
    folder.mkdir(); old.write_text("x"); os.utime(old, (time.time() - 9 * 86400,) * 2)
    r = run()
    dumps = sorted(folder.glob("jarvis-*.dump"))
    assert r.returncode == 0 and len(dumps) == 1 and dumps[0] != old, r.stderr  # one dump, and the 9-day-old one is gone
    assert oct(dumps[0].stat().st_mode & 0o777) == "0o600"  # private text: owner only
    restore = subprocess.run("ls /opt/homebrew/opt/postgresql@*/bin/pg_restore | sort -V | tail -1", shell=True, capture_output=True, text=True).stdout.strip() or "pg_restore"  # the newest: an old one cannot read a newer dump
    listing = subprocess.run([restore, "-l", str(dumps[0])], capture_output=True, text=True).stdout
    assert "messages" in listing  # a real, readable dump, not an empty file

    # a failing dump (no such database) fails loudly, leaves no half file and keeps yesterday's copy
    env["PGDATABASE"] = "no_such_database"
    r = run()
    assert r.returncode != 0 and sorted(folder.glob("jarvis-*")) == dumps
    print("backup ok")
finally:
    admin.execute("DROP DATABASE IF EXISTS jarvis_backup_test WITH (FORCE)")
