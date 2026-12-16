#!/usr/bin/env python3
"""Read-only inspection of one dirty checkout, plus the settlement snapshot.

WHY THIS FILE EXISTS (dirty-tree-triage v1.9, 2026-12-16)
---------------------------------------------------------
Steps 3 and 4 of the skill need per-file facts: modification time, the diff,
whether an installed skill file still equals its ora-skills source, and whether
anything moved between two checks. On the 2026-12-16 run those reads were typed
as shell one-liners inside `~/.claude`, and `config-write-guard` blocked five of
them: its matcher is "write indicator + governance path anywhere in the command
text", so a pipe, a redirect or an ASCII arrow next to a `~/.claude` path reads
as a write. The guard's own advice is to run the read without naming the
governance tree in the command. This script is that read: the command line is
`python inspect_dirty.py [--repo ...]` and nothing else.

It never writes inside the inspected repo. Every git call uses
`--no-optional-locks` (no index refresh, no `index.lock` in a checkout another
session is using); `--diff` runs against a throwaway copy of the index, because
`git diff` refreshes the index regardless. The only file it writes is the
`--snapshot` output, and it refuses a snapshot path that resolves inside the
inspected repo by any spelling.

Settlement compares mtime, size and the content blob id. A folder row (nested
repo, submodule) is reported `unsettleable`: its contents are not visible here.

Usage:
  inspect_dirty.py [--repo PATH] [--skills-source PATH] [--json]
      one row per dirty file: status, mtime, size, on-default-branch, mirror
  inspect_dirty.py --diff PATH [PATH ...]
      print the working-tree diff for those paths
  inspect_dirty.py --snapshot OUT.json
      first settlement check: record every dirty file's mtime and size
  inspect_dirty.py --compare OUT.json [--min-minutes 15]
      second settlement check: exit 0 only if the interval has passed, HEAD is
      unchanged and no file moved or appeared; exit 3 otherwise

Exit codes: 0 ok / settled, 1 usage or git failure, 3 not settled.
Stdlib only.
"""
import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

DEFAULT_REPO = Path.home() / ".claude"
DEFAULT_SKILLS_SOURCE = Path.home() / "ora-skills"
GIT_TIMEOUT_S = 60
MTIME_TOLERANCE_S = 0.001
MIN_MINUTES_FLOOR = 15


def _git(repo, *args, stdin=None, env_extra=None):
    """(returncode, stdout, stderr) for a read-only git call; never raises.
    `--no-optional-locks` + GIT_OPTIONAL_LOCKS=0 stop `git status` refreshing
    the index of a checkout another session is using. `--literal-pathspecs`
    makes a path such as `a[1].md` mean that file, not a glob."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["GIT_OPTIONAL_LOCKS"] = "0"
    env.update(env_extra or {})
    try:
        proc = subprocess.run(["git", "--no-optional-locks", "--literal-pathspecs", "-C", str(repo), *args],
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace", env=env, timeout=GIT_TIMEOUT_S, input=stdin)
    except (subprocess.TimeoutExpired, OSError) as exc:
        return 1, "", str(exc)
    return proc.returncode, proc.stdout, proc.stderr


def toplevel(repo):
    rc, out, err = _git(repo, "rev-parse", "--show-toplevel")
    if rc != 0:
        raise RuntimeError("not a git checkout: %s (%s)" % (repo, err.strip()[:200]))
    return str(Path(out.strip()).resolve())


def head_sha(repo):
    rc, out, _ = _git(repo, "rev-parse", "HEAD")
    return out.strip() if rc == 0 else None


def dirty_files(repo):
    """One dict per dirty entry (untracked folders are expanded to files): path,
    status, staged, mtime, size, is_dir. `mtime`/`size` are None for a path that
    is gone (a deletion). `is_dir` marks an entry git reports as one row but
    that is a folder (a nested repo or a submodule): its contents are invisible
    here, so it can never be called settled."""
    rc, out, err = _git(repo, "status", "--porcelain=v1", "-z", "-uall")
    if rc != 0:
        raise RuntimeError("git status failed: %s" % err.strip()[:200])
    top = toplevel(repo)
    rows = []
    fields = out.split("\0")
    i = 0
    while i < len(fields):
        entry = fields[i]
        i += 1
        if len(entry) < 4:
            continue
        status, path = entry[:2], entry[3:]
        if "R" in status or "C" in status:
            i += 1  # -z puts the rename/copy source in the next field (either column)
        full = os.path.join(top, path)
        try:
            st = os.stat(full)
            mtime, size = st.st_mtime, st.st_size
        except OSError:
            mtime, size = None, None
        rows.append({"path": path, "status": status,
                     "staged": status[0] not in (" ", "?"),
                     "mtime": mtime, "size": size,
                     "is_dir": path.endswith("/") or os.path.isdir(full)})
    return rows


def blob_ids(repo, paths):
    """{path: git blob id of the file's RAW bytes} in one call. Read-only (no
    -w). Content identity for the settlement check: mtime and size alone miss a
    same-size edit whose mtime was restored. `--no-filters` on purpose: this id
    answers "did the bytes on disk change", and must not depend on autocrlf or
    .gitattributes. It is NOT the id git will store for the file."""
    paths = [p for p in paths if "\n" not in p]
    if not paths:
        return {}
    rc, out, _ = _git(repo, "hash-object", "--no-filters", "--stdin-paths",
                      stdin="\n".join(paths) + "\n")
    ids = out.split()
    if rc == 0 and len(ids) == len(paths):
        return dict(zip(paths, ids))
    # One unreadable file fails the whole batch: hash one at a time so a single
    # locked file cannot switch the content check off for every other file.
    # A path missing from the result means "could not be hashed"; callers treat
    # that as not settled.
    result = {}
    for path in paths:
        rc, out, _ = _git(repo, "hash-object", "--no-filters", "--stdin-paths", stdin=path + "\n")
        ids = out.split()
        if rc == 0 and len(ids) == 1:
            result[path] = ids[0]
    return result


def min_minutes_arg(text):
    """argparse type: the settlement interval can be raised, never lowered."""
    value = float(text)
    if not math.isfinite(value) or value < MIN_MINUTES_FLOOR:
        raise argparse.ArgumentTypeError(
            "must be a finite number of at least %d (the settlement interval can be "
            "raised, never lowered)" % MIN_MINUTES_FLOOR)
    return value


def utf8_stdout():
    """Windows consoles default to cp1252: a non-ASCII path in a print() would
    raise after a commit had already landed. Never let output raise."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
        except (AttributeError, ValueError, OSError):
            pass


def staged_paths(repo):
    rc, out, err = _git(repo, "diff", "--cached", "--name-only", "-z")
    if rc != 0:
        raise RuntimeError("git diff --cached failed: %s" % err.strip()[:200])
    return [p for p in out.split("\0") if p]


def default_ref(repo):
    """Remote default branch ref (e.g. origin/main), or None when there is no remote."""
    rc, out, _ = _git(repo, "symbolic-ref", "--short", "refs/remotes/origin/HEAD")
    if rc == 0 and out.strip():
        return out.strip()
    for cand in ("origin/main", "origin/master"):
        rc, _, _ = _git(repo, "rev-parse", "--verify", "--quiet", cand)
        if rc == 0:
            return cand
    return None


def on_ref(repo, ref, path):
    if not ref:
        return None
    rc, _, _ = _git(repo, "cat-file", "-e", "%s:%s" % (ref, path))
    return rc == 0


def _norm(data):
    return data.replace(b"\r\n", b"\n")


def mirror_state(repo, path, skills_source):
    """For `skills/<name>/...` compare the installed file with its source in
    `skills_source`. Returns same / differs / not-in-source / no-source, or None
    when the path is not a skill mirror path or no source root was given.
    Line endings are ignored (the mirror is checked out CRLF, the source LF)."""
    parts = path.replace("\\", "/").split("/")
    if not skills_source or len(parts) < 3 or parts[0] != "skills":
        return None
    src_dir = Path(skills_source) / parts[1]
    if not src_dir.is_dir():
        return "no-source"
    src_file = src_dir.joinpath(*parts[2:])
    if not src_file.is_file():
        return "not-in-source"
    try:
        mine = (Path(toplevel(repo)) / path).read_bytes()
        theirs = src_file.read_bytes()
    except OSError:
        return "differs"
    return "same" if _norm(mine) == _norm(theirs) else "differs"


def local_only_skills(repo, skills_source):
    """Installed skill folders with NO source folder in `skills_source`, read
    from disk so a gitignored folder is still seen. These have no other copy:
    an ignore rule for skill mirrors would otherwise hide them for good.
    Folders starting with `_` (archives) and `synced` are not skills."""
    src = Path(skills_source) if skills_source else None
    if src is None or not src.is_dir():
        return []
    skills_dir = Path(toplevel(repo)) / "skills"
    if not skills_dir.is_dir():
        return []
    out = []
    for child in sorted(skills_dir.iterdir()):
        if not child.is_dir() or child.name.startswith(("_", ".")) or child.name == "synced":
            continue
        if not (src / child.name).is_dir():
            out.append(child.name)
    return out


def take_snapshot(repo):
    rows = dirty_files(repo)
    blobs = blob_ids(repo, [r["path"] for r in rows if not r["is_dir"] and r["mtime"] is not None])
    return {"taken_at": time.time(), "repo": toplevel(repo), "head": head_sha(repo),
            "files": {r["path"]: {"mtime": r["mtime"], "size": r["size"],
                                  "blob": blobs.get(r["path"]), "is_dir": r["is_dir"]}
                      for r in rows}}


def snapshot_problems(snap):
    """Shape check for a snapshot read back from disk (it is caller-supplied JSON)."""
    if not isinstance(snap, dict):
        return ["snapshot is not a JSON object"]
    out = []
    def finite(v):
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            return False
        try:
            return math.isfinite(float(v))
        except (OverflowError, ValueError):
            return False

    if not finite(snap.get("taken_at")):
        out.append("snapshot taken_at is not a finite number")
    if not isinstance(snap.get("repo"), str):
        out.append("snapshot repo is not a string")
    files = snap.get("files")
    if not isinstance(files, dict):
        return out + ["snapshot files is not an object"]
    for path, e in files.items():
        ok = (isinstance(e, dict) and "mtime" in e and "size" in e
              and (e["mtime"] is None or finite(e["mtime"]))
              and (e["size"] is None or (isinstance(e["size"], int) and finite(e["size"])))
              and (e.get("blob") is None or isinstance(e.get("blob"), str)))
        if not ok:
            out.append("snapshot entry for %s is malformed" % path)
    return out


def file_moved(snap_entry, mtime, size, blob=None):
    """True when a file differs from its snapshot entry: mtime, size, or (when
    both sides have one) content blob id."""
    if snap_entry["mtime"] is None or mtime is None:
        return snap_entry["mtime"] != mtime
    if abs(snap_entry["mtime"] - mtime) > MTIME_TOLERANCE_S or snap_entry["size"] != size:
        return True
    old_blob = snap_entry.get("blob")
    return bool(old_blob and blob and old_blob != blob)


def compare_snapshot(repo, snap, min_minutes=15, now=None):
    """Second settlement check against a `take_snapshot` result.
    ok only when: at least `min_minutes` have passed, HEAD is unchanged, no
    snapshotted file moved, and no new dirty file appeared. `gone` (dirty at the
    snapshot, clean now: someone committed or reverted it) does not fail the
    check on its own, but those files are no longer commit candidates.
    `unsettleable` lists folder rows (nested repo, submodule): their contents
    cannot be seen from here, so they are never reported as settled."""
    now = time.time() if now is None else now
    current = {r["path"]: r for r in dirty_files(repo)}
    blobs = blob_ids(repo, [p for p, r in current.items()
                            if not r["is_dir"] and r["mtime"] is not None])
    settled, moved, gone, unsettleable = [], [], [], []
    for path, entry in sorted(snap["files"].items()):
        row = current.get(path)
        if row is None:
            gone.append(path)
        elif row["is_dir"] or entry.get("is_dir"):
            unsettleable.append(path)
        elif file_moved(entry, row["mtime"], row["size"], blobs.get(path)):
            moved.append(path)
        elif row["mtime"] is not None and not (entry.get("blob") and blobs.get(path)):
            moved.append(path)  # content could not be hashed on one side: not provably settled
        else:
            settled.append(path)
    new = sorted(p for p in current if p not in snap["files"])
    elapsed = (now - snap["taken_at"]) / 60.0
    too_soon = elapsed < min_minutes
    head_moved = snap.get("head") != head_sha(repo)
    return {"elapsed_minutes": round(elapsed, 1), "min_minutes": min_minutes,
            "too_soon": too_soon, "head_moved": head_moved,
            "settled": settled, "moved": moved, "new": new, "gone": gone,
            "unsettleable": unsettleable,
            "ok": not (too_soon or head_moved or moved or new or unsettleable)}


def _fmt_time(mtime):
    if mtime is None:
        return "(gone)"
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(mtime))


def _strip_extended(path):
    p = str(path)
    if p.startswith("\\\\?\\UNC\\"):
        return "\\\\" + p[8:]
    if p.startswith("\\\\?\\"):
        return p[4:]
    return p


def _inside(path, parent):
    """True when `path` (which need not exist) is `parent` or lies under it,
    by any spelling: extended-length prefix, UNC share, junction, symlink, case.
    Walks up to each existing ancestor and asks the OS whether it IS `parent`."""
    cur = Path(os.path.realpath(os.path.abspath(_strip_extended(path))))
    parent = os.path.realpath(str(parent))
    seen = set()
    while True:
        if os.path.exists(cur):
            try:
                if os.path.samefile(cur, parent):
                    return True
            except OSError:
                pass
        try:
            cur.relative_to(parent)
            return True
        except ValueError:
            pass
        if cur.parent == cur or str(cur) in seen:
            return False
        seen.add(str(cur))
        cur = cur.parent


def working_diff(repo, paths):
    """`git diff HEAD -- paths` without touching the checkout's index. git diff
    refreshes the index even under --no-optional-locks, so the diff runs against
    a throwaway copy of it."""
    rc, out, err = _git(repo, "rev-parse", "--git-path", "index")
    if rc != 0:
        return rc, "", err
    index = Path(out.strip())
    if not index.is_absolute():
        index = Path(repo) / index
    fd, tmp_index = tempfile.mkstemp(prefix="inspect-dirty-index-")
    os.close(fd)
    try:
        if index.is_file():
            shutil.copyfile(index, tmp_index)
        else:
            os.unlink(tmp_index)
        return _git(repo, "diff", "HEAD", "--", *paths, env_extra={"GIT_INDEX_FILE": tmp_index})
    finally:
        for leftover in (tmp_index, tmp_index + ".lock"):
            try:
                os.unlink(leftover)
            except OSError:
                pass


def tracked_mirror_orphans(repo, skills_source):
    """Tracked files under `skills/<name>/` whose skill HAS a source folder but
    that file does not exist in it. The mirror ignore rule assumes ora-skills
    holds a copy of everything in a mirror folder; these are the exceptions,
    kept tracked on purpose because this repo is their only backup."""
    src = Path(skills_source) if skills_source else None
    if src is None or not src.is_dir():
        return []
    rc, out, _ = _git(repo, "ls-files", "-z", "--", "skills")
    out_paths = []
    for path in (p for p in out.split("\0") if p):
        parts = path.split("/")
        if len(parts) < 3 or parts[1].startswith(("_", ".")) or parts[1] == "synced":
            continue
        if (src / parts[1]).is_dir() and not src.joinpath(*parts[1:]).is_file():
            out_paths.append(path)
    return sorted(out_paths)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Read-only inspection of one dirty checkout.")
    ap.add_argument("--repo", default=str(DEFAULT_REPO))
    ap.add_argument("--skills-source", default=str(DEFAULT_SKILLS_SOURCE),
                    help="checkout holding the skill sources (default: ~/ora-skills)")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--diff", nargs="+", metavar="PATH")
    ap.add_argument("--snapshot", metavar="OUT.json")
    ap.add_argument("--compare", metavar="SNAP.json")
    ap.add_argument("--min-minutes", type=min_minutes_arg, default=float(MIN_MINUTES_FLOOR))
    utf8_stdout()
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        if exc.code in (0, None):
            raise
        print("ERROR: bad arguments (see the usage message above)")
        return 1

    try:
        top = toplevel(args.repo)
        if args.diff:
            rc, out, err = working_diff(top, args.diff)
            if rc != 0:
                print("git diff failed: %s" % err.strip()[:300])
                return 1
            print(out if out.strip() else
                  "(no diff against HEAD: unchanged, or untracked -- read the file itself)")
            return 0

        if args.snapshot:
            if ":" in os.path.splitdrive(_strip_extended(args.snapshot))[1] \
                    or _inside(args.snapshot, top):
                print("REFUSED: the snapshot file must live outside the inspected repo "
                      "(%s); use your scratchpad." % top)
                return 1
            snap = take_snapshot(top)
            Path(args.snapshot).write_text(json.dumps(snap, indent=1), encoding="utf-8")
            print("snapshot of %d dirty file(s) at %s, HEAD %s, written to %s" % (
                len(snap["files"]), _fmt_time(snap["taken_at"]), (snap["head"] or "?")[:12],
                args.snapshot))
            print("Run --compare on it after at least %g minutes." % args.min_minutes)
            return 0

        if args.compare:
            snap = json.loads(Path(args.compare).read_text(encoding="utf-8"))
            shape = snapshot_problems(snap)
            if shape:
                print("REFUSED: " + "; ".join(shape))
                return 1
            if str(Path(snap.get("repo", "")).resolve()) != top:
                print("REFUSED: snapshot was taken in a different repo (%s)" % snap.get("repo"))
                return 1
            res = compare_snapshot(top, snap, min_minutes=args.min_minutes)
            if args.json:
                print(json.dumps(res, indent=1))
            else:
                print("elapsed %.1f min (minimum %g)%s | HEAD %s" % (
                    res["elapsed_minutes"], res["min_minutes"],
                    " TOO SOON" if res["too_soon"] else "",
                    "MOVED" if res["head_moved"] else "unchanged"))
                for key in ("moved", "new", "gone", "unsettleable"):
                    for p in res[key]:
                        print("  %-12s %s" % (key.upper(), p))
                print("%d settled, %d moved, %d new, %d gone, %d unsettleable -- %s" % (
                    len(res["settled"]), len(res["moved"]), len(res["new"]), len(res["gone"]),
                    len(res["unsettleable"]), "SETTLED" if res["ok"] else "NOT SETTLED"))
            return 0 if res["ok"] else 3

        rows = dirty_files(top)
        ref = default_ref(top)
        for r in rows:
            r["on_default_branch"] = on_ref(top, ref, r["path"])
            r["mirror"] = mirror_state(top, r["path"], args.skills_source)
        local_only = local_only_skills(top, args.skills_source)
        orphans = tracked_mirror_orphans(top, args.skills_source)
        staged = staged_paths(top)
        if args.json:
            print(json.dumps({"repo": top, "head": head_sha(top), "default_ref": ref,
                              "staged": staged, "files": rows,
                              "local_only_skills": local_only,
                              "tracked_mirror_orphans": orphans}, indent=1))
            return 0
        print("repo %s | HEAD %s | default ref %s" % (top, (head_sha(top) or "?")[:12], ref))
        print("%d dirty file(s); %d staged" % (len(rows), len(staged)))
        for r in rows:
            flags = []
            if r["on_default_branch"] is False:
                flags.append("not on %s" % ref)
            if r["mirror"]:
                flags.append("mirror:%s" % r["mirror"])
            print("  %s  %s  %8s  %s%s" % (
                r["status"], _fmt_time(r["mtime"]),
                "-" if r["size"] is None else r["size"], r["path"],
                ("   [" + ", ".join(flags) + "]") if flags else ""))
        if staged:
            print("STAGED (another session's index content -- do not commit over it):")
            for p in staged:
                print("  " + p)
        if local_only:
            print("LOCAL-ONLY skill folders (no source in %s; no other copy):" % args.skills_source)
            for name in local_only:
                print("  skills/" + name)
        if orphans:
            print("TRACKED files in mirror folders with no source file (only backup is here; "
                  "keep them tracked):")
            for p in orphans:
                print("  " + p)
        return 0
    except Exception as exc:  # read-only tool: any failure is a plain error line, never a traceback
        print("ERROR: %s: %s" % (type(exc).__name__, exc))
        return 1


if __name__ == "__main__":
    sys.exit(main())
