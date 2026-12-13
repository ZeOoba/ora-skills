"""Tests for run_hidden: the exit code must survive, which is the launcher's whole job.
Run: python tools/test_run_hidden.py"""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parent / 'run_hidden.py'
# pythonw on Windows (what Task Scheduler runs); plain python elsewhere, e.g. Linux CI.
PYW = Path(sys.executable).with_name('pythonw.exe')
LAUNCHER = str(PYW if PYW.exists() else sys.executable)


class RunHidden(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)

    def launch(self, body, *args):
        script = self.dir / 'child.py'
        script.write_text(body, encoding='utf-8')
        env = {**os.environ, 'ORA_HIDDEN_LOG_DIR': str(self.dir)}
        # No pipes: Task Scheduler gives pythonw no std handles either.
        return subprocess.run([LAUNCHER, str(TOOL), str(script), *args], env=env,
                              timeout=120).returncode

    def test_exit_codes_survive(self):
        for code, want in (('7', 7), ('1', 1), ('0', 0), ('None', 0), ('"message"', 1)):
            with self.subTest(code=code):
                self.assertEqual(self.launch(f'import sys; sys.exit({code})'), want)

    def test_falling_off_the_end_is_success(self):
        self.assertEqual(self.launch('x = 1'), 0)

    def test_crash_is_nonzero_and_logged(self):
        self.assertEqual(self.launch('raise RuntimeError("boom")'), 1)
        self.assertIn('boom', (self.dir / 'launcher-error.log').read_text(encoding='utf-8'))

    def test_syntax_error_is_nonzero_and_logged(self):
        self.assertEqual(self.launch('def ('), 1)
        self.assertIn('SyntaxError',
                      (self.dir / 'launcher-error.log').read_text(encoding='utf-8'))

    def test_no_script_is_an_error(self):
        self.assertEqual(subprocess.run([LAUNCHER, str(TOOL)], timeout=120).returncode, 2)

    def test_args_main_guard_sibling_import_and_printing(self):
        (self.dir / 'sibling.py').write_text('VALUE = 5', encoding='utf-8')
        out = self.dir / 'out.txt'
        body = ('import sys, sibling\n'
                'print("no console"); print("x", file=sys.stderr)\n'
                'if __name__ == "__main__":\n'
                '    open(sys.argv[1], "w").write(f"{sibling.VALUE} {sys.argv[2:]}")\n')
        self.assertEqual(self.launch(body, str(out), '--full'), 0)
        self.assertEqual(out.read_text(), "5 ['--full']")

    def test_child_python_output_is_captured_and_has_no_visible_window(self):
        out = self.dir / 'out.txt'
        probe = 'print("child ok")'
        if os.name == 'nt':
            probe = ('import ctypes; k=ctypes.windll.kernel32; h=k.GetConsoleWindow(); '
                     'print("child ok" if not (h and ctypes.windll.user32.IsWindowVisible(h)) '
                     'else "VISIBLE")')
        body = ('import subprocess, sys\n'
                f'r = subprocess.run([sys.executable, "-c", {probe!r}], '
                'capture_output=True, text=True)\n'
                'open(sys.argv[1], "w").write(r.stdout.strip() + "|" + sys.executable)\n')
        self.assertEqual(self.launch(body, str(out)), 0)
        text, exe = out.read_text().split('|')
        self.assertEqual(text, 'child ok')
        self.assertNotIn('pythonw', exe.lower())


if __name__ == '__main__':
    unittest.main()
