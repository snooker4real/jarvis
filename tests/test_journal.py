"""Needs a running Postgres (the tests create and drop their own `jarvis_test` database); without one the file says so and passes nothing."""
import subprocess
import sys
import time

import psycopg

ADMIN = "dbname=postgres connect_timeout=2"
try:
    admin = psycopg.connect(ADMIN, autocommit=True)
except psycopg.Error:
    sys.exit("journal: SKIPPED, no Postgres to talk to")
admin.execute("DROP DATABASE IF EXISTS jarvis_test")
admin.execute("CREATE DATABASE jarvis_test")

import journal

journal.DSN = "dbname=jarvis_test connect_timeout=2"
DAY = 86400
clock = [time.time() - 29.5 * DAY]  # near the real date: with TimescaleDB a clock in 1970 gets its rows dropped by the retention policy mid-test
journal.now = lambda: clock[0]

try:
    # everything is kept for a month, and what is older goes: every table, nothing else
    journal.save_job({"id": "old", "label": "x", "status": "done", "output": "o", "started": clock[0]})
    journal.message("salut", "bonjour", 1); journal.action("tv", "off")
    journal.scan({"subnet": "s", "devices": [{"ip": "1.1.1.1", "name": "a", "label": "", "online": True}]})
    journal.vitals({"cpu": 5.0, "ram": 40.0, "disk": 50.0, "net_down": 1, "net_up": 2, "load": 0.3})
    clock[0] += 29 * DAY
    journal.save_job({"id": "new", "label": "y", "status": "error", "output": "boom \x00 nul", "started": clock[0]})
    journal.purge()
    assert journal.summary()["jobs"]["n"] == 2 and journal.summary()["messages"]["n"] == 1  # 29 days: everything stays
    clock[0] += 2 * DAY
    journal.message("récent", "ok", 2)
    journal.purge()
    s = journal.summary()
    assert s["jobs"]["n"] == 1 and s["keep_days"] == 30
    if not journal.timescale:  # with TimescaleDB the policy drops the old days on its own schedule; the plain tables are purged here
        assert [m["request"] for m in journal.recent("messages")] == ["récent"] and s["actions"]["n"] == s["scans"]["n"] == s["vitals"]["n"] == 0
    print("journal backend:", "timescaledb" if journal.timescale else "plain postgres")

    # a scan keeps who was there, not more; vitals without a sample are not stored
    journal.scan({"subnet": "s", "devices": [{"ip": "1.1.1.1", "name": "a", "label": "Box", "online": True, "mac": "secret"}, {"ip": "1.1.1.2", "online": False}]})
    last = journal.recent("scans", 1)[0]
    assert last["online"] == 1 and last["devices"][0] == {"ip": "1.1.1.1", "name": "a", "label": "Box", "online": True} and isinstance(last["t"], float)
    n = journal.summary()["vitals"]["n"]; journal.vitals({"cpu": None}); assert journal.summary()["vitals"]["n"] == n

    # a job saved twice is one row; jobs come back after a restart, already announced; "efface tout" hides them but keeps the history
    first = journal.recent("jobs", 1)[0]["started"]
    journal.save_job({"id": "new", "label": "y", "status": "done", "output": "fixed", "started": clock[0]})
    got = journal.load_jobs()
    assert [(j["id"], j["status"]) for j in got] == [("new", "done")] and got[0]["announced"] is True and got[0]["started"] == first
    journal.hide_jobs()
    assert journal.load_jobs() == [] and [j["id"] for j in journal.recent("jobs")] == ["new"]

    # a job on record as running when the server stopped comes back as an error, and is not read out again
    journal.save_job({"id": "cut", "label": "z", "status": "running", "output": "", "started": clock[0]})
    assert [r for r in journal.recent("jobs") if r["id"] == "cut"][0]["ended"] is None
    got = {j["id"]: j for j in journal.load_jobs()}
    assert got["cut"]["status"] == "error" and got["cut"]["announced"] is True
    cut = [r for r in journal.recent("jobs") if r["id"] == "cut"][0]
    assert cut["status"] == "error" and "redémarrage" in cut["output"] and cut["ended"] is not None

    # only known tables, a bounded count, newest first
    try:
        journal.recent("pg_user")
        raise SystemExit("unknown table accepted")
    except KeyError:
        pass
    for i in range(5):
        clock[0] += 1; journal.action("k", i)
    assert [a["detail"] for a in journal.recent("actions", 2)] == ["4", "3"] and len(journal.recent("actions", 10 ** 9)) <= 1000

    # a database that goes away never breaks Jarvis: the write logs and returns, and it is tried again later
    admin.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = 'jarvis_test'")
    assert journal.run("INSERT INTO actions VALUES (now(), 'a', 'b')") is None
    journal._retry_at = 0.0
    assert journal.run("INSERT INTO actions VALUES (now(), 'a', 'b')") == 1
    journal.DSN = "host=127.0.0.1 port=1 connect_timeout=1"; journal._conn = None
    import contextlib, io
    journal._failing = False
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        assert journal.run("INSERT INTO actions VALUES (now(), 'a', 'b')") is None and journal.load_jobs() == []  # unreachable: no exception
        for _ in range(5):
            journal.run("INSERT INTO actions VALUES (now(), 'a', 'b')")
    assert len(out.getvalue().splitlines()) == 1  # an outage is one line in the log, not one per write
    print("journal ok")
finally:
    if journal._conn:
        journal._conn.close()
    admin.execute("DROP DATABASE IF EXISTS jarvis_test WITH (FORCE)")
