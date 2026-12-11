#!/usr/bin/env python3
"""release_check.py — one gate before any ORA model or IC memo leaves the workspace.

Runs, in order, and stops at the first failure:
  1. recalc            (xlsx skill scripts/recalc.py; its stdout JSON must say status success and total_errors 0)
  2. engine tie-out    (uw_tieout.py model.xlsx expected.json; exit 0 required)
  3. format lint       (xlsx_format_lint.py; exit 0 required)
  4. memo page check   (docx_page_check.py; only when --memo is given; exit 0 required). --memo-format picks the
                       memo checks: v3 (the default; Gabriel 12/07/2026) passes --v3-required; v2 (a memo already
                       released in format v2) passes --expect-p1 RECOMMENDATION, --expect-p1 "DECISIONS NEEDED",
                       --expect-p2-first "Deal at a glance" and --v2-required; plain passes none of them. In any
                       format, --expect-p1 replaces the v2 page-1 pair and --expect-p2-first "" turns the page-2
                       check off (v4.72).
Only when every step passes is the draft promoted to its release name (--promote-model / --promote-memo),
so a file with the final deal name always carries a passing tie-out, lint and page check. A memo is never
promoted without --memo, and a release name may not equal its draft.
v4.72: every step runs on a private snapshot of each draft and the snapshot is what gets released (a draft
rewritten mid-run never reaches the release name); a release never overwrites an existing file (archive the
current version first: SKILL.md Same-day revisions); the report defaults to <model stem>_release_check.md
beside the model, so two deals never share one report.
v4.72 (merge-gate rounds 2, 5 and 6): each file is written in full under a hidden temporary name beside its
release name, then given that name by one atomic, never-overwriting rename per file, so a reader never opens a
partial file under a release name. If anything fails, or the run is interrupted, it takes back the files it
published (only those: a file another session put there is left alone) and releases nothing. A hard kill or
power loss between the two renames can still leave the model without its memo. An interrupt after both files have
their names keeps the complete, checked pair; the report can then be empty. The two release names must
differ from each other, the report and both drafts. A report is never overwritten (an existing report name gets
a timestamped sibling), so a BLOCKED re-run never replaces the passing report of the release it found.

Usage:
  python release_check.py --model draft.xlsx --expected expected.json --recalc /path/to/recalc.py \
      [--promote-model ORA_Model_<Property>_<MMDDYYYY>.xlsx] \
      [--memo draft.docx --promote-memo IC-Memo_<Property>_<MMDDYYYY>.docx] \
      [--report <model stem>_release_check.md]
Exit 0 = released (or, without a --promote-* name, every check passed and nothing was released); 1 = blocked (report names the failing step); 2 = usage error.
"""
import argparse, filecmp, json, os, shutil, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
MEMO_P1 = ['RECOMMENDATION', 'DECISIONS NEEDED']           # format v2 only (--memo-format v2)
MEMO_P2_FIRST = 'Deal at a glance'


def run(cmd):
    env = dict(os.environ, PYTHONIOENCODING='utf-8')
    p = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace', env=env)
    return p.returncode, (p.stdout or '').strip(), (p.stderr or '').strip()


def recalc_ok(stdout):
    """the recalc JSON object on stdout (stderr warnings never break the parse): success and 0 errors."""
    s, e = stdout.find('{'), stdout.rfind('}')
    if s < 0 or e < s:
        return False
    try:
        j = json.loads(stdout[s:e + 1])
    except ValueError:
        return False
    return j.get('status') == 'success' and j.get('total_errors') == 0


def _same(a, b):
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--model', required=True); ap.add_argument('--expected', required=True); ap.add_argument('--recalc', required=True)
    ap.add_argument('--tieout', default=os.path.join(HERE, 'uw_tieout.py')); ap.add_argument('--promote-model')
    ap.add_argument('--memo'); ap.add_argument('--expect-p1', action='append', default=None); ap.add_argument('--max-pages', type=int)
    ap.add_argument('--expect-p2-first'); ap.add_argument('--page-check', default=os.path.join(HERE, 'docx_page_check.py'))
    ap.add_argument('--promote-memo'); ap.add_argument('--report', default=None)
    ap.add_argument('--memo-format', choices=('v3', 'v2', 'plain'), default='v3',
                    help='memo checks: v3 (default, Gabriel 12/07/2026), v2 (a memo already released in format v2), plain')
    a = ap.parse_args()
    if hasattr(sys.stdout, 'reconfigure'): sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    if a.promote_memo and not a.memo:
        ap.error('--promote-memo needs --memo (a memo is never released unchecked)')
    if a.promote_model and _same(a.promote_model, a.model):
        ap.error('--promote-model must differ from --model (release a draft to a new name)')
    if a.memo and a.promote_memo and _same(a.promote_memo, a.memo):
        ap.error('--promote-memo must differ from --memo (release a draft to a new name)')
    if a.promote_model and a.promote_memo and _same(a.promote_model, a.promote_memo):
        ap.error('--promote-model and --promote-memo must be different release names')
    if a.promote_model and a.memo and _same(a.promote_model, a.memo):
        ap.error('--promote-model must differ from --memo')
    if a.promote_memo and _same(a.promote_memo, a.model):
        ap.error('--promote-memo must differ from --model')
    for flag, path in (('--model', a.model), ('--memo', a.memo), ('--expected', a.expected), ('--recalc', a.recalc)):
        if path and not os.path.isfile(path):
            ap.error(f'{flag} {path}: no such file')
    if a.report is not None and not os.path.isdir(os.path.dirname(os.path.abspath(a.report))):
        ap.error(f'--report {a.report}: its folder does not exist')
    if a.report is not None and os.path.isdir(a.report):
        ap.error(f'--report {a.report} is a folder; give a file name')
    if a.report is None:
        a.report = os.path.join(os.path.dirname(os.path.abspath(a.model)),
                                os.path.splitext(os.path.basename(a.model))[0] + '_release_check.md')
    if any(p and _same(a.report, p) for p in (a.promote_model, a.promote_memo)):
        ap.error('--report must differ from the release names')
    try:
        a.report = _reserve_report(a.report)
    except OSError as e:
        ap.error(f'cannot create the report {a.report}: {e}')
    lines = [f'# Release check — {os.path.basename(a.model)}' + (f' + {os.path.basename(a.memo)}' if a.memo else '')]
    for dest in (a.promote_model, a.promote_memo if a.memo else None):
        if dest and os.path.exists(dest):
            lines.insert(1, '**BLOCKED**')
            lines.append(f'Release name already exists: {dest}. A release never overwrites: archive the current version first '
                         '(SKILL.md Same-day revisions, `release_version.py`), then re-run.')
            _finish(a.report, lines, False)
    # v4.72: every step runs on a private snapshot, and the snapshot is what gets released, so a draft rewritten
    # mid-run (another session, a rebuild) can never reach the release name unchecked.
    snap_dir = tempfile.mkdtemp(prefix='release_check_')
    try:
        model = os.path.join(snap_dir, os.path.basename(a.model))
        memo = os.path.join(snap_dir, 'memo_' + os.path.basename(a.memo)) if a.memo else None
        ok = _snapshot([(a.model, model), (a.memo, memo)], lines)
        if ok:
            ok = _steps(a, model, memo, lines)
        if ok:
            ok = _release([(model, a.promote_model, 'model'), (memo, a.promote_memo if memo else None, 'memo')], lines)
    finally:
        _remove_snapshot(snap_dir, lines)
    named = a.promote_model or a.promote_memo
    lines.insert(1, '**BLOCKED**' if not ok else '**RELEASED**' if named else '**PASSED, nothing released** (no --promote-model or --promote-memo given)')
    _finish(a.report, lines, ok)


def _remove_snapshot(snap_dir, lines):
    """remove the private copies, read-only ones too. Ctrl+C during the removal restarts it once, then stops the run."""
    def remove():
        if not os.path.isdir(snap_dir): return
        for name in os.listdir(snap_dir): _discard(os.path.join(snap_dir, name), lines)
        shutil.rmtree(snap_dir, ignore_errors=True)
    try:
        remove()
    except KeyboardInterrupt:
        remove()
        raise


def _snapshot(pairs, lines):
    """copy each draft to its snapshot, then confirm every draft still equals its snapshot: a draft rewritten while the
    two are being copied is caught. Nothing here or in the steps compares the memo's figures with the model, so a memo
    built from an older model passes here; memo_tieout.py and the underwriting-checker cover that (SKILL.md)."""
    pairs = [(d, s) for d, s in pairs if d]
    try:
        for draft, snap in pairs:
            shutil.copy2(draft, snap)
        for draft, snap in pairs:
            if not filecmp.cmp(draft, snap, shallow=False):
                lines.append(f'{draft} changed while it was being copied for the check. Re-run when no one is writing it.')
                return False
    except OSError as e:
        lines.append(f'Cannot snapshot the drafts: {e}.')
        return False
    return True


def _reserve_report(path):
    """claim a report name that no earlier run wrote: never overwrite a report (a BLOCKED re-run would otherwise
    replace the passing report of the release it found). An existing name gets a timestamped sibling."""
    stem, ext = os.path.splitext(path)
    cand, n = path, 0
    while True:
        try:
            with open(cand, 'x', encoding='utf-8'):
                return cand
        except FileExistsError:
            n += 1
            cand = f"{stem}_{time.strftime('%Y%m%dT%H%M%S')}" + (f'_{n}' if n > 1 else '') + ext


def _finish(report, lines, ok):
    """write the report, print it, exit. A report that cannot be written (open in another program) goes to a sibling
    name, and never hides the result: the exit code says what happened to the release."""
    text = '\n'.join(lines) + '\n'
    for target in (lambda: report, lambda: _reserve_report(report)):
        try:
            with open(target(), 'w', encoding='utf-8') as fh:
                fh.write(text)
            break
        except OSError as e:
            err = e
    else:
        text += f'The report could not be written ({err}); keep this output instead.\n'
    print(text, end='')
    sys.exit(0 if ok else 1)


def _publish(tmp, dest):
    """give a finished temporary file its release name, atomically and never over an existing file."""
    if os.name == 'nt':
        os.rename(tmp, dest)                                  # Windows: atomic, raises FileExistsError if dest exists
    else:
        os.link(tmp, dest); os.remove(tmp)                    # POSIX rename would overwrite; link refuses


def _identity(path):
    """what tells one file from another that later takes its name: volume, file id, size and write time."""
    st = os.stat(path)
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns


def _discard(path, lines, mine=None):
    """remove a file this run created. With `mine` (its _identity) only if it is still that file."""
    try:
        if mine is not None and _identity(path) != mine:
            return                                            # another session's file under the same name
        os.chmod(path, 0o600)                                 # a read-only draft makes a read-only copy
        os.remove(path)
    except FileNotFoundError:
        pass
    except OSError as e:
        lines.append(f'Could not remove {path}, created by this run: {e}. Remove it by hand.')


def _release(pairs, lines):
    """all-or-nothing release of (snapshot, release name, what) pairs. Each snapshot is first written in full to a
    hidden temporary file beside its release name; then each is given its name by an atomic rename that never
    overwrites. On any failure or interrupt every file this run published is taken back, recognized by identity
    (recorded before the rename, so an interrupt at any point is covered), never by name alone."""
    pairs = [(src, dest, what) for src, dest, what in pairs if src and dest]
    staged, mine, ok = [], [], False
    try:
        for src, dest, what in pairs:
            tmp = os.path.join(os.path.dirname(os.path.abspath(dest)),
                               f'.{os.path.basename(dest)}.partial-{os.getpid()}-{len(staged)}')
            staged.append((tmp, dest, what))                  # before the file exists: an interrupt during open is covered
            try:
                with open(src, 'rb') as fin, open(tmp, 'xb') as fh:
                    shutil.copyfileobj(fin, fh)
                shutil.copystat(src, tmp)
            except FileExistsError as e:
                staged.pop()                                  # not created by this run: leave it
                lines.append(f'Cannot create release name {dest}: {e}. Nothing released.')
                return False
            except OSError as e:
                lines.append(f'Writing {dest} failed: {e}. Nothing released.')
                return False
        for tmp, dest, what in staged:
            try:
                mine.append((dest, _identity(tmp)))
                _publish(tmp, dest)
            except FileExistsError:
                lines.append(f'Release name already exists: {dest} (created during this run). Nothing released.')
                return False
            except OSError as e:
                lines.append(f'Cannot create release name {dest}: {e}. Nothing released.')
                return False
        ok = True
    finally:                                                  # also on KeyboardInterrupt and other crashes
        if not ok:
            for dest, ident in mine: _discard(dest, lines, ident)
        for tmp, _, _ in staged: _discard(tmp, lines)
    for _, dest, what in staged:
        lines.append(f'Released {what} → {dest}')
    return True


def _steps(a, model, memo, lines):
    ok = True
    rc, out, err = run([sys.executable, a.recalc, model, '200'])
    good = rc == 0 and recalc_ok(out)
    lines.append(f"1. recalc: {'PASS' if good else 'FAIL'}" + ('' if good else f'\n```\n{(out + chr(10) + err)[:1500]}\n```')); ok &= good

    if ok:
        try:
            detail = _reserve_report(os.path.splitext(a.report)[0] + '_tieout.md')      # gate.md and gate.txt get one each
        except OSError as e:
            lines.append(f'2. engine tie-out: FAIL, cannot create its detail file: {e}')
            return False
        rc, out, err = run([sys.executable, a.tieout, model, a.expected, '--out', detail])
        ol = out.splitlines() or ['(no output)']
        lines.append(f"2. engine tie-out: {'PASS' if rc == 0 else 'FAIL'} — " + ol[2 if len(ol) > 2 else 0]
                     + ('' if rc == 0 else f'\n```\n{(out + chr(10) + err)[:1500]}\n```')); ok &= rc == 0
    if ok:
        rc, out, err = run([sys.executable, os.path.join(HERE, 'xlsx_format_lint.py'), model])
        lines.append(f"3. format lint: {'PASS' if rc == 0 else 'FAIL'}" + ('' if rc == 0 else f'\n```\n{(out + chr(10) + err)[:3000]}\n```')); ok &= rc == 0
    if ok and memo:
        v2 = a.memo_format == 'v2'
        p1 = (MEMO_P1 if v2 else []) if a.expect_p1 is None else a.expect_p1
        p2 = (MEMO_P2_FIRST if v2 else None) if a.expect_p2_first is None else a.expect_p2_first
        cmd = [sys.executable, a.page_check, memo] + sum((['--expect-p1', x] for x in p1), [])
        if p2: cmd += ['--expect-p2-first', p2]
        if a.max_pages: cmd += ['--max-pages', str(a.max_pages)]
        cmd += {'v3': ['--v3-required'], 'v2': ['--v2-required'], 'plain': []}[a.memo_format]
        rc, out, err = run(cmd)
        lines.append(f"4. memo page check: {'PASS' if rc == 0 else 'FAIL'}" + ('' if rc == 0 else f'\n```\n{(out + chr(10) + err)[:1500]}\n```')); ok &= rc == 0
    return ok


if __name__ == '__main__':
    main()
