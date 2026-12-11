"""Tests for tools/review_bundle.py (run: python tools/test_review_bundle.py)."""
import contextlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import review_bundle as rb  # noqa: E402


def _g(repo, *args):
    return subprocess.run(['git', '-C', str(repo), *args], check=True, capture_output=True,
                          text=True).stdout.strip()


class ReviewBundle(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.repo = self.tmp / 'repo'
        self.repo.mkdir()
        _g(self.repo, 'init', '-q', '-b', 'main')
        _g(self.repo, 'config', 'user.email', 't@example.invalid')
        _g(self.repo, 'config', 'user.name', 't')
        _g(self.repo, 'config', 'core.autocrlf', 'false')
        (self.repo / 'keep.txt').write_text('keep\n')
        (self.repo / 'mod.txt').write_text('old\n')
        (self.repo / 'gone.txt').write_text('bye\n')
        (self.repo / 'old_name.txt').write_text('same content for rename\n' * 5)
        _g(self.repo, 'add', '-A')
        _g(self.repo, 'commit', '-q', '-m', 'base')
        self.base = _g(self.repo, 'rev-parse', 'HEAD')
        _g(self.repo, 'update-ref', 'refs/remotes/origin/main', self.base)
        _g(self.repo, 'checkout', '-q', '-b', 'feature')
        (self.repo / 'mod.txt').write_text('new\n')
        (self.repo / 'sub').mkdir()
        (self.repo / 'sub' / 'add.txt').write_text('added\n')
        _g(self.repo, 'rm', '-q', 'gone.txt')
        _g(self.repo, 'mv', 'old_name.txt', 'new_name.txt')
        _g(self.repo, 'add', '-A')
        _g(self.repo, 'commit', '-q', '-m', 'change')
        self.head = _g(self.repo, 'rev-parse', 'HEAD')
        self.out = self.tmp / 'bundle'

    def _run(self, *extra):
        buf, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(err):
            code = rb.main(['--repo', str(self.repo), '--head', 'feature', '--out',
                            str(self.out), *extra])
        return code, buf.getvalue(), err.getvalue()

    def test_bundle_has_diff_head_base_and_manifest(self):
        code, out, err = self._run()
        self.assertEqual(code, 0, err)
        m = json.loads((self.out / 'manifest.json').read_text(encoding='utf-8'))
        self.assertEqual(m['base'], self.base, 'default base is the merge-base with origin/main')
        self.assertEqual(m['head'], self.head)
        by = {f['path']: f for f in m['files']}
        self.assertEqual(by['mod.txt']['status'], 'M')
        self.assertEqual((self.out / 'head' / 'mod.txt').read_text(), 'new\n')
        self.assertEqual((self.out / 'base' / 'mod.txt').read_text(), 'old\n')
        self.assertEqual(by['sub/add.txt']['status'], 'A')
        self.assertTrue((self.out / 'head' / 'sub' / 'add.txt').is_file())
        self.assertFalse((self.out / 'base' / 'sub' / 'add.txt').exists())
        self.assertEqual(by['gone.txt']['status'], 'D')
        self.assertTrue((self.out / 'base' / 'gone.txt').is_file())
        self.assertFalse((self.out / 'head' / 'gone.txt').exists())
        self.assertEqual(by['new_name.txt']['status'], 'R')
        self.assertEqual(by['new_name.txt']['old_path'], 'old_name.txt')
        self.assertTrue((self.out / 'base' / 'old_name.txt').is_file())
        self.assertNotIn('keep.txt', by)
        patch = (self.out / 'diff.patch').read_text(encoding='utf-8')
        self.assertIn('-old', patch)
        self.assertIn('+new', patch)
        self.assertIn(self.head[:12], (self.out / 'README.txt').read_text(encoding='utf-8'))

    def test_bytes_are_as_committed_not_the_working_tree(self):
        (self.repo / 'mod.txt').write_text('uncommitted edit\n')
        code, _, err = self._run()
        self.assertEqual(code, 0, err)
        self.assertEqual((self.out / 'head' / 'mod.txt').read_text(), 'new\n')

    def test_explicit_base(self):
        code, _, err = self._run('--base', self.head)
        self.assertEqual(code, 0, err)
        m = json.loads((self.out / 'manifest.json').read_text(encoding='utf-8'))
        self.assertEqual(m['files'], [])

    def test_existing_out_is_refused(self):
        self.out.mkdir()
        code, _, err = self._run()
        self.assertEqual(code, 1)
        self.assertIn('already exists', err)

    def test_bad_head_fails_cleanly(self):
        buf = io.StringIO()
        with contextlib.redirect_stderr(buf):
            code = rb.main(['--repo', str(self.repo), '--head', 'no-such-ref', '--out',
                            str(self.out)])
        self.assertEqual(code, 1)
        self.assertFalse(self.out.exists())

    def test_unsafe_path_is_refused(self):
        for bad in ('../escape.txt', 'x\\..\\..\\escape.txt', 'C:/x.txt', 'a:stream',
                    '/abs.txt', 'a//b', './a'):
            with self.assertRaises(RuntimeError, msg=bad):
                rb._safe(bad)

    def test_backslash_tree_entry_cannot_escape_and_leaves_nothing(self):
        blob = subprocess.run(['git', '-C', str(self.repo), 'hash-object', '-w', '--stdin'],
                              input='pwn\n', capture_output=True, text=True,
                              check=True).stdout.strip()
        tree = subprocess.run(['git', '-C', str(self.repo), 'mktree'],
                              input=f'100644 blob {blob}\tx\\..\\..\\escaped.txt\n',
                              capture_output=True, text=True, check=True).stdout.strip()
        evil = _g(self.repo, 'commit-tree', tree, '-p', self.base, '-m', 'evil')
        buf = io.StringIO()
        with contextlib.redirect_stderr(buf):
            code = rb.main(['--repo', str(self.repo), '--head', evil, '--base', self.base,
                            '--out', str(self.out)])
        self.assertEqual(code, 1)
        self.assertFalse((self.tmp / 'escaped.txt').exists())
        self.assertFalse(self.out.exists())
        self.assertFalse(self.out.with_name(self.out.name + '.partial').exists())

    def test_non_ascii_name(self):
        (self.repo / 'caf\u00e9.txt').write_text('x\n', encoding='utf-8')
        _g(self.repo, 'add', '-A')
        _g(self.repo, 'commit', '-q', '-m', 'accent')
        code, _, err = self._run()
        self.assertEqual(code, 0, err)
        self.assertTrue((self.out / 'head' / 'caf\u00e9.txt').is_file())

    def _crafted(self, names):
        """A commit on base whose tree holds exactly `names` (each its own content)."""
        lines = []
        for n in names:
            blob = subprocess.run(['git', '-C', str(self.repo), 'hash-object', '-w', '--stdin'],
                                  input=f'content of {n}\n', capture_output=True, text=True,
                                  check=True).stdout.strip()
            lines.append(f'100644 blob {blob}\t{n}\n')
        # bytes: text-mode stdin on Windows turns \n into \r\n, naming the file 'A.txt\r'
        tree = subprocess.run(['git', '-C', str(self.repo), 'mktree'],
                              input=''.join(lines).encode('utf-8'), capture_output=True,
                              check=True).stdout.decode().strip()
        return _g(self.repo, 'commit-tree', tree, '-p', self.base, '-m', 'crafted')

    def _run_rev(self, rev):
        buf = io.StringIO()
        with contextlib.redirect_stderr(buf):
            code = rb.main(['--repo', str(self.repo), '--head', rev, '--base', self.base,
                            '--out', str(self.out)])
        return code, buf.getvalue()

    def test_case_colliding_names_fail_cleanly(self):
        code, err = self._run_rev(self._crafted(['A.txt', 'a.txt']))
        if code == 0:   # only acceptable when both files really exist with their own bytes
            self.assertEqual((self.out / 'head' / 'A.txt').read_text(), 'content of A.txt\n')
            self.assertEqual((self.out / 'head' / 'a.txt').read_text(), 'content of a.txt\n')
            return
        self.assertEqual(code, 1)
        self.assertIn('collides', err)
        self.assertFalse(self.out.exists())
        self.assertFalse(self.out.with_name(self.out.name + '.partial').exists())

    def test_windows_hostile_names_are_refused(self):
        for bad in ('NUL', 'con.txt', 'sub/COM1.log', 'a.txt.', 'b.txt ', '.. /x.txt'):
            with self.assertRaises(RuntimeError, msg=bad):
                rb._safe(bad)
        for ok in ('a..b.txt', 'console.txt', 'nul_report.md', '.gitignore'):
            rb._safe(ok)


if __name__ == '__main__':
    unittest.main()
