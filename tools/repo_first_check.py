#!/usr/bin/env python
"""REPO-FIRST violation detector: is the AppData runtime cache AHEAD of the repo?

The problem this exists for
---------------------------
`tools/sync_appdata_mirror.py --check-staged` (pre-commit Check 4) copies every
staged skill's shipped files INTO the runtime-cache mirror. It is additive-only
in intent, but it overwrites unconditionally -- so a skill that was edited
platform-side and never committed (a REPO-FIRST violation) is silently CLOBBERED
by the next commit that touches it. The evidence of the violation is destroyed by
the very mechanism meant to keep the two stores together.

That is not hypothetical. acquisition-underwriting drifted cache-ahead twice in
eight days (v4.5 on 2026-07-25, v4.6 on 2026-07-27); masterlease-jurisdiction-rebase
drifted cache-ahead THREE TIMES in one 2026-08-04 session, twice caught only by a
human manually diffing the two stores. The weekly `ora-skill-store-drift-check`
(Mon 12:10) is SKILL.md-only and up to seven days late -- structurally unable to
catch either incident.

What this does
--------------
For each skill it classifies the direction of any cache-vs-repo difference across
EVERY bundled file (SKILL.md and everything under scripts/, references/, fixtures/,
config/ -- not just SKILL.md), reusing the exact same pure classifier the shared-dep
path already uses (`pending_reimport.classify_shared_copy`):

    IN-SYNC       cache == repo working file
    REPO-AHEAD    cache is an older point on HEAD's history   -> normal; reimport fixes it
                  (also a file the repo has since removed or renamed, when the cache copy
                  is a version HEAD's history holds at that path)
    CACHE-AHEAD   cache content was never committed anywhere  -> REPO-FIRST VIOLATION
    DIVERGENT     cache matches a commit off HEAD's ancestry  -> manual reconcile
    MAIN-BEHIND-ORIGIN  cache matches origin/main history that local main has not merged
                  yet (installed from a PR already merged on GitHub)  -> routine; run
                  tools/catch_up_main.py. Not a violation, never ledgered or rescued.
    REPO-MISSING  cache holds a file the repo doesn't ship,   -> REPO-FIRST VIOLATION
                  with content HEAD's history never held there     (same remedy class
                  (created or edited platform-side)                 as CACHE-AHEAD)
    UNKNOWN       git unavailable / file untracked -- NEVER auto-actioned (see BAD_VERDICTS)
    NOT-INSTALLED no cache dir at all (never installed)  -> not drift; reinstall if it should be
    CODE-ONLY     no cache dir, and the skill is in package_skills.CODE_ONLY_SKILLS (Code-surface
                  only, installed under ~/.claude/skills) -> expected, not a Cowork gap. Only
                  while there is no cache dir: a cached copy is classified like any other.

A full sweep first runs a best-effort `git fetch origin main` so a PR merged on GitHub
is recognized as MAIN-BEHIND-ORIGIN rather than DIVERGENT/CACHE-AHEAD. That updates
remote-tracking refs only -- never the working tree or local main -- and any fetch
failure is ignored (the sweep then classifies against whatever origin/main it has).

On a BAD_VERDICTS finding it (a) prints a loud warning and (b) RESCUES the cache
copy to `_staging/repo-first-rescue/<skill>/<UTC timestamp>-<checkout>/` so the
about-to-be-clobbered content survives for review (each rescue its own dir; the newest
is the one to reconcile; flat files directly under `<skill>/` are pre-#79 legacy). A FULL-SWEEP run (no `--check-staged`) also persists findings
to the durable `_staging/STORE_AHEAD_OF_REPO.md` ledger. Both live in the PRIMARY
checkout's `_staging/` even when run from a git worktree (see STAGING); a worktree's
full sweep prints its findings but leaves that shared ledger to the primary's sweep.

Named mode (2026-11-25): `repo_first_check.py <skill> ...` or `--only a,b` classifies just
those skills (seconds, not the ~340 s full sweep) with the same verdicts and rescue, and
never writes the ledger -- that ledger is REPLACED from each full sweep, so a partial
view would drop every other skill's entry. `--help` lists the modes.

It NEVER blocks a commit -- same posture as Check 4, and for the same reason: a
mirror-state finding is not a content-quality finding, and a false positive here
must not be able to stop Gabriel committing. Fail-open on every error path, EXCEPT
it never lets an unreachable cache root masquerade as a clean sweep (see main()).
"""

from __future__ import annotations

import re
import os
import subprocess
import tempfile
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from package_skills import CODE_ONLY_SKILLS, SHARED_ROOT_DEPS, _dep_pair, is_bundled  # noqa: E402
from pending_reimport import (  # noqa: E402
    CACHE_ROOT,
    REPO,
    _file_history_hashes,
    _git_blob_bytes,
    _git_text,
    _isdir_long,
    _isfile_long,
    _normalized_hash_bytes,
    _primary_checkout,
    _read_bytes_long,
    _win_long,
    all_skill_dirs,
    classify_shared_copy,
    installed_skill_dir,
    unreachable_cache_roots,
    update_entries,
)

# Untracked durable state lives in the PRIMARY checkout's _staging/, never a
# worktree's: `git worktree remove` destroys a worktree's _staging/, and a rescue
# copy is the only surviving copy of the clobbered cache content (the pre-commit
# hook runs --check-staged inside whichever worktree is committing). Same fix as
# pending_reimport's ledger (#78). REPO itself stays this checkout's root -- the
# sweep must read the checkout's own content.
STAGING = _primary_checkout(REPO) / '_staging'
RESCUE_DIR = STAGING / 'repo-first-rescue'

ORIGIN_MAIN = 'origin/main'
MAIN_BEHIND = 'MAIN-BEHIND-ORIGIN'
# Unattended runs (daily guard, hooks) must fail fast on expired credentials rather
# than stall on a Git Credential Manager prompt until the timeout.
NONINTERACTIVE_GIT_ENV = {'GIT_TERMINAL_PROMPT': '0', 'GCM_INTERACTIVE': 'never'}

# Verdicts this module treats as an actionable REPO-FIRST violation: rescued, printed
# loudly, and (full sweep only) ledgered. UNKNOWN is deliberately excluded -- it means
# "could not determine direction" (git unavailable / untracked), and auto-treating an
# unverified state as a confirmed violation would fabricate exactly the kind of finding
# this repo's other drift tools go out of their way never to fabricate.
BAD_VERDICTS = ('CACHE-AHEAD', 'DIVERGENT', 'REPO-MISSING')

# The reverse-direction companion to _staging/PENDING_REIMPORT.md (which only ever
# tracks repo-ahead-of-cache, seeded at commit time). This ledger is written by a
# FULL SWEEP (`python tools/repo_first_check.py`, no --check-staged) so a skill nobody
# is currently committing to -- exactly how masterlease-jurisdiction-rebase drifted
# unnoticed three times on 2026-08-04 -- still gets caught and stays durably visible
# past this run's console output, instead of requiring someone to think to run this by
# hand and read it before the terminal scrolls.
LEDGER = STAGING / 'STORE_AHEAD_OF_REPO.md'

LEDGER_HEADER = (
    '# STORE AHEAD OF REPO -- runtime cache holds content never committed to this repo\n'
    '#\n'
    '# UNTRACKED local state (see .gitignore). Written by a FULL-SWEEP run of\n'
    '# tools/repo_first_check.py (`python tools/repo_first_check.py`, no --check-staged --\n'
    '# that flag only inspects skills already staged in the commit about to happen and\n'
    '# cannot see this direction of drift on a skill nobody is committing to). Each line is\n'
    '# a skill where the AppData runtime cache is CACHE-AHEAD, DIVERGENT, or REPO-MISSING\n'
    '# (see BAD_VERDICTS) vs this repo on at least one shipped file -- i.e. edited\n'
    '# platform-side (Cowork create-skill / save_skill / a direct cache write) and never\n'
    '# committed here. This is the REVERSE of _staging/PENDING_REIMPORT.md (repo-ahead-of-\n'
    '# cache, pending a Save-skill reimport). Companion rescue copies of the about-to-be-\n'
    '# clobbered cache content (if a commit has since touched the skill) live under\n'
    '# _staging/repo-first-rescue/<skill>/<UTC timestamp>-<checkout>/ -- reconcile from\n'
    '# the newest; flat files directly under <skill>/ are pre-#79 legacy rescues.\n'
    '#\n'
    '# THIS LEDGER IS DERIVED, NOT AN EVENT LOG -- unlike PENDING_REIMPORT.md, no line here\n'
    '# is ever hand-cleared. It reflects live state as of the last full-sweep run: commit the\n'
    '# drifted file(s) into the repo (repo-first rule) and the entry clears itself on the\n'
    '# next full sweep once content matches again. The "pending since" timestamp is carried\n'
    '# forward from a skill\'s first-seen run so staleness is visible even as the ledger\n'
    '# content itself refreshes every run. If the cache root was unreachable when a sweep\n'
    '# ran (e.g. a Cowork bash sandbox -- see _win_long()\'s docstring), that run skipped\n'
    '# this ledger entirely rather than writing one -- an unreachable store is a reporting\n'
    '# gap, never grounds to report every previously-drifted skill as resolved.\n'
    '\n'
)


def _content_hash(data: bytes) -> str:
    """The one hash rule for every side this module compares: repo file, cache file and
    each historical version. Every zip container (.docx, .xlsx) ends in NUL bytes, so
    stripping them from the files but not from history meant an older template could never
    match its own commit (2026-12-22)."""
    return _normalized_hash_bytes(data.rstrip(b'\x00'))


def _hash_file(path: Path):
    """EOL-normalized content hash, with trailing NUL padding stripped.

    NUL padding is a platform-upload artifact, not content (ora-skill-store-drift-check
    step 2b) -- a padded-but-identical cache file must read IN-SYNC, not CACHE-AHEAD,
    or this check would false-positive on every padded skill.

    Long-path-safe (pending_reimport._read_bytes_long) -- a deep cache path past
    MAX_PATH must raise OSError like a genuinely missing/locked file, not silently
    misread, since this already degrades to None on OSError.
    """
    try:
        return _content_hash(_read_bytes_long(path))
    except OSError:
        return None


def _origin_main_hashes(repo_root: Path, relpath: str) -> set:
    """EOL-normalized hashes of relpath at every commit on origin/main that local
    main has NOT merged yet (HEAD..origin/main). Deliberately not origin/main's whole
    ancestry: a blob local main already contains -- e.g. a file a merged PR later
    deleted, still sitting stale in the cache -- must keep its real verdict
    (REPO-AHEAD), not be excused as lag that catch_up_main.py could never clear
    (review finding 2026-09-17). Empty set when there is no origin/main ref or
    nothing unmerged -- callers then keep their original verdict."""
    revs = _git_text(repo_root, 'rev-list', f'HEAD..{ORIGIN_MAIN}', '--', relpath)
    out = set()
    for rev in (revs or '').split():
        data = _git_blob_bytes(repo_root, rev, relpath)
        if data is not None:
            out.add(_content_hash(data))
    return out


def _behind_origin(verdict: str, cache_h, repo_root: Path, relpath: str) -> str:
    """Relabel DIVERGENT / REPO-MISSING as MAIN-BEHIND-ORIGIN only when the cache
    copy matches a commit in HEAD..origin/main -- content merged on GitHub that local
    main has not merged yet, which catch_up_main.py clears. A cache copy from an
    unmerged branch, or matching history local main already contains, keeps its
    verdict."""
    if verdict in ('DIVERGENT', 'REPO-MISSING') and cache_h is not None             and cache_h in _origin_main_hashes(repo_root, relpath):
        return MAIN_BEHIND
    return verdict


def _fetch_origin_main(repo_root: Path) -> None:
    """Best-effort, bounded; failures are deliberately ignored (see module docstring)."""
    try:
        subprocess.run(['git', '-C', str(repo_root), 'fetch', '--quiet', 'origin', 'main'],
                       capture_output=True, timeout=60,
                       env={**os.environ, **NONINTERACTIVE_GIT_ENV})
    except (OSError, subprocess.TimeoutExpired):
        pass


def _staged_skills(repo_root: Path = REPO) -> list[str]:
    try:
        out = subprocess.run(
            ['git', 'diff', '--cached', '--name-only'],
            cwd=repo_root, capture_output=True, text=True, check=False,
        ).stdout
    except OSError:
        return []
    skills = set()
    for line in out.splitlines():
        top = line.split('/')[0]
        if top and (repo_root / top / 'SKILL.md').is_file():
            skills.add(top)
    return sorted(skills)


def _packaged_rel_paths(skill: str, repo_root: Path = REPO) -> list[str]:
    """Bundled-shaped relative paths that exist on the REPO side. See
    _cache_only_rel_paths() for the complementary cache-side walk -- a file that
    exists ONLY in the cache is invisible to this function by construction."""
    sd = repo_root / skill
    rels = []
    for p in sd.rglob('*'):
        if not p.is_file():
            continue
        rel = p.relative_to(sd).as_posix()
        try:
            keep = is_bundled(rel)
        except TypeError:
            keep = is_bundled(str(p))
        if keep:
            rels.append(rel)
    return sorted(rels)


def _cache_only_rel_paths(cache_dir: Path, exclude: set[str]) -> list[str]:
    """Bundled-shaped files that exist ONLY in the cache -- created platform-side
    (Cowork create-skill / a direct cache write) with no repo counterpart at all.
    _packaged_rel_paths() only ever walks the repo side, so a brand-new file that
    never existed there is invisible to it (2026-08-04 review finding: this is
    exactly the masterlease-jurisdiction-rebase v1.6 shape, where a new
    scripts/ora_docx_redline.py appeared cache-side before it was ever committed).

    KNOWN LIMITATION: this rglob is not long-path-safe (unlike the individual-file
    checks elsewhere in this module, which route through _isfile_long/_win_long) --
    a bundled file past Windows' MAX_PATH inside a deeply-nested AppData cache path
    can be silently missed the same way plain pathlib misreads any long path (see
    _win_long()'s own docstring for the general hazard). Not fixed here; flag it if
    a cache-only finding needs to be trusted at exactly that depth.
    """
    rels = []
    for p in cache_dir.rglob('*'):
        if not p.is_file():
            continue
        rel = p.relative_to(cache_dir).as_posix()
        if rel in exclude:
            continue
        try:
            keep = is_bundled(rel)
        except TypeError:
            keep = is_bundled(str(p))
        if keep:
            rels.append(rel)
    return sorted(rels)


def classify_skill(skill: str, repo_root: Path = REPO, cache_root: Path = CACHE_ROOT,
                   rpm_root: Path | None = None):
    """-> (verdict, [(relpath, verdict), ...]). Worst verdict wins.

    repo_root/cache_root are parameterized (matching every other drift function in
    this repo -- pending_reimport.sweep_drift, skill_drift_report.report) so this can
    be exercised against a synthetic fixture tree in tests, not just the live stores.
    The installed copy resolves through pending_reimport.installed_skill_dir() (legacy
    cache first, else the rpm store-plugin install; R34-6 follow-up).
    """
    cache_dir = installed_skill_dir(skill, Path(cache_root), rpm_root)
    if not _isdir_long(cache_dir):
        return ('CODE-ONLY' if skill in CODE_ONLY_SKILLS else 'NOT-INSTALLED'), []

    # DIVERGENT and REPO-MISSING outrank CACHE-AHEAD (2026-08-04 fix, found writing
    # this function's first tests): CACHE-AHEAD has one clean fix ("commit it"), but
    # DIVERGENT means the cache matches a commit OFF this branch's ancestry -- a
    # branch-level mixup needing manual reconciliation, never auto-reimport. This is
    # NOT claimed to be identical to skill_drift_report.combine_verdict's DIVERGENT/
    # UNKNOWN-always-wins rule (that function decides a whole-skill SAFE-REMEDY
    # verdict; this one only decides which file's problem headlines a skill that
    # already has a confirmed violation) -- it only needs the narrower property that
    # a skill with one file of each reports the more cautious verdict. UNKNOWN is
    # deliberately NOT given top rank the way combine_verdict gives it: promoting an
    # unverified state to the skill's headline verdict here would drive an automatic
    # ledger write and a rescue-copy side effect from a state where direction could
    # not even be determined -- see BAD_VERDICTS.
    order = {'IN-SYNC': 0, 'REPO-AHEAD': 1, MAIN_BEHIND: 1, 'UNKNOWN': 2, 'CACHE-AHEAD': 3,
             'DIVERGENT': 4}
    order['REPO-MISSING'] = order['CACHE-AHEAD']
    per_file, worst = [], 'IN-SYNC'
    repo_rels = _packaged_rel_paths(skill, repo_root)
    # Shared repo-ROOT deps (target-markets.json etc.) are injected into a consuming
    # skill's cache copy at packaging time from OUTSIDE the skill's own folder --
    # they have no same-named file under repo_root/skill/, so the cache-only scan
    # below would otherwise misclassify every one of them as REPO-MISSING (found via
    # live smoke test: 5 real skills flagged on target-markets.json alone).
    # pending_reimport.shared_dep_report()/classify_shared_copy() already direction-
    # checks these correctly against their true repo-root source; exclude them here
    # rather than duplicate (and potentially disagree with) that logic.
    shared_deps = {_dep_pair(d)[1] for d in SHARED_ROOT_DEPS.get(skill, [])}

    for rel in repo_rels:
        repo_p, cache_p = repo_root / skill / rel, cache_dir / rel
        if not _isfile_long(cache_p):
            continue                      # MISSING-IN-CACHE is the reimport path's finding
        repo_h, cache_h = _hash_file(repo_p), _hash_file(cache_p)
        if repo_h is None or cache_h is None:
            verdict = 'UNKNOWN'
        elif repo_h == cache_h:
            verdict = 'IN-SYNC'
        else:
            anc, allh = _file_history_hashes(repo_root, f'{skill}/{rel}', _content_hash)
            verdict = _behind_origin(classify_shared_copy(cache_h, repo_h, anc, allh),
                                     cache_h, repo_root, f'{skill}/{rel}')
        per_file.append((rel, verdict))
        if order.get(verdict, 2) > order.get(worst, 0):
            worst = verdict

    for rel in _cache_only_rel_paths(cache_dir, set(repo_rels) | shared_deps):
        cache_h = _hash_file(cache_dir / rel)
        if cache_h is None:
            verdict = 'UNKNOWN'
        else:
            anc, allh = _file_history_hashes(repo_root, f'{skill}/{rel}', _content_hash,
                                             full_history=True)
            if anc and cache_h in anc:
                # Removed or renamed in the repo after this install: the cache holds an
                # older point on HEAD's own history, so a reimport drops it and committing
                # it would undo the removal (2026-12-22). HEAD's ancestry only -- an
                # unmerged branch's copy, or one edited since, is still a finding.
                verdict = 'REPO-AHEAD'
            else:
                # repo_hash=None -> classify_shared_copy returns REPO-MISSING
                # unconditionally; a file the repo doesn't ship AT ALL is the same class
                # of problem as CACHE-AHEAD, so it carries the same remedy.
                verdict = _behind_origin(classify_shared_copy(cache_h, None, anc, allh),
                                         cache_h, repo_root, f'{skill}/{rel}')
        per_file.append((rel, verdict))
        if order.get(verdict, 2) > order.get(worst, 0):
            worst = verdict

    return worst, per_file


def _now() -> str:
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%MZ')


def _classify_all(skills, repo_root: Path = REPO, cache_root: Path = CACHE_ROOT,
                  rpm_root: Path | None = None):
    """[(skill, verdict, per_file)] for EVERY skill in `skills`, whatever the
    verdict -- shared by main()'s two modes and by _sweep_findings(), so there is
    exactly one place that calls classify_skill() in a loop with fail-open error
    handling (previously main() and _sweep_findings() each had their own copy)."""
    out = []
    for skill in skills:
        try:
            verdict, per_file = classify_skill(skill, repo_root, cache_root, rpm_root)
        except Exception as exc:          # fail open, always -- one bad skill must
            print(f'repo_first_check: {skill} check errored ({exc}) -- skipped',  # not
                  file=sys.stderr)         # abort the sweep for every other skill
            continue
        out.append((skill, verdict, per_file))
    return out


def _sweep_findings(repo_root: Path = REPO, cache_root: Path = CACHE_ROOT,
                    rpm_root: Path | None = None):
    """BAD_VERDICTS findings only, full sweep across every skill dir in the repo --
    not just a commit's staged set. This is the only path that can see a skill
    nobody is currently committing to, which is exactly how masterlease-
    jurisdiction-rebase drifted unnoticed on 2026-08-04: no commit touched it, so
    --check-staged never looked at it at all.

    Does NOT guard cache-root reachability itself -- see main()'s guard, which sits
    in front of this so an unreachable cache root never reaches record_ledger() as
    an empty (and therefore falsely "everything reconciled") finding set.
    """
    all_results = _classify_all(all_skill_dirs(repo_root), repo_root, cache_root, rpm_root)
    return [(s, v, pf) for s, v, pf in all_results if v in BAD_VERDICTS]


def record_ledger(findings, ledger_path: Path = LEDGER) -> list[str]:
    """Persist full-sweep BAD_VERDICTS findings to the durable STORE_AHEAD_OF_REPO
    ledger. A full sweep is cheap and authoritative for "right now", so each call
    REPLACES the ledger contents rather than merging -- but each skill's original
    "pending since" timestamp is carried forward from the prior ledger (read_entries)
    so staleness stays visible instead of resetting to now on every run. Returns the
    skill names that were in the previous ledger but are no longer drifted --
    auto-cleared, via write_entries()'s existing empty-ledger-deletes-the-file
    convention (shared with PENDING_REIMPORT.md).

    CALLER'S RESPONSIBILITY: `findings` must come from a sweep that actually reached
    a reachable cache root. An empty `findings` list is indistinguishable here from
    "everything reconciled" -- passing it after a failed/unreachable sweep would
    silently wipe every real entry (2026-08-04 review finding). main() guards this
    by checking cache reachability before calling _sweep_findings()/record_ledger()
    at all; any other caller must do the same.

    Runs under the ledger's cross-process lock (update_entries), so a concurrent
    sweep can't interleave its read and write with this one's. Raises
    LedgerLockTimeout -- an OSError, which run() already degrades to a warning --
    when the lock isn't free within its bound; the ledger is then untouched.
    """
    now = _now()
    cleared: list[str] = []

    def replace(entries):
        existing = dict(entries)
        entries.clear()
        entries.update(_ledger_lines(findings, existing, now))
        cleared[:] = sorted(set(existing) - set(entries))

    update_entries(replace, ledger_path, LEDGER_HEADER)
    return cleared


def _ledger_lines(findings, existing: dict[str, str], now: str) -> dict[str, str]:
    entries = {}
    for skill, verdict, per_file in findings:
        bad = [rel for rel, v in per_file if v in BAD_VERDICTS]
        since = now
        m = re.search(r'pending since (\S+)', existing.get(skill, ''))
        if m:
            since = m.group(1)
        entries[skill] = (
            f'- {skill} | pending since {since} | direction: {verdict} | '
            f'files: {", ".join(bad) if bad else "(see console output)"} | '
            f'remedy: commit to the repo first -- the mirror sync (pre-commit Check 4) '
            f'will otherwise clobber this on the next commit that touches this skill'
        )
    return entries


_RESCUE_RUN = re.compile(r'^\d{8}T\d{12}Z-')


def _read_with_stat(path: Path):
    with open(_win_long(path), 'rb') as f:        # long-path-safe, like _read_bytes_long
        return f.read(), os.fstat(f.fileno())


def _divergent_provenance(repo_root: Path, cache_file: Path, max_branches: int = 3) -> str | None:
    """`<short sha> "<subject>" (on <branches>)` for the earliest commit that introduced the
    cache file's exact blob, or None when git can't say. A DIVERGENT verdict used to name
    only the rescue dir, whose `-<checkout>` suffix is the sweeping checkout: 2026-11-03,
    a rescue labelled `-pr167` sent a session to PR #167 (loi-generation) when the cache
    really matched capture commit 24010a4c on the pr131 capture branches. Best effort,
    never raises: provenance is a hint on a finding, not part of the verdict."""
    def git(*args):
        r = subprocess.run(['git', '-C', str(repo_root), *args], capture_output=True, text=True)
        return r.stdout.strip() if r.returncode == 0 else ''
    try:
        blob = git('hash-object', '--no-filters', str(cache_file))
        if not blob:
            return None
        # --find-object also lists the commit that later REPLACED the blob; the earliest
        # hit is the one that introduced it. -m diffs merges too: a blob first created by
        # a conflict resolution is otherwise invisible, and the replacer looks earliest.
        hits = git('log', '--all', '-m', '--reverse', '--format=%h%x00%s',
                   f'--find-object={blob}')
        if not hits:
            return None
        sha, subject = hits.splitlines()[0].split('\0', 1)
        heads = [b.strip().lstrip('* ').strip() for b in
                 git('branch', '-a', '--contains', sha, '--format=%(refname:short)').splitlines()]
        heads = [b for b in heads if b]
        on = ', '.join(heads[:max_branches]) + (f' +{len(heads) - max_branches} more'
                                                 if len(heads) > max_branches else '')
        return f'{sha} "{subject}"' + (f' (on {on})' if on else ' (on no branch)')
    except (OSError, ValueError):
        return None


def _newest_rescue(skill_dir: Path) -> Path | None:
    if not skill_dir.is_dir():
        return None
    runs = sorted(p for p in skill_dir.iterdir() if p.is_dir() and _RESCUE_RUN.match(p.name))
    return runs[-1] if runs else None


def rescue(skill: str, rels: list[str], cache_root: Path = CACHE_ROOT,
           rescue_dir: Path = RESCUE_DIR, checkout: str = REPO.name,
           rpm_root: Path | None = None) -> Path | None:
    """Copy the about-to-be-clobbered cache files into their OWN
    `<rescue_dir>/<skill>/<UTC timestamp>-<checkout>/` dir. Every checkout's pre-commit
    and sweep share rescue_dir (STAGING), and a rescue is the only surviving copy, so a
    later rescue must never overwrite an earlier one. The copy is built under a
    dot-prefixed temp dir and renamed into place, so a failed copy never leaves a
    half-rescue; content identical to the newest rescue reuses that dir. A file that
    cannot be read (a concurrent reimport replaced the cache mid-rescue) is reported
    and skipped -- it never costs the files that were read."""
    skill_dir = rescue_dir / skill
    src_dir = installed_skill_dir(skill, Path(cache_root), rpm_root)
    tmp = None
    try:
        # Bytes AND stat from one open handle: the cache can be replaced (a concurrent
        # Save-skill reimport, or Check 4's mirror sync) the moment the read finishes,
        # and a second look would then abort the rescue or stamp the wrong mtime.
        data, unread = {}, []
        for rel in rels:
            try:
                data[rel] = _read_with_stat(src_dir / rel)
            except OSError as exc:
                unread.append(f'{rel} ({exc.strerror or exc})')
        if unread:
            print(f'repo_first_check: rescue of {skill} could not read {len(unread)} '
                  f'file(s) from the cache (replaced mid-rescue?): {", ".join(unread)}',
                  file=sys.stderr)
        if not data:
            print(f'repo_first_check: rescue copy failed for {skill}: nothing readable',
                  file=sys.stderr)
            return None
        newest = _newest_rescue(skill_dir)
        if newest and all((newest / rel).is_file() and (newest / rel).read_bytes() == b
                          for rel, (b, _st) in data.items()):
            return newest
        stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        name = f"{stamp}-{re.sub(r'[^A-Za-z0-9._-]', '_', checkout)}"
        skill_dir.mkdir(parents=True, exist_ok=True)
        tmp = Path(tempfile.mkdtemp(prefix=f'.tmp-{name}-', dir=skill_dir))
        for rel, (b, st) in data.items():
            tgt = tmp / rel
            tgt.parent.mkdir(parents=True, exist_ok=True)
            tgt.write_bytes(b)
            # Keep the cache file's mtime (when the platform-side edit happened).
            # Metadata is best-effort: it must never cost the bytes.
            try:
                os.utime(tgt, ns=(st.st_atime_ns, st.st_mtime_ns))
            except OSError:
                pass
        final = skill_dir / name
        os.rename(tmp, final)
        return final
    except OSError as exc:                # never let a rescue failure block anything
        # A temp dir that got this far may hold the only copy -- leave it, say where.
        kept = f' (partial copy kept at {tmp})' if tmp is not None and tmp.exists() else ''
        print(f'repo_first_check: rescue copy failed for {skill}: {exc}{kept}', file=sys.stderr)
        return None


def _reconcile_owner_line(skill: str) -> str:
    """Who is reconciling this skill, read from its reconcile-<skill> claim (2026-12-10).
    REPORT only: the sweep runs in whichever session swept, usually not the one that will
    reconcile, so claiming here would name the wrong owner. Never raises."""
    try:
        import reimport_claims as rc
        if rc.load_lib() is None:
            return ('Reconcile owner: unknown (claim_work is not available here, so claims '
                    'cannot be read).')
        c = rc.reconcile_holder(skill, strict=True)   # a read failure must not read as "none"
        if c is None:
            return (f'Reconcile owner: none claimed. The session that reconciles it claims it '
                    f'first: python tools/repo_first_check.py --claim-reconcile {skill} '
                    f'--purpose "<what/why>"')
        if rc.is_own(c):
            return f'Reconcile owner: this session ({rc.describe_holder(c)}).'
        if not rc.is_attributable(c):
            return (f'Reconcile owner: an unattributable claim ({rc.describe_holder(c)}) -- no '
                    f'session can be identified; the reconciling session may claim over it with '
                    f'--claim-reconcile {skill}.')
        return (f'Reconcile owner: {rc.describe_holder(c)}. Coordinate with that session '
                f'before touching {skill}.')
    except Exception as exc:              # an ownership read must never break a sweep
        return f'Reconcile owner: unknown (claim read failed: {type(exc).__name__}).'


def reconcile_cmd(action: str, skill: str, repo_root: Path = REPO, purpose: str | None = None,
                  force: bool = False) -> int:
    """--claim-reconcile / --release-reconcile. Exit 0 done, 3 refused by another session's
    claim, 2 unknown skill, 1 nothing of this session's to release."""
    import reimport_claims as rc
    if skill not in set(all_skill_dirs(repo_root)):
        print(f'repo_first_check: unknown skill: {skill} -- no skill dir with a SKILL.md in '
              f'{repo_root}', file=sys.stderr)
        return 2
    if action == 'release':
        if rc.load_lib() is None:         # fail open, same as --claim-reconcile
            print(f'repo_first_check: claim_work is not available here -- no reconcile claim '
                  f'on {skill} to release')
            return 0
        if rc.release_reconcile(skill):
            print(f'repo_first_check: released the reconcile claim on {skill}')
            return 0
        print(f'repo_first_check: no reconcile claim on {skill} held by this session',
              file=sys.stderr)
        return 1
    # Both the sweeping checkout's and the primary's skill dir, so a reconcile done in a
    # worktree is covered by shared-checkout-guard as well as edits in the primary.
    paths = sorted({str((Path(repo_root) / skill).resolve()),
                    str((_primary_checkout(repo_root) / skill).resolve())})
    ok, msg = rc.claim_reconcile(skill, purpose or f'reconcile {skill} rescue into the repo',
                                 paths=paths, force=force)
    print(f'repo_first_check: {msg}', file=sys.stdout if ok else sys.stderr)
    return 0 if ok else 3


def run(check_staged: bool, repo_root: Path = REPO, cache_root: Path = CACHE_ROOT,
        ledger_path: Path = LEDGER, rescue_dir: Path = RESCUE_DIR,
        rpm_root: Path | None = None, only: list[str] | None = None,
        strict: bool = False) -> int:
    """Core logic, fully parameterized on every store it touches -- the test seam.
    main() is a thin CLI wrapper around this (mirroring skill_drift_report.report()'s
    own repo_root/cache_root parameterization) so the WHOLE control flow, including
    the cache-reachability guard and the ledger write, can be exercised against a
    disposable fixture tree instead of monkeypatching module globals or risking a
    test writing into the real repo's _staging/ directory.

    `only` (named-skill mode, 2026-11-25): classify just those skills -- same verdicts,
    same rescue, same exit code -- and NEVER write the ledger. The ledger is REPLACED
    from each full sweep, so writing it from a partial view would drop every other
    skill's entry (same principle as the worktree rule below). Unknown names exit 2
    before anything is read.
    """
    if only is not None:
        known = set(all_skill_dirs(repo_root))
        unknown = [s for s in only if s not in known]
        if unknown:
            print(f'repo_first_check: unknown skill(s): {", ".join(unknown)} -- no skill '
                  f'dir with a SKILL.md in {repo_root}', file=sys.stderr)
            return 2
    quiet = check_staged

    unreachable = unreachable_cache_roots(Path(cache_root), rpm_root)
    if unreachable:
        # Never fabricate: an unreachable cache root must not look like "nothing
        # drifted". Fatal specifically for record_ledger(), which reads an empty
        # findings list as "every previously-drifted skill has reconciled" and WIPES
        # the ledger clean -- reproduced on a fixture during code review, and not
        # hypothetical: _win_long()'s own docstring documents CACHE_ROOT as
        # unresolvable from a Cowork bash sandbox specifically. Same posture as
        # skill_drift_report.report()'s cache_root_unreadable guard: bail before
        # calling classify_skill or record_ledger at all, so an existing ledger is
        # left untouched rather than being read as "resolved". BOTH install roots
        # count (R34-6 follow-up): most skills now live under the rpm store-plugin
        # root, so a sweep that could read only the legacy cache would clear ~every
        # real entry from this REPLACE-semantics ledger.
        roots = ', '.join(str(r) for r in unreachable)
        print(f'repo_first_check: cache root unreadable ({roots}) -- no findings '
              f'computed, ledger left untouched (this is a reporting gap, never a '
              f'clean result)', file=sys.stderr)
        return 5 if strict else 0

    if not check_staged:                  # pre-commit path stays offline and fast
        _fetch_origin_main(repo_root)
    if only is not None:
        skills = list(only)
    else:
        skills = _staged_skills(repo_root) if check_staged else all_skill_dirs(repo_root)
    all_results = _classify_all(skills, repo_root, cache_root, rpm_root)
    findings = [(s, v, pf) for s, v, pf in all_results if v in BAD_VERDICTS]

    if not quiet:
        for skill, verdict, _ in all_results:
            if verdict not in BAD_VERDICTS:
                print(f'  {skill:<34} {verdict}')

    why = {
        'CACHE-AHEAD': 'runtime cache holds content that was never committed on ANY branch',
        'DIVERGENT': 'runtime cache matches a commit OFF this branch\'s ancestry',
        'REPO-MISSING': 'runtime cache holds a file the repo does not ship, and its content '
                         'is in no version this branch\'s history had at that path',
    }
    fix = {
        'CACHE-AHEAD': 'Edited platform-side and never committed -- commit it to the repo first.',
        'DIVERGENT': 'Installed from another branch -- reconcile the branches, do not auto-reimport.\n'
                     '   If the matched commit is a capture/branch whose content main later '
                     're-landed (squash), diff the rescue against main: when main holds '
                     'everything the rescue does, the cache copy is stale -- main wins, '
                     'repackage + Save-skill, no repo change.',
        'REPO-MISSING': 'Created platform-side (create-skill / a direct cache write) with no '
                         'repo counterpart -- commit it to the repo, or delete it from the '
                         'cache if it should not exist.',
    }
    for skill, verdict, per_file in findings:
        # Each bad FILE keeps its OWN verdict for the why/fix text (2026-08-04 fix,
        # found writing this function's first tests) -- a skill can have one
        # CACHE-AHEAD file and one DIVERGENT file, and the skill-level aggregate
        # `verdict` (the worse of the two, used only for the banner line) previously
        # mislabeled every file with that single verdict's explanation, telling a
        # DIVERGENT file's reader to "just commit it" when the real fix is "reconcile
        # the branches, do not auto-reimport."
        bad = [(rel, v) for rel, v in per_file if v in BAD_VERDICTS]
        print('', file=sys.stderr)
        print(f'!! REPO-FIRST {verdict}: {skill}', file=sys.stderr)
        for rel, v in bad:
            print(f'     {rel} -- {why[v]}', file=sys.stderr)
            if v == 'DIVERGENT':
                where = _divergent_provenance(
                    repo_root, installed_skill_dir(skill, Path(cache_root), rpm_root) / rel)
                if where:
                    print(f'       matches {where}', file=sys.stderr)
        for v in ('CACHE-AHEAD', 'REPO-MISSING', 'DIVERGENT'):
            if v in {bv for _, bv in bad}:
                print(f'   {fix[v]}', file=sys.stderr)
        print('   The mirror sync that runs next WILL overwrite it.', file=sys.stderr)
        dest = rescue(skill, [rel for rel, _ in bad], cache_root, rescue_dir,
                      checkout=Path(repo_root).resolve().name, rpm_root=rpm_root)
        if dest:
            print(f'   Rescued the cache copy -> {dest}', file=sys.stderr)
            print(f'   (the "-{Path(repo_root).resolve().name}" suffix names the checkout that ran '
                  f'this sweep, not the branch the cache was installed from)', file=sys.stderr)
            print('   Reconcile it into the repo before relying on either store.', file=sys.stderr)
        print(f'   {_reconcile_owner_line(skill)}', file=sys.stderr)

    if only is not None:
        # Partial view: never the ledger (see run()'s docstring). Full sweeps own it.
        print('repo_first_check: partial run -- ledger untouched')
    elif not check_staged and _primary_checkout(repo_root).resolve() != Path(repo_root).resolve():
        # The ledger is derived and every verdict is relative to the swept branch,
        # while the ledger itself is shared (STAGING). A feature worktree's sweep would
        # replace the primary's ledger -- a clean one wiping entries and resetting
        # their "pending since" -- so only the primary checkout's sweep owns it.
        print(f'repo_first_check: {repo_root} is not the primary checkout -- findings '
              f'printed only, {ledger_path.name} left untouched')
    elif not check_staged:
        # Full sweep only -- --check-staged's narrower staged-skill scope would
        # otherwise make the ledger flicker skills in and out on every unrelated
        # commit. The full sweep is the only mode that ever sees a skill nobody is
        # currently committing to, so it's the only mode that owns this ledger. Safe
        # to call unconditionally here: the cache-reachability guard above already
        # returned before this point if cache_root were unreachable.
        try:
            cleared = record_ledger(findings, ledger_path)
        except OSError as exc:
            # Never blocks: a ledger lock held past its bound (LedgerLockTimeout) or a
            # file lock outlasting write_entries' retry both land here, ledger untouched.
            print(f'repo_first_check: ledger write failed ({exc}) -- {ledger_path.name} '
                  f'left untouched; findings above still stand', file=sys.stderr)
        else:
            if cleared:
                noun = 'entry' if len(cleared) == 1 else 'entries'
                print(f'repo_first_check: cleared {len(cleared)} resolved ledger {noun} '
                      f'-> {ledger_path.name}: {", ".join(cleared)}')
            elif findings:
                print(f'repo_first_check: {len(findings)} skill(s) recorded -> {ledger_path}')

    behind = sorted(s for s, v, _ in all_results if v == MAIN_BEHIND)
    if behind and not quiet:
        print(f'repo_first_check: {len(behind)} skill(s) {MAIN_BEHIND} ({", ".join(behind)}) '
              f'-- installed from PRs already merged to origin/main that local main has not '
              f'merged yet. Routine, not a violation: run tools/catch_up_main.py.')

    # A removed or renamed file is invisible to pending_reimport (it walks the repo side
    # only), so this line is the one place that says why the skill is behind.
    leftover = [f'{s}/{rel}' for s, _, pf in all_results for rel, v in pf
                if v == 'REPO-AHEAD' and not (repo_root / s / rel).is_file()]
    if leftover and not quiet:
        print(f'repo_first_check: {len(leftover)} installed file(s) since removed or renamed '
              f'in the repo: {", ".join(leftover)}. Do not commit them back; reimporting the '
              f'skill (Save skill) drops them.')

    if not findings and not quiet:
        print('repo_first_check: no cache-ahead skills (repo leads the platform)')
    if strict and findings:
        # --strict (2026-12-11): reimport_cycle's closing sweep printed "exit 0" while
        # deal-execution sat DIVERGENT. Opt-in only: the default stays advisory, and the
        # doctrine guard reads the output, never the code.
        print(f'repo_first_check: --strict: {len(findings)} skill(s) CACHE-AHEAD / '
              f'REPO-MISSING / DIVERGENT -- exit 4', file=sys.stderr)
        return 4
    return 0                              # advisory only -- never blocks


_USAGE_EPILOG = """\
modes:
  (no args) / --all     FULL sweep of every skill dir; the only mode that writes
                        _staging/STORE_AHEAD_OF_REPO.md (primary checkout only).
                        ~105 skills, several minutes. Use for the closing sweep and
                        the daily doctrine guard.
  <skill> ... / --only a,b
                        NAMED mode: classify just those skills (seconds). Same
                        verdicts, rescue and exit code as a full sweep, but the
                        ledger is never touched ("partial run -- ledger untouched").
                        Use for package-and-stage-skill's per-skill checks and the
                        post-Save-skill check. Unknown names exit 2.
  --check-staged        pre-commit hook: only skills staged in the commit, quiet,
                        offline, never the ledger.
  --claim-reconcile SKILL [--purpose TEXT] [--force]
                        run by the session that will RECONCILE a rescued skill into
                        the repo: claims reconcile-SKILL (claim_work, 2h TTL, with the
                        skill dir as paths). Every sweep that rescues SKILL prints the
                        holder. Exit 3 when another session holds it (--force takes
                        it over). Sweeps never claim.
  --release-reconcile SKILL
                        release this session's reconcile claim once the reconcile has
                        landed. Exit 1 when this session holds none.

Advisory: a sweep exits 0 whatever it finds (2 for unknown skill names / bad usage).
--strict: exit 4 on CACHE-AHEAD / REPO-MISSING / DIVERGENT, 5 when a cache root is
unreadable. Reconcile modes: 3 when another session holds the claim.
"""


def main(argv: list[str] | None = None) -> int:
    import argparse
    ap = argparse.ArgumentParser(
        prog='repo_first_check.py',
        description='REPO-FIRST detector: is the installed runtime copy of a skill AHEAD '
                    'of this repo (CACHE-AHEAD / DIVERGENT / REPO-MISSING)?',
        epilog=_USAGE_EPILOG, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('skills', nargs='*', help='skill dir name(s) to check (named mode)')
    ap.add_argument('--only', action='append', default=[], metavar='A,B',
                    help='comma-separated skill names; same as positional names')
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument('--all', action='store_true',
                      help='explicit full sweep (the default with no names)')
    mode.add_argument('--check-staged', action='store_true',
                      help='pre-commit mode: staged skills only')
    mode.add_argument('--claim-reconcile', metavar='SKILL',
                      help='claim reconciling SKILL for this session (see modes below)')
    mode.add_argument('--release-reconcile', metavar='SKILL',
                      help="release this session's reconcile claim on SKILL")
    ap.add_argument('--purpose', help='with --claim-reconcile: what the reconcile is')
    ap.add_argument('--strict', action='store_true',
                    help='exit 4 when any skill is CACHE-AHEAD / REPO-MISSING / DIVERGENT, '
                         'and 5 when the cache is unreadable (default: always 0, advisory)')
    ap.add_argument('--force', action='store_true',
                    help="with --claim-reconcile: take over another session's claim")
    a = ap.parse_args(argv)
    # `is not None`, never truthiness: an empty $SKILL ("") must reach reconcile_cmd's
    # unknown-skill exit 2, not fall through to a full ledger-REPLACING sweep (review of
    # 131aac6; same failure the blank-name guard below blocks for --only "").
    reconcile = (a.claim_reconcile if a.claim_reconcile is not None
                 else a.release_reconcile)
    if a.strict and reconcile is not None:
        ap.error('--strict applies to sweeps, not --claim-reconcile / --release-reconcile')
    if (a.purpose is not None or a.force) and a.claim_reconcile is None:
        ap.error('--purpose and --force only apply to --claim-reconcile')
    if reconcile is not None:
        if a.skills or a.only:
            ap.error('--claim-reconcile / --release-reconcile take exactly one skill')
        return reconcile_cmd('claim' if a.claim_reconcile else 'release',
                             reconcile.strip().strip('/\\'), purpose=a.purpose, force=a.force)
    names: list[str] = []
    for n in [*a.skills, *(x for v in a.only for x in v.split(','))]:
        n = n.strip().strip('/\\')
        if n and n not in names:
            names.append(n)
    named = bool(a.skills or a.only)      # what was ASKED for, not what survived cleaning
    if named and (a.all or a.check_staged):
        ap.error('skill names cannot be combined with --all or --check-staged')
    if named and not names:
        # An empty $SKILLS in a named call must never become a full, ledger-REPLACING
        # sweep (refute 2026-11-25, C5). Run with no arguments for a full sweep.
        ap.error('no skill names given (blank --only / name) -- refusing to fall back to '
                 'a full sweep; run with no arguments for that')
    return run(a.check_staged, only=names or None, strict=a.strict)


if __name__ == '__main__':
    sys.exit(main())
