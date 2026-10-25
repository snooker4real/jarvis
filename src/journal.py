"""One month of history in Postgres: finished jobs, what was asked and answered, actions taken, network scans, Mac vitals.

With the TimescaleDB extension the time-stamped tables are hypertables (one chunk per day) and the one-month retention is a native policy
that drops whole days; without it they are plain tables and `purge` deletes the old rows. Finished jobs sit in a plain table either way
(few rows, and a primary key). JARVIS_PG is the connection string (default: the `jarvis` role on the local `jarvis` database, password in ~/.pgpass). Job reports and requests can hold
private text: keep that database private to your user. A database that is down never breaks Jarvis: writes log the error, wait 30 s and
carry on, and the dashboard keeps its in-memory jobs.
"""
import os
import threading
import time
from datetime import datetime

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

DSN = os.environ.get("JARVIS_PG") or "host=127.0.0.1 dbname=jarvis user=jarvis"  # the password comes from ~/.pgpass, never from the code or the plists
KEEP_DAYS = 30
TABLES = {"jobs": "started", "messages": "t", "actions": "t", "scans": "t", "vitals": "t"}  # table -> its time column
HYPER = ("messages", "actions", "scans", "vitals")
SCHEMA = [
    "CREATE TABLE IF NOT EXISTS jobs (id text PRIMARY KEY, label text, status text, output text, started timestamptz NOT NULL, ended timestamptz, hidden boolean NOT NULL DEFAULT false)",
    "CREATE INDEX IF NOT EXISTS i_jobs ON jobs (started)",
    "CREATE TABLE IF NOT EXISTS messages (t timestamptz NOT NULL, request text, reply text, tier int)",
    "CREATE TABLE IF NOT EXISTS actions (t timestamptz NOT NULL, kind text, detail text)",
    "CREATE TABLE IF NOT EXISTS scans (t timestamptz NOT NULL, subnet text, online int, devices jsonb)",
    "CREATE TABLE IF NOT EXISTS vitals (t timestamptz NOT NULL, cpu real, ram real, disk real, net_down bigint, net_up bigint, load real)",
]
now = time.time  # replaced in tests
_lock = threading.Lock()
_conn = None
_retry_at = 0.0  # monotonic time before which a down database is not tried again
_failing = False  # logged once when it goes down and once when it is back, not at every write
timescale = False


def _setup(conn):
    """Tables, and hypertables with a retention policy when TimescaleDB is there. Safe to run at every connection."""
    global timescale
    for sql in SCHEMA:
        conn.execute(sql)
    try:
        conn.execute("CREATE EXTENSION IF NOT EXISTS timescaledb")
        for t in HYPER:
            conn.execute(f"SELECT create_hypertable('{t}', 't', chunk_time_interval => INTERVAL '1 day', if_not_exists => TRUE, migrate_data => TRUE)")
            conn.execute(f"SELECT add_retention_policy('{t}', INTERVAL '{KEEP_DAYS} days', if_not_exists => TRUE)")
        timescale = True
    except psycopg.Error:  # extension not installed or not preloaded: plain tables, purge() deletes
        timescale = False
        for t in HYPER:
            conn.execute(f"CREATE INDEX IF NOT EXISTS i_{t} ON {t} (t)")


def _db():
    global _conn, _retry_at
    if _conn is None or _conn.closed:
        if time.monotonic() < _retry_at:
            raise psycopg.OperationalError("postgres unreachable, retrying later")
        try:
            _conn = psycopg.connect(DSN, autocommit=True, connect_timeout=3, row_factory=dict_row)
            _setup(_conn)
        except psycopg.Error:
            _conn, _retry_at = None, time.monotonic() + 30
            raise
    return _conn


def run(sql, args=()):
    """A write. Returns the number of rows touched, or None when the database failed (logged, never raised)."""
    global _conn, _failing
    try:
        with _lock:
            n = _db().execute(sql, args).rowcount
        if _failing:
            print("journal: database back", flush=True)
            _failing = False
        return n
    except psycopg.Error as e:
        if not _failing:
            print("journal:", str(e).splitlines()[0] if str(e) else type(e).__name__, flush=True)
            _failing = True
        _conn = None


def rows(sql, args=()):
    with _lock:
        got = _db().execute(sql, args).fetchall()
    return [{k: v.timestamp() if isinstance(v, datetime) else v for k, v in r.items()} for r in got]


def save_job(job):
    ended = None if job["status"] == "running" else now()
    run("INSERT INTO jobs (id, label, status, output, started, ended) VALUES (%s, %s, %s, %s, to_timestamp(%s), to_timestamp(%s)) "
        "ON CONFLICT (id) DO UPDATE SET status = EXCLUDED.status, output = EXCLUDED.output, ended = EXCLUDED.ended",
        (job["id"], job["label"], job["status"], job["output"].replace("\x00", ""), job["started"], ended))


def hide_jobs():
    run("UPDATE jobs SET hidden = true")


def load_jobs(limit=50):
    """Finished jobs the panel still shows after a restart, oldest first. Already announced: Jarvis does not read them out again.
    A job still "running" in the table was cut off by the restart: it becomes an error first."""
    run("UPDATE jobs SET status = 'error', output = 'Interrompue par un redémarrage du serveur.', ended = to_timestamp(%s) WHERE status = 'running'", (now(),))
    try:
        got = rows("SELECT id, label, status, output, extract(epoch FROM started)::float8 AS started FROM jobs WHERE NOT hidden ORDER BY started DESC LIMIT %s", (limit,))
    except psycopg.Error:
        return []
    return [{**j, "announced": True} for j in reversed(got)]


def message(request, reply, tier=None):
    run("INSERT INTO messages VALUES (to_timestamp(%s), %s, %s, %s)", (now(), request[:500], reply[:500], tier))


def action(kind, detail=""):
    run("INSERT INTO actions VALUES (to_timestamp(%s), %s, %s)", (now(), kind, str(detail)[:300]))


def scan(res):
    devices = [{k: d.get(k) for k in ("ip", "name", "label", "online")} for d in res.get("devices", [])]
    run("INSERT INTO scans VALUES (to_timestamp(%s), %s, %s, %s)", (now(), res.get("subnet", ""), sum(1 for d in devices if d["online"]), Jsonb(devices)))


def vitals(latest):
    if latest.get("cpu") is not None:
        run("INSERT INTO vitals VALUES (to_timestamp(%s), %s, %s, %s, %s, %s, %s)", (now(), *(latest[k] for k in ("cpu", "ram", "disk", "net_down", "net_up", "load"))))


def purge():
    """Delete what is older than a month. With TimescaleDB the policy already drops the hypertables' old days: only the jobs are left to do."""
    cutoff = now() - KEEP_DAYS * 86400
    tables = ["jobs"] if timescale else list(TABLES)
    return sum(run(f"DELETE FROM {t} WHERE {TABLES[t]} < to_timestamp(%s)", (cutoff,)) or 0 for t in tables)


def recent(kind, limit=100):
    if kind not in TABLES:
        raise KeyError(kind)
    return rows(f"SELECT * FROM {kind} ORDER BY {TABLES[kind]} DESC LIMIT %s", (max(1, min(int(limit), 1000)),))


def summary():
    return {"keep_days": KEEP_DAYS, "timescale": timescale,
            **{t: rows(f"SELECT count(*)::int AS n, extract(epoch FROM min({col}))::float8 AS oldest FROM {t}")[0] for t, col in TABLES.items()}}


def loop(latest):
    """A vitals sample every minute, and the purge every hour (and once now)."""
    purge()
    minutes = 0
    while True:
        time.sleep(60)
        vitals(latest)
        minutes += 1
        if minutes % 60 == 0:
            purge()
