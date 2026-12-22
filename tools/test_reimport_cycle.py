"""Tests for reimport_cycle.gate_failures (pure gate logic).

Stdlib only — run with `python tools/test_reimport_cycle.py` (no pytest).

Converted 2026-09-23 from bare pytest-style `def test_*` functions, which
`python <file>` (tools/run_suite.sh) never executed: the file exited 0 having
run zero tests and was reported `ok`. run_suite.sh now fails any file that
does not print `Ran N tests` with N >= 1.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reimport_cycle as rc  # noqa: E402

SKILL = "loi-generation"  # exists in the repo
clean = lambda s: False  # noqa: E731
dirty = lambda s: True  # noqa: E731
no_plugin = lambda s: None  # noqa: E731


class GateFailures(unittest.TestCase):
    def test_clean_standalone_passes(self):
        self.assertEqual(rc.gate_failures(SKILL, no_plugin, clean, set(), ""), [])

    def test_plugin_member_stops(self):
        bad = rc.gate_failures(SKILL, lambda s: "ora-ops", clean, set(), "")
        self.assertTrue(any("plugin member" in b for b in bad), bad)

    def test_dirty_tree_stops(self):
        bad = rc.gate_failures(SKILL, no_plugin, dirty, set(), "")
        self.assertTrue(any("dirty" in b for b in bad), bad)

    def test_missing_skill_stops(self):
        bad = rc.gate_failures("no-such-skill-xyz", no_plugin, clean, set(), "")
        self.assertTrue(any("SKILL.md" in b for b in bad), bad)

    def test_cache_ahead_stops_only_consumer(self):
        rep = f"  target-markets.json: CACHE-AHEAD {SKILL}"
        self.assertTrue(rc.gate_failures(SKILL, no_plugin, clean, {SKILL}, rep))
        self.assertEqual(rc.gate_failures(SKILL, no_plugin, clean, set(), rep), [])

    def test_ok_dep_report_passes_consumer(self):
        rep = f"  target-markets.json: OK\n     in sync: {SKILL}"
        self.assertEqual(rc.gate_failures(SKILL, no_plugin, clean, {SKILL}, rep), [])

    def test_every_bad_label_stops(self):
        # Pinned labels, not just rc.BAD_DEP_LABELS: dropping one from the tuple
        # must fail here rather than silently shrink the loop.
        for lbl in sorted({"CACHE-AHEAD", "DIVERGENT", "UNKNOWN"} | set(rc.BAD_DEP_LABELS)):
            with self.subTest(label=lbl):
                self.assertTrue(
                    rc.gate_failures(SKILL, no_plugin, clean, {SKILL}, f"dep: {lbl} {SKILL}"))



class PrepStopsWhenSharedDepsDidNotRun(unittest.TestCase):
    """shared-deps exits 2 (no rows) when an install root is unreadable; prep must not
    read the empty output as a clean shared-dep gate (2026-11-23 refute, round 2)."""

    def test_nonzero_shared_deps_stops_prep(self):
        import io
        import subprocess
        import tempfile
        import unittest.mock
        from contextlib import redirect_stdout
        failed = subprocess.CompletedProcess([], 2, stdout='', stderr='install root unreadable')
        with unittest.mock.patch.object(rc, '_run', return_value=failed) as run,                 unittest.mock.patch.object(rc, '_git_dirty', return_value=False),                 redirect_stdout(io.StringIO()) as out:
            code = rc.cmd_prep(['loi-generation'], Path(tempfile.mkdtemp()) / 'out')
        self.assertEqual(code, 1)
        self.assertIn('shared-deps check did not run', out.getvalue())
        self.assertEqual(run.call_count, 1, 'nothing may be packaged after the gate stops')


class CloseSweepIsStrict(unittest.TestCase):
    """2026-12-11: the closing sweep printed "repo_first_check.py: exit 0" while
    deal-execution sat DIVERGENT, because the default sweep always exits 0. close now runs
    it with --strict, and a strict non-zero fails close."""

    def _close(self, sweep_rc):
        import io
        import subprocess
        import tempfile
        import unittest.mock as m
        from contextlib import redirect_stdout
        calls = []

        def fake_run(args, echo=True):
            calls.append(list(args))
            rc_ = sweep_rc if Path(args[0]).name == 'repo_first_check.py' else 0
            return subprocess.CompletedProcess(args, rc_, stdout='x\n', stderr='')
        with m.patch.object(rc, '_run', side_effect=fake_run), \
                m.patch.object(rc, 'REPO', Path(tempfile.mkdtemp())), \
                m.patch.object(rc._rcor, 'install_snapshot', return_value={}), \
                m.patch.object(rc._rcor, 'mark_logged'), \
                m.patch.object(rc._claims, 'foreign_holder', return_value=None), \
                m.patch.object(rc._claims, 'release'), \
                redirect_stdout(io.StringIO()) as out:
            code = rc.cmd_close(['demo-skill'], None, clear=False, sweep=True)
        return code, calls, out.getvalue()

    def test_sweep_runs_repo_first_check_strict(self):
        code, calls, _ = self._close(0)
        self.assertEqual(code, 0)
        rfc = [c for c in calls if Path(c[0]).name == 'repo_first_check.py']
        self.assertEqual(len(rfc), 1)
        self.assertIn('--strict', rfc[0])

    def test_strict_finding_fails_close(self):
        code, _, out = self._close(4)
        self.assertEqual(code, 1)
        self.assertIn('closing sweep reported findings', out)



class CloseNoteKeepsConfirmation(unittest.TestCase):
    """2026-12-15: close --note "re-imported on second Save click" replaced the
    CONFIRMED line, so pending_reimport's log-before-clear guard refused a verified
    install. The note is now kept AND the confirmation line is always written."""

    def test_custom_note_still_records_confirmation(self):
        import datetime as dt
        import io
        import subprocess
        import tempfile
        import unittest.mock as m
        from contextlib import redirect_stdout
        import shutil
        import pending_reimport as pr
        repo = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, repo, True)
        ok = lambda args, echo=True: subprocess.CompletedProcess(args, 0, stdout='', stderr='')
        with m.patch.object(rc, '_run', side_effect=ok), \
                m.patch.object(rc, 'REPO', repo), \
                m.patch.object(rc._rcor, 'install_snapshot', return_value={}), \
                m.patch.object(rc._rcor, 'mark_logged'), \
                m.patch.object(rc._claims, 'foreign_holder', return_value=None), \
                m.patch.object(rc._claims, 'release'), \
                redirect_stdout(io.StringIO()):
            code = rc.cmd_close(['demo-skill'], 're-imported on second Save click',
                                clear=False, sweep=False)
        self.assertEqual(code, 0)
        entry = (repo / '_staging' / dt.date.today().isoformat()
                 / 'reimport_cycle_entry.md').read_text(encoding='utf-8')
        self.assertIn('re-imported on second Save click', entry)
        self.assertIn('reimport_correlate CONFIRMED.', entry)
        self.assertTrue(pr._CONFIRM_RE.search(entry))

    def _entry(self, version):
        import datetime as dt
        import io
        import shutil
        import subprocess
        import tempfile
        import unittest.mock as m
        from contextlib import redirect_stdout
        repo = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, repo, True)
        ok = lambda args, echo=True: subprocess.CompletedProcess(args, 0, stdout='', stderr='')
        with m.patch.object(rc, '_run', side_effect=ok), m.patch.object(rc, 'REPO', repo), \
                m.patch.object(rc._rcor, 'install_snapshot', return_value={}), \
                m.patch.object(rc._rcor, 'mark_logged'), \
                m.patch.object(rc._rcor, '_cache_version', return_value=version), \
                m.patch.object(rc._claims, 'foreign_holder', return_value=None), \
                m.patch.object(rc._claims, 'release'), redirect_stdout(io.StringIO()):
            self.assertEqual(rc.cmd_close(['demo-skill'], None, clear=False, sweep=False), 0)
        return (repo / '_staging' / dt.date.today().isoformat()
                / 'reimport_cycle_entry.md').read_text(encoding='utf-8')

    def test_two_installs_on_one_day_write_different_entries(self):
        """2026-12-21: the second lease-form-qc install of the day was skipped as a duplicate."""
        a, b = self._entry('2.12.8'), self._entry('2.12.9')
        self.assertIn('demo-skill v2.12.9 reimported via Cowork Save-skill; reimport_correlate CONFIRMED.', b)
        self.assertNotEqual(a, b)

    def test_unreadable_version_still_logs(self):
        self.assertIn('demo-skill reimported via Cowork Save-skill; reimport_correlate CONFIRMED.', self._entry(None))


class ConsoleEncodingNeverCrashes(unittest.TestCase):
    """2026-12-21: close died with UnicodeEncodeError on a cp1252 console, after the append
    and before the ledger clear. Real processes: the crash was in the console codec."""

    def _run_cp1252(self, code):
        import os
        import subprocess
        env = {k: v for k, v in os.environ.items() if k != 'PYTHONUTF8'}
        env['PYTHONIOENCODING'] = 'cp1252'
        return subprocess.run([sys.executable, '-c', code], capture_output=True, env=env,
                              cwd=Path(__file__).resolve().parent)

    def test_child_output_is_decoded_not_replaced(self):
        cp = self._run_cp1252(
            "import reimport_cycle as rc\n"
            "r = rc._run(['-c', 'print(chr(0x2014))'], echo=False)\n"
            "assert r.stdout.strip() == chr(0x2014), ascii(r.stdout)\n")
        self.assertEqual(cp.returncode, 0, cp.stderr)

    def test_main_prints_a_character_the_console_lacks(self):
        cp = self._run_cp1252(
            "import reimport_cycle as rc\n"
            "rc.cmd_close = lambda *a: print(chr(0xFFFD)) or 0\n"
            "assert rc.main(['close', 'demo-skill']) == 0\n")
        self.assertEqual(cp.returncode, 0, cp.stderr)
        self.assertIn(b'\\ufffd', cp.stdout)


if __name__ == '__main__':
    unittest.main()
