#!/usr/bin/env python3
"""package_skills.py - build Cowork-importable .skill packages from ora-skills.

WHY THIS EXISTS (2026-06-11): PowerShell 5.1 Compress-Archive writes zip entry
paths with BACKSLASHES, which violates the zip spec (APPNOTE 4.4.17.1) and makes
the Claude desktop skill importer reject the file with "Zip file contains path
with invalid characters". Python's zipfile always normalizes to forward slashes.
RULE: never package skills with Compress-Archive; always use this script.

Usage: python tools/package_skills.py <outdir> [skill ...]
       (no skill args = all top-level skill dirs containing SKILL.md; after every
       named skill packages successfully, writes a completion sentinel/manifest
       `<outdir>/_STAGED.ok` — JSON: staged_at, outdir, packages (one {skill, file,
       bytes} entry per package, ACCUMULATED across every batch ever written into
       this outdir — fixed 2026-08-15, see write_staging_manifest() docstring), and
       last_batch (just this call's skill names). Added 2026-08-15 so a downstream
       consumer can tell "not staged yet" from "staged, zero packages" from "staged
       at a different path than expected" without walking the tree by hand.)
       Refuses to bundle a SHARED_ROOT_DEPS file (e.g. target-markets.json) whose
       working-tree copy differs from HEAD or is not committed: a dirty primary checkout
       otherwise ships another session's unreviewed edit inside the .skill (2026-10-17).
       Pass --allow-dirty-shared to override deliberately.
       Refuses, before packaging anything, a skill whose reimport another session has
       claimed (`reimport-<skill>`, taken by reimport_correlate.py precheck): that session
       is already packaging or installing it, and a second package is a duplicate
       (2026-11-30: annual-cycle packaged twice, identical copies). Use its package; if it
       stopped, pass --despite-claim. Fail-open when claim_work.py is unavailable (CI).
       python tools/package_skills.py --check-staged
       (validates frontmatter for every skill dir with staged changes; used by
       tools/hooks/pre-commit — exit 0 clean, exit 1 blocked)
"""
import json
import re
import subprocess
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import reimport_claims as _claims  # noqa: E402
SKIP = {'_archive', 'tools', '.git'}
MAX_DESC = 1024  # platform limit: importer rejects 'description' > 1024 chars (hit 2026-06-11)
# Skill-version/changelog history in a description: a 'vX.Y (' changelog lead, a
# trailing bare 'vX.Y', an ISO date, or a pointer to the skill's own changelog
# ('see Changelog', 'changelog in body'). NOT flagged: a versioned artifact named
# mid-trigger and followed by a word ('Style Guide v1.0 fonts', 'schema rev 1.1'),
# or 'changelog' as user vocabulary ('generating a changelog for a release').
# Known false positive: a literal ISO date in a trigger -- write '[date]' instead.
DESC_HISTORY_RE = re.compile(
    r'\bv\d+\.\d+(?:\.\d+)?\s*\(|\bv\d+\.\d+(?:\.\d+)?[\s.)]*$|\b20\d\d-\d\d-\d\d\b'
    r'|see\s+(?:the\s+)?changelog|changelog\s+(?:in|at)\s+(?:the\s+)?body',
    re.I)

# Skills deliberately unpublished from the Cowork/claude.ai skill store (Gabriel's
# own ruling 2026-08-09) that must NEVER resurface as a pending_reimport candidate
# just because their repo copy gets an ordinary edit. OI-157: a 2026-08-12 docs-only
# commit to capex-budgeting (already unpublished 3 days earlier) made it look like
# routine reimport drift to pending_reimport.candidates(), got it packaged and
# staged, and Gabriel accidentally re-registered it in an unrelated 2026-08-13
# Save-skill batch click. A skill leaves this set only on Gabriel's explicit
# re-publish decision -- do not add/remove entries speculatively.
# vendor-management removed 2026-09-11: Gabriel's explicit re-publish decision,
# given in-turn during ORA Setup Audit Revision 25 remediation, made after being
# shown that it was NOT-INSTALLED/DELIBERATELY_UNPUBLISHED and that today's
# commit 735a376 (vendor-contract-qc merged in as a QC mode) would otherwise be
# suppressed from pending_reimport candidates by this same set.
# annual-cycle removed 2026-11-30: Gabriel's explicit re-publish decision, given
# in-turn after being shown that the platform already held it INSTALLED, IN-SYNC at
# v1.3 (skill_drift_report --publish-status, checked_at 2026-11-30T17:35:37Z), that
# ora-annual-budget-kickoff and ora-year-end-review run it, and that its bundled
# target-markets.json was REPO-AHEAD (the cache copy was stale) while this set hid it.
# capex-budgeting, cash-position-monitor and deal-retirement removed 2026-12-19:
# Gabriel's explicit decision to keep them published, given in-turn after being shown
# that all three were INSTALLED and IN-SYNC while this set still listed them, so
# candidates() would have hidden their next drift.
DELIBERATELY_UNPUBLISHED: frozenset[str] = frozenset({
    'investor-relations',
})

# Skills that exist only on the Claude Code surface (git / gh / worktree work, subagent
# orchestration, local ~/.claude files). They are installed under ~/.claude/skills and are
# NOT meant for the Cowork runtime cache, so "no cache dir" is expected for them, not a gap.
# Two consumers, both conditional on there being NO Cowork cache dir for the skill:
#   * repo_first_check labels it CODE-ONLY instead of NOT-INSTALLED;
#   * pending_reimport does not record a ledger line for it at commit time (a Save-skill
#     click could never satisfy it), and `clear` needs no install log for it (nothing was
#     installed, so there is no install to log).
# If a listed skill ever does get a cache dir, every one of those rules switches off and it
# is classified, recorded and guarded like any other skill. This is deliberately NOT
# DELIBERATELY_UNPUBLISHED: that set means "retired by Gabriel's ruling" and also hides the
# skill from reimport candidates. Adding a name here is a decision, not a tidy-up: do not add
# entries speculatively.
# 17 engineering skills added 2026-12-19: Gabriel turned off their store copies on
# 2026-12-18 (Automation Audit R41, they were listed twice in Code) and Code keeps the
# local copies. Until then each commit to one recorded a reimport no click should satisfy.
CODE_ONLY_SKILLS: frozenset[str] = frozenset({
    'acquisition-underwriting-eval-harness',
    'adversarial-merge-gate',
    'branch-catchup',
    'deploy-site',
    'dirty-tree-triage',
    'evidence-dossier-drafting',
    'external-artifact-intake',
    'fleet-advisory-remediation',
    'git-history-purge',
    'graph-app-registration',
    'isolated-commit',
    'merge-ready',
    'ora-ci-status',
    'ora-setup-audit',
    'orphaned-task-forensics',
    'package-and-stage-skill',
    'repo-architecture',
    'repo-architecture-review',
    'security-and-hardening',
    'website-perfection',
    'xlsx-warehouse-importer',
})


def _scan_named_counts(text: str) -> tuple[list[str], list[str]]:
    """Core 'N-Point'/'N-item' header-vs-actual-count scan, shared by check_named_counts
    (CLI, prints OK lines + raises) and validate_skill_frontmatter (returns errors only)
    so the counting logic itself can never drift between the two callers.

    Only fires on Markdown headers (lines starting with #) that contain the
    pattern — inline prose references are ignored. Catches name-vs-count drift
    like the 43-vs-42 discrepancy found 2026-06-11.

    Returns (oks, errors): oks are "N-Suffix (N items) OK" strings for headers whose
    claimed count matches; errors are "line N: ..." mismatch descriptions.
    """
    HEADER_PAT = re.compile(r'^(#{1,6})\s+.*?\b(\d+)-((?:[Pp]oint|[Ii]tem))\b', re.M)
    CHECKBOX = re.compile(r'^\s*-\s+(?:\\\[|\[)')   # - \[ \] or - [ ] (escaped or plain)
    NUMBERED = re.compile(r'^\s{0,3}\d+\.\s+\S')
    TABLE_ITEM = re.compile(r'^\s*\|\s*\d+\s*\|')   # numbered table row: | 1 | ... |
    HRULE = re.compile(r'^-{3,}\s*$')
    lines = text.splitlines()
    oks: list[str] = []
    errors: list[str] = []
    for m in HEADER_PAT.finditer(text):
        level, claimed, suffix = len(m.group(1)), int(m.group(2)), m.group(3)
        start = text[:m.start()].count('\n')
        stop_hdr = re.compile(r'^#{1,' + str(level) + r'}\s')
        count = 0
        for ln in lines[start + 1:]:
            if stop_hdr.match(ln) or HRULE.match(ln):
                break
            if CHECKBOX.match(ln) or NUMBERED.match(ln) or TABLE_ITEM.match(ln):
                count += 1
        if count == 0:
            continue  # no checklist found under this header; skip silently
        if count != claimed:
            errors.append(
                f'  line {start + 1}: "{claimed}-{suffix}" claims {claimed}, '
                f'found {count} items'
            )
        else:
            oks.append(f'{claimed}-{suffix} ({count} items) OK')
    return oks, errors


def check_named_counts(skill: str, text: str) -> None:
    """CLI-facing wrapper: print per-header OK lines, raise SystemExit on any mismatch."""
    oks, errors = _scan_named_counts(text)
    for ok in oks:
        print(f'{skill}: {ok}')
    if errors:
        raise SystemExit(f'{skill}: named-count mismatch:\n' + '\n'.join(errors))


def is_skill_dir(top: str) -> bool:
    """True if `top` (a top-level repo dir name) is a packageable skill directory."""
    return top not in SKIP and (REPO / top / 'SKILL.md').is_file()


def _description_has_unescaped_inner_quote(raw: str) -> bool:
    """True iff `raw` (the unparsed text captured after 'description:') is a double-quoted
    YAML scalar whose first unescaped closing '"' lands BEFORE the end of the value, leaving
    trailing content that corrupts the surrounding block mapping.

    This is the ONE install-blocking frontmatter defect class found in a 2026-08-13
    repo-wide sweep (parcel-data-recovery v1.7, commit d03fe62) -- the platform's importer
    rejects it at packaging time with a bare 'malformed yaml' and no main.log line at all,
    while package_skills.py's regex-based description extraction sailed past it printing
    'description N/1024 chars OK'.

    Deliberately narrower than "does the whole frontmatter block parse as strict YAML":
    two OTHER strict-YAML failure modes are common and benign, tolerated by the platform --
    an unquoted description containing ': ' (mapping-values-not-allowed), and a double-quoted
    description that never closes at all (unexpected-end-of-stream, missing closing quote
    entirely). A 2026-08-13 sweep found 19 live skills in those two benign classes; gating on
    strict validity alone would flag and needlessly churn all of them. This function returns
    False for both -- only an early, non-trailing-empty close is treated as a real defect.
    """
    s = raw.strip()
    if not s.startswith('"'):
        return False
    i = 1
    while i < len(s):
        c = s[i]
        if c == '\\':
            i += 2
            continue
        if c == '"':
            return s[i + 1:].strip() != ''
        i += 1
    return False  # never closes -- unterminated scalar, not this defect class


def _description_has_unescaped_inner_single_quote(raw: str) -> bool:
    """True iff `raw` is a single-quoted YAML scalar whose first unescaped closing "'" lands
    BEFORE the end of the value. In single-quoted YAML the only escape is a doubled "''", so
    a bare apostrophe ("ORA's") ends the scalar and the rest corrupts the block mapping.

    deal-execution v1.21 (#366, 2026-12-11): yaml.safe_load failed and Cowork Save skill
    rejected the package while this validator, the pre-commit hook and an Opus review passed
    it (fixed in #368). Same narrow shape as the double-quoted check above: a value that never
    closes is the benign unterminated class and returns False."""
    s = raw.strip()
    if not s.startswith("'"):
        return False
    i = 1
    while i < len(s):
        if s[i] == "'":
            if i + 1 < len(s) and s[i + 1] == "'":
                i += 2
                continue
            return s[i + 1:].strip() != ''
        i += 1
    return False  # never closes -- unterminated scalar, not this defect class

_DESCRIPTION_RE = re.compile(r"^description:\s*(.*?)(?=\n[a-zA-Z_-]+:|\Z)", re.S | re.M)


def frontmatter_description(fm: str):
    """The description text exactly as the 1024-char gate measures it, or None if absent.

    The single definition shared by validate_skill_frontmatter() (packaging and the
    pre-commit hook) and reimport_correlate.precheck, so the two can never report
    different counts. Captures up to the next top-level key, so a block scalar
    (`description: >` / `|`) is measured over its whole body, not as the single
    character '>' a one-line regex reads (precheck reported 1/1024 for
    county-parcel-screen while packaging reported 641/1024, 2026-10-30).
    """
    dm = _DESCRIPTION_RE.search(fm)
    return dm.group(1).strip().strip("'\"") if dm else None


def validate_skill_frontmatter(skill_dir: Path, *, read_text=None, md_files=None) -> list[str]:
    """Validate one skill dir's SKILL.md frontmatter plus every *.md's named-count headers.

    Returns a list of error strings; empty means valid. This is the single source of
    truth for the frontmatter defect class — package_skills.py's validate_frontmatter()
    (packaging time) and tools/hooks/pre-commit's check_staged() (commit time) both call
    this, so the two gates can never validate different rules (psa-reconciliation's
    1274-char description reaching the repo untouched by either gate, 2026-07-17).

    `read_text`/`md_files` are internal overrides: check_staged() passes a reader backed
    by the git INDEX so a commit is validated against what's actually STAGED, not whatever
    happens to be on disk in the working tree (code review finding, 2026-07-17 — without
    this, staging a good description then further editing SKILL.md without re-staging could
    pass a hook check that has nothing to do with the content being committed, and vice
    versa). `read_text(rel: str) -> str` reads one skill-dir-relative file; `md_files` is
    the skill-dir-relative *.md path list to scan for named-count headers. Both default to
    None, meaning "read disk" — the packaging call site (validate_frontmatter -> package())
    omits them because packaging always operates on the working tree as it stands.
    """
    skill = skill_dir.name
    errors: list[str] = []

    def _read(rel: str) -> str:
        if read_text is not None:
            return read_text(rel)
        return (skill_dir / rel).read_text(encoding='utf-8', errors='replace')

    try:
        text = _read('SKILL.md')
    except (FileNotFoundError, subprocess.CalledProcessError):
        return [f'{skill}: no SKILL.md at {skill_dir}']
    m = re.search(r'^---\s*\n(.*?)\n---', text, re.S)
    if not m:
        return [f'{skill}: SKILL.md has no YAML frontmatter']
    fm = m.group(1)
    nm = re.search(r'^name:\s*(\S+)', fm, re.M)
    if not nm or nm.group(1).strip("'\"") != skill:
        errors.append(f"{skill}: frontmatter 'name' missing or != directory name")
    dm = _DESCRIPTION_RE.search(fm)
    if not dm:
        errors.append(f"{skill}: frontmatter has no 'description'")
    else:
        if _description_has_unescaped_inner_quote(dm.group(1)):
            errors.append(
                f"{skill}: description is a double-quoted YAML scalar with an unescaped "
                f'inner \'"\' that closes the scalar early, corrupting the frontmatter block '
                f"mapping. The platform's importer rejects this at packaging time with a bare "
                f"'malformed yaml' and NO main.log line (parcel-data-recovery v1.7, "
                f'2026-08-13). Escape inner quotes as \\" or switch them to single quotes.'
            )
        if _description_has_unescaped_inner_single_quote(dm.group(1)):
            errors.append(
                f"{skill}: description is a single-quoted YAML scalar with an unescaped "
                f"inner apostrophe that closes the scalar early (yaml.safe_load fails). Cowork "
                f"Save skill rejects the package with a YAML frontmatter error (deal-execution "
                f"v1.21, 2026-12-11). Double it as '' or switch the description to double quotes."
            )
        raw_desc = dm.group(1).strip()
        # An unterminated quoted description with NO closing quote anywhere is benign --
        # the value simply runs to the '---' and every reader recovers it (see
        # test_unterminated_double_quoted_description_is_not_flagged). What is NOT benign
        # is an unterminated scalar whose closing quote sits in the BODY: a reader that
        # does not stop at the fence swallows the fence and the body text into the value.
        # Only that shape is flagged here.
        for _q in ('"', "'"):
            if not (len(raw_desc) > 1 and raw_desc.startswith(_q) and not raw_desc.endswith(_q)):
                continue
            body_head = text[m.end():].split('\n')[:16]
            orphan = next(
                (i for i, ln in enumerate(body_head)
                 if ln.rstrip().endswith(_q) and ln.count(_q) % 2 == 1),
                None,
            )
            if orphan is None:
                continue
            errors.append(
                f"{skill}: description opens a {_q}-quoted YAML scalar, does not close it on its "
                f"own line, and an orphaned closing {_q} sits {orphan + 1} line(s) into the BODY. "
                f"A reader that does not stop at the closing '---' swallows the fence and the body "
                f"text into the description. This repo's own regex reader DOES stop at the fence, "
                f"so description_budget.py and this packager both report OK while the platform "
                f"reads something else: on 2026-08-24 ora-flood-zoning-dd, document-assembly and "
                f"exception-detection each listed their body changelog heading as their "
                f"description, meaning none of their trigger vocabulary was routing. All three "
                f"were damaged by the 2026-07-29 Phase-4 description lint, which moved the "
                f"changelog into the body and left the quote open behind it. Fix: close the quote "
                f"at the end of the description line and delete the orphaned quote from the body."
            )
            break
        desc = frontmatter_description(fm)
        if len(desc) > MAX_DESC:
            errors.append(
                f"{skill}: description is {len(desc)} chars — exceeds the {MAX_DESC}-char "
                f"platform limit; the importer will reject it. Trim it before packaging."
            )
        history = DESC_HISTORY_RE.search(desc)
        if history:
            errors.append(
                f"{skill}: description carries version/changelog history ({history.group(0)!r}). "
                f"The description is the routing surface -- when to use the skill, never its "
                f"history or a workflow summary. Put the version in the body H1 as '(vX.Y)' "
                f"(doctrine-integrity-probe Check 15 reads it there) and the history under "
                f"'## Changelog' in the body. 142 of 171 SKILL.md files had drifted into this "
                f"shape by 2026-09-22."
            )
        tag = re.search(r'</?[A-Za-z][^>]*>', desc)
        if tag:
            errors.append(
                f"{skill}: description contains an XML-like tag {tag.group(0)!r} — the platform "
                f"importer rejects angle-bracket tags in 'description' (hit 2026-06-22). Replace it "
                f"(e.g. <skill> -> [skill]) before packaging."
            )
    # Scan EVERY Markdown file under the skill dir, not just SKILL.md, so named-count
    # headers in references/ are validated too (gap found 2026-06-11:
    # loi-generation/references/qc-gate.md was silently unscanned). Label each finding
    # with the relative path so the source file is obvious.
    rel_paths = md_files if md_files is not None else sorted(
        p.relative_to(skill_dir).as_posix() for p in skill_dir.rglob('*.md')
    )
    for rel in rel_paths:
        if rel == 'SKILL.md':
            md_text = text
        else:
            try:
                md_text = _read(rel)
            except (FileNotFoundError, subprocess.CalledProcessError) as exc:
                # A staged/working file `rel_paths` names but `_read` can't retrieve --
                # e.g. a merge-conflicted file with no stage-0 index entry (git show
                # exits non-zero). Surface it as a validation error (commit stays
                # blocked, same as today) instead of letting the exception propagate
                # as a raw traceback (code review finding, 2026-07-17).
                errors.append(f'{skill}/{rel}: could not read content to scan ({exc})')
                continue
        _, mismatches = _scan_named_counts(md_text)
        if mismatches:
            errors.append(f'{skill}/{rel}: named-count mismatch:\n' + '\n'.join(mismatches))
    return errors


def validate_frontmatter(skill: str, src: Path) -> None:
    """CLI-facing wrapper used by package(): validates via validate_skill_frontmatter()
    (the shared gate) and, on success, reprints the same per-check OK lines the packager
    has always printed at packaging time."""
    errors = validate_skill_frontmatter(src)
    if errors:
        raise SystemExit('\n'.join(errors))
    text = (src / 'SKILL.md').read_text(encoding='utf-8', errors='replace')
    fm = re.search(r'^---\s*\n(.*?)\n---', text, re.S).group(1)
    desc = re.search(
        r"^description:\s*(.*?)(?=\n[a-zA-Z_-]+:|\Z)", fm, re.S | re.M
    ).group(1).strip().strip("'\"")
    print(f'{skill}: description {len(desc)}/{MAX_DESC} chars OK')
    for md in sorted(src.rglob('*.md')):
        rel = md.relative_to(src).as_posix()
        md_text = text if rel == 'SKILL.md' else md.read_text(encoding='utf-8', errors='replace')
        check_named_counts(f'{skill}/{rel}', md_text)


def staged_skill_dirs(files: list[str] | None = None) -> list[Path]:
    """Map staged (git diff --cached --name-only) file paths to their skill root dirs,
    deduped and sorted. Pass `files` explicitly (as tests do) to bypass the live git call.
    """
    if files is None:
        out = subprocess.run(
            ['git', '-C', str(REPO), 'diff', '--cached', '--name-only'],
            capture_output=True, text=True, check=True,
        ).stdout
        files = [ln.strip() for ln in out.splitlines() if ln.strip()]
    roots = {REPO / f.split('/')[0] for f in files if is_skill_dir(f.split('/')[0])}
    return sorted(roots)


def _staged_content(repo_rel_path: str) -> str:
    """Content of a repo-relative posix path from the git INDEX (staged), not the working
    tree. `git show :path` — a bare ':' before the path means the index, not HEAD.

    Explicit encoding='utf-8', errors='replace' matches every disk-based reader in this
    file (e.g. validate_skill_frontmatter's default _read). Without it, subprocess.run's
    text=True decodes with the locale encoding -- commonly cp1252 on Windows -- which can
    both decode malformed bytes differently than the disk path would and raise an uncaught
    UnicodeDecodeError on some byte sequences, breaking the guarantee that packaging-time
    and commit-time validation can never disagree (code review finding, 2026-07-17)."""
    return subprocess.run(
        ['git', '-C', str(REPO), 'show', f':{repo_rel_path}'],
        capture_output=True, text=True, encoding='utf-8', errors='replace', check=True,
    ).stdout


def _parse_staged_md_files(ls_files_null_output: str, repo_rel_root: str) -> list[str]:
    """Pure parser: `git ls-files -z` NUL-delimited output -> skill-dir-relative *.md paths.
    Split from _staged_md_files() so the path-filtering logic is unit-testable without a
    git sandbox."""
    prefix = repo_rel_root + '/'
    return sorted(
        p[len(prefix):] for p in ls_files_null_output.split('\0')
        if p.endswith('.md') and p.startswith(prefix)
    )


def _staged_md_files(skill_dir: Path) -> list[str]:
    """Skill-dir-relative posix paths of every *.md the git INDEX has under skill_dir — the
    STAGED tree, not the working tree (a disk-only untracked file isn't here; a file staged
    for deletion isn't either)."""
    repo_rel_root = skill_dir.relative_to(REPO).as_posix()
    out = subprocess.run(
        ['git', '-C', str(REPO), 'ls-files', '--cached', '-z', '--', repo_rel_root],
        capture_output=True, text=True, check=True,
    ).stdout
    return _parse_staged_md_files(out, repo_rel_root)


def check_staged(files: list[str] | None = None) -> int:
    """tools/hooks/pre-commit entry point: validate frontmatter for every skill dir with
    staged changes, against the STAGED git-index content (not the working tree — see
    validate_skill_frontmatter's read_text/md_files doc). Prints errors verbatim to stderr;
    returns a process exit code (0 clean, 1 blocked) rather than raising, since a hook needs
    a plain exit status.
    """
    errors: list[str] = []
    for skill_dir in staged_skill_dirs(files):
        repo_rel_root = skill_dir.relative_to(REPO).as_posix()

        def _read(rel: str, _root: str = repo_rel_root) -> str:
            return _staged_content(f'{_root}/{rel}')

        errors.extend(validate_skill_frontmatter(
            skill_dir, read_text=_read, md_files=_staged_md_files(skill_dir),
        ))
    if errors:
        for e in errors:
            print(e, file=sys.stderr)
        return 1
    return 0


def check_tree_hygiene(repo: Path = REPO, max_bytes: int = 5 * 1024 * 1024) -> list[str]:
    """Flag build-artifact contamination in skill source directories.

    A *.skill or *.plugin file has no business living inside a skill's own top-level
    directory — packaged output belongs outside the repo entirely. `repo` is
    parameterized (rather than always using the global REPO) so this is unit-testable
    against a scratch directory tree; real callers use the default.

    Motivation (2026-07-24): a swapped outdir/skill argument to package_skills.py dumped
    44 sibling .skill packages into register-scheduled-task/, and because that directory
    is 'r'-alphabetically late among top-level dirs, by the time register-scheduled-task
    itself was packaged most of its siblings' output already sat beside it — rglob('*')
    picked those up as bundleable source content, so register-scheduled-task.skill
    recursively rebundled them and ballooned to 15GB before anyone noticed. *.skill is
    gitignored (never tracked), so git status alone never surfaces this class of
    contamination — hence a dedicated tree-hygiene check independent of what's staged.
    *.plugin (tools/build_plugin.py's output) is the identical risk one level up: it is
    built via the same skill_source_files() -> rglob('*') -> is_bundled() path shared
    with the .skill packager, and build_plugin()'s outdir.mkdir(exist_ok=True) has the
    same silent-success-against-an-existing-skill-dir behavior — so both extensions are
    scanned here rather than just the one the original incident happened to produce.
    Every hit is reported regardless of size; hits at/above `max_bytes` are called out as
    especially urgent so runaway growth surfaces immediately rather than silently filling
    the disk.
    """
    errors: list[str] = []
    if not repo.is_dir():
        return errors
    for d in sorted(repo.iterdir()):
        if not d.is_dir() or d.name in SKIP or not (d / 'SKILL.md').is_file():
            continue
        strays = sorted(d.rglob('*.skill')) + sorted(d.rglob('*.plugin'))
        for stray in strays:
            size = stray.stat().st_size
            rel = stray.relative_to(repo).as_posix()
            kind = stray.suffix.lstrip('.')
            if size >= max_bytes:
                errors.append(
                    f'{rel}: {size / (1024 * 1024):.1f} MB .{kind} package found inside a '
                    f'skill source directory — almost certainly outdir/skill argument '
                    f'contamination (usage: package_skills.py <outdir> [skill ...] / '
                    f'build_plugin.py <plugin-name> <outdir>, never a skill\'s own dir as '
                    f'the outdir). Move it out of the repo.'
                )
            else:
                errors.append(
                    f'{rel}: .{kind} package found inside a skill source directory — '
                    f'packaged output must never live beside its source. Move it out of '
                    f'the repo.'
                )
    return errors


def check_hygiene_cli() -> int:
    """tools/hooks/pre-commit entry point (Check 3): exit 1 if any skill source
    directory contains a stray .skill build artifact; prints findings to stderr."""
    errors = check_tree_hygiene()
    if errors:
        for e in errors:
            print(e, file=sys.stderr)
        return 1
    return 0


# Tracked files that look like a private or packaged artifact but are not: the RCT test
# fixture holds synthetic figures by design (rct_table.py's tests load it).
STAGED_ARTIFACT_ALLOW = {'acquisition-underwriting/scripts/fixtures/rct-table.synthetic.json'}
# A package, or a backup / encoded copy of one. Exact suffixes only, so `foo.plugin.json`
# or `package.skill.md` are NOT matched (merge-gate review, PR #260 finding 4).
_PACKAGE_NAME_RE = re.compile(r'\.(skill|plugin)(\.(bak|old|orig|tmp|b64|zip))?$|\.(skill|plugin)~$', re.I)
# The private table under its skill-format name or its authoritative master's name, plus
# backups (`.bak`, `.old`). Data files only: `rct-table-format.md` is documentation.
# county_registry.local.json (acquisition-underwriting Rule 13) names the counties ORA is pursuing: private.
_PRIVATE_NAME_RE = re.compile(r'^(rct-table[^/]*|replacement-cost[^/]*|county[_-]registry[^/]*local[^/]*)\.json([.~][^/]*)?$', re.I)
# Any name that reads as a copy of the county registry overlay (`Copy of county_registry.local.json`,
# `county-registry.local (1).json`, `county_registry_local.json`); the public `county_registry.json` does not match.
_COUNTY_PRIVATE_RE = re.compile(r'county[ ._-]?registry[^/]*local', re.I)
_ZIP_MAGIC = b'PK\x03\x04'


def staged_artifact_violations(files: list[str]) -> list[str]:
    """NAME check: staged repo paths that must never be committed -- a packaged .skill /
    .plugin (or a .bak/.b64/.zip copy of one; packages carry the private RCT table,
    PRIVATE_LOCAL_DEPS) or the private table itself (`rct-table*.json`, its master
    `replacement-cost*.json`, and backups), at ANY depth. `_staging/` is not exempt: it is
    gitignored, so a file there can only be staged with `git add -f`, and committing it
    publishes it all the same (ora-skills is public). check_staged_artifacts adds a CONTENT
    check, since a name is easy to change.

    Motivation (2026-11-13): an install session left 13 RCT-carrying packages, its
    scripts and an event-log draft untracked in `_archive/` of this public repo. .gitignore
    already ignored `*.skill` and `rct-table.local.json*`, but ignore rules stop only a
    plain `git add`; `git add -f`, or a later .gitignore edit, would have published them."""
    out = []
    for f in files:
        f = f.replace('\\', '/')
        if f in STAGED_ARTIFACT_ALLOW:
            continue
        base = f.rsplit('/', 1)[-1]
        if _PACKAGE_NAME_RE.search(base) or _PRIVATE_NAME_RE.match(base) or _COUNTY_PRIVATE_RE.search(base):
            out.append(f)
    return out


def _private_digests() -> set[str]:
    """SHA256 of the private table's sources present on this machine (the skill-format copy
    and the authoritative master), so a renamed copy is caught by content. Empty off-host."""
    import hashlib
    out = set()
    import os
    env_overlay = os.environ.get(COUNTY_OVERLAY_ENV, '').strip()
    for p in (private_dep_path(RCT_TABLE_FILE), rct_master_path(), COUNTY_OVERLAY_DEFAULT,
              Path(env_overlay) if env_overlay else None):
        try:
            if p is not None and Path(p).is_file():
                out.add(hashlib.sha256(_lf(Path(p).read_bytes())).hexdigest())
        except OSError:
            pass
    return out


def _lf(data: bytes) -> bytes:
    """LF-normalized bytes. Both sides of the private-table digest compare go through this:
    with core.autocrlf a CRLF table on disk is staged as an LF blob, so a raw digest missed
    it (PR #260 re-review finding B)."""
    return data.replace(b'\r\n', b'\n')


def staged_content_violations(files: list[str], read_blob, private_digests=None) -> list[str]:
    """CONTENT check (merge-gate review, PR #260 finding 3), each as 'path: reason':
      - the allowlisted fixture must still carry `"_synthetic": true` (real figures pasted
        over it would otherwise ride the allowlist);
      - any zip archive, whatever its name, holding a skill package (a SKILL.md entry) or a
        private-table entry;
      - any file byte-identical to the private table or its master on this machine.
    `read_blob(path) -> bytes | None` reads the STAGED blob (None = unreadable, skipped)."""
    import hashlib
    import io as _io
    digests = _private_digests() if private_digests is None else private_digests
    out = []
    for f in files:
        f = f.replace('\\', '/')
        data = read_blob(f)
        if data is None:
            continue
        if f in STAGED_ARTIFACT_ALLOW:
            try:
                marked = json.loads(data.decode('utf-8-sig')).get('_synthetic') is True
            except (ValueError, UnicodeDecodeError, AttributeError):
                marked = False
            if not marked:
                out.append(f'{f}: allowlisted fixture no longer carries "_synthetic": true')
            continue
        if digests and hashlib.sha256(_lf(data)).hexdigest() in digests:
            out.append(f'{f}: byte-identical (line endings aside) to a private file (RCT table or county overlay)')
            continue
        if data[:4] == _ZIP_MAGIC:
            try:
                with zipfile.ZipFile(_io.BytesIO(data)) as z:
                    names = z.namelist()
            except (zipfile.BadZipFile, OSError, ValueError):
                continue
            bases = [n.replace('\\', '/').rsplit('/', 1)[-1] for n in names]
            if any(b == 'SKILL.md' for b in bases) or any(_PRIVATE_NAME_RE.match(b) for b in bases):
                out.append(f'{f}: zip archive holding a skill package or the private RCT table')
    return out


def _read_staged_blob(path: str) -> bytes | None:
    p = subprocess.run(['git', '-C', str(REPO), 'cat-file', 'blob', f':{path}'], capture_output=True)
    return p.stdout if p.returncode == 0 else None


def check_staged_artifacts(files: list[str] | None = None, read_blob=None) -> int:
    """tools/hooks/pre-commit entry point (Check 6): exit 1 if any staged change other than
    a deletion is a packaged .skill/.plugin or the private RCT table, by NAME
    (staged_artifact_violations) or by CONTENT (staged_content_violations). Deletions pass,
    so removing a committed artifact is never blocked; every other status (added, copied,
    modified, renamed, TYPE-changed) is checked. Fails CLOSED when git cannot list the
    index."""
    if files is None:
        p = subprocess.run(['git', '-C', str(REPO), 'diff', '--cached', '--name-only',
                            '--diff-filter=d', '-z'], capture_output=True)
        if p.returncode:
            print('BLOCKED: could not list staged files (git diff --cached failed): '
                  + p.stderr.decode('utf-8', 'replace').strip(), file=sys.stderr)
            return 1
        files = [f for f in p.stdout.decode('utf-8', 'replace').split('\0') if f]
    bad = [f'{f}: packaged skill/plugin or private RCT table (by name)'
           for f in staged_artifact_violations(files)]
    flagged = {b.split(': ', 1)[0] for b in bad}
    bad += staged_content_violations([f for f in files if f.replace('\\', '/') not in flagged],
                                     read_blob or _read_staged_blob)
    for b in bad:
        f = b.split(': ', 1)[0]
        print(f'{b} -- staged for commit, and ora-skills is PUBLIC. Unstage it '
              f'(git reset -- "{f}") and keep it outside the repo.', file=sys.stderr)
    return 1 if bad else 0


def resolve_outdir_collision(outdir: Path, repo: Path = REPO) -> str | None:
    """If `outdir` resolves to `repo` itself or to one of its skill directories, return a
    human-readable description of the collision; else None. `repo` is parameterized for
    unit-testing against a scratch tree; real callers use the default.

    Guards the 2026-07-24 footgun: package_skills.py's usage is
    `<outdir> [skill ...]`, not `<skill> [outdir]`. Swapping the two args sets outdir to a
    skill's own directory; since that path already exists, `outdir.mkdir(exist_ok=True)`
    silently succeeds, and with no skill filter the run packages EVERY skill straight into
    that skill's source tree (see check_tree_hygiene for how that then compounds).
    """
    resolved = outdir.resolve()
    if resolved == repo.resolve():
        return f'the repo root ({repo})'
    for d in sorted(repo.iterdir()):
        if d.is_dir() and d.name not in SKIP and (d / 'SKILL.md').is_file():
            if resolved == d.resolve():
                return f"the '{d.name}' skill's own source directory"
    return None


# Repo-root files a skill's own directory doesn't contain but declares as its canonical
# data source (2026-07-09 — target-markets.json was never reaching the Cowork cache because
# package() only ever walked the skill's own folder). Bundled fresh from this single source
# on every package() call, so there's one file to maintain, not N drifting copies.
# No hardcoded consumer count here: the old "these 5 cite it" comment was wrong (4 entries)
# the day it was written. tools/skill_ci_gates.py undeclared_shared_deps() is the check
# instead -- a skill whose SKILL.md cites target-markets.json, or whose scripts import
# ora_doc_qc, fails CI unless it is declared below (or exempted there with a reason).
SHARED_ROOT_DEPS = {
    'daily-brief': ['target-markets.json'],
    'deal-comparison': ['target-markets.json'],
    'market-monitor': ['target-markets.json'],
    'acquisition-underwriting': ['target-markets.json'],
    # 2026-11-05 (data-flow review): both restated ORA's target geography and now cite the
    # file instead. submarket-spatial-analysis reads the cluster set at run time, and
    # annual-cycle's December back-test sweeps every cluster in it. (verified-deal-recon
    # cites it too but reads nothing at run time; it is exempt in skill_ci_gates.py.)
    'annual-cycle': ['target-markets.json'],
    'submarket-spatial-analysis': ['target-markets.json'],
    # portfolio-growth's phase table defers market geography to the file (WI/KS clusters,
    # TN watch), so a projection that names markets reads it.
    'portfolio-growth': ['target-markets.json'],
    'pma-qc': [('tools/ora_doc_qc.py', 'scripts/ora_doc_qc.py')],
    'listing-agreement-qc': [('tools/ora_doc_qc.py', 'scripts/ora_doc_qc.py')],
    'lease-form-qc': [('tools/ora_doc_qc.py', 'scripts/ora_doc_qc.py')],
    'lease-addendum': [('tools/ora_doc_qc.py', 'scripts/ora_doc_qc.py')],
    'vendor-management': [('tools/ora_doc_qc.py', 'scripts/ora_doc_qc.py')],
}


# PRIVATE runtime files (2026-11-13): gitignored, never tracked in this public repo, but shipped inside
# each installed skill that reads them, so Code (the ~/.claude/skills mirror), Cowork and claude.ai all
# resolve them beside SKILL.md. Today: the ratified RCT replacement-cost table (governor-level data,
# Hard Invariant 4), read by every skill that computes or cites a basis test. Format and the change
# procedure: tools/RCT_TABLE.md. Unlike SHARED_ROOT_DEPS these are never compared to HEAD (they have
# none); package() validates them instead and REFUSES on a missing, invalid or stale copy.
RCT_TABLE_FILE = 'rct-table.local.json'
RCT_TABLE_ENV = 'ORA_RCT_TABLE'            # explicit path to a skill-format copy (optional)
# The ONE private source shared by every ORA repo (outside all repos and OneDrive; agreed with the
# oxford-command-center and ora-claude-config sessions, 2026-11-13). replacement-cost.json is the
# authoritative table in the engine's schema; rct-table.local.json beside it is the same figures in this
# skill's format (verbatim table text). $ORA_RCT_TABLE_PATH overrides the authoritative file's path.
ORA_PRIVATE_RCT_DIR = Path.home() / '.ora-private' / 'rct'
RCT_MASTER_DEFAULT = ORA_PRIVATE_RCT_DIR / 'replacement-cost.json'
RCT_MASTER_ENV = 'ORA_RCT_TABLE_PATH'
# engine market key -> this skill's market key, where they differ
RCT_MASTER_ALIASES = {'Chicago Cook County IL': 'Chicago-Cook IL'}
# Public C&W 2025 tiers the derivation parameters must reproduce the table from (always this tool's repo copy).
RCT_CW_FILE = Path(__file__).resolve().parent.parent / 'acquisition-underwriting' / 'references' / 'cw-2025-construction-costs.json'
# acquisition-underwriting Stage -1 Rule 13 county GIS registry overlay (2026-12-01): naming a county at
# intake reveals where ORA is pursuing, so real entries are private. Shipped beside the script that reads it
# (scripts/parcel_intake_pull.py resolves `county_registry.local.json` next to itself), from
# $ORA_COUNTY_REGISTRY_LOCAL or the private folder below. Validated against the registry schema; a missing
# or malformed overlay refuses the package, so the installed skill never ships a broken Rule 13 pull.
COUNTY_OVERLAY_FILE = 'scripts/county_registry.local.json'
COUNTY_OVERLAY_ENV = 'ORA_COUNTY_REGISTRY_LOCAL'
COUNTY_OVERLAY_DEFAULT = Path.home() / '.ora-private' / 'county-registry' / 'county_registry.local.json'
PRIVATE_LOCAL_DEPS = {
    skill: [RCT_TABLE_FILE] for skill in (
        'acquisition-underwriting', 'parcel-data-recovery', 'deal-comparison', 'loi-generation',
        'listing-enrichment-gate', 'county-parcel-screen', 'market-monitor')
}
PRIVATE_LOCAL_DEPS['acquisition-underwriting'] = [RCT_TABLE_FILE, COUNTY_OVERLAY_FILE]
_PRIVATE_SOURCES_HINT = {
    RCT_TABLE_FILE: 'See tools/RCT_TABLE.md.',
    COUNTY_OVERLAY_FILE: 'The Rule 13 parcel pull would install without its county endpoints.',
}


def county_overlay_path() -> Path | None:
    import os
    env = os.environ.get(COUNTY_OVERLAY_ENV, '').strip()
    if env:
        return Path(env) if Path(env).is_file() else None   # an explicit path that is missing never falls back
    return COUNTY_OVERLAY_DEFAULT if COUNTY_OVERLAY_DEFAULT.is_file() else None


def county_overlay_problems(reg) -> list[str]:
    """Schema problems in a county registry overlay (keys and field names only, never endpoints)."""
    if not isinstance(reg, dict):
        return ['top level is not an object']
    counties = {k: v for k, v in reg.items() if not str(k).startswith('_')}
    if not counties:
        return ['no county entries']
    out = []
    for k, c in counties.items():
        if re.match(r'^[A-Z]{2}-\S(.*\S)?$', str(k)):
            kd = k
        else:   # a malformed key may be a pasted endpoint: never echo it in full, in any message
            kd = f'{str(k)[:12]!r}...'
            out.append(f'{kd}: key is not <ST>-<County>')
        if not isinstance(c, dict):
            out.append(f'{kd}: entry is not an object')
            continue
        pl = c.get('parcel_layer')
        if not isinstance(pl, dict) or any(not isinstance(pl.get(f), str) or not pl.get(f) for f in ('url', 'id_field', 'address_field')):
            out.append(f'{kd}: parcel_layer needs url, id_field, address_field')
        elif not pl['url'].startswith('https://'):
            out.append(f'{kd}: parcel_layer.url is not https')
        ae = c.get('aerial')
        if not isinstance(ae, dict) or not isinstance(ae.get('url'), str) or not ae['url'].startswith('https://') \
                or not ae['url'].rstrip('/').endswith('/ImageServer'):
            out.append(f'{kd}: aerial.url must be an https ImageServer')
        zs = c.get('zoning', [])
        if not isinstance(zs, list):
            out.append(f'{kd}: zoning is not a list')
            continue
        for i, z in enumerate(zs):
            if not isinstance(z, dict) or any(not isinstance(z.get(f), str) or not z.get(f) for f in ('jurisdiction', 'url', 'code_field')):
                out.append(f'{kd}: zoning[{i}] needs jurisdiction, url, code_field')
            elif not z['url'].startswith('https://'):
                out.append(f'{kd}: zoning[{i}].url is not https')
    return out


def rct_master_path() -> Path:
    import os
    env = os.environ.get(RCT_MASTER_ENV, '').strip()
    return Path(env) if env else RCT_MASTER_DEFAULT


def private_dep_path(name: str, repo_root: Path = REPO) -> Path | None:
    """Where a private file comes from: $ORA_RCT_TABLE, else the repo-root copy, else the copy in the
    private RCT folder (beside the authoritative replacement-cost.json). None when none exists. A clean
    worktree at origin/main has no repo-root copy, so it uses the private folder's."""
    import os
    if name == COUNTY_OVERLAY_FILE:
        return county_overlay_path()
    if name != RCT_TABLE_FILE:
        p = repo_root / name
        return p if p.is_file() else None
    env = os.environ.get(RCT_TABLE_ENV, '').strip()
    for cand in ([Path(env)] if env else []) + [repo_root / name, rct_master_path().parent / name]:
        if cand.is_file():
            return cand
    return None


def rct_master_mismatches(table: dict, master: dict) -> list[str]:
    """Market/field names (never figures) where the skill copy and the authoritative table disagree."""
    out = []
    mm = master.get('markets') if isinstance(master, dict) else None
    if not isinstance(mm, dict):
        return ['authoritative table has no markets object']
    aliased = {}
    for k, v in mm.items():
        key = RCT_MASTER_ALIASES.get(k, k)
        if key in aliased:
            out.append(f'{key} appears twice in the authoritative table (alias collision)')
        aliased[key] = v
    mm = aliased
    if set(mm) != set(table['markets']):
        out.append('market list differs')
    for k, row in table['markets'].items():
        m = mm.get(k)
        if not isinstance(m, dict):
            out.append(f'{k} (no row object in the authoritative table)')
            continue
        for mine, theirs in (('low', 'low'), ('point', 'point'), ('high', 'high'), ('cwHard', 'cwHardPsf')):
            v = m.get(theirs)
            if isinstance(v, bool) or not isinstance(v, (int, float)) or abs(float(v) - float(row[mine])) > 1e-9:
                out.append(f'{k}.{mine}')
    return out


RCT_STALE_ARCHIVE = ORA_PRIVATE_RCT_DIR / '_archive' / 'stale-mirror-copies'


def retire_stale_private(skill: str, dest_dir: Path, files: dict, archive_root: Path | None = None) -> list[str]:
    """For a mirror sync: when skill_source_files() left a private file out (missing, invalid or untied),
    MOVE the mirror's existing copy into the private archive (Invariant 6: moved, never deleted), so the
    installed skill fails closed instead of running on a stale governor table. Returns log lines."""
    import shutil
    from datetime import datetime
    root = archive_root or RCT_STALE_ARCHIVE
    lines = []
    for name in PRIVATE_LOCAL_DEPS.get(skill, []):
        dest = Path(dest_dir) / name
        if name in files or not dest.is_file():
            continue
        target = root / datetime.now().strftime('%Y%m%dT%H%M%S') / skill / name
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(dest), str(target))
            lines.append(f'{skill}: {name} failed validation, so its mirror copy was moved to {target.parent} '
                         f'(the skill now fails closed until a valid copy syncs)')
        except OSError as e:
            lines.append(f'{skill}: WARNING could not move stale {name} out of {dest_dir} ({type(e).__name__})')
    return lines


def _rct_module():
    """The validator ships with the walk solver; always load the copy beside this tool."""
    import importlib.util
    path = Path(__file__).resolve().parent.parent / 'acquisition-underwriting' / 'scripts' / 'ora_walk' / 'rct_table.py'
    spec = importlib.util.spec_from_file_location('_ora_rct_table', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def private_dep_bytes(skill: str, name: str, repo_root: Path = REPO) -> bytes:
    """The exact bytes to ship for a private dep, or SystemExit: missing, invalid, synthetic, wrong
    version, or (when the master copy exists) different from the master copy. Never prints a figure."""
    src = private_dep_path(name, repo_root)
    if src is None:
        if name == COUNTY_OVERLAY_FILE:
            raise SystemExit(
                f'{skill}: REFUSING to package -- private {name} not found (looked at ${COUNTY_OVERLAY_ENV}, '
                f'{COUNTY_OVERLAY_DEFAULT}). {_PRIVATE_SOURCES_HINT[name]}')
        raise SystemExit(
            f'{skill}: REFUSING to package -- private {name} not found (looked at ${RCT_TABLE_ENV}, '
            f'{repo_root / name}, {rct_master_path()}). The skill would install without its RCT table '
            f'and fail closed on every basis test. See tools/RCT_TABLE.md.')
    data = src.read_bytes()
    if name == COUNTY_OVERLAY_FILE:
        if data.startswith(b'\xef\xbb\xbf'):
            raise SystemExit(f'{skill}: REFUSING to package -- {src} starts with a UTF-8 byte-order mark; '
                             f're-save it as UTF-8 without BOM (PowerShell 5 Set-Content -Encoding UTF8 adds one).')
        try:
            reg = json.loads(data.decode('utf-8'))
        except (ValueError, UnicodeDecodeError) as e:
            raise SystemExit(f'{skill}: REFUSING to package -- {src} is not valid JSON ({type(e).__name__}).')
        bad = county_overlay_problems(reg)
        if bad:
            raise SystemExit(f'{skill}: REFUSING to package -- {src} fails the county registry schema '
                             f'({len(bad)} problem(s): {"; ".join(bad[:6])}).')
    if name == RCT_TABLE_FILE:
        rct = _rct_module()
        try:
            table = rct.validate(json.loads(data.decode('utf-8-sig')))
        except (ValueError, UnicodeDecodeError, rct.RctTableUnavailable) as e:
            raise SystemExit(f'{skill}: REFUSING to package -- {src} is not a valid ratified RCT table '
                             f'({type(e).__name__}: {e}). See tools/RCT_TABLE.md.')
        master = rct_master_path()
        try:
            authoritative = json.loads(master.read_bytes().decode('utf-8-sig'))
        except (OSError, ValueError, UnicodeDecodeError) as e:
            raise SystemExit(f'{skill}: REFUSING to package -- cannot read the authoritative RCT table '
                             f'{master} ({type(e).__name__}); a copy that cannot be tied to it is not '
                             f'shipped. Set ${RCT_MASTER_ENV} if it lives elsewhere (tools/RCT_TABLE.md).')
        try:
            cw = json.loads(RCT_CW_FILE.read_bytes().decode('utf-8-sig'))
        except (OSError, ValueError, UnicodeDecodeError) as e:
            raise SystemExit(f'{skill}: REFUSING to package -- cannot read the C&W tiers {RCT_CW_FILE} '
                             f'({type(e).__name__}) to tie the derivation parameters.')
        underived = rct.derivation_mismatches(table, cw)
        if underived:
            raise SystemExit(f'{skill}: REFUSING to package -- the derivation parameters in {src.name} do not '
                             f'reproduce {len(underived)} row(s) from the C&W tiers: {", ".join(underived[:6])}.')
        bad = rct_master_mismatches(table, authoritative)
        if bad:
            raise SystemExit(f'{skill}: REFUSING to package -- {src.name} does not tie to the authoritative '
                             f'table {master} ({len(bad)} field(s): {", ".join(bad[:6])}). Re-copy it.')
    return data


def _dep_pair(dep) -> tuple[str, str]:
    """Normalize one SHARED_ROOT_DEPS list entry to (repo_root_relpath,
    skill_relpath). A plain string means source and destination share the same
    relative name (the target-markets.json pattern — fans out to the skill's
    own root under the identical name). A 2-tuple is (source, dest) for a
    shared file whose repo-root location differs from where it must land
    inside the skill."""
    if isinstance(dep, tuple):
        return dep
    return dep, dep


_CREDENTIAL_RE = re.compile(r'\.(env|token)(?![a-z0-9])')


def is_bundled(rel_posix: str) -> bool:
    """Single source of truth for 'does this skill-relative file ship in the .skill?'.

    rel_posix is a forward-slash path relative to the skill dir (e.g. 'SKILL.md',
    'references/qc-gate.md', 'versions/20260716_...md'). Excluded from every bundle:
      - PACKAGING-NOTE.md (any level): repo-reader documentation only (2026-07-16 false-
        missing-file incident) — bundling it flips consumers to repo-newer on drift checks.
      - a top-level versions/ directory: dated version archives (several skills use
        this pattern today) — historical snapshots, never shippable skill content. The drift-check
        has always SKIPped cowork-settings\versions; excluding it here keeps packager, the
        post-commit hook (tools/pending_reimport.py imports this), and the drift-check in
        agreement so a versions/-only commit never falsely flags a reimport (2026-07-16).
      - a top-level tests/ directory: developer-side regression fixtures and harnesses
        (pma-qc, listing-agreement-qc, lease-form-qc all added one on the
        shared-doc-qc-module-retrofit branch, 2026-08-17) — never shippable skill
        content, same reasoning as versions/ above. Before that branch no skill had a
        tests/ dir, so this gap went unnoticed; left unexcluded, a 52KB test file
        outweighing the skill's own SKILL.md would ship inside the runtime-installed
        .skill, and every edit to a test file would mark the skill's cache stale for
        reimport purposes (pending_reimport.py's drift detection also calls
        is_bundled()).
      - Python bytecode caches (__pycache__/ at any level, and any *.pyc/*.pyo): build
        residue from running a skill's own scripts/ locally. .gitignore already keeps
        these out of git, so they are invisible to a repo diff — but the packager walked
        the working tree, not the index, and would happily ship them. A bundled .pyc also
        makes the cache file-count differ from the repo's, which reads as permanent drift
        on every subsequent hash pre-check. Found 2026-08-01 packaging deal-execution
        after test-running its new scripts (audit_completeness.cpython-310.pyc shipped).
    """
    parts = rel_posix.split('/')
    # A private file (PRIVATE_LOCAL_DEPS) is never taken from the skill dir walk: it is added from its
    # validated source instead, so a stray or stale copy inside a skill dir can never ship.
    if parts[-1].lower().startswith(RCT_TABLE_FILE):  # any depth, any case, any suffix (.bak, .old)
        return False
    if _COUNTY_PRIVATE_RE.search(parts[-1]):  # the private overlay under any copy/variant name, any depth
        return False
    if parts[-1] == 'PACKAGING-NOTE.md':
        return False
    if parts[0] == 'versions':
        return False
    if parts[0] == 'tests':
        return False
    # Machine-local run state, never skill content (2026-11-02, PR #196 merge gate).
    # A top-level runs/ (eval-harness snapshots + summary.csv) and pytest's cache at
    # any level were bundled from the working tree, git-ignored or not, so every
    # package and every mirror sync carried run history into the installed copy;
    # the next run then made that copy read CACHE-AHEAD. No skill tracks either.
    if parts[0] == 'runs':
        return False
    if '.pytest_cache' in parts:
        return False
    if '__pycache__' in parts:
        return False
    if parts[-1].endswith(('.pyc', '.pyo')):
        return False
    # A credential file left in the working tree, git-ignored or not, must never ship.
    # Any depth, any case, any copy suffix (.env.local, prod.env.bak, .env/x). A template is not one.
    if (any(_CREDENTIAL_RE.search(part.lower()) for part in parts)
            and not parts[-1].lower().endswith(('.env.example', '.env.sample', '.env.template'))):
        return False
    # In-flight temp file of tools/lint_skill_dollar_args.py --fix (written beside the SKILL.md so the
    # final os.replace is atomic); a package built at that moment must not ship it (2026-11-15 gate).
    if parts[-1].startswith('.lintfix-') and parts[-1].endswith('.tmp'):
        return False
    return True


# ---------------------------------------------------------------------------
# Plugin membership (2026-07-16). Some skills reach the Cowork runtime as members
# of a plugin BUNDLE (plugins/<name>/plugin-build.json), not as standalone
# Save-skill installs. A standalone .skill install of a bundled skill is the WRONG
# target — it lands a shadow copy while the plugin's loaded copy stays stale
# (deal-retirement / submarket-spatial-analysis, 2026-07-16). This block is the
# single source of truth for "is this skill plugin-bundled?" so the packager, the
# post-commit ledger (tools/pending_reimport.py imports plugin_of), and
# tools/build_plugin.py can never disagree. Defensive: no plugins/ dir -> empty
# maps -> zero behavior change to standalone packaging.
# ---------------------------------------------------------------------------
PLUGINS_DIR = REPO / 'plugins'


def load_plugin_manifests() -> dict[str, dict]:
    """{plugin_name: manifest dict} from every plugins/*/plugin-build.json.
    Never raises on a malformed/missing manifest — a broken build manifest must
    not break standalone .skill packaging or the commit hook that imports this."""
    import json
    manifests: dict[str, dict] = {}
    if not PLUGINS_DIR.is_dir():
        return manifests
    for mf in sorted(PLUGINS_DIR.glob('*/plugin-build.json')):
        try:
            d = json.loads(mf.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        name = d.get('name') or mf.parent.name
        manifests[name] = d
    return manifests


def _build_plugin_members(manifests: dict[str, dict]) -> dict[str, str]:
    members: dict[str, str] = {}
    for name, d in manifests.items():
        for skill in d.get('skills', []):
            members[skill] = name
    return members


PLUGIN_MANIFESTS: dict[str, dict] = load_plugin_manifests()
# reverse map: member skill -> owning plugin name
PLUGIN_MEMBERS: dict[str, str] = _build_plugin_members(PLUGIN_MANIFESTS)


def plugin_of(skill: str) -> str | None:
    """Owning plugin name if `skill` is bundled in a version-controlled plugin,
    else None (skill installs standalone via Save-skill)."""
    return PLUGIN_MEMBERS.get(skill)


def skill_source_files(skill: str, repo_root: Path = REPO) -> dict[str, Path]:
    """{skill-relative posix path: absolute path} for every file this skill ships:
    its own bundled files (is_bundled) plus repo-root SHARED_ROOT_DEPS fan-out.
    Shared by the .skill packager and tools/build_plugin.py so a plugin bundle and
    a standalone .skill agree byte-for-byte on a skill's shipped content."""
    src = repo_root / skill
    files = {
        p.relative_to(src).as_posix(): p
        for p in sorted(src.rglob('*'))
        if p.is_file() and is_bundled(p.relative_to(src).as_posix())
    }
    for dep in SHARED_ROOT_DEPS.get(skill, []):
        dep_src, dep_dest = _dep_pair(dep)
        dep_path = repo_root / dep_src
        if dep_path.is_file():
            files[dep_dest] = dep_path
    # Private files, only when they pass the same validation and authoritative tie as package(): this
    # listing also feeds the ~/.claude/skills and AppData mirror syncs, which must never copy an
    # unvalidated or untied table (adversarial review 2026-11-13). Stays non-raising: a failing file is
    # left out with a warning (never a figure); the mirror syncs then move any existing copy away
    # (retire_stale_private), so the installed skill fails closed instead of running on a stale table.
    for name in PRIVATE_LOCAL_DEPS.get(skill, []):
        dep_path = private_dep_path(name, repo_root)
        if dep_path is None:
            continue
        try:
            private_dep_bytes(skill, name, repo_root)
        except SystemExit as e:
            print(f'WARNING: {name} left out of {skill}: {e}', file=sys.stderr)
            continue
        files[name] = dep_path
    return files


def _git_marker_at_or_above(path: Path) -> Path | None:
    """The nearest `.git` (dir OR file, as in a linked worktree) at `path` or an ancestor."""
    p = Path(path).resolve()
    for d in (p, *p.parents):
        if (d / '.git').exists():
            return d / '.git'
    return None


def shared_dep_dirty_reason(repo: Path, rel: str, data: bytes | None = None) -> str | None:
    """Why `rel` (a repo-root shared file) must not be bundled as-is, else None.

    A shared dep is copied from the working tree, so in a shared checkout it can carry
    another session's uncommitted edit. Compares to HEAD, ignoring line endings; `data`
    is the exact bytes about to ship (so check and bundle see one read).
    Only a directory with no `.git` at it or any ancestor is exempt (there is no HEAD to
    compare to). Any other git failure -- dubious ownership, git missing, a broken
    object store -- REFUSES: an unverifiable file is not a clean one.
    """
    try:
        top = subprocess.run(['git', '-C', str(repo), 'rev-parse', '--git-dir'],
                             capture_output=True)
        if top.returncode != 0:
            err = top.stderr.decode('utf-8', 'replace')
            if 'not a git repository' in err.lower():
                # "Not a repository" is only believable when there is no .git anywhere on the
                # way up. A worktree whose admin dir was moved or pruned says the same thing
                # while its .git file is still there -- that is a broken work tree, not a
                # plain directory, and its files must not ship unverified.
                marker = _git_marker_at_or_above(repo)
                if marker is None:
                    return None
                return (f'cannot verify {rel} against HEAD ({marker} exists but git cannot '
                        f'use it: {err.strip()[:200]})')
            return f'cannot verify {rel} against HEAD (git said: {err.strip()[:200]})'
        show = subprocess.run(['git', '-C', str(repo), 'show', f'HEAD:{rel}'],
                              capture_output=True)
    except OSError as exc:
        return f'cannot verify {rel} against HEAD (git unavailable: {exc})'
    if show.returncode != 0:
        err = show.stderr.decode('utf-8', 'replace')
        if any(m in err for m in ('exists on disk, but not in', 'does not exist in', "invalid object name 'HEAD'")):
            return f'{rel} is not committed at HEAD'
        return f'cannot verify {rel} against HEAD (git said: {err.strip()[:200]})'
    if data is None:
        data = (repo / rel).read_bytes()
    lf = lambda b: b.replace(b'\r\n', b'\n')
    if lf(data) != lf(show.stdout):
        return f'{rel} in the working tree differs from HEAD'
    return None


def package(skill: str, outdir: Path, allow_dirty_shared: bool = False) -> Path:
    src = REPO / skill
    if not (src / 'SKILL.md').is_file():
        raise SystemExit(f'{skill}: no SKILL.md at {src}')
    validate_frontmatter(skill, src)
    # Read every shared dep ONCE, before any output exists: the bytes verified against
    # HEAD are the bytes shipped, and a missing dep fails before a partial .skill is made.
    shared: dict[str, bytes] = {}
    for shared_name in SHARED_ROOT_DEPS.get(skill, []):
        dep_src, dep_dest = _dep_pair(shared_name)
        shared_path = REPO / dep_src
        if not shared_path.is_file():
            raise SystemExit(f'{skill}: declared shared dep {dep_src} not found at {shared_path}')
        data = shared_path.read_bytes()
        reason = None if allow_dirty_shared else shared_dep_dirty_reason(REPO, dep_src, data)
        if reason:
            raise SystemExit(
                f'{skill}: REFUSING to package -- {reason}. The package would ship '
                f'uncommitted or unverifiable content. Package from a clean checkout of the '
                f'commit you mean to ship (a worktree at origin/main), or pass '
                f'--allow-dirty-shared if this is deliberate.')
        shared[dep_dest] = data
    for name in PRIVATE_LOCAL_DEPS.get(skill, []):
        shared[name] = private_dep_bytes(skill, name, REPO)
    dest = outdir / f'{skill}.skill'
    with zipfile.ZipFile(dest, 'w', zipfile.ZIP_DEFLATED) as z:
        for p in sorted(src.rglob('*')):
            # is_bundled() is the single source of truth for what ships (PACKAGING-NOTE.md
            # and top-level versions/ archives are excluded); tools/pending_reimport.py
            # imports the same function so the post-commit hook and the packager can never
            # disagree about which file changes warrant a reimport.
            if p.is_file() and is_bundled(p.relative_to(src).as_posix()):
                arc = f'{skill}/' + p.relative_to(src).as_posix()
                assert '\\' not in arc, arc
                z.write(p, arc)
        for dep_dest, data in shared.items():
            z.writestr(f'{skill}/{dep_dest}', data)
    with zipfile.ZipFile(dest) as z:
        bad = [n for n in z.namelist() if '\\' in n]
        if bad:
            raise SystemExit(f'{skill}: backslash entries {bad}')
        print(f'{dest.name}: {len(z.namelist())} entries OK')
        for n in z.namelist():
            print(f'   {n}')
    return dest


def _git_out(repo: Path, *args: str) -> str | None:
    try:
        r = subprocess.run(['git', '-C', str(repo), *args], capture_output=True, text=True)
    except (OSError, ValueError):
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def source_provenance(repo: Path, skills: list[str]) -> dict:
    """The commit this tree is at, and per skill whether its source dir has uncommitted
    changes (then the commit does not describe what was packaged). Recorded in _STAGED.ok
    and copied by stage_transfer.py emit into HANDOFF.sha256.json, so Entry point B precheck
    can tell a checkout BEHIND the build from a stale package (2026-11-28 purge-repackage:
    the primary checkout one commit behind #310 read two correct packages as stale)."""
    head = _git_out(repo, 'rev-parse', 'HEAD')
    sha = head.lower() if head and re.fullmatch(r'[0-9a-fA-F]{40}', head) else None
    dirty = {}
    for s in skills:
        # The skill dir AND its SHARED_ROOT_DEPS sources (--allow-dirty-shared ships a dirty
        # one); merge-gate review 2026-11-28, C6. Private deps are not in git at all.
        paths = [s] + [_dep_pair(d)[0] for d in SHARED_ROOT_DEPS.get(s, [])]
        st = _git_out(repo, 'status', '--porcelain', '--', *paths) if sha else None
        dirty[s] = bool(st) if st is not None else True
    return {'sha': sha, 'dirty': dirty}


def _primary_of(repo: Path) -> Path:
    """The primary checkout `repo` shares its git dir with (repo itself when it is, or when
    git cannot say). Same rule as pending_reimport._primary_checkout, which imports this
    module and so cannot be imported here."""
    common = _git_out(repo, 'rev-parse', '--git-common-dir')
    if not common or len(common.splitlines()) != 1:
        return repo
    c = Path(common)
    c = (c if c.is_absolute() else repo / c).resolve()
    return c.parent if c.name == '.git' and c.is_dir() else repo


def primary_checkout_warning(repo: Path, sha: str | None) -> str | None:
    """A loud warning when the PRIMARY checkout is not at the commit being packaged: Entry
    point B prechecks run there compare against that checkout and fail until it is
    fast-forwarded. A warning only; never pulls."""
    if not sha:
        return None
    primary = _primary_of(repo)
    head = _git_out(primary, 'rev-parse', 'HEAD')
    if not head or head.lower() == sha:
        return None
    try:
        r = subprocess.run(['git', '-C', str(primary), 'merge-base', '--is-ancestor', sha,
                            'origin/main'], capture_output=True, text=True)
        on_main = {0: True, 1: False}.get(r.returncode)
    except (OSError, ValueError):
        on_main = None
    if on_main is False:
        return (f'WARNING: the packaged commit {sha[:12]} is NOT on origin/main (an unmerged '
                f'branch build?), and the primary checkout {primary} is at {head[:12]}. A '
                f'fast-forward will not reach {sha[:12]}: Entry point B prechecks there compare '
                f'against main and pass only if the shipped paths are identical; otherwise they '
                f'FAIL CHECKOUT-BEHIND or PROVENANCE-UNRESOLVED. Package from origin/main, or '
                f'land the branch first.')
    return (f'WARNING: the primary checkout {primary} is at {head[:12]}, not the packaged '
            f'commit {sha[:12]}. Entry point B prechecks run there will FAIL with '
            f'CHECKOUT-BEHIND unless the shipped paths are identical, until it is fast-forwarded: '
            f'git -C "{primary}" fetch, then git -C "{primary}" merge --ff-only origin/main '
            f'(this script does not pull).')


def write_staging_manifest(outdir: Path, packaged: list[Path], provenance: dict | None = None) -> Path:
    """Write a completion sentinel into outdir after a packaging batch finishes, so a
    downstream consumer (e.g. package-and-stage-skill, or a Cowork remediation pass
    reading a handoff folder cold) can tell "nothing has been staged here yet" apart
    from "staging finished and produced zero packages" or "staging is still running."

    Motivated 2026-08-15 (Rev 10 remediation): a Cowork session was pointed at an
    outdir that this script never wrote to — at least one package from that batch had
    actually landed in a DIFFERENT outdir (a plain argument-path mismatch upstream of
    this script, not a packaging bug) — and had no way to distinguish "not run yet"
    from "ran, wrong target, folder legitimately doesn't exist" without a human
    walking the whole tree by hand. A sentinel makes that a one-file check.

    Always written last, after every package() in the batch has succeeded — package()
    raises SystemExit on any failure, so a manifest's presence is itself proof every
    named skill in `packaged` packaged cleanly, not just that the script started.

    ACCUMULATES across batches into the same outdir, never overwrites (fixed
    2026-08-15, same day as the field's introduction). The first cut wrote a fresh
    `packages` list from just this call's `packaged` arg every time — so a SECOND
    batch into a shared outdir (e.g. `_staging/<date>/`, which routinely collects
    multiple unrelated packaging runs across a day) silently erased the first
    batch's entries from the manifest, even though the .skill files themselves were
    still sitting right there on disk untouched. Caught live: an
    `automation-health-monitor.skill` packaged ~24 minutes before a later
    `insurance-renewal-review` + `package-and-stage-skill` batch had its manifest
    line vanish from `_STAGED.ok` — a downstream Cowork session doing freshness
    triage read the missing entry as "not corroborated as packaged today" and had to
    fall back to a manual per-file git-log/hash check to confirm it wasn't stale.
    Now: prior entries for skills NOT in this batch are preserved; a skill named in
    both the prior manifest and this batch is refreshed to the new entry (repackaged
    = newer, never older); `last_batch` records just the current call's skills so a
    caller can still tell "this specific invocation packaged zero things" (e.g. a
    typo'd skill filter) apart from "the accumulated outdir has zero packages ever."
    A corrupt or unreadable prior sentinel is never fatal — this manifest is a
    convenience index, not a source of truth (repo/cache hash comparisons remain
    authoritative) — treated as no prior entries and overwritten cleanly.
    """
    sentinel = outdir / '_STAGED.ok'
    existing_packages: dict[str, dict] = {}
    if sentinel.is_file():
        try:
            prior = json.loads(sentinel.read_text(encoding='utf-8'))
            for entry in prior.get('packages', []):
                name = entry.get('skill')
                if name:
                    existing_packages[name] = entry
        except (json.JSONDecodeError, OSError, UnicodeDecodeError):
            existing_packages = {}
    this_batch = [
        {'skill': p.stem, 'file': p.name, 'bytes': p.stat().st_size}
        for p in packaged
    ]
    if provenance is not None:
        for entry in this_batch:
            entry['source_sha'] = provenance.get('sha')
            entry['source_dirty'] = bool(provenance.get('dirty', {}).get(entry['skill'], True))
    for entry in this_batch:
        existing_packages[entry['skill']] = entry
    manifest = {
        'staged_at': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        'outdir': str(outdir.resolve()),
        'packages': list(existing_packages.values()),
        'last_batch': [entry['skill'] for entry in this_batch],
    }
    if provenance is not None:
        manifest['source_sha'] = provenance.get('sha')   # this batch's build commit
    sentinel.write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    return sentinel


def claim_conflicts(skills: list[str], lib=None) -> list[str]:
    """One line per skill whose reimport ANOTHER session has claimed (empty = OK).
    Fail-open: no claim_work.py (CI, cloud sandbox) means no conflicts. A Cowork bridge
    session's claim reads as session "unknown" and counts as another session's."""
    lib = lib if lib is not None else _claims.load_lib()
    if lib is None:
        return []
    out = []
    for skill in skills:
        c = _claims.foreign_holder(skill, lib)
        if not c:
            continue
        age = c.get('age_minutes')
        age_txt = f'{age:.0f} min ago' if isinstance(age, (int, float)) else 'at an unknown time'
        out.append(f'{skill}: reimport claimed by session {c.get("session_id")} {age_txt} '
                   f'({c.get("description", "")}). That session is already packaging or '
                   f'installing {skill}; use its package. If it has stopped, re-run with '
                   f'--despite-claim.')
    return out


def main() -> None:
    allow_dirty_shared = '--allow-dirty-shared' in sys.argv
    if allow_dirty_shared:
        sys.argv = [a for a in sys.argv if a != '--allow-dirty-shared']
    despite_claim = '--despite-claim' in sys.argv
    if despite_claim:
        sys.argv = [a for a in sys.argv if a != '--despite-claim']
    if len(sys.argv) < 2 or sys.argv[1] in ('-h', '--help'):
        print(__doc__.strip())
        sys.exit(0)
    if sys.argv[1] == '--check-staged':
        # tools/hooks/pre-commit entry point: validate frontmatter of every skill dir
        # with staged changes; exit 1 blocks the commit.
        sys.exit(check_staged())
    if sys.argv[1] == '--check-tree-hygiene':
        # tools/hooks/pre-commit entry point (Check 3): flag stray .skill build
        # artifacts sitting inside skill source directories; exit 1 blocks the commit.
        sys.exit(check_hygiene_cli())
    if sys.argv[1] == '--check-staged-artifacts':
        # tools/hooks/pre-commit entry point (Check 6): no packaged .skill/.plugin or
        # rct-table* file may be committed anywhere; exit 1 blocks the commit.
        sys.exit(check_staged_artifacts())
    outdir = Path(sys.argv[1])
    collision = resolve_outdir_collision(outdir)
    if collision:
        sys.exit(
            f'error: outdir {outdir} resolves to {collision}. This is almost certainly a '
            f'swapped argument — usage is package_skills.py <outdir> [skill ...], not '
            f'<skill> [outdir]. Refusing to dump .skill packages into a skill source '
            f'directory (2026-07-24 incident: this exact mistake packaged all skills into '
            f'register-scheduled-task/, and one output recursively rebundled the others, '
            f'ballooning to 15GB). Pick an outdir outside the repo.'
        )
    outdir.mkdir(parents=True, exist_ok=True)
    skills = sys.argv[2:] or [
        d.name for d in REPO.iterdir() if d.is_dir() and is_skill_dir(d.name)
    ]
    conflicts = [] if despite_claim else claim_conflicts(skills)
    if conflicts:
        sys.exit('error: refusing to package; another session holds the reimport:\n  '
                 + '\n  '.join(conflicts))
    packaged = [package(s, outdir, allow_dirty_shared) for s in skills]
    # Read AFTER packaging, so an edit made while packaging still marks the skill dirty.
    provenance = source_provenance(REPO, skills)
    print(f'source commit: {provenance["sha"] or "UNKNOWN (not a git checkout)"} ({REPO})')
    dirty = sorted(s for s, d in provenance['dirty'].items() if d)
    if dirty:
        print(f'WARNING: uncommitted changes in {", ".join(dirty)}: the source commit does not '
              f'describe those packages, so Entry point B precheck will not trust it for them.')
    sentinel = write_staging_manifest(outdir, packaged, provenance)
    print(f'staged {len(packaged)} package(s); manifest: {sentinel.name}')
    warning = primary_checkout_warning(REPO, provenance['sha'])
    if warning:
        print(f'\n!! {warning}\n')


if __name__ == '__main__':
    main()
