"""Tests for tools/sweep_capture_prs.py: the verdict rule, plus an end-to-end sweep
against a synthetic origin/clone with gh stubbed (never the live repo or GitHub)."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import sweep_capture_prs as scp  # noqa: E402


class VerdictTests(unittest.TestCase):
    def v(self, files, cap, main):
        return scp.verdict(files, cap.get, main.get)

    def test_landed_when_every_file_matches(self):
        self.assertEqual(self.v(['a/SKILL.md'], {'a/SKILL.md': b'x\n'},
                                {'a/SKILL.md': b'x\n'})[0], scp.LANDED)

    def test_pending_when_one_file_differs(self):
        v, detail = self.v(['a', 'b'], {'a': b'1', 'b': b'2'}, {'a': b'1', 'b': b'3'})
        self.assertEqual(v, scp.PENDING)
        self.assertIn('1/2', detail)

    def test_pending_when_file_missing_on_main(self):
        self.assertEqual(self.v(['a'], {'a': b'1'}, {})[0], scp.PENDING)

    def test_unknown_when_capture_blob_unreadable(self):
        self.assertEqual(self.v(['a'], {}, {'a': b'1'})[0], scp.UNKNOWN)

    def test_unknown_when_no_files(self):
        # An empty diff must never read as "everything landed".
        self.assertEqual(self.v([], {}, {})[0], scp.UNKNOWN)

    def test_eol_and_nul_padding_are_not_differences(self):
        self.assertEqual(self.v(['a'], {'a': b'line\r\nnext\r\n\x00\x00'},
                                {'a': b'line\nnext\n'})[0], scp.LANDED)

    def test_skill_md_yaml_quoting_is_not_a_difference(self):
        cap = b'---\nname: demo\ndescription: "Use when x"\n---\nbody\n'
        main = b'---\nname: demo\ndescription: Use when x\n---\nbody\n'
        self.assertEqual(self.v(['d/SKILL.md'], {'d/SKILL.md': cap},
                                {'d/SKILL.md': main})[0], scp.LANDED)

    def test_comment_names_main_sha_and_keeps_branch(self):
        c = scp.close_comment(2, 'abcdef0123456789')
        self.assertIn('abcdef012345', c)
        self.assertIn('branch is kept', c)


BR = 'capture/runtime-cache-20261211T193353Z'
ONE = ['deal-execution/SKILL.md']
TWO = ['cloudflare/SKILL.md', 'cloudflare/references/r.md', 'cpa-reply-intake/SKILL.md']


def msg(subject, *trailers):
    return subject + '\n\n' + '\n'.join(trailers) + '\n'


def touches_all(sha):
    return {'deal-execution/SKILL.md', 'cloudflare/SKILL.md', 'cpa-reply-intake/SKILL.md'}


def sb(number, files, main, touched=touches_all):
    return scp.superseded_by(number, files, main, touched)


class SupersededTests(unittest.TestCase):
    """Adversarial review 2026-12-11: C1 partial reconcile, C2 revert, C3 prose mention."""

    def test_bare_marker_closes_single_skill_capture(self):
        main = [('m1', msg('deal-execution v1.21', 'Supersedes-Capture: #363'))]
        self.assertEqual(sb(363, ONE, main), ['m1'])

    def test_bare_marker_never_closes_multi_skill_capture(self):  # C1
        main = [('m1', msg('reconcile cloudflare', 'Supersedes-Capture: #346'))]
        self.assertEqual(sb(346, TWO, main), [])

    def test_one_skill_of_two_leaves_it_open(self):  # C1
        main = [('m1', msg('x', 'Supersedes-Capture: #346 cloudflare'))]
        self.assertEqual(sb(346, TWO, main), [])

    def test_trailers_covering_every_skill_close_it(self):
        main = [('m1', msg('x', 'Supersedes-Capture: #346 cloudflare')),
                ('m2', msg('y', 'Supersedes-Capture: #346 cpa-reply-intake'))]
        self.assertEqual(sb(346, TWO, main), ['m1', 'm2'])

    def test_one_trailer_listing_every_skill(self):
        main = [('m1', msg('x', 'Supersedes-Capture: #346 cloudflare, cpa-reply-intake'))]
        self.assertEqual(sb(346, TWO, main), ['m1'])

    def test_reverted_marker_commit_does_not_count(self):  # C2
        sha = 'aaaa1111' + '0' * 32
        main = [(sha, msg('x', 'Supersedes-Capture: #363')),
                ('m2', msg('Revert "x" (#999)', f'This reverts commit {sha}.'))]
        self.assertEqual(sb(363, ONE, main), [])

    def test_prose_mentions_never_close(self):  # C3
        main = [('m1', f'merge-ready: {BR} is NOT a merge candidate'),
                ('m2', 'capture a9e413d still pending, not reconciled'),
                ('m3', 'see Supersedes-Capture: #363 in the next PR')]  # not line-anchored
        self.assertEqual(sb(363, ONE, main), [])

    def test_marker_for_another_pr_does_not(self):
        main = [('m1', msg('x', 'Supersedes-Capture: #3630', 'Supersedes-Capture: #36'))]
        self.assertEqual(sb(363, ONE, main), [])

    def test_wrong_skill_name_does_not(self):
        main = [('m1', msg('x', 'Supersedes-Capture: #363 lease-form-qc'))]
        self.assertEqual(sb(363, ONE, main), [])

    def test_no_skills_or_no_commits(self):
        self.assertEqual(sb(1, [], [('m1', 'Supersedes-Capture: #1')]), [])
        self.assertEqual(sb(1, ONE, []), [])

    def test_prose_after_names_ignores_the_trailer(self):  # round 2, N1
        for trailer in ('Supersedes-Capture: #346 cloudflare only; cpa-reply-intake still pending',
                        'Supersedes-Capture: #346 not cloudflare'):
            main = [('m1', msg('x', trailer))]
            self.assertEqual(sb(346, TWO, main), [], trailer)

    def test_name_outside_capture_ignores_the_trailer(self):  # N1
        main = [('m1', msg('x', 'Supersedes-Capture: #346 cloudflare cpa-reply-intake extra'))]
        self.assertEqual(sb(346, TWO, main), [])

    def test_repo_root_file_blocks_marker_close(self):  # N3
        main = [('m1', msg('x', 'Supersedes-Capture: #346 cloudflare'))]
        self.assertEqual(sb(346, ['cloudflare/SKILL.md', 'shared-deps.json'], main), [])

    def test_trailer_commit_must_touch_the_named_skill(self):  # N12 decision
        main = [('m1', msg('x', 'Supersedes-Capture: #363'))]
        self.assertEqual(sb(363, ONE, main, touched=lambda sha: {'other/SKILL.md'}), [])
        self.assertEqual(sb(363, ONE, main, touched=lambda sha: set()), [])

    def test_crlf_trailer(self):
        main = [('m1', 'x\r\n\r\nSupersedes-Capture: #363 deal-execution\r\n')]
        self.assertEqual(sb(363, ONE, main), ['m1'])

    def test_capture_skills(self):
        self.assertEqual(scp.capture_skills(['a/SKILL.md', 'a/r/x.md', 'b/SKILL.md', 'top.md']),
                         {'a', 'b'})

    def test_comment_names_superseding_commit(self):
        self.assertIn('`m1`', scp.close_comment(1, 'f' * 40, ['m1']))


def _git(cwd, *args):
    subprocess.run(['git', '-C', str(cwd), *args], check=True, capture_output=True)


class EndToEndTests(unittest.TestCase):
    """origin (bare) <- seed clone; two capture branches: one whose file later lands on
    main verbatim, one whose file never does."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.origin = root / 'origin.git'
        _git(root, 'init', '--bare', '-b', 'main', str(self.origin))
        seed = root / 'seed'
        _git(root, 'clone', '-q', str(self.origin), str(seed))
        for k, v in (('user.email', 't@example.invalid'), ('user.name', 't'),
                     ('commit.gpgsign', 'false')):
            _git(seed, 'config', k, v)
        (seed / 'a').mkdir()
        (seed / 'a' / 'SKILL.md').write_text('v1\n', encoding='utf-8')
        _git(seed, 'add', '.')
        _git(seed, 'commit', '-qm', 'base')
        _git(seed, 'push', '-q', 'origin', 'main')
        for branch, rel, body in (('capture/runtime-cache-1', 'a/SKILL.md', 'v2\n'),
                                  ('capture/runtime-cache-2', 'b/SKILL.md', 'only-cache\n')):
            _git(seed, 'switch', '-qc', branch, 'main')
            (seed / rel).parent.mkdir(exist_ok=True)
            (seed / rel).write_text(body, encoding='utf-8')
            _git(seed, 'add', '.')
            _git(seed, 'commit', '-qm', branch)
            _git(seed, 'push', '-q', 'origin', branch)
        # The reconcile PR lands capture 1's content on main (as a new commit, not a merge).
        _git(seed, 'switch', '-q', 'main')
        (seed / 'a' / 'SKILL.md').write_text('v2\n', encoding='utf-8')
        _git(seed, 'commit', '-qam', 'reconcile a')
        _git(seed, 'push', '-q', 'origin', 'main')
        self.clone = root / 'clone'
        _git(root, 'clone', '-q', str(self.origin), str(self.clone))

        self.closed, self.real_gh = [], scp._gh
        prs = [{'number': 10, 'headRefName': 'capture/runtime-cache-1', 'title': 't'},
               {'number': 11, 'headRefName': 'capture/runtime-cache-2', 'title': 't'},
               {'number': 12, 'headRefName': 'feature/x', 'title': 'not a capture'}]

        def fake_gh(repo, *args):
            if args[:2] == ('pr', 'list'):
                return json.dumps(prs)
            if args[:2] == ('pr', 'close'):
                self.closed.append(int(args[2]))
                return ''
            raise AssertionError(args)
        scp._gh = fake_gh
        self.lines = []

    def tearDown(self):
        scp._gh = self.real_gh
        self.tmp.cleanup()

    def test_closes_only_the_landed_capture(self):
        rc = scp.sweep(self.clone, log=self.lines.append)
        self.assertEqual(rc, 0)
        self.assertEqual(self.closed, [10])
        text = '\n'.join(self.lines)
        self.assertIn('#10 capture/runtime-cache-1: LANDED', text)
        self.assertIn('#11 capture/runtime-cache-2: PENDING', text)
        self.assertNotIn('#12', text)

    def test_reconcile_with_marker_closes_a_divergent_capture(self):
        seed = Path(self.tmp.name) / 'seed'
        (seed / 'b').mkdir(exist_ok=True)
        (seed / 'b' / 'SKILL.md').write_text('only-cache\nplus main hunk\n', encoding='utf-8')
        _git(seed, 'add', '.')
        _git(seed, 'commit', '-qm', 'reconcile b\n\nSupersedes-Capture: #11 b')
        _git(seed, 'push', '-q', 'origin', 'main')
        rc = scp.sweep(self.clone, log=self.lines.append)
        self.assertEqual(rc, 0)
        self.assertEqual(self.closed, [10, 11])
        self.assertIn('superseded by', '\n'.join(self.lines))

    def test_dry_run_closes_nothing(self):
        rc = scp.sweep(self.clone, dry_run=True, log=self.lines.append)
        self.assertEqual(rc, 0)
        self.assertEqual(self.closed, [])
        self.assertIn('would close', '\n'.join(self.lines))


if __name__ == '__main__':
    unittest.main()
