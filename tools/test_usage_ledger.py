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
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import usage_ledger  # noqa: E402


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


NOW = datetime.now(timezone.utc)
OLD = iso(NOW - timedelta(days=50))
OLDER = iso(NOW - timedelta(days=90))
RECENT = iso(NOW - timedelta(days=2))


class SummaryEmptyWindow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def ledger(self, name, mtimes):
        p = os.path.join(self.tmp.name, name)
        write_ledger(p, mtimes)
        return p

    def test_stale_ledger_reports_idle_source(self):
        rc, out = run_summary(self.ledger("stale.jsonl", [OLDER, OLD]), [30])
        self.assertEqual(rc, 0)
        self.assertIn("[30d] sessions=0", out)
        self.assertIn("latest_session_mtime=" + OLD, out)
        self.assertIn("no sessions in 30d window", out)
        self.assertIn("source idle since " + OLD[:10], out)

    def test_stale_ledger_json_span(self):
        rc, out = run_summary(self.ledger("stale.jsonl", [OLDER, OLD]), [30], as_json=True)
        span = json.loads(out)["span"]
        self.assertEqual(span.get("latest_session_mtime"), OLD)
        self.assertEqual(span.get("earliest_session_mtime"), OLDER)

    def test_fresh_ledger_counts_and_has_no_idle_note(self):
        rc, out = run_summary(self.ledger("fresh.jsonl", [OLD, RECENT]), [30])
        self.assertIn("[30d] sessions=1", out)
        self.assertNotIn("source idle", out)

    def test_empty_ledger(self):
        p = os.path.join(self.tmp.name, "empty.jsonl")
        open(p, "w").close()
        rc, out = run_summary(p, [30])
        self.assertEqual(rc, 0)
        self.assertIn("ledger has no session records", out)


if __name__ == "__main__":
    unittest.main(verbosity=2)
