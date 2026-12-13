"""Tests for scripts/main_log_offset_check.py (run: python tests/test_main_log_offset_check.py)."""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'scripts'))
import main_log_offset_check as m  # noqa: E402

NOW = datetime(2026, 12, 11, 15, 42, 52)


class LogOffset(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def _log(self, name, newest: datetime | None, mtime: datetime = NOW) -> Path:
        p = self.tmp / name
        lines = ['no timestamp here']
        if newest is not None:
            lines = [f'{(newest - timedelta(minutes=5)):%Y-%m-%d %H:%M:%S} [info] older',
                     f'{newest:%Y-%m-%d %H:%M:%S} [info] Sync complete: 2 downloaded',
                     '    continuation line without a timestamp']
        p.write_text('\n'.join(lines) + '\n', encoding='utf-8')
        os.utime(p, (mtime.timestamp(), mtime.timestamp()))
        return p

    def _run(self, *paths):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = m.main([a for p in paths for a in ('--log', str(p))])
        return code, json.loads(buf.getvalue())

    def test_one_hour_behind_is_offset(self):
        # the 2026-12-11 case: mtime 15:42:52 local, newest line 14:42:52
        code, out = self._run(self._log('a.log', NOW - timedelta(hours=1)))
        self.assertEqual((code, out['verdict']), (1, 'OFFSET'))
        self.assertEqual(out['logs'][0]['offset_hours'], 1.0)

    def test_same_clock_is_ok(self):
        code, out = self._run(self._log('a.log', NOW - timedelta(seconds=3)))
        self.assertEqual((code, out['verdict']), (0, 'OK'))
        self.assertEqual(out['logs'][0]['offset_hours'], 0.0)

    def test_idle_log_is_uncalibrated_not_ok(self):
        code, out = self._run(self._log('a.log', NOW - timedelta(hours=3, minutes=7)))
        self.assertEqual((code, out['verdict']), (3, 'UNCALIBRATED'))

    def test_no_timestamped_line_is_uncalibrated(self):
        code, out = self._run(self._log('a.log', None))
        self.assertEqual(out['verdict'], 'UNCALIBRATED')

    def test_missing_logs_are_unreadable(self):
        code, out = self._run(self.tmp / 'nope.log')
        self.assertEqual((code, out['verdict']), (2, 'UNREADABLE'))

    def test_one_missing_one_offset_reports_offset(self):
        code, out = self._run(self.tmp / 'nope.log', self._log('b.log', NOW - timedelta(hours=1)))
        self.assertEqual(out['verdict'], 'OFFSET')
        self.assertEqual([r['status'] for r in out['logs']], ['UNREADABLE', 'OFFSET'])

    def test_rule_matches_reimport_correlate(self):
        """Repo-only: this script's offset must equal tools/reimport_correlate._log_offset
        for the same file (skipped when the skill is installed without the repo)."""
        tools = HERE.parent.parent / 'tools'
        if not (tools / 'reimport_correlate.py').is_file():
            self.skipTest('repo tools/ not present')
        sys.path.insert(0, str(tools))
        import reimport_correlate as rc
        self.assertEqual((m.OFFSET_STEP, m.OFFSET_MAX, m.OFFSET_SLACK, m._TAIL_BYTES),
                         (rc.OFFSET_STEP, rc.OFFSET_MAX, rc.OFFSET_SLACK, rc._TAIL_BYTES))
        # boundary gaps (review of adfb115): residual just past the slack, and either side
        # of OFFSET_MAX, so a drifted constant changes at least one result
        cases = [timedelta(hours=1), timedelta(0), timedelta(hours=-2), timedelta(minutes=45),
                 timedelta(hours=3, minutes=7), timedelta(seconds=40), timedelta(hours=15),
                 timedelta(hours=1, seconds=40), timedelta(hours=1, seconds=29),
                 timedelta(hours=13, minutes=45), timedelta(hours=14, seconds=30),
                 timedelta(hours=14, seconds=31)]
        for i, gap in enumerate(cases):
            p = self._log(f'c{i}.log', NOW - gap)
            row = m.read_log(p)
            theirs = rc._log_offset(p)
            if row['status'] == 'UNCALIBRATED':
                self.assertEqual(theirs, timedelta(0), f'gap {gap}')
            else:
                self.assertEqual(timedelta(hours=row['offset_hours']), theirs, f'gap {gap}')


if __name__ == '__main__':
    unittest.main()
