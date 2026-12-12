"""Close capture/runtime-cache-* PRs whose captured content has since landed on main.

Why this exists
---------------
capture_runtime_cache.py opens a DO-NOT-MERGE-AS-IS PR every time a Save-skill click
leaves cache-only content behind. The intended follow-up is a reconcile PR that lands
the content properly; nothing ever closed the capture once that happened. By 2026-12-11
three captures (12-06, 12-08, 12-11) sat open with no owner, and a merge-readiness check
had to read each one by hand to learn that none of them was a merge candidate.

Rule
----
A capture PR is LANDED when every file it changes (merge-base diff against origin/main)
exists on origin/main with the same content, compared with the shared normalized hasher
(EOL, trailing NUL padding, SKILL.md YAML quoting -- the same comparator the capture tool
uses to decide what is a capture in the first place).

A reconcile usually re-applies main's hunks on top of the cache copy, so it rarely matches
byte-for-byte. A capture is therefore ALSO treated as landed when main explicitly
supersedes EVERY skill in it, via a trailer line in a squash message on main since the
merge-base:

    Supersedes-Capture: #<n> <skill> [<skill> ...]

naming the skills that reconcile landed (skill names only after `#<n>`, no prose). A bare
`Supersedes-Capture: #<n>` (no skills) counts only for a single-skill capture. A trailer
counts for a skill only if its own commit changed files under that skill's directory. Only this anchored trailer counts: a mention of the
capture branch or a capture commit SHA in prose is not intent and never closes anything
(adversarial review 2026-12-11, C3). A marker commit that a later main commit reverts
(`This reverts commit <sha>`) does not count (C2). One skill of a multi-skill capture
being reconciled leaves the capture open (C1).

A landed capture is closed with a comment naming the evidence. Anything else stays open
and is reported:

  PENDING   -- a captured file still differs from main and nothing on main supersedes it.
  UNKNOWN   -- the branch could not be fetched or a blob could not be read. Never closed.

Each PENDING line also says, per skill in the capture, whether a live `reconcile-<skill>`
claim exists (claim_work's active-work store; taken by `repo_first_check.py
--claim-reconcile <skill>`), so a capture nobody is reconciling shows up in the daily
report instead of sitting unowned (F9, 2026-12-12):

  <skill> claimed by <holder>   -- a session holds the reconcile.
  <skill> NO RECONCILE CLAIM    -- the store was read and holds no live claim (an
                                   expired one is noted). Nobody owns this drift.
  <skill> UNKNOWN (<why>)       -- claim_work is unavailable, the store is missing or
                                   unreadable, or this skill's claim file cannot be read.
                                   Never reported as "no claim".

The store is only READ: this sweep never claims, renews or releases anything (it runs in
whichever session swept, not the one that will reconcile).

Closing is reversible (`gh pr reopen`). The branch is never deleted (CLAUDE.md
invariant 6); a closed capture branch stays on origin as the preservation copy.

Usage
-----
    python tools/sweep_capture_prs.py             # close LANDED captures, report the rest
    python tools/sweep_capture_prs.py --dry-run   # report only

capture_runtime_cache.py also calls sweep() itself at most once a day, so the
Windows task that already runs the capture every 10 minutes keeps the queue clean
without a second scheduled task.

Exit 0 = swept (whatever was or was not closed). Exit 1 = gh/git failure a human must see.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import reimport_claims  # noqa: E402
from pending_reimport import REPO, _normalized_hash_bytes  # noqa: E402
from repo_first_check import NONINTERACTIVE_GIT_ENV  # noqa: E402

BRANCH_PREFIX = 'capture/runtime-cache-'
CREATE_NO_WINDOW = 0x08000000 if os.name == 'nt' else 0
GIT_ENV = {**os.environ, **NONINTERACTIVE_GIT_ENV}

LANDED, PENDING, UNKNOWN = 'LANDED', 'PENDING', 'UNKNOWN'
CLAIMED, UNCLAIMED = 'CLAIMED', 'UNCLAIMED'
_DEFAULT_LIB = object()


# ---------------------------------------------------------------- pure helpers (tested)

def content_hash(data: bytes | None):
    """Normalized hash of a blob, or None for a missing blob. Trailing NUL padding is a
    platform-upload artifact (repo_first_check._hash_file), so it is stripped first."""
    if data is None:
        return None
    return _normalized_hash_bytes(data.rstrip(b'\x00'))


def verdict(files: list, capture_blob, main_blob) -> tuple:
    """(verdict, detail) for one capture. `capture_blob(path)` / `main_blob(path)` return
    bytes or None. LANDED only when there is at least one file and every one matches."""
    if not files:
        return UNKNOWN, 'no changed files found against origin/main'
    differ = []
    for path in files:
        cap = capture_blob(path)
        if cap is None:
            return UNKNOWN, f'could not read {path} from the capture branch'
        if content_hash(cap) != content_hash(main_blob(path)):
            differ.append(path)
    if differ:
        shown = ', '.join(differ[:3]) + (f' (+{len(differ) - 3} more)' if len(differ) > 3 else '')
        return PENDING, f'{len(differ)}/{len(files)} file(s) not on main: {shown}'
    return LANDED, f'all {len(files)} captured file(s) match origin/main'


MARKER = re.compile(r'^[ \t]*Supersedes-Capture:[ \t]*#(\d+)\b([^\n]*)$', re.I | re.M)
REVERTS = re.compile(r'This reverts commit ([0-9a-f]{7,40})', re.I)


def capture_skills(files: list) -> set:
    """Top-level skill directories a capture touches."""
    return {f.split('/', 1)[0] for f in files if '/' in f}


NAMES_ONLY = re.compile(r'^[\w.-]+(?:[ \t,]+[\w.-]+)*[ \t,]*$')


def superseded_by(number: int, files: list, main_commits: list, touched=None) -> list:
    """The main commit(s) whose `Supersedes-Capture: #<number> <skill>...` trailers,
    together, cover EVERY skill in the capture; [] otherwise.

    Strict on purpose (adversarial review 2026-12-11, rounds 1-2):
      * a trailer is ignored unless everything after `#N` is skill names only, each one a
        skill directory in this capture -- prose ("cloudflare only; x pending") never counts;
      * a bare marker (no names) covers only a single-skill capture;
      * a capture holding any repo-root file never closes this way (no skill to name);
      * a trailer counts for skill S only if its own commit changed a path under S/
        (`touched(sha)` -> set of paths) -- the trailer is Gabriel's attestation that S
        landed, and this guards against a typo'd PR number or a wrong skill name;
      * commits reverted by a later main commit are ignored.
    `main_commits` = [(sha, message)] for origin/main since the merge-base."""
    skills = capture_skills(files)
    if not skills or any('/' not in f for f in files):
        return []
    reverted = {h.lower() for _, msg in main_commits for h in REVERTS.findall(msg)}
    covered, by = set(), set()
    for sha, msg in main_commits:
        if any(sha.lower().startswith(r) for r in reverted):
            continue
        for num, rest in MARKER.findall(msg):
            if int(num) != number:
                continue
            rest = rest.strip()
            if rest and not NAMES_ONLY.match(rest):
                continue
            names = {t for t in re.split(r'[ \t,]+', rest) if t}
            if names - skills:
                continue
            hit = names if names else (set(skills) if len(skills) == 1 else set())
            changed = touched(sha) if touched else set()
            hit = {s for s in hit if any(p.startswith(s + '/') for p in changed)}
            if hit:
                covered |= hit
                by.add(sha)
    return sorted(by) if covered >= skills else []


def close_comment(n_files: int, main_sha: str, superseding: list = ()) -> str:
    if superseding:
        why = ('main now carries commit(s) '
               + ', '.join(f'`{s[:12]}`' for s in superseding)
               + ' whose `Supersedes-Capture:` trailers cover every skill in this capture')
    else:
        why = (f'all {n_files} captured file(s) now match `origin/main` at `{main_sha[:12]}` '
               '(normalized content hash)')
    return (f'Closed by `tools/sweep_capture_prs.py`: {why}, so the content this capture '
            'preserved has landed. The branch is kept. Reopen if this is wrong.')


def reconcile_claims(skills, lib=_DEFAULT_LIB, base_dir=None) -> dict:
    """{skill: (CLAIMED | UNCLAIMED | UNKNOWN, detail)} for each skill's `reconcile-<skill>`
    claim in claim_work's active-work store. READ ONLY: nothing is claimed or written.

    claim_work's readers fail OPEN -- a missing store directory or an unreadable claim
    file reads as "no claim" -- which is right for a hook and wrong for this report, where
    "no claim" means "nobody owns this drift". So before trusting a None from find_claim
    this checks that the store is a readable directory within claim_work's scan cap, and
    that a claim file present for the slug actually parses. Anything it cannot prove is
    UNKNOWN. Never raises."""
    skills = sorted(skills)

    def every(state, detail):
        return {s: (state, detail) for s in skills}

    if lib is _DEFAULT_LIB:
        lib = reimport_claims.load_lib()
    if lib is None:
        return every(UNKNOWN, 'claim_work not available here, claims cannot be read')
    try:
        base = str(base_dir or lib.CLAIMS_DIR)
        if not os.path.isdir(base):
            return every(UNKNOWN, f'claims store missing: {base}')
        names = {n for n in os.listdir(base) if n.endswith('.json')}
        cap = getattr(lib, 'MAX_CLAIM_FILES', None)
        if isinstance(cap, int) and len(names) > cap:
            # claim_work scans only the first `cap` files (sorted), so a claim past the
            # cap is invisible to find_claim: absence proves nothing.
            return every(UNKNOWN, f'claims store holds {len(names)} files, over the '
                                  f'{cap}-file scan cap')
    except Exception as e:  # noqa: BLE001
        return every(UNKNOWN, f'claims store unreadable ({type(e).__name__})')
    out = {}
    for skill in skills:
        claim_slug = reimport_claims.reconcile_slug(skill)
        try:
            c = lib.find_claim(claim_slug, base_dir=base)
            if c:
                out[skill] = (CLAIMED, reimport_claims.describe_holder(c))
                continue
            # Membership in the listing, not os.path.exists: a dangling link named like a
            # claim must read as UNKNOWN, not as "no file" (review of PR 381, C13).
            if os.path.basename(lib.claim_path(claim_slug, base)) not in names:
                out[skill] = (UNCLAIMED, '')
                continue
            # A file exists but find_claim did not return it: expired, or unreadable.
            stale = getattr(lib, 'read_stale_claim', None)
            view = stale(claim_slug, base_dir=base) if stale else None
            age = view.get('age_minutes') if isinstance(view, dict) else None
            if isinstance(age, (int, float)) and age >= 0:
                out[skill] = (UNCLAIMED, f'expired claim from {age:.0f} min ago')
            else:
                out[skill] = (UNKNOWN, f'{os.path.basename(lib.claim_path(claim_slug, base))} '
                                       'present but unreadable or undated')
        except Exception as e:  # noqa: BLE001 -- a claim read must never break the sweep
            out[skill] = (UNKNOWN, f'claim read failed ({type(e).__name__})')
    return out


def claim_note(status: dict) -> str:
    """The `[reconcile: ...]` suffix for a PENDING line. UNKNOWN never prints as no claim."""
    if not status:
        return 'reconcile: n/a (no skill directory in this capture)'
    parts = []
    for skill, (state, detail) in sorted(status.items()):
        # Claim text is free-form and world-writable: keep it on one log line.
        detail = ' '.join(str(detail).split())
        if state == CLAIMED:
            parts.append(f'{skill} claimed by {detail}')
        elif state == UNCLAIMED:
            parts.append(f'{skill} NO RECONCILE CLAIM' + (f' ({detail})' if detail else ''))
        else:
            parts.append(f'{skill} UNKNOWN ({detail or "claim state unreadable"})')
    return 'reconcile: ' + '; '.join(parts)


# ---------------------------------------------------------------- side-effecting layer

def _git(repo: Path, *args, check: bool = True):
    r = subprocess.run(['git', '-C', str(repo), *args], capture_output=True, env=GIT_ENV,
                       timeout=300, creationflags=CREATE_NO_WINDOW)
    if check and r.returncode != 0:
        raise RuntimeError(f'git {" ".join(args)} failed: '
                           f'{r.stderr.decode("utf-8", "replace").strip()[:400]}')
    return r


def _gh(repo: Path, *args):
    r = subprocess.run(['gh', *args], cwd=str(repo), capture_output=True, text=True,
                       env=GIT_ENV, timeout=120, creationflags=CREATE_NO_WINDOW)
    if r.returncode != 0:
        raise RuntimeError(f'gh {" ".join(args[:3])} failed: {(r.stderr or r.stdout).strip()[:400]}')
    return r.stdout


def _blob(repo: Path, rev: str, path: str):
    r = _git(repo, 'show', f'{rev}:{path}', check=False)
    return r.stdout if r.returncode == 0 else None


def _messages(repo: Path, rng: str) -> list:
    """[(sha, full message)] for commits in rng; NUL-separated so bodies can hold anything."""
    r = _git(repo, 'log', '--format=%H%x1f%B%x00', rng, check=False)
    if r.returncode != 0:
        return []
    out = []
    for rec in r.stdout.decode('utf-8', 'replace').split('\0'):
        sha, _, msg = rec.strip('\n').partition('\x1f')
        if sha:
            out.append((sha, msg))
    return out


def _touched(repo: Path, sha: str) -> set:
    r = _git(repo, 'show', '--name-only', '--no-renames', '--format=', '-z', sha, check=False)
    return ({p for p in r.stdout.decode('utf-8', 'replace').split('\0') if p}
            if r.returncode == 0 else set())


def open_captures(repo: Path) -> list:
    out = _gh(repo, 'pr', 'list', '--state', 'open', '--limit', '200',
              '--json', 'number,headRefName,title')
    return sorted((p for p in json.loads(out or '[]')
                   if p.get('headRefName', '').startswith(BRANCH_PREFIX)),
                  key=lambda p: p['number'])


def sweep(repo: Path = REPO, dry_run: bool = False, log=print, heartbeat=None,
          claims=None) -> int:
    """Classify every open capture PR; close the LANDED ones unless dry_run. Returns an
    exit code (0 ok, 1 a failure a human must see). `heartbeat()` is called before each
    PR so a caller holding a staleness-timed lock can keep it fresh (review C9).
    `claims(skills)` -> reconcile_claims()-shaped dict; the test seam for the claim store."""
    claims = claims or reconcile_claims
    caps = open_captures(repo)
    if not caps:
        log('capture sweep: no open capture PRs')
        return 0
    _git(repo, 'fetch', '--quiet', 'origin', 'main',
         f'+refs/heads/{BRANCH_PREFIX}*:refs/remotes/origin/{BRANCH_PREFIX}*')
    main_sha = _git(repo, 'rev-parse', 'origin/main').stdout.decode().strip()
    rc, counts = 0, {LANDED: 0, PENDING: 0, UNKNOWN: 0}
    orphaned = claim_unknown = 0
    for pr in caps:
        if heartbeat:
            heartbeat()
        ref = f'origin/{pr["headRefName"]}'
        diff = _git(repo, 'diff', '--name-only', '--no-renames', '-z',
                    f'origin/main...{ref}', check=False)
        files = ([f for f in diff.stdout.decode('utf-8', 'replace').split('\0') if f]
                 if diff.returncode == 0 else [])
        v, detail = verdict(files, lambda p: _blob(repo, ref, p),
                            lambda p: _blob(repo, 'origin/main', p))
        superseding = []
        if v == PENDING:
            superseding = superseded_by(pr['number'], files,
                                        _messages(repo, f'{ref}..origin/main'),
                                        lambda sha: _touched(repo, sha))
            if superseding:
                v = LANDED
                detail += '; superseded by ' + ', '.join(s[:12] for s in superseding)
        counts[v] += 1
        action = ''
        if v == PENDING:
            skills = capture_skills(files)
            try:
                status = claims(skills)
            except Exception as e:  # noqa: BLE001 -- ownership is reporting, never a gate
                status = {s: (UNKNOWN, f'claim read failed ({type(e).__name__})')
                          for s in skills}
            states = {state for state, _ in status.values()}
            orphaned += UNCLAIMED in states
            claim_unknown += UNKNOWN in states
            detail += f' [{claim_note(status)}]'
        if v == LANDED:
            if dry_run:
                action = ' -> would close (dry-run)'
            else:
                try:
                    _gh(repo, 'pr', 'close', str(pr['number']),
                        '--comment', close_comment(len(files), main_sha, superseding))
                    action = ' -> closed'
                except RuntimeError as e:
                    action = f' -> ERROR closing: {e}'
                    rc = 1
        log(f'capture sweep: #{pr["number"]} {pr["headRefName"]}: {v} ({detail}){action}')
    log(f'capture sweep: {len(caps)} open capture(s): {counts[LANDED]} landed, '
        f'{counts[PENDING]} pending, {counts[UNKNOWN]} unknown; '
        f'{orphaned} pending with NO RECONCILE CLAIM'
        + (f', claim state unknown for {claim_unknown}' if claim_unknown else '')
        + (' (dry-run)' if dry_run else ''))
    return rc


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--dry-run', action='store_true', help='report only; close nothing')
    ap.add_argument('--repo', type=Path, default=REPO, help='ora-skills checkout')
    a = ap.parse_args(argv)
    try:
        return sweep(a.repo, a.dry_run)
    except Exception as e:  # noqa: BLE001 -- surfaced via exit code
        print(f'capture sweep: ERROR {type(e).__name__}: {e}')
        return 1


if __name__ == '__main__':
    sys.exit(main())
