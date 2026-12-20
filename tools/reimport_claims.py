#!/usr/bin/env python3
"""Per-skill reimport claims: ONE session logs a Save-skill reimport.

WHY (2026-11-13): the 13-skill RCT re-upload was verified and logged by TWO sessions -- the
installing session wrote a combined event-log entry while the session that built the
packages ran per-skill `postclick` on the same installs, so event_log.md recorded 13
installs twice. Nothing told either session the other was mid-reimport.

HOW: the INSTALLING session claims `reimport-<skill>` when it runs
`reimport_correlate.py precheck` -- precheck is, by definition, run by whoever is about to
put the package in front of Gabriel's Save-skill click. Before LOGGING an install
(`postclick` append, `reimport_cycle.py close`) a session checks the claim and STOPS when
another session holds it; after its own append it releases its claim.

`precheck` TAKES OVER a claim another session holds, recording the displaced claim in
claim_work's own `prior_claim` / `prior_claim_reason="force"` fields, and warns. It never
fails: the documented handoff (one session builds, another installs; 2026-11-13 exactly) must
not be blocked, and a builder holding the claim would otherwise wedge the installer
(merge-gate review of PR #260, finding 1). `reimport_cycle.py prep` does not claim, for the
same reason. Net effect either way: whichever session ran precheck last owns the log, and the
other session's postclick / close refuses to write a second entry.

Ownership is claim_work's: a live claim whose session id differs from this session's. A
Desktop Commander bridge session carries no CLAUDE_CODE_SESSION_ID and is "unknown";
claim_work treats "unknown" as a real owner, so a bridge session's claim blocks a Code
session's log and the reverse. Two bridge sessions both read as "unknown" and cannot see
each other -- claim_work's own documented blind spot. Claims carry no `paths`, so they never
make shared-checkout-guard warn other sessions editing the skill.

FAIL-OPEN: when claim_work.py is not available (CI, a cloud sandbox with no ~/.claude) every
call is a no-op. A claim is a coordination signal, never a gate on a correct install.
Abandoned claim: python ~/.claude/hooks/lib/claim_work.py release reimport-<skill> --force
"""
from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

CLAIM_LIB = Path.home() / '.claude' / 'hooks' / 'lib'
SLUG_PREFIX = 'reimport-'
_UNLOADED = object()
_lib_cache = _UNLOADED


def load_lib():
    """claim_work, or None when it is not available. Loaded from its FILE, never by putting
    ~/.claude/hooks/lib on sys.path, so it cannot shadow a same-named module anywhere else in
    the process (PR #260 review finding 8). claim_work appends that folder to sys.path itself
    to import its sibling seam_gate, so sys.path is put back after the load; claim_work's only
    later import is stdlib (argparse). Cached per process."""
    global _lib_cache
    if _lib_cache is _UNLOADED:
        saved_path = list(sys.path)
        try:
            path = CLAIM_LIB / 'claim_work.py'
            spec = importlib.util.spec_from_file_location('_ora_claim_work', path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            _lib_cache = mod
        except Exception:
            _lib_cache = None
        finally:
            sys.path[:] = saved_path
    return _lib_cache


def slug(skill: str) -> str:
    return f'{SLUG_PREFIX}{skill}'


def _foreign(lib, c) -> bool:
    sid = lib.attributable_session(c)
    return sid is not None and sid != lib.own_session_id()


def foreign_holder(skill: str, lib=None):
    """The live claim on this skill's reimport held by ANOTHER session, or None."""
    lib = lib if lib is not None else load_lib()
    if lib is None:
        return None
    try:
        c = lib.find_claim(slug(skill))
    except Exception:
        return None
    return c if c and _foreign(lib, c) else None


def describe(skill: str, c) -> str:
    age = c.get('age_minutes')
    age_txt = f'{age:.0f} min ago' if isinstance(age, (int, float)) else 'at an unknown time'
    host = f', host {c["host_session_id"]}' if c.get('host_session_id') else ''
    # Never advise re-running precheck here: this message is printed by postclick/close,
    # i.e. AFTER the Save-skill click, and precheck would recapture the baseline at the new
    # install's CreationTime, so the next postclick could never CONFIRM it (PR #260
    # re-review finding A). Take the claim over WITHOUT touching the baseline instead.
    cw = CLAIM_LIB / 'claim_work.py'
    return (f'{skill}: reimport CLAIMED by session {c.get("session_id")}{host} {age_txt} '
            f'({c.get("description", "")}). That session ran precheck for this install and '
            f'logs it -- check with it before logging here. If it stopped and this session '
            f'should log the install, take the claim over (claim only; do NOT re-run precheck '
            f'after the click, it would reset the baseline) and re-run this command: python '
            f'"{cw}" claim {slug(skill)} "logging the install" --force')


def _release_hint(claim_slug: str, holder) -> str:
    """What a takeover notice must add (2026-12-11): the claim now carries prior_claim, so a
    manual `claim_work.py release` REFUSES it (exit 3). The tools' own release (this module's
    _release_slug, used by postclick/close) is unaffected."""
    return (f' A manual `claim_work.py release {claim_slug}` will REFUSE while it carries '
            f'that session\'s claim: hand it back with `claim_work.py restore {claim_slug}`, '
            f'or, once {holder} is finished with it, `claim_work.py release {claim_slug} --force`.')


def claim(skill: str, purpose: str, lib=None) -> str | None:
    """Claim this skill's reimport for this session, TAKING OVER another session's claim
    (recorded as prior_claim, reason "force"). Returns a takeover notice to print as a
    warning, or None. Never blocks; fail-open when claim_work is unavailable."""
    lib = lib if lib is not None else load_lib()
    if lib is None:
        return None
    try:
        c = lib.find_claim(slug(skill))
        foreign = bool(c) and _foreign(lib, c)
        lib.write_claim(slug(skill), lib.own_session_id(), purpose,
                        title=f'reimport {skill}', cwd=os.getcwd(), paths=[],
                        host_session_id=lib.own_host_session_id(),
                        prior_claim=c if foreign else None,
                        prior_claim_reason='force' if foreign else None)
        if foreign:
            return (f'reimport claim TAKEN OVER from session {c.get("session_id")} '
                    f'({c.get("description", "")}); this session now logs {skill}, and that '
                    f'session\'s postclick/close will refuse to log it.'
                    + _release_hint(slug(skill), c.get('session_id')))
    except Exception as exc:  # a claim hiccup must not block a correct install
        return f'reimport claim for {skill} not written ({type(exc).__name__}: {exc})'
    return None


def release(skill: str, lib=None) -> bool:
    """Release this session's claim on the skill's reimport; never another session's.
    (Reconcile claims below have their own release_reconcile.)"""
    return _release_slug(slug(skill), lib)


# --- Reconcile claims (2026-12-10) -------------------------------------------------------
# A rescued cache copy (repo_first_check: CACHE-AHEAD / DIVERGENT / REPO-MISSING) needs ONE
# session to reconcile it into the repo. On 2026-12-10 an unpushed deal-execution reconcile
# commit sat in a worktree with no session, claim or PR pointing at it, so a closing sweep
# could not tell whether anyone owned the drift. The RECONCILING session claims
# `reconcile-<skill>` (repo_first_check.py --claim-reconcile); every sweep that rescues the
# skill prints the holder. The sweep itself never claims: it runs in whichever session
# swept, usually not the one that will reconcile, and would name the wrong owner.
#
# Unlike reimport claims these carry `paths` (the skill dir), so shared-checkout-guard warns
# other sessions editing the skill, and they REFUSE another session's live claim (claim_work's
# own posture) unless forced -- there is no build/install handoff to protect here.
RECONCILE_PREFIX = 'reconcile-'


def reconcile_slug(skill: str) -> str:
    return f'{RECONCILE_PREFIX}{skill}'


def reconcile_holder(skill: str, lib=None, strict: bool = False):
    """The live reconcile claim on this skill (ANY session, this one included), or None.
    None also when claim_work is unavailable -- callers that must tell those apart check
    load_lib() themselves. strict=True lets a claim-read error propagate, so a reporter can
    say "unknown" instead of a false "none claimed"."""
    lib = lib if lib is not None else load_lib()
    if lib is None:
        return None
    try:
        return lib.find_claim(reconcile_slug(skill)) or None
    except Exception:
        if strict:
            raise
        return None


def is_attributable(c, lib=None) -> bool:
    lib = lib if lib is not None else load_lib()
    return bool(lib is not None and c and lib.attributable_session(c) is not None)


def is_own(c, lib=None) -> bool:
    lib = lib if lib is not None else load_lib()
    return bool(lib is not None and c and not _foreign(lib, c)
                and lib.attributable_session(c) is not None)


def describe_holder(c) -> str:
    age = c.get('age_minutes')
    age_txt = f'{age:.0f} min ago' if isinstance(age, (int, float)) else 'at an unknown time'
    host = f', host {c["host_session_id"]}' if c.get('host_session_id') else ''
    return f'session {c.get("session_id")}{host}, claimed {age_txt} ("{c.get("description", "")}")'


def claim_reconcile(skill: str, purpose: str, paths, lib=None, force: bool = False):
    """Claim reconciling this skill for this session. Returns (ok, message).
    Refuses another session's live claim unless force=True (then recorded as prior_claim,
    reason "force"). Fail-open: when claim_work is unavailable returns (True, notice)."""
    lib = lib if lib is not None else load_lib()
    if lib is None:
        return True, (f'claim_work is not available here -- reconcile claim for {skill} '
                      f'not recorded; proceed, but say in the PR who is reconciling')
    try:
        c = lib.find_claim(reconcile_slug(skill))
        foreign = bool(c) and _foreign(lib, c)
        if foreign and not force:
            return False, (f'{skill}: reconcile already CLAIMED by {describe_holder(c)}. '
                           f'Coordinate with that session. If it has stopped, re-run with '
                           f'--force to take the claim over.')
        lib.write_claim(reconcile_slug(skill), lib.own_session_id(), purpose,
                        title=f'reconcile {skill}', cwd=os.getcwd(), paths=list(paths),
                        host_session_id=lib.own_host_session_id(),
                        prior_claim=c if foreign else None,
                        prior_claim_reason='force' if foreign else None)
    except Exception as exc:  # a claim hiccup must never block the reconcile itself
        return True, f'reconcile claim for {skill} not written ({type(exc).__name__}: {exc})'
    if foreign:
        return True, (f'reconcile claim for {skill} TAKEN OVER from session '
                      f'{c.get("session_id")} ("{c.get("description", "")}").'
                      + _release_hint(reconcile_slug(skill), c.get('session_id'))
                      + f' (When this reconcile is done, `repo_first_check.py --release-reconcile '
                      f'{skill}` releases it without refusing.)')
    return True, f'reconcile claim for {skill} recorded for this session ({reconcile_slug(skill)})'


def release_reconcile(skill: str, lib=None) -> bool:
    """Release this session's reconcile claim on the skill; never another session's."""
    return _release_slug(reconcile_slug(skill), lib)


def _release_slug(claim_slug: str, lib=None) -> bool:
    lib = lib if lib is not None else load_lib()
    if lib is None:
        return False
    try:
        c = lib.find_claim(claim_slug)
        if not c or _foreign(lib, c):
            return False
        return bool(lib.release_claim(claim_slug))
    except Exception:
        return False
