#!/usr/bin/env python3
"""One-call wrapper for the package-and-stage-skill reimport cycle.

Every standalone reimport runs the same sequence: step-0 plugin gate, step-1
git-clean check, shared-dep direction gate, description budget, ONE packager call,
CreationTime baseline (recording the packaged version), and -- after Gabriel clicks Save skill -- verify,
a single event-log append, ledger clear and the closing sweep. This script
chains the existing tools; it adds no new source of truth.

Usage
-----
    python tools/reimport_cycle.py prep <skill> [<skill> ...] [--out DIR]
        Gates, package, baseline. Stops (exit 1) before packaging if any skill
        is a plugin member, has a dirty tree, or is a shared-dep consumer whose
        dep reads CACHE-AHEAD / DIVERGENT / UNKNOWN. Default --out:
        _staging/<today>/pkg. Prints each package's SHA256 for the cloud-side
        byte check, and whether it is MULTI-FILE (Cowork Save skill only).

    python tools/reimport_cycle.py close <skill> [<skill> ...]
                                     [--note TEXT] [--no-clear] [--no-sweep]
                                     [--baseline "YYYY-MM-DD HH:MM:SS"] [--version X.Y]
        After the click(s). Runs `reimport_correlate.py postclick --no-append`
        per skill (log liveness + verify). ONLY if every skill is CONFIRMED:
        one combined event-log append via append-event-log.py --entry-file
        (exit 0 required), THEN pending_reimport.py clear per skill, THEN the
        closing sweep (repo_first_check --strict, frontmatter_sweep,
        verify_installed_cache; a finding in ANY skill exits 1, and the append
        still stands -- fix the finding, never re-run close). Any non-CONFIRMED verdict stops with exit 1
        and appends nothing. After a successful append it runs
        `reimport_correlate.py consume`; if that fails, close still finishes but
        exits 1 (the append stands -- re-run only `consume`, not close).

Host-only: needs the real AppData cache and main.log (Code surface or the
Desktop Commander bridge). From Cowork bash it inherits CACHE_ROOT blindness.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import os
import subprocess
import sys
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TOOLS = REPO / "tools"
APPEND = Path.home() / ".claude" / "maintenance" / "append-event-log.py"
BAD_DEP_LABELS = ("CACHE-AHEAD", "DIVERGENT", "UNKNOWN")

sys.path.insert(0, str(TOOLS))
import reimport_correlate as _rcor  # noqa: E402
import reimport_claims as _claims  # noqa: E402


def _run(args: list[str], echo: bool = True) -> subprocess.CompletedProcess:
    # The child writes UTF-8 because it is decoded as UTF-8: on a cp1252 console its em
    # dashes came back as U+FFFD, and printing that crashed close between the append and
    # the ledger clear (2026-12-21).
    cp = subprocess.run([sys.executable, *args], cwd=REPO, capture_output=True,
                        text=True, encoding="utf-8", errors="replace",
                        env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    if echo:
        out = (cp.stdout + cp.stderr).rstrip()
        if out:
            print(out)
    return cp


def gate_failures(skill: str, plugin_of, git_dirty, shared_dep_consumers,
                  dep_report: str) -> list[str]:
    """Pure gate logic (unit-tested). Returns reasons to STOP for one skill."""
    bad = []
    if not (REPO / skill / "SKILL.md").is_file():
        bad.append("no SKILL.md in repo")
    p = plugin_of(skill)
    if p:
        bad.append(f"plugin member of {p!r} -- rebuild the plugin, not a .skill")
    if git_dirty(skill):
        bad.append("dirty working tree -- commit by pathspec first")
    if skill in shared_dep_consumers:
        for line in dep_report.splitlines():
            if any(lbl in line for lbl in BAD_DEP_LABELS) and skill in line:
                bad.append(f"shared dep: {line.strip()}")
    return bad


def _git_dirty(skill: str) -> bool:
    cp = subprocess.run(["git", "status", "--short", "--", f"{skill}/"],
                        cwd=REPO, capture_output=True, text=True)
    return bool(cp.stdout.strip())


def cmd_prep(skills: list[str], out: Path) -> int:
    from package_skills import plugin_of, SHARED_ROOT_DEPS  # noqa: E402
    consumers = set(SHARED_ROOT_DEPS)
    print("== shared-deps")
    deps = _run([str(TOOLS / "pending_reimport.py"), "shared-deps"])
    # A failed shared-deps run (exit 2 when an install root is unreadable) prints no
    # rows, which gate_failures would read as "no bad dep": stop instead (2026-11-23).
    stop = deps.returncode != 0
    if stop:
        print(f"   STOP: shared-deps check did not run (exit {deps.returncode})")
    for s in skills:
        bad = gate_failures(s, plugin_of, _git_dirty, consumers, deps.stdout)
        last = subprocess.run(["git", "log", "-1", "--format=%h %ci %s", "--", f"{s}/"],
                              cwd=REPO, capture_output=True, text=True).stdout.strip()
        print(f"== {s}: last commit {last}")
        for b in bad:
            print(f"   STOP: {b}")
        stop = stop or bool(bad)
    if stop:
        print("prep: gate failed -- nothing packaged.")
        return 1
    # No reimport claim here: the INSTALLING session claims at precheck, and prep may hand
    # its packages to another session (PR #260 review finding 1; tools/reimport_claims.py).
    _run([str(TOOLS / "description_budget.py"), *skills])
    out.mkdir(parents=True, exist_ok=True)
    print(f"== package -> {out}")
    cp = _run([str(TOOLS / "package_skills.py"), str(out), *skills])
    if cp.returncode:
        print(f"PACKAGER_EXIT={cp.returncode} -- real defect, quote verbatim; do not work around.")
        return cp.returncode
    # Baseline only AFTER a good package: a packager refusal (dirty shared dep) must not
    # leave an unconsumed baseline behind, and each baseline records the version of the
    # package it names so close compares the cache to THAT, not to the closing checkout.
    print("== baseline")
    for s in skills:
        if _run([str(TOOLS / "reimport_correlate.py"), "baseline", s,
                 "--package", str(out / f"{s}.skill")]).returncode:
            return 1
    print("== packages")
    for s in skills:
        pkg = out / f"{s}.skill"
        n = len([e for e in zipfile.ZipFile(pkg).namelist() if not e.endswith("/")])
        kind = "MULTI-FILE (Cowork Save skill only)" if n > 1 else "single-file"
        sha = hashlib.sha256(pkg.read_bytes()).hexdigest().upper()
        print(f"   {pkg.name}  {n} files  {kind}  sha256={sha}")
    return 0


def cmd_close(skills: list[str], note: str | None, clear: bool, sweep: bool,
              baseline: str | None = None, version: str | None = None) -> int:
    if version is not None and len(skills) != 1:
        print("close: --version names ONE skill's packaged version -- close skills one at a time.")
        return 2
    failed = []
    # snapshot each install BEFORE its postclick verifies it (see _rcor.mark_logged)
    snapshots = {s: _rcor.install_snapshot(s) for s in skills}
    for s in skills:
        print(f"== postclick {s}")
        extra = ["--baseline", baseline] if baseline is not None else []
        if version is not None:
            extra += ["--version", version]
        if _run([str(TOOLS / "reimport_correlate.py"), "postclick", s,
                 "--no-append", *extra]).returncode:
            failed.append(s)
    if failed:
        print(f"close: STOP -- not CONFIRMED: {', '.join(failed)}. Nothing appended.")
        return 1
    held = [(s, h) for s, h in ((s, _claims.foreign_holder(s)) for s in skills) if h]
    if held:
        for s, h in held:
            print(f"   STOP: {_claims.describe(s, h)}")
        print("close: STOP -- another session holds the reimport claim; it logs these "
              "installs. Nothing appended.")
        return 1
    today = _dt.date.today().isoformat()
    # The confirmation line is always written: a --note used to REPLACE it, and a note
    # without the word "confirmed" then made pending_reimport refuse to clear a verified
    # install (2026-12-15, lease-renewal-pipeline, cleared with --force). Every skill is
    # CONFIRMED by this point, so the line is true whatever the note says.
    # Each name carries its installed version: without it a second install of one skill on
    # the same day wrote an identical entry, and the appender skipped it as a duplicate
    # (2026-12-21, lease-form-qc v2.12.8 then v2.12.9).
    def named(s):
        v = _rcor._cache_version(s)
        return f"{s} v{_rcor._norm_ver(v)}" if v else s
    confirmed = (f"{', '.join(named(s) for s in skills)} reimported via Cowork Save-skill; "
                 "reimport_correlate CONFIRMED.")
    body = f"{note}\n\n{confirmed}" if note else confirmed
    entry = REPO / "_staging" / today / "reimport_cycle_entry.md"
    entry.parent.mkdir(parents=True, exist_ok=True)
    header = f"## {today} -- {', '.join(skills)} reimport"
    entry.write_text(f"{header}\n\n{body}\n", encoding="utf-8")
    print("== event log")
    appended = _run([str(APPEND), "--entry-file", str(entry)])
    if appended.returncode:
        print("close: append FAILED -- ledger NOT cleared.")
        return 1
    for s in skills:                      # logged: mark exactly the verified install
        _rcor.mark_logged(s, snapshots[s], header, appended.stdout + appended.stderr)
        _claims.release(s)                # this session's reimport is done
    # postclick ran with --no-append, so it left the baselines in place; the install is
    # recorded now, so use them up (a kept baseline would CONFIRM this install again).
    consume_rc = _run([str(TOOLS / "reimport_correlate.py"), "consume", *skills]).returncode
    if consume_rc:
        print("close: WARNING -- baseline(s) NOT used up; run `reimport_correlate.py consume "
              f"{' '.join(skills)}` before the next reimport, or it will CONFIRM this one again.")
    if clear:
        for s in skills:
            blocker = _rcor.ledger_clear_blocker(s, version or _rcor._cache_version(s))
            if blocker:
                print(f"{s}: {blocker}")
                continue
            _run([str(TOOLS / "pending_reimport.py"), "clear", s])
    if sweep:
        print("== closing sweep")
        rc = 0
        # --strict (2026-12-11): the default sweep always exits 0, so "exit 0" here hid a
        # DIVERGENT deal-execution. Strict exits 4 on CACHE-AHEAD/REPO-MISSING/DIVERGENT.
        for args in (["repo_first_check.py", "--strict"], ["frontmatter_sweep.py"],
                     ["verify_installed_cache.py", *skills]):
            r = _run([str(TOOLS / args[0]), *args[1:]], echo=False)
            tail = (r.stdout + r.stderr).strip().splitlines()[-1:] or [""]
            print(f"   {args[0]}: exit {r.returncode} | {tail[0]}")
            rc |= r.returncode
        _run([str(TOOLS / "pending_reimport.py"), "list"])
        if rc:
            print("close: closing sweep reported findings -- re-run the failing tool.")
            return 1
    return 1 if consume_rc else 0


def main(argv: list[str] | None = None) -> int:
    # A character the console cannot show is escaped, never a crash halfway through close.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prep")
    p.add_argument("skills", nargs="+")
    p.add_argument("--out", type=Path,
                   default=REPO / "_staging" / _dt.date.today().isoformat() / "pkg")
    c = sub.add_parser("close")
    c.add_argument("skills", nargs="+")
    c.add_argument("--note")
    c.add_argument("--no-clear", action="store_true")
    c.add_argument("--no-sweep", action="store_true")
    c.add_argument("--baseline", help='"YYYY-MM-DD HH:MM:SS" -- when prep ran in another '
                                      'session (baselines are session-scoped)')
    c.add_argument("--version", help="packaged X.Y of ONE skill; required with --baseline when no "
                                     "baseline of any session recorded that CreationTime")
    a = ap.parse_args(argv)
    if a.cmd == "prep":
        return cmd_prep(a.skills, a.out)
    return cmd_close(a.skills, a.note, not a.no_clear, not a.no_sweep, a.baseline, a.version)


if __name__ == "__main__":
    sys.exit(main())
