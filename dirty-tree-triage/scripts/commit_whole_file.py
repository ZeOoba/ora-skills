#!/usr/bin/env python3
"""Commit whole files, one per commit, without sweeping in anything else.

WHY THIS FILE EXISTS (dirty-tree-triage v1.9, 2026-12-16)
---------------------------------------------------------
Step 5 of the skill named `commit_isolated_replacement()` in
`~/.claude/hooks/lib/isolated_commit.py` as the only commit path. That helper
stages ONE exact text replacement against HEAD. It cannot add a file git has
never seen, and a whole-file sync through it means reconstructing the blob's
line endings by hand. A triage run commits exactly those two shapes: untracked
records (task specs, archive files) and whole files whose entire working-tree
content is the settled state. The 2026-12-16 run had to write a throwaway
script for 17 such commits. This is that script, with its guards tested.

The partial-hunk case (commit one hunk, leave the rest of the same file dirty)
still belongs to `commit_isolated_replacement()`. This script always commits the
file's whole working-tree content.

GUARDS FOR THE WHOLE PLAN, before the first commit (exit 1 on any failure; HEAD,
the staged set, the index file and the working tree are left as they were):
  * plan and snapshot are well-formed JSON of the expected shape;
  * the index holds no staged path;
  * HEAD is on a branch, and that branch is not the default branch: compared
    case-insensitively against main, master and the remote's default name. A
    repo with a remote whose default branch cannot be read is refused;
  * no path is a governance path (see `gated_reason`): the raw spelling AND the
    path it resolves to are both checked. Those go through the isolated-commit
    skill's review gate. The check is here because the paths sit in a plan
    file, where config-write-guard cannot see them: without it this script
    would be a way around that guard;
  * every path is a normalized repo-relative path to a regular file inside the
    repo, listed once;
  * the settlement snapshot (`inspect_dirty.py --snapshot`) is from this repo
    and at least 15 minutes old (--min-minutes can raise that, never lower it);
  * every dirty path is in the snapshot with the same mtime, size and content
    blob id.

GUARDS PER FILE, re-checked immediately before each commit, because an earlier
commit in the run can take minutes (the repo's own hooks) and another session
can act in that time: same branch as validated; index still empty; the file is
still in the snapshot and unmoved. Then `git add -- <path>`, verify the staged
set is exactly that path, and `git commit -F <msg> -- <path>`. The pathspec
commit takes only that path, so a path another session stages in the window is
left staged and is NOT committed. Afterwards the commit is verified to touch
exactly that path and the file to be clean.

On any failure after the add, this script unstages its own path, re-reads the
index, and says truthfully whether the unstage worked. It never unstages
another session's path and never amends or resets a commit.

RESIDUALS, stated rather than hidden:
  * a governance file reachable under another NAME with the same content (a
    hardlink, or a copy) is not detectable from a path; screen plan paths;
  * the last pre-commit check and `git commit` are separate processes. An edit
    or a branch switch landing in the milliseconds between them IS committed.
    Both are detected straight after (the commit's blob is compared with the
    snapshot's, and HEAD's branch is re-read) and reported as a STOP, exit 2;
    the commit is never rolled back;
  * `handoffs/**` and `workflows/**` are claim-class in config-write-guard (they
    need a claim, not a review) and are NOT refused here.

Plan file (JSON):
  {"body": "<approval quote and trailers, appended to every message>",
   "files": [{"path": "<repo-relative>", "subject": "<one-line subject>"}, ...]}

Usage:
  commit_whole_file.py --repo PATH --plan PLAN.json --snapshot SNAP.json [--check]

Exit codes: 0 all committed (or --check passed), 1 refused before any write,
2 stopped part-way (read the STOP line; earlier commits in the run stand).
Stdlib only.
"""
import argparse
import json
import os
import posixpath
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import inspect_dirty as ind  # noqa: E402

GIT_TIMEOUT_S = 600  # a commit can run the repo's own hooks
MIN_MINUTES_FLOOR = ind.MIN_MINUTES_FLOOR
HOOKS_RUNTIME = ("hooks/sessions/", "hooks/state/", "hooks/active-work/")


def _git_write(repo, *args):
    """git call that may write (add, commit, reset). Read-only calls go through
    inspect_dirty._git, which never refreshes the index."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    try:
        proc = subprocess.run(["git", "--literal-pathspecs", "-C", str(repo), *args],
                              capture_output=True, text=True,
                              encoding="utf-8", errors="replace", env=env, timeout=GIT_TIMEOUT_S)
    except (subprocess.TimeoutExpired, OSError) as exc:
        return 1, "", str(exc)
    return proc.returncode, proc.stdout, proc.stderr


class LandedStop(RuntimeError):
    """A stop raised AFTER a commit landed. Carries the sha so the result can
    say truthfully that the commit stands."""

    def __init__(self, sha, message):
        super().__init__(message)
        self.sha = sha


def gated_reason(rel):
    """Why `rel` is a governance path this script will not commit, or None.
    Deliberately broader than config-write-guard (any depth, loose name match):
    a false refusal costs one trip through the isolated-commit skill, a false
    pass commits an unreviewed governance file."""
    norm = posixpath.normpath(str(rel).replace("\\", "/")).lower()
    parts = norm.split("/")
    base = parts[-1]
    if "hooks" in parts[:-1]:
        # Only the three runtime folders directly under the ROOT hooks/ are exempt.
        if not norm.startswith(HOOKS_RUNTIME) or "hooks" in parts[1:-1] \
                or base == "confidential-terms.json":
            return "hooks/**"
    if base.startswith("confidential-"):
        return "confidential roster"
    if base.startswith("settings") and ".json" in base:
        return "settings file"
    if base in ("claude.md", "claude.local.md"):
        return "CLAUDE.md"
    if ".env" in base:
        return "env file"
    if any(p in ("secrets", "credentials", ".githooks", ".husky", ".ssh") for p in parts[:-1]):
        return "secrets, credentials or git-hook folder"
    if "credential" in base or "secret" in base:
        return "credentials or secrets file"
    if base.endswith((".pem", ".key", ".pfx", ".p12")) or base in (
            "id_rsa", "id_ed25519", ".npmrc", ".netrc", ".pypirc"):
        return "key or token file"
    if base in ("scheduled-tasks.json", "scheduled_tasks.json"):
        return "scheduled-task registry"
    return None


def path_problem(repo, rel):
    """Why `rel` cannot be a plan path (spelling, location, governance), or None."""
    if not isinstance(rel, str) or not rel:
        return "path must be a non-empty string"
    full = (Path(repo) / rel).resolve()
    try:
        resolved_rel = full.relative_to(repo).as_posix()
    except ValueError:
        return "outside the repo"
    reason = gated_reason(rel) or gated_reason(resolved_rel)
    if not reason and "hooks" in [p.lower() for p in Path(repo).parts]:
        reason = "the repo itself sits under a hooks/ folder"
    if reason:
        return ("governance path (%s) -- land it through the isolated-commit skill's "
                "review gate, not this script" % reason)
    segs = rel.split("/")
    if ("\\" in rel or ":" in rel or rel.startswith("/") or posixpath.normpath(rel) != rel
            or any(s != s.strip() or s.endswith(".") for s in segs)):
        return ("not a normalized repo-relative path (use forward slashes, no ./ or .., "
                "no trailing dot or space)")
    if resolved_rel.lower() != rel.lower():
        return "resolves to a different path (%s) -- name the real path" % resolved_rel
    if not full.is_file():
        return "not a file (folders and deletions are not handled here; list each file)"
    return None


def shape_problems(plan, snap):
    out = ind.snapshot_problems(snap)
    if not isinstance(plan, dict):
        return out + ["plan is not a JSON object"]
    def encodable(text):
        try:
            text.encode("utf-8")
            return True
        except UnicodeError:
            return False

    body = plan.get("body", "")
    if not isinstance(body, str) or not encodable(body):
        out.append("plan body must be a string of valid text")
    files = plan.get("files")
    if not isinstance(files, list) or not files:
        return out + ["plan lists no files"]
    for i, entry in enumerate(files):
        if not isinstance(entry, dict) or not isinstance(entry.get("path"), str) \
                or not encodable(entry["path"]):
            out.append("plan entry %d: path must be a string of valid text" % i)
            continue
        subject = entry.get("subject")
        if not isinstance(subject, str) or not subject.strip() or "\n" in subject \
                or "\r" in subject or not encodable(subject):
            out.append("%s: subject must be one non-empty line" % entry["path"])
    return out


def current_branch(repo):
    """(branch, problem). problem is None when commits may land on `branch`."""
    # The FULL ref, never --short: with a tag named `main`, --short prints
    # `heads/main` for the branch and a string compare against "main" passes.
    rc, out, _ = ind._git(repo, "symbolic-ref", "-q", "HEAD")
    ref = out.strip()
    if rc != 0 or not ref.startswith("refs/heads/"):
        return None, ("HEAD is detached; commit on a branch (PR-flow repos: a worktree "
                      "branch from origin/main)")
    branch = ref[len("refs/heads/"):]
    defaults = {"main", "master"}
    # Only origin/HEAD itself counts as knowing the remote default. An
    # `origin/main` that merely exists proves nothing when the default is `trunk`.
    rc, out, _ = ind._git(repo, "symbolic-ref", "-q", "refs/remotes/origin/HEAD")
    remote_head = out.strip()
    if rc == 0 and remote_head.startswith("refs/remotes/origin/"):
        defaults.add(remote_head[len("refs/remotes/origin/"):].lower())
    elif ind._git(repo, "remote")[1].strip():
        return branch, ("this repo has a remote but its default branch cannot be read "
                        "(origin/HEAD is not set; `git remote set-head origin -a` sets it), so "
                        "'%s' cannot be shown not to be the default branch" % branch)
    if branch.lower() in defaults:
        return branch, ("on the default branch '%s'; triage commits never land there -- "
                        "use a worktree branch and a PR" % branch)
    return branch, None


def settlement_problem(repo, rel, snap):
    """Why the dirty file `rel` is not settled against `snap`, or None."""
    entry = snap["files"].get(rel)
    if entry is None:
        return ("not in the snapshot -- it was not dirty at the first check, so it has "
                "had no settlement interval")
    try:
        st = (Path(repo) / rel).stat()
    except OSError:
        return "not a file any more"
    blob = ind.blob_ids(repo, [rel]).get(rel)
    if entry.get("is_dir") or ind.file_moved(entry, st.st_mtime, st.st_size, blob):
        return "moved since the snapshot (still being edited) -- leave it and report it"
    if not entry.get("blob") or not blob:
        return ("its content could not be hashed (at the snapshot or now), so it cannot be "
                "shown unchanged -- take a new snapshot once the file is readable")
    return None


def _is_dirty(repo, rel):
    rc, out, err = ind._git(repo, "status", "--porcelain", "--", rel)
    if rc != 0:
        raise RuntimeError("git status failed for %s: %s" % (rel, err.strip()[:300]))
    return bool(out.strip())


def validate(repo, plan, snap, min_minutes, now=None):
    """All pre-write checks. Returns (problems, branch); empty problems = go."""
    now = time.time() if now is None else now
    problems = shape_problems(plan, snap)
    if problems:
        return problems, None
    staged = ind.staged_paths(repo)
    if staged:
        problems.append("index has path(s) already staged by someone else: %s" % staged)
    branch, branch_problem = current_branch(repo)
    if branch_problem:
        problems.append(branch_problem)
    if str(Path(snap["repo"]).resolve()) != repo:
        problems.append("snapshot was taken in a different repo (%s)" % snap["repo"])
    age = (now - snap["taken_at"]) / 60.0
    if not age >= min_minutes:
        problems.append("snapshot is %.1f minutes old; the second settlement check needs "
                        "at least %g" % (age, min_minutes))
    seen = set()
    for entry in plan["files"]:
        rel = entry["path"]
        if rel.lower() in seen:
            problems.append("%s: listed twice" % rel)
            continue
        seen.add(rel.lower())
        problem = path_problem(repo, rel)
        if problem:
            problems.append("%s: %s" % (rel, problem))
            continue
        try:
            if not _is_dirty(repo, rel):
                if ind._git(repo, "ls-files", "--error-unmatch", "--", rel)[0] != 0:
                    problems.append("%s: not tracked and not reported by git status (ignored "
                                    "by .gitignore?) -- this script does not force-add; use "
                                    "`git add -f` deliberately, outside it" % rel)
                continue  # tracked and clean now: skipped at its turn (and re-checked there)
        except RuntimeError as exc:
            problems.append(str(exc))
            continue
        problem = settlement_problem(repo, rel, snap)
        if problem:
            problems.append("%s: %s" % (rel, problem))
    return problems, branch


def _stage(repo, rel):
    rc, _, err = _git_write(repo, "add", "--", rel)
    if rc != 0:
        raise RuntimeError("git add failed for %s: %s" % (rel, err.strip()[:300]))


def _commit(repo, rel, msg_path):
    """Pathspec commit: takes only `rel`, leaves any other staged path staged."""
    return _git_write(repo, "commit", "-q", "-F", msg_path, "--", rel)


def _unstage(repo, rel):
    """Unstage our own path. Returns a sentence saying what is actually true."""
    rc, _, err = _git_write(repo, "reset", "-q", "--", rel)
    try:
        still = rel in ind.staged_paths(repo)
    except RuntimeError:
        still = None
    if still is False:
        return "unstaged it; the index no longer holds it"
    if still is None:
        return ("the index could not be re-read, so whether %s is still staged is UNKNOWN; "
                "check `git diff --cached --name-only` before anything else commits in this "
                "checkout" % rel)
    return ("the unstage did NOT succeed (%s) -- %s is STILL STAGED; run "
            "`git reset -q -- %s` before anything else commits in this checkout"
            % ((err or "exit %d, no error text" % rc).strip()[:200], rel, rel))


def _is_our_commit(repo, rel, before, staged_blob):
    """True only when HEAD is a commit made on top of `before` that touches
    exactly `rel` with the blob we staged. A moved HEAD alone proves nothing:
    another session can commit in the same window."""
    rc, out, _ = ind._git(repo, "rev-parse", "--verify", "-q", "HEAD^")
    parent = out.strip() if rc == 0 else None
    if parent != before:
        return False
    rc, out, _ = ind._git(repo, "diff-tree", "--root", "--no-commit-id", "--name-only",
                          "-r", "-z", "HEAD")
    if rc != 0 or [p for p in out.split("\0") if p] != [rel]:
        return False
    rc, out, _ = ind._git(repo, "rev-parse", "--verify", "-q", "HEAD:" + rel)
    return rc == 0 and out.strip() == staged_blob


def commit_one(repo, rel, subject, body, snap, branch):
    """Re-check, stage and commit `rel` alone. Returns the new sha, or None when
    the file is already clean. Raises RuntimeError on a stop; the message says
    whether our path was left staged."""
    now_branch, branch_problem = current_branch(repo)
    if branch_problem or now_branch != branch:
        raise RuntimeError("branch changed since validation (was %s, now %s%s); nothing "
                           "staged for %s" % (branch, now_branch,
                                              ": " + branch_problem if branch_problem else "", rel))
    if not _is_dirty(repo, rel):
        return None
    staged = ind.staged_paths(repo)
    if staged:
        raise RuntimeError("index not empty before %s: %s" % (rel, staged))
    problem = settlement_problem(repo, rel, snap)
    if problem:
        raise RuntimeError("%s: %s; nothing staged for it" % (rel, problem))

    _stage(repo, rel)
    msg_path = None
    try:
        staged = ind.staged_paths(repo)
        if staged != [rel]:
            raise RuntimeError("staged set is %s, expected only %s" % (staged, rel))
        # What git actually staged (after autocrlf / .gitattributes conversion).
        rc, out, _ = ind._git(repo, "ls-files", "-s", "-z", "--", rel)
        fields = out.split("\0")[0].split()
        if rc != 0 or len(fields) < 2:
            raise RuntimeError("could not read the staged blob for %s" % rel)
        staged_blob = fields[1]
        fd, msg_path = tempfile.mkstemp(prefix="commit-whole-file-", suffix=".txt")
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(subject.strip() + "\n")
            if body.strip():
                f.write("\n" + body.strip() + "\n")
        before = ind.head_sha(repo)
        rc, out, err = _commit(repo, rel, msg_path)
        if rc != 0 and not _is_our_commit(repo, rel, before, staged_blob):
            now_head = ind.head_sha(repo)
            moved = ("" if now_head == before else
                     "; HEAD was moved to %s by someone else during the attempt, that is NOT "
                     "this file's commit" % now_head)
            raise RuntimeError("git commit failed for %s (exit %d): %s%s"
                               % (rel, rc, (err or out).strip()[:600] or "no output", moved))
        commit_rc = rc
    except BaseException as exc:  # anything after the add, Ctrl-C included: never leave our path staged silently
        note = _unstage(repo, rel)
        if not isinstance(exc, Exception):
            print("INTERRUPTED after staging %s -- %s" % (rel, note))
            raise
        raise RuntimeError("%s: %s -- %s" % (type(exc).__name__, exc, note))
    finally:
        if msg_path:
            try:
                os.unlink(msg_path)
            except OSError:
                pass

    sha = ind.head_sha(repo)
    if sha == before:
        raise RuntimeError("git commit reported success for %s but HEAD did not move -- %s"
                           % (rel, _unstage(repo, rel)))
    if commit_rc != 0:
        raise LandedStop(sha, "git commit exited %d for %s (a hook timed out or failed after "
                              "the commit was written) but HEAD moved to %s; the commit stands "
                              "-- check it before going on" % (commit_rc, rel, sha))
    after_branch, _ = current_branch(repo)
    if after_branch != branch:
        raise LandedStop(sha, "commit %s for %s landed while HEAD was on %s, not the validated "
                           "branch %s (the branch was switched during the commit) -- investigate "
                           "it now; the commit stands, it was not rolled back"
                           % (sha, rel, after_branch, branch))
    rc, out, _ = ind._git(repo, "diff-tree", "--root", "--no-commit-id", "--name-only",
                          "-r", "-z", "HEAD")
    touched = [p for p in out.split("\0") if p]
    if touched != [rel]:
        raise LandedStop(sha, "commit %s touched %s, expected only %s -- investigate it now "
                              "(the commit stands, it was not rolled back)" % (sha, touched, rel))
    # Compare with what was STAGED (same conversion as the commit), not with the
    # snapshot's raw-bytes id: those differ for any file git converts.
    rc, out, _ = ind._git(repo, "rev-parse", "--verify", "-q", "HEAD:" + rel)
    if rc != 0 or out.strip() != staged_blob:
        raise LandedStop(sha, "commit %s holds content for %s that differs from what was "
                              "staged; the commit stands" % (sha, rel))
    if _is_dirty(repo, rel):
        raise LandedStop(sha, "%s is still dirty after commit %s (edited during the commit); "
                              "the commit stands" % (rel, sha))
    problem = settlement_problem(repo, rel, snap)
    if problem:
        raise LandedStop(sha, "%s: after commit %s the file no longer matches the settled "
                              "snapshot (edited around the commit): %s; the commit stands"
                              % (rel, sha, problem))
    return sha


def main(argv=None):
    ap = argparse.ArgumentParser(description="Commit whole files, one per commit, guarded.")
    ap.add_argument("--repo", required=True)
    ap.add_argument("--plan", required=True, help="JSON: {body, files:[{path, subject}]}")
    ap.add_argument("--snapshot", required=True,
                    help="settlement snapshot from inspect_dirty.py --snapshot")
    ap.add_argument("--min-minutes", type=ind.min_minutes_arg, default=float(MIN_MINUTES_FLOOR))
    ap.add_argument("--check", action="store_true", help="run every guard, write nothing")

    result = {"verdict": None, "committed": [], "skipped": [], "problems": []}
    ind.utf8_stdout()

    def finish(verdict, code):
        result["verdict"] = verdict
        print("RESULT_JSON=" + json.dumps(result))
        return code

    def refuse(problems):
        result["problems"] = list(problems)
        for p in problems:
            print("REFUSED: " + p)
        print("Nothing was staged or committed.")
        return finish("REFUSED", 1)

    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        if exc.code in (0, None):
            raise
        return refuse(["bad arguments (see the usage message above)"])

    try:
        repo = ind.toplevel(args.repo)
        plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
        snap = json.loads(Path(args.snapshot).read_text(encoding="utf-8"))
        problems, branch = validate(repo, plan, snap, args.min_minutes)
    except Exception as exc:  # nothing has been written yet: any failure here is a refusal
        return refuse(["%s: %s" % (type(exc).__name__, exc)])
    if problems:
        return refuse(problems)

    files = plan["files"]
    body = plan.get("body", "")
    if args.check:
        print("CHECK OK: %d file(s) pass every guard on branch %s; nothing written."
              % (len(files), branch))
        return finish("CHECK_OK", 0)

    for entry in files:
        rel = entry["path"]
        try:
            sha = commit_one(repo, rel, entry["subject"], body, snap, branch)
        except KeyboardInterrupt:
            result["problems"].append("interrupted while committing %s" % rel)
            print("STOP: interrupted while committing %s (see the INTERRUPTED line, if any, "
                  "for whether it was unstaged)" % rel)
            return finish("STOPPED", 2)
        except Exception as exc:
            result["problems"].append(str(exc))
            if isinstance(exc, LandedStop):
                result["committed"].append({"path": rel, "sha": exc.sha, "stopped_after": True})
            print("STOP: %s" % exc)
            print("%d commit(s) landed in this run, including any named in the STOP line."
                  % len(result["committed"]))
            return finish("STOPPED", 2)
        if sha is None:
            result["skipped"].append(rel)
            print("SKIPPED (already clean): %s" % rel)
        else:
            result["committed"].append({"path": rel, "sha": sha})
            print("committed %s  %s" % (sha[:8], rel))
    print("done: %d commit(s), %d skipped" % (len(result["committed"]), len(result["skipped"])))
    return finish("COMMITTED", 0)


if __name__ == "__main__":
    sys.exit(main())
