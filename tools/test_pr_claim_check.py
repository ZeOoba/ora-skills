"""Tests for tools/pr_claim_check.py: worktree parsing and claim-to-PR matching.
Pure functions only -- claims are passed in, so no ~/.claude, gh or network is needed."""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pr_claim_check as pcc  # noqa: E402

BASE = os.path.abspath(os.sep + 'u')
MAIN = os.path.join(BASE, 'ora-skills')
WT = os.path.join(BASE, 'ora-skills-worktrees', 'deal-execution-v121')
OTHER = os.path.join(BASE, 'ora-skills-worktrees', 'other')
NESTED = os.path.join(MAIN, '.claude', 'worktrees', 'de-v120')
DETACHED = os.path.join(BASE, 'archive', 'deal-execution-v121')
HEAD, HEAD_SHA = 'claude/deal-execution-v1.21', 'a1a4c47' + '0' * 33
WORKTREES = [(MAIN, 'main', '1' * 40), (WT, HEAD, HEAD_SHA),
             (OTHER, 'claude/other', '2' * 40), (NESTED, 'claude/de-v120', '3' * 40)]
FILES = ['deal-execution/SKILL.md', 'deal-execution/versions/CHANGELOG.md']


def claim(slug, *paths, sid='s1', cwd=None):
    return {'slug': slug, 'session_id': sid, 'host_session_id': 'local_x', 'cwd': cwd,
            'description': 'd', 'age_minutes': 5.4, 'paths': [pcc.norm(p) for p in paths]}


class ParseWorktreesTests(unittest.TestCase):
    def test_branch_detached_and_sha(self):
        text = ('worktree /r\nHEAD 1\nbranch refs/heads/main\n\n'
                'worktree /r-wt\nHEAD 2\ndetached\n\n'
                'worktree /r-x\nHEAD 3\nbranch refs/heads/claude/x\n')
        self.assertEqual(pcc.parse_worktrees(text),
                         [('/r', 'main', '1'), ('/r-wt', None, '2'), ('/r-x', 'claude/x', '3')])


class MatchTests(unittest.TestCase):
    def m(self, *claims, files=FILES, worktrees=WORKTREES, head=HEAD, head_sha=HEAD_SHA,
          exclude=''):
        return pcc.match_claims(list(claims), worktrees, files, head, head_sha, exclude)

    def roles(self, hits):
        return [h['role'] for h in hits]

    def test_claim_in_head_worktree_is_owner(self):
        # The 2026-12-11 case: #366 owned by the session that claimed its worktree file.
        hits = self.m(claim('ora-skills-deal-execution-v121',
                            os.path.join(WT, 'deal-execution', 'skill.md')))
        self.assertEqual(self.roles(hits), [pcc.OWNER])
        self.assertEqual(hits[0]['age_minutes'], 5)

    def test_claim_on_head_worktree_root_is_owner_even_for_other_files(self):
        self.assertEqual(self.roles(self.m(claim('x', WT), files=['unrelated/f.py'])),
                         [pcc.OWNER])

    def test_detached_worktree_at_head_sha_is_owner(self):  # review C4(c)
        wts = WORKTREES + [(DETACHED, None, HEAD_SHA)]
        hits = self.m(claim('x', os.path.join(DETACHED, 'notes.md')), worktrees=wts,
                      files=['unrelated/f.py'])
        self.assertEqual(self.roles(hits), [pcc.OWNER])

    def test_same_file_in_primary_checkout_is_overlap(self):
        hits = self.m(claim('reconcile', os.path.join(MAIN, 'deal-execution')))
        self.assertEqual(self.roles(hits), [pcc.OVERLAP])

    def test_same_file_in_another_worktree_is_overlap(self):
        hits = self.m(claim('o', os.path.join(OTHER, 'deal-execution', 'SKILL.md')))
        self.assertEqual(self.roles(hits), [pcc.OVERLAP])

    def test_rename_source_is_matched(self):  # review C4(b): pr_files adds previous_filename
        hits = self.m(claim('o', os.path.join(OTHER, 'old-name', 'SKILL.md')),
                      files=['new-name/SKILL.md', 'old-name/SKILL.md'])
        self.assertEqual(self.roles(hits), [pcc.OVERLAP])

    def test_primary_root_claim_is_not_owner_of_nested_worktree(self):
        hits = self.m(claim('broad', MAIN), head='claude/de-v120', head_sha='',
                      files=['x/unrelated.md'])
        self.assertEqual(self.roles(hits), [pcc.OVERLAP])

    def test_nested_worktree_claim_is_not_owner_when_head_is_primary(self):  # review C5
        hits = self.m(claim('n', os.path.join(NESTED, 'unrelated.py')), head='main',
                      head_sha='', files=['x/other.md'])
        self.assertEqual(hits, [])

    def test_pathless_claim_inside_checkout_is_unscoped(self):  # review C4(a)
        hits = self.m({'slug': 'reimport', 'session_id': 's2', 'paths': [], 'cwd': MAIN})
        self.assertEqual(self.roles(hits), [pcc.UNSCOPED])

    def test_pathless_claim_from_outside_checkout_is_unscoped(self):  # round 2, N2
        hits = self.m({'slug': 'r', 'paths': [], 'cwd': os.path.join(BASE, 'scratch')})
        self.assertEqual(self.roles(hits), [pcc.UNSCOPED])
        self.assertEqual(self.roles(self.m({'slug': 'r', 'paths': []})), [pcc.UNSCOPED])

    def test_branch_at_head_sha_is_not_owner(self):  # round 2, N4
        wts = WORKTREES + [(DETACHED, 'claude/child', HEAD_SHA)]
        hits = self.m(claim('x', os.path.join(DETACHED, 'notes.md')), worktrees=wts,
                      files=['unrelated/f.py'])
        self.assertEqual(hits, [])

    def test_own_session_is_excluded(self):
        self.assertEqual(self.m(claim('mine', WT, sid='me'), exclude='me'), [])

    def test_unrelated_claim_is_no_hit(self):
        self.assertEqual(self.m(claim('u', os.path.join(MAIN, 'lease-form-qc'))), [])

    def test_sibling_prefix_is_not_covered(self):
        self.assertEqual(self.m(claim('s', WT + '0')), [])

    def test_order_owner_overlap_unscoped(self):
        hits = self.m({'slug': 'a-unscoped', 'paths': [], 'cwd': MAIN},
                      claim('b-overlap', os.path.join(MAIN, 'deal-execution')),
                      claim('c-owner', WT))
        self.assertEqual(self.roles(hits), [pcc.OWNER, pcc.OVERLAP, pcc.UNSCOPED])


if __name__ == '__main__':
    unittest.main()
