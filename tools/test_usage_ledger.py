"""Tests for usage_ledger summary: an empty window must explain itself.

Written 2026-12-18. `summary --days 30` printed `[30d] sessions=0` and only the
EARLIEST session mtime. The ledger was complete: every Cowork audit.jsonl had been
captured, and the newest dated 2026-10-29, the day before the LAMS fleet went dark.
That output was read as a broken ledger. The summary now reports the NEWEST session
mtime, and on an empty window it says the source has been idle since that date.

Run: python tools/test_usage_ledger.py
"""
import io
import json
import os
import sys
import tempfile
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import usage_ledger  # noqa: E402

FAILURES = []


def check(label, cond, detail=""):
    if cond:
        print("  ok   %s" % label)
    else:
        print("  FAIL %s\n       %s" % (label, detail))
        FAILURES.append(label)


def iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def write_ledger(path, mtimes):
    with open(path, "w", encoding="utf-8") as f:
        for i, m in enumerate(mtimes):
            f.write(json.dumps({"kind": "session", "ts": m, "session": "s%d" % i, "mtime": m,
                                "bytes": 10, "counts": {"Notion": {"fetch": 1}}, "skills": {}}) + "\n")


def run_summary(ledger, days, as_json=False):
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = usage_ledger.cmd_summary(SimpleNamespace(ledger=ledger, days=days, json=as_json))
    return rc, buf.getvalue()


now = datetime.now(timezone.utc)
old, older = iso(now - timedelta(days=50)), iso(now - timedelta(days=90))
recent = iso(now - timedelta(days=2))

with tempfile.TemporaryDirectory() as d:
    stale = os.path.join(d, "stale.jsonl")
    write_ledger(stale, [older, old])

    print("stale ledger (newest session 50 days old)")
    rc, out = run_summary(stale, [30])
    check("exit 0", rc == 0, rc)
    check("window still reports sessions=0", "[30d] sessions=0" in out, out)
    check("prints newest session mtime", "latest_session_mtime=" + old in out, out)
    check("empty window explains source idle since newest session",
          "no sessions in 30d window" in out and "source idle since " + old[:10] in out, out)

    rc, out = run_summary(stale, [30], as_json=True)
    j = json.loads(out)
    check("json span carries latest_session_mtime", j["span"].get("latest_session_mtime") == old, j["span"])
    check("json span keeps earliest_session_mtime", j["span"].get("earliest_session_mtime") == older, j["span"])

    fresh = os.path.join(d, "fresh.jsonl")
    write_ledger(fresh, [old, recent])
    print("fresh ledger (one session 2 days old)")
    rc, out = run_summary(fresh, [30])
    check("window counts the recent session", "[30d] sessions=1" in out, out)
    check("no idle note when the window has sessions", "source idle" not in out, out)

    empty = os.path.join(d, "empty.jsonl")
    open(empty, "w").close()
    print("empty ledger")
    rc, out = run_summary(empty, [30])
    check("empty ledger exits 0", rc == 0, rc)
    check("empty ledger says ledger has no sessions", "ledger has no session records" in out, out)

if FAILURES:
    print("\n%d FAILED: %s" % (len(FAILURES), ", ".join(FAILURES)))
    sys.exit(1)
print("\nall passed")
