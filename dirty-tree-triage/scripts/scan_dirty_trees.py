#!/usr/bin/env python3
"""Enumerate and classify dirty git working trees across ORA's known checkouts.

Mechanical scan only -- no attribution, no settlement judgment, no commits.
Those steps need session-roster + provenance + mtime-over-time evidence that
this script has no access to; see dirty-tree-triage/SKILL.md Standard Workflow
steps 3-6 for how a Claude session should follow up on this script's output.

Usage:
    python scan_dirty_trees.py [--repo PATH ...] [--json]

With no --repo given, scans the default ORA repo set below. Pass --repo one
or more times to scan a different/additional set instead.
"""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

DEFAULT_REPOS = [
    r"C:\Users\Owner\.claude",
    r"C:\Users\Owner\ora-skills",
    r"C:\Users\Owner\website-canonical",
    r"C:\Users\Owner\oxford-command-center",
]

# Name fragments that make an untracked entry read as obvious scratch/throwaway
# content rather than someone's real WIP. Conservative on purpose -- anything
# not matching one of these stays in the "modified/untracked, needs review"
# bucket rather than being auto-labeled trivial.
TRIVIAL_HINTS = ("scratch", "preview-deploy", "_archive/", ".tmp", "tmpindex")
# Matched against the DIRECTORY part of a path only -- a file's own name is
# content ("..._scratch-exclusion_spec.md" is a spec, not scratch). Only these
# temp-file markers are also checked against the filename itself.
FILENAME_TRIVIAL_HINTS = (".tmp", "tmpindex")


CLONE_ROOT = r"C:\Users\Owner"

# Path substrings that mark a clone as a managed build root rather than a
# stray -- e.g. Sync-DeployBuildRoot's own `-deploy-build` convention. Expected
# to sit detached from a branch; never flagged.
MANAGED_BUILD_ROOT_HINTS = ("-deploy-build",)


# Per-call ceiling for one git command. A hung git (network credential prompt,
# a stale lock on a dying disk) must not hang the whole scan.
GIT_TIMEOUT_SECONDS = 60


def _run_git(repo_path, *args):
    """Run one read-only git command. Returns the CompletedProcess, or None on
    timeout / OSError.

    Report-only: `--no-optional-locks` (and GIT_OPTIONAL_LOCKS=0) stops `git
    status` from refreshing the stat cache and taking index.lock in worktrees
    other sessions are working in. Output is decoded as UTF-8 so non-ASCII
    paths round-trip on Windows."""
    env = dict(os.environ, GIT_OPTIONAL_LOCKS="0")
    try:
        return subprocess.run(
            ["git", "--no-optional-locks", "-C", str(repo_path), *args],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            check=False, timeout=GIT_TIMEOUT_SECONDS, env=env,
        )
    except (subprocess.TimeoutExpired, OSError):
        return None


def _git_remote_origin(repo_path):
    return _git_out(repo_path, "remote", "get-url", "origin")


def _is_linked_worktree(repo_path):
    """True for a `git worktree add` checkout: its private git dir
    (.git/worktrees/<name>) differs from the shared common dir. A submodule
    also has a `.git` file, but its git dir IS its common dir.

    Tri-state: None when git could not answer (timeout, unreadable), so the
    caller reports the role as `unknown` rather than guessing full clone."""
    out = _git_out(repo_path, "rev-parse", "--path-format=absolute",
                   "--git-dir", "--git-common-dir")
    if not out:
        return None
    lines = out.splitlines()
    if len(lines) != 2:
        return None
    return _path_key(lines[0]) != _path_key(lines[1])


def _normalize_remote(url):
    if not url:
        return url
    u = url.strip().lower()
    if u.endswith(".git"):
        u = u[:-4]
    return u


def _path_key(path):
    return os.path.normcase(os.path.normpath(os.path.abspath(path)))


def _git_out(repo_path, *args):
    proc = _run_git(repo_path, *args)
    if proc is None or proc.returncode != 0:
        return None
    return proc.stdout.strip()


def _main_worktree(repo_path):
    """First entry of `git worktree list --porcelain` is always the main
    worktree (the checkout that owns the shared .git directory)."""
    out = _git_out(repo_path, "worktree", "list", "--porcelain")
    if not out:
        return None
    for line in out.splitlines():
        if line.startswith("worktree "):
            return line[len("worktree "):]
    return None


def _default_branch_ref(repo_path):
    ref = _git_out(repo_path, "symbolic-ref", "-q", "--short", "refs/remotes/origin/HEAD")
    if ref:
        return ref
    for candidate in ("origin/main", "origin/master"):
        if _git_out(repo_path, "rev-parse", "-q", "--verify", candidate) is not None:
            return candidate
    return None


def _worktree_details(repo_path):
    """Branch + merge state for a linked worktree. None = could not tell.

    `merged` means only "HEAD has no commits beyond origin's default branch" --
    a freshly created worktree is merged=True, so read it with `dirty`. A
    squash-merged PR branch reads merged=False; `upstream_gone` (tracking
    branch deleted on the remote, as of the last fetch --prune) is consistent
    with that but also with a branch deleted unmerged -- confirm the PR state
    before treating either as finished."""
    branch = _git_out(repo_path, "symbolic-ref", "-q", "--short", "HEAD")
    status = _git_out(repo_path, "status", "--porcelain=v1")
    dirty = None if status is None else bool(status)
    default_ref = _default_branch_ref(repo_path)
    merged = None
    if default_ref:
        proc = _run_git(repo_path, "merge-base", "--is-ancestor", "HEAD", default_ref)
        merged = None if proc is None else {0: True, 1: False}.get(proc.returncode)
    upstream_gone = None
    if branch:
        track = _git_out(repo_path, "for-each-ref", "--format=%(upstream)|%(upstream:track)",
                         f"refs/heads/{branch}")
        if track is not None:
            upstream, _, state = track.partition("|")
            upstream_gone = (state == "[gone]") if upstream else None
    return {
        "branch": branch,
        "dirty": dirty,
        "merged": merged,
        "merged_against": default_ref,
        "upstream_gone": upstream_gone,
        "main_worktree": _main_worktree(repo_path),
    }


def _parse_worktree_porcelain(text):
    """`git worktree list --porcelain` -> list of dicts, main worktree first.
    Keys: path, head, branch (short name or None), detached, bare, locked,
    locked_reason, prunable (reason string or None)."""
    entries, cur = [], None
    for line in text.splitlines():
        if not line.strip():
            cur = None
            continue
        key, _, val = line.partition(" ")
        if key == "worktree":
            cur = {"path": val, "head": None, "branch": None, "detached": False,
                   "bare": False, "locked": False, "locked_reason": None, "prunable": None}
            entries.append(cur)
        elif cur is None:
            continue
        elif key == "HEAD":
            cur["head"] = val
        elif key == "branch":
            cur["branch"] = val[len("refs/heads/"):] if val.startswith("refs/heads/") else val
        elif key == "detached":
            cur["detached"] = True
        elif key == "bare":
            cur["bare"] = True
        elif key == "locked":
            cur["locked"] = True
            cur["locked_reason"] = val or None
        elif key == "prunable":
            cur["prunable"] = val or "prunable"
    return entries


def _commit_facts(repo_path, sha, branch, detached):
    """Commit-level facts read from the shared repository, so they work even
    when the worktree's folder is gone: last commit date, merged, upstream_gone,
    and -- for a detached HEAD -- which refs contain it (none = the commits
    exist only in that worktree's HEAD and its reflog)."""
    facts = {"last_commit_date": None, "merged": None, "merged_against": None,
             "upstream_gone": None}
    if not sha:
        return facts
    facts["last_commit_date"] = _git_out(repo_path, "log", "-1", "--format=%cI", sha)
    default_ref = _default_branch_ref(repo_path)
    facts["merged_against"] = default_ref
    if default_ref:
        proc = _run_git(repo_path, "merge-base", "--is-ancestor", sha, default_ref)
        facts["merged"] = None if proc is None else {0: True, 1: False}.get(proc.returncode)
    if branch:
        track = _git_out(repo_path, "for-each-ref", "--format=%(upstream)|%(upstream:track)",
                         f"refs/heads/{branch}")
        if track is not None:
            upstream, _, state = track.partition("|")
            facts["upstream_gone"] = (state == "[gone]") if upstream else None
    if detached:
        refs = _git_out(repo_path, "for-each-ref", "--format=%(refname)", "--contains", sha)
        if refs is None:
            facts["head_contained_by_refs"] = None
            facts["head_in_any_ref"] = None
        else:
            names = [r for r in refs.splitlines() if r]
            facts["head_contained_by_refs"] = names
            facts["head_in_any_ref"] = bool(names)
    return facts


def _worktree_admin_dirs(common_dir):
    """{path_key(worktree folder): admin dir} from `<common>/worktrees/*/gitdir`
    -- the git dir each registered linked worktree is supposed to resolve to."""
    out = {}
    base = Path(common_dir) / "worktrees"
    if not base.is_dir():
        return out
    for admin in base.iterdir():
        try:
            gitfile = (admin / "gitdir").read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            continue
        if gitfile:
            # worktree.useRelativePaths writes a path relative to the admin
            # dir; resolving it against the scanner's cwd misses the lookup.
            if not os.path.isabs(gitfile):
                gitfile = os.path.normpath(os.path.join(str(admin), gitfile))
            out[_path_key(os.path.dirname(gitfile))] = str(admin)
    return out


def _dirty_state(worktree_path, prunable=None, expected_git_dir=None, expected_common_dir=None):
    """(dirty, dirty_count) -- (None, None) = unknown. Unknown when the folder
    is missing, git marks the worktree prunable, git cannot read it, or the
    identity check fails: git must resolve the path to its own top level AND
    to the registered worktree's admin git dir (`expected_git_dir`, else at
    least the repo's common dir). That catches a missing/broken `.git` (git
    walks up to a parent repo) and a folder re-cloned from another repo (top
    level matches, git dir does not)."""
    if prunable or not Path(worktree_path).is_dir():
        return None, None
    ident = _git_out(worktree_path, "rev-parse", "--path-format=absolute",
                     "--show-toplevel", "--git-dir", "--git-common-dir")
    lines = ident.splitlines() if ident else []
    if len(lines) != 3 or _path_key(lines[0]) != _path_key(worktree_path):
        return None, None
    if expected_git_dir is not None:
        if _path_key(lines[1]) != _path_key(expected_git_dir):
            return None, None
    elif expected_common_dir is not None:
        if _path_key(lines[2]) != _path_key(expected_common_dir):
            return None, None
    status = _git_out(worktree_path, "status", "--porcelain=v1")
    if status is None:
        return None, None
    n = len([l for l in status.splitlines() if l.strip()])
    return bool(n), n


def _linked_worktree_entry(repo_path, main_path, wt, admin_dirs=None, common_dir=None):
    path = wt["path"]
    dirty, dirty_count = _dirty_state(
        path, wt["prunable"],
        expected_git_dir=(admin_dirs or {}).get(_path_key(path)),
        expected_common_dir=common_dir)
    entry = {
        "path": path,
        "role": "worktree",
        "branch": wt["branch"],
        "detached": wt["detached"],
        "dirty": dirty,
        "dirty_count": dirty_count,
        "locked": wt["locked"],
        "locked_reason": wt["locked_reason"],
        "prunable": wt["prunable"],
        "missing": not Path(path).exists(),
        "head": wt["head"],
        "main_worktree": main_path,
    }
    entry.update(_commit_facts(repo_path, wt["head"], wt["branch"], wt["detached"]))
    return entry


def enumerate_linked_worktrees(repo_paths):
    """For each repository in `repo_paths`, list every linked worktree via
    `git worktree list --porcelain` -- wherever it lives on disk, including
    worktrees whose folder is gone. Repositories are de-duplicated by git
    common dir (a main checkout and its linked worktree share one list).
    Returns ({path_key: entry}, [error]). A repo that is missing, is not a
    git repo, or whose worktree list cannot be read is recorded as an error,
    never skipped silently. Read-only: never prunes, removes or moves."""
    seen_common, found, errors, seen_err = set(), {}, [], set()

    def _err(repo, why):
        if _path_key(repo) not in seen_err:
            seen_err.add(_path_key(repo))
            errors.append({"repo": str(repo), "error": why})

    for repo in repo_paths:
        if not Path(repo).exists():
            _err(repo, "path does not exist")
            continue
        common_raw = _git_out(repo, "rev-parse", "--path-format=absolute", "--git-common-dir")
        common = _path_key(common_raw) if common_raw else None
        if not common:
            _err(repo, "not a git repository (git rev-parse --git-common-dir failed)")
            continue
        if common in seen_common:
            continue
        seen_common.add(common)
        out = _git_out(repo, "worktree", "list", "--porcelain")
        wts = _parse_worktree_porcelain(out) if out else []
        if not wts:
            _err(repo, "git worktree list --porcelain failed or returned nothing")
            continue
        main_path = wts[0]["path"]
        admin_dirs = _worktree_admin_dirs(common_raw)
        for wt in wts[1:]:
            if wt["bare"]:
                continue
            key = _path_key(wt["path"])
            if key not in found:
                found[key] = _linked_worktree_entry(repo, main_path, wt, admin_dirs, common_raw)
    return found, errors


def discover_clones_by_remote(root=CLONE_ROOT, roster=None):
    """Enumerate every direct child of `root` holding a `.git`, group by
    normalized `origin` remote, and classify each member of a group sharing
    one remote:

    - `managed-build-root` -- path matches MANAGED_BUILD_ROOT_HINTS.
    - `worktree` -- a registered linked worktree (`.git` FILE whose git dir
      differs from the common dir); reported with branch + merge state.
    - `primary` -- first match of: a full clone on `roster` (DEFAULT_REPOS),
      the main worktree owning a linked worktree in the group, else the first
      full clone found.
    - `stray` -- any other full clone (an independent re-clone).

    The folder walk does not recurse past one level. Linked worktrees living
    anywhere else (nested folders, session scratchpads, missing folders) are
    then found by asking every roster repo and every grouped full clone / main
    worktree for `git worktree list --porcelain`; they come back under
    `linked_worktrees` (de-duplicated against the groups above, whose worktree
    entries get the same enriched fields), with `linked_worktrees_total`
    counting both. Report-only: nothing is pruned, removed or moved."""
    root_path = Path(root)
    if not root_path.is_dir():
        return {"error": f"not a directory: {root}"}
    roster_keys = {_path_key(p) for p in (DEFAULT_REPOS if roster is None else roster)}

    by_remote = {}
    unreachable = []
    for child in sorted(root_path.iterdir()):
        if not child.is_dir():
            continue
        if not (child / ".git").exists():
            continue
        remote = _git_remote_origin(child)
        if remote is None:
            unreachable.append(str(child))
            continue
        key = _normalize_remote(remote)
        by_remote.setdefault(key, []).append(str(child))

    groups = []
    for remote, paths in sorted(by_remote.items()):
        if len(paths) < 2:
            continue
        entries = []
        for p in paths:
            entry = {"path": p}
            if any(hint in p.lower() for hint in MANAGED_BUILD_ROOT_HINTS):
                entry["role"] = "managed-build-root"
            elif (Path(p) / ".git").is_file():
                linked = _is_linked_worktree(p)
                if linked:
                    entry["role"] = "worktree"
                    entry.update(_worktree_details(p))
                elif linked is None:
                    # Can't tell worktree from full clone: never guess
                    # `stray`/`primary` for it.
                    entry["role"] = "unknown"
            entries.append(entry)

        full_clones = [e for e in entries if "role" not in e]
        main_keys = {_path_key(e["main_worktree"]) for e in entries
                     if e.get("role") == "worktree" and e.get("main_worktree")}
        primary = (
            next((e for e in full_clones if _path_key(e["path"]) in roster_keys), None)
            or next((e for e in full_clones if _path_key(e["path"]) in main_keys), None)
            or (full_clones[0] if full_clones else None)
        )
        for e in full_clones:
            e["role"] = "primary" if e is primary else "stray"
        classified = [{"path": e.pop("path"), "role": e.pop("role"), **e} for e in entries]
        groups.append({"remote": remote, "clones": classified})

    # Nested worktrees: the home-folder scan above only sees direct children of
    # root, but most worktrees live deeper (ora-worktrees/, <repo>/.claude/
    # worktrees/, session scratchpads under AppData/Local/Temp). Ask every
    # roster repo and every full clone / main worktree in a group for its own
    # worktree list.
    sources = [p for p in (DEFAULT_REPOS if roster is None else roster)]
    for g in groups:
        for c in g["clones"]:
            if c["role"] in ("primary", "stray"):
                sources.append(c["path"])
            if c.get("main_worktree"):
                sources.append(c["main_worktree"])
    all_worktrees, worktree_list_errors = enumerate_linked_worktrees(sources)

    # Dedup against the home-folder scan: any path already listed in a group
    # (worktree, or a managed build root that is itself a registered worktree)
    # is enriched in place and not repeated below.
    in_groups, wt_in_groups = set(), set()
    for g in groups:
        for c in g["clones"]:
            key = _path_key(c["path"])
            in_groups.add(key)
            extra = all_worktrees.get(key)
            if extra:
                wt_in_groups.add(key)
                for k, v in extra.items():
                    if k in ("dirty", "dirty_count"):
                        c[k] = v  # identity-checked value replaces the unchecked one
                    elif k not in ("path", "role", "main_worktree"):
                        c.setdefault(k, v)
            elif c["role"] == "worktree":
                # Not registered with any repo we listed -- still fill the schema.
                wt_in_groups.add(key)
                c.setdefault("detached", c.get("branch") is None)
                # Replace _worktree_details' unchecked `dirty` with the
                # identity-checked pair (top level only: no admin dir known).
                c["dirty"], c["dirty_count"] = _dirty_state(c["path"])
                for k in ("locked", "missing"):
                    c.setdefault(k, False)
                for k in ("locked_reason", "prunable", "last_commit_date"):
                    c.setdefault(k, None)
    linked = sorted((v for k, v in all_worktrees.items() if k not in in_groups),
                    key=lambda e: _path_key(e["path"]))

    return {
        "root": str(root_path),
        "remote_groups_with_duplicates": groups,
        "linked_worktrees": linked,
        "linked_worktrees_total": len(wt_in_groups | set(all_worktrees)),
        "worktree_list_errors": worktree_list_errors,
        "unreachable": unreachable,
    }


def classify(porcelain_line):
    """One `git status --porcelain=v1` line -> (category, path)."""
    status = porcelain_line[:2]
    path = porcelain_line[3:].strip()
    if status == "??":
        is_dir = path.endswith("/")
        norm = path.lower().replace("\\", "/")
        if is_dir:
            dir_part, name = norm.rstrip("/"), ""
        else:
            dir_part, _, name = norm.rpartition("/")
        is_trivial = (any(hint in dir_part + "/" for hint in TRIVIAL_HINTS)
                      or any(hint in name for hint in FILENAME_TRIVIAL_HINTS))
        category = "untracked-trivial" if is_trivial else (
            "untracked-dir" if is_dir else "untracked-file"
        )
    elif status[0] not in (" ", "?"):
        category = "staged"
    else:
        category = "modified-tracked"
    return category, path


def scan_repo(repo_path):
    repo = Path(repo_path)
    if not (repo / ".git").exists():
        return {"repo": str(repo), "error": "not a git repo (no .git)"}

    branch_proc = _run_git(repo, "status", "--porcelain=v1", "--branch")
    if branch_proc is None:
        return {"repo": str(repo), "error": "git status failed (timeout or git not runnable)"}
    if branch_proc.returncode != 0:
        return {"repo": str(repo), "error": branch_proc.stderr.strip()}

    lines = branch_proc.stdout.splitlines()
    branch_line = lines[0] if lines and lines[0].startswith("##") else "## (unknown)"
    entries = []
    for line in lines[1:]:
        if not line.strip():
            continue
        category, path = classify(line)
        entries.append({"category": category, "path": path, "raw": line})

    by_category = {}
    for e in entries:
        by_category.setdefault(e["category"], 0)
        by_category[e["category"]] += 1

    return {
        "repo": str(repo),
        "branch": branch_line.lstrip("#").strip(),
        "dirty_count": len(entries),
        "by_category": by_category,
        "entries": entries,
    }


def _format_worktree(w):
    yn = {True: "yes", False: "no", None: "unknown"}
    dirty = yn[w.get("dirty")]
    if w.get("dirty_count"):
        dirty += f"({w['dirty_count']})"
    line = (f"[worktree] {w['path']}  branch={w.get('branch') or 'DETACHED'}  dirty={dirty}"
            f"  merged={yn[w.get('merged')]} (vs {w.get('merged_against') or '?'})"
            f"  last_commit={w.get('last_commit_date') or '?'}")
    if w.get("upstream_gone"):
        line += "  upstream=gone"
    if w.get("detached") and "head_in_any_ref" in w:
        line += f"  head_in_any_ref={yn[w['head_in_any_ref']]}"
    if w.get("locked"):
        line += f"  LOCKED({w.get('locked_reason') or 'no reason'})"
    if w.get("missing"):
        line += "  FOLDER-MISSING"
    if w.get("prunable"):
        line += f"  PRUNABLE({w['prunable']})"
    return line


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", action="append", dest="repos", default=None,
                         help="Repo path to scan (repeatable). Default: the ORA known set.")
    parser.add_argument("--json", action="store_true", help="Emit JSON instead of a text table.")
    parser.add_argument("--no-clone-discovery", action="store_true",
                         help="Skip the stray-clone-by-remote scan (runs by default alongside the dirty scan).")
    args = parser.parse_args()

    repos = args.repos or DEFAULT_REPOS
    results = [scan_repo(r) for r in repos]
    clone_discovery = None if args.no_clone_discovery else discover_clones_by_remote(roster=repos)

    if args.json:
        print(json.dumps({"dirty_scan": results, "clone_discovery": clone_discovery}, indent=2))
        return

    for r in results:
        print(f"=== {r['repo']} ===")
        if "error" in r:
            print(f"  {r['error']}")
            continue
        print(f"  branch: {r['branch']}")
        print(f"  dirty:  {r['dirty_count']} entr{'y' if r['dirty_count'] == 1 else 'ies'}")
        for cat, count in sorted(r["by_category"].items()):
            print(f"    {cat}: {count}")
        print()

    total = sum(r.get("dirty_count", 0) for r in results)
    print(f"TOTAL across {len(results)} repo(s): {total} dirty entries")
    if total:
        print("Next: attribute + settle before touching anything -- see SKILL.md steps 3-6. "
              "This script does not commit, archive, or delete anything.")

    if clone_discovery is not None:
        print()
        print(f"=== stray-clone discovery ({clone_discovery.get('root', '?')}) ===")
        if "error" in clone_discovery:
            print(f"  {clone_discovery['error']}")
        else:
            groups = clone_discovery["remote_groups_with_duplicates"]
            if not groups:
                print("  no remote shared by 2+ clones -- nothing to flag.")
            for g in groups:
                print(f"  remote: {g['remote']}")
                for c in g["clones"]:
                    if c["role"] == "worktree":
                        line = "    " + _format_worktree(c)
                    else:
                        line = f"    [{c['role']}] {c['path']}"
                    print(line)
            linked = clone_discovery.get("linked_worktrees", [])
            print()
            print(f"=== linked worktrees outside the home-folder scan: {len(linked)}"
                  f" (of {clone_discovery.get('linked_worktrees_total', len(linked))} total;"
                  f" report-only -- nothing pruned, removed or moved) ===")
            for w in linked:
                print("  " + _format_worktree(w))
            for e in clone_discovery.get("worktree_list_errors", []):
                print(f"  WORKTREE-LIST ERROR {e['repo']}: {e['error']}")
            if clone_discovery["unreachable"]:
                print(f"  unreachable (no readable origin remote): {clone_discovery['unreachable']}")


if __name__ == "__main__":
    sys.exit(main())
