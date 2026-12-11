#!/usr/bin/env python3
"""Write one folder an independent reviewer can read without git: diff + head + base files.

    python tools/review_bundle.py --head <rev> [--base <rev>] --out <dir> [--repo <checkout>]

--base defaults to the merge-base of --head and origin/main. --out must not exist yet (a
stale bundle is never mixed with a new one). Writes:
    diff.patch      git diff --binary <base> <head>, LF as stored in git
    head/<path>     every added/modified/renamed file as committed at <head>
    base/<path>     every modified/deleted/renamed file as committed at <base>
    manifest.json   base and head SHAs, per-file status and sha256 of each copy written
    README.txt      what the folder is, and the commands that rebuild it

WHY (2026-12-11): every review dispatch this week hand-assembled the same three things
(diff, changed files, base versions) from a live worktree -- CRLF working-tree bytes, not the
committed ones, and nothing recording which SHA the reviewer actually saw. review_copy.py
moves a whole commit with history to a review box; this is the light, file-only version.
Read-only on the repo: it only runs git read commands (diff, show, rev-parse, merge-base).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath


def _git(repo: Path, *args: str, binary: bool = False):
    r = subprocess.run(['git', '-C', str(repo), *args], capture_output=True, text=not binary)
    if r.returncode != 0:
        err = r.stderr if not binary else r.stderr.decode('utf-8', 'replace')
        raise RuntimeError(f"git {' '.join(args)} failed: {err.strip()}")
    return r.stdout


def _commit(repo: Path, rev: str) -> str:
    return _git(repo, 'rev-parse', '--verify', f'{rev}^{{commit}}').strip()


def _safe(rel: str) -> PurePosixPath:
    """A git path safe to write under a bundle root on Windows too: no backslash (Windows
    treats it as a separator, so `x\\..\\..` escaped the root -- review of 31b7d9e), no drive
    or stream colon, no absolute path, no `..`."""
    p = PurePosixPath(rel)
    parts = rel.split('/')
    # Windows also strips a trailing dot or space ('a.txt.' is 'a.txt', '.. ' made literal
    # undeletable dirs) and maps device names (NUL, CON, COM1...) to devices (review of 01604b3).
    if (not rel or '\\' in rel or ':' in rel or p.is_absolute() or '..' in p.parts
            or any(part in ('', '.') or part[-1] in '. ' for part in parts)
            or any(part.split('.')[0].upper() in _DEVICES for part in parts)):
        raise RuntimeError(f'refusing an unsafe path from git: {rel!r}')
    return p


_DEVICES = {'CON', 'PRN', 'AUX', 'NUL', *(f'COM{i}' for i in range(1, 10)),
            *(f'LPT{i}' for i in range(1, 10))}


def _changes(repo: Path, base: str, head: str) -> list[dict]:
    """[{status, path, old_path}] from git diff --name-status -z -M (renames kept as one row)."""
    # bytes, decoded as UTF-8: git emits UTF-8 names, the locale codec (cp1252) does not
    raw = _git(repo, 'diff', '--name-status', '-z', '-M', base, head, binary=True)
    parts = raw.decode('utf-8', 'surrogateescape').split('\0')
    out, i = [], 0
    while i < len(parts) and parts[i]:
        st = parts[i]
        if st[0] in 'RC':
            out.append({'status': st[0], 'old_path': parts[i + 1], 'path': parts[i + 2]})
            i += 3
        else:
            out.append({'status': st[0], 'old_path': None, 'path': parts[i + 1]})
            i += 2
    return out


def _write_blob(repo: Path, rev: str, rel: str, root: Path) -> str:
    data = _git(repo, 'show', f'{rev}:{rel}', binary=True)
    dest = root.joinpath(*_safe(rel).parts)
    if not dest.resolve().is_relative_to(root.resolve()):
        raise RuntimeError(f'refusing a path outside the bundle: {rel!r}')
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        # exclusive create: on a case-insensitive disk 'a.txt' must never overwrite 'A.txt'
        # and leave the manifest describing bytes that are not there (review of 01604b3)
        with open(dest, 'xb') as fh:
            fh.write(data)
    except FileExistsError:
        raise RuntimeError(f'{rel!r} collides with a file already in the bundle (case-insensitive '
                           f'disk?) -- review this commit from diff.patch or on a case-sensitive '
                           f'filesystem') from None
    return hashlib.sha256(data).hexdigest()


def build(repo: Path, head: str, base: str | None, out: Path) -> dict:
    head_sha = _commit(repo, head)
    if base is None:
        base_sha = _git(repo, 'merge-base', head_sha, 'refs/remotes/origin/main').strip()
    else:
        base_sha = _commit(repo, base)
    if out.exists():
        raise RuntimeError(f'{out} already exists -- pick a new folder')
    final, out = out, out.with_name(out.name + '.partial')
    if out.exists():
        raise RuntimeError(f'{out} exists (an earlier failed run?) -- remove it first')
    try:
        out.mkdir(parents=True)   # inside the try: a bad --out is a clean message too
        manifest = _fill(repo, base_sha, head_sha, out)
        os.replace(out, final)
    except BaseException as exc:
        shutil.rmtree(out, ignore_errors=True)   # never leave a half bundle behind
        if isinstance(exc, OSError):
            raise RuntimeError(f'{type(exc).__name__}: {exc}') from exc
        raise
    return manifest


def _fill(repo: Path, base_sha: str, head_sha: str, out: Path) -> dict:
    (out / 'diff.patch').write_bytes(_git(repo, 'diff', '--binary', base_sha, head_sha,
                                          binary=True))
    files = []
    for ch in _changes(repo, base_sha, head_sha):
        row = dict(ch)
        if ch['status'] != 'D':
            row['head_sha256'] = _write_blob(repo, head_sha, ch['path'], out / 'head')
        old = ch['old_path'] or ch['path']
        if ch['status'] in 'MDRCT':
            row['base_sha256'] = _write_blob(repo, base_sha, old, out / 'base')
        files.append(row)
    manifest = {
        'created_utc': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        'repo': str(repo.resolve()),
        'base': base_sha,
        'head': head_sha,
        'files': files,
    }
    (out / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    (out / 'README.txt').write_text(
        f'Review bundle: {base_sha[:12]}..{head_sha[:12]} ({len(files)} file(s)).\n'
        f'diff.patch is the full diff; head/ holds each changed file at {head_sha[:12]};\n'
        f'base/ holds each modified, deleted or renamed file at {base_sha[:12]}.\n'
        f'Bytes are as committed (LF as stored), not a working tree. Cite file:line against\n'
        f'head/ and the head SHA above. Rebuild: python tools/review_bundle.py --head '
        f'{head_sha} --base {base_sha} --out <new dir>\n', encoding='utf-8')
    return manifest


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--head', required=True, help='commit to review (sha or ref)')
    ap.add_argument('--base', help='base commit (default: merge-base with origin/main)')
    ap.add_argument('--out', required=True, help='new folder to write')
    ap.add_argument('--repo', default='.', help='checkout to read (default: cwd)')
    a = ap.parse_args(argv)
    try:
        m = build(Path(a.repo), a.head, a.base, Path(a.out))
    except RuntimeError as exc:
        print(f'review_bundle: {exc}', file=sys.stderr)
        return 1
    print(f'review_bundle: {m["base"][:12]}..{m["head"][:12]}, {len(m["files"])} file(s) '
          f'-> {Path(a.out).resolve()}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
