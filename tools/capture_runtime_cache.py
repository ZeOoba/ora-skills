"""Capture runtime-cache-only skill content into git within minutes of a Save-skill click.

The problem this exists for
---------------------------
A skill saved from Cowork (a `propose_skills` card, create-skill, a Save-skill click on a
package built from an unmerged branch) lands in the AppData runtime cache and NOWHERE
ELSE. Nothing writes it to the repo. `repo_first_check.py` detects that state and rescues
a copy to the untracked `_staging/repo-first-rescue/`, but only when someone runs a sweep
or commits to that skill -- and pre-commit Check 4 (`sync_appdata_mirror.py`) then copies
the older repo file OVER the newer cache copy. On 2026-10-15 a full sweep found 13 skills
in that state, some sitting since 2026-09-17, and estoppel-request-generation's
uncommitted v1.2 was one package install away from being destroyed.

The fix is to stop relying on a sweep: get the cache-only content into git at save time.
There is no hook on the platform's Save-skill click, but a click is observable -- the
platform tears down and recreates the skill's cache directory (see package-and-stage-skill,
"CreationTime discriminator"). This tool runs every few minutes from Windows Task
Scheduler, notices a changed cache directory, and commits the cache-only files VERBATIM to
a capture branch and PR. It does not reconcile: preservation now, review later.

What a run does
---------------
1. Fast path. Fingerprint every installed skill directory (dir CreationTime, file count,
   newest mtime, total bytes) and compare with the last run's fingerprints. Unchanged
   skills are skipped, so an idle run costs a directory walk and nothing else.
2. Pre-filter against this checkout (`repo_first_check.classify_skill`). Only a skill with
   a file classed CACHE-AHEAD or REPO-MISSING -- content never committed on any branch --
   goes further. MAIN-BEHIND-ORIGIN, REPO-AHEAD and DIVERGENT content already exists in
   git and is never captured; YAML quoting / EOL / NUL-padding differences are already
   normalized away by the shared hasher, so platform reserialization is not a capture.
3. Confirm against origin/main in a throwaway detached worktree, so a lagging local main
   cannot make already-merged content look new.
4. De-duplicate: a (skill, {file: hash}) set already captured in an earlier run is not
   captured again.
5. Copy only the flagged files from the cache into the worktree and commit one commit per
   skill. Hooks are disabled for these commits (core.hooksPath -> an empty dir): the
   frontmatter gate must never block preservation, and post-commit would otherwise
   record a false PENDING-REIMPORT for content the cache already holds.
6. Run ~/.claude's fail-closed confidential-terms pre-push scanner over the new commits
   (captured content never passed a human or a Code-surface guard), then the machine-local
   real-identifier denylist (tools/real-identifiers.local.json in the primary checkout;
   absent = blocked, Gabriel 2026-11-23) over every captured file and commit message.
   Only when both pass:
   push the branch and open a PR marked DO-NOT-MERGE-AS-IS. The worktree is removed
   either way. A blocked or failed push leaves the commits on the local branch, exits 1,
   and is retried on the next run. Once that branch is deleted or archived (its content
   was reconciled another way), the next run logs DROPPED, moves the entry to
   `dropped_push` in state.json, and stops retrying it.

Usage
-----
    python tools/capture_runtime_cache.py              # fast path: changed skills only
    python tools/capture_runtime_cache.py --full       # every installed skill
    python tools/capture_runtime_cache.py --dry-run    # report only: no commit/push/PR/state
    python tools/capture_runtime_cache.py --full --dry-run

Exit 0 = nothing to do, or captured and pushed. Exit 1 = an error a human must see (push or
PR creation failed, cache root unreachable, worktree failure) -- Task Scheduler's
LastTaskResult then reads non-zero, which automation-health-monitor surfaces.

State and log (untracked) live in the PRIMARY checkout's `_staging/runtime-capture/`:
`state.json` (fingerprints, captured hashes, branches awaiting push) and `capture.log`.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pending_reimport as _pending_reimport  # noqa: E402
from pending_reimport import (  # noqa: E402
    CACHE_ROOT, REPO, _primary_checkout, _read_bytes_long, installed_skill_dir,
    installed_skill_dirs, unreachable_cache_roots,
)
from repo_first_check import NONINTERACTIVE_GIT_ENV, _hash_file, classify_skill  # noqa: E402

CAPTURE_VERDICTS = ('CACHE-AHEAD', 'REPO-MISSING')
STATE_DIR = _primary_checkout(REPO) / '_staging' / 'runtime-capture'
STATE_FILE = STATE_DIR / 'state.json'
LOG_FILE = STATE_DIR / 'capture.log'
LOCK_FILE = STATE_DIR / '.lock'
LOCK_STALE_SECONDS = 30 * 60
WORKTREE_PARENT = REPO.parent / 'ora-skills-wt'
BRANCH_PREFIX = 'capture/runtime-cache-'
CREATE_NO_WINDOW = 0x08000000 if os.name == 'nt' else 0
GIT_ENV = {**os.environ, **NONINTERACTIVE_GIT_ENV}

# Keep each new commit's attribution consistent with the rest of the repo.
TRAILER = 'Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>'


# ---------------------------------------------------------------- pure helpers (tested)

def fingerprint(skill_dir: Path) -> str:
    """Cheap change signature for one installed skill directory. A Save-skill install
    recreates the directory (CreationTime moves); a mirror sync rewrites files in place
    (mtimes/size move). Either changes this string; an idle cache never does."""
    count, newest, size = 0, 0.0, 0
    for p in skill_dir.rglob('*'):
        if p.is_file():
            st = p.stat()
            count += 1
            size += st.st_size
            newest = max(newest, st.st_mtime)
    return f'{skill_dir.stat().st_ctime:.0f}|{count}|{newest:.0f}|{size}'


def changed_skills(current: dict, previous: dict) -> list:
    """Skills whose fingerprint is new or differs from the previous run."""
    return sorted(s for s, fp in current.items() if previous.get(s) != fp)


JUNK_PARTS = ('.pytest_cache', '__pycache__', '.mypy_cache', '.ruff_cache')


def is_junk(rel: str) -> bool:
    """Tool/runtime debris that a cache directory can accumulate but that is never
    skill content (a pytest cache inside the eval harness was the live example)."""
    parts = rel.replace('\\', '/').split('/')
    return any(p in JUNK_PARTS for p in parts) or rel.endswith(('.pyc', '.pyo'))


def files_to_capture(per_file) -> list:
    """Relative paths whose verdict means 'never committed on any branch'."""
    return sorted(rel for rel, verdict in per_file
                  if verdict in CAPTURE_VERDICTS and not is_junk(rel))


def parse_ignore(text: str) -> set:
    """Skill names never to capture: platform/Anthropic-provided skills that live in the
    same runtime cache but are not ORA content. One name per line; '#' comments."""
    out = set()
    for line in text.splitlines():
        name = line.split('#', 1)[0].strip()
        if name:
            out.add(name)
    return out


def already_captured(state: dict, skill: str, key: dict) -> bool:
    """True when this exact {relpath: normalized hash} set was captured before."""
    return any(entry.get('files') == key for entry in state.get('captured', {}).get(skill, []))


def record_capture(state: dict, skill: str, key: dict, branch: str, when: str) -> None:
    state.setdefault('captured', {}).setdefault(skill, []).append(
        {'files': key, 'branch': branch, 'at': when})


def commit_message(skill: str, rels: list, verdicts: dict, cache_ctime: str) -> str:
    lines = [f'capture({skill}): runtime-cache-only content, verbatim', '']
    lines.append('Content saved to the Cowork runtime cache that was never committed on any')
    lines.append('branch, captured unmodified so it cannot be lost to a mirror sync. NOT')
    lines.append('reconciled: review against main before merging (package-and-stage-skill).')
    lines.append('')
    lines.append(f'Cache directory created: {cache_ctime}')
    for rel in rels:
        lines.append(f'- {rel}: {verdicts.get(rel, "?")}')
    lines += ['', TRAILER]
    return '\n'.join(lines) + '\n'


def pr_body(rows: list, stamp: str) -> str:
    """rows: [(skill, [rel...], cache_ctime)]"""
    out = [
        '**DO NOT MERGE AS-IS.** Automated capture by `tools/capture_runtime_cache.py` '
        f'(run {stamp}).',
        '',
        'Each commit copies files that existed only in the Cowork runtime cache '
        '(CACHE-AHEAD / REPO-MISSING: never committed on any branch) into the repo verbatim, '
        'so they survive the next mirror sync. The confidential-terms pre-push scan passed '
        'before push. Commit hooks were disabled for these commits, so frontmatter and '
        'description checks have NOT run.',
        '',
        '| Skill | Captured file(s) | Cache dir created |',
        '|---|---|---|',
    ]
    for skill, rels, ctime in rows:
        out.append(f'| {skill} | {", ".join(rels)} | {ctime} |')
    out += [
        '',
        '**To land this content:** for each skill, compare the captured file with `main`. If '
        'the capture strictly adds to main, it can be merged after `tools/frontmatter_sweep.py` '
        'and the local gates pass. If main has moved since the cache copy was made, reconcile on '
        'a fresh branch (cache as base, re-apply main\'s hunks), bump the version, and end its '
        'squash message with the trailer `Supersedes-Capture: #<this PR> <skill>` naming each '
        'skill that reconcile lands. `tools/sweep_capture_prs.py` (run daily by this task) closes '
        'this PR once trailers on main cover every skill above. Never merge a capture that '
        'removes content main has.',
        '',
        'Generated by `tools/capture_runtime_cache.py` (ORA Skill Cache Capture task).',
    ]
    return '\n'.join(out) + '\n'


# ---------------------------------------------------------------- side-effecting layer

def _now(fmt='%Y-%m-%dT%H:%M:%SZ') -> str:
    return datetime.now(timezone.utc).strftime(fmt)


def _log(msg: str) -> None:
    line = f'{_now()} {msg}'
    print(line)
    try:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        with open(LOG_FILE, 'a', encoding='utf-8') as f:
            f.write(line + '\n')
    except OSError:
        pass


def _git(*args, cwd: Path = None, check: bool = True, timeout: int = 180):
    # cwd resolved at call time (not a def-time default) so tests can repoint REPO.
    cwd = REPO if cwd is None else cwd
    r = subprocess.run(['git', '-C', str(cwd), *args], capture_output=True, text=True,
                       env=GIT_ENV, timeout=timeout, creationflags=CREATE_NO_WINDOW)
    if check and r.returncode != 0:
        raise RuntimeError(f'git {" ".join(args)} failed: {r.stderr.strip()[:400]}')
    return r


def _gh(*args, cwd: Path = None):
    cwd = REPO if cwd is None else cwd
    return subprocess.run(['gh', *args], cwd=str(cwd), capture_output=True, text=True,
                          env=GIT_ENV, timeout=120, creationflags=CREATE_NO_WINDOW)


def load_state() -> dict:
    try:
        return json.loads(STATE_FILE.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {'fingerprints': {}, 'captured': {}, 'pending_push': []}


def save_state(state: dict) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix('.tmp')
    tmp.write_text(json.dumps(state, indent=1, sort_keys=True), encoding='utf-8')
    os.replace(tmp, STATE_FILE)


def acquire_lock() -> bool:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    try:
        if LOCK_FILE.exists() and time.time() - LOCK_FILE.stat().st_mtime < LOCK_STALE_SECONDS:
            return False
        LOCK_FILE.write_text(str(os.getpid()), encoding='utf-8')
        return True
    except OSError:
        return False


def release_lock() -> None:
    try:
        LOCK_FILE.unlink()
    except OSError:
        pass


IGNORE_FILE = Path(__file__).resolve().parent / 'runtime_capture_ignore.txt'


def load_ignore() -> set:
    try:
        return parse_ignore(IGNORE_FILE.read_text(encoding='utf-8'))
    except OSError:
        return set()


def platform_made(cache_root: Path) -> set:
    """Skills the platform's own manifest.json (beside the legacy cache's skills dir) marks
    as made by Anthropic. On 2026-12-14 two skills Anthropic had just added were captured
    because the hand-kept ignore file did not name them yet. Anything unreadable or of an
    unexpected shape contributes nothing: an unmarked skill is captured for review, which
    stays the safe failure."""
    try:
        data = json.loads((Path(cache_root).parent / 'manifest.json').read_text(encoding='utf-8'))
    except (OSError, ValueError, RecursionError):
        return set()
    entries = data.get('skills') if isinstance(data, dict) else None
    makers = {}
    for e in entries if isinstance(entries, list) else []:
        if isinstance(e, dict) and isinstance(e.get('name'), str):
            makers.setdefault(e['name'], []).append(e.get('creatorType'))
    # A name that also has an entry by anyone else is not Anthropic's alone: keep it.
    return {name for name, by in makers.items() if all(m == 'anthropic' for m in by)}


def installed_dirs(cache_root: Path, ignore: set = frozenset(),
                   rpm_root: Path = None) -> dict:
    """{skill: installed dir} across the legacy cache AND the rpm store-plugin root,
    each resolved the same way every other drift reader resolves it (R34-6 follow-up:
    reading only the legacy cache saw none of the ~100 rpm-installed skills). Leaves out
    names in `ignore` and Anthropic's own skills (platform_made), except a name this repo
    holds and an rpm copy, which the manifest does not describe."""
    stock = {s for s in platform_made(cache_root) if not (REPO / s / 'SKILL.md').is_file()}
    return {s: d for s, d in installed_skill_dirs(cache_root, rpm_root).items()
            if (d / 'SKILL.md').is_file() and s not in ignore
            and not (s in stock and d.parent == Path(cache_root))}


def shadowed_store_copies(cache_root: Path, ignore: set = frozenset(),
                          rpm_root: Path = None) -> list:
    """Anthropic skills skipped by installed_dirs() whose name a store plugin also installs.
    The legacy copy wins every lookup, so that plugin's copy is never seen: say so.
    Names in the ignore file are excluded: those were ruled out by hand."""
    rpm = Path(_pending_reimport.RPM_ROOT if rpm_root is None else rpm_root)
    skipped = {s for s in platform_made(cache_root) - set(ignore)
               if (Path(cache_root) / s / 'SKILL.md').is_file()
               and not (REPO / s / 'SKILL.md').is_file()}
    try:
        return sorted({d.name for d in rpm.glob('plugin_*/skills/*')
                       if d.name in skipped and (d / 'SKILL.md').is_file()})
    except OSError:
        return []


def installed_skills(cache_root: Path, ignore: set = frozenset(), rpm_root: Path = None) -> list:
    return sorted(installed_dirs(cache_root, ignore, rpm_root))


def git_ignored(wt: Path, paths: list) -> set:
    """Subset of repo-relative paths the repo's own .gitignore excludes."""
    if not paths:
        return set()
    r = _git('check-ignore', '--', *paths, cwd=wt, check=False)
    return {line.strip() for line in r.stdout.splitlines() if line.strip()}


def _ctime(path: Path) -> str:
    return datetime.fromtimestamp(path.stat().st_ctime, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


SCANNER = Path.home() / '.claude' / 'hooks' / 'git-prepush-confidential-scan.py'


def prepush_stdin(branch: str, sha: str) -> str:
    """git pre-push stdin for a brand-new remote ref, so the scanner bounds its scan to
    origin/main..sha -- exactly the captured commits."""
    return f'refs/heads/{branch} {sha} refs/heads/{branch} {"0" * 40}\n'


def confidential_gate(branch: str, scanner: Path = None) -> tuple:
    """Run ~/.claude's fail-closed confidential-terms pre-push scanner over the capture
    commits before anything leaves the machine. Captured content was written platform-
    side and never passed a human or a Code-surface guard, so this push must clear the
    same gate ~/.claude's own pushes do. Missing scanner = blocked (fail-closed). The
    scanner never echoes a term, so its output is safe to log."""
    scanner = SCANNER if scanner is None else scanner
    if not Path(scanner).is_file():
        return False, f'confidential scanner not found at {scanner} (fail-closed)'
    sha = _git('rev-parse', branch).stdout.strip()
    r = subprocess.run([sys.executable, str(scanner), 'origin', 'capture'], cwd=str(REPO),
                       input=prepush_stdin(branch, sha), capture_output=True, text=True,
                       env=GIT_ENV, timeout=300, creationflags=CREATE_NO_WINDOW)
    detail = ' '.join((r.stdout + ' ' + r.stderr).split())[:400]
    return r.returncode == 0, detail


def denylist_path() -> Path:
    """The machine-local real-identifier denylist (gitignored; format:
    tools/real-identifiers.local.json.example), read from the PRIMARY checkout so a capture
    run from any worktree uses the same file."""
    return _primary_checkout(REPO) / 'tools' / 'real-identifiers.local.json'


def denylist_gate(branch: str, denylist: Path = None, base_ref: str = 'origin/main') -> tuple:
    """Scan every file the capture commits add or change, plus their commit messages, for
    a term in the real-identifier denylist (tenant names, real prices, account numbers),
    before anything reaches the PUBLIC remote (audit 2026-11-23, HIGH: the deal-roster scan
    was the only gate, and this denylist ran on no push path). Uses the same matcher as
    test_example_registers_synthetic (word, glued-slug and Office/PDF text passes).
    FAIL-CLOSED (Gabriel, 2026-11-23): an absent, empty or malformed denylist, a git
    failure, an unreadable blob, or ANY file the matcher cannot fully read as text (media,
    _archive/ binaries, a PDF with embedded files, an Office file carrying embedded objects
    or images) blocks the push; the commits stay on the local branch for human review and
    are retried next run. File NAMES are scanned too. Never returns a term: a path that
    itself carries a term is redacted from every message."""
    from test_example_registers_synthetic import denylist_hits, load_denylist
    path = denylist_path() if denylist is None else Path(denylist)
    try:
        terms = load_denylist(path)
    except (OSError, ValueError) as e:
        return False, f'real-identifier denylist unreadable ({type(e).__name__}) (fail-closed)'
    if not terms:
        return False, f'real-identifier denylist absent or empty at {path} (fail-closed)'

    def shown(rel: str) -> str:
        return '<path redacted: it contains a denylisted term>' if denylist_hits(rel, terms) else rel

    try:
        base = _git_bytes('merge-base', base_ref, branch).decode('utf-8').strip()
        names = _git_bytes('diff', '--name-only', '-z', '--no-renames', '--diff-filter=ACMRT',
                           base, branch).decode('utf-8', 'surrogateescape').split('\0')
        messages = _git_bytes('log', '--format=%B', f'{base}..{branch}').decode('utf-8', 'replace')
    except (RuntimeError, subprocess.SubprocessError, OSError, UnicodeDecodeError) as e:
        return False, f'git failed while listing the capture ({type(e).__name__}) (fail-closed)'
    hits = []
    if denylist_hits(messages, terms):
        hits.append('<commit message> -> indices %s' % denylist_hits(messages, terms))
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        for rel in (n for n in names if n):
            try:
                data = _git_bytes('cat-file', 'blob', f'{branch}:{rel}')
            except (RuntimeError, subprocess.SubprocessError, OSError):
                return False, f'could not read {shown(rel)} from {branch} (fail-closed)'
            try:
                text = _gate_text(root, rel, data)
            except Exception as e:  # noqa: BLE001 -- any reader failure is an uncleared file
                return False, (f'{shown(rel)} cannot be fully read as text ({type(e).__name__}), '
                               f'so it cannot be cleared (fail-closed)')
            idx = denylist_hits(rel + '\n' + text, terms)
            if idx:
                hits.append(f'{shown(rel)} -> indices {idx}')
    if hits:
        return False, 'real-identifier term(s) found: ' + '; '.join(hits)
    return True, 'clean'


def _git_bytes(*args) -> bytes:
    """git output as raw bytes (no locale decoding: a non-ASCII captured filename must not
    break the gate). Raises RuntimeError on a non-zero exit."""
    r = subprocess.run(['git', '-C', str(REPO), *args], capture_output=True, env=GIT_ENV,
                       timeout=180, creationflags=CREATE_NO_WINDOW)
    if r.returncode != 0:
        raise RuntimeError(f'git {args[0]} failed (exit {r.returncode})')
    return r.stdout


_UTF32_BOMS = (b'\xff\xfe\x00\x00', b'\x00\x00\xfe\xff')
_ZIP_TEXT_PARTS = ('.xml', '.rels')


class _Uncleared(Exception):
    """A captured file the denylist gate cannot fully read, so it cannot clear it."""


def _gate_text(root: Path, rel: str, data: bytes) -> str:
    """All scannable text of one captured file. Stricter than the repo test's
    scannable_text, which may SKIP a file (returns None): a skip is fine for a repo lint but
    not for a push gate, so every skip raises _Uncleared here (review 2026-11-23, C2)."""
    from test_example_registers_synthetic import _MEDIA, _OFFICE_ZIP, scannable_text
    suffix = Path(rel).suffix.lower()
    if suffix in _MEDIA:
        raise _Uncleared('media file')
    if data[:4] in _UTF32_BOMS:
        text = data.decode('utf-32')
        if _DATA_URI.search(text):
            raise _Uncleared('inline base64 data: URI (an embedded image cannot be text-scanned)')
        return text
    if suffix in _OFFICE_ZIP:
        import io as _io
        import zipfile
        with zipfile.ZipFile(_io.BytesIO(data)) as z:
            other = [n for n in z.namelist() if not n.endswith('/') and not n.endswith(_ZIP_TEXT_PARTS)]
        if other:
            raise _Uncleared('Office file carries embedded objects or images')
    if suffix == '.pdf':
        import fitz  # PyMuPDF
        with fitz.open(stream=data, filetype='pdf') as doc:
            if doc.embfile_count():
                raise _Uncleared('PDF carries embedded files')
            parts = [str(v) for v in (doc.metadata or {}).values() if v]
            parts.append(doc.get_xml_metadata() or '')
            parts.extend(str(entry[1]) for entry in (doc.get_toc() or []))
            for page in doc:
                # A raster image cannot be text-scanned: a scanned lease or rent roll is exactly
                # an image-only PDF (review round 2, C2).
                # get_images() lists page-resource images only; get_image_info() also sees inline
                # (BI/ID/EI) images and image stamp annotations (review round 3).
                if page.get_images() or page.get_image_info():
                    raise _Uncleared('PDF carries images')
                parts.append(page.get_text())
                parts.append(page.get_label() or '')
                parts.extend(str(link.get('uri') or '') for link in page.get_links())
                for annot in page.annots() or []:
                    parts.extend(str(v) for v in (annot.info or {}).values() if v)
            return '\n'.join(parts)
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    text = scannable_text(target, root)
    if text is None:
        raise _Uncleared('file type the matcher skips')
    if _DATA_URI.search(text):
        raise _Uncleared('inline base64 data: URI (an embedded image cannot be text-scanned)')
    return text


# RFC 2397 allows parameters before ;base64 (data:image/svg+xml;charset=utf-8;base64,...).
_DATA_URI = re.compile(r'data:[^,]*;base64,', re.IGNORECASE)


def branch_is_gone(branch: str) -> bool:
    """True only when two probes agree that neither the local branch nor its
    origin-tracking ref exists; anything else means "unknown" and the entry stays queued.
    Each covers the other's blind spot: `show-ref --verify` exits 1 for a locked or damaged
    ref file as well as a missing one (`for-each-ref` warns on stderr), and `for-each-ref`
    silently lists nothing when the ref DIRECTORY is unreadable (`show-ref` opens the ref
    by path and still finds it)."""
    refs = (f'refs/heads/{branch}', f'refs/remotes/origin/{branch}')
    r = _git('for-each-ref', '--format=%(refname)', *refs, check=False)
    return (r.returncode == 0 and not r.stdout.strip() and not r.stderr.strip()
            and all(_git('show-ref', '--verify', '--quiet', ref, check=False).returncode == 1
                    for ref in refs))


def push_and_pr(entry: dict) -> str:
    """Push entry['branch'] and make sure a PR exists for it. Idempotent, so a branch
    left in state['pending_push'] by a failed run is simply retried. Returns the PR URL.
    Refuses to push unless the confidential-terms scan AND the real-identifier denylist
    scan both pass."""
    branch = entry['branch']
    ok, detail = confidential_gate(branch)
    if not ok:
        raise RuntimeError(f'confidential scan BLOCKED push of {branch} -- commits kept '
                           f'locally; review before pushing. Scanner: {detail}')
    ok, detail = denylist_gate(branch)
    if not ok:
        raise RuntimeError(f'real-identifier denylist BLOCKED push of {branch} -- commits kept '
                           f'locally; review before pushing. {detail}')
    _git('push', '-u', 'origin', branch, timeout=300)
    existing = _gh('pr', 'list', '--head', branch, '--state', 'all', '--json', 'url', '--jq', '.[0].url')
    if existing.returncode == 0 and existing.stdout.strip():
        return existing.stdout.strip()
    rows = [tuple(r) for r in entry['rows']]
    with tempfile.NamedTemporaryFile('w', suffix='.md', delete=False, encoding='utf-8') as f:
        f.write(pr_body(rows, entry['stamp']))
        body = f.name
    try:
        title = (f'capture: runtime-cache-only content for {len(rows)} skill(s) '
                 f'({entry["stamp"]}) -- DO NOT MERGE AS-IS')
        r = _gh('pr', 'create', '--base', 'main', '--head', branch, '--title', title,
                '--body-file', body)
    finally:
        os.unlink(body)
    if r.returncode != 0:
        raise RuntimeError(f'gh pr create failed: {(r.stderr or r.stdout).strip()[:400]}')
    return r.stdout.strip().splitlines()[-1]


def run(full: bool, dry_run: bool, cache_root: Path = CACHE_ROOT, rpm_root: Path = None) -> int:
    unreachable = unreachable_cache_roots(cache_root, rpm_root)
    if unreachable:
        _log(f'ERROR cache root unreachable: {", ".join(str(r) for r in unreachable)}')
        return 1
    state = load_state()
    for k, default in (('fingerprints', {}), ('captured', {}), ('pending_push', [])):
        state.setdefault(k, default)
    rc = 0

    if not dry_run:
        for entry in list(state['pending_push']):
            try:
                if branch_is_gone(entry['branch']):
                    # Reconciled or archived by hand: the push can never succeed, and retrying
                    # it logged an error on every run (2026-12-12). The `captured` record
                    # stays, so the identical file set is not captured again.
                    state['pending_push'].remove(entry)
                    state.setdefault('dropped_push', []).append({**entry, 'dropped_at': _now()})
                    _log(f'DROPPED {entry["branch"]} from the push queue: the branch no longer '
                         f'exists ({", ".join(r[0] for r in entry["rows"])})')
                    continue
                url = push_and_pr(entry)
                state['pending_push'].remove(entry)
                _log(f'retry ok: {entry["branch"]} -> {url}')
            except Exception as e:  # noqa: BLE001 -- any failure is reported, retried next run
                _log(f'ERROR retry {entry["branch"]}: {e}')
                rc = 1
        save_state(state)

    ignore = load_ignore()
    dirs = installed_dirs(cache_root, ignore, rpm_root)
    for s in shadowed_store_copies(cache_root, ignore, rpm_root):
        _log(f"WARNING {s}: Anthropic's copy is skipped, but a store plugin also installs a "
             'skill of this name, which is not captured -- check it by hand')
    skills = sorted(dirs)
    fps = {s: fingerprint(dirs[s]) for s in skills}
    candidates = skills if full else changed_skills(fps, state['fingerprints'])

    # Pre-filter against this checkout: cheap, and sound -- content that is in local
    # history is in git, so only a local CACHE-AHEAD/REPO-MISSING can be a capture.
    pre = [s for s in candidates
           if files_to_capture(classify_skill(s, REPO, cache_root, rpm_root)[1])]
    if not pre:
        if not dry_run:
            state['fingerprints'].update(fps)
            save_state(state)
        _log(f'scan: {len(skills)} installed, {len(candidates)} checked, nothing to capture'
             + (' (dry-run)' if dry_run else ''))
        return rc

    _git('fetch', '--quiet', 'origin', 'main', check=False)
    stamp = _now('%Y%m%dT%H%M%SZ')
    branch = BRANCH_PREFIX + stamp
    wt = WORKTREE_PARENT / f'_runtime-capture-{stamp}'
    WORKTREE_PARENT.mkdir(parents=True, exist_ok=True)
    _git('worktree', 'add', '--detach', str(wt), 'origin/main', timeout=300)
    no_hooks = Path(tempfile.mkdtemp(prefix='ora-nohooks-'))
    rows, made_branch = [], False
    try:
        for s in pre:
            per = classify_skill(s, wt, cache_root, rpm_root)[1]
            # classify_skill resolves the install afresh; if a reimport moved it to a new
            # plugin dir since enumeration, the bytes below would come from a different
            # copy than the one classified (2026-11-23 refute, C3). Retry next run.
            if installed_skill_dir(s, cache_root, rpm_root) != dirs[s]:
                _log(f'{s}: install moved mid-run ({dirs[s]} -> '
                     f'{installed_skill_dir(s, cache_root, rpm_root)}) -- skipped, next run '
                     'retries')
                continue
            rels = files_to_capture(per)
            ignored = git_ignored(wt, [f'{s}/{rel}' for rel in rels])
            rels = [rel for rel in rels if f'{s}/{rel}' not in ignored]
            if not rels:
                _log(f'{s}: nothing never-committed left after origin/main + .gitignore '
                     '-- not captured')
                continue
            key = {rel: _hash_file(dirs[s] / rel) for rel in rels}
            if already_captured(state, s, key):
                _log(f'{s}: identical content already captured -- skipped')
                continue
            ctime = _ctime(dirs[s])
            if dry_run:
                rows.append([s, rels, ctime])
                continue
            if not made_branch:
                _git('switch', '-c', branch, cwd=wt)
                made_branch = True
            for rel in rels:
                dest = wt / s / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(_read_bytes_long(dirs[s] / rel))
            paths = [f'{s}/{rel}' for rel in rels]
            _git('add', '--', *paths, cwd=wt)
            with tempfile.NamedTemporaryFile('w', suffix='.txt', delete=False,
                                             encoding='utf-8') as f:
                f.write(commit_message(s, rels, dict(per), ctime))
                msg = f.name
            try:
                _git('-c', f'core.hooksPath={no_hooks.as_posix()}', 'commit', '-F', msg,
                     '--', *paths, cwd=wt)
            finally:
                os.unlink(msg)
            record_capture(state, s, key, branch, _now())
            rows.append([s, rels, ctime])
            _log(f'{s}: captured {", ".join(rels)}')
    except Exception:
        # Commits already made live on the local branch; queue them for push so a
        # failure part-way through never strands captured content untracked.
        if made_branch and rows and not dry_run:
            state['pending_push'].append({'branch': branch, 'rows': rows, 'stamp': stamp})
            save_state(state)
        raise
    finally:
        _git('worktree', 'remove', '--force', str(wt), check=False)
        shutil.rmtree(no_hooks, ignore_errors=True)

    if dry_run:
        for s, rels, ctime in rows:
            _log(f'(dry-run) would capture {s}: {", ".join(rels)} [cache dir {ctime}]')
        _log(f'(dry-run) {len(rows)} skill(s) would be captured; nothing written')
        return rc

    state['fingerprints'].update(fps)
    if rows:
        entry = {'branch': branch, 'rows': rows, 'stamp': stamp}
        state['pending_push'].append(entry)
        save_state(state)          # persisted before the push, so a crash is retried
        try:
            url = push_and_pr(entry)
            state['pending_push'].remove(entry)
            _log(f'captured {len(rows)} skill(s) -> {url}')
        except Exception as e:  # noqa: BLE001
            _log(f'ERROR push/PR for {branch} (commits kept locally, retried next run): {e}')
            rc = 1
    save_state(state)
    return rc


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--full', action='store_true', help='check every installed skill')
    ap.add_argument('--dry-run', action='store_true', help='report only; write nothing')
    a = ap.parse_args(argv)
    if not acquire_lock():
        _log('another capture run holds the lock -- exiting')
        return 0
    try:
        try:
            rc = run(a.full, a.dry_run)
        except Exception as e:  # noqa: BLE001 -- unattended: log, surface via exit code
            _log(f'ERROR {type(e).__name__}: {e}')
            rc = 1
        if not a.dry_run:
            rc = maybe_sweep() or rc
        return rc
    finally:
        release_lock()


SWEEP_INTERVAL_SECONDS = 24 * 3600


def _touch_lock() -> None:
    """Refresh the lock mtime so a long sweep is never mistaken for a stale lock."""
    try:
        os.utime(LOCK_FILE)
    except OSError:
        pass


def sweep_due(last: str | None, now: datetime, interval: int = SWEEP_INTERVAL_SECONDS) -> bool:
    """True when no sweep has run, the stamp is unreadable, or `interval` has passed."""
    try:
        then = datetime.strptime(last, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return True
    return (now - then).total_seconds() >= interval


def maybe_sweep() -> int:
    """Close capture PRs whose content has landed (tools/sweep_capture_prs.py), at most once
    a day. The attempt is stamped before it runs, so a gh outage is retried tomorrow rather
    than every 10 minutes; a failure still returns 1 so Task Scheduler surfaces it."""
    state = load_state()
    if not sweep_due(state.get('last_sweep'), datetime.now(timezone.utc)):
        return 0
    state['last_sweep'] = _now()
    save_state(state)
    try:
        from sweep_capture_prs import sweep
        return sweep(REPO, log=_log, heartbeat=_touch_lock)
    except Exception as e:  # noqa: BLE001
        _log(f'ERROR capture sweep {type(e).__name__}: {e}')
        return 1


if __name__ == '__main__':
    sys.exit(main())
