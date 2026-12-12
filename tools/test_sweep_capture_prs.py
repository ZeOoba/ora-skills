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


# ---------------------------------------------------------------- reconcile-claim marker (F9)

def _iso(minutes_ago):
    import datetime
    # claim_work writes (and _parse_iso reads) second precision, no microseconds.
    return (datetime.datetime.now()
            - datetime.timedelta(minutes=minutes_ago)).strftime('%Y-%m-%dT%H:%M:%S')


class FakeClaimLib:
    """Minimal stand-in for ~/.claude/hooks/lib/claim_work.py's read API, so these tests
    run where claim_work is absent (CI). Same contract: find_claim fails OPEN (a missing
    dir or an unreadable file reads as no claim), which is exactly why the sweep must do
    its own reachability checks."""
    MAX_CLAIM_FILES = 512
    TTL = 120

    def __init__(self, base):
        self.CLAIMS_DIR = str(base)

    def claim_path(self, slug, base_dir=None):
        return os.path.join(base_dir or self.CLAIMS_DIR, slug + '.json')

    def _read(self, slug, base_dir):
        try:
            with open(self.claim_path(slug, base_dir), encoding='utf-8') as f:
                d = json.load(f)
        except Exception:
            return None
        if not isinstance(d, dict):
            return None
        import datetime
        try:
            age = (datetime.datetime.now()
                   - datetime.datetime.fromisoformat(d['claimed_at'])).total_seconds() / 60
        except Exception:
            age = None
        return {**d, 'slug': slug, 'age_minutes': age}

    def find_claim(self, slug, base_dir=None):
        c = self._read(slug, base_dir)
        if c and c['age_minutes'] is not None and 0 <= c['age_minutes'] <= self.TTL:
            return c
        return None

    def read_stale_claim(self, slug, base_dir=None):
        c = self._read(slug, base_dir)
        if c and c['age_minutes'] is not None and 0 <= c['age_minutes'] <= self.TTL:
            return None
        return c


def _real_claim_lib():
    import reimport_claims
    return reimport_claims.load_lib()


class ReconcileClaimTests(unittest.TestCase):
    """A PENDING capture says, per skill, whether a live reconcile-<skill> claim exists.
    A store that is missing or unreadable is UNKNOWN, never "no claim"."""

    LIB = FakeClaimLib

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Path(self.tmp.name) / 'active-work'
        self.store.mkdir()
        self.lib = self.make_lib()

    def tearDown(self):
        self.tmp.cleanup()

    def make_lib(self):
        return FakeClaimLib(self.store)

    def put(self, skill, minutes_ago=5, raw=None):
        path = Path(self.lib.claim_path(f'reconcile-{skill}', str(self.store)))
        path.write_text(raw if raw is not None else json.dumps({
            'session_id': 'sess-123', 'description': f'reconcile {skill}',
            'claimed_at': _iso(minutes_ago), 'title': f'reconcile {skill}'}),
            encoding='utf-8')

    def status(self, *skills):
        return scp.reconcile_claims(set(skills), lib=self.lib, base_dir=str(self.store))

    def test_claimed(self):
        self.put('a')
        st = self.status('a')
        self.assertEqual(st['a'][0], scp.CLAIMED)
        self.assertIn('sess-123', st['a'][1])

    def test_unclaimed_empty_store(self):
        self.assertEqual(self.status('a')['a'][0], scp.UNCLAIMED)

    def test_expired_claim_is_unclaimed(self):
        self.put('a', minutes_ago=600)
        st = self.status('a')
        self.assertEqual(st['a'][0], scp.UNCLAIMED)
        self.assertIn('expired', st['a'][1])

    def test_other_slugs_do_not_count(self):
        # A reimport claim, or a reconcile claim on a different skill, is not this one.
        Path(self.lib.claim_path('reimport-a', str(self.store))).write_text(
            json.dumps({'session_id': 's', 'claimed_at': _iso(1)}), encoding='utf-8')
        self.put('b')
        st = self.status('a', 'b')
        self.assertEqual(st['a'][0], scp.UNCLAIMED)
        self.assertEqual(st['b'][0], scp.CLAIMED)

    def test_missing_store_is_unknown(self):
        self.store.rmdir()
        st = self.status('a', 'b')
        self.assertEqual({v[0] for v in st.values()}, {scp.UNKNOWN})

    def test_store_path_is_a_file_is_unknown(self):
        self.store.rmdir()
        self.store.write_text('not a dir', encoding='utf-8')
        self.assertEqual(self.status('a')['a'][0], scp.UNKNOWN)

    def test_unreadable_claim_file_is_unknown(self):
        # find_claim fails open on a corrupt file; the sweep must not read that as "none".
        self.put('a', raw='{not json')
        self.assertEqual(self.status('a')['a'][0], scp.UNKNOWN)

    def test_unparseable_timestamp_is_unknown(self):
        self.put('a', raw=json.dumps({'session_id': 's', 'claimed_at': 'yesterday'}))
        self.assertEqual(self.status('a')['a'][0], scp.UNKNOWN)

    def test_future_dated_claim_is_unknown(self):
        # Neither live nor expired per claim_work: never a false "no claim".
        self.put('a', minutes_ago=-30)
        st = self.status('a')
        self.assertEqual(st['a'][0], scp.UNKNOWN)

    def test_store_over_scan_cap_is_unknown(self):
        self.lib.MAX_CLAIM_FILES = 2
        for i in range(3):
            Path(self.lib.claim_path(f'x-{i}', str(self.store))).write_text('{}', encoding='utf-8')
        self.assertEqual(self.status('a')['a'][0], scp.UNKNOWN)

    def test_no_claim_lib_is_unknown(self):
        st = scp.reconcile_claims({'a'}, lib=None)
        self.assertEqual(st['a'][0], scp.UNKNOWN)

    def test_lib_raising_is_unknown(self):
        def boom(*a, **k):
            raise OSError('denied')
        self.lib.find_claim = boom
        self.assertEqual(self.status('a')['a'][0], scp.UNKNOWN)

    def test_note_marks_unclaimed_and_never_says_no_claim_for_unknown(self):
        note = scp.claim_note({'a': (scp.UNCLAIMED, ''), 'b': (scp.CLAIMED, 'session s'),
                               'c': (scp.UNKNOWN, 'claims store missing')})
        self.assertIn('a NO RECONCILE CLAIM', note)
        self.assertIn('b claimed by session s', note)
        self.assertIn('c UNKNOWN', note)
        self.assertNotIn('\n', scp.claim_note({'a': (scp.CLAIMED, 'session s ("x\nfake line")')}))
        unknown_only = scp.claim_note({'c': (scp.UNKNOWN, 'claims store missing')})
        self.assertNotIn('NO RECONCILE CLAIM', unknown_only)

    def test_note_for_capture_with_no_skill_dir(self):
        self.assertIn('n/a', scp.claim_note({}))

    def test_reads_only(self):
        self.put('a')
        before = sorted((p.name, p.stat().st_mtime_ns) for p in self.store.iterdir())
        self.status('a', 'b')
        after = sorted((p.name, p.stat().st_mtime_ns) for p in self.store.iterdir())
        self.assertEqual(before, after)


@unittest.skipUnless(_real_claim_lib() is not None, 'claim_work.py not available here')
class ReconcileClaimRealLibTests(ReconcileClaimTests):
    """Same cases against the real claim_work reader, pointed at a temp store (base_dir),
    never the live ~/.claude/hooks/active-work store."""

    def make_lib(self):
        lib = _real_claim_lib()
        # A shallow per-test wrapper so test_store_over_scan_cap_is_unknown /
        # test_lib_raising_is_unknown can override attributes without mutating the module.
        class Wrapped:
            pass
        w = Wrapped()
        for name in ('find_claim', 'read_stale_claim', 'claim_path', 'MAX_CLAIM_FILES',
                     'CLAIMS_DIR', 'attributable_session', 'own_session_id'):
            if hasattr(lib, name):
                setattr(w, name, getattr(lib, name))
        return w

    def test_store_over_scan_cap_is_unknown(self):
        self.lib.MAX_CLAIM_FILES = 2
        for i in range(3):
            Path(self.lib.claim_path(f'x-{i}', str(self.store))).write_text('{}', encoding='utf-8')
        self.assertEqual(self.status('a')['a'][0], scp.UNKNOWN)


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
        # Never read the live claims store from a test: inject the claim reader.
        self.claim_state = {}
        self.claims = lambda skills: {s: self.claim_state.get(s, (scp.UNCLAIMED, ''))
                                      for s in skills}

    def tearDown(self):
        scp._gh = self.real_gh
        self.tmp.cleanup()

    def test_closes_only_the_landed_capture(self):
        rc = scp.sweep(self.clone, log=self.lines.append, claims=self.claims)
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
        rc = scp.sweep(self.clone, log=self.lines.append, claims=self.claims)
        self.assertEqual(rc, 0)
        self.assertEqual(self.closed, [10, 11])
        self.assertIn('superseded by', '\n'.join(self.lines))

    def test_dry_run_closes_nothing(self):
        rc = scp.sweep(self.clone, dry_run=True, log=self.lines.append, claims=self.claims)
        self.assertEqual(rc, 0)
        self.assertEqual(self.closed, [])
        self.assertIn('would close', '\n'.join(self.lines))

    def test_pending_line_flags_unclaimed_skill(self):
        scp.sweep(self.clone, dry_run=True, log=self.lines.append, claims=self.claims)
        line = next(l for l in self.lines if '#11 ' in l)
        self.assertIn('PENDING', line)
        self.assertIn('b NO RECONCILE CLAIM', line)
        self.assertIn('1 pending with NO RECONCILE CLAIM', self.lines[-1])
        # A LANDED capture carries no claim note.
        self.assertNotIn('reconcile:', next(l for l in self.lines if '#10 ' in l))

    def test_pending_line_names_claim_holder(self):
        self.claim_state['b'] = (scp.CLAIMED, 'session sess-9, claimed 3 min ago')
        scp.sweep(self.clone, dry_run=True, log=self.lines.append, claims=self.claims)
        line = next(l for l in self.lines if '#11 ' in l)
        self.assertIn('b claimed by session sess-9', line)
        self.assertNotIn('NO RECONCILE CLAIM', line)
        self.assertIn('0 pending with NO RECONCILE CLAIM', self.lines[-1])

    def test_pending_line_unknown_store_never_reads_as_unclaimed(self):
        self.claim_state['b'] = (scp.UNKNOWN, 'claims store missing')
        scp.sweep(self.clone, dry_run=True, log=self.lines.append, claims=self.claims)
        line = next(l for l in self.lines if '#11 ' in l)
        self.assertIn('b UNKNOWN', line)
        self.assertNotIn('NO RECONCILE CLAIM', line)
        self.assertIn('claim state unknown for 1', self.lines[-1])

    def test_claim_reader_crash_does_not_break_sweep(self):
        def boom(skills):
            raise RuntimeError('reader exploded')
        rc = scp.sweep(self.clone, dry_run=True, log=self.lines.append, claims=boom)
        self.assertEqual(rc, 0)
        line = next(l for l in self.lines if '#11 ' in l)
        self.assertIn('b UNKNOWN', line)


if __name__ == '__main__':
    unittest.main()
