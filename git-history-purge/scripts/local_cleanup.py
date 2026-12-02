"""Find local copies that still hold purged ("old") history and print the manual Step 6 commands for them.

  python -I local_cleanup.py changed <purged.git> <backup.git> [<backup2.git> ...] --out <old-commits.txt>
  python -I local_cleanup.py inventory <repo> <old-commits.txt> --out <inv.json> [--archive <dir>] [--clone-url <url>]
                                       [--hooks-path <value>]
  python -I local_cleanup.py overlap <repo> <old-commits.txt>
  python -I local_cleanup.py check-unchanged <repo> <digest> [--archive <dir>]
  python -I local_cleanup.py check-new-clone <repo> <inv.json> <digest> [--config | --ignored]

Paths are resolved against the current directory (a relative local remote.origin.url against <repo>, as git
does). Nothing here moves, deletes or writes into a checkout. Output is UTF-8 whatever the console code page.

"Old history" = reaches a commit the purge CHANGED or DROPPED (in any backup, not in the purged copy). A clean
first commit keeps its SHA, so branches sharing only that root are NOT old; neither is an orphan branch.

changed    writes the sorted old set (exit 1 if empty: the file then holds only a "0 commits" marker, the one
           empty form accepted; an empty or malformed file is refused, exit 2) and <out>.objects, the
           changed/dropped blobs, trees and tag objects, read by inventory and overlap.
inventory  READ-ONLY. Classifies every worktree, ref and stash entry OLD or KEPT, names each worktree's ignored
           paths exactly as git reports them, and refuses (exit 2, a REFUSED line each with the manual fix)
           every layout the Step 6 procedure does not cover (also objects/info/alternates, and a push target
           naming a remote the new clone will not have). It refuses an existing --out file (one per clone and
           run: <B>/inv-<n>.json) and writes --out only when nothing is refused. With --archive (an absent
           folder outside every worktree, on the same volume) it also reads the purged remote's ref names (git
           ls-remote; a carried ref whose name conflicts with one git clone makes is refused) and prints the
           Step 6 commands built from this inventory: the digest re-check, the moves into the archive (each
           refused when its destination exists), `git clone` (recording the refs it made in
           <archive>/clone-refs.txt), the info/exclude and info/attributes copies, the remotes (every url entry,
           origin's set back as configured), the push-URL freeze, one fetch per kept ref and the kept stash entries
           (no carried key set yet), the keys that shape checked-out files, the main checkout, the kept worktrees
           (each: add, its shaping keys, its checkout), every other carried key, a copy of the default-path
           .git/hooks, the config check, then Undo A (stopped in 6.3) and Undo B (git clone ran). It runs none of
           them. --clone-url defaults to the first url of origin, or of the first remote when there is no origin (git
           clone names its remote after it) and must be the PURGED remote; one that serves other refs than that url
           is refused. The purged remote is read outside the checkout, as the clone line reads it: the global and
           system config plus the checkout's local transport keys (url.*, http.*, https.*, credential.*, ssh.*,
           core.sshCommand/askpass/gitProxy, remote.<lead>.proxy/vcs), which the clone line sets with `git clone
           --config` (in effect for its fetch; written to the new clone's config, so 6.4 does not set them again),
           and remote.<lead>.uploadpack, which it passes as `git clone -u` (clone ignores the key; 6.4 sets it).
           The url is read as the remote <lead>, as the clone fetches it. Refused: a url that read cannot reach, or
           one it reads with other refs than the checkout's own `git ls-remote <lead>` (a key the clone line cannot
           set decides it: a main-worktree config.worktree key, a key holding '=', protocol.*,
           remote.<lead>.proxyAuthMethod), and an archive path a url.*.insteadOf rewrites. Nothing printed writes
           the global or system config. Every printed git invocation and every python restore (REFUSED fixes too)
           starts with MSYS2_ARG_CONV_EXCL='*': Git Bash then passes an argument starting with '/' (a config value
           /tmp/notes, x=/y) unchanged. The lines calling this script (check-unchanged, check-new-clone) are not
           prefixed: they pass only absolute C:/ paths, a digest and flags. The printed lines run in Git Bash's bash
           on Windows (Git for Windows' dash ignores the prefix and converts such an argument); dash only on Linux.
           Backslashes are printed as they are (bash and dash keep them from a pasted line or a script file); the
           interpreter path is printed with forward slashes.
           Local config (and each kept worktree's config.worktree): every key is set again by those lines, written
           by git clone, left in the archive with its OLD branch, or carried by a config line with every value in
           order; what none of that can carry is refused (include.*, core.worktree, other extensions, sparse
           checkout, a key without '=', a path inside the checkout, a core.hooksPath --hooks-path did not confirm,
           a key or value holding a newline, CR or other control character: its fix saves the values into a file
           named after the key and its scope, never one another key's fix names, with a record of the key's scope
           and name beside it, and sets them back with Python, which takes the key from that record; a key or value
           that is not valid UTF-8, with or without a control character: saved and typed back by hand, a key whose
           name cannot be printed through `git config --edit`; a credential.* or http.* variable whose entries the
           printed lines would leave in another order than the file's, as git reads one variable's entries, generic
           and URL-specific, as one list: its keys interleave, or a section comes first in the new clone that comes
           later in the file). A lead remote whose name holds '=' is refused (git -c and --config split at it).
           With --archive, every control-character save of this checkout's keys in <B> (the folder holding the
           archive) is listed, and its restore printed as a Step 6 line before the config check, which expects it.
overlap    old commits (and listed old objects) in the object store: exit 0 when 0, else 1.
check-unchanged  READ-ONLY. Exit 0 when the checkout's worktrees, refs, stash entries and uncommitted files
           still match the digest inventory printed, else 1 (the first 6.3 line). Exit 2 when the --archive
           folder already exists (another clone's Step 6 uses it).
check-new-clone  READ-ONLY. Exit 0 when <repo> is the new clone as the 6.4 lines leave it (any stop point): only
           carried refs, the refs git clone made, kept stash entries and kept worktrees; nothing committed (a
           HEAD reflog holds only what 6.4 checked out), added or edited; no untracked file; an ignored file
           only when byte-identical to its archived copy (item 5); else 1. Undo B runs it before setting the
           new clone aside. Exit 2 when <inv.json> is not the one the undo was printed with, or when
           <archive>/clone-refs.txt is missing (cannot verify). An ignored __pycache__/*.pyc is accepted (a
           Python hook leaves it). --config (the last 6.4 line): compares only the local config and kept
           worktrees' config.worktree with what the 6.4 lines set (each credential.* / http.* variable's entries in
           the checkout's order; a saved key restored, or, one typed back by hand, unset or as saved); exit 1 on any
           difference. --ignored (item 6,
           after the hook check): prints one line per ignored file that is not its archived copy, restoring it from
           the archive or moving it into <archive>/item6-aside/ (exit 1 when it prints any; run them, then again).
           Files a failed 6.4 checkout wrote (no index yet, same content as the commit it checks out) are accepted.

inventory, check-unchanged and check-new-clone refuse (exit 2) when this file is inside <repo> or one of its
worktrees: the printed lines call it by its absolute path, and 6.3 moves that path. Run a copy of scripts/ from
outside every checkout.

Prints counts, ref names and paths only, never file contents.
Exit codes: 0 ok, 1 work left/found, 2 bad input or REFUSED.
"""
import argparse
import codecs
import filecmp
import hashlib
import json
import os
import pathlib
import re
import shlex
import subprocess
import sys
import tempfile
import time

SHA_RE = re.compile(r"^[0-9a-f]{40}([0-9a-f]{24})?$")
DIGEST_RE = re.compile(r"^[0-9a-f]{20}$")
BUSY = ("rebase-merge", "rebase-apply", "MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "BISECT_LOG", "BISECT_START",
        "sequencer")
PER_WORKTREE = ("refs/worktree/", "refs/bisect/", "refs/rewritten/")
ZERO_MARK = "# local_cleanup changed: 0 commits"     # the only empty old-commits file inventory accepts
FROZEN = "DISABLED-history-purge-new-clone"          # the new clone's pushurl (its clone line sets it): its identity
BEGIN, END = "# --- Step 6 commands (printed, not run) ---", "# --- end ---"
UNDO_A = "# --- Undo A: you stopped in 6.3 (git clone has not run) ---"
UNDO_B = "# --- Undo B: git clone has run (6.4 started); only before anyone works in the new clone ---"
MSG_A = "Undo A refused: git clone has run (the checkout path is the new clone); run Undo B"
MSG_B1 = "Undo B refused: the archived checkout is missing"
MSG_B2 = "Undo B refused: the checkout path is not the new clone (remote.%s.pushurl is not " + FROZEN + ")"
MSG_B3 = "Undo B refused: it already set the new clone aside (new-clone-aside/repo); run Undo A"
MSG_OWNER = "Undo A refused: this archive belongs to another checkout (its checkout.txt names another path)"
MSG_DST = "Step 6 stopped: the destination exists (another clone's archive?); this line moved nothing"
MSG_TAKEN = ("Undo stopped: a folder's original place was taken again after it was set aside; stop the writer "
             "(SKILL.md Step 6 item 1), then run this undo again")
NOCONV = "MSYS2_ARG_CONV_EXCL='*' "                  # R14-04: Git Bash (MSYS) would turn an argument starting with
                                                     # `/` (also x=/..., !/...) into a Windows path before git sees it
CLONE_REFS = "clone-refs.txt"                        # <archive>/clone-refs.txt: every ref git clone made, as made
OWNER = "checkout.txt"                               # <archive>/checkout.txt: the checkout path this archive holds


class Refuse(Exception):
    """Bad input: exit 2, nothing changed."""


def git(repo, *args, check=True, stdin=None):
    # core.fsmonitor=false: a status here never starts the fsmonitor daemon, which would hold the folder 6.3 moves
    r = subprocess.run(["git", "--no-optional-locks", "-C", repo, "-c", "core.quotepath=false", "-c",
                        "core.fsmonitor=false"] + list(args),
                       capture_output=True, input=None if stdin is None else stdin.encode("utf-8", "surrogateescape"))
    r.stdout = r.stdout.decode("utf-8", "surrogateescape")
    r.stderr = r.stderr.decode("utf-8", "replace")
    if check and r.returncode != 0:
        raise subprocess.CalledProcessError(r.returncode, ["git"] + list(args)[:2], r.stdout, r.stderr)
    return r


def out(repo, *args):
    return git(repo, *args).stdout


def norm(path):
    return os.path.normcase(os.path.normpath(os.path.abspath(path)))


def inside(path, folder):
    return norm(path).startswith(norm(folder) + os.sep)


def require_repo(path):
    if not os.path.isdir(path) or git(path, "rev-parse", "--git-dir", check=False).returncode != 0:
        raise Refuse("not a git repository: %s" % path)


def rev_list_all(repo):
    return set(out(repo, "rev-list", "--all").split())


def objects_all(repo):
    """Every object (commit, tree, blob, tag) reachable from any ref."""
    return {l.split(" ", 1)[0] for l in out(repo, "rev-list", "--objects", "--all").splitlines() if l}


def objects_of(repo, shas):
    """Every object reachable from the given objects."""
    stdin = "".join(sha + "\n" for sha in shas)
    listing = git(repo, "rev-list", "--objects", "--stdin", stdin=stdin).stdout if shas else ""
    return {l.split(" ", 1)[0] for l in listing.splitlines() if l}


def read_shas(path, what, allow_empty):
    with open(path, encoding="ascii", errors="replace") as fh:
        lines = [l.strip() for l in fh if l.strip()]
    shas = [l for l in lines if l != ZERO_MARK]
    bad = [s for s in shas if not SHA_RE.match(s)]
    if bad or (not shas and not allow_empty and ZERO_MARK not in lines):
        raise Refuse("%s file is empty or has %d malformed line(s)" % (what, len(bad)))
    return set(shas)


def read_old(path):
    if not os.path.isfile(path):
        raise Refuse("old-commits file not found: %s" % path)
    return read_shas(path, "old-commits", False)


def read_old_objects(old_path):
    """<old-commits>.objects (changed/dropped blobs, trees, tags) or an empty set when absent."""
    path = old_path + ".objects"
    return read_shas(path, "old-objects", True) if os.path.isfile(path) else set()


def index_only(xy):
    """Index differs from BOTH HEAD and the work tree (MM, AM, RM, MD, AD ...)."""
    return len(xy) == 2 and xy[0] not in " ?!" and xy[1] != " "


class OldTest:
    """Called with a commit: does it reach an old commit? .ref(...): is a ref old history?"""

    def __init__(self, repo, old, objs=frozenset()):
        self.repo, self.old, self.objs, self.cache = repo, old, objs, {}

    def __call__(self, sha):
        if sha not in self.cache:
            r = git(self.repo, "rev-list", sha, check=False)
            self.cache[sha] = r.returncode == 0 and not self.old.isdisjoint(r.stdout.split())
        return self.cache[sha]

    def ref(self, sha, commit, peeled):
        """A ref (object sha, peeled commit or None, peeled object) is old history."""
        if commit:
            return self(commit) or sha in self.objs
        return sha in self.objs or peeled in self.objs


def ref_kind(name):
    parts = name.split("/")
    if name.startswith(PER_WORKTREE):
        return "worktree"
    if len(parts) >= 3 and parts[1] in ("heads", "remotes", "tags", "notes", "original"):
        return parts[1]
    return "other"


def list_refs(repo):
    """[(name, object sha, peeled commit or None, symref target or '', peeled object sha)]."""
    fmt = "%(refname)%00%(objectname)%00%(objecttype)%00%(symref)%00%(*objectname)"
    rows = []
    for line in out(repo, "for-each-ref", "--format=" + fmt).splitlines():
        if not line:
            continue
        name, sha, typ, symref, peeled = line.split("\0")
        commit, peeled = (sha if typ == "commit" else None), (peeled or sha)
        if typ == "tag":
            r = git(repo, "rev-parse", "--verify", "-q", sha + "^{}", check=False)
            peeled = r.stdout.strip() if r.returncode == 0 else peeled
            r = git(repo, "rev-parse", "--verify", "-q", sha + "^{commit}", check=False)
            commit = r.stdout.strip() if r.returncode == 0 else None
        rows.append((name, sha, commit, symref, peeled))
    return rows


def stash_entries(repo):
    """[(sha, message)] newest first."""
    if git(repo, "rev-parse", "--verify", "-q", "refs/stash", check=False).returncode != 0:
        return []
    rows = out(repo, "reflog", "show", "--format=%H%x00%gs", "refs/stash", "--").splitlines()
    return [tuple(l.split("\0", 1)) for l in rows if l]


def common_dir(repo):
    d = out(repo, "rev-parse", "--git-common-dir").strip()
    return os.path.abspath(d if os.path.isabs(d) else os.path.join(repo, d))


def unquote_c(text):
    """git C-quotes a porcelain value holding a tab, newline, quote or backslash ("a\\tb"); return it as stored."""
    if len(text) < 2 or text[0] != '"' or text[-1] != '"':
        return text
    raw = codecs.escape_decode(text[1:-1].encode("utf-8", "surrogateescape"))[0]
    return raw.decode("utf-8", "surrogateescape")


def list_worktrees(repo):
    blocks, cur = [], None
    for line in out(repo, "worktree", "list", "--porcelain").splitlines():
        if line.startswith("worktree "):
            cur = {"path": os.path.normpath(line[9:]), "head": None, "branch": None, "detached": False, "bare": False,
                   "locked": False, "lock_reason": "", "prunable": False}
            blocks.append(cur)
        elif cur is None or not line:
            continue
        elif line.startswith("HEAD "):
            cur["head"] = line[5:]
        elif line.startswith("branch "):
            cur["branch"] = line[7:]
        elif line == "detached":
            cur["detached"] = True
        elif line == "bare":
            cur["bare"] = True
        elif line.startswith("locked"):
            cur["locked"], cur["lock_reason"] = True, unquote_c(line[7:])
        elif line.startswith("prunable"):
            cur["prunable"] = True
    for i, w in enumerate(blocks):
        w["main"] = i == 0
    return blocks


# ---------------------------------------------------------------- inventory

def submodules(path):
    """Paths of the initialised submodules (gitlinks whose folder holds a .git) in the worktree at path."""
    found = []
    for entry in filter(None, out(path, "ls-files", "-s", "-z").split("\0")):
        meta, rel = entry.split("\t", 1)
        if meta.startswith("160000 ") and os.path.exists(os.path.join(path, rel, ".git")):
            found.append(rel)
    return found


def hidden_changes(path):
    """Tracked files marked skip-worktree or assume-unchanged whose work-tree file differs from the index
    (git status hides them; a sparse checkout's absent files are not changes)."""
    rows = []
    for entry in filter(None, out(path, "ls-files", "-v", "-s", "-z").split("\0")):
        meta, rel = entry.split("\t", 1)
        tag, mode, sha = meta.split(" ")[:3]
        if (tag == "S" or tag.islower()) and mode != "160000" and os.path.isfile(os.path.join(path, rel)):
            rows.append((rel, sha))
    if not rows:
        return []
    hashed = git(path, "hash-object", "--stdin-paths", stdin="".join(rel + "\n" for rel, _s in rows)).stdout.split()
    return [rel for (rel, sha), h in zip(rows, hashed) if h != sha]


def ignored_names(path, worktrees):
    """Ignored paths exactly as git reports them ('dir/' or 'file'), never one that is or holds a worktree."""
    names = []
    for x in git(path, "ls-files", "-o", "-i", "--exclude-standard", "--directory", "-z").stdout.split("\0"):
        full = os.path.join(path, x.rstrip("/"))
        if x and not any(norm(w) == norm(full) or inside(w, full) for w in worktrees):
            names.append(x)
    return names


def worktree_state(path, worktrees=()):
    """modified / untracked / staged-only / hidden (skip-worktree, assume-unchanged) paths, operations in
    progress, initialised submodules and ignored paths."""
    st = {"modified": [], "untracked": [], "staged_only": []}
    raw = git(path, "status", "--porcelain=v1", "-uall", "-z").stdout.split("\0")
    i = 0
    while i < len(raw):
        item = raw[i]
        i += 1
        if len(item) < 4:
            continue
        xy, rel = item[:2], item[3:]
        if xy[0] in "RC":
            i += 1                                           # skip the rename/copy source path
        if xy == "??":                                       # a nested worktree is refused as such, not here
            st["untracked"] += [] if any(norm(w) == norm(os.path.join(path, rel)) for w in worktrees) else [rel]
        elif index_only(xy):
            st["staged_only"].append(rel)
        else:
            st["modified"].append(rel)
    g = out(path, "rev-parse", "--absolute-git-dir").strip()
    st["busy"] = [n for n in BUSY if os.path.exists(os.path.join(g, n))]
    st["submodules"] = submodules(path)
    st["own_refs"] = out(path, "for-each-ref", "--format=%(refname)", *[p.rstrip("/") for p in PER_WORKTREE]).split()
    st["hidden"] = hidden_changes(path)
    st["ignored"] = ignored_names(path, worktrees)
    return st


FIXES = {
    "modified": "commit it on a kept branch, or `git stash` it",
    "hidden": "`git update-index --no-skip-worktree <file>`, then `git update-index --no-assume-unchanged <file>`, "
              "then commit or `git stash` it",
    "untracked": "commit it, `git stash -u` it, or move the files out of the checkout",
    "staged-only": "commit the staged version, or unstage it",
    "in progress": "finish or abort it there: `git <op> --continue` or `git <op> --abort` (<op> = rebase, merge, "
                   "cherry-pick or revert), or `git bisect reset`",
    "missing": "restore the folder, or `git worktree prune` it yourself first",
    "unborn": "commit on it there (`git commit --allow-empty -m start`), or switch to a branch with commits",
    "nested": "`git worktree move -f -f <path> <new path outside every worktree>` (keeps a lock and its reason)",
    "main nested": "move the main folder out of it (`mv <main> <new path outside every worktree>`), run "
                   "`git worktree repair` in the moved folder, then run inventory on the new path",
    "submodule": "in each, push every commit and commit or drop every change, then `git submodule deinit <sub>` "
                 "(it refuses while the submodule has changes; its repository moves to the archive); after Step 6, "
                 "`git submodule update --init`",
    "per-worktree": "in that worktree, `git branch <name> <ref>`, then `git update-ref -d <ref>`",
    "unreached": "name it: `git branch <name>` in that worktree",
    "purged": "re-point it onto its rewritten counterpart (SKILL.md Step 6 item 0b), or rebuild it without that "
              "content (`git update-ref <ref> <new> <old>`); the old tip stays in its reflog in the archive",
    "name conflict": "rename the carried ref: `git branch -m <old> <new>` (a tag: `git tag <new> <old>`, then "
                     "`git tag -d <old>`)",
    "alternates": "`git repack -a -d` (copies every borrowed object into this repository), then move the file out: "
                  "`mv .git/objects/info/alternates <B>/alternates-<n>`; `git fsck` must then pass",
    "push target": "point it at a remote this checkout has (`git config <key> origin`), or `git config --unset <key>`; "
                   "a URL value is recorded and unset by the Step 0 freeze block, and item 8 puts it back",
    "worktree hooks":"in that worktree, `git config --worktree --unset core.hooksPath` (the shared core.hooksPath "
                      "then applies there, as install_hooks.py requires; after the move it names the archive's hooks)",
    "config include": "copy the settings the included file holds into this checkout's own config (`git config "
                      "--local <name> <value>` for each), then `git config --local --unset-all <key>`",
    "config worktree": "`git config --local --unset-all core.worktree` (the main worktree is the folder that holds "
                       ".git)",
    "config extension": "`git config --local --unset-all <key>` if nothing needs it; the clone line does not write "
                        "that "
                        "repository format extension, so Step 6 cannot carry it",
    "config sparse": "`git sparse-checkout disable` there (every file comes back; after Step 6 run `git "
                     "sparse-checkout set` again in the new clone): its patterns live under .git, which the new clone "
                     "does not have",
    "config valueless": "give it a value: `git config --local --replace-all <key> true` (a key written without `=` "
                        "reads as true)",
    "config path": "the new clone has no copy of a file under the checkout (its .git, an ignored file): copy it to a "
                   "folder outside every checkout, then `git config --local --replace-all <key> <new path>`, or "
                   "`git config --local --unset-all <key>`",
    "config interleaved": "regroup them by hand: in `git config --local --edit` (a config.worktree: `git config "
                          "--worktree --edit`) put each key's entries together and each section's keys in one block, "
                          "the sections in the order their entries are read, in an order that gives the same "
                          "result (`git credential fill`; `git config --get-urlmatch <section>.<name> <url>`), then "
                          "run inventory again",
    "remote name": "rename it to a name without `=`: `git remote rename -- <old> <new>` (it moves the remote's url, "
                   "pushurl and fetch keys and the branches' remote), then in <B>/pushurls-before-<clone>.txt change "
                   "each `remote.<old>.` to `remote.<new>.` (item 8 puts those values back), and run inventory again",
    "save record": "write the record its save line writes since v2.4.10, by hand, in the folder of the key it saved: "
                   "`printf '%s\\n%s' <--local or --worktree> <key> > <file>.key` (a save of another clone's key: "
                   "write it there, or move both files into a folder of their own), then run inventory again",
    "save twice": "keep the save holding the values the key must get back, and move the other one and its record "
                  "out of <B> (`mv <file> <file>.key <B>/saves-aside-<n>/`, after `mkdir -p <B>/saves-aside-<n>`), "
                  "then run inventory again",
    "config hooks git dir": "copy that folder outside every checkout (`cp -rp <dir> <B>/hooks-<n>`), then `git config "
                            "--local core.hooksPath <B>/hooks-<n>` and run inventory again with `--hooks-path "
                            "<B>/hooks-<n>`: the new clone has no copy of a folder under .git",
}
FIXES = {k: v.replace("`git ", "`" + NOCONV + "git ") for k, v in FIXES.items()}   # R15-06: as every printed git line
HOOKS_CONFIRM = ("confirm that folder holds the hooks this checkout must run (its pre-push hook too), then run "
                 "inventory again with `--hooks-path %s`: 6.4 sets core.hooksPath again in the new clone, and item 6 "
                 "must show its pre-push hook running")


def refusal(path, problem, key, fix=None):
    return {"path": path, "problem": problem, "fix": fix or FIXES[key]}


def refusals_for(w):
    rows, path = [], w["path"]

    def add(problem, items, key):
        rows.append(refusal(path, "%s (%d): %s" % (problem, len(items), ", ".join(items[:5])), key))
    if w["busy"]:
        add("operation in progress", w["busy"], "in progress")
    if w["old"]:
        return rows                                          # stays intact in the archive
    if w["modified"]:
        add("modified files", w["modified"], "modified")
    if w["untracked"]:
        add("untracked files", w["untracked"], "untracked")
    if w["staged_only"]:
        add("staged-only content", w["staged_only"], "staged-only")
    if w["hidden"]:
        add("local changes hidden by skip-worktree / assume-unchanged", w["hidden"], "hidden")
    if w["submodules"]:
        add("initialised submodule(s)", w["submodules"], "submodule")
    if w["own_refs"]:
        add("per-worktree ref(s)", w["own_refs"], "per-worktree")
    return rows


def config_entries(repo, pattern):
    """[[key, value]] of the checkout's own (local) config matching pattern; a global remote is the new clone's too."""
    r = git(repo, "config", "--local", "-z", "--get-regexp", pattern, check=False)
    return [list(e.split("\n", 1)) if "\n" in e else [e, ""] for e in r.stdout.split("\0") if e]


def config_list(path, scope="--local"):
    """[[key, value or None]] in file order: the checkout's own config (--local), or a worktree's config.worktree
    (--worktree). None: a key written without `=` (reads as true)."""
    r = git(path, "config", scope, "--list", "-z", check=False)
    return [e.split("\n", 1) if "\n" in e else [e, None] for e in r.stdout.split("\0") if e]


def config_flag(repo, key):
    return git(repo, "config", "--type=bool", "--get", key, check=False).stdout.strip() == "true"


def grouped(entries):
    """{key: [values]} in the order each key first appears (git keeps a key's values in file order)."""
    keys = {}
    for k, v in entries:
        keys.setdefault(k, []).append(v)
    return keys


DEFAULT_FETCH = "+refs/heads/*:refs/remotes/%s/*"   # what git clone / git remote add write for remote.<r>.fetch
CLONE_OWNED = ("core.repositoryformatversion", "core.bare", "extensions.objectformat", "extensions.refstorage")
CLONE_PROBED = ("core.filemode", "core.symlinks", "core.ignorecase", "core.precomposeunicode", "core.logallrefupdates")
LATE = ("core.hookspath", "core.fsmonitor")          # set after the last fetch, checkout and worktree add (no hook or
                                                     # fsmonitor daemon runs during 6.4)
# R12-01/05/06: carried config must not change what 6.4 fetches or checks out. Only keys whose purpose is to shape the
# checked-out files are set before a checkout (group 2); every other carried key (submodule.*, protocol.*, fetch.*,
# url.*, remote and branch extras, user.*, ...) is set after the last fetch and checkout. extensions.worktreeConfig
# is here because `git config --worktree` (a worktree's shaping keys, before its checkout) needs it.
SHAPING = ("core.autocrlf", "core.eol", "core.safecrlf", "core.symlinks", "core.filemode", "core.ignorecase",
           "core.precomposeunicode", "core.longpaths", "core.protectntfs", "core.protecthfs",
           "core.checkroundtripencoding", "core.attributesfile", "core.sparsecheckout", "core.sparsecheckoutcone",
           "extensions.worktreeconfig")
SHAPING_SECTIONS = ("filter", "lfs")                 # clean/smudge drivers; git-lfs smudges during checkout
TRUE = ("true", "yes", "on")
CONTROL_RE = re.compile(r"[\x00-\x08\x0a-\x1f\x7f]")  # newline, CR, ESC ...: a printed line could not hold it intact
                                                       # (a tab is carried: quoted, and Git Bash pastes it literally).
# R15-04: backslashes are carried as printed. Git Bash and dash hand a quoted `\\` to git intact from a pasted line or a
# script file; only a native Windows program passing the text through `sh -c` halves it (not how the lines are run).


def shapes_checkout(key):
    """A key that decides the bytes a checkout writes (set before the checkout, never before a fetch)."""
    return key in SHAPING or key.split(".", 1)[0] in SHAPING_SECTIONS


def expand(value):
    """A config value read as a path: ~ expanded, and Git Bash's /c/... read as C:/... on Windows."""
    v = os.path.expanduser(value)
    if os.name == "nt" and re.match(r"^/[A-Za-z](/|$)", v):
        v = v[1] + ":" + (v[2:] or "/")
    return v


def path_inside(value, roots):
    """The value names a path inside one of roots (absolute, or .git/... relative to the worktree)."""
    if not value or "\n" in value:
        return False
    v = expand(value)
    if v == ".git" or v.startswith((".git/", ".git\\")):
        return True
    return os.path.isabs(v) and any(norm(v) == norm(r) or inside(v, r) for r in roots)


def classify_config(inv, key, values, hooks_ok, scope="local"):
    """How Step 6 treats one config key: (kind, detail). kind: 'carry' / 'late' (6.4 config lines), 'recreated'
    (the clone, remote, freeze lines or the installer set it), 'dropped' (stays in the archive with its old branch),
    'clone' (git clone writes it for the new repository) or 'refuse' (detail: the FIXES key, or (key, fix))."""
    repo = inv["repo"]
    sec, _dot, rest = key.partition(".")
    sub, _dot, name = rest.rpartition(".")
    roots = [repo] + [w["path"] for w in inv["worktrees"]]
    if sec in ("include", "includeif"):
        return "refuse", "config include"
    if key == "core.worktree":
        return "refuse", "config worktree"
    if sec == "extensions" and name in ("objectformat", "refstorage") and scope == "local":
        return "clone", "git clone writes it for the purged remote's repository format"
    if sec == "extensions" and name != "worktreeconfig":
        return "refuse", "config extension"
    if key in ("core.repositoryformatversion", "core.bare") and scope == "local":
        return "clone", "git clone writes it for the new repository"
    if None in values:
        return "refuse", "config valueless"
    if key in ("core.sparsecheckout", "core.sparsecheckoutcone") and any(v.strip().lower() in TRUE for v in values):
        return "refuse", "config sparse"
    if key == "core.hookspath":
        if scope != "local":
            return "skip", "refused per worktree already (worktree hooks)"
        hp = expand(values[-1])                              # git uses the last value
        full = hp if os.path.isabs(hp) else os.path.join(repo, hp)
        if norm(full) == norm(os.path.join(repo, ".git", "ora-hooks")):
            return "recreated", "install_hooks.py sets it again (item 6); 6.3 points the archive at its own copy"
        if norm(full) == norm(os.path.join(repo, ".git")) or inside(full, os.path.join(repo, ".git")):
            return "refuse", "config hooks git dir"
        if hooks_ok is not None and hooks_ok == values[-1]:
            return "late", "confirmed with --hooks-path"
        return "refuse", ("hooks path", HOOKS_CONFIRM % q(values[-1]))
    if any(path_inside(v, roots) for v in values):
        return "refuse", "config path"
    if scope == "local":
        if sec == "remote" and sub in remote_names(inv):
            if name == "url":
                return "recreated", "the clone, remote add and set-url lines (every entry, in order)"
            if name == "pushurl":
                return "recreated", "the freeze line; item 8 puts back the Step 0 record"
            if name == "fetch" and values == [DEFAULT_FETCH % sub]:
                return "recreated", "git clone / git remote add write it"
        if sec == "branch" and sub and "refs/heads/" + sub in {r["name"] for r in inv["refs"] if r["kind"] == "heads"
                                                                and not r["carry"]}:
            return "dropped", "its branch is OLD: it stays in the archive with it"
    return ("late" if key in LATE else "carry"), "a 6.4 config line sets every value, in order"


CONTROL_SAVE = ("in that folder, save every value outside every checkout, NUL-separated, into this key's own file, with "
                "the key's scope and name recorded beside it (`[ -e %(f)s ] || { printf '%%s\\n%%s' %(s)s %(k)s > "
                "%(f)s.key && %(nc)sgit config %(s)s --null --get-all %(k)s > %(f)s.part && mv %(f)s.part %(f)s; }`: "
                "the file appears only once the save worked; a failed save leaves only %(f)s.part, which nothing "
                "reads), then unset the key only when that file holds exactly its current values (`if %(nc)sgit config "
                "%(s)s --null --get-all %(k)s | cmp -s - %(f)s; then %(nc)sgit config %(s)s --unset-all %(k)s; elif [ "
                "-e %(f)s ] && ! %(nc)sgit config %(s)s --get-all %(k)s >/dev/null; then echo 'the key is unset "
                "already: the save is done'; else echo 'not unset: the save file does not hold exactly the current "
                "values (move it aside, then run both lines again)' >&2; false; fi`); ")
# R16-02: the restore takes the key and its scope from the record the save line wrote (printf, a shell builtin, gets
# its arguments unconverted even where Git for Windows' dash converts a native program's): an argument changed on its
# way to Python names another key than the record, and the restore refuses instead of writing that key.
RESTORE_PY = ("import subprocess, sys; s, k, f = sys.argv[1:]; r = open(f + \".key\", \"rb\").read().decode(\"utf-8\")"
              ".split(chr(10), 1); sys.exit(\"not restored: \" + f + \".key records another key or scope\") if r != [s, "
              "k] else None; sys.exit(\"not restored: the key is set already (or its config cannot be read)\") if "
              "subprocess.run([\"git\", \"config\", s, \"--get-all\", k], capture_output=True).returncode != 1 else "
              "None; [subprocess.run([\"git\", \"config\", s, \"--add\", k, v], check=True) for v in open(f, \"rb\")"
              ".read().decode(\"utf-8\").split(chr(0))[:-1]]")
CONTROL_FIX = CONTROL_SAVE + (
    "after Step 6 (inventory --archive prints it as a Step 6 line, before the config check), in the same folder of the "
    "new clone, set every value again, in order, byte for byte (`%(restore)s`: Python takes the key from the record "
    "beside the file and refuses when the line names another one, or when the key is set already; it reads the values "
    "from the file, so none has to fit on a printed line)")
CONTROL_NONUTF8_FIX = CONTROL_SAVE + (
    "no printed line can set it again: a value that is not valid UTF-8 reaches git changed on Windows (as U+FFFD). "
    "After Step 6, in the same folder of the new clone, type it back by hand from the save file (`%(nc)sgit config "
    "%(s)s --edit`; the config check accepts it unset or exactly as saved), or first change it to valid UTF-8 there "
    "(`%(nc)sgit config %(s)s --edit`) and run inventory again")
NONUTF8_KEY_FIX = (
    "its name is not valid UTF-8 (shown here with \\xNN for each such byte), so no printed line can name it: in that "
    "folder, copy the config file outside every checkout (`[ -e %(c)s ] || cp -p \"$(%(nc)sgit rev-parse "
    "--path-format=absolute --git-path %(file)s)\" %(c)s`), then in `%(nc)sgit config %(s)s --edit` delete the `%(var)s` "
    "entries of the section shown as `%(head)s` (the section header too when nothing else is left in it); after Step 6, "
    "in the same folder of the new clone, type them back by hand from that copy (`%(nc)sgit config %(s)s --edit`), or "
    "first give the section a valid UTF-8 name in that same edit and run inventory again")


def utf8(text):
    """The text is valid UTF-8 (git's bytes decoded with surrogateescape hold no surrogate)."""
    try:
        text.encode("utf-8", "strict")
        return True
    except UnicodeEncodeError:
        return False


def interpreter():
    """R15-05: this interpreter's path with forward slashes: Git for Windows' dash cannot run C:\\...\\python.exe."""
    return pathlib.PurePath(sys.executable).as_posix()


def shown(text):
    """R16-04: text as printed in a REFUSED problem or a check message: each byte that is not UTF-8 as \\xNN (never a
    command: a command holding a name that cannot be printed exactly is never printed)."""
    return text.encode("utf-8", "surrogateescape").decode("utf-8", "backslashreplace")


def control_file(key, scope, path, ext="bin"):
    """R14-03: the save file of one key in one scope and folder, named the same on every inventory run (a run
    numbering the keys would hand a key another key's file after a re-run)."""
    tag = hashlib.sha256(("%s\0%s\0%s" % (scope, norm(path), key)).encode("utf-8", "surrogateescape")).hexdigest()
    return "<B>/config-<n>-%s.%s" % (tag[:16], ext)


def restore_command(flag, key, f):
    """The printed restore of a saved key (R16-02: Python checks the key against the record beside f)."""
    return "%s%s -I -c %s %s %s %s" % (NOCONV, q(interpreter()), q(RESTORE_PY), flag, q(key), q(f))


def control_refusal(inv, key, values, scope, path):
    """R12-02: a value (or key) holding a newline, CR or other control character (ESC, BEL ...) is printed across
    lines or cut by a line-by-line paste in Git Bash (a newline or CR ends the line): refused, never printed. Quotes,
    backslashes, `$`, a leading `-`, a tab and non-ASCII text are carried exactly (shell quoting). R13-04: the fix saves
    the values NUL-separated (a value holds no NUL; a newline-separated file could not tell ["x\\ny", "z"] from ["x",
    "y\\nz"]) in a file of their own and restores them with --add. R14-03: that file is named after the key, its scope
    and its folder (control_file); the unset runs only when the file holds exactly the key's current values, and the
    restore only when the key is not set (run twice, it would add every value again). R15-02: a key or value that is not
    valid UTF-8 gets no printed restore (Windows hands it to git as U+FFFD): saved, unset, then typed back by hand.
    R15-06: every git and python invocation in the fix starts with MSYS2_ARG_CONV_EXCL='*'. R16-04: a key or value that
    is not valid UTF-8 is refused the same way with or without a control character (no printed line could hold it
    exactly); a key whose name is not valid UTF-8 gets a fix that never names it (`git config --edit`)."""
    texts = [key] + [v for v in values if v is not None]
    if not any(CONTROL_RE.search(t) for t in texts) and all(utf8(t) for t in texts):
        return None
    flag = "--local" if scope == "local" else "--worktree"
    if not utf8(key):
        sec, _dot, rest = key.partition(".")
        sub, dot, var = rest.rpartition(".")
        head = '[%s "%s"]' % (sec, sub) if dot else "[%s]" % sec
        return ("config control", NONUTF8_KEY_FIX % {
            "s": flag, "nc": NOCONV, "c": control_file(key, scope, path, "conf"), "var": var, "head": shown(head),
            "file": "config" if scope == "local" else "config.worktree"})
    fields = {"s": flag, "k": q(key), "f": control_file(key, scope, path), "nc": NOCONV,
              "restore": restore_command(flag, key, control_file(key, scope, path))}
    return ("config control", (CONTROL_FIX if all(utf8(t) for t in texts) else CONTROL_NONUTF8_FIX) % fields)


CLONE_TRANSPORT_RE = re.compile(r"^(url|http|https|credential|ssh)\.|^core\.(sshcommand|askpass|gitproxy)$")
REMOTE_TRANSPORT_KEYS = ("proxy", "proxyauthmethod", "uploadpack", "vcs")   # remote.<r>.<name>: how its fetch connects
CLONE_REMOTE_KEYS = ("proxy", "vcs")    # R15-01: in effect for git clone's own fetch when set with --config (checked
                                        # offline on git 2.55: a proxy it resolves, a remote helper it runs); uploadpack
                                        # is not (clone always passes its -u value, default git-upload-pack), so the
                                        # clone line passes `-u <value>`; proxyAuthMethod cannot be shown offline
TRANSPORT_RE = re.compile(r"^(url|http|https|credential|ssh|protocol)\.|^core\.(sshcommand|askpass|gitproxy)$|"
                          r"^remote\..*\.(%s)$" % "|".join(REMOTE_TRANSPORT_KEYS))


def clone_sets(key, lead):
    """R14-01: a local key the clone line sets itself (`git clone --config <key>=<value>`, every value in order), so
    its fetch reaches the purged remote as the checkout's `git fetch <lead>` does: the transport keys and the lead
    remote's proxy and vcs. Not protocol.* (a protocol.version or protocol.file.allow in effect during the 6.4 fetches
    from the archive would change them, R12-05) and not a key holding `=` (--config splits at the first `=`)."""
    if "=" in key:
        return False
    if CLONE_TRANSPORT_RE.search(key):
        return True
    return any(key == "remote.%s.%s" % (lead, name) for name in CLONE_REMOTE_KEYS)


def clone_reads(key, lead):
    """A local key the clone line's fetch reads: one it sets with --config, or remote.<lead>.uploadpack (its -u)."""
    return clone_sets(key, lead) or key == "remote.%s.uploadpack" % lead


def upload_pack(inv):
    """The first local remote.<lead>.uploadpack value (git uses the first), which the clone line passes as -u; or
    None (git clone then runs git-upload-pack, whatever the global config says)."""
    values = grouped(inv["config"]).get("remote.%s.uploadpack" % lead_remote(inv))
    return values[0] if values else None


def config_plan(inv, hooks_ok):
    """Every local config key (and each kept worktree's config.worktree key) classified; refusals with their fix.
    "clone_set": the carried keys the clone line sets (clone_sets), not set again by a 6.4 config line."""
    plan = {"carry": [], "late": [], "unset": [], "worktrees": {}, "recreated": [], "dropped": [], "clone": [],
            "clone_set": [], "refusals": []}
    lead = lead_remote(inv)
    for key, values in grouped(inv["config"]).items():
        kind, detail = classify_config(inv, key, values, hooks_ok)
        ctl = control_refusal(inv, key, values, "local", inv["repo"]) if kind in ("carry", "late", "recreated") \
            else None
        if ctl:
            kind, detail = "refuse", ctl
        if kind == "carry" and clone_sets(key, lead):
            kind = "clone_set"
        if kind == "refuse":
            fixkey, fix = detail if isinstance(detail, tuple) else (detail, None)
            plan["refusals"].append(refusal(inv["repo"], "local config %s (%d value%s): Step 6 cannot carry it" % (
                shown(key), len(values), "" if len(values) == 1 else "s"), fixkey, fix))
        elif kind in ("carry", "late", "clone_set"):
            plan[kind].append([key, values])
        else:
            plan[kind].append(key)
    keys = {k for k, _v in inv["config"]}
    plan["unset"] = ["remote.%s.fetch" % r for r in remote_names(inv) if "remote.%s.fetch" % r not in keys]
    for path, entries in inv["worktree_config"].items():
        rows = plan["worktrees"][path] = []
        for key, values in grouped(entries).items():
            kind, detail = classify_config(inv, key, values, hooks_ok, scope="worktree")
            ctl = control_refusal(inv, key, values, "worktree", path) if kind in ("carry", "late") else None
            if ctl:
                kind, detail = "refuse", ctl
            if kind == "refuse":
                fixkey, fix = detail if isinstance(detail, tuple) else (detail, None)
                plan["refusals"].append(refusal(path, "worktree config %s (%d value%s, config.worktree): Step 6 "
                                                      "cannot carry it" % (shown(key), len(values),
                                                                           "" if len(values) == 1 else "s"), fixkey,
                                                fix))
            elif kind in ("carry", "late"):
                rows.append([key, values])
    plan["refusals"] += order_refusals(inv["repo"], "local", inv["config"],
                                       plan["clone_set"] + plan["carry"] + plan["late"])
    for path, rows in plan["worktrees"].items():
        plan["refusals"] += order_refusals(path, "worktree", inv["worktree_config"][path], rows)
    return plan


ORDERED_FAMILIES = ("credential", "http")   # R15-03: git reads credential.helper and credential.<url>.helper (http.X and
                                            # http.<url>.X: extraHeader, ...) as one list, in file order


def family_var(key):
    """(section, variable) of a credential.* or http.* key, generic or URL-specific (`credential.<url>.helper` ->
    ('credential', 'helper')); None for any other key."""
    sec, _dot, rest = key.partition(".")
    return (sec, rest.rpartition(".")[2]) if sec in ORDERED_FAMILIES and rest else None


def ordered_entries(entries, keys=None):
    """[[key, value]] of the credential.* / http.* entries in file order (only keys in keys, when given)."""
    return [[k, v] for k, v in entries if family_var(k) and (keys is None or k in keys)]


def section_of(key):
    """The config file section a key is written under: (name, subsection), or (name, None) for none."""
    sec, _dot, rest = key.partition(".")
    sub, dot, _var = rest.rpartition(".")
    return sec.lower(), (sub if dot else None)


def written_order(printed):
    """R16-01: [[key, value]] in the order the printed lines leave them in a config file holding none of their sections
    yet (the new clone's config: git clone writes only core, remote and branch sections; a config.worktree starts
    empty). git appends a new entry to the last section of its name, or starts that section at the end of the file
    (`git clone --config`, `git config --replace-all` of an unset key, `--add`): sections in the order they are first
    written, each with its entries in the order they are written."""
    sections = {}
    for key, values in printed:
        sections.setdefault(section_of(key), []).extend([key, v] for v in values)
    return [e for rows in sections.values() for e in rows]


def order_refusals(path, scope, entries, printed):
    """R15-03/R16-01: git reads one credential.* or http.* variable's entries (generic and URL-specific keys alike:
    credential.helper and credential.<url>.helper) as one list, in file order: which helper answers, which headers are
    sent. printed: [[key, values]] in the order the printed lines set them. Refused: a variable whose entries those
    lines would leave in another order than the file's (written_order): its keys interleave in the file, or a section
    the file holds later is written first. Other variables' entries may move: git does not read them together."""
    keys = {k for k, _v in printed}
    done = written_order([[k, values] for k, values in printed if family_var(k)])
    rows = []
    for fv in sorted({family_var(k) for k in keys if family_var(k)}):
        here = [e for e in ordered_entries(entries, keys) if family_var(e[0]) == fv]
        if here != [e for e in done if family_var(e[0]) == fv]:
            names = list(dict.fromkeys(shown(k) for k, _v in here))
            rows.append(refusal(path, "%s config %s: the printed lines would leave the entries of %s in another order "
                                      "than the file's (their keys interleave in the file, or a section the file holds "
                                      "later is written first), which changes what git reads"
                                % (scope, " / ".join(names), "%s.*%s" % fv), "config interleaved"))
    return rows


def unborn(w):
    return not w["head"] or set(w["head"]) == {"0"}


def worktree_hooks_path(repo, path):
    """The worktree's own core.hooksPath (config.worktree, read only when extensions.worktreeConfig is on: it
    then beats the shared value, which Step 6.3 re-points at the archive's hooks), or None."""
    on = git(repo, "config", "--type=bool", "--get", "extensions.worktreeConfig", check=False).stdout.strip()
    if on != "true":
        return None
    r = git(path, "config", "--worktree", "--get-all", "core.hooksPath", check=False)
    return r.stdout.strip() if r.returncode == 0 else None


def state_text(repo):
    """What Step 6 must find unchanged since inventory: every worktree (path, HEAD, branch, lock), every ref
    (each worktree's own refs included), every stash entry, and each worktree's uncommitted files."""
    parts = ["worktrees\0" + out(repo, "worktree", "list", "--porcelain"),
             "refs\0" + out(repo, "for-each-ref", "--format=%(objectname) %(refname) %(symref)"),
             "stash\0" + "\0".join("%s %s" % e for e in stash_entries(repo))]
    for w in list_worktrees(repo):
        if os.path.isdir(w["path"]):
            own = out(w["path"], "for-each-ref", "--format=%(objectname) %(refname)",
                      *[p.rstrip("/") for p in PER_WORKTREE])
            status = git(w["path"], "status", "--porcelain=v1", "-uall", "-z").stdout
            parts.append("worktree %s\0%s\0%s" % (w["path"], own, status))
    return "\0\0".join(parts)


def state_digest(repo):
    return hashlib.sha256(state_text(repo).encode("utf-8", "surrogateescape")).hexdigest()[:20]


def check_main(repo):
    """<repo> is the main worktree's top folder and holds its git dir; returns the worktree list."""
    wts = list_worktrees(repo)
    main = wts[0]
    if norm(common_dir(repo)) != norm(os.path.join(main["path"], ".git")):
        raise Refuse("the git dir is not <repo>/.git (separate git dir): moving the folder would not move it")
    if main["bare"] or norm(main["path"]) != norm(repo):
        raise Refuse("give the main worktree's top folder (%s), not a linked worktree or a subfolder" % main["path"])
    return wts


def build_inventory(repo, old, objs, hooks_ok=None):
    is_old = OldTest(repo, old, objs)
    wts = check_main(repo)
    inv = {"repo": os.path.abspath(repo), "created": time.time(), "worktrees": [], "refs": [], "stash": [],
           "refusals": []}
    paths = [w["path"] for w in wts]
    for w in wts:
        if w["prunable"] or not os.path.isdir(w["path"]):
            inv["refusals"].append(refusal(w["path"], "worktree folder missing (prunable)", "missing"))
            continue
        containers = [p for p in paths if inside(w["path"], p)]
        rec = {k: w[k] for k in ("path", "main", "head", "branch", "detached", "locked", "lock_reason")}
        rec["old"] = not unborn(w) and is_old(w["head"])
        rec.update(worktree_state(w["path"], paths))
        inv["worktrees"].append(rec)
        if containers and w["main"]:
            inv["refusals"].append(refusal(w["path"], "the main checkout is inside worktree %s"
                                           % max(containers, key=len), "main nested"))
        elif containers:
            inv["refusals"].append(refusal(w["path"], "worktree nested inside %s" % max(containers, key=len),
                                           "nested"))
        if unborn(w):
            inv["refusals"].append(refusal(w["path"], "branch %s is unborn (no commit yet)" % w["branch"], "unborn"))
        own_hp = worktree_hooks_path(repo, w["path"])
        if own_hp is not None:                               # old or kept: an archived worktree runs hooks too
            inv["refusals"].append(refusal(w["path"], "per-worktree core.hooksPath %s (config.worktree)"
                                           % (own_hp or '""'), "worktree hooks"))
        inv["refusals"] += refusals_for(rec)
    for name, sha, commit, symref, peeled in list_refs(repo):         # the main worktree's own refs included
        if symref or name == "refs/stash":
            continue
        inv["refs"].append({"name": name, "sha": sha, "kind": ref_kind(name), "old": is_old.ref(sha, commit, peeled)})
    for r in inv["refs"]:
        r["carry"] = not r["old"] and r["kind"] not in ("remotes", "worktree")
    carried = [r for r in inv["refs"] if r["carry"]]
    for i, (sha, msg) in enumerate(stash_entries(repo)):
        old_entry = is_old(sha) or bool(objs and not objs.isdisjoint(objects_of(repo, [sha])))
        inv["stash"].append({"index": i, "sha": sha, "message": msg, "old": old_entry})
    inv["refusals"] += layout_refusals(repo, inv, carried, objs)
    inv["remotes"] = config_entries(repo, r"^remote\.")
    if "=" in lead_remote(inv):                            # R16-05: `-c remote.<lead>.url=` and the clone line's
        inv["refusals"].append(refusal(repo, "remote %s: its name holds `=`, at which `git -c remote.<name>.url=<url>` "
                                             "(inventory's read) and the clone line's `--config remote.<name>.pushurl=` "
                                             "split the key" % shown(lead_remote(inv)), "remote name",
                                       FIXES["remote name"].replace("<old>", q(lead_remote(inv)), 1)))
    hp = git(repo, "config", "--get", "core.hooksPath", check=False).stdout.strip()
    inv["hooks_path"] = hp or None
    inv["hooks"] = default_hooks(repo) if not hp else []
    inv["push_targets"] = push_targets(repo, inv, carried)
    inv["config"] = config_list(repo)
    inv["worktree_config"] = {}
    if config_flag(repo, "extensions.worktreeConfig"):     # each kept worktree's own config.worktree, main included
        for w in inv["worktrees"]:
            if w["main"] or not w["old"]:                    # the main worktree is always there again (detached
                inv["worktree_config"][w["path"]] = config_list(w["path"], "--worktree")   # when OLD)
    inv["config_plan"] = config_plan(inv, hooks_ok)
    inv["refusals"] += inv["config_plan"].pop("refusals")
    if os.path.lexists(os.path.join(common_dir(repo), "objects", "info", "alternates")):
        inv["refusals"].append(refusal(repo, "objects/info/alternates: this repository borrows objects from another "
                                             "one (git clone --reference / --shared); the archived copy would break "
                                             "when that one moves", "alternates"))
    return inv


def default_hooks(repo):
    """Hook files in the default <common dir>/hooks folder (core.hooksPath unset), samples left out: git clone gives
    the new clone only the samples, so 6.4 copies these from the archive."""
    d = os.path.join(common_dir(repo), "hooks")
    return sorted(n for n in os.listdir(d) if not n.endswith(".sample") and os.path.isfile(os.path.join(d, n))) \
        if os.path.isdir(d) else []


PUSH_TARGET_RE = re.compile(r"^(remote\.pushdefault|branch\..*\.pushremote)$")


def push_targets(repo, inv, carried):
    """[(key, value)] of the checkout's own (local-scope) remote.pushDefault and carried branches'
    branch.<b>.pushRemote; 6.4 sets them again. A value naming no remote of this checkout (nor '.') is refused: a
    URL there is Step 0's (it records and unsets it), and a remote the new clone will not have cannot be carried."""
    r = git(repo, "config", "--show-scope", "-z", "--get-regexp", PUSH_TARGET_RE.pattern, check=False)
    fields, rows = r.stdout.split("\0"), []
    heads = {x["name"][len("refs/heads/"):] for x in carried if x["kind"] == "heads"}
    names = set(remote_names(inv)) | {"."}
    for scope, entry in zip(fields[0::2], fields[1::2]):
        key, _nl, value = entry.partition("\n")
        if scope != "local":
            continue                                       # global/system: the new clone reads it there too
        if key.startswith("branch.") and key[len("branch."):-len(".pushremote")] not in heads:
            continue                                       # an old branch's: not carried
        if value not in names:
            inv["refusals"].append(refusal(repo, "push target %s names no remote of this checkout (a URL, or a "
                                                 "removed remote): the new clone cannot carry it" % key, "push target"))
        rows.append((key, value))
    return rows


def layout_refusals(repo, inv, carried, objs):
    """Kept worktrees detached at a commit no carried ref reaches; carried refs that reach a listed old
    (purged) object."""
    rows, names = [], {r["name"] for r in carried}
    for w in inv["worktrees"]:
        if not w["old"] and w["detached"]:
            reach = out(repo, "for-each-ref", "--contains", w["head"], "--format=%(refname)").split()
            if names.isdisjoint(reach):
                rows.append(refusal(w["path"], "detached at %s, which no carried ref reaches" % w["head"],
                                    "unreached"))
    if objs and not objs.isdisjoint(objects_of(repo, [r["sha"] for r in carried])):
        for r in carried:
            n = len(objs & objects_of(repo, [r["sha"]]))
            if n:
                rows.append(refusal(repo, "ref %s reaches %d purged blob/tree/tag object(s)" % (r["name"], n),
                                    "purged"))
    return rows


def label(old):
    return "OLD " if old else "KEPT"


def inventory_lines(inv):
    lines = ["worktrees:"]
    for w in inv["worktrees"]:
        flags = [w["branch"] or "detached@" + (w["head"] or "?")[:12]] + [k for k in ("main", "locked") if w[k]]
        flags += ["%s %d" % (k, len(w[k])) for k in ("modified", "untracked", "staged_only", "hidden", "busy",
                                                     "submodules", "own_refs") if w[k]]
        lines.append("  %s  %s  [%s]" % (label(w["old"]), w["path"], ", ".join(flags)))
        if w["old"] and (w["modified"] or w["untracked"] or w["staged_only"]):
            lines.append("        uncommitted changes here stay only in the archive")
        if w["ignored"]:
            lines.append("        ignored, NOT carried (stays in the archive): %s" % ", ".join(w["ignored"]))
    lines.append("refs:")
    for r in inv["refs"]:
        how = "" if r["old"] else "  carried" if r["carry"] else "  fresh from the clone"
        lines.append("  %s  %-8s %s%s" % (label(r["old"]), r["kind"], r["name"], how))
    for e in inv["stash"]:
        lines.append("  %s  stash    stash@{%d}" % (label(e["old"]), e["index"]))
    lines.append("remotes: %d config entr%s; core.hooksPath: %s" % (
        len(inv["remotes"]), "y" if len(inv["remotes"]) == 1 else "ies", inv["hooks_path"] or "(default)"))
    if inv["hooks"]:
        lines.append("hooks in .git/hooks (6.4 copies them into the new clone; git clone brings none): %s"
                     % ", ".join(inv["hooks"]))
    plan = inv["config_plan"]
    for what, keys in (("set by 6.4 config lines", [k for k, _v in plan["carry"] + plan["late"]]),
                       ("set again by the clone, remote and freeze lines or the installer", plan["recreated"]),
                       ("written by the clone line itself", plan["clone"]),
                       ("set by the clone line's --config (its fetch reaches the purged remote as this checkout "
                        "does)", [k for k, _v in plan["clone_set"]]),
                       ("stays in the archive with its OLD branch", plan["dropped"])):
        if keys:
            lines.append("local config, %s: %s" % (what, ", ".join(shown(k) for k in keys)))
    for path, rows in sorted(plan["worktrees"].items()):
        if rows:
            lines.append("worktree config (config.worktree) of %s, set by 6.4 config lines: %s"
                         % (path, ", ".join(k for k, _v in rows)))
    for s in inv.get("saves", []):
        lines.append("saved control-character key %s (%s, %s) in %s: %s" % (
            s["key"] if s["utf8"] else shown(s["key"]), s["flag"], s["path"], s["file"],
            "a Step 6 line restores it, before the config check" if s["utf8"] else
            "not valid UTF-8: type it back by hand after Step 6"))
    lines += inv.get("save_notes", [])
    lines.append("old refs: %d, kept refs carried: %d, stash entries kept: %d of %d" % (
        sum(r["old"] for r in inv["refs"]), sum(r["carry"] for r in inv["refs"]),
        sum(not e["old"] for e in inv["stash"]), len(inv["stash"])))
    lines.append("state digest (the first 6.3 line re-checks it): %s" % inv["digest"])
    for x in inv["refusals"]:
        lines.append("REFUSED %s: %s -> %s" % (x["path"], x["problem"], x["fix"]))
    return lines


def check_writable(lines):
    """Every printed line must be written exactly as UTF-8. A name git gave as bytes that are not UTF-8 (kept
    as surrogates) cannot be, and a printed command holding a mangled name would act on another path or ref."""
    for n, line in enumerate(lines, 1):
        try:
            line.encode("utf-8", "strict")
        except UnicodeEncodeError:
            raise Refuse("output line %d holds a path, ref name or stash message that is not valid UTF-8 and "
                         "cannot be printed exactly: rename it, then run inventory again" % n)


def check_pasteable(commands):
    """Every printed command is run one line at a time (pasted into Git Bash): one holding a newline, CR or other
    control character (a lock reason, a URL, a name) would be cut or changed. Config values are refused earlier with
    their own fix; anything else that holds one is refused here. Backslashes are carried (R15-04)."""
    for n, line in enumerate(commands, 1):
        if CONTROL_RE.search(line):
            raise Refuse("printed command %d of Step 6 would hold a newline, CR or other control character (from a "
                         "worktree lock reason, a remote URL or a name): change it to one plain line (a lock reason: "
                         "`%sgit worktree unlock <path>`, then `%sgit worktree lock --reason <one line> <path>`), then run "
                         "inventory again" % (n, NOCONV, NOCONV))


# ---------------------------------------------------------------- Step 6 commands (printed, never run)

def q(s):
    return shlex.quote(s)


def remote_names(inv):
    """Remote names in config order (from remote.<name>.url entries)."""
    names = []
    for key, _v in inv["remotes"]:
        if key.endswith(".url") and key[len("remote."):-len(".url")] not in names:
            names.append(key[len("remote."):-len(".url")])
    return names


def lead_remote(inv):
    """The remote git clone names (`--origin`): origin, or the checkout's first remote when it has no origin (the new
    clone never gains an origin the checkout did not have, R12-13); origin when it has no remote at all (the new clone
    then keeps the purged remote as origin: its pushurl marker is how both undos recognise the new clone)."""
    names = remote_names(inv)
    return "origin" if "origin" in names or not names else names[0]


def remote_urls(inv, name):
    """Every remote.<name>.url entry, in config order (git fetches from the first and pushes to each)."""
    return [v for k, v in inv["remotes"] if k == "remote.%s.url" % name]


def config_lines(prefix, key, values, sub=False):
    """Lines setting key to exactly these values, in order: replace every value the clone wrote, then add the rest.
    git reads every argument after the key as a value, so a value such as --no-tags needs no quoting beyond the
    shell's."""
    head = prefix if sub else prefix + "config "
    return [head + "--replace-all %s %s" % (q(key), q(values[0]))] + [
        head + "--add %s %s" % (q(key), q(v)) for v in values[1:]]


def expected_config(inv, url):
    """{key: [values]} the new clone's local config holds when the 6.4 lines are done (before item 8), and per kept
    worktree its config.worktree; check-new-clone --config compares them."""
    plan, orig, lead = inv["config_plan"], grouped(inv["config"]), lead_remote(inv)
    want = {k: v for k, v in plan["carry"] + plan["late"] + plan["clone_set"]}
    for name in [lead] + remote_names(inv):
        want["remote.%s.url" % name] = remote_urls(inv, name) or [url]
        want["remote.%s.pushurl" % name] = [FROZEN]
        fetch = "remote.%s.fetch" % name
        if fetch in plan["recreated"] or (name == lead and not remote_urls(inv, name)):
            want[fetch] = orig.get(fetch) or [DEFAULT_FETCH % name]
    wts = {p: dict((k, v) for k, v in rows) for p, rows in plan["worktrees"].items()}
    ordered = {"local": ordered_entries(inv["config"], want),                    # R15-03: each variable's entries in
               "worktrees": {p: ordered_entries(inv["worktree_config"][p], set(wts[p])) for p in wts}}   # file order
    optional, saves = {"local": {}, "worktrees": {}}, []
    for s in inv.get("saves", []):                                               # R16-03: a pending restore
        if s["scope"] == "local":
            target, opt = want, optional["local"]
        else:
            target, opt = wts.setdefault(s["path"], {}), optional["worktrees"].setdefault(s["path"], {})
        (target if s["utf8"] else opt)[s["key"]] = s["values"]
        saves.append([s["path"], s["scope"], s["key"], s["file"], s["utf8"]])
    return {"local": want, "worktrees": wts, "ordered": ordered, "optional": optional, "saves": saves}


def archived_hooks_path(inv, archive):
    """The archive's own core.hooksPath when the checkout's is an absolute path inside it (install_hooks.py sets
    <repo>/.git/ora-hooks): after the move it would name the NEW clone's hooks. Else None."""
    hp = inv["hooks_path"]
    if not hp or not os.path.isabs(hp) or not (norm(hp) == norm(inv["repo"]) or inside(hp, inv["repo"])):
        return None
    return os.path.join(archive, "repo", os.path.relpath(os.path.abspath(hp), inv["repo"]))


def self_command():
    """How the printed lines call this script: this interpreter, isolated mode, this file (absolute)."""
    return "%s -I %s" % (q(interpreter()), q(os.path.abspath(__file__)))


def real(path):
    """The resolved path (links followed), case-folded where the file system ignores case (Windows)."""
    return os.path.normcase(os.path.realpath(os.path.abspath(path)))


def refuse_if_script_inside(repo):
    """The printed lines call this file by its absolute path (self_command). Inside <repo> or one of its worktrees
    it moves with 6.3, so Undo B's check-new-clone line would find no script (or the new clone's): refuse."""
    me = real(__file__)
    for w in [repo] + [w["path"] for w in list_worktrees(repo)]:
        if me.startswith(real(w).rstrip(os.sep) + os.sep):
            raise Refuse("this script (%s) is inside %s, which Step 6 moves: copy scripts/ to a folder outside the "
                         "checkout (`mkdir -p <B>/scripts && cp \"$S\"/*.py <B>/scripts/`, then `S=<B>/scripts`) and "
                         "re-run from there" % (os.path.abspath(__file__), w))


def archive_moves(inv, archive):
    """[(linked worktree, its folder in the archive)], in the order 6.3 moves them."""
    linked = sorted((w for w in inv["worktrees"] if not w["main"]), key=lambda w: norm(w["path"]))
    return [(w, os.path.join(archive, "worktrees", "%d-%s" % (i, os.path.basename(os.path.normpath(w["path"])))))
            for i, w in enumerate(linked)]


def new_clone_expected(inv, archive, url):
    """What the 6.4 lines create in the new clone; check-new-clone accepts any stop point within them. "ignored":
    per worktree, the archived folder and the ignored names item 5 may copy back from it."""
    main = [w for w in inv["worktrees"] if w["main"]][0]
    ignored = {main["path"]: [os.path.join(archive, "repo"), main["ignored"]]}
    ignored.update({w["path"]: [d, w["ignored"]] for w, d in archive_moves(inv, archive) if not w["old"]})
    target = None                                          # the commit the main checkout line checks out
    if not main["old"]:
        target = main["head"] if not main["branch"] else {r["name"]: r["sha"] for r in inv["refs"]}.get(main["branch"])
    return {"repo": inv["repo"],
            "lead": lead_remote(inv),
            "main_target": target,
            "refs": {r["name"]: r["sha"] for r in inv["refs"] if r["carry"]},
            "stash": [e["sha"] for e in reversed(inv["stash"]) if not e["old"]],          # oldest first
            "worktrees": {w["path"]: {"branch": w["branch"], "head": w["head"]}
                          for w in inv["worktrees"] if not w["main"] and not w["old"]},
            "main_head": main["head"] if not main["old"] and not main["branch"] else None,
            "ignored": ignored,
            "clone_refs": os.path.join(archive, CLONE_REFS),
            "config": expected_config(inv, url)}


def expected_digest(exp):
    return hashlib.sha256(json.dumps(exp, sort_keys=True).encode("utf-8", "surrogateescape")).hexdigest()[:20]


def step6_commands(inv, archive, url, inv_path):
    """(commands, Undo A, Undo B) as shell lines; '#' lines are comments. Every undo line is guarded so it is safe
    at the point where the operator stopped: a folder moves back only from the archive and only to an empty place;
    the new clone is set aside only once its pushurl marker and check-new-clone confirm it, untouched."""
    repo, A = inv["repo"], archive
    main = [w for w in inv["worktrees"] if w["main"]][0]
    moved = archive_moves(inv, A)
    arepo, g = os.path.join(A, "repo"), NOCONV + "git -C %s " % q(repo)
    exp = new_clone_expected(inv, A, url)
    owner = os.path.join(A, OWNER)

    def guarded_mv(src, dst):                              # never into an existing folder: mv would nest it there
        return "if [ -e %s ] || [ -L %s ]; then echo %s >&2; false; else mv %s %s; fi" % (
            q(dst), q(dst), q(MSG_DST), q(src), q(dst))
    cmds = ["# 6.3 move every worktree folder and the main checkout into the archive (never delete)",
            "%s check-unchanged %s %s --archive %s" % (self_command(), q(repo), inv["digest"], q(A)),
            "mkdir -p %s && mkdir %s && printf '%%s\\n' %s > %s && mkdir %s" % (
                q(os.path.dirname(A)), q(A), q(repo), q(owner), q(os.path.join(A, "worktrees")))]
    cmds += [guarded_mv(w["path"], dst) for w, dst in moved]
    cmds.append(guarded_mv(repo, arepo))
    if moved:
        cmds.append(NOCONV + "git -C %s worktree repair %s" % (q(arepo), " ".join(q(d) for _w, d in moved)))
    ahp = archived_hooks_path(inv, A)
    if ahp:
        cmds.append(NOCONV + "git -C %s config core.hooksPath %s" % (q(arepo), q(ahp)))
    lead = exp["lead"]
    others = [n for n in remote_names(inv) if n != lead]
    plan = inv["config_plan"]
    sets = "".join(" --config %s" % q("%s=%s" % (k, v)) for k, values in plan["clone_set"] for v in values)
    if upload_pack(inv) is not None:                       # R15-01: clone ignores remote.<lead>.uploadpack
        sets += " -u %s" % q(upload_pack(inv))
    cmds += ["# 6.4 clone the purged remote, freeze its pushes, bring the kept work across",
             NOCONV + "git clone --no-local --no-checkout --origin %s --config %s%s %s %s && %sfor-each-ref --format=%s "
             "> %s" % (q(lead), q("remote.%s.pushurl=%s" % (lead, FROZEN)), sets, q(url), q(repo), g,
                       q("%(objectname) %(refname)"), q(exp["clone_refs"]))]
    for info in ("exclude", "attributes"):                 # repo-local ignore rules and attributes (R12-07)
        src, dst = os.path.join(arepo, ".git", "info", info), os.path.join(repo, ".git", "info", info)
        cmds.append("if [ -f %s ]; then mkdir -p %s && cp %s %s; fi" % (q(src), q(os.path.dirname(dst)), q(src),
                                                                         q(dst)))
    for name in [lead] + others:                           # every url entry, in order; `--` first: a remote name
        urls = remote_urls(inv, name) or [url]             # may start with `-` (R13-02). git fetches from the first
        if name == lead:                                   # url and pushes to each; git clone wrote --clone-url
            cmds.append(g + "remote set-url -- %s %s" % (q(lead), q(urls[0])))
        else:
            cmds.append(g + "remote add -- %s %s" % (q(name), q(urls[0])))
        cmds += [g + "remote set-url --add -- %s %s" % (q(name), q(u)) for u in urls[1:]]
    for name in [lead] + others:
        cmds.append(g + "config --replace-all %s %s" % (q("remote.%s.pushurl" % name), FROZEN))
    cmds += [g + "config --unset-all %s" % q(key) for key in plan["unset"]]   # the checkout had none
    # every fetch first, with no carried key set yet (R12-05: protocol.*, fetch.*, submodule.* ...); the clone line's
    # transport keys are set, and inventory refuses an archive path one of its url.*.insteadOf would rewrite (R14-01)
    for r in inv["refs"]:
        if r["carry"]:
            cmds.append(g + "fetch --no-tags --update-head-ok %s %s" % (q(arepo), q("+%s:%s" % (r["name"], r["name"]))))
    for e in reversed(inv["stash"]):                       # oldest first: the newest ends up as stash@{0}
        if not e["old"]:
            cmds.append(g + "fetch --no-tags %s %s" % (q(arepo), e["sha"]))
            cmds.append(g + "stash store -m %s %s" % (q(e["message"]), e["sha"]))

    def split(rows):                                       # (keys that shape a checkout, every other key)
        return [r for r in rows if shapes_checkout(r[0])], [r for r in rows if not shapes_checkout(r[0])]
    shaping, rest = split(plan["carry"])
    main_shaping, main_rest = split(plan["worktrees"].get(main["path"], []))
    for key, values in shaping:                            # then the keys that shape the checked-out files
        cmds += config_lines(g, key, values)
    for key, values in main_shaping:
        cmds += config_lines(g + "config --worktree ", key, values, sub=True)
    if main["old"]:
        cmds.append(g + "checkout -f --detach")
    elif main["branch"]:
        cmds.append(g + "checkout -f %s" % q(main["branch"][len("refs/heads/"):]))
    else:
        cmds.append(g + "checkout -f --detach %s" % main["head"])
    late_wt = []
    for w, _dst in moved:                                  # each kept linked worktree: its shaping keys before its
        if w["old"]:                                       # own checkout (R12-06)
            continue
        gw = NOCONV + "git -C %s " % q(w["path"])
        if w["branch"]:
            cmds.append(g + "worktree add --no-checkout %s %s" % (q(w["path"]), q(w["branch"][len("refs/heads/"):])))
        else:
            cmds.append(g + "worktree add --no-checkout --detach %s %s" % (q(w["path"]), w["head"]))
        if w["locked"]:
            cmds.append(g + "worktree lock %s%s" % ("--reason %s " % q(w["lock_reason"]) if w["lock_reason"] else "",
                                                   q(w["path"])))
        own_shaping, own_rest = split(plan["worktrees"].get(w["path"], []))
        own = {k for k, _v in plan["worktrees"].get(w["path"], [])}
        for key, _values in main_shaping:                  # worktree add copies the main worktree's config.worktree
            if key not in own:
                cmds.append("if %sconfig --worktree --get-all %s >/dev/null; then %sconfig --worktree --unset-all %s; "
                            "fi" % (gw, q(key), gw, q(key)))
        for key, values in own_shaping:
            cmds += config_lines(gw + "config --worktree ", key, values, sub=True)
        cmds.append(gw + "checkout -f")
        late_wt += [(gw, key, values) for key, values in own_rest]
    for key, values in rest:                               # every other carried key: after every fetch and checkout
        cmds += config_lines(g, key, values)
    for gw, key, values in late_wt:
        cmds += config_lines(gw + "config --worktree ", key, values, sub=True)
    for key, values in main_rest:                          # after the adds: worktree add copies the main worktree's
        cmds += config_lines(g + "config --worktree ", key, values, sub=True)   # config.worktree
    for key, values in plan["late"]:                      # core.hooksPath, core.fsmonitor: nothing runs after them
        cmds += config_lines(g, key, values)
    if inv.get("hooks"):                                   # last: no hook runs during the lines above
        hooks = os.path.join(repo, ".git", "hooks")
        cmds.append("mkdir -p %s" % q(hooks))
        cmds += ["cp -p %s %s" % (q(os.path.join(arepo, ".git", "hooks", h)), q(os.path.join(hooks, h)))
                 for h in inv["hooks"]]
    for s in inv.get("saves", []):                         # R16-03: each pending control-character restore
        if s["utf8"]:
            cmds.append("(cd %s && %s)" % (q(s["path"]), restore_command(s["flag"], s["key"], s["file"])))
        else:
            cmds.append("# after Step 6, by hand, in %s: type back the %s key saved in %s (`%sgit config %s --edit`); "
                        "its value is not valid UTF-8, so no line can set it (the next line accepts it unset or as "
                        "saved)" % (s["path"], s["flag"], s["file"], NOCONV, s["flag"]))
    cmds.append("%s check-new-clone %s %s %s --config" % (self_command(), q(repo), q(inv_path), expected_digest(exp)))
    # moving back: only a folder that is in the archive; whatever took its original place meanwhile (a session
    # writing an ignored file recreates the folder) is moved into <archive>/stray-<k> first, never overwritten
    stray = q(os.path.join(A, "stray-"))
    back = ['if [ -e %s ]; then if [ -e %s ]; then k=1; while [ -e %s"$k" ]; do k=$((k+1)); done; mv %s %s"$k"; fi; '
            'if [ -e %s ]; then echo %s >&2; exit 1; fi; mv %s %s; fi'
            % (q(src), q(dst), stray, q(dst), stray, q(dst), q(MSG_TAKEN), q(src), q(dst))
            for dst, src in [(repo, arepo)] + [(w["path"], d) for w, d in moved]]
    if moved:
        back.append(g + "worktree repair %s" % " ".join(q(w["path"]) for w, _d in moved))
    if ahp:
        back.append(g + "config core.hooksPath %s" % q(inv["hooks_path"]))
    marker = '"$(' + NOCONV + 'git config --file %s --get %s 2>/dev/null)"' % (q(os.path.join(repo, ".git", "config")),
                                                               q("remote.%s.pushurl" % lead))
    undo_a = ["# moves back only a folder that is in the archive; refuses once the checkout path is the new clone",
              'if [ -e %s ] && [ "$(cat %s 2>/dev/null)" != %s ]; then echo %s >&2; exit 1; fi' % (
                  q(A), q(owner), q(repo), q(MSG_OWNER)),
              "if [ -e %s ] && [ %s = %s ]; then echo %s >&2; exit 1; fi" % (q(arepo), marker, FROZEN, q(MSG_A))] + back
    aside = os.path.join(A, "new-clone-aside")
    kept = [w for w, _d in moved if not w["old"]]
    kept_aside = [(w, os.path.join(aside, "worktrees", "%d-%s" % (i, os.path.basename(os.path.normpath(w["path"])))))
                  for i, w in enumerate(kept)]
    undo_b = ["# sets the new clone aside only once it is confirmed as the new clone, untouched; "
              "then moves the archived folders back",
              "if [ ! -e %s ]; then echo %s >&2; exit 1; fi" % (q(arepo), q(MSG_B1)),
              "if [ ! -e %s ] && [ -e %s ]; then echo %s >&2; exit 1; fi" % (q(repo), q(os.path.join(aside, "repo")),
                                                                         q(MSG_B3)),
              "if [ %s != %s ]; then echo %s >&2; exit 1; fi" % (marker, FROZEN, q(MSG_B2 % lead))]
    undo_b += ["if [ -e %s ] && [ ! -e %s ]; then mv %s %s; fi" % (q(d), q(w["path"]), q(d), q(w["path"]))
               for w, d in kept_aside]                     # a re-run: put back what an earlier run set aside
    undo_b += ["%s check-new-clone %s %s %s" % (self_command(), q(repo), q(inv_path), expected_digest(exp)),
               "mkdir -p %s" % q(os.path.join(aside, "worktrees"))]
    undo_b += ["if [ -e %s ]; then mv %s %s; fi" % (q(w["path"]), q(w["path"]), q(d)) for w, d in kept_aside]
    undo_b.append("mv %s %s" % (q(repo), q(os.path.join(aside, "repo"))))
    undo_b += ["if [ -e %s ]; then %sgit -C %s worktree repair %s; fi" % (q(d), NOCONV, q(os.path.join(aside, "repo")),
                                                                          q(d))
               for _w, d in kept_aside]
    return cmds, undo_a, undo_b + back


def check_archive(inv, archive, url):
    if os.path.lexists(archive):
        raise Refuse("archive dir exists (never reused): %s" % archive)
    for w in inv["worktrees"]:
        if norm(archive) == norm(w["path"]) or inside(archive, w["path"]):
            raise Refuse("the archive dir is inside %s; put it outside every checkout" % w["path"])
    if os.path.exists(url) and any(norm(url) == norm(w["path"]) or inside(url, w["path"]) for w in inv["worktrees"]):
        raise Refuse("the clone URL is this checkout: clone the purged remote, never the old copy")


def git_outside(*args):
    """git run outside every repository, as the printed clone line runs: only the global and system config apply,
    never the checkout's own (R13-03), plus what args sets with -c (clone_args). An empty folder of its own, with git's
    search for a repository stopped there."""
    with tempfile.TemporaryDirectory(prefix="local_cleanup-") as empty:
        env = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR")}
        env["GIT_CEILING_DIRECTORIES"] = os.path.dirname(empty)
        r = subprocess.run(["git", "--no-optional-locks", "-c", "core.quotepath=false"] + list(args), cwd=empty,
                           capture_output=True, env=env)
    r.stdout = r.stdout.decode("utf-8", "surrogateescape")
    r.stderr = r.stderr.decode("utf-8", "replace")
    return r


def clone_args(inv):
    """`git -c <key>=<value>` for every value the clone line sets with --config, in the same order: a read with these
    outside every repository reads the remote as the clone line's fetch does (R14-01)."""
    args = []
    for key, values in inv["config_plan"]["clone_set"]:
        for v in values:
            args += ["-c", "%s=%s" % (key, v)]
    return args


def outside_ls_remote(inv, url, symref=False):
    """R15-01: `git ls-remote` of url exactly as the clone line's fetch reads it: outside every repository (global and
    system config only), with the keys it sets with --config, url read as the remote <lead> (so remote.<lead>.proxy and
    .vcs apply, as they do for git clone; a bare url would ignore them) and the upload-pack git clone runs (its -u
    value, else git-upload-pack: clone never uses a configured remote.<lead>.uploadpack)."""
    lead = lead_remote(inv)
    up = upload_pack(inv)
    return git_outside(*(clone_args(inv) + ["-c", "remote.%s.url=%s" % (lead, url), "ls-remote",
                                            "--upload-pack=%s" % ("git-upload-pack" if up is None else up)]
                         + (["--symref"] if symref else []) + ["--", lead]))


def transport_fix(inv, url):
    """R14-01/R14-06: the fix when the clone line cannot read the purged remote as this checkout does. It names every
    transport key the clone line cannot set, and where it lives; it never writes the global or system config."""
    repo, lead = inv["repo"], lead_remote(inv)

    def relevant(k):                                       # another remote's proxy or uploadpack is not the clone's
        return TRANSPORT_RE.search(k) and (not k.startswith("remote.") or k.startswith("remote.%s." % lead))

    def why(k):
        if "=" in k:
            return "holds `=`, which --config cannot carry"
        if k.startswith("protocol."):
            return "protocol.*, set only after the 6.4 fetches"
        return "git clone does not use it for its own fetch; set only after the 6.4 fetches"
    names = ["%s (local config: %s)" % (shown(k), why(k)) for k in grouped(inv["config"])
             if relevant(k) and not clone_reads(k, lead)]
    main = [w for w in inv["worktrees"] if w["main"]][0]["path"]
    wkeys = [k for k in grouped(inv["worktree_config"].get(main, [])) if relevant(k)]
    names += ["%s (config.worktree of the main worktree %s)" % (shown(k), main) for k in wkeys]
    g = NOCONV + "git -C %s " % q(repo)
    moves = ["`%sconfig --worktree --null --get-all %s | %sxargs -0 -n 1 git -C %s config --local --add %s`, then "
             "`%sconfig --worktree --unset-all %s`" % (g, q(k), NOCONV, q(repo), q(k), g, q(k))
             for k in wkeys if clone_reads(k, lead) and utf8(k)]
    hint = ""
    if remote_urls(inv, lead):
        r = git(repo, "ls-remote", "--get-url", "--", lead, check=False)
        resolved = local_url(r.stdout.rstrip("\n"), repo) if r.returncode == 0 else ""
        if resolved and resolved != url:
            hint = " (this checkout resolves %s to %s: `--clone-url %s` works when git reaches that from outside the " \
                   "checkout)" % (lead, resolved, q(resolved))
    return ("the clone line reads the global and system config plus the keys it sets itself with --config (this "
            "checkout's local url.*, http.*, https.*, credential.*, ssh.*, core.sshCommand/askpass/gitProxy and "
            "remote.%s.proxy/vcs) and remote.%s.uploadpack (its -u); keys it cannot set: %s. `%sconfig --show-scope "
            "--show-origin --get-regexp %s` lists where each transport key lives (local: .git/config; worktree: a "
            "config.worktree). Never change the global or system config for this: %sor pass --clone-url with a url "
            "git reaches from outside this checkout that serves the purged remote's refs%s; then run inventory again"
            % (lead, lead, "; ".join(names) or "none (the global or system config, or the environment, decides it)", g,
               q(TRANSPORT_RE.pattern), "move each main-worktree key into this checkout's own config (%s), " % "; ".join(
                   moves) if moves else "", hint))


def read_purged_remote(inv, url, first):
    """(`git ls-remote --symref` lines, refusals), read as the printed clone line reads it (outside_ls_remote). Refused,
    with transport_fix: that read fails while the checkout reads url (as a url, or as its remote <lead> when url is
    <lead>'s first url: remote.<lead>.* keys apply only to a read by name, R15-01), or (url is <lead>'s first url) it
    lists other refs than the checkout's own `git ls-remote <lead>` (the clone would be another repository than the one
    the checkout fetches). Refuse when nothing reaches url."""
    lead, repo = lead_remote(inv), inv["repo"]
    r = outside_ls_remote(inv, url, symref=True)
    if r.returncode:
        if git(repo, "ls-remote", "--", url, check=False).returncode and not (
                first and url == first and git(repo, "ls-remote", "--", lead, check=False).returncode == 0):
            raise Refuse("cannot read the purged remote %s (git ls-remote exit %d): check the URL and the network, "
                         "then run inventory again" % (url, r.returncode))
        return [], [refusal(repo, "the clone line cannot read the purged remote %s (git ls-remote exit %d outside this "
                                  "checkout, with the %d transport key(s) it sets), though this checkout reads it"
                            % (url, r.returncode, len(inv["config_plan"]["clone_set"])), "transport",
                            transport_fix(inv, url))]
    listing = r.stdout.splitlines()
    if first and url == first:
        here = git(repo, "ls-remote", "--", lead, check=False)
        if here.returncode or sorted(here.stdout.splitlines()) != sorted(l for l in listing if not l.startswith("ref: ")):
            return [], [refusal(repo, "the clone line reads other refs from %s than this checkout's `git ls-remote %s` "
                                      "(exit %d): it would clone another repository than the one this checkout fetches"
                                % (url, lead, here.returncode), "transport", transport_fix(inv, url))]
    return listing, []


def archive_url_rewritten(inv, archive):
    """R14-01: the 6.4 fetch lines read the archived checkout by its path, with the clone line's transport keys set. A
    url.<base>.insteadOf (those keys, or the global or system config) whose value starts that path would send them to
    another repository: refused."""
    arepo = os.path.join(archive, "repo")
    r = git_outside(*(clone_args(inv) + ["ls-remote", "--get-url", arepo]))
    got = r.stdout.rstrip("\n")
    if r.returncode == 0 and got == arepo:
        return []
    return [refusal(inv["repo"], "a url.<base>.insteadOf rewrites the archive path %s to %s: the 6.4 fetch lines would "
                                 "read another repository" % (arepo, got or "(git ls-remote --get-url exit %d)"
                                                              % r.returncode), "archive url",
                    "run inventory again with another --archive <B>/rehome-<n>, on a path no url.<base>.insteadOf "
                    "value starts")]


def name_conflicts(inv, listing):
    """Carried refs whose name cannot coexist with a ref git clone makes (the remote's default branch, every tag
    it serves): `main/fix` beside `main`, `v1` beside `v1/x` (a directory/file conflict: the fetch line fails).
    listing: the purged remote's `git ls-remote --symref` lines."""
    made = set()
    for line in listing:
        name = line.split("\t", 1)[-1]
        if line.startswith("ref: ") and name == "HEAD":
            made.add(line[len("ref: "):].split("\t", 1)[0])
        elif name.startswith("refs/tags/") and not name.endswith("^{}"):
            made.add(name)
    rows = []
    for ref in (x for x in inv["refs"] if x["carry"]):
        hit = sorted(m for m in made if m.startswith(ref["name"] + "/") or ref["name"].startswith(m + "/"))
        if hit:
            rows.append(refusal(inv["repo"], "carried ref %s cannot sit beside %s, which git clone makes from the "
                                             "purged remote (directory/file name conflict)" % (ref["name"], hit[0]),
                                "name conflict"))
    return rows


def ls_remote_lines(r, target):
    """Sorted `git ls-remote` lines of a finished read of target; Refuse when it could not be read."""
    if r.returncode:
        raise Refuse("cannot read the remote %s (git ls-remote exit %d): check the URL and the network, then run "
                     "inventory again" % (target, r.returncode))
    return sorted(r.stdout.splitlines())


def clone_url_differs(inv, lead, url, first):
    """R12-08: --clone-url names another remote than <lead>'s first url. The new clone gets <lead>'s url list back
    (the url entries are carried as configured), so a later `git fetch <lead>` reads that remote: when it serves
    other refs than the purged one (a fork, an unpurged mirror) it would bring old history back. Identical refs
    (the same repository under another URL, a mirror kept in step) are fine; anything else is refused. url is read
    as the clone line reads it (R14-01, R15-01: outside_ls_remote); <lead> through the checkout's config, as the
    checkout's `git fetch <lead>` reads it (R13-03)."""
    if ls_remote_lines(outside_ls_remote(inv, url), url) == ls_remote_lines(
            git(inv["repo"], "ls-remote", "--", lead, check=False), lead):
        return []
    key = "remote.%s.url" % lead
    fix = [NOCONV + "git config --local --replace-all %s %s" % (q(key), q(url))]
    fix += [NOCONV + "git config --local --add %s %s" % (q(key), q(u)) for u in remote_urls(inv, lead)[1:]]
    return [refusal(inv["repo"], "--clone-url %s is not %s's first url %s, and the two serve different refs: after "
                                 "Step 6 a `git fetch %s` would read the other one" % (url, lead, first, lead),
                    "clone url", "point %s at the purged remote (%s), then run inventory again; or run it without "
                                 "--clone-url when %s already is the purged remote"
                    % (lead, ", then ".join("`%s`" % f for f in fix), lead))]


def local_url(url, base):
    """A clone URL that names a folder (relative to base, or absolute) as an absolute path; anything else as is."""
    return os.path.abspath(os.path.join(base, url)) if os.path.exists(os.path.join(base, url)) else url


SAVE_RE = re.compile(r"^config-.+-([0-9a-f]{16})\.bin$")


def pending_saves(inv, base):
    """R16-03: the control-character saves (`<B>/config-<n>-<id>.bin`, the fix of a refused key) of this checkout's
    keys found in base (<B>, the folder holding --archive), so the procedure carries their restore: (saves, notes,
    refusals). A save is this checkout's when its record (`<file>.key`: scope, newline, key, as the save line wrote it)
    and the folder name the file (control_file): the main folder, or a kept worktree with its own config.worktree.
    Another checkout's save is left alone (its own inventory lists it). A save without a record is refused (which key
    it holds cannot be told). Not restored, with a note: a key set in the checkout again, or one Step 6 does not carry
    (an OLD branch's)."""
    saves, notes, refused = [], [], []
    if not os.path.isdir(base):
        return saves, notes, refused
    folders = [("local", "--local", inv["repo"])] + [("worktree", "--worktree", p) for p in inv["worktree_config"]]
    for name in sorted(os.listdir(base)):
        m = SAVE_RE.match(name)
        f = os.path.join(base, name)
        if not m or not os.path.isfile(f):
            continue
        try:
            with open(f + ".key", "rb") as fh:
                record = fh.read()
        except OSError:
            refused.append(refusal(base, "save file %s has no record of its key (%s.key): which key it holds cannot be "
                                         "told" % (shown(f), shown(f)), "save record"))
            continue
        flag, _nl, raw_key = record.partition(b"\n")
        key = raw_key.decode("utf-8", "surrogateescape")
        hit = [(scope, path) for scope, fl, path in folders if fl.encode() == flag
               and control_file(key, scope, path).endswith("-%s.bin" % m.group(1))]
        if not hit:
            continue
        scope, path = hit[0]
        with open(f, "rb") as fh:
            values = [v.decode("utf-8", "surrogateescape") for v in fh.read().split(b"\0")[:-1]]
        here = grouped(inv["config"] if scope == "local" else inv["worktree_config"][path])
        kind, _detail = classify_config(inv, key, values, None, scope)
        same = [s for s in saves if (s["scope"], s["path"], s["key"]) == (scope, path, key)]
        if same and same[0]["values"] != values:
            refused.append(refusal(path, "save files %s and %s hold different values of %s: which to restore cannot "
                                         "be told" % (shown(same[0]["file"]), shown(f), shown(key)), "save twice"))
        elif same:
            notes.append("save file %s: the same values as %s, restored once" % (shown(f), shown(same[0]["file"])))
        elif key in here:
            notes.append("save file %s: %s is set in %s again, so it is carried as set there, not restored"
                         % (shown(f), shown(key), path))
        elif kind not in ("carry", "late"):
            notes.append("save file %s: Step 6 does not carry %s (%s), so it is not restored" % (shown(f), shown(key),
                                                                                                  _detail))
        else:
            saves.append({"file": f, "scope": scope, "flag": flag.decode(), "key": key, "path": path,
                          "values": values, "utf8": all(utf8(t) for t in [key] + values)})
    return saves, notes, refused


def cmd_inventory(a):
    require_repo(a.repo)
    refuse_if_script_inside(a.repo)
    if os.path.lexists(a.out):
        raise Refuse("the --out file exists (never overwritten: an earlier run's Undo B reads it): %s; pick the next "
                     "<n> (--out <B>/inv-<n>.json, numbered like rehome-<n>)" % a.out)
    old = read_old(a.old_commits)
    check_main(a.repo)
    first = state_digest(a.repo)
    inv = build_inventory(a.repo, old, read_old_objects(a.old_commits), a.hooks_path)
    inv["digest"] = state_digest(a.repo)
    if inv["digest"] != first:
        raise Refuse("the checkout changed while inventory ran: stop every session, IDE and scheduled job that "
                     "uses it (SKILL.md Step 6 item 1), then run inventory again")
    inv["old_commits"] = os.path.abspath(a.old_commits)
    lead = lead_remote(inv)
    first = (remote_urls(inv, lead) or [None])[0]          # the first entry: the one git fetches from
    first = first and local_url(first, inv["repo"])        # git reads a relative remote URL against the checkout
    url = local_url(a.clone_url, os.getcwd()) if a.clone_url else first
    if a.archive:
        if not url:
            raise Refuse("no remote url (origin's, or the first remote's): pass --clone-url <the purged remote>")
        check_archive(inv, a.archive, url)
        if "=" not in lead:                                # else refused (R16-05): no read can name it
            listing, cannot = read_purged_remote(inv, url, first)
            inv["refusals"] += cannot or name_conflicts(inv, listing)
            if first and url != first and not cannot:
                inv["refusals"] += clone_url_differs(inv, lead, url, first)
        inv["refusals"] += archive_url_rewritten(inv, a.archive)
        inv["saves"], inv["save_notes"], refused = pending_saves(inv, os.path.dirname(a.archive))
        inv["refusals"] += refused
    lines = inventory_lines(inv)
    if inv["refusals"]:
        lines.append("%d case(s) outside the supported layout: do what each REFUSED line says, then run inventory "
                     "again" % len(inv["refusals"]))
    elif a.archive:
        cmds, undo_a, undo_b = step6_commands(inv, a.archive, url, a.out)
        check_pasteable(cmds + undo_a + undo_b)
        inv["new_clone"] = new_clone_expected(inv, a.archive, url)
        inv["new_clone_digest"] = expected_digest(inv["new_clone"])
        lines += [BEGIN] + cmds + [UNDO_A] + undo_a + [UNDO_B] + undo_b + [END]
    else:
        lines.append("pass --archive <B>/rehome-<n> to print the Step 6 commands")
    check_writable(lines)
    if not inv["refusals"]:                                # a refused run writes nothing: run it again, same --out
        with open(a.out, "x", encoding="utf-8", newline="\n") as fh:
            json.dump(inv, fh, indent=1)
    print("\n".join(lines))
    return 2 if inv["refusals"] else 0


def cmd_check_unchanged(a):
    require_repo(a.repo)
    refuse_if_script_inside(a.repo)
    if not DIGEST_RE.match(a.digest):
        raise Refuse("not a digest printed by inventory: %s" % a.digest)
    if a.archive and os.path.lexists(a.archive):
        raise Refuse("the archive dir exists: %s (another clone's Step 6 uses it, or an earlier run). Stop: nothing "
                     "has moved. Run inventory again with a new --archive <B>/rehome-<n> and --out <B>/inv-<n>.json"
                     % a.archive)
    now = state_digest(a.repo)
    if now != a.digest:
        print("CHANGED since inventory (%s, now %s): a worktree, ref, stash entry or uncommitted file changed. "
              "Stop: nothing has moved. Find and stop the writer (SKILL.md Step 6 item 1), then run inventory "
              "again with a new --archive" % (a.digest, now))
        return 1
    print("unchanged since inventory: %s" % now)
    return 0


HEAD_LOG_MAX = (3, 2)    # HEAD reflog entries the 6.4 lines write at most: main worktree (clone, a fetch moving the
                         # branch HEAD names, checkout), linked worktree (worktree add: branch entry, reset)


def read_clone_refs(path):
    """{ref: sha} as git clone made them (the clone line writes the file); Refuse when it is missing."""
    if not os.path.isfile(path):
        raise Refuse("cannot verify the new clone: %s is missing (its git clone line writes it), so the refs git "
                     "clone made cannot be told from new ones; check by hand" % path)
    with open(path, encoding="utf-8", errors="surrogateescape") as fh:
        return dict(reversed(l.rstrip("\n").split(" ", 1)) for l in fh if " " in l)


def status_entries(path):
    """[(XY, path)] from `git status --porcelain=v1 --ignored -uall`: untracked AND ignored files, one each."""
    raw, rows, i = git(path, "status", "--porcelain=v1", "--ignored", "-uall", "-z").stdout.split("\0"), [], 0
    while i < len(raw):
        item = raw[i]
        i += 1
        if len(item) < 4:
            continue
        if item[0] in "RC":
            i += 1                                           # skip the rename/copy source path
        rows.append((item[:2], item[3:]))
    return rows


def copied_back(wt, rel, archived, names):
    """An ignored file item 5 copied back: under a name inventory listed, byte-identical to the archived file."""
    if not any(rel == n or (n.endswith("/") and rel.startswith(n)) for n in names):
        return False
    src = os.path.join(archived, rel)
    return os.path.isfile(src) and filecmp.cmp(src, os.path.join(wt, rel), shallow=False)


def new_clone_problems(repo, exp):
    """Differences between the new clone and any stop point of the printed 6.4 lines (items 5 and 6 included)."""
    problems, made, lead = [], {}, exp.get("lead", "origin")

    def made_refs():                                       # read only when needed: Refuse when the file is missing
        if not made:
            made.update(read_clone_refs(exp["clone_refs"]) or {"": ""})
        return made
    rows = [l.split("\0") for l in out(repo, "for-each-ref", "--format=%(refname)%00%(objectname)").splitlines() if l]
    remote = {n: s for n, s in rows if n.startswith("refs/remotes/")}
    for name, sha in rows:
        if name.startswith("refs/remotes/") or name == "refs/stash" or exp["refs"].get(name) == sha:
            continue
        tracking = "refs/remotes/%s/%s" % (lead, name[len("refs/heads/"):])
        if name.startswith("refs/heads/") and remote.get(tracking) == sha:
            continue                                       # the branch git clone itself created, untouched
        if name.startswith(("refs/heads/", "refs/tags/")) and made_refs().get(name) == sha:
            continue                                       # git clone made it (the remote's tags too), untouched
        problems.append("ref %s at %s is not what 6.4 put there" % (name, sha))
    stash = [s for s, _m in reversed(stash_entries(repo))]
    if stash != exp["stash"][:len(stash)]:
        problems.append("stash entries differ from the kept ones (%d now)" % len(stash))
    wts = list_worktrees(repo)
    if norm(wts[0]["path"]) != norm(exp["repo"]):
        problems.append("main worktree is %s" % wts[0]["path"])
    want = {norm(p): (p, w) for p, w in exp["worktrees"].items()}
    ignored = {norm(p): v for p, v in exp["ignored"].items()}
    for w in wts[1:]:
        e = want.get(norm(w["path"]))
        if not e:
            problems.append("worktree %s was added" % w["path"])
        elif w["prunable"] or (w["branch"], w["head"]) != (e[1]["branch"], e[1]["head"]):
            problems.append("worktree %s is not at %s" % (w["path"], e[1]["branch"] or e[1]["head"]))
        elif not os.path.isdir(w["path"]):
            problems.append("worktree %s: its folder is missing" % w["path"])
        elif unexpected_files(w["path"], ignored[norm(w["path"])], [e[1]["head"]]):
            problems.append("worktree %s has uncommitted, untracked or new ignored files" % w["path"])
    listed = {norm(w["path"]) for w in wts}
    problems += ["%s exists but is not a worktree of the new clone" % p
                 for k, (p, _w) in want.items() if os.path.lexists(p) and k not in listed]
    for w in wts:
        if os.path.isdir(w["path"]):
            own = out(w["path"], "for-each-ref", "--format=%(refname)", *[p.rstrip("/") for p in PER_WORKTREE])
            problems += ["per-worktree ref %s in %s" % (r, w["path"]) for r in own.split()]
    if unexpected_files(repo, ignored.get(norm(repo), [None, []]), [exp.get("main_target")]):
        problems.append("uncommitted, untracked or new ignored files in %s" % repo)
    allowed = set(exp["refs"].values()) | set(remote.values()) | {exp["main_head"]}
    allowed |= {w["head"] for w in exp["worktrees"].values()}
    for w in wts:                                          # a commit undone by a reset leaves only its reflog entry
        if not os.path.isdir(w["path"]) or not (w["main"] or norm(w["path"]) in want):
            continue
        log = git(w["path"], "reflog", "show", "--format=%H", "HEAD", "--", check=False).stdout.split()
        limit = HEAD_LOG_MAX[0 if w["main"] else 1]
        if len(log) > limit:
            problems.append("HEAD reflog of %s has %d entries; the 6.4 lines write at most %d"
                            % (w["path"], len(log), limit))
        extra = [s for s in log if s not in allowed]
        if extra and w["main"]:                            # git clone's own entry: the remote's HEAD then
            extra = [s for s in extra if s not in made_refs().values()]
        if extra:
            problems.append("HEAD reflog of %s holds %s, which 6.4 never checked out" % (w["path"], extra[0]))
    head = git(repo, "rev-parse", "--verify", "-q", "HEAD", check=False).stdout.strip()
    if head and head not in allowed:
        problems.append("HEAD is at %s, which 6.4 never checked out" % head)
    return problems


def index_empty(path):
    """The worktree's index holds no entry: its checkout has not run, or failed before writing the index."""
    return not git(path, "ls-files", "-z").stdout


def written_by_checkout(path, rels, commits):
    """The files among rels (relative to path) that a checkout of one of commits wrote: the path is in that commit's
    tree and the file holds that blob (as stored, or after the clean filters and eol conversion its attributes name).
    A checkout that fails part way (a smudge filter, a locked file) leaves them with no index entry (R12-01)."""
    tree = {}
    for c in [c for c in commits if c] + ["HEAD"]:
        r = git(path, "ls-tree", "-r", "-z", c, check=False)
        for e in filter(None, r.stdout.split("\0") if r.returncode == 0 else []):
            meta, rel = e.split("\t", 1)
            tree.setdefault(rel, set()).add(meta.split(" ")[2])
    left, ok = [r for r in rels if r in tree and "\n" not in r and os.path.isfile(os.path.join(path, r))], set()
    for flags in (["--no-filters"], []):                   # as stored first; then as git add would store it
        if not left:
            break
        r = git(path, "hash-object", *flags, "--stdin-paths", stdin="".join(x + "\n" for x in left), check=False)
        hashes = r.stdout.split() if r.returncode == 0 else []
        ok |= {x for x, h in zip(left, hashes) if h in tree[x]}
        left = [x for x in left if x not in ok]
    return ok


def unexpected_files(path, ignored, commits):
    """Status entries no 6.4 stop point (items 5 and 6 included) explains: before a checkout (empty index) every
    tracked file reads as "D " and the files a failed checkout wrote as untracked; an ignored file is fine when item 5
    copied it back unchanged, or it is a Python bytecode cache."""
    rows, empty = status_entries(path), index_empty(path)
    written = written_by_checkout(path, [rel for xy, rel in rows if xy in ("??", "!!")], commits) if empty else set()
    return [rel for xy, rel in rows
            if not ((xy == "D " and empty) or rel in written
                    or (xy == "!!" and (copied_back(path, rel, *ignored) or bytecode_cache(rel))))]


def bytecode_cache(rel):
    """A compiled Python file in a __pycache__ folder: what a hook written in Python leaves behind when it runs (item
    6's check runs the pre-push hook; under `python -I` PYTHONDONTWRITEBYTECODE is ignored). Never anyone's work."""
    parts = rel.replace("\\", "/").split("/")
    return len(parts) >= 2 and parts[-2] == "__pycache__" and parts[-1].endswith(".pyc")


def config_problems(repo, exp):
    """Keys of the new clone's local config (and kept worktrees' config.worktree) that differ from what the 6.4 lines
    set. Tolerated, never compared: what git clone writes for the new repository (core.repositoryformatversion,
    core.bare, extensions.objectformat/refstorage), a probed core.* key the checkout did not have, the upstream git
    clone gives the branch it creates, and a saved key typed back by hand (unset, or exactly as saved). Key names and
    counts only, never values."""
    made = read_clone_refs(exp["clone_refs"])
    problems = []
    optional = exp["config"].get("optional") or {"local": {}, "worktrees": {}}
    saved = {(norm(p) if scope != "local" else "", k): f for p, scope, k, f, ok in exp["config"].get("saves", []) if ok}

    def compare(path, scope, want, opt):
        have = grouped(config_list(path, scope))
        for key in sorted(set(have) | set(want)):
            got, exp_v = have.get(key), want.get(key)
            if got == exp_v:
                continue
            if exp_v is None and key in opt and got == opt[key]:
                continue                                   # typed back by hand, exactly as saved
            if exp_v is None and scope == "--local":
                sub, _dot, name = key[len("branch."):].rpartition(".") if key.startswith("branch.") else ("", "", "")
                if key in CLONE_OWNED or key in CLONE_PROBED:
                    continue
                if sub and "refs/heads/" + sub in made and (name, got) in (("remote", [exp.get("lead", "origin")]),
                                                                          ("merge", ["refs/heads/" + sub])):
                    continue
            where = "" if scope == "--local" else "%s config.worktree " % path
            f = saved.get(("" if scope == "--local" else norm(path), key))
            if f and got is None:
                problems.append("%s%s: still unset; its save file %s holds its values (run its restore line, the "
                                "line before this one)" % (where, shown(key), f))
                continue
            problems.append("%s%s: %d value(s) expected, %d found%s" % (
                where, shown(key), len(exp_v or []), len(got or []),
                " (other values)" if len(exp_v or []) == len(got or []) else ""))
    compare(repo, "--local", exp["config"]["local"], optional["local"])
    for path, want in exp["config"]["worktrees"].items():
        compare(path, "--worktree", want, optional["worktrees"].get(path, {}))
    ordered = exp["config"].get("ordered") or {"local": None, "worktrees": {}}
    for path, scope, want in [(repo, "--local", ordered["local"])] + [(p, "--worktree", w) for p, w in
                                                                     ordered["worktrees"].items()]:
        if want is None:
            continue
        keys = {k for k, _v in want}                       # R16-01: per variable, as git reads them (order_refusals)
        have = [e for e in ordered_entries(config_list(path, scope)) if e[0] in keys]
        for fv in sorted({family_var(k) for k in keys}):
            if [e for e in have if family_var(e[0]) == fv] != [e for e in want if family_var(e[0]) == fv]:
                problems.append("%scredential.* / http.* entries of %s.*%s: not in the checkout's order" % (
                    "" if scope == "--local" else "%s config.worktree " % path, fv[0], fv[1]))
    return problems


MSG_ASIDE = "Restore stopped: the destination exists; this line moved nothing"


def ignored_restore_lines(exp):
    """R12-03: one printed line per ignored file in the new clone (main and kept worktrees) that is neither its
    archived copy, byte for byte, nor a Python bytecode cache: item 6's hook check runs the repository's own hooks,
    which may rewrite an ignored state file (~/.claude's doctrine gate rewrites maintenance/_state/). A file under a
    name inventory listed whose archived copy exists is copied back from the archive (`cp -p`); any other one is
    moved into <archive>/item6-aside/<folder>/ (never deleted, never over an existing file). Undo B then finds every
    ignored file as item 5 left it."""
    archive, lines = os.path.dirname(exp["clone_refs"]), []
    for path, (archived, names) in sorted(exp["ignored"].items()):
        if not os.path.isdir(path):
            continue
        for xy, rel in status_entries(path):
            if xy != "!!" or bytecode_cache(rel) or copied_back(path, rel, archived, names):
                continue
            src, here = os.path.join(archived, rel), os.path.join(path, rel)
            if any(rel == n or (n.endswith("/") and rel.startswith(n)) for n in names) and os.path.isfile(src):
                lines.append("cp -p %s %s" % (q(src), q(here)))
            else:
                dst = os.path.join(archive, "item6-aside", os.path.basename(os.path.normpath(archived)), rel)
                lines.append("if [ -e %s ]; then echo %s >&2; false; else mkdir -p %s && mv %s %s; fi" % (
                    q(dst), q(MSG_ASIDE), q(os.path.dirname(dst)), q(here), q(dst)))
            if CONTROL_RE.search(lines[-1]):
                raise Refuse("an ignored file name in %s holds a newline or other control character: move it into "
                             "%s by hand, then run this command again" % (path, os.path.join(archive, "item6-aside")))
    return lines


def cmd_check_new_clone(a):
    require_repo(a.repo)
    refuse_if_script_inside(a.repo)
    try:
        with open(a.inv, encoding="utf-8") as fh:
            exp = json.load(fh).get("new_clone")
    except (OSError, ValueError):
        exp = None
    if not exp or expected_digest(exp) != a.digest or norm(exp["repo"]) != norm(a.repo):
        raise Refuse("%s is not the inv.json these Undo B lines were printed with (digest %s)" % (a.inv, a.digest))
    if a.config:
        problems = config_problems(a.repo, exp)
        if problems:
            print("CHANGED: the new clone's config is not what the 6.4 lines set (a key Step 6 did not carry, or a "
                  "line that did not run). Stop and run Undo B. %s" % "; ".join(problems[:10]))
            return 1
        print("the new clone's config is what the 6.4 lines set: %d local keys, %d worktree config file(s)"
              % (len(exp["config"]["local"]), len(exp["config"]["worktrees"])))
        for path, scope, key, f, ok in exp["config"].get("saves", []):
            if not ok:
                print("after Step 6, by hand: type back %s (%s, in %s) from %s; no line can set it"
                      % (shown(key), "--local" if scope == "local" else "--worktree", path, f))
        return 0
    if a.ignored:
        lines = ignored_restore_lines(exp)
        if lines:
            print("CHANGED: %d ignored file(s) differ from their archived copy (item 6's hook check writes some). "
                  "Run each line below, in order, then run this command again: it must exit 0" % len(lines))
            print("\n".join(lines))
            return 1
        print("every ignored file in the new clone is its archived copy (or a Python bytecode cache)")
        return 0
    problems = new_clone_problems(a.repo, exp)
    if problems:
        print("CHANGED: someone worked in the new clone, so Undo B would set their work aside. Nothing moved. "
              "%s" % "; ".join(problems[:10]))
        return 1
    print("the new clone is untouched: %d carried refs, %d kept stash entries, %d kept worktrees expected"
          % (len(exp["refs"]), len(exp["stash"]), len(exp["worktrees"])))
    return 0


def cmd_overlap(a):
    require_repo(a.repo)
    objs = read_old_objects(a.old_commits)
    n_c, n_o = overlap_counts(a.repo, read_old(a.old_commits), objs)
    print("old commits still in the object store: %d" % n_c)
    if objs:
        print("changed/dropped blobs, trees and tags still in the object store: %d" % n_o)
    if n_c or n_o:
        print("hint: this copy still holds old history: run Step 6 on it (inventory --archive, then its commands)")
    return 0 if n_c + n_o == 0 else 1


def overlap_counts(repo, old, objs):
    listing = out(repo, "cat-file", "--batch-all-objects", "--batch-check=%(objecttype) %(objectname)")
    commits, others = set(), set()
    for line in listing.splitlines():
        typ, _, sha = line.partition(" ")
        (commits if typ == "commit" else others).add(sha)
    return len(commits & old), len(others & objs)


def cmd_changed(a):
    require_repo(a.purged)
    for b in a.backups:
        require_repo(b)
    backup = set()
    for b in a.backups:
        backup |= rev_list_all(b)
    old = sorted(backup - rev_list_all(a.purged))
    backup_objs = set()
    for b in a.backups:
        backup_objs |= objects_all(b)
    objs = sorted(backup_objs - objects_all(a.purged) - backup)
    with open(a.out, "w", encoding="ascii", newline="\n") as fh:
        fh.write("".join(s + "\n" for s in old) if old else ZERO_MARK + "\n")
    with open(a.out + ".objects", "w", encoding="ascii", newline="\n") as fh:
        fh.write("".join(s + "\n" for s in objs))
    print("changed or dropped commits: %d (backups: %d)" % (len(old), len(a.backups)))
    print("changed or dropped blobs/trees/tags: %d (%s.objects)" % (len(objs), os.path.basename(a.out)))
    if not old:
        print("EMPTY: no commit differs; wrong purged copy or backup? refusing to guess")
        return 1
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="mode", required=True)
    c = sub.add_parser("changed")
    c.add_argument("purged")
    c.add_argument("backups", nargs="+")
    c.add_argument("--out", required=True)
    c.set_defaults(fn=cmd_changed)
    c = sub.add_parser("inventory")
    c.add_argument("repo")
    c.add_argument("old_commits")
    c.add_argument("--out", required=True, help="absent file (<B>/inv-<n>.json, one per clone and run), written "
                                                "only when nothing is refused")
    c.add_argument("--archive", help="absent folder outside every worktree (<B>/rehome-<n>): print the Step 6 "
                                     "commands that move the checkout there")
    c.add_argument("--clone-url", help="the PURGED remote (default: the first url of origin, or of the first remote "
                                       "when there is no origin); that remote's url entries are set back as "
                                       "configured after the clone")
    c.add_argument("--hooks-path", help="confirms the checkout's own core.hooksPath (exactly as configured, when it "
                                        "is not the installer's .git/ora-hooks): 6.4 sets it again in the new clone")
    c.set_defaults(fn=cmd_inventory)
    c = sub.add_parser("overlap")
    c.add_argument("repo")
    c.add_argument("old_commits")
    c.set_defaults(fn=cmd_overlap)
    c = sub.add_parser("check-unchanged", help="the first 6.3 line: exit 1 if the checkout changed since inventory")
    c.add_argument("repo")
    c.add_argument("digest", help="the state digest inventory printed")
    c.add_argument("--archive", help="the archive the 6.3 lines move into: exit 2 if it already exists")
    c.set_defaults(fn=cmd_check_unchanged)
    c = sub.add_parser("check-new-clone", help="Undo B: exit 1 if anyone worked in the new clone")
    c.add_argument("repo")
    c.add_argument("inv", help="the inv.json inventory wrote with these lines")
    c.add_argument("digest", help="the digest printed on the Undo B line")
    c.add_argument("--config", action="store_true", help="the last 6.4 line: compare only the new clone's local "
                                                         "config (and each kept worktree's config.worktree) with what "
                                                         "the 6.4 lines set; exit 1 on any difference")
    c.add_argument("--ignored", action="store_true", help="item 6, after the hook check: print one line per ignored "
                                                          "file that is not its archived copy (restore it from the "
                                                          "archive, or move it aside); exit 1 when it prints any")
    c.set_defaults(fn=cmd_check_new_clone)
    try:
        a = p.parse_args(argv)
    except SystemExit as exc:
        return 2 if exc.code else 0
    for attr in ("purged", "repo", "out", "archive", "old_commits", "inv"):   # never resolved against -C
        if getattr(a, attr, None):
            setattr(a, attr, os.path.abspath(getattr(a, attr)))
    if getattr(a, "backups", None):
        a.backups = [os.path.abspath(b) for b in a.backups]
    try:
        return a.fn(a)
    except Refuse as exc:
        print("REFUSED: %s" % exc)
        return 2
    except subprocess.CalledProcessError as exc:
        print("git failed: %s (exit %d)" % (" ".join(exc.cmd), exc.returncode))
        return 2


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):    # UTF-8 whatever the console code page: printed names stay exact;
        if hasattr(_stream, "reconfigure"):     # a name that cannot be written is refused (check_writable)
            _stream.reconfigure(encoding="utf-8", errors="strict", newline="\n")   # LF: bash runs a tee'd file
    sys.exit(main())
