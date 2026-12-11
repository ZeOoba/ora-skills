"""Which live cross-session claims touch a pull request? (merge-ready gate 3)

Why this exists
---------------
merge-ready's overlap gate says "check list_sessions and the active-work claims", but
`claim_work.py list` prints slug, session and description only -- not paths -- and claims
are usually made against a WORKTREE path (ora-skills-worktrees/deal-execution-v121/...),
not the repo-relative path a PR reports. On 2026-12-11 matching ora-skills#366 to the
session that owned it took a manual read of the startup banner. This does the join.

How a claim is matched to a PR
------------------------------
1. Every worktree of the local checkout is enumerated (`git worktree list --porcelain`).
2. Each PR file is expanded to its absolute path under every worktree root.
3. Live claims (claim_work.read_active_claims: same TTL rules as the broadcast) whose
   declared paths cover any of those absolute paths, or cover a worktree root whose
   branch is the PR's head, are hits.
4. A hit is OWNER when the claimed path's deepest worktree is on the PR head (branch, or
   detached at the head SHA) -- that session is working on this PR. OVERLAP: another
   session is editing the same file(s) (or a rename source) somewhere else. UNSCOPED: a
   live claim with no declared paths (any cwd) -- it cannot be proven disjoint, so it is
   not CLEAR. The caller's own claims are excluded.

Usage
-----
    python tools/pr_claim_check.py --pr 366                # repo = this checkout
    python tools/pr_claim_check.py --pr 206 --repo-dir C:/Users/Owner/website-canonical

Prints one line per hit, then `RESULT_JSON {...}` as the last line.
Exit 0 = no live claim touches the PR. Exit 2 = at least one does (stop and resolve
ownership before merging). Exit 1 = could not determine (gh/git failure, or the
claim_work module is unreachable) -- treat as not cleared.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

CLAIM_WORK = Path(os.environ.get('ORA_CLAIM_WORK_PY')
                  or Path.home() / '.claude' / 'hooks' / 'lib' / 'claim_work.py')
OWNER, OVERLAP, UNSCOPED = 'OWNER', 'OVERLAP', 'UNSCOPED'


# ---------------------------------------------------------------- pure helpers (tested)

def norm(p) -> str:
    """Same shape claim_work.norm_path writes: absolute, lower-case, OS separators."""
    return os.path.normcase(os.path.normpath(os.path.abspath(str(p))))


def parse_worktrees(porcelain: str) -> list:
    """[(root, branch-or-None, head-sha-or-None)] from `git worktree list --porcelain`."""
    out, root, branch, sha = [], None, None, None
    for line in porcelain.splitlines() + ['']:
        if line.startswith('worktree '):
            root, branch, sha = line[len('worktree '):], None, None
        elif line.startswith('HEAD '):
            sha = line[len('HEAD '):].strip()
        elif line.startswith('branch '):
            branch = line[len('branch '):].removeprefix('refs/heads/')
        elif not line.strip() and root:
            out.append((root, branch, sha))
            root, branch, sha = None, None, None
    return out


def _covers(declared: str, target: str) -> bool:
    return target == declared or target.startswith(declared.rstrip('\\/') + os.sep)


def _deepest_root(path: str, roots: list):
    """The most specific worktree root containing `path` (nested .claude/worktrees/*
    beat the primary checkout that physically contains them), or None."""
    inside = [r for r in roots if _covers(r, path)]
    return max(inside, key=len) if inside else None


def match_claims(claims: list, worktrees: list, files: list, head: str,
                 head_sha: str = '', exclude_session: str = '') -> list:
    """Claims touching the PR, each as a dict with role and matched paths, OWNER first.

    OWNER    -- a declared path whose deepest worktree is on the PR head (by branch, or
                detached at the PR head SHA).
    OVERLAP  -- a declared path covering a PR file (or rename source) in another worktree.
    UNSCOPED -- a live claim with no declared paths, wherever its cwd: cannot be proven
                disjoint (claim_work's own rule), so it is not CLEAR."""
    roots = [(norm(r), b, s) for r, b, s in worktrees]
    all_roots = [r for r, _, _ in roots]
    # SHA match only for DETACHED worktrees: a branch created from the PR tip shares the
    # SHA but is someone else's next change (review round 2, N4).
    head_roots = {r for r, b, s in roots
                  if (b and b == head) or (b is None and head_sha and s == head_sha)}
    targets = [norm(os.path.join(r, f)) for r in all_roots for f in files]
    hits = []
    for c in claims:
        if exclude_session and c.get('session_id') == exclude_session:
            continue
        declared = [norm(p) for p in (c.get('paths') or []) if p]
        matched, owner, role = set(), False, None
        if not declared:
            # Any live pathless claim, wherever its cwd: sessions started from a scratch
            # workspace edit repos by absolute path (review round 2, N2).
            matched.add(norm(c['cwd']) if c.get('cwd') else '(no cwd)')
            role = UNSCOPED
        for d in declared:
            in_head = _deepest_root(d, all_roots) in head_roots
            if in_head:
                matched.add(d)
                owner = True
            for t in targets:
                if _covers(d, t):
                    matched.add(t)
        if matched:
            role = role or (OWNER if owner else OVERLAP)
            hits.append({'slug': c.get('slug') or c.get('title'),
                         'session_id': c.get('session_id'),
                         'host_session_id': c.get('host_session_id') or '',
                         'description': c.get('description') or '',
                         'age_minutes': (round(c['age_minutes'])
                                         if isinstance(c.get('age_minutes'), (int, float))
                                         else None),
                         'role': role,
                         'matched': sorted(matched)})
    order = {OWNER: 0, OVERLAP: 1, UNSCOPED: 2}
    return sorted(hits, key=lambda h: (order[h['role']], h['slug'] or ''))


# ---------------------------------------------------------------- side-effecting layer

def _run(args, cwd):
    r = subprocess.run(args, cwd=str(cwd), capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        raise RuntimeError(f'{args[0]} {" ".join(args[1:3])} failed: '
                           f'{(r.stderr or r.stdout).strip()[:300]}')
    return r.stdout


def load_claims() -> list:
    if not CLAIM_WORK.is_file():
        raise RuntimeError(f'claim_work.py not found at {CLAIM_WORK}')
    spec = importlib.util.spec_from_file_location('claim_work', CLAIM_WORK)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.read_active_claims()


def pr_files(pr: int, repo_dir: Path) -> tuple:
    """(headRefName, headRefOid, [files]) -- via the REST files endpoint, which pages past
    gh pr view's 100-file cap (a capture PR can carry 130+). Rename sources are included:
    a claim on the old path is still the same work."""
    meta = json.loads(_run(['gh', 'pr', 'view', str(pr), '--json',
                            'headRefName,headRefOid,url'], repo_dir))
    owner_repo = meta['url'].split('github.com/')[1].split('/pull/')[0]
    out = _run(['gh', 'api', '--paginate', f'repos/{owner_repo}/pulls/{pr}/files',
                '--jq', '.[] | .filename, (.previous_filename // empty)'], repo_dir)
    files = sorted({f for f in out.splitlines() if f})
    return meta['headRefName'], meta['headRefOid'], files


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--pr', type=int, required=True)
    ap.add_argument('--repo-dir', type=Path, default=Path.cwd(),
                    help='local checkout of the PR repo (any of its worktrees)')
    a = ap.parse_args(argv)
    try:
        head, head_sha, files = pr_files(a.pr, a.repo_dir)
        wts = parse_worktrees(_run(['git', 'worktree', 'list', '--porcelain'], a.repo_dir))
        # The calling session's own claims are noise to it.
        hits = match_claims(load_claims(), wts, files, head, head_sha,
                            exclude_session=os.environ.get('CLAUDE_CODE_SESSION_ID', ''))
    except Exception as e:  # noqa: BLE001 -- undetermined is never "clear"
        print(f'pr_claim_check: ERROR {type(e).__name__}: {e}')
        print('RESULT_JSON ' + json.dumps({'pr': a.pr, 'status': 'UNKNOWN', 'error': str(e)}))
        return 1
    for h in hits:
        print(f"{h['role']}: claim '{h['slug']}' session {h['session_id']} "
              f"(host {h['host_session_id'] or 'unknown'}), {h['age_minutes']}m ago -- "
              f"{h['description']}\n  matched: {', '.join(h['matched'][:5])}"
              + (f" (+{len(h['matched']) - 5} more)" if len(h['matched']) > 5 else ''))
    if not hits:
        print(f'no live claim touches PR {a.pr} ({len(files)} file(s), head {head}, '
              f'{len(wts)} worktree(s) checked)')
    print('RESULT_JSON ' + json.dumps({'pr': a.pr, 'head': head, 'files': len(files),
                                       'status': 'CLAIMED' if hits else 'CLEAR',
                                       'hits': hits}))
    return 2 if hits else 0


if __name__ == '__main__':
    sys.exit(main())
