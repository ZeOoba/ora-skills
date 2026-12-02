"""Tests for local_cleanup.py (stdlib unittest; gated by tools/run_skill_suites.sh).

Real git in temp dirs. The purge is a real `git filter-repo --replace-text` run on a mirror clone
of the backup (SKILL.md Step 3). The FIRST commit holds nothing private, so the purge keeps its SHA
and new branches share it: such branches must NOT count as old history.

v2.4 (round-7 cut, Gabriel: "Cut rehome/restore (Recommended)"): Step 6 is a manual procedure.
`inventory` stays read-only: it classifies, refuses every unsupported layout with a manual fix, and with
--archive prints the Step 6 commands. Every test here that checks the procedure FOLLOWS the printed
commands literally (each line from a script file of its own, as a pasted line runs: R15-04) and then checks the
new clone and the archive; each
refusal's printed fix is applied as printed and inventory then passes. SKILL.md's freeze/unfreeze recipe
is run as written on three remote shapes.

v2.4.1 (round-8 fixes): the scripts run WITHOUT -X utf8 (a pipe, as SKILL.md runs them). The first 6.3 line
re-checks a digest of worktrees, refs, stash entries and uncommitted files (`check-unchanged`). The undo is
printed per stage: Undo A (stopped in 6.3) moves back only folders that are in the archive and absent from
their place; Undo B (git clone ran) first confirms the new clone by its pushurl marker and `check-new-clone`.
Each stop point is followed by its undo and the checkout is compared byte for byte.
"""
import hashlib
import importlib.util
import inspect
import json
import os
import pathlib
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "local_cleanup.py")
SKILL_MD = os.path.join(os.path.dirname(HERE), "SKILL.md")
ENV = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_AUTHOR_NAME="t",
           GIT_AUTHOR_EMAIL="t@example.com", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.com",
           GIT_ALLOW_PROTOCOL="file")
SH = shutil.which("sh") or shutil.which("bash")
BEGIN, END = "# --- Step 6 commands (printed, not run) ---", "# --- end ---"
UNDO_A = "# --- Undo A: you stopped in 6.3 (git clone has not run) ---"
UNDO_B = "# --- Undo B: git clone has run (6.4 started); only before anyone works in the new clone ---"
MARK = "DISABLED-history-purge-new-clone"                   # the new clone's pushurl, set by its git clone line
NC = "MSYS2_ARG_CONV_EXCL='*' "                            # R14-04: every printed git line starts with it
PYEXE = pathlib.PurePath(sys.executable).as_posix()          # R15-05: printed with forward slashes (dash runs it)
PY = "%s -I %s" % (shlex.quote(PYEXE), shlex.quote(SCRIPT))
MSG_A = "Undo A refused: git clone has run (the checkout path is the new clone); run Undo B"
MSG_B1 = "Undo B refused: the archived checkout is missing"
MSG_B2 = "Undo B refused: the checkout path is not the new clone (remote.origin.pushurl is not %s)" % MARK
MSG_B3 = "Undo B refused: it already set the new clone aside (new-clone-aside/repo); run Undo A"
MSG_OWNER = "Undo A refused: this archive belongs to another checkout (its checkout.txt names another path)"
MSG_DST = "Step 6 stopped: the destination exists (another clone's archive?); this line moved nothing"
MSG_TAKEN = ("Undo stopped: a folder's original place was taken again after it was set aside; stop the writer "
             "(SKILL.md Step 6 item 1), then run this undo again")


def git(repo, *args, check=True):
    return subprocess.run(["git", "-C", repo, "-c", "core.autocrlf=false", "-c", "protocol.file.allow=always",
                           "-c", "core.quotepath=false"]
                          + list(args), capture_output=True, encoding="utf-8", errors="surrogateescape",
                          check=check, env=ENV).stdout.strip()


def run(*args, cwd=None):
    """The script as SKILL.md runs it: python -I, no -X utf8, stdout a pipe; its output must be strict UTF-8."""
    return subprocess.run([sys.executable, "-I", SCRIPT] + list(args), capture_output=True,
                          encoding="utf-8", errors="strict", env=ENV, cwd=cwd)


def script_file(script):
    """R15-04: shell text saved as a script file, as an operator pastes or runs it. A native Windows program handing
    text to MSYS sh through `sh -c` halves every `\\\\`; a script file (like a pasted line) keeps it."""
    fd, path = tempfile.mkstemp(suffix=".sh", prefix="line-", dir=TMP.name if TMP else None)
    with os.fdopen(fd, "w", encoding="utf-8", errors="surrogateescape", newline="\n") as fh:
        fh.write(script + "\n")
    return path


def sh(script, cwd=None, env=None, shell=None):
    """Run shell text exactly as printed or documented (POSIX sh, or shell), from a script file (R15-04)."""
    return subprocess.run([shell or SH, script_file(script)], capture_output=True, encoding="utf-8",
                          errors="replace", env=env or ENV, cwd=cwd)


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data if isinstance(data, bytes) else data.encode())


def read(path):
    with open(path, "rb") as fh:
        return fh.read()


def refs(repo):
    out = git(repo, "for-each-ref", "--format=%(objectname) %(refname)")
    return dict(reversed(l.split(" ", 1)) for l in out.splitlines() if l)


def norm(p):
    return os.path.normcase(os.path.normpath(p))


def wt_list(repo):
    """[{path, head, branch, detached, locked, prunable}] from `git worktree list --porcelain`."""
    rows = []
    for line in git(repo, "worktree", "list", "--porcelain").splitlines():
        if line.startswith("worktree "):
            rows.append({"path": norm(line[9:]), "locked": None, "detached": False, "prunable": False,
                         "branch": None, "head": None})
        elif line.startswith("HEAD "):
            rows[-1]["head"] = line[5:]
        elif line.startswith("branch "):
            rows[-1]["branch"] = line[7:]
        elif line == "detached":
            rows[-1]["detached"] = True
        elif line.startswith("locked"):
            rows[-1]["locked"] = line[7:]
        elif line.startswith("prunable"):
            rows[-1]["prunable"] = True
    return rows


def wt_paths(repo):
    return sorted(w["path"] for w in wt_list(repo))


def reflog(repo, name):
    return git(repo, "reflog", "show", "--format=%H", name, "--").split()


def exists(repo, sha):
    return subprocess.run(["git", "-C", repo, "cat-file", "-e", sha], env=ENV,
                          capture_output=True).returncode == 0


class Source:
    """src history: c0 clean root (kept by the purge), c1/c2 hold 'secret', c3 clean; branch old-feature at c2."""

    def __init__(self, root):
        self.root = root
        src = self.src = os.path.join(root, "src")
        subprocess.run(["git", "init", "-q", "-b", "main", src], check=True, env=ENV)
        write(os.path.join(src, "README.md"), "readme\n")
        write(os.path.join(src, ".gitignore"), "*.log\n")
        git(src, "add", "-A")
        git(src, "commit", "-q", "-m", "c0")
        self.c = [git(src, "rev-parse", "HEAD")]
        for i, (name, text) in enumerate([("f.txt", "secret v1\n"), ("f.txt", "secret v2\n"),
                                          ("g.txt", "ok\n")], 1):
            write(os.path.join(src, name), text)
            git(src, "add", "-A")
            git(src, "commit", "-q", "-m", "c%d" % i)
            self.c.append(git(src, "rev-parse", "HEAD"))
            if i == 2:
                git(src, "branch", "old-feature")
        self.backup = os.path.join(root, "backup.git")
        subprocess.run(["git", "clone", "-q", "--mirror", src, self.backup], check=True, env=ENV)
        self.purged = os.path.join(root, "purged.git")
        subprocess.run(["git", "clone", "-q", "--mirror", "--no-local", self.backup, self.purged], check=True,
                       env=ENV)
        rules = os.path.join(root, "rules.txt")
        write(rules, "secret==>[private]\n")
        git(self.purged, "filter-repo", "--force", "--replace-text", rules, "--replace-message", rules)
        self.new_main = git(self.purged, "rev-parse", "refs/heads/main")
        self.old = os.path.join(root, "old-commits.txt")
        r = run("changed", self.purged, self.backup, "--out", self.old)
        assert r.returncode == 0, r.stdout + r.stderr
        self.lib = os.path.join(root, "lib")                      # a submodule's upstream
        subprocess.run(["git", "init", "-q", "-b", "main", self.lib], check=True, env=ENV)
        write(os.path.join(self.lib, "l.txt"), "lib\n")
        git(self.lib, "add", "-A")
        git(self.lib, "commit", "-q", "-m", "lib")

    def live(self, path, origin=None):
        """A clone of src, main re-pointed onto the purged main (so the main checkout is kept history). Its origin
        then names the purged remote, as Step 0-5 leave it (the purge rewrote origin in place; R12-08 refuses a
        --clone-url that serves other refs than origin)."""
        subprocess.run(["git", "clone", "-q", self.src, path], check=True, env=ENV)
        git(path, "fetch", "-q", self.purged, "refs/heads/main:refs/heads/newmain")
        git(path, "checkout", "-q", "-B", "main", "newmain")
        git(path, "remote", "set-url", "origin", origin or self.purged)
        return path


S = None
TMP = None


def setUpModule():
    global S, TMP
    TMP = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
    S = Source(TMP.name)


def tearDownModule():
    TMP.cleanup()


def fresh(name):
    d = os.path.join(TMP.name, name)
    os.makedirs(d)
    return d


def commit_on(repo, parent, msg):
    """A new commit with parent's tree (new history when parent is new history)."""
    return git(repo, "commit-tree", parent + "^{tree}", "-p", parent, "-m", msg)


def add_submodule(wt, name="sub"):
    """Add S.lib as submodule <name> in worktree wt and commit; return the submodule's folder."""
    git(wt, "submodule", "add", "-q", S.lib, name)
    git(wt, "commit", "-q", "-m", "add " + name)
    return os.path.join(wt, name)


def unpushed_submodule_commit(sub):
    """A commit on a new branch in the submodule, then back to the recorded commit (superproject stays clean)."""
    rec = git(sub, "rev-parse", "HEAD")
    git(sub, "switch", "-q", "-c", "wip")
    write(os.path.join(sub, "w.txt"), "unpushed lib work\n")
    git(sub, "add", "w.txt")
    git(sub, "commit", "-q", "-m", "unpushed lib work")
    sha = git(sub, "rev-parse", "HEAD")
    git(sub, "switch", "-q", "--detach", rec)
    return sha


def set_aside(path):
    """Move an earlier run's --out file to <path>.prev-<k> (inventory refuses an existing --out; never delete)."""
    k = 1
    while os.path.lexists("%s.prev-%d" % (path, k)):
        k += 1
    os.rename(path, "%s.prev-%d" % (path, k))


def inventory(live, out, old=None, *extra):
    """inventory as SKILL.md runs it; an earlier run's --out file at the same path is set aside first."""
    if os.path.lexists(out):
        set_aside(out)
    r = run("inventory", live, old or S.old, "--out", out, *extra)
    data = None
    if os.path.isfile(out):
        with open(out, encoding="utf-8") as fh:
            data = json.load(fh)
    elif r.returncode == 2 and "\nREFUSED " in "\n" + r.stdout:                # a refused run writes nothing (R10-01)
        data = {"refusals": refused_lines(r.stdout)}
    return r, data


def refused_lines(stdout):
    """[{path, problem, fix}] from the printed `REFUSED <path>: <problem> -> <fix>` lines."""
    rows = []
    for line in stdout.splitlines():
        if line.startswith("REFUSED ") and not line.startswith("REFUSED: "):
            path, rest = line[len("REFUSED "):].split(": ", 1)
            problem, fix = rest.split(" -> ", 1)
            rows.append({"path": path, "problem": problem, "fix": fix})
    return rows


def load_module():
    spec = importlib.util.spec_from_file_location("local_cleanup", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def block(stdout, first, last):
    """The printed lines strictly between the marker lines first and last."""
    lines = stdout.splitlines()
    assert first in lines and last in lines, stdout
    return lines[lines.index(first) + 1:lines.index(last)]


def follow(lines):
    """Run every non-comment line exactly as printed; each must exit 0. Returns the outputs."""
    outs = []
    for line in lines:
        if line.startswith("#"):
            continue
        r = sh(line)
        if r.returncode != 0:
            raise AssertionError("exit %d: %s\n%s%s" % (r.returncode, line, r.stdout, r.stderr))
        outs.append(r.stdout)
    return outs


def step6(live, d, follow_it=True, url=None, extra=()):
    """inventory --archive <d>/arch --clone-url <purged> [extra], then follow the printed Step 6 commands.
    undo = {"A": Undo A lines, "B": Undo B lines}."""
    arch = os.path.join(d, "arch")
    r, inv = inventory(live, os.path.join(d, "inv.json"), None, "--archive", arch, "--clone-url", url or S.purged,
                       *extra)
    if r.returncode != 0:
        raise AssertionError("inventory exit %d\n%s%s" % (r.returncode, r.stdout, r.stderr))
    cmds = block(r.stdout, BEGIN, UNDO_A)
    undo = {"A": block(r.stdout, UNDO_A, UNDO_B), "B": block(r.stdout, UNDO_B, END)}
    if follow_it:
        follow(cmds)
    return arch, r, inv, cmds, undo


def guarded_mv(src, dst):
    """A printed 6.3 move: refused (non-zero, nothing moved) when the destination exists."""
    q = shlex.quote
    return "if [ -e %s ] || [ -L %s ]; then echo %s >&2; false; else mv %s %s; fi" % (q(dst), q(dst), q(MSG_DST),
                                                                                    q(src), q(dst))


def G(path):
    """The start of a printed `git -C <path>` line (R14-04: Git Bash passes every argument unchanged)."""
    return NC + "git -C %s " % shlex.quote(path)


def clone_line(quoted_url, live, arch, sets=""):
    """The printed 6.4 clone line: clone (sets: its --config transport keys, R14-01), then record the refs it made in
    <arch>/clone-refs.txt."""
    return (NC + "git clone --no-local --no-checkout --origin origin --config remote.origin.pushurl=%s%s %s %s && %s"
            "for-each-ref "
            "--format='%%(objectname) %%(refname)' > %s" % (MARK, sets, quoted_url, shlex.quote(live), G(live),
                                                            shlex.quote(os.path.join(arch, "clone-refs.txt"))))


def undo_b_check(undo):
    """(the Undo B lines before its check-new-clone line, that line)."""
    lines = [l for l in undo["B"] if not l.startswith("#")]
    i = [k for k, l in enumerate(lines) if l.startswith(PY + " check-new-clone ")]
    assert len(i) == 1, lines
    return lines[:i[0]], lines[i[0]]


def follow_until_refused(lines):
    """Run lines as printed until one exits non-zero; return that result (None if every line exits 0)."""
    for line in lines:
        if not line.startswith("#"):
            r = sh(line)
            if r.returncode:
                return r
    return None


def snapshot(roots):
    """{(root index, relative path): sha256 of the bytes, or 'dir'} for every file and folder under each root."""
    snap = {}
    for i, root in enumerate(roots):
        for dirpath, _dirs, files in os.walk(root):
            rel = os.path.relpath(dirpath, root)
            snap[(i, rel)] = "dir"
            for f in files:
                snap[(i, os.path.join(rel, f))] = hashlib.sha256(read(os.path.join(dirpath, f))).hexdigest()
    return snap


def snapshot_diff(a, b):
    return sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))[:10]


def run_fix(cmd, cwd, **subst):
    """Run one printed fix command with its <placeholders> filled in; a destructive command is never run."""
    for k, v in subst.items():
        cmd = cmd.replace("<%s>" % k, v)
    assert not re.match(r"\s*(rm|del|rmdir)\b", cmd) and "reset --hard" not in cmd, "destructive fix: " + cmd
    return sh(cmd, cwd=cwd)


def find_archived(arch, marker):
    """The archived worktree folder under <arch>/worktrees whose name ends with marker."""
    base = os.path.join(arch, "worktrees")
    hits = [os.path.join(base, n) for n in os.listdir(base) if n.endswith(marker)]
    assert len(hits) == 1, (marker, os.listdir(base))
    return hits[0]


def printed_fix(stdout, path, word=""):
    """The backticked commands of the (first) REFUSED line for path whose problem holds word, in order."""
    for line in stdout.splitlines():
        if line.startswith("REFUSED %s: " % path) and word in line.split(" -> ", 1)[0]:
            return re.findall(r"`([^`]+)`", line.split(" -> ", 1)[1])
    raise AssertionError("no REFUSED line for %s (%s):\n%s" % (path, word, stdout))


# ==================================================================== changed / overlap (unchanged)

class ChangedTest(unittest.TestCase):
    def test_changed_excludes_unchanged_root_and_includes_changed(self):
        old = read(S.old).decode().split()
        self.assertEqual(old, sorted(old))
        self.assertNotIn(S.c[0], old)
        for sha in S.c[1:]:
            self.assertIn(sha, old)

    def test_changed_writes_dropped_blobs_and_trees(self):                      # G1-15
        listed = set(read(S.old + ".objects").decode().split())
        self.assertIn(git(S.src, "rev-parse", S.c[1] + ":f.txt"), listed)
        self.assertIn(git(S.src, "rev-parse", S.c[1] + "^{tree}"), listed)
        self.assertNotIn(git(S.src, "rev-parse", S.c[0] + ":README.md"), listed)   # unchanged blob
        self.assertFalse(listed & set(S.c))                                          # commits: own file

    def test_changed_refuses_empty_set_and_bad_path(self):
        d = fresh("changed-refuse")
        out = os.path.join(d, "empty.txt")
        self.assertEqual(run("changed", S.purged, S.purged, "--out", out).returncode, 1)
        self.assertEqual(run("changed", S.purged, os.path.join(d, "nope"), "--out", out).returncode, 2)

    def test_overlap_counts_a_dropped_blob(self):                                # G1-15
        bare = os.path.join(fresh("blob-only"), "b.git")
        subprocess.run(["git", "init", "-q", "--bare", bare], check=True, env=ENV)
        subprocess.run(["git", "-C", bare, "hash-object", "-w", "--stdin"], input=b"secret v1\n", check=True,
                       env=ENV, capture_output=True)
        r = run("overlap", bare, S.old)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertEqual(run("overlap", S.purged, S.old).returncode, 0)


def purge_fixture(t, build):
    """src built by build(src) -> backup mirror, purged mirror (secret -> [private], messages too), old file."""
    src = os.path.join(t, "src")
    subprocess.run(["git", "init", "-q", "-b", "main", src], check=True, env=ENV)
    info = build(src)
    backup, purged = os.path.join(t, "backup.git"), os.path.join(t, "purged.git")
    subprocess.run(["git", "clone", "-q", "--mirror", src, backup], check=True, env=ENV)
    subprocess.run(["git", "clone", "-q", "--mirror", "--no-local", backup, purged], check=True, env=ENV)
    rules = os.path.join(t, "rules.txt")
    write(rules, "secret==>[private]\n")
    git(purged, "filter-repo", "--force", "--replace-text", rules, "--replace-message", rules)
    out = os.path.join(t, "old.txt")
    r = run("changed", purged, backup, "--out", out)
    return src, backup, purged, out, r, info


class ChangedTagOnlyTest(unittest.TestCase):
    def test_changed_includes_a_commit_and_blob_reachable_only_from_a_tag(self):   # G1-05 (L04), L04b
        def build(src):
            write(os.path.join(src, "r.md"), "r\n")
            git(src, "add", "-A")
            git(src, "commit", "-q", "-m", "c0")
            git(src, "checkout", "-q", "--detach")
            write(os.path.join(src, "rel.txt"), "secret in release\n")
            git(src, "add", "-A")
            git(src, "commit", "-q", "-m", "release")
            info = (git(src, "rev-parse", "HEAD"), git(src, "rev-parse", "HEAD:rel.txt"))
            git(src, "tag", "-a", "v1", "-m", "release")
            git(src, "checkout", "-q", "main")
            return info

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
            _src, _b, _p, out, r, (rel, blob) = purge_fixture(t, build)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn(rel, read(out).decode().split())
            self.assertIn(blob, read(out + ".objects").decode().split())


class TagMessageTest(unittest.TestCase):
    def test_annotated_tag_with_a_rewritten_message_on_a_kept_commit_is_old(self):   # L06b
        def build(src):
            write(os.path.join(src, "r.md"), "r\n")
            git(src, "add", "-A")
            git(src, "commit", "-q", "-m", "c0")
            git(src, "tag", "-a", "v0", "-m", "closing price secret 123457")
            write(os.path.join(src, "f.txt"), "secret\n")
            git(src, "add", "-A")
            git(src, "commit", "-q", "-m", "c1")
            return git(src, "rev-parse", "refs/tags/v0")

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
            src, _b, purged, old, r, tagobj = purge_fixture(t, build)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn(tagobj, read(old + ".objects").decode().split())
            live = os.path.join(t, "live")
            subprocess.run(["git", "clone", "-q", src, live], check=True, env=ENV)
            git(live, "fetch", "-q", purged, "refs/heads/main:refs/heads/newmain")
            git(live, "checkout", "-q", "-B", "main", "newmain")
            _r, inv = inventory(live, os.path.join(t, "inv.json"), old)
            self.assertTrue({x["name"]: x["old"] for x in inv["refs"]}["refs/tags/v0"])


# ==================================================================== inventory: classification

class InventoryClassifyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        d = cls.d = fresh("classify")
        c, nm = S.c, S.new_main
        live = cls.live = S.live(os.path.join(d, "live"))
        git(live, "branch", "shares-root", commit_on(live, c[0], "x"))            # unchanged root: NOT old
        empty = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"                          # the empty tree
        git(live, "update-ref", "refs/heads/heartbeat", git(live, "commit-tree", empty, "-m", "hb"))  # orphan
        m = git(live, "commit-tree", nm + "^{tree}", "-p", nm, "-p", c[1], "-m", "merge")
        git(live, "update-ref", "refs/heads/merged-old", m)                         # old via 2nd parent
        git(live, "tag", "lt-old", c[1])
        git(live, "tag", "-a", "at-old", c[2], "-m", "old release")
        git(live, "tag", "-a", "at-new", nm, "-m", "new release")
        git(live, "tag", "-a", "blobtag", "-m", "saved file", c[1] + ":f.txt")      # tag-only dropped blob
        git(live, "tag", "treetag", git(live, "rev-parse", c[1] + "^{tree}"))
        git(live, "tag", "oktag", git(live, "rev-parse", c[0] + ":README.md"))
        git(live, "update-ref", "refs/custom/x", c[1])
        git(live, "update-ref", "refs/original/refs/heads/main", c[3])
        git(live, "branch", "--track", "old-feature", "origin/old-feature")
        git(live, "notes", "add", "-m", "note", nm)                                 # kept notes
        git(live, "notes", "--ref", "oldnotes", "add", "-m", "n", c[1])
        oldnotes = git(live, "rev-parse", "refs/notes/oldnotes")                    # notes commit with an old parent
        git(live, "update-ref", "refs/notes/oldnotes",
            git(live, "commit-tree", oldnotes + "^{tree}", "-p", oldnotes, "-p", c[1], "-m", "n2"))
        # a second backup: an orphan commit pushed after the first backup holds the secret
        late_src = os.path.join(d, "late-src")
        subprocess.run(["git", "clone", "-q", S.src, late_src], check=True, env=ENV)
        git(late_src, "switch", "-q", "--orphan", "late")                       # empty index: holds no old blob
        write(os.path.join(late_src, "late.txt"), "secret pushed late\n")
        git(late_src, "add", "late.txt")
        git(late_src, "commit", "-q", "-m", "late push")
        cls.late = git(late_src, "rev-parse", "HEAD")
        backup2 = os.path.join(d, "backup2.git")
        subprocess.run(["git", "clone", "-q", "--mirror", late_src, backup2], check=True, env=ENV)
        cls.old2 = os.path.join(d, "old2.txt")
        cls.changed2 = run("changed", S.purged, S.backup, backup2, "--out", cls.old2)
        git(live, "fetch", "-q", late_src, "refs/heads/late:refs/heads/late")
        # stash: kept (main), old (old worktree), kept (main); per-worktree refs
        write(os.path.join(live, "README.md"), "s1\n")
        git(live, "stash", "-q")
        ow = cls.ow = os.path.join(d, "ow")
        git(live, "worktree", "add", "-q", "-b", "ow-br", ow, c[2])
        write(os.path.join(ow, "f.txt"), "old stash\n")
        git(ow, "stash", "-q")
        write(os.path.join(live, "README.md"), "s2\n")
        git(live, "stash", "-q")
        cls.stash = reflog(live, "refs/stash")
        kw = cls.kw = os.path.join(d, "kw")
        git(live, "worktree", "add", "-q", "--detach", kw, nm)
        git(ow, "update-ref", "refs/worktree/keep", nm)                       # per-worktree refs of an OLD
        git(ow, "update-ref", "refs/bisect/bad", c[1])                         # worktree stay in the archive
        cls.r1, cls.inv1 = inventory(live, os.path.join(d, "inv1.json"))
        cls.r2, cls.inv2 = inventory(live, os.path.join(d, "inv2.json"), cls.old2)

    def old_flags(self, inv):
        return {(x["name"], x.get("worktree")): x["old"] for x in inv["refs"]}

    def test_inventory_exit_0(self):
        self.assertEqual(self.r1.returncode, 0, self.r1.stdout + self.r1.stderr)

    def test_old_and_kept_refs_in_every_namespace(self):
        flags = {n: o for (n, w), o in self.old_flags(self.inv1).items() if w is None}
        for name in ("refs/heads/old-feature", "refs/heads/merged-old", "refs/heads/ow-br",
                     "refs/remotes/origin/main", "refs/tags/lt-old", "refs/tags/at-old", "refs/custom/x",
                     "refs/original/refs/heads/main", "refs/notes/oldnotes"):
            self.assertTrue(flags[name], name)
        for name in ("refs/heads/main", "refs/heads/newmain", "refs/heads/shares-root", "refs/heads/heartbeat",
                     "refs/tags/at-new", "refs/tags/oktag", "refs/notes/commits", "refs/heads/late"):
            self.assertFalse(flags[name], name)

    def test_tag_only_blob_and_tree_are_old(self):                              # G1-15
        flags = self.old_flags(self.inv1)
        self.assertTrue(flags[("refs/tags/blobtag", None)])
        self.assertTrue(flags[("refs/tags/treetag", None)])

    def test_second_backup_makes_its_commit_old(self):                          # union of backups
        self.assertEqual(self.changed2.returncode, 0, self.changed2.stdout + self.changed2.stderr)
        self.assertIn(self.late, read(self.old2).decode().split())
        self.assertTrue(self.old_flags(self.inv2)[("refs/heads/late", None)])

    def test_stash_entries_classified_each(self):
        self.assertEqual([e["sha"] for e in self.inv1["stash"]], self.stash)
        self.assertEqual([e["old"] for e in self.inv1["stash"]], [False, True, False])
        self.assertNotIn("refs/stash", {x["name"] for x in self.inv1["refs"]})

    def test_old_worktrees_own_refs_neither_refused_nor_carried(self):        # v2.3: they stay in the archive
        names = {x["name"] for x in self.inv1["refs"]}
        self.assertFalse(names & {"refs/worktree/keep", "refs/bisect/bad"})
        ow = [w for w in self.inv1["worktrees"] if norm(w["path"]) == norm(self.ow)][0]
        self.assertEqual(sorted(ow["own_refs"]), ["refs/bisect/bad", "refs/worktree/keep"])
        self.assertEqual(self.inv1["refusals"], [])

    def test_worktrees_classified(self):
        old = {norm(w["path"]): w["old"] for w in self.inv1["worktrees"]}
        self.assertEqual(old, {norm(self.live): False, norm(self.ow): True, norm(self.kw): False})

    def test_table_printed(self):
        out = self.r1.stdout
        self.assertIn("OLD", out)
        self.assertIn("KEPT", out)
        self.assertIn("refs/heads/old-feature", out)


# ==================================================================== inventory: refusals

class InventoryRefusalTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        d = fresh("refuse")
        c, nm = S.c, S.new_main
        live = cls.live = S.live(os.path.join(d, "live"))
        cls.wt = {}

        def add(name, start, *flags):
            path = cls.wt[name] = os.path.join(d, name)
            git(live, "worktree", "add", "-q", *flags, path, start)
            return path

        write(os.path.join(add("k-mod", nm, "--detach"), "README.md"), "edited\n")
        write(os.path.join(add("k-untr", nm, "--detach"), "notes ü.txt"), "untracked\n")
        st = add("k-staged", nm, "--detach")
        write(os.path.join(st, "README.md"), "staged version\n")
        git(st, "add", "README.md")
        write(os.path.join(st, "README.md"), "work tree version\n")
        bi = add("k-busy", nm, "--detach")
        git(bi, "bisect", "start")
        sm = add("k-sub", nm, "-b", "k-sub-br")
        cls.sub_commit = unpushed_submodule_commit(add_submodule(sm))
        od = add("o-dirty", c[2], "-b", "o-dirty-br")
        write(os.path.join(od, "f.txt"), "dirty old\n")
        write(os.path.join(od, "u.txt"), "untracked old\n")
        ob = add("o-busy", c[2], "-b", "o-busy-br")
        git(ob, "bisect", "start")
        gone = add("k-gone", nm, "--detach")
        os.rename(gone, gone + "-moved")
        # v2.3 refusals: layouts outside the supported set
        nested = cls.wt["k-nested"] = os.path.join(live, ".wt", "k-nested")     # inside the main folder
        git(live, "worktree", "add", "-q", "--detach", nested, nm)
        host = add("o-host", c[2], "-b", "o-host-br")                           # OLD, holding a KEPT one
        inner = cls.wt["k-in-old"] = os.path.join(host, "inner")
        git(live, "worktree", "add", "-q", "-b", "inner-br", inner, nm)
        git(live, "worktree", "add", "-q", "--orphan", "-b", "fresh", os.path.join(d, "k-unborn"))
        cls.wt["k-unborn"] = os.path.join(d, "k-unborn")
        pw = add("k-perwt", nm, "--detach")
        git(pw, "update-ref", "refs/worktree/keep", nm)
        add("k-lost", commit_on(live, nm, "no ref reaches this"), "--detach")
        cls.r, cls.inv = inventory(live, os.path.join(d, "inv.json"))
        cls.ra = run("inventory", live, S.old, "--out", os.path.join(d, "inv-a.json"), "--archive",
                     os.path.join(d, "arch"), "--clone-url", S.purged)
        cls.problems = {}
        for x in cls.inv["refusals"]:
            cls.problems.setdefault(norm(x["path"]), []).append(x["problem"])

    def assert_refused(self, name, word):
        self.assertEqual(self.r.returncode, 2, self.r.stdout + self.r.stderr)
        found = self.problems.get(norm(self.wt[name]), [])
        self.assertTrue(any(word in p for p in found), (name, found))
        self.assertIn(self.wt[name], self.r.stdout)

    def test_kept_dirty_worktree_refused(self):
        self.assert_refused("k-mod", "modified")

    def test_kept_untracked_files_refused(self):
        self.assert_refused("k-untr", "untracked")

    def test_kept_staged_only_content_refused(self):
        self.assert_refused("k-staged", "staged-only")

    def test_kept_operation_in_progress_refused(self):
        self.assert_refused("k-busy", "in progress")

    def test_kept_initialised_submodule_refused(self):                         # v2.3: never carried
        self.assert_refused("k-sub", "initialised submodule")

    def test_worktree_nested_in_the_main_folder_refused(self):                 # R5-02
        self.assert_refused("k-nested", "nested inside %s" % self.live)

    def test_kept_worktree_nested_in_an_old_worktree_refused(self):            # R5-08 (correctness F6)
        self.assert_refused("k-in-old", "nested inside %s" % self.wt["o-host"])

    def test_unborn_branch_refused(self):                                       # R5-03
        self.assert_refused("k-unborn", "unborn")

    def test_per_worktree_ref_in_a_kept_worktree_refused(self):
        self.assert_refused("k-perwt", "per-worktree ref")

    def test_kept_detached_head_no_carried_ref_reaches_refused(self):
        self.assert_refused("k-lost", "no carried ref reaches")

    def test_operation_in_progress_in_an_old_worktree_refused(self):           # a session is mid-operation there
        self.assert_refused("o-busy", "in progress")

    def test_missing_worktree_folder_refused(self):
        self.assert_refused("k-gone", "missing")

    def test_dirty_old_worktree_allowed(self):
        self.assertNotIn(norm(self.wt["o-dirty"]), self.problems)

    def test_each_refusal_names_what_to_do(self):
        self.assertTrue(all(x["fix"] for x in self.inv["refusals"]))
        self.assertIn("REFUSED", self.r.stdout)

    def test_refused_with_archive_prints_no_step_6_command(self):              # N24
        self.assertEqual(self.ra.returncode, 2, self.ra.stdout)
        self.assertIn("REFUSED", self.ra.stdout)
        for marker in (BEGIN, UNDO_A, UNDO_B, END, "check-unchanged", "git clone", "mv "):
            self.assertNotIn(marker, self.ra.stdout)

    def test_unchanged_skip_worktree_file_not_refused(self):                   # N43
        d = fresh("skip-unchanged")
        live = S.live(os.path.join(d, "live"))
        git(live, "update-index", "--skip-worktree", "g.txt")
        git(live, "update-index", "--assume-unchanged", "README.md")
        r, inv = inventory(live, os.path.join(d, "inv.json"))
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertEqual(inv["refusals"], [])

class RefusalInstructionTest(unittest.TestCase):
    """v2.3: each refusal prints a manual instruction; applied exactly as printed, inventory then passes."""

    def live(self, name):
        d = fresh(name)
        return d, S.live(os.path.join(d, "live"))

    def refused_then_fixed(self, d, live, instruction, fix, word, paths=None):
        r, inv = inventory(live, os.path.join(d, "inv1.json"))
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertTrue(inv["refusals"] and all(word in x["problem"] for x in inv["refusals"]), inv["refusals"])
        if paths:                                                               # every case named, by its worktree
            self.assertEqual(sorted(norm(x["path"]) for x in inv["refusals"]), sorted(norm(p) for p in paths))
        self.assertIn(instruction.replace("`git ", "`" + NC + "git "), r.stdout)   # R15-06: prefixed
        fix()
        r, inv = inventory(live, os.path.join(d, "inv2.json"))
        self.assertEqual(r.returncode, 0, r.stdout)
        return {x["name"]: x for x in inv["refs"]}

    def test_unborn_branch_in_a_linked_worktree_then_commit(self):            # R5-03 (C)
        d, live = self.live("fix-unborn-wt")
        wt = os.path.join(d, "wt")
        git(live, "worktree", "add", "-q", "--orphan", "-b", "fresh", wt)
        refs_ = self.refused_then_fixed(d, live, "`git commit --allow-empty -m start`",
                                        lambda: git(wt, "commit", "-q", "--allow-empty", "-m", "start"), "unborn")
        self.assertTrue(refs_["refs/heads/fresh"]["carry"])

    def test_unborn_branch_in_the_main_worktree_then_commit(self):             # R5-03 (B)
        d, live = self.live("fix-unborn-main")
        git(live, "switch", "-q", "--orphan", "fresh")
        refs_ = self.refused_then_fixed(d, live, "`git commit --allow-empty -m start`",
                                        lambda: git(live, "commit", "-q", "--allow-empty", "-m", "start"), "unborn")
        self.assertTrue(refs_["refs/heads/fresh"]["carry"])

    def test_nested_worktree_then_worktree_move(self):                          # R5-02
        d, live = self.live("fix-nested")
        inner = os.path.join(live, ".wt", "inner")
        git(live, "worktree", "add", "-q", "-b", "inner-br", inner, S.new_main)
        self.refused_then_fixed(d, live, "`git worktree move -f -f <path> <new path outside every worktree>`",
                                lambda: git(live, "worktree", "move", inner, os.path.join(d, "inner")), "nested")

    def test_per_worktree_refs_then_branch_and_delete(self):
        d, live = self.live("fix-perwt")
        wt = os.path.join(d, "wt")
        git(live, "worktree", "add", "-q", "-b", "wt-br", wt, S.new_main)
        git(wt, "update-ref", "refs/worktree/keep", S.new_main)
        git(live, "update-ref", "refs/bisect/good", S.new_main)                 # the main worktree's own

        def fix():
            for where, ref, name in ((wt, "refs/worktree/keep", "keep-wt"), (live, "refs/bisect/good", "good-main")):
                git(where, "branch", name, ref)
                git(where, "update-ref", "-d", ref)
        refs_ = self.refused_then_fixed(d, live, "`git branch <name> <ref>`, then `git update-ref -d <ref>`", fix,
                                        "per-worktree ref", paths=[wt, live])
        self.assertTrue(refs_["refs/heads/keep-wt"]["carry"] and refs_["refs/heads/good-main"]["carry"])

    def test_detached_head_no_carried_ref_reaches_then_branch(self):           # was R4-04's detached main
        d, live = self.live("fix-unreached")
        wt = os.path.join(d, "wt")
        git(live, "worktree", "add", "-q", "--detach", wt, commit_on(live, S.new_main, "only HEAD reaches it"))
        git(live, "checkout", "-q", "--detach", commit_on(live, S.new_main, "main detached here"))
        wt2, remote_only = os.path.join(d, "wt2"), commit_on(live, S.new_main, "only a remote-tracking ref")
        git(live, "update-ref", "refs/remotes/other/x", remote_only)              # never carried
        git(live, "worktree", "add", "-q", "--detach", wt2, remote_only)
        refs_ = self.refused_then_fixed(d, live, "`git branch <name>` in that worktree", lambda: (
            git(wt, "branch", "saved-wt"), git(live, "branch", "saved-main"), git(wt2, "branch", "saved-wt2")),
            "no carried ref reaches", paths=[wt, live, wt2])
        self.assertTrue(refs_["refs/heads/saved-wt"]["carry"])

    def test_carried_ref_holding_a_purged_blob_then_rebuild(self):             # R5-04 (inventory check)
        d, live = self.live("fix-purged-blob")
        blob = git(live, "rev-parse", S.c[1] + ":f.txt")
        tree = subprocess.run(["git", "-C", live, "mktree"], input="100644 blob %s\tf.txt\n" % blob,
                              capture_output=True, encoding="utf-8", env=ENV, check=True).stdout.strip()
        old_tip = git(live, "commit-tree", tree, "-p", S.new_main, "-m", "re-add")
        git(live, "update-ref", "refs/heads/readd", old_tip)
        refs_ = self.refused_then_fixed(d, live, "rebuild it without that content", lambda: git(
            live, "update-ref", "refs/heads/readd", commit_on(live, S.new_main, "rebuilt"), old_tip), "purged")
        self.assertTrue(refs_["refs/heads/readd"]["carry"])
        self.assertIn(old_tip, reflog(live, "refs/heads/readd"))                 # the old tip stays in the reflog

    def test_step_6_2_recipe_keeps_no_purged_object(self):                      # R5-04 (SKILL.md recipe)
        d, live = self.live("fix-recipe")
        git(live, "branch", "old-feature", "origin/old-feature")
        old_tip = git(live, "rev-parse", "refs/heads/old-feature")
        wrong = git(live, "commit-tree", old_tip + "^{tree}", "-p", S.new_main, "-m", "v2.2.1 recipe")
        git(live, "update-ref", "refs/heads/old-feature", wrong, old_tip)       # the round-5 recipe: refused

        B = os.path.join(d, "B")                                                # verify.git = the purged
        subprocess.run(["git", "clone", "-q", "--bare", S.purged, os.path.join(B, "verify.git")], check=True, env=ENV)
        subprocess.run(["git", "clone", "-q", "--mirror", S.backup, os.path.join(B, "mirror.git")], check=True,
                       env=ENV)                                                 # the backup sits next to it

        def recipe():                                                           # SKILL.md Step 6 item 0b, literally
            with open(SKILL_MD, encoding="utf-8") as fh:
                item = [l for l in fh.read().splitlines() if l.startswith("0b. ")][0]
            steps = [c for c in re.findall(r"`([^`]+)`", item) if "<branch>" in c]
            self.assertEqual(len(steps), 3, steps)
            script = "\n".join(c.replace("<branch>", "old-feature").replace("<B>", B.replace(os.sep, "/"))
                               for c in steps)
            res = sh(script, cwd=live)
            self.assertEqual(res.returncode, 0, script + res.stdout + res.stderr)
        refs_ = self.refused_then_fixed(d, live, "SKILL.md Step 6 item 0b", recipe, "purged")
        self.assertTrue(refs_["refs/heads/old-feature"]["carry"])
        self.assertEqual(refs_["refs/heads/old-feature"]["sha"], git(S.purged, "rev-parse", "refs/heads/old-feature"))
        self.assertIn(wrong, reflog(live, "refs/heads/old-feature"))           # the pinned old tip, in the reflog


class InventoryInputTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        d = cls.d = fresh("input")
        cls.live = S.live(os.path.join(d, "live"))
        cls.wt = os.path.join(d, "wt")
        git(cls.live, "worktree", "add", "-q", "--detach", cls.wt, S.new_main)
        os.makedirs(os.path.join(cls.live, "sub"))

    def test_linked_worktree_or_subfolder_as_repo_refused(self):
        for repo in (self.wt, os.path.join(self.live, "sub")):
            r, _ = inventory(repo, os.path.join(self.d, "inv-x.json"))
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
            self.assertIn("main worktree", r.stdout)

    def test_separate_git_dir_refused(self):
        sep = os.path.join(self.d, "sep")
        subprocess.run(["git", "clone", "-q", "--separate-git-dir", os.path.join(self.d, "sep.git"), S.purged, sep],
                       check=True, env=ENV, capture_output=True)
        r, _ = inventory(sep, os.path.join(self.d, "inv-sep.json"))
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("separate git dir", r.stdout)

    # ---- the old-commits file (R4-08: T10, T11)
    def test_missing_old_commits_file_refused(self):                             # R5-06 (I01)
        nope = os.path.join(self.d, "no-such-old-commits.txt")
        r, _ = inventory(self.live, os.path.join(self.d, "inv-nope.json"), nope)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("REFUSED: old-commits file not found: %s" % nope, r.stdout.splitlines())
        r = run("overlap", self.live, nope)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)

    def test_empty_old_commits_file_refused(self):
        empty = os.path.join(self.d, "empty.txt")
        write(empty, "")
        r, _ = inventory(self.live, os.path.join(self.d, "inv-empty.json"), empty)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("empty", r.stdout)

    def test_zero_commit_file_written_by_changed_accepted(self):
        zero = os.path.join(self.d, "zero.txt")
        self.assertEqual(run("changed", S.purged, S.purged, "--out", zero).returncode, 1)
        r, _ = inventory(self.live, os.path.join(self.d, "inv-zero.json"), zero)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_malformed_old_commits_line_refused(self):
        bad = os.path.join(self.d, "bad.txt")
        write(bad, "".join(s + "\n" for s in read(S.old).decode().split()[:-1]) + S.c[1][:20] + "\n")
        r, _ = inventory(self.live, os.path.join(self.d, "inv-bad.json"), bad)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("malformed", r.stdout)

    def test_long_sha_line_refused(self):                                       # N73
        for n, extra in ((41, "a" * 41), (64, "b" * 63 + "z"), (65, "c" * 65)):
            bad = os.path.join(self.d, "long%d.txt" % n)
            write(bad, read(S.old).decode() + extra + "\n")
            r, _ = inventory(self.live, os.path.join(self.d, "inv-long.json"), bad)
            self.assertEqual(r.returncode, 2, (n, r.stdout))
            self.assertIn("1 malformed line(s)", r.stdout)
        ok = os.path.join(self.d, "sha256.txt")                                 # a SHA-256 line is well formed
        write(ok, read(S.old).decode() + "d" * 64 + "\n")
        r, _ = inventory(self.live, os.path.join(self.d, "inv-256.json"), ok)
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_relative_origin_url_resolved_against_the_checkout(self):          # R7-06 (correctness F4)
        d = fresh("rel-origin")
        live = S.live(os.path.join(d, "deep", "er", "live"))
        rel = os.path.relpath(S.purged, live).replace(os.sep, "/")
        git(live, "remote", "set-url", "origin", rel)
        arch = os.path.join(d, "arch")
        r = run("inventory", live, S.old, "--out", os.path.join(d, "inv.json"), "--archive", arch, cwd=d)
        self.assertEqual(r.returncode, 0, r.stdout)
        clone = [l for l in block(r.stdout, BEGIN, UNDO_A) if l.startswith(NC + "git clone")]
        self.assertEqual(clone, [clone_line(shlex.quote(os.path.normpath(S.purged)), live, arch)])
        follow(block(r.stdout, BEGIN, UNDO_A))
        self.assertEqual(git(live, "rev-parse", "main"), S.new_main)

    def test_https_origin_printed_exactly_as_configured(self):                # R8-03 (T28)
        d = fresh("https-origin")
        live = S.live(os.path.join(d, "live"))
        url = "https://example.invalid/o/purged.git"
        git(live, "remote", "set-url", "origin", url)
        env = env_with_global(os.path.join(d, "global.gitconfig"))            # the operator's global config: the
        sh_env(env, "git config --global %s %s" % (                            # clone line reads it too (R13-03)
            shlex.quote("url.%s.insteadOf" % S.purged.replace(os.sep, "/")), url))
        r = run_env(env, "inventory", live, S.old, "--out", os.path.join(d, "inv.json"), "--archive",
                    os.path.join(d, "arch"), cwd=d)
        self.assertEqual(r.returncode, 0, r.stdout)
        clone = [l for l in block(r.stdout, BEGIN, UNDO_A) if l.startswith(NC + "git clone")]
        self.assertEqual(clone, [clone_line(url, live, os.path.join(d, "arch"))])
        self.assertIn(" %s %s && " % (url, shlex.quote(live)), clone[0])          # the URL as given, not a path

    def test_unreachable_purged_remote_refused(self):                         # inventory reads the remote's names
        d = fresh("unreachable")
        live = S.live(os.path.join(d, "live"))
        r = run("inventory", live, S.old, "--out", os.path.join(d, "inv.json"), "--archive",
                os.path.join(d, "arch"), "--clone-url", os.path.join(d, "no-such.git"))
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertIn("REFUSED: cannot read the purged remote", r.stdout)
        self.assertNotIn(BEGIN, r.stdout)

    def test_carried_name_beside_a_name_git_clone_makes_refused_then_renamed(self):   # R8-05 (3)
        d = fresh("df-conflict")
        remote = os.path.join(d, "remote.git")
        subprocess.run(["git", "clone", "-q", "--mirror", "--no-local", S.purged, remote], check=True, env=ENV)
        git(remote, "tag", "v1", S.new_main)
        live = S.live(os.path.join(d, "live"), remote)                          # origin: the purged remote
        git(live, "checkout", "-q", "--detach")
        git(live, "branch", "-D", "main", "newmain")
        git(live, "checkout", "-q", "-b", "main/fix")                           # beside the remote's default main
        git(live, "tag", "v1/rc", S.new_main)                                   # beside the tag v1 it serves
        r = run("inventory", live, S.old, "--out", os.path.join(d, "inv.json"), "--archive",
                os.path.join(d, "arch"), "--clone-url", remote)
        self.assertEqual(r.returncode, 2, r.stdout)
        for name, other in (("refs/heads/main/fix", "refs/heads/main"), ("refs/tags/v1/rc", "refs/tags/v1")):
            self.assertIn("REFUSED %s: carried ref %s cannot sit beside %s" % (live, name, other), r.stdout)
        fix = printed_fix(r.stdout, live, "refs/heads/main/fix")
        self.assertEqual(run_fix(fix[0], live, old="main/fix", new="main-fix").returncode, 0)
        for cmd in fix[1:]:
            self.assertEqual(run_fix(cmd, live, old="v1/rc", new="v1-rc").returncode, 0)
        arch, r, _inv, cmds, _undo = step6(live, d, url=remote)                 # now accepted and followed
        self.assertEqual(git(live, "rev-parse", "refs/heads/main-fix"), S.new_main)
        self.assertEqual(git(live, "rev-parse", "refs/tags/v1-rc"), S.new_main)

    def test_carried_tag_that_is_a_prefix_of_a_remote_tag_refused(self):     # R9-04, NC03
        d = fresh("df-conflict-prefix")
        remote = os.path.join(d, "remote.git")
        subprocess.run(["git", "clone", "-q", "--mirror", "--no-local", S.purged, remote], check=True, env=ENV)
        git(remote, "tag", "v1/x", S.new_main)                                  # git clone makes refs/tags/v1/x
        live = S.live(os.path.join(d, "live"))
        git(live, "tag", "v1", S.new_main)                                      # so +refs/tags/v1 cannot be fetched
        r = run("inventory", live, S.old, "--out", os.path.join(d, "inv.json"), "--archive",
                os.path.join(d, "arch"), "--clone-url", remote)
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertIn("REFUSED %s: carried ref refs/tags/v1 cannot sit beside refs/tags/v1/x" % live, r.stdout)
        self.assertNotIn(BEGIN, r.stdout)

    def test_carried_branch_beside_a_non_default_remote_branch_accepted(self):   # R9-09, NC05
        d = fresh("df-no-conflict")
        remote = os.path.join(d, "remote.git")
        subprocess.run(["git", "clone", "-q", "--mirror", "--no-local", S.purged, remote], check=True, env=ENV)
        git(remote, "update-ref", "refs/heads/feature/x", S.new_main)           # only origin/feature/x is made
        live = S.live(os.path.join(d, "live"), remote)                          # origin: the purged remote
        git(live, "branch", "feature", S.new_main)
        arch, r, _inv, cmds, _undo = step6(live, d, url=remote)                 # accepted; every line exits 0
        self.assertNotIn("REFUSED", r.stdout)
        self.assertEqual(git(live, "rev-parse", "refs/heads/feature"), S.new_main)
        self.assertEqual(git(live, "rev-parse", "refs/remotes/origin/feature/x"), S.new_main)

    def test_relative_clone_url_resolved_against_the_working_directory(self):  # R7-06, N25
        d = fresh("rel-clone-url")
        live = S.live(os.path.join(d, "live"))
        rel = os.path.relpath(S.purged, d)
        r = run("inventory", live, S.old, "--out", os.path.join(d, "inv.json"), "--archive",
                os.path.join(d, "arch"), "--clone-url", rel, cwd=d)
        self.assertEqual(r.returncode, 0, r.stdout)
        cmds = block(r.stdout, BEGIN, UNDO_A)
        self.assertIn(shlex.quote(os.path.normpath(S.purged)), [l for l in cmds if l.startswith(NC + "git clone")][0])
        follow(cmds)                                                            # run from the test's own folder
        self.assertEqual(git(live, "rev-parse", "main"), S.new_main)

class InventoryMoreRefusalTest(unittest.TestCase):
    """Cases a re-clone cannot carry, and one it can (R4-12: T02, T04, F6)."""

    def test_kept_submodule_dirty_with_ignore_dirty_refused(self):             # T02
        d = fresh("dirty-sub-ign")
        live = S.live(os.path.join(d, "live"))
        k = os.path.join(d, "wts", "k")
        git(live, "worktree", "add", "-q", "-b", "k-br", k, S.new_main)
        sub = add_submodule(k)
        git(live, "config", "submodule.sub.ignore", "dirty")                   # superproject status stays quiet
        write(os.path.join(sub, "l.txt"), "uncommitted lib edit\n")
        self.assertEqual(git(k, "status", "--porcelain"), "")
        r, inv = inventory(live, os.path.join(d, "inv.json"))
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertTrue(any("initialised submodule" in x["problem"] for x in inv["refusals"]), inv["refusals"])

    def test_uninitialised_submodule_not_inspected(self):                       # T04
        d = fresh("uninit")
        live = S.live(os.path.join(d, "live"))
        k = os.path.join(d, "wts", "k")
        git(live, "worktree", "add", "-q", "-b", "k-br", k, S.new_main)
        add_submodule(k)
        git(k, "submodule", "deinit", "-q", "-f", "sub")                         # v2.3: an initialised one is refused
        git(k, "update-ref", "refs/heads/k-local", commit_on(k, git(k, "rev-parse", "HEAD"), "local work"))
        k2 = os.path.join(d, "wts", "k2")
        git(live, "worktree", "add", "-q", "--detach", k2, "k-br")              # same commit, submodule NOT initialised
        os.makedirs(os.path.join(k2, "sub"), exist_ok=True)
        r, inv = inventory(live, os.path.join(d, "inv.json"))
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertEqual([w["submodules"] for w in inv["worktrees"] if norm(w["path"]) == norm(k2)], [[]])

    def test_skip_worktree_file_with_local_changes_refused(self):              # F6
        d = fresh("skipwt")
        live = S.live(os.path.join(d, "live"))
        write(os.path.join(live, "g.txt"), "LOCAL EDIT never committed\n")
        git(live, "update-index", "--skip-worktree", "g.txt")
        write(os.path.join(live, "README.md"), "hidden edit\n")
        git(live, "update-index", "--assume-unchanged", "README.md")
        self.assertEqual(git(live, "status", "--porcelain"), "")
        sp = os.path.join(d, "wt-sparse")                                       # sparse: skip-worktree, absent: fine
        git(live, "worktree", "add", "-q", "-b", "sp", sp, "main")
        git(sp, "sparse-checkout", "set", "--no-cone", "/README.md")
        r, inv = inventory(live, os.path.join(d, "inv.json"))
        self.assertEqual(r.returncode, 2, r.stdout)
        sparse = [x for x in inv["refusals"] if "core.sparsecheckout" in x["problem"]]   # R11-02: its patterns
        self.assertEqual([(norm(x["path"]), x["fix"].startswith("`" + NC + "git sparse-checkout disable` there"))   # live in
                          for x in sparse], [(norm(sp), True)])                  # .git, which the new clone lacks
        problems = [x["problem"] for x in inv["refusals"] if x not in sparse]   # its absent files are not changes
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("g.txt", problems[0])
        self.assertIn("README.md", problems[0])
        self.assertIn("skip-worktree", problems[0])




class RefusalPrintedFixTest(unittest.TestCase):
    """v2.4: the printed fix (its backticked commands, in order) is run exactly as printed; inventory then passes."""

    def test_hidden_changes_then_the_two_printed_commands_then_stash(self):    # R6-03
        d = fresh("fix-hidden")
        live = S.live(os.path.join(d, "live"))
        write(os.path.join(live, "g.txt"), "LOCAL EDIT never committed\n")
        git(live, "update-index", "--skip-worktree", "g.txt")
        write(os.path.join(live, "README.md"), "hidden edit\n")
        git(live, "update-index", "--assume-unchanged", "README.md")
        r, _inv = inventory(live, os.path.join(d, "inv1.json"))
        self.assertEqual(r.returncode, 2, r.stdout)
        fix = printed_fix(r.stdout, live)
        self.assertEqual(fix, [NC + "git update-index --no-skip-worktree <file>",
                               NC + "git update-index --no-assume-unchanged <file>", NC + "git stash"])
        for f in ("g.txt", "README.md"):
            for cmd in fix[:2]:
                res = run_fix(cmd, live, file=f)
                self.assertEqual(res.returncode, 0, cmd + res.stderr)
        self.assertEqual(run_fix(fix[2], live).returncode, 0)                  # the printed `git stash`
        r, _inv = inventory(live, os.path.join(d, "inv2.json"))
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn(b"LOCAL EDIT never committed", subprocess.run(
            ["git", "-C", live, "show", "stash@{0}:g.txt"], capture_output=True, env=ENV).stdout)
        self.assertIn(b"hidden edit", subprocess.run(
            ["git", "-C", live, "show", "stash@{0}:README.md"], capture_output=True, env=ENV).stdout)

    def test_locked_nested_worktree_then_printed_move_keeps_the_lock(self):    # correctness F4
        d = fresh("fix-nested-locked")
        live = S.live(os.path.join(d, "live"))
        inner, new = os.path.join(live, ".wt", "inner"), os.path.join(d, "inner")
        git(live, "worktree", "add", "-q", "-b", "inner-br", inner, S.new_main)
        git(live, "worktree", "lock", "--reason", "on a USB stick", inner)
        r, _inv = inventory(live, os.path.join(d, "inv1.json"))
        self.assertEqual(r.returncode, 2, r.stdout)
        fix = printed_fix(r.stdout, inner)
        self.assertEqual(len(fix), 1, fix)
        res = sh(fix[0].replace("<path>", shlex.quote(inner)).replace(
            "<new path outside every worktree>", shlex.quote(new)), cwd=live)
        self.assertEqual(res.returncode, 0, res.stderr)
        r, _inv = inventory(live, os.path.join(d, "inv2.json"))
        self.assertEqual(r.returncode, 0, r.stdout)
        rows = {w["path"]: w for w in wt_list(live)}
        self.assertEqual(rows[norm(new)]["locked"], "on a USB stick")

    def test_main_inside_a_linked_worktree_then_printed_fix(self):             # T037
        d = fresh("fix-main-in-wt")
        live = S.live(os.path.join(d, "live"))
        host = os.path.join(d, "host")
        git(live, "worktree", "add", "-q", "-b", "host-br", host, S.new_main)
        main = os.path.join(host, "inner-main")
        os.rename(live, main)
        git(main, "worktree", "repair")
        r, inv = inventory(main, os.path.join(d, "inv1.json"))
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertTrue(any("the main checkout is inside worktree %s" % host in x["problem"]
                            for x in inv["refusals"]), inv["refusals"])
        fix = printed_fix(r.stdout, main)
        moved = os.path.join(d, "main2")
        res = sh(fix[0].replace("<main>", shlex.quote(main)).replace(
            "<new path outside every worktree>", shlex.quote(moved)), cwd=d)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(fix[1], NC + "git worktree repair")
        self.assertEqual(sh(fix[1], cwd=moved).returncode, 0)
        r, _inv = inventory(moved, os.path.join(d, "inv2.json"))
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_carried_tag_and_notes_holding_a_purged_blob_refused_then_rebuild(self):   # T016
        d = fresh("fix-purged-tag")
        live = S.live(os.path.join(d, "live"))
        blob = git(live, "rev-parse", S.c[1] + ":f.txt")
        tree = subprocess.run(["git", "-C", live, "mktree"], input="100644 blob %s\tf.txt\n" % blob,
                              capture_output=True, encoding="utf-8", env=ENV, check=True).stdout.strip()
        tip = git(live, "commit-tree", tree, "-p", S.new_main, "-m", "re-add on new history")
        git(live, "tag", "release-readd", tip)
        git(live, "update-ref", "refs/notes/readd", tip)
        r, inv = inventory(live, os.path.join(d, "inv1.json"))
        self.assertEqual(r.returncode, 2, r.stdout)
        problems = sorted(x["problem"] for x in inv["refusals"])
        self.assertEqual(problems, ["ref refs/notes/readd reaches 1 purged blob/tree/tag object(s)",
                                    "ref refs/tags/release-readd reaches 1 purged blob/tree/tag object(s)"])
        for ref in ("refs/tags/release-readd", "refs/notes/readd"):
            git(live, "update-ref", ref, commit_on(live, S.new_main, "rebuilt"), tip)
        r, _inv = inventory(live, os.path.join(d, "inv2.json"))
        self.assertEqual(r.returncode, 0, r.stdout)

    # ---- R7-07 (N34-N38, N41): every printed fix is run as printed, then inventory passes
    def fixed_by_printed(self, name, build, word, apply):
        """build(live, d) -> path of the refused worktree; apply(fix, path, live) runs the printed fix."""
        d = fresh(name)
        live = S.live(os.path.join(d, "live"))
        path = build(live, d)
        r, _inv = inventory(live, os.path.join(d, "inv1.json"))
        self.assertEqual(r.returncode, 2, r.stdout)
        fix = printed_fix(r.stdout, path, word)
        self.assertTrue(fix, "no command printed for %s" % word)
        apply(fix, path, live)
        r, inv = inventory(live, os.path.join(d, "inv2.json"))
        self.assertEqual(r.returncode, 0, r.stdout)
        return live, inv

    def ok(self, res):
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_missing_worktree_folder_then_printed_prune(self):                 # N34
        def build(live, d):
            wt = os.path.join(d, "gone")
            git(live, "worktree", "add", "-q", "--detach", wt, S.new_main)
            os.rename(wt, wt + "-moved")
            return wt
        self.fixed_by_printed("fix-missing", build, "missing",
                              lambda fix, wt, live: [self.ok(run_fix(c, live)) for c in fix])

    def test_bisect_in_progress_then_printed_reset(self):                      # N35
        def build(live, d):
            wt = os.path.join(d, "bi")
            git(live, "worktree", "add", "-q", "--detach", wt, S.new_main)
            git(wt, "bisect", "start")
            return wt

        def apply(fix, wt, live):
            self.assertIn(NC + "git bisect reset", fix)
            self.ok(run_fix(NC + "git bisect reset", wt))
        self.fixed_by_printed("fix-bisect", build, "in progress", apply)

    def test_rebase_in_progress_refused_then_printed_abort(self):              # N41, N35
        def build(live, d):
            wt = os.path.join(d, "rb")
            git(live, "worktree", "add", "-q", "-b", "rb-br", wt, S.new_main)
            write(os.path.join(wt, "README.md"), "mine\n")
            git(wt, "commit", "-q", "-am", "mine")
            other = os.path.join(d, "other")                                    # a commit that edits README too
            git(live, "worktree", "add", "-q", "-b", "edit-br", other, S.new_main)
            write(os.path.join(other, "README.md"), "theirs\n")
            git(other, "commit", "-q", "-am", "theirs")
            res = subprocess.run(["git", "-C", wt, "rebase", "edit-br"], capture_output=True, env=ENV)
            self.assertNotEqual(res.returncode, 0)                              # stopped on the conflict
            self.assertTrue(os.path.isdir(git(wt, "rev-parse", "--path-format=absolute", "--git-path",
                                              "rebase-merge")))
            return wt

        def apply(fix, wt, live):
            self.assertIn(NC + "git <op> --abort", fix)
            self.ok(run_fix(NC + "git <op> --abort", wt, op="rebase"))
        self.fixed_by_printed("fix-rebase", build, "in progress", apply)

    def test_kept_submodule_then_printed_deinit(self):                         # N36
        def build(live, d):
            k = os.path.join(d, "k")
            git(live, "worktree", "add", "-q", "-b", "k-br", k, S.new_main)
            add_submodule(k)
            return k

        def apply(fix, k, live):
            self.assertIn(NC + "git submodule deinit <sub>", fix)
            sub = os.path.join(k, "sub")
            write(os.path.join(sub, "l.txt"), "uncommitted lib edit\n")      # the printed deinit refuses it
            self.assertNotEqual(run_fix(NC + "git submodule deinit <sub>", k, sub="sub").returncode, 0)
            self.assertEqual(read(os.path.join(sub, "l.txt")), b"uncommitted lib edit\n")
            git(sub, "checkout", "-q", "--", "l.txt")                           # the change dropped, as printed
            for c in fix:
                if "deinit" in c:
                    self.ok(run_fix(c, k, sub="sub"))
        _live, _inv = self.fixed_by_printed("fix-sub", build, "submodule", apply)

    def test_modified_and_untracked_then_printed_stash(self):                  # N38
        def build(live, d):
            wt = os.path.join(d, "m")
            git(live, "worktree", "add", "-q", "-b", "m-br", wt, S.new_main)
            write(os.path.join(wt, "README.md"), "edited\n")
            return wt

        def apply(fix, wt, live):
            self.assertEqual(fix, [NC + "git stash"])
            self.ok(run_fix(fix[0], wt))
        live, _inv = self.fixed_by_printed("fix-mod", build, "modified", apply)
        self.assertIn(b"edited", subprocess.run(["git", "-C", live, "show", "stash@{0}:README.md"],
                                                capture_output=True, env=ENV).stdout)

        def build_u(live, d):
            wt = os.path.join(d, "u")
            git(live, "worktree", "add", "-q", "-b", "u-br", wt, S.new_main)
            write(os.path.join(wt, "new.txt"), "untracked\n")
            return wt

        def apply_u(fix, wt, live):
            self.assertIn(NC + "git stash -u", fix)
            self.ok(run_fix(NC + "git stash -u", wt))
        self.fixed_by_printed("fix-untr", build_u, "untracked", apply_u)

    def test_per_worktree_hooks_path_refused_then_printed_unset(self):          # R7-05 (Blast B7-01)
        d = fresh("fix-wt-hooks")
        live = S.live(os.path.join(d, "live"))
        hooks = os.path.join(live, ".git", "ora-hooks")
        write(os.path.join(hooks, "pre-push"), "#!/bin/sh\nexit 1\n")
        git(live, "config", "core.hooksPath", hooks.replace(os.sep, "/"))
        git(live, "config", "extensions.worktreeConfig", "true")
        kw, ow = os.path.join(d, "kw"), os.path.join(d, "ow")
        git(live, "worktree", "add", "-q", "-b", "kw-br", kw, S.new_main)
        git(live, "worktree", "add", "-q", "-b", "ow-br", ow, S.c[2])          # OLD: archived, still runs hooks
        nk = os.path.join(d, "nk")
        git(live, "worktree", "add", "-q", "--detach", nk, S.new_main)          # no override: not refused
        for wt in (kw, ow, live):
            git(wt, "config", "--worktree", "core.hooksPath", hooks.replace(os.sep, "/"))
        r, inv = inventory(live, os.path.join(d, "inv1.json"))
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertEqual(sorted(norm(x["path"]) for x in inv["refusals"]), sorted(norm(p) for p in (kw, ow, live)))
        for wt in (kw, ow, live):
            fix = printed_fix(r.stdout, wt, "per-worktree core.hooksPath")
            self.assertEqual(fix, [NC + "git config --worktree --unset core.hooksPath"])
            self.ok(run_fix(fix[0], wt))
        arch, _r, _inv, _cmds, _u = step6(live, d)
        for name in ("kw", "ow", "nk"):
            archived = find_archived(arch, name)
            got = git(archived, "rev-parse", "--path-format=absolute", "--git-path", "hooks")
            self.assertEqual(norm(got), norm(os.path.join(arch, "repo", ".git", "ora-hooks")), name)


# ==================================================================== Step 6 procedure, followed literally

class Step6ProcedureTest(unittest.TestCase):
    """Main checkout (kept, on a non-ASCII branch), kept linked worktrees (one locked, one detached), an old
    dirty worktree, kept and old stash entries, a kept unpushed branch, kept tags and notes, a second remote,
    frozen pushurls and an absolute core.hooksPath inside .git (as install_hooks.py sets it). inventory
    --archive prints the commands; every one is run as printed."""

    @classmethod
    def setUpClass(cls):
        d = cls.d = fresh("happy ü")
        c, nm = S.c, S.new_main
        live = cls.live = S.live(os.path.join(d, "live ü x"))
        git(live, "config", "remote.origin.pushurl", "DISABLED-history-purge-x")          # the Step 0 freeze
        git(live, "remote", "add", "fork", "https://example.invalid/fork.git")
        git(live, "config", "remote.fork.pushurl", "DISABLED-history-purge-x")
        hooks = cls.hooks = os.path.join(live, ".git", "ora-hooks")
        write(os.path.join(hooks, "pre-push"), "#!/bin/sh\nexit 1\n")
        git(live, "config", "core.hooksPath", hooks.replace(os.sep, "/"))
        kept = cls.kept = commit_on(live, nm, "kept work")
        git(live, "update-ref", "refs/heads/kept/ü-1", kept)
        git(live, "checkout", "-q", "kept/ü-1")
        git(live, "update-ref", "refs/heads/main", commit_on(live, nm, "local main work"))   # ahead of origin
        git(live, "update-ref", "refs/remotes/other/x", nm)                 # kept, but remote-tracking
        git(live, "tag", "old-tag", c[1])
        git(live, "tag", "-a", "kept-tag", kept, "-m", "kept release")
        git(live, "tag", "lt-kept", kept)
        git(live, "notes", "add", "-m", "note", nm)
        write(os.path.join(live, "README.md"), "s1\n")
        git(live, "stash", "-q")
        ow = cls.ow = os.path.join(d, "wts", "old wt")
        git(live, "worktree", "add", "-q", "-b", "old-wt", ow, c[2])
        write(os.path.join(ow, "f.txt"), "old stash\n")
        git(ow, "stash", "-q")
        write(os.path.join(live, "README.md"), "s2\n")
        git(live, "stash", "-q")
        write(os.path.join(ow, "f.txt"), "dirty old\n")
        write(os.path.join(ow, "new ü.txt"), "untracked old\n")
        out = cls.out = os.path.join(d, "wts", "out ü")
        git(live, "worktree", "add", "-q", "-b", "out-br", out, kept)
        git(live, "worktree", "lock", "--reason", "busy reason", out)
        git(live, "config", "branch.out-br.remote", "origin")
        git(live, "config", "branch.out-br.merge", "refs/heads/out-br")
        git(live, "config", "branch.old-wt.remote", "origin")                  # an OLD branch's upstream
        det = cls.det = os.path.join(d, "wts", "det")
        git(live, "worktree", "add", "-q", "--detach", det, nm)              # not the main checkout's HEAD
        cls.branch_cfg = [l.split(" ", 1) for l in git(live, "config", "--get-regexp", r"^branch\.").splitlines()]
        cls.local_cfg = [e.split("\n", 1) for e in git(live, "config", "--local", "--list", "-z").split("\0") if e]
        cls.refs_before = refs(live)
        cls.stash_before = reflog(live, "refs/stash")
        cls.stash_msgs = git(live, "log", "-g", "--format=%gs", "refs/stash", "--").splitlines()
        cls.overlap_before = run("overlap", live, S.old)
        cls.arch = os.path.join(d, "arch ü")
        cls.inv_run, cls.inv = inventory(live, os.path.join(d, "inv.json"), None, "--archive", cls.arch,
                                         "--clone-url", S.purged)
        cls.cmds = block(cls.inv_run.stdout, BEGIN, UNDO_A)
        cls.undo = {"A": block(cls.inv_run.stdout, UNDO_A, UNDO_B), "B": block(cls.inv_run.stdout, UNDO_B, END)}
        cls.results = [(l, sh(l)) for l in cls.cmds if not l.startswith("#")]
        cls.overlap_after = run("overlap", live, S.old)
        cls.archived_repo = os.path.join(cls.arch, "repo")

    CARRIED = ("refs/heads/kept/ü-1", "refs/heads/main", "refs/heads/newmain", "refs/heads/out-br",
               "refs/notes/commits", "refs/tags/kept-tag", "refs/tags/lt-kept")

    def test_inventory_exit_0(self):
        self.assertEqual(self.inv_run.returncode, 0, self.inv_run.stdout + self.inv_run.stderr)

    def test_printed_commands_exact(self):
        q, live, A = shlex.quote, self.live, self.arch
        arepo, g = os.path.join(A, "repo"), G(live)
        moved = [(self.det, os.path.join(A, "worktrees", "0-det")),
                 (self.ow, os.path.join(A, "worktrees", "1-old wt")),
                 (self.out, os.path.join(A, "worktrees", "2-out ü"))]
        kept2, _old, kept1 = self.stash_before
        want = ["# 6.3 move every worktree folder and the main checkout into the archive (never delete)",
                "%s check-unchanged %s %s --archive %s" % (PY, q(live), self.inv["digest"], q(A)),
                "mkdir -p %s && mkdir %s && printf '%%s\\n' %s > %s && mkdir %s" % (
                    q(self.d), q(A), q(live), q(os.path.join(A, "checkout.txt")), q(os.path.join(A, "worktrees")))]
        want += [guarded_mv(s, t) for s, t in moved]
        want += [guarded_mv(live, arepo),
                 G(arepo) + "worktree repair %s" % " ".join(q(t) for _s, t in moved),
                 G(arepo) + "config core.hooksPath %s" % q(os.path.join(arepo, ".git", "ora-hooks")),
                 "# 6.4 clone the purged remote, freeze its pushes, bring the kept work across",
                 clone_line(q(S.purged), live, A)]
        want += ["if [ -f %s ]; then mkdir -p %s && cp %s %s; fi" % (
                     q(os.path.join(arepo, ".git", "info", f)), q(os.path.join(live, ".git", "info")),
                     q(os.path.join(arepo, ".git", "info", f)), q(os.path.join(live, ".git", "info", f)))
                 for f in ("exclude", "attributes")]                    # R12-07: attributes too
        want += [g + "remote set-url -- origin %s" % q(git(arepo, "config", "remote.origin.url")),
                 g + "remote add -- fork https://example.invalid/fork.git",
                 g + "config --replace-all remote.origin.pushurl " + MARK,
                 g + "config --replace-all remote.fork.pushurl " + MARK]
        # R11-02: every other local key, as git lists it, in order (clone-owned, recreated and old-branch keys left out)
        carry = [(k, v) for k, v in self.local_cfg
                 if (k.startswith("core.") and k not in ("core.repositoryformatversion", "core.bare", "core.hookspath"))
                 or (k.startswith("branch.") and not k.startswith("branch.old-wt."))]
        self.assertEqual([k for k, _v in carry if k.startswith("branch.")],
                         ["branch.main.remote", "branch.main.merge", "branch.out-br.remote", "branch.out-br.merge"])
        # R12-01/05/06: every fetch first (no carried key set yet), then the keys that shape the checked-out files,
        # the main checkout, each kept worktree (add --no-checkout, its own checkout), then every other key
        want += [g + "fetch --no-tags --update-head-ok %s %s" % (q(arepo), q("+%s:%s" % (n, n))) for n in self.CARRIED]
        for sha, msg in ((kept1, self.stash_msgs[2]), (kept2, self.stash_msgs[0])):
            want += [g + "fetch --no-tags %s %s" % (q(arepo), sha), g + "stash store -m %s %s" % (q(msg), sha)]
        shaping = ("core.filemode", "core.symlinks", "core.ignorecase", "core.precomposeunicode")
        want += [g + "config --replace-all %s %s" % (q(k), q(v)) for k, v in carry if k in shaping]
        want.append(g + "checkout -f %s" % q("kept/ü-1"))
        want += [g + "worktree add --no-checkout --detach %s %s" % (q(self.det), S.new_main),
                 G(self.det) + "checkout -f",
                 g + "worktree add --no-checkout %s out-br" % q(self.out),
                 g + "worktree lock --reason %s %s" % (q("busy reason"), q(self.out)),
                 G(self.out) + "checkout -f"]
        want += [g + "config --replace-all %s %s" % (q(k), q(v)) for k, v in carry if k not in shaping]
        want.append("%s check-new-clone %s %s %s --config" % (PY, q(live), q(os.path.join(self.d, "inv.json")),
                                                             self.inv["new_clone_digest"]))
        self.assertEqual(self.cmds, want)
        stray = q(os.path.join(A, "stray-"))
        back = ['if [ -e %s ]; then if [ -e %s ]; then k=1; while [ -e %s"$k" ]; do k=$((k+1)); done; mv %s %s"$k"; '
                'fi; if [ -e %s ]; then echo %s >&2; exit 1; fi; mv %s %s; fi'
                % (q(t), q(s), stray, q(s), stray, q(s), q(MSG_TAKEN), q(t), q(s)) for s, t in [(live, arepo)] + moved]
        back += [g + "worktree repair %s" % " ".join(q(s) for s, _t in moved),
                 g + "config core.hooksPath %s" % q(self.hooks.replace(os.sep, "/"))]
        marker = '"$(' + NC + 'git config --file %s --get remote.origin.pushurl 2>/dev/null)"' % q(
            os.path.join(live, ".git", "config"))
        undo_a = ["# moves back only a folder that is in the archive; refuses once the checkout path is the new clone",
                  'if [ -e %s ] && [ "$(cat %s 2>/dev/null)" != %s ]; then echo %s >&2; exit 1; fi' % (
                      q(A), q(os.path.join(A, "checkout.txt")), q(live), q(MSG_OWNER)),
                  "if [ -e %s ] && [ %s = %s ]; then echo %s >&2; exit 1; fi" % (q(arepo), marker, MARK, q(MSG_A))]
        self.assertEqual(self.undo["A"], undo_a + back)
        aside = os.path.join(A, "new-clone-aside")
        aw = [(self.det, os.path.join(aside, "worktrees", "0-det")),
              (self.out, os.path.join(aside, "worktrees", "1-out ü"))]
        undo_b = ["# sets the new clone aside only once it is confirmed as the new clone, untouched; "
                  "then moves the archived folders back",
                  "if [ ! -e %s ]; then echo %s >&2; exit 1; fi" % (q(arepo), q(MSG_B1)),
                  "if [ ! -e %s ] && [ -e %s ]; then echo %s >&2; exit 1; fi" % (
                      q(live), q(os.path.join(aside, "repo")), q(MSG_B3)),
                  "if [ %s != %s ]; then echo %s >&2; exit 1; fi" % (marker, MARK, q(MSG_B2))]
        undo_b += ["if [ -e %s ] && [ ! -e %s ]; then mv %s %s; fi" % (q(t), q(s), q(t), q(s)) for s, t in aw]
        undo_b += ["%s check-new-clone %s %s %s" % (PY, q(live), q(os.path.join(self.d, "inv.json")),
                                                    self.inv["new_clone_digest"]),
                   "mkdir -p %s" % q(os.path.join(aside, "worktrees"))]
        undo_b += ["if [ -e %s ]; then mv %s %s; fi" % (q(s), q(s), q(t)) for s, t in aw]
        undo_b.append("mv %s %s" % (q(live), q(os.path.join(aside, "repo"))))
        undo_b += ["if [ -e %s ]; then %sworktree repair %s; fi" % (q(t), G(os.path.join(aside, "repo")), q(t))
                   for _s, t in aw]
        self.assertEqual(self.undo["B"], undo_b + back)

    def test_new_clone_expectation_recorded(self):                              # what check-new-clone compares
        exp = self.inv["new_clone"]
        self.assertEqual(exp["refs"], {n: self.refs_before[n] for n in self.CARRIED})
        self.assertEqual(norm(exp["clone_refs"]), norm(os.path.join(self.arch, "clone-refs.txt")))
        self.assertEqual({norm(p): (norm(a), n) for p, (a, n) in exp["ignored"].items()},
                         {norm(self.live): (norm(self.archived_repo), []),
                          norm(self.out): (norm(os.path.join(self.arch, "worktrees", "2-out ü")), []),
                          norm(self.det): (norm(os.path.join(self.arch, "worktrees", "0-det")), [])})
        kept2, _old, kept1 = self.stash_before
        self.assertEqual(exp["stash"], [kept1, kept2])
        self.assertEqual(sorted(norm(p) for p in exp["worktrees"]), sorted([norm(self.out), norm(self.det)]))

    def test_every_printed_command_exit_0(self):
        for line, res in self.results:
            self.assertEqual(res.returncode, 0, "%s\n%s%s" % (line, res.stdout, res.stderr))

    def test_overlap_zero_on_the_new_clone(self):
        self.assertEqual(self.overlap_before.returncode, 1)
        self.assertEqual(self.overlap_after.returncode, 0, self.overlap_after.stdout)

    def test_new_clone_is_a_clone_of_the_purged_remote(self):
        self.assertEqual(git(self.live, "rev-parse", "refs/remotes/origin/main"), S.new_main)
        # R11-01: --clone-url names only where git clone fetches from; origin's url entries are configuration and
        # are set back exactly as the checkout had them (here the fixture's origin, the purged remote as Steps 0-5
        # leave it; R12-08 refuses a --clone-url serving other refs)
        was = git(self.archived_repo, "config", "--get-all", "remote.origin.url")
        self.assertEqual(norm(was), norm(S.purged))
        self.assertEqual(git(self.live, "config", "--get-all", "remote.origin.url"), was)
        self.assertIn(G(self.live) + "remote set-url -- origin %s" % shlex.quote(was), self.cmds)

    def test_kept_refs_carried_at_the_same_sha(self):
        now = refs(self.live)
        for name in self.CARRIED:
            self.assertEqual(now.get(name), self.refs_before[name], name)

    def test_no_other_refs_come_across(self):
        local = {k for k in refs(self.live) if not k.startswith("refs/remotes/")}
        self.assertEqual(local, set(self.CARRIED) | {"refs/stash"})
        self.assertNotIn("refs/remotes/other/x", refs(self.live))

    def test_kept_stash_entries_in_order_old_entry_not_carried(self):
        kept2, _old, kept1 = self.stash_before
        self.assertEqual(reflog(self.live, "refs/stash"), [kept2, kept1])
        msgs = git(self.live, "log", "-g", "--format=%gs", "refs/stash", "--").splitlines()
        self.assertEqual(msgs, [self.stash_msgs[0], self.stash_msgs[2]])

    def test_main_checkout_on_its_branch_and_clean(self):
        self.assertEqual(git(self.live, "symbolic-ref", "HEAD"), "refs/heads/kept/ü-1")
        self.assertEqual(git(self.live, "status", "--porcelain"), "")

    def test_kept_worktrees_recreated_at_their_paths_and_relocked(self):
        rows = {w["path"]: w for w in wt_list(self.live)}
        self.assertEqual(set(rows), {norm(self.live), norm(self.out), norm(self.det)})
        self.assertEqual(rows[norm(self.out)]["branch"], "refs/heads/out-br")
        self.assertEqual(rows[norm(self.out)]["locked"], "busy reason")
        self.assertTrue(rows[norm(self.det)]["detached"])
        self.assertEqual(rows[norm(self.det)]["head"], S.new_main)
        self.assertIsNone(rows[norm(self.det)]["locked"])
        for p in (self.out, self.det):
            self.assertEqual(git(p, "status", "--porcelain"), "", p)

    def test_branch_upstream_config_carried_old_one_not(self):
        self.assertEqual(git(self.live, "config", "branch.out-br.merge"), "refs/heads/out-br")
        self.assertEqual(git(self.live, "config", "--get-all", "branch.old-wt.remote", check=False), "")

    def test_old_branch_and_worktree_only_in_the_archive(self):
        self.assertNotIn("refs/heads/old-wt", refs(self.live))
        self.assertFalse(os.path.exists(self.ow))
        moved = find_archived(self.arch, "old wt")
        self.assertEqual(read(os.path.join(moved, "f.txt")), b"dirty old\n")
        self.assertEqual(read(os.path.join(moved, "new ü.txt")), b"untracked old\n")
        self.assertEqual(git(moved, "rev-parse", "HEAD"), S.c[2])

    def test_archived_repo_opens_with_every_ref_worktree_and_stash(self):
        self.assertEqual(refs(self.archived_repo), self.refs_before)
        self.assertEqual(reflog(self.archived_repo, "refs/stash"), self.stash_before)
        self.assertIn(S.c[1], git(self.archived_repo, "log", "--format=%H", "old-wt").split())
        rows = wt_list(self.archived_repo)
        self.assertEqual(len(rows), 4)
        for w in rows:
            self.assertTrue(w["path"].startswith(norm(self.arch) + os.sep), w["path"])
            self.assertFalse(w["prunable"], w["path"])
        self.assertEqual({w["locked"] for w in rows}, {None, "busy reason"})

    def test_archive_hooks_path_points_at_its_own_hooks(self):                   # Blast B6-01
        hp = git(self.archived_repo, "config", "core.hooksPath")
        self.assertEqual(norm(hp), norm(os.path.join(self.archived_repo, ".git", "ora-hooks")))
        self.assertTrue(os.path.isfile(os.path.join(hp, "pre-push")))
        self.assertEqual(git(self.live, "config", "--get-all", "core.hooksPath", check=False), "")

    def test_pushes_stay_frozen_in_the_new_clone_and_the_archive(self):        # R6-02
        for repo, value in ((self.live, MARK), (self.archived_repo, "DISABLED-history-purge-x")):
            for r in ("origin", "fork"):
                self.assertEqual(git(repo, "config", "--get-all", "remote.%s.pushurl" % r), value, (repo, r))
            pushes = [l for l in git(repo, "remote", "-v").splitlines() if l.endswith("(push)")]
            self.assertEqual(len(pushes), 2)
            self.assertTrue(all("DISABLED" in l for l in pushes), pushes)
        res = subprocess.run(["git", "-C", self.live, "push", "origin", "HEAD:refs/heads/x"], capture_output=True,
                             env=ENV)
        self.assertNotEqual(res.returncode, 0)
        self.assertNotIn("refs/heads/x", refs(S.purged))


def undo_fixture(d, name="live", origin=None):
    """A checkout for the undo tests: absolute hooksPath inside .git, a kept locked worktree on a branch, a kept
    detached worktree in a folder named outside cp1252, an old dirty worktree, a kept stash entry, a frozen
    second remote. Returns (live, roots: the main folder and every linked worktree folder)."""
    live = S.live(os.path.join(d, name), origin)
    git(live, "config", "remote.origin.pushurl", "DISABLED-history-purge-2026-11-27")   # the Step 0 freeze
    hooks = os.path.join(live, ".git", "ora-hooks")
    write(os.path.join(hooks, "pre-push"), "#!/bin/sh\nexit 1\n")
    git(live, "config", "core.hooksPath", hooks.replace(os.sep, "/"))
    a, b, c = (os.path.join(d, "wts", n) for n in ("a", "b-old", "c-Проект"))
    git(live, "worktree", "add", "-q", "-b", "a-br", a, commit_on(live, S.new_main, "a work"))
    git(live, "worktree", "lock", "--reason", "keep me", a)
    git(live, "worktree", "add", "-q", "-b", "b-br", b, S.c[2])
    write(os.path.join(b, "dirty.txt"), "old dirty\n")
    git(live, "worktree", "add", "-q", "--detach", c, S.new_main)
    write(os.path.join(live, "README.md"), "kept stash\n")
    git(live, "stash", "-q")
    return live, [live, a, b, c]


def git_state(live):
    return (refs(live), wt_list(live), reflog(live, "refs/stash"), git(live, "config", "--list", "--local"))


class Step6UndoTest(unittest.TestCase):
    """R7-01: the printed commands are stopped at EVERY line; the undo for that stage is run as printed; the
    checkout is back byte for byte (every file of the main folder, .git included, and of every worktree), and
    no folder of the original set is left aside or in the archive."""

    def stop_and_undo(self, k, name):
        d = fresh(name)
        live, roots = undo_fixture(d)
        before, state = snapshot(roots), git_state(live)
        arch, _r, _inv, cmds, undo = step6(live, d, follow_it=False)
        lines = [l for l in cmds if not l.startswith("#")]
        clone_at = [i for i, l in enumerate(lines) if l.startswith(NC + "git clone")][0]
        follow(lines[:k])
        stage = "B" if k > clone_at else "A"
        everything = snapshot([d])
        wrong = follow_until_refused(undo["A" if stage == "B" else "B"])       # the other stage's undo refuses
        self.assertIsNotNone(wrong, (k, "the wrong undo ran through"))
        self.assertIn(wrong.stderr.strip(), (MSG_A, MSG_B1, MSG_B2), k)
        self.assertEqual(snapshot_diff(everything, snapshot([d])), [], (k, "the wrong undo changed something"))
        follow(undo[stage])
        self.assertEqual(snapshot_diff(before, snapshot(roots)), [], (k, lines[k - 1] if k else None))
        self.assertEqual(git_state(live), state)
        self.assertFalse(os.path.exists(os.path.join(arch, "repo")))
        self.assertEqual(os.listdir(os.path.join(arch, "worktrees")) if os.path.isdir(
            os.path.join(arch, "worktrees")) else [], [])
        aside = os.path.join(arch, "new-clone-aside")
        if stage == "B":                                                        # only the new clone is aside
            self.assertEqual(git(os.path.join(aside, "repo"), "config", "remote.origin.pushurl"), MARK)
            for n in os.listdir(os.path.join(aside, "worktrees")):
                self.assertIn(n, ("0-a", "1-c-Проект"))
                self.assertEqual(norm(git(os.path.join(aside, "worktrees", n), "rev-parse", "--git-common-dir")),
                                 norm(os.path.join(aside, "repo", ".git")))
        else:
            self.assertFalse(os.path.exists(aside))
        return len(lines)

    def test_every_stop_point_then_its_undo_restores_the_checkout_byte_for_byte(self):
        n = self.stop_and_undo(0, "undo-0")
        for k in range(1, n + 1):
            with self.subTest(stop_after=k):
                self.stop_and_undo(k, "undo-%d" % k)

    def test_writer_recreates_the_checkout_path_after_the_main_move_then_undo_a(self):   # R8-01 (race3)
        d = fresh("undo-race3")
        live, roots = undo_fixture(d)
        write(os.path.join(live, ".git", "info", "exclude"), "/projects/*\n")    # as ~/.claude ignores it
        transcript = os.path.join(live, "projects", "C--x", "sess", "agent-1.jsonl")
        write(transcript, '{"type":"tool_result"}\n')
        before, state = snapshot(roots), git_state(live)
        arch, _r, _inv, cmds, undo = step6(live, d, follow_it=False)
        lines = [l for l in cmds if not l.startswith("#")]
        clone_at = [i for i, l in enumerate(lines) if l.startswith(NC + "git clone")][0]
        follow(lines[:clone_at])                                                # through the main folder's move
        write(transcript, '{"type":"tool_result"}\n{"type":"tool_result"}\n')   # the session writes: the path is back
        res = sh(lines[clone_at])
        self.assertNotEqual(res.returncode, 0)                                  # git clone: destination exists
        self.assertIn("already exists", res.stderr)
        b = follow_until_refused(undo["B"])                                     # Undo B: not the new clone
        self.assertEqual(b.stderr.strip(), MSG_B2)
        follow(undo["A"])                                                       # Undo A no longer refuses
        self.assertEqual(snapshot_diff(before, snapshot(roots)), [])
        self.assertEqual(git_state(live), state)
        self.assertFalse(os.path.exists(os.path.join(arch, "repo")))
        self.assertEqual(read(os.path.join(arch, "stray-1", "projects", "C--x", "sess", "agent-1.jsonl")),
                         b'{"type":"tool_result"}\n{"type":"tool_result"}\n')      # the writer's file, set aside
        follow(undo["A"])                                                       # run again: nothing left to do
        self.assertEqual(snapshot_diff(before, snapshot(roots)), [])

    def test_undo_b_run_again_after_its_own_move_failed(self):                 # R8-02 (s_undoB_retry)
        d = fresh("undo-b-retry")
        live, roots = undo_fixture(d)
        before, state = snapshot(roots), git_state(live)
        arch, _r, _inv, cmds, undo = step6(live, d)
        # Make the new clone's own move fail. On Windows a process whose working directory is inside the folder
        # blocks the rename; POSIX allows that rename, so there the folder's parent is made read-only instead
        # (the worktrees sit under <d>/wts, so their moves still succeed).
        holder = None
        if os.name == "nt":
            holder = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"], cwd=live)
        else:
            os.chmod(d, 0o555)
        try:
            time.sleep(1)
            res = follow_until_refused(undo["B"])                               # the new clone's own move fails
            self.assertIsNotNone(res)
            self.assertTrue(res.stderr.startswith("mv: "), res.stderr)
            aside = os.path.join(arch, "new-clone-aside", "worktrees")
            self.assertEqual(sorted(os.listdir(aside)), ["0-a", "1-c-Проект"])   # its worktrees were set aside
        finally:
            if holder is not None:
                holder.kill()
                holder.wait()
            else:
                os.chmod(d, 0o755)
        follow(undo["B"])                                                       # run again, every line as printed
        self.assertEqual(snapshot_diff(before, snapshot(roots)), [])
        self.assertEqual(git_state(live), state)
        self.assertEqual(git(os.path.join(arch, "new-clone-aside", "repo"), "config", "remote.origin.pushurl"), MARK)

    def test_undo_a_refuses_once_git_clone_has_run(self):
        d = fresh("undo-a-late")
        live, roots = undo_fixture(d)
        arch, _r, _inv, cmds, undo = step6(live, d)
        after = snapshot([live, os.path.join(arch, "repo")])
        owner, guard = [l for l in undo["A"] if not l.startswith("#")][:2]
        self.assertEqual(sh(owner).returncode, 0, sh(owner).stderr)              # its own archive (checkout.txt)
        res = sh(guard)
        self.assertEqual(res.returncode, 1)
        self.assertIn(MSG_A, res.stderr)
        self.assertEqual(snapshot([live, os.path.join(arch, "repo")]), after)

    def test_undo_b_refuses_before_git_clone_and_on_the_original(self):
        d = fresh("undo-b-early")
        live, roots = undo_fixture(d)
        arch, _r, _inv, cmds, undo = step6(live, d, follow_it=False)
        guards = [l for l in undo["B"] if not l.startswith("#")][:3]
        res = sh(guards[0])                                                     # nothing archived yet
        self.assertEqual((res.returncode, res.stderr.strip()), (1, MSG_B1))
        os.makedirs(os.path.join(arch, "repo"))                                 # pretend 6.3 ran, original in place
        self.assertEqual(sh(guards[1]).returncode, 0)
        res = sh(guards[2])                                                     # Step 0's DISABLED-...-<date> marker
        self.assertEqual((res.returncode, res.stderr.strip()), (1, MSG_B2))
        os.makedirs(os.path.join(arch, "new-clone-aside", "repo"))              # an earlier Undo B set it aside
        os.rename(live, os.path.join(d, "live-elsewhere"))
        res = sh(guards[1])
        self.assertEqual((res.returncode, res.stderr.strip()), (1, MSG_B3))
        os.rename(os.path.join(d, "live-elsewhere"), live)
        os.rmdir(os.path.join(arch, "repo"))


class NewCloneGuardTest(unittest.TestCase):
    """R7-01 / race probe 1: Undo B sets the new clone aside only when nobody has worked in it."""

    def worked_in(self, name, work):
        d = fresh(name)
        live, roots = undo_fixture(d)
        arch, _r, inv, cmds, undo = step6(live, d)
        work(live, d)
        guards, check = undo_b_check(undo)
        follow(guards)                                                          # identity guards pass
        res = sh(check)
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("CHANGED", res.stdout)
        self.assertTrue(os.path.isdir(live) and not os.path.exists(os.path.join(arch, "new-clone-aside")))
        return res.stdout

    def test_untouched_new_clone_passes(self):
        d = fresh("ncg-ok")
        live, roots = undo_fixture(d)
        arch, _r, _inv, cmds, undo = step6(live, d)
        res = sh(undo_b_check(undo)[1])
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        git(live, "fetch", "-q", "origin")                                      # remote-tracking refs may move
        self.assertEqual(sh(undo_b_check(undo)[1]).returncode, 0)

    def test_tags_the_clone_brought_pass_a_new_tag_refused(self):              # remote tags are not "new work"
        d = fresh("ncg-tags")
        remote = os.path.join(d, "remote.git")
        subprocess.run(["git", "clone", "-q", "--mirror", "--no-local", S.purged, remote], check=True, env=ENV)
        git(remote, "tag", "-a", "v-remote", S.new_main, "-m", "remote release")
        git(remote, "tag", "lt-remote", S.new_main)
        live, roots = undo_fixture(d, origin=remote)
        arch, _r, _inv, cmds, undo = step6(live, d, url=remote)
        self.assertEqual(git(live, "cat-file", "-t", "refs/tags/v-remote"), "tag")
        check = undo_b_check(undo)[1]
        res = sh(check)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        git(live, "tag", "session-tag", S.new_main)
        res = sh(check)
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertIn("refs/tags/session-tag", res.stdout)

    def test_session_worktree_with_a_commit_refused(self):                      # race probe 1 (A)
        def work(live, d):
            x = os.path.join(live, ".claude", "worktrees", "x")
            git(live, "worktree", "add", "-q", "-b", "sess-x", x, "main")
            write(os.path.join(x, "s.txt"), "session work\n")
            git(x, "add", "s.txt")
            git(x, "commit", "-q", "-m", "session work")
        out = self.worked_in("ncg-wt", work)
        self.assertIn("refs/heads/sess-x", out)

    def test_worktree_added_without_a_new_ref_refused(self):                    # only the worktree list shows it
        def work(live, d):
            git(live, "worktree", "add", "-q", "--detach", os.path.join(d, "session-wt"), S.new_main)
        out = self.worked_in("ncg-wt-noref", work)
        self.assertIn("was added", out)

    def test_recreated_worktree_moved_to_another_carried_commit_refused(self):  # clean, no new ref
        def work(live, d):
            c = os.path.join(d, "wts", "c-Проект")
            git(c, "checkout", "-q", "--detach", git(live, "rev-parse", "refs/heads/a-br"))
            self.assertEqual(git(c, "status", "--porcelain"), "")
        out = self.worked_in("ncg-wt-moved", work)
        self.assertIn("is not at", out)

    def test_commit_on_a_carried_branch_refused(self):
        self.worked_in("ncg-commit", lambda live, d: git(live, "commit", "-q", "--allow-empty", "-m", "new work"))

    def test_commit_in_a_recreated_worktree_refused(self):
        def work(live, d):
            a = os.path.join(d, "wts", "a")
            git(a, "commit", "-q", "--allow-empty", "-m", "work in a")
        self.worked_in("ncg-wt-commit", work)

    def test_new_stash_entry_refused(self):
        def work(live, d):
            write(os.path.join(live, "README.md"), "new stash\n")
            git(live, "stash", "-q")
        self.worked_in("ncg-stash", work)

    def test_uncommitted_edit_refused(self):
        self.worked_in("ncg-edit", lambda live, d: write(os.path.join(d, "wts", "c-Проект", "README.md"), "x\n"))

    def test_detached_commit_in_the_main_worktree_refused(self):
        def work(live, d):
            git(live, "checkout", "-q", "--detach")
            git(live, "commit", "-q", "--allow-empty", "-m", "detached work")
        self.worked_in("ncg-detached", work)

    def test_plain_folder_at_a_kept_worktree_path_refused(self):              # R8-03 (T11)
        def work(live, d):
            c = os.path.join(d, "wts", "c-Проект")
            git(live, "worktree", "remove", c)
            write(os.path.join(c, "notes.txt"), "session notes\n")
        out = self.worked_in("ncg-t11", work)
        self.assertIn("exists but is not a worktree of the new clone", out)

    def test_per_worktree_ref_in_a_recreated_worktree_refused(self):          # R8-04 (T12)
        out = self.worked_in("ncg-t12", lambda live, d: git(
            os.path.join(d, "wts", "c-Проект"), "update-ref", "refs/bisect/bad", "HEAD"))
        self.assertIn("per-worktree ref refs/bisect/bad", out)

    def test_edit_in_the_main_worktree_refused(self):                          # R8-04 (T13)
        out = self.worked_in("ncg-t13", lambda live, d: write(os.path.join(live, "README.md"), "edited\n"))
        self.assertIn("uncommitted, untracked or new ignored files in", out)

    def test_untracked_file_in_a_recreated_worktree_refused(self):            # R8-04 (T41)
        out = self.worked_in("ncg-t41", lambda live, d: write(
            os.path.join(d, "wts", "a", "session-notes.txt"), "new untracked work\n"))
        self.assertIn("has uncommitted, untracked or new ignored files", out)

    def test_untracked_file_in_the_main_worktree_refused(self):               # R8-04 (T42)
        out = self.worked_in("ncg-t42", lambda live, d: write(os.path.join(live, "session-notes.txt"), "x\n"))
        self.assertIn("uncommitted, untracked or new ignored files in", out)

    def test_commit_undone_by_a_reset_refused(self):                           # R8-04 (race4 reflog)
        def work(live, d):
            write(os.path.join(live, "w.txt"), "work\n")
            git(live, "add", "w.txt")
            git(live, "commit", "-q", "-m", "someone's work")
            git(live, "reset", "-q", "--hard", "HEAD~1")
            self.assertEqual(git(live, "status", "--porcelain"), "")
        out = self.worked_in("ncg-reflog", work)
        self.assertIn("HEAD reflog of", out)

    def test_commit_undone_by_a_reset_in_a_recreated_worktree_refused(self):  # R8-04 (reflog, linked)
        def work(live, d):
            a = os.path.join(d, "wts", "a")
            git(a, "commit", "-q", "--allow-empty", "-m", "work in a")
            git(a, "reset", "-q", "--hard", "HEAD~1")
        out = self.worked_in("ncg-reflog-wt", work)
        self.assertIn("HEAD reflog of", out)

    def test_commit_undone_before_the_checkout_line_refused(self):            # R8-04: reflog SHA, within the count
        d = fresh("ncg-reflog-early")
        live, roots = undo_fixture(d)
        arch, _r, _inv, cmds, undo = step6(live, d, follow_it=False)
        lines = [l for l in cmds if not l.startswith("#")]
        follow(lines[:[i for i, l in enumerate(lines) if " checkout -f" in l][0]])   # stop before the checkout
        git(live, "commit", "-q", "--allow-empty", "-m", "someone's work")
        git(live, "reset", "-q", "--soft", "HEAD~1")
        self.assertEqual(len(reflog(live, "HEAD")), 3)                          # no more than 6.4 itself writes
        res = sh(undo_b_check(undo)[1])
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertIn("which 6.4 never checked out", res.stdout)

    def test_head_moved_away_and_back_refused(self):                          # R8-04: reflog count, known SHAs
        def work(live, d):
            git(live, "checkout", "-q", "--detach")
            git(live, "checkout", "-q", "main")
        out = self.worked_in("ncg-reflog-count", work)
        self.assertIn("the 6.4 lines write at most 3", out)

    def test_missing_folder_of_a_recreated_locked_worktree_refused_exit_1(self):   # R8-02 (2)
        out = self.worked_in("ncg-missing", lambda live, d: os.rename(os.path.join(d, "wts", "a"),
                                                                     os.path.join(d, "a-moved")))
        self.assertIn("its folder is missing", out)

    def test_ignored_files_copied_back_pass_a_new_or_edited_one_refused(self):   # R8-04 (race4), R8-05 (4)
        d = fresh("ncg-ignored")
        live, roots = undo_fixture(d)
        write(os.path.join(live, ".git", "info", "exclude"), "_staging/\n")      # the rule lives only here
        write(os.path.join(live, "_staging", "PENDING.md"), "pending: x\n")
        arch, _r, inv, cmds, undo = step6(live, d)
        self.assertEqual(read(os.path.join(live, ".git", "info", "exclude")), b"_staging/\n")
        _g, check = undo_b_check(undo)
        shutil.copytree(os.path.join(arch, "repo", "_staging"), os.path.join(live, "_staging"))   # item 5
        self.assertEqual(git(live, "status", "--porcelain"), "")                 # ignored, not untracked
        res = sh(check)
        self.assertEqual(res.returncode, 0, res.stdout)
        write(os.path.join(live, "_staging", "PENDING_REIMPORT.md"), "pending: skill-x v1.3\n")
        res = sh(check)
        self.assertEqual(res.returncode, 1, res.stdout)
        os.rename(os.path.join(live, "_staging", "PENDING_REIMPORT.md"), os.path.join(d, "moved-out.md"))
        self.assertEqual(sh(check).returncode, 0)
        write(os.path.join(live, "_staging", "PENDING.md"), "pending: x, edited\n")
        self.assertEqual(sh(check).returncode, 1)

    def tagged_remote(self, d):
        remote = os.path.join(d, "remote.git")
        subprocess.run(["git", "clone", "-q", "--mirror", "--no-local", S.purged, remote], check=True, env=ENV)
        git(remote, "tag", "-a", "v-remote", S.new_main, "-m", "remote release")
        return remote

    def test_offline_remote_then_undo_b_restores(self):                        # R8-05 (2)
        d = fresh("ncg-offline")
        remote = self.tagged_remote(d)
        live, roots = undo_fixture(d, origin=remote)
        before = snapshot(roots)
        arch, _r, _inv, cmds, undo = step6(live, d, url=remote)
        self.assertIn("refs/tags/v-remote", read(os.path.join(arch, "clone-refs.txt")).decode())
        os.rename(remote, remote + ".unreachable")
        follow(undo["B"])
        self.assertEqual(snapshot_diff(before, snapshot(roots)), [])

    def test_missing_clone_refs_file_cannot_verify_exit_2(self):               # R8-05 (2)
        d = fresh("ncg-no-refs-file")
        remote = self.tagged_remote(d)
        live, roots = undo_fixture(d, origin=remote)
        arch, _r, _inv, cmds, undo = step6(live, d, url=remote)
        os.rename(os.path.join(arch, "clone-refs.txt"), os.path.join(d, "clone-refs-moved.txt"))
        res = sh(undo_b_check(undo)[1])
        self.assertEqual(res.returncode, 2, res.stdout)
        self.assertIn("REFUSED: cannot verify the new clone", res.stdout)

    def test_inv_json_from_another_run_refused(self):
        d = fresh("ncg-other-inv")
        live, roots = undo_fixture(d)
        arch, _r, inv, cmds, undo = step6(live, d)
        check = undo_b_check(undo)[1]
        inv["new_clone"]["refs"]["refs/heads/zzz"] = S.new_main                 # a later inventory rewrote it
        with open(os.path.join(d, "inv.json"), "w", encoding="utf-8") as fh:
            json.dump(inv, fh)
        res = sh(check)
        self.assertEqual(res.returncode, 2, res.stdout)
        self.assertIn("inv.json", res.stdout)

    # ---- R9-03: each SHA comparison pinned (CR09, CR05, CR10)
    def test_carried_branch_not_checked_out_moved_to_a_new_commit_refused(self):   # R9-03 (a), CR09
        def work(live, d):
            git(live, "update-ref", "refs/heads/newmain", commit_on(live, S.new_main, "session work on newmain"))
        out = self.worked_in("ncg-r9-branch", work)
        self.assertIn("ref refs/heads/newmain at ", out)

    def test_remote_tag_re_pointed_with_tag_f_refused(self):                  # R9-03 (b), CR05
        d = fresh("ncg-r9-tag")
        remote = os.path.join(d, "remote.git")
        subprocess.run(["git", "clone", "-q", "--mirror", "--no-local", S.purged, remote], check=True, env=ENV)
        git(remote, "tag", "lt-remote", S.new_main)
        live, roots = undo_fixture(d, origin=remote)
        arch, _r, _inv, cmds, undo = step6(live, d, url=remote)
        check = undo_b_check(undo)[1]
        self.assertEqual(sh(check).returncode, 0)
        git(live, "tag", "-f", "lt-remote", commit_on(live, S.new_main, "session release"))
        res = sh(check)
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertIn("CHANGED", res.stdout)
        self.assertIn("ref refs/tags/lt-remote at ", res.stdout)

    def test_kept_stash_entry_dropped_and_another_stashed_refused(self):       # R9-03 (c), CR10
        def work(live, d):
            git(live, "stash", "drop", "-q")
            write(os.path.join(live, "README.md"), "session work\n")
            git(live, "stash", "-q")
            self.assertEqual(len(reflog(live, "refs/stash")), 1)                 # the same count as kept
        out = self.worked_in("ncg-r9-stash", work)
        self.assertIn("stash entries differ from the kept ones (1 now)", out)

    # ---- R9-09: the remaining check-new-clone cases (IG08, RL05, RL03, IG04)
    def test_ignored_file_in_a_kept_linked_worktree_copied_back_passes(self):  # R9-09, IG08
        d = fresh("ncg-r9-ign-linked")
        live, roots = undo_fixture(d)
        a = os.path.join(d, "wts", "a")
        write(os.path.join(a, "build.log"), "local build log\n")                 # ignored by .gitignore (*.log)
        arch, _r, inv, cmds, undo = step6(live, d)
        self.assertEqual([w["ignored"] for w in inv["worktrees"] if norm(w["path"]) == norm(a)], [["build.log"]])
        shutil.copy2(os.path.join(find_archived(arch, "-a"), "build.log"), os.path.join(a, "build.log"))   # item 5
        res = sh(undo_b_check(undo)[1])
        self.assertEqual(res.returncode, 0, res.stdout)
        write(os.path.join(a, "build.log"), "local build log, edited\n")
        self.assertEqual(sh(undo_b_check(undo)[1]).returncode, 1)

    def test_fetch_moving_origin_past_the_clones_own_head_entry_passes(self):  # R9-09, RL05
        d = fresh("ncg-r9-fetch")
        remote = os.path.join(d, "remote.git")
        subprocess.run(["git", "clone", "-q", "--mirror", "--no-local", S.purged, remote], check=True, env=ENV)
        live = S.live(os.path.join(d, "live"), remote)
        git(live, "commit", "-q", "--allow-empty", "-m", "local kept work on main")   # main ahead of the remote
        git(live, "branch", "-D", "newmain")                                     # no carried ref at the remote's main
        arch, _r, _inv, cmds, undo = step6(live, d, url=remote)
        check = undo_b_check(undo)[1]
        self.assertIn(S.new_main, reflog(live, "HEAD"))                          # git clone's own HEAD entry
        res = sh(check)
        self.assertEqual(res.returncode, 0, res.stdout)
        git(remote, "update-ref", "refs/heads/main", commit_on(remote, S.new_main, "pushed later by someone else"))
        git(live, "fetch", "-q", "origin")                                       # origin/main leaves that entry
        self.assertNotIn(S.new_main, refs(live).values())
        res = sh(check)
        self.assertEqual(res.returncode, 0, res.stdout)

    def test_recreated_worktree_head_away_and_back_refused(self):              # R9-09, RL03
        def work(live, d):
            c = os.path.join(d, "wts", "c-Проект")
            git(c, "checkout", "-q", "--detach", git(live, "rev-parse", "refs/heads/a-br"))
            git(c, "checkout", "-q", "--detach", S.new_main)
            self.assertEqual(git(c, "status", "--porcelain"), "")
        out = self.worked_in("ncg-r9-away", work)
        self.assertIn("has 3 entries; the 6.4 lines write at most 2", out)

    def test_ignored_file_edited_to_the_same_size_and_mtime_refused(self):     # R9-09, IG04
        d = fresh("ncg-r9-same-size")
        live, roots = undo_fixture(d)
        write(os.path.join(live, ".git", "info", "exclude"), "_staging/\n")
        write(os.path.join(live, "_staging", "PENDING.md"), "pending: x\n")
        arch, _r, inv, cmds, undo = step6(live, d)
        shutil.copytree(os.path.join(arch, "repo", "_staging"), os.path.join(live, "_staging"))   # item 5
        check = undo_b_check(undo)[1]
        self.assertEqual(sh(check).returncode, 0)
        f = os.path.join(live, "_staging", "PENDING.md")
        st = os.stat(f)
        write(f, "pending: y\n")                                                 # other bytes, the same size
        os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns))                         # and the same mtime (cp -p)
        self.assertEqual((os.stat(f).st_size, os.stat(f).st_mtime_ns), (st.st_size, st.st_mtime_ns))
        res = sh(check)
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertIn("uncommitted, untracked or new ignored files in", res.stdout)


class ScriptLocationTest(unittest.TestCase):
    """R9-01: the printed lines call the script by its absolute path, so a script inside the checkout Step 6 moves
    is gone (or the new clone's) when Undo B needs it. inventory, check-unchanged and check-new-clone refuse to run
    from inside <repo> or any of its worktrees; a copy outside every checkout works through the undo."""

    def copy_script(self, folder):
        os.makedirs(folder, exist_ok=True)
        shutil.copy2(SCRIPT, os.path.join(folder, "local_cleanup.py"))
        return os.path.join(folder, "local_cleanup.py")

    @staticmethod
    def link_folder(target, link):
        """A directory junction (Windows) or symlink (POSIX) at link pointing at target; None if none can be made."""
        try:
            if os.name == "nt":
                import _winapi
                _winapi.CreateJunction(target, link)
            else:
                os.symlink(target, link, target_is_directory=True)
        except (OSError, ImportError, AttributeError):
            return None
        return link if os.path.isdir(link) else None

    def run_copy(self, script, *args):
        return subprocess.run([sys.executable, "-I", script] + list(args), capture_output=True, encoding="utf-8",
                              errors="strict", env=ENV)

    def test_inside_the_checkout_or_a_worktree_refused_outside_copy_undone_byte_for_byte(self):
        d = fresh("self-inside")
        live, roots = undo_fixture(d)
        write(os.path.join(live, ".git", "info", "exclude"), "/tools/\n")      # an ignored copy (~/.claude/skills)
        inside = [self.copy_script(os.path.join(live, "tools", "scripts")),
                  self.copy_script(os.path.join(d, "wts", "a", "tools", "scripts"))]      # in a linked worktree
        if os.name == "nt":                                                     # Windows paths ignore case
            inside.append(inside[0].upper())
        arch = os.path.join(d, "arch")
        inv_args = ["inventory", live, S.old, "--out", os.path.join(d, "inv.json"), "--archive", arch,
                    "--clone-url", S.purged]
        for script in inside:
            r = self.run_copy(script, *inv_args)
            self.assertEqual(r.returncode, 2, (script, r.stdout))
            self.assertTrue(r.stdout.startswith("REFUSED: this script ("), r.stdout)
            self.assertIn("copy scripts/ to a folder outside the checkout", r.stdout)
            self.assertNotIn(BEGIN, r.stdout)
            for mode, extra in (("check-unchanged", ["0" * 20]), ("check-new-clone", [os.path.join(d, "x.json"),
                                                                                       "0" * 20])):
                r = self.run_copy(script, mode, live, *extra)
                self.assertEqual(r.returncode, 2, (mode, r.stdout))
                self.assertIn("REFUSED: this script (", r.stdout)
        sibling = self.copy_script(os.path.join(d, "live-B", "scripts"))       # R10-08: beside <d>/live, not in it
        r = self.run_copy(sibling, "check-unchanged", live, "0" * 20)
        self.assertEqual(r.returncode, 1, r.stdout)                             # it ran: a wrong digest, not REFUSED
        self.assertIn("CHANGED since inventory", r.stdout)
        link = self.link_folder(os.path.join(live, "tools"), os.path.join(d, "tools-link"))
        if link:                                                                # R10-08: a link from outside into it
            r = self.run_copy(os.path.join(link, "scripts", "local_cleanup.py"), *inv_args)
            self.assertEqual(r.returncode, 2, r.stdout)
            self.assertTrue(r.stdout.startswith("REFUSED: this script ("), r.stdout)
        else:                                                                   # never skip: check the resolution
            self.assertIn("os.path.realpath(", inspect.getsource(load_module().real))
        self.assertFalse(os.path.exists(arch))
        before, state = snapshot(roots), git_state(live)
        outside = self.copy_script(os.path.join(d, "B", "scripts"))
        r = self.run_copy(outside, *inv_args)
        self.assertEqual(r.returncode, 0, r.stdout)
        cmds = [l for l in block(r.stdout, BEGIN, UNDO_A) if not l.startswith("#")]
        undo_b = block(r.stdout, UNDO_B, END)
        own = "%s -I %s " % (shlex.quote(PYEXE), shlex.quote(outside))
        self.assertTrue(cmds[0].startswith(own + "check-unchanged "), cmds[0])
        self.assertEqual(len([l for l in undo_b if l.startswith(own + "check-new-clone ")]), 1, undo_b)
        clone_at = [i for i, l in enumerate(cmds) if l.startswith(NC + "git clone")][0]
        follow(cmds[:clone_at + 1])                                             # 6.3 moved it all, then the clone
        self.assertFalse(os.path.exists(inside[0]))                             # the inside copy is in the archive
        follow(undo_b)
        self.assertEqual(snapshot_diff(before, snapshot(roots)), [])
        self.assertEqual(git_state(live), state)
        self.assertFalse(os.path.exists(os.path.join(arch, "repo")))


class PowerShellStepTest(unittest.TestCase):
    """R9-09 (SL01): SKILL.md Step 6 item 1's capture-process check, run as written in `powershell -Command`: its
    own process (whose command line holds the pattern) is filtered out by $PID; a real match is still printed."""

    def test_capture_process_check_ignores_itself_and_finds_a_real_run(self):
        with open(SKILL_MD, encoding="utf-8") as fh:
            lines = [l.strip() for l in fh if "Get-CimInstance Win32_Process" in l and "capture_runtime_cache.py" in l]
        self.assertEqual(len(lines), 1, lines)
        check = lines[0].split("   #", 1)[0].strip()                            # without the trailing comment
        token = "gate-sl01-%d-capture.py" % os.getpid()                         # never a real capture run's name
        check = check.replace("capture_runtime_cache.py", token)
        self.assertIn("$_.ProcessId -ne $PID", check)                          # the filter SL01 removes
        if not (os.name == "nt" and shutil.which("powershell")):                # never skip (CI skip baseline is 0):
            return                                                              # off Windows only the text is checked

        def ps():
            return subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", check],
                                  capture_output=True, encoding="utf-8", errors="replace")
        res = ps()
        self.assertEqual((res.returncode, res.stdout.strip()), (0, ""), res.stdout + res.stderr)
        run_ = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", token])
        try:
            time.sleep(1)
            res = ps()
            self.assertIn(str(run_.pid), res.stdout, res.stdout + res.stderr)
        finally:
            run_.kill()
            run_.wait()


class CheckUnchangedTest(unittest.TestCase):
    """R7-04 (race 1): the first 6.3 line re-checks the digest inventory printed; any change to worktrees, refs,
    stash entries or uncommitted files since then stops the procedure before anything moves."""

    def changed_after_inventory(self, name, change):
        d = fresh(name)
        live, roots = undo_fixture(d)
        arch, r, inv, cmds, undo = step6(live, d, follow_it=False)
        first = [l for l in cmds if not l.startswith("#")][0]
        self.assertEqual(cmds[0][:6], "# 6.3 ")
        self.assertEqual(first, "%s check-unchanged %s %s --archive %s" % (PY, shlex.quote(live), inv["digest"],
                                                                          shlex.quote(arch)))
        self.assertEqual(sh(first).returncode, 0, sh(first).stdout)
        self.assertEqual(run("check-unchanged", live, inv["digest"]).returncode, 0)
        change(live, d)
        res = sh(first)
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("CHANGED since inventory", res.stdout)
        with self.assertRaises(AssertionError):                                 # following stops at line 1
            follow(cmds)
        self.assertTrue(os.path.isdir(live) and not os.path.exists(os.path.join(arch, "repo")))

    def test_capture_run_branch_after_inventory(self):                          # race1_capture_after_inventory
        def capture(live, d):
            wt = os.path.join(d, "cap")
            git(live, "worktree", "add", "-q", "--detach", wt, S.new_main)
            git(wt, "switch", "-q", "-c", "capture/runtime-cache-1")
            git(wt, "commit", "-q", "--allow-empty", "-m", "capture")
            git(live, "worktree", "remove", "--force", wt)
        self.changed_after_inventory("cu-capture", capture)

    def test_commit_in_a_linked_worktree(self):
        self.changed_after_inventory("cu-commit", lambda live, d: git(
            os.path.join(d, "wts", "a"), "commit", "-q", "--allow-empty", "-m", "x"))

    def test_new_stash_entry(self):
        def stash(live, d):
            write(os.path.join(live, "README.md"), "y\n")
            git(live, "stash", "-q")
        self.changed_after_inventory("cu-stash", stash)

    def test_older_stash_entry_dropped(self):                                   # refs/stash itself does not move
        d = fresh("cu-stash-drop")
        live, roots = undo_fixture(d)
        write(os.path.join(live, "README.md"), "second\n")
        git(live, "stash", "-q")
        top = git(live, "rev-parse", "refs/stash")
        _arch, _r, inv, cmds, _u = step6(live, d, follow_it=False)
        git(live, "stash", "drop", "-q", "stash@{1}")
        self.assertEqual(git(live, "rev-parse", "refs/stash"), top)
        res = run("check-unchanged", live, inv["digest"])
        self.assertEqual(res.returncode, 1, res.stdout)

    def test_edit_in_a_kept_worktree(self):
        self.changed_after_inventory("cu-edit", lambda live, d: write(
            os.path.join(d, "wts", "c-Проект", "README.md"), "edited\n"))

    def test_per_worktree_ref_in_a_linked_worktree(self):
        self.changed_after_inventory("cu-perwt", lambda live, d: git(
            os.path.join(d, "wts", "a"), "update-ref", "refs/bisect/bad", S.new_main))

    def test_untracked_file_in_a_kept_worktree(self):                           # R8-04 (T39)
        self.changed_after_inventory("cu-untracked", lambda live, d: write(
            os.path.join(d, "wts", "a", "session-notes.txt"), "new untracked work\n"))

    def test_lock_added_to_a_worktree(self):
        self.changed_after_inventory("cu-lock", lambda live, d: git(
            live, "worktree", "lock", os.path.join(d, "wts", "c-Проект")))

    def test_bad_digest_or_repo_exit_2(self):
        d = fresh("cu-bad")
        live = S.live(os.path.join(d, "live"))
        self.assertEqual(run("check-unchanged", os.path.join(d, "nope"), "0" * 20).returncode, 2)
        self.assertEqual(run("check-unchanged", live, "not-a-digest").returncode, 2)


class EncodingTest(unittest.TestCase):
    """R7-02: inventory runs WITHOUT -X utf8, under python -I, its stdout a pipe (`| tee`, as SKILL.md item 2),
    with Cyrillic and CJK folder names, branch names and stash messages; the tee'd file is UTF-8 and every printed
    command, run from it, reproduces the names exactly."""

    def test_non_cp1252_names_through_tee_then_followed(self):
        d = fresh("enc Отчёт 日本")
        live = S.live(os.path.join(d, "live Проект"))
        kept = commit_on(live, S.new_main, "kept")
        git(live, "update-ref", "refs/heads/feature/отчёт-日本", kept)
        git(live, "tag", "-a", "релиз-版本", kept, "-m", "tag")
        wt = os.path.join(d, "wts", "дерево 木")
        git(live, "worktree", "add", "-q", "-b", "ветка/枝", wt, kept)
        git(live, "worktree", "lock", "--reason", "сессия 会话", wt)
        write(os.path.join(live, "README.md"), "s\n")
        git(live, "stash", "push", "-q", "-m", "Отчёт 日本 it's")
        stash_msgs = git(live, "log", "-g", "--format=%gs", "refs/stash", "--")
        arch, txt = os.path.join(d, "архив 档案"), os.path.join(d, "inventory-1.txt")
        cmd = "%s %s inventory %s %s --out %s --archive %s --clone-url %s | tee %s" % tuple(
            shlex.quote(x) for x in (sys.executable, SCRIPT, live, S.old, os.path.join(d, "inv.json"), arch,
                                     S.purged, txt))
        cmd = cmd.replace(shlex.quote(sys.executable) + " ", shlex.quote(sys.executable) + " -I ", 1)
        self.assertNotIn("-X", cmd)
        res = subprocess.run([SH, script_file("set -o pipefail; " + cmd)], capture_output=True, env=ENV)
        self.assertEqual(res.returncode, 0, res.stdout.decode("utf-8", "replace") + res.stderr.decode("utf-8", "replace"))
        text = read(txt).decode("utf-8")                                        # strict: the file is UTF-8
        self.assertNotIn(chr(13), text)                                           # LF only: bash can run it as a file
        self.assertNotIn("\\u", text)
        self.assertNotIn("\\x", text)
        for name in ("feature/отчёт-日本", "релиз-版本", "дерево 木", "ветка/枝", "Отчёт 日本 it", "сессия 会话"):
            self.assertIn(name, text)
        follow(block(text, BEGIN, UNDO_A))
        self.assertEqual(git(live, "rev-parse", "refs/heads/feature/отчёт-日本"), kept)
        self.assertEqual(git(live, "rev-parse", "refs/tags/релиз-版本^{}"), kept)
        self.assertEqual(git(live, "log", "-g", "--format=%gs", "refs/stash", "--"), stash_msgs)
        rows = {w["path"]: w for w in wt_list(live)}
        self.assertEqual(rows[norm(wt)]["branch"], "refs/heads/ветка/枝")
        self.assertEqual(rows[norm(wt)]["locked"], "сессия 会话")

    def test_a_name_that_is_not_utf8_is_refused_not_mangled(self):
        mod = load_module()
        mod.check_writable(["ascii", "Отчёт 日本"])
        with self.assertRaises(mod.Refuse):
            mod.check_writable(["ok", "refs/heads/caf\udce9"])                  # a Latin-1 byte, surrogate-escaped

    def test_packed_ref_name_with_byte_e9_refused_end_to_end(self):           # R8-05 (6), T26
        d = fresh("enc-e9")
        live = S.live(os.path.join(d, "live"))
        with open(os.path.join(live, ".git", "packed-refs"), "ab") as fh:
            fh.write(S.new_main.encode() + b" refs/heads/caf\xe9\n")
        res = subprocess.run([sys.executable, "-I", SCRIPT, "inventory", live, S.old, "--out",
                              os.path.join(d, "inv.json"), "--archive", os.path.join(d, "arch"), "--clone-url",
                              S.purged], capture_output=True, env=ENV)
        out = res.stdout.decode("utf-8")                                        # strict: nothing mangled was written
        self.assertEqual(res.returncode, 2, out + res.stderr.decode("utf-8", "replace"))
        self.assertTrue(out.startswith("REFUSED: output line "), out)
        self.assertIn("not valid UTF-8", out)
        self.assertNotIn(BEGIN, out)
        self.assertEqual(res.stderr, b"")


class Step6LayoutTest(unittest.TestCase):
    """Each layout inventory accepts, followed through the printed commands."""

    def follow_layout(self, name, build, extra=()):
        d = fresh(name)
        live = S.live(os.path.join(d, "live"))
        info = build(live, d)
        arch, r, inv, cmds, _undo = step6(live, d, extra=extra(info) if callable(extra) else extra)
        self.assertEqual(run("overlap", live, S.old).returncode, 0)
        self.assertEqual(git(live, "status", "--porcelain"), "")
        return live, arch, info, r, inv, cmds

    def test_old_main_checkout_with_kept_local_main_ahead(self):                # R4-01, T019
        def build(live, d):
            write(os.path.join(live, "local.txt"), "local kept work\n")
            git(live, "add", "-A")
            git(live, "commit", "-q", "-m", "local kept")
            kept = git(live, "rev-parse", "main")
            git(live, "checkout", "-q", "old-feature")
            git(live, "update-ref", "refs/worktree/mark", S.new_main)           # the OLD main's own ref
            return kept
        live, arch, kept, _r, inv, cmds = self.follow_layout("old-main-ahead", build)
        self.assertEqual(git(live, "rev-parse", "refs/heads/main"), kept)
        self.assertEqual(git(live, "rev-parse", "HEAD"), kept)
        self.assertEqual(git(live, "symbolic-ref", "-q", "HEAD", check=False), "")
        self.assertEqual(read(os.path.join(live, "local.txt")), b"local kept work\n")
        self.assertFalse([c for c in cmds if "refs/worktree" in c], cmds)
        self.assertEqual(git(live, "for-each-ref", "refs/worktree"), "")
        self.assertEqual(git(os.path.join(arch, "repo"), "rev-parse", "refs/worktree/mark"), S.new_main)

    def test_detached_main_at_a_local_commit_a_branch_reaches(self):           # R4-04, R8-04 (T45)
        def build(live, d):
            git(live, "checkout", "-q", "--detach")
            write(os.path.join(live, "w.txt"), "detached work\n")
            git(live, "add", "-A")
            git(live, "commit", "-q", "-m", "detached work")
            mid = git(live, "rev-parse", "HEAD")
            git(live, "commit", "-q", "--allow-empty", "-m", "more work")
            git(live, "branch", "saved")                                        # saved is AHEAD of the HEAD below
            git(live, "checkout", "-q", "--detach", mid)
            return mid
        live, _arch, head, r, _inv, _c = self.follow_layout("detached-main", build)
        self.assertEqual(git(live, "rev-parse", "HEAD"), head)
        self.assertNotIn(head, refs(live).values())                             # HEAD is no ref's tip
        self.assertEqual(git(live, "symbolic-ref", "-q", "HEAD", check=False), "")
        res = sh(undo_b_check({"B": block(r.stdout, UNDO_B, END)})[1])        # the untouched new clone passes
        self.assertEqual(res.returncode, 0, res.stdout)

    def test_worktree_detached_at_an_ancestor_of_a_carried_branch(self):       # T013
        def build(live, d):
            wt = os.path.join(d, "wt-mid")
            git(live, "worktree", "add", "-q", "--detach", wt, S.new_main + "~1")
            return wt
        live, _arch, wt, _r, _inv, _c = self.follow_layout("detached-ancestor", build)
        rows = {w["path"]: w for w in wt_list(live)}
        self.assertEqual(rows[norm(wt)]["head"], git(S.purged, "rev-parse", "main~1"))
        self.assertTrue(rows[norm(wt)]["detached"])

    def test_old_main_checkout_and_a_kept_worktree_on_main(self):              # R4-04
        def build(live, d):
            git(live, "checkout", "-q", "old-feature")
            wt = os.path.join(d, "wt-main")
            git(live, "worktree", "add", "-q", wt, "main")
            return wt
        live, _arch, wt, _r, _inv, _c = self.follow_layout("old-main-wt-main", build)
        rows = {w["path"]: w for w in wt_list(live)}
        self.assertEqual(rows[norm(wt)]["branch"], "refs/heads/main")
        self.assertTrue(rows[norm(live)]["detached"])

    def test_per_worktree_ref_of_an_old_worktree_stays_in_the_archive(self):  # R4-04 (E)
        def build(live, d):
            wt = os.path.join(d, "wt-old")
            git(live, "worktree", "add", "-q", wt, "old-feature")
            git(wt, "update-ref", "refs/worktree/mark", S.new_main)
        live, arch, _i, _r, inv, _c = self.follow_layout("perwt-old", build)
        self.assertNotIn("refs/worktree/mark", {r["name"] for r in inv["refs"]})
        self.assertEqual(git(live, "for-each-ref", "refs/worktree"), "")
        self.assertEqual(git(find_archived(arch, "wt-old"), "rev-parse", "refs/worktree/mark"), S.new_main)

    def test_purged_remote_on_a_local_path_with_old_objects_left_unreachable(self):   # e2e finding (round 7)
        d = fresh("local-remote")
        remote = os.path.join(d, "remote.git")
        subprocess.run(["git", "clone", "-q", "--mirror", "--no-local", S.purged, remote], check=True, env=ENV)
        git(remote, "fetch", "-q", S.backup, "+refs/heads/*:refs/old/*")
        for ref in git(remote, "for-each-ref", "--format=%(refname)", "refs/old").split():
            git(remote, "update-ref", "-d", ref)                                # old objects stay, unreachable
        self.assertTrue(exists(remote, S.c[1]))
        live = S.live(os.path.join(d, "live"))
        step6(live, d, url=remote)
        self.assertEqual(run("overlap", live, S.old).returncode, 0)

    def test_duplicate_stash_shas_all_stored(self):                           # R4-12 (F5)
        def build(live, d):
            write(os.path.join(live, "README.md"), "x\n")
            git(live, "stash", "-q")
            first = git(live, "rev-parse", "refs/stash")
            write(os.path.join(live, "README.md"), "y\n")
            git(live, "stash", "-q")
            git(live, "stash", "store", "-q", "-m", "dup", first)               # the same SHA twice
            return reflog(live, "refs/stash")
        live, _arch, before, _r, _inv, _c = self.follow_layout("dup-sha", build)
        self.assertEqual(reflog(live, "refs/stash"), before)

    def test_linked_worktrees_with_the_same_folder_name(self):                 # R4-12 (T16)
        def build(live, d):
            for i in (1, 2):
                git(live, "worktree", "add", "-q", "-b", "app%d" % i, os.path.join(d, "wts%d" % i, "app"), S.new_main)
        _live, arch, _i, _r, _inv, _c = self.follow_layout("same-name", build)
        self.assertEqual(sorted(os.listdir(os.path.join(arch, "worktrees"))), ["0-app", "1-app"])

    def test_ignored_paths_named_exactly_and_left_in_the_archive(self):       # R4-03, R5-01
        def build(live, d):
            write(os.path.join(live, ".claude", "keep.txt"), "tracked\n")
            write(os.path.join(live, "tools", "t.py"), "tracked\n")
            git(live, "add", "-A")
            git(live, "commit", "-q", "-m", "tracked folders")
            write(os.path.join(live, ".git", "info", "exclude"), "_staging/\n__pycache__/\n*.local.json\n")
            write(os.path.join(live, "_staging", "PENDING_REIMPORT.md"), "# pending\n")
            write(os.path.join(live, "debug.log"), "x\n")                       # *.log is ignored
            write(os.path.join(live, ".claude", "prefs.local.json"), "{}\n")
            write(os.path.join(live, "tools", "__pycache__", "t.pyc"), "x\n")
            write(os.path.join(live, "tools", "real-identifiers.local.json"), "{}\n")
            wt = os.path.join(d, "wt")
            git(live, "worktree", "add", "-q", "-b", "wt-br", wt, "main")
            write(os.path.join(wt, "notes.local.json"), "{}\n")
            return wt
        live, arch, wt, r, inv, _c = self.follow_layout("ignored", build)
        ign = {norm(w["path"]): w["ignored"] for w in inv["worktrees"]}
        main_ign = [".claude/prefs.local.json", "_staging/", "debug.log", "tools/__pycache__/",
                    "tools/real-identifiers.local.json"]
        self.assertEqual(ign[norm(live)], main_ign)                              # never collapsed to `tools/`
        self.assertEqual(ign[norm(wt)], ["notes.local.json"])
        self.assertIn("        ignored, NOT carried (stays in the archive): " + ", ".join(main_ign),
                      r.stdout.splitlines())
        self.assertFalse(os.path.exists(os.path.join(live, "_staging")))
        self.assertTrue(os.path.isfile(os.path.join(arch, "repo", "_staging", "PENDING_REIMPORT.md")))
        self.assertTrue(os.path.isfile(os.path.join(live, "tools", "t.py")))

    def test_ignored_folder_holding_a_worktree_never_listed(self):            # R5-01 (Blast F1), E01
        d = fresh("ignored-holds-wt")
        live = S.live(os.path.join(d, "live"))
        write(os.path.join(live, ".git", "info", "exclude"), ".claude/worktrees/\n*.local.json\n")
        write(os.path.join(live, ".claude", "prefs.local.json"), "{}\n")
        git(live, "worktree", "add", "-q", "-b", "wt1", os.path.join(live, ".claude", "worktrees", "wt1"),
            S.new_main)
        r, inv = inventory(live, os.path.join(d, "inv.json"))
        self.assertEqual(r.returncode, 2, r.stdout)                              # the nested worktree is refused
        ignored = [l.strip() for l in r.stdout.splitlines() if "ignored, NOT carried" in l]   # refused: no inv.json
        self.assertEqual(ignored, ["ignored, NOT carried (stays in the archive): .claude/prefs.local.json"])

    def test_kept_submodule_deinit_then_init_after_step_6(self):
        def build(live, d):
            k = os.path.join(d, "k")
            git(live, "worktree", "add", "-q", "-b", "k-br", k, S.new_main)
            add_submodule(k)
            git(k, "submodule", "deinit", "-q", "sub")                          # the printed fix
            return k
        _live, _arch, k, _r, _inv, _c = self.follow_layout("submodule-after", build)
        git(k, "submodule", "update", "-q", "--init")                           # the step after Step 6
        self.assertEqual(read(os.path.join(k, "sub", "l.txt")), b"lib\n")

    def test_hooks_path_outside_the_checkout_refused_then_confirmed_and_set_again(self):   # N06, R11-02
        def build(live, d):
            hooks = os.path.join(d, "machine-hooks")
            write(os.path.join(hooks, "pre-push"), "#!/bin/sh\nexit 1\n")
            value = hooks.replace(os.sep, "/")
            git(live, "config", "core.hooksPath", value)
            r = run("inventory", live, S.old, "--out", os.path.join(d, "check.json"))
            self.assertEqual(r.returncode, 2, r.stdout)                         # unconfirmed: refused
            self.assertEqual(printed_fix(r.stdout, live, "core.hookspath")[0], "--hooks-path " + shlex.quote(value))
            return value
        live, arch, value, _r, _inv, cmds = self.follow_layout("hooks-outside", build,
                                                               lambda value: ("--hooks-path", value))
        self.assertEqual([c for c in cmds if "hookspath" in c.lower()],
                         [G(live) + "config --replace-all core.hookspath %s" % shlex.quote(value)])
        self.assertEqual(git(os.path.join(arch, "repo"), "config", "core.hooksPath"), value)   # the archive's: as is
        self.assertEqual(git(live, "config", "--get-all", "core.hooksPath"), value)

    def test_dotted_branch_upstream_carried(self):                              # N14
        def build(live, d):
            git(live, "branch", "rel.1", S.new_main)
            git(live, "config", "branch.rel.1.remote", "origin")
            git(live, "config", "branch.rel.1.merge", "refs/heads/rel.1")
        live, _arch, _i, _r, _inv, _c = self.follow_layout("dotted", build)
        self.assertEqual(git(live, "config", "--get", "branch.rel.1.merge"), "refs/heads/rel.1")
        self.assertEqual(git(live, "config", "--get", "branch.rel.1.remote"), "origin")

    def test_worktree_locked_without_a_reason_relocked(self):                   # N17
        def build(live, d):
            wt = os.path.join(d, "wt")
            git(live, "worktree", "add", "-q", "-b", "wt-br", wt, S.new_main)
            git(live, "worktree", "lock", wt)
            return wt
        live, _arch, wt, _r, _inv, _c = self.follow_layout("lock-no-reason", build)
        self.assertEqual({w["path"]: w["locked"] for w in wt_list(live)}[norm(wt)], "")

    def test_lock_reason_with_tab_quote_and_backslash_carried_exactly(self):   # git C-quotes it in porcelain
        reason = 'tab\there "quoted" back\\slash сессия'

        def build(live, d):
            wt = os.path.join(d, "wt")
            git(live, "worktree", "add", "-q", "-b", "wt-br", wt, S.new_main)
            git(live, "worktree", "lock", "--reason", reason, wt)
            return wt
        live, _arch, wt, _r, inv, _c = self.follow_layout("lock-quoted", build)
        self.assertEqual([w["lock_reason"] for w in inv["worktrees"] if w["locked"]], [reason])
        locked = git(wt, "rev-parse", "--path-format=absolute", "--git-path", "locked")
        self.assertEqual(read(locked).decode("utf-8"), reason + "\n")          # as `git worktree lock` writes it

    def test_stash_entry_holding_a_purged_blob_stays_in_the_archive(self):
        def build(live, d):
            write(os.path.join(live, "f.txt"), "secret v1\n")                   # the very blob the purge dropped
            git(live, "add", "f.txt")
            git(live, "stash", "-q")
        live, arch, _i, _r, inv, _c = self.follow_layout("stash-purged-blob", build)
        self.assertEqual([e["old"] for e in inv["stash"]], [True])
        self.assertEqual(git(live, "stash", "list"), "")
        self.assertEqual(len(reflog(os.path.join(arch, "repo"), "refs/stash")), 1)


class Step6KeepsEverythingTest(unittest.TestCase):
    """Data that in-place cleanup lost in rounds 1-3 is still in the archive after the procedure."""

    def test_round_3_cases_stay_in_the_archive(self):
        d = fresh("keeps")
        c, nm = S.c, S.new_main
        live = S.live(os.path.join(d, "live"))
        sm = os.path.join(d, "wts", "sm")                                   # R3-02: old worktree, submodule
        git(live, "worktree", "add", "-q", "-b", "sm-br", sm, c[2])
        sub_commit = unpushed_submodule_commit(add_submodule(sm))
        write(os.path.join(live, "README.md"), "kept stash\n")              # R3-01: stash entries
        git(live, "stash", "-q")
        write(os.path.join(sm, "f.txt"), "another session's stash\n")
        git(sm, "stash", "-q")
        stash_before = reflog(live, "refs/stash")
        write(os.path.join(live, "README.md"), "to drop\n")                 # R3-03: a dropped stash
        git(live, "stash", "-q")
        dropped = git(live, "rev-parse", "refs/stash")
        git(live, "stash", "drop", "-q")
        r = commit_on(live, nm, "reflog only")                               # a reflog-only commit
        git(live, "update-ref", "-m", "away", "refs/heads/main", r)
        git(live, "update-ref", "-m", "back", "refs/heads/main", nm)
        bw = os.path.join(d, "wts", "bw")                                    # refs/bisect, refs/worktree
        git(live, "worktree", "add", "-q", "--detach", bw, c[1])
        git(bw, "update-ref", "refs/bisect/bad", c[1])
        git(bw, "update-ref", "refs/worktree/x", c[2])
        arch, _r, _inv, _cmds, _u = step6(live, d)
        repo = os.path.join(arch, "repo")
        self.assertEqual(run("overlap", live, S.old).returncode, 0)
        self.assertEqual(reflog(repo, "refs/stash"), stash_before)
        self.assertTrue(exists(repo, dropped))
        self.assertIn(r, reflog(repo, "refs/heads/main"))
        archived_bw = find_archived(arch, "bw")
        self.assertEqual(git(archived_bw, "rev-parse", "refs/bisect/bad"), c[1])
        self.assertEqual(git(archived_bw, "rev-parse", "refs/worktree/x"), c[2])
        modules = os.path.join(repo, ".git", "worktrees", "sm", "modules", "sub")   # its repository moved whole
        found = subprocess.run(["git", "--git-dir", modules, "--work-tree", modules, "cat-file", "-e", sub_commit],
                               env=ENV, capture_output=True)                    # its core.worktree is relative
        self.assertEqual(found.returncode, 0, found.stderr)


class Step6InputTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        d = cls.d = fresh("step6-input")
        cls.live = S.live(os.path.join(d, "live"))
        cls.wt = os.path.join(d, "wt")
        git(cls.live, "worktree", "add", "-q", "--detach", cls.wt, S.new_main)

    def inv(self, *extra):
        out = os.path.join(self.d, "inv-x.json")
        if os.path.lexists(out):
            set_aside(out)
        return run("inventory", self.live, S.old, "--out", out, *extra)

    def assert_refused(self, r, text):
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("REFUSED: " + text, r.stdout.splitlines())
        self.assertNotIn(BEGIN, r.stdout)

    def test_without_archive_no_commands_printed(self):
        r = self.inv()
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertNotIn(BEGIN, r.stdout)
        self.assertIn("pass --archive <B>/rehome-<n> to print the Step 6 commands", r.stdout.splitlines())

    def test_existing_archive_dir_refused(self):
        arch = os.path.join(self.d, "exists")
        os.makedirs(arch)
        self.assert_refused(self.inv("--archive", arch, "--clone-url", S.purged),
                            "archive dir exists (never reused): %s" % arch)

    def test_archive_inside_the_repo_or_a_worktree_refused(self):
        for base in (self.live, self.wt):
            self.assert_refused(self.inv("--archive", os.path.join(base, "arch"), "--clone-url", S.purged),
                                "the archive dir is inside %s; put it outside every checkout" % base)

    def test_clone_url_naming_the_checkout_refused(self):
        self.assert_refused(self.inv("--archive", os.path.join(self.d, "a1"), "--clone-url", self.live),
                            "the clone URL is this checkout: clone the purged remote, never the old copy")

    def test_clone_url_defaults_to_origin_and_refused_without_one(self):
        r = self.inv("--archive", os.path.join(self.d, "a2"))
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn(clone_line(shlex.quote(S.purged), self.live, os.path.join(self.d, "a2")), r.stdout.splitlines())
        d = fresh("no-origin")
        live = S.live(os.path.join(d, "live"))
        git(live, "remote", "remove", "origin")
        r = run("inventory", live, S.old, "--out", os.path.join(d, "inv.json"), "--archive", os.path.join(d, "a"))
        self.assert_refused(r, "no remote url (origin's, or the first remote's): pass --clone-url <the purged remote>")

    def test_relative_paths_resolved_against_the_working_directory(self):     # G1-18
        r = run("inventory", "live", S.old, "--out", "inv-rel.json", "--archive", "arch-rel", "--clone-url",
                S.purged, cwd=self.d)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn(guarded_mv(self.live, os.path.join(self.d, "arch-rel", "repo")), r.stdout.splitlines())

    def test_help_names_every_option_the_skill_uses(self):
        r = run("inventory", "--help")
        for opt in ("--out", "--archive", "--clone-url"):
            self.assertIn(opt, r.stdout)
        top = run("--help").stdout
        self.assertIn("{changed,inventory,overlap,check-unchanged,check-new-clone}", top)
        self.assertIn("digest", run("check-unchanged", "--help").stdout)
        self.assertIn("--archive", run("check-unchanged", "--help").stdout)
        self.assertIn("inv", run("check-new-clone", "--help").stdout)


# ==================================================================== SKILL.md freeze / unfreeze recipe

def skill_blocks():
    """The ```bash blocks of SKILL.md."""
    with open(SKILL_MD, encoding="utf-8") as fh:
        return re.findall(r"```bash\n(.*?)```", fh.read(), re.S)


class FreezeRecipeTest(unittest.TestCase):
    """R6-02: SKILL.md Step 0 freeze and Step 6 unfreeze, run as written, on a plain remote, one with one
    custom pushurl and one with two pushurls."""

    FILE = "pushurls-before-<clone>.txt"

    def recipes(self):
        freeze = [b for b in skill_blocks() if self.FILE in b and "--replace-all" in b]
        unfreeze = [b for b in skill_blocks() if self.FILE in b and "--unset-all" in b and "--replace-all" not in b]
        self.assertEqual((len(freeze), len(unfreeze)), (1, 1), skill_blocks())
        return freeze[0], unfreeze[0]

    def test_each_clone_gets_back_its_own_push_urls(self):                     # R7-06 (scope F1)
        freeze, unfreeze = self.recipes()
        d = fresh("freeze-two")
        B = d.replace(os.sep, "/")
        up = os.path.join(d, "up.git")
        subprocess.run(["git", "init", "-q", "--bare", up], check=True, env=ENV)
        clones = {}
        for name, pushurls in (("live", [os.path.join(d, "mirror.git"), up]), ("second", [])):
            c = clones[name] = os.path.join(d, name)
            subprocess.run(["git", "init", "-q", "-b", "main", c], check=True, env=ENV)
            git(c, "remote", "add", "origin", up)
            for p in pushurls:
                git(c, "config", "--add", "remote.origin.pushurl", p)
        git(clones["live"], "remote", "add", "fork", up)
        before = {n: git(c, "config", "--get-regexp", r"^remote\..*\.pushurl$", check=False) for n, c in clones.items()}
        for n, c in clones.items():
            res = sh(freeze.replace("<B>", B).replace("<clone>", n).replace("<date>", "2026-11-27"), cwd=c)
            self.assertEqual(res.stdout.strip().splitlines()[-1], "every push URL is frozen", res.stdout + res.stderr)
        for n, c in clones.items():                                             # each re-cloned in Step 6.4
            git(c, "config", "--replace-all", "remote.origin.pushurl", MARK)
        for n, c in clones.items():
            res = sh(unfreeze.replace("<B>", B).replace("<clone>", n), cwd=c)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(git(c, "config", "--get-regexp", r"^remote\..*\.pushurl$", check=False), before[n], n)

    def test_push_targets_named_by_url_frozen_then_restored(self):            # R8-05 (5), freeze_bypass.sh
        freeze, unfreeze = (b.replace("<clone>", "live") for b in self.recipes())
        d = fresh("freeze-targets")
        B, up = d.replace(os.sep, "/"), os.path.join(d, "up.git")
        subprocess.run(["git", "init", "-q", "--bare", up], check=True, env=ENV)
        live = os.path.join(d, "live")
        subprocess.run(["git", "init", "-q", "-b", "main", live], check=True, env=ENV)
        git(live, "remote", "add", "origin", up)
        git(live, "commit", "-q", "--allow-empty", "-m", "a")
        git(live, "push", "-q", "-u", "origin", "main")
        git(live, "branch", "side")
        git(live, "branch", "local", "--track", "main")                         # branch.local.remote = . (local)
        url = up.replace(os.sep, "/")
        git(live, "config", "branch.main.pushRemote", url)                      # a URL where a remote name goes
        git(live, "config", "remote.pushDefault", url)
        git(live, "config", "branch.side.remote", url)
        git(live, "config", "branch.side.merge", "refs/heads/side")
        keys = r"^(remote\.pushdefault|branch\..*\.(pushremote|remote|merge))$"
        before = git(live, "config", "--get-regexp", keys)
        res = sh(freeze.replace("<B>", B).replace("<date>", "2026-11-28"), cwd=live)
        self.assertEqual(res.stdout.strip().splitlines()[-1], "every push URL is frozen", res.stdout + res.stderr)
        self.assertEqual(git(live, "config", "branch.main.remote"), "origin")    # a remote name: left alone
        self.assertEqual(git(live, "config", "branch.local.remote"), ".")
        tip = git(up, "rev-parse", "refs/heads/main")
        for branch in ("main", "side"):
            git(live, "checkout", "-q", branch)
            git(live, "commit", "-q", "--allow-empty", "-m", "after the freeze")
            self.assertNotEqual(subprocess.run(["git", "-C", live, "push"], capture_output=True, env=ENV).returncode,
                                0, branch)
        self.assertEqual(git(up, "for-each-ref", "--format=%(refname) %(objectname)"), "refs/heads/main " + tip)
        git(live, "config", "--replace-all", "remote.origin.pushurl", MARK)     # the new clone, item 8
        res = sh(unfreeze.replace("<B>", B), cwd=live)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(sorted(git(live, "config", "--get-regexp", keys).splitlines()), sorted(before.splitlines()))
        self.assertEqual(git(live, "config", "--get-all", "remote.origin.pushurl", check=False), "")

    def test_push_default_url_in_global_config_still_reported(self):          # R9-05, F06
        freeze = self.recipes()[0].replace("<clone>", "live")
        d = fresh("freeze-global")
        B, up = d.replace(os.sep, "/"), os.path.join(d, "up.git")
        glob = os.path.join(d, "global.gitconfig")
        url = up.replace(os.sep, "/")
        write(glob, "[remote]\n\tpushDefault = %s\n" % url)                     # outside the repo-level unset's reach
        env = dict(ENV, GIT_CONFIG_GLOBAL=glob)
        subprocess.run(["git", "init", "-q", "--bare", up], check=True, env=env)
        live = os.path.join(d, "live")
        subprocess.run(["git", "init", "-q", "-b", "main", live], check=True, env=env)
        subprocess.run(["git", "-C", live, "remote", "add", "origin", up], check=True, env=env)
        res = subprocess.run([SH, script_file(freeze.replace("<B>", B).replace("<date>", "2026-11-28"))], cwd=live,
                             capture_output=True, encoding="utf-8", errors="replace", env=env)
        out = res.stdout.strip().splitlines()
        self.assertNotEqual(out[-1:], ["every push URL is frozen"], res.stdout + res.stderr)
        self.assertIn("remote.pushdefault %s (push target, not a remote)" % url, out)
        self.assertEqual(subprocess.run(["git", "-C", live, "config", "--global", "remote.pushDefault"],
                                        capture_output=True, encoding="utf-8", env=env).stdout.strip(), url)

    def test_item_8_leaves_exactly_the_recorded_branch_remote(self):          # R9-06 (correctness C2)
        freeze, unfreeze = (b.replace("<clone>", "live") for b in self.recipes())
        d = fresh("freeze-branch-remote")
        B, up = d.replace(os.sep, "/"), os.path.join(d, "up.git")
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", up], check=True, env=ENV)
        seed = os.path.join(d, "seed")
        subprocess.run(["git", "init", "-q", "-b", "main", seed], check=True, env=ENV)
        git(seed, "commit", "-q", "--allow-empty", "-m", "a")
        git(seed, "push", "-q", up, "main")
        live = os.path.join(d, "live")
        subprocess.run(["git", "clone", "-q", up, live], check=True, env=ENV)
        url = up.replace(os.sep, "/")
        git(live, "config", "branch.main.remote", url)                          # the default branch's remote by URL
        res = sh(freeze.replace("<B>", B).replace("<date>", "2026-11-28"), cwd=live)
        self.assertEqual(res.stdout.strip().splitlines()[-1], "every push URL is frozen", res.stdout + res.stderr)
        new = os.path.join(d, "new")                                            # 6.4: git clone sets it to origin
        subprocess.run(["git", "clone", "-q", "--config", "remote.origin.pushurl=" + MARK, up, new], check=True,
                       env=ENV)
        self.assertEqual(git(new, "config", "--get-all", "branch.main.remote"), "origin")
        res = sh(unfreeze.replace("<B>", B), cwd=new)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(git(new, "config", "--get-all", "branch.main.remote").splitlines(), [url])
        self.assertEqual(git(new, "config", "--get-all", "remote.origin.pushurl", check=False), "")

    def test_freeze_then_unfreeze_on_three_remote_shapes(self):
        freeze, unfreeze = self.recipes()
        freeze, unfreeze = [freeze.replace("<clone>", "live")], [unfreeze.replace("<clone>", "live")]
        d = fresh("freeze")
        B = d.replace(os.sep, "/")
        ups = {}
        for n in ("up", "a2", "b2", "c2"):
            ups[n] = os.path.join(d, n + ".git")
            subprocess.run(["git", "init", "-q", "--bare", ups[n]], check=True, env=ENV)
        live = os.path.join(d, "live")
        subprocess.run(["git", "init", "-q", "-b", "main", live], check=True, env=ENV)
        git(live, "commit", "-q", "--allow-empty", "-m", "init")
        git(live, "remote", "add", "a", ups["up"])                               # plain
        git(live, "remote", "add", "b", ups["up"])                               # one custom pushurl
        git(live, "config", "remote.b.pushurl", ups["a2"])
        git(live, "remote", "add", "c", ups["up"])                               # two pushurls
        git(live, "config", "--add", "remote.c.pushurl", ups["b2"])
        git(live, "config", "--add", "remote.c.pushurl", ups["c2"])
        before = git(live, "config", "--get-regexp", r"^remote\..*\.pushurl$")
        check = [l.strip() for l in freeze[0].splitlines() if "grep -v DISABLED" in l]
        self.assertEqual(len(check), 1, freeze[0])
        res = sh(check[0], cwd=live)                                            # before the freeze: all live
        self.assertNotIn("every push URL is frozen", res.stdout)
        self.assertEqual(len([l for l in res.stdout.splitlines() if l.endswith("(push)")]), 4, res.stdout)
        res = sh(freeze[0].replace("<B>", B).replace("<date>", "2026-11-27"), cwd=live)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(res.stdout.strip().splitlines()[-1], "every push URL is frozen", res.stdout)
        pushes = [l for l in git(live, "remote", "-v").splitlines() if l.endswith("(push)")]
        self.assertEqual(len(pushes), 3, pushes)
        self.assertTrue(all("DISABLED-history-purge-2026-11-27" in l for l in pushes), pushes)
        for r in ("a", "b", "c"):
            self.assertNotEqual(subprocess.run(["git", "-C", live, "push", "-q", r, "main"], capture_output=True,
                                               env=ENV).returncode, 0, r)
        for n in ups:
            self.assertEqual(git(ups[n], "for-each-ref"), "", n)                 # nothing landed anywhere
        res = sh(unfreeze[0].replace("<B>", B), cwd=live)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(git(live, "config", "--get-regexp", r"^remote\..*\.pushurl$"), before)
        for r in ("a", "b", "c"):
            self.assertEqual(subprocess.run(["git", "-C", live, "push", "-q", r, "main"], capture_output=True,
                                            env=ENV).returncode, 0, r)
        landed = {n for n in ups if git(ups[n], "for-each-ref")}
        self.assertEqual(landed, {"up", "a2", "b2", "c2"})


def freeze_recipes():
    """(Step 0 freeze block, Step 6 item 8 unfreeze block) from SKILL.md, for the clone named live."""
    f = "pushurls-before-<clone>.txt"
    freeze = [b for b in skill_blocks() if f in b and "--replace-all" in b]
    unfreeze = [b for b in skill_blocks() if f in b and "--unset-all" in b and "--replace-all" not in b]
    assert (len(freeze), len(unfreeze)) == (1, 1), skill_blocks()
    return freeze[0].replace("<clone>", "live"), unfreeze[0].replace("<clone>", "live")


def push_view(repo):
    """Every push-related local config value, and where a plain `git push --dry-run` goes from main and kept."""
    keys = r"^(remote\.pushdefault|branch\..*\.(pushremote|remote|merge)|remote\..*\.(url|pushurl))$"
    view = {"config": sorted(git(repo, "config", "--local", "--get-regexp", keys, check=False).splitlines())}
    cur = git(repo, "symbolic-ref", "-q", "--short", "HEAD", check=False)
    for b in ("main", "kept"):
        git(repo, "checkout", "-q", b)
        r = subprocess.run(["git", "-C", repo, "-c", "protocol.file.allow=always", "push", "--dry-run", "--porcelain"],
                           capture_output=True, encoding="utf-8", errors="replace", env=ENV)
        view[b] = [l for l in (r.stdout + r.stderr).splitlines() if l.startswith("To ")]
    git(repo, "checkout", "-q", cur)
    return view


class Round10FixTest(unittest.TestCase):
    """Round-10 findings (v2.4.4): each clone has its own inv-<n>.json; a reused archive stops at the first 6.3
    line and every move is guarded; push targets named by remote and multi-url remotes are carried; alternates are
    refused; default-path hooks are copied; the Step 0 record block survives a re-run."""

    def test_r10_01_each_clone_its_own_inv_json_undo_b_restores_and_an_existing_out_refused(self):
        d = fresh("r10-01-two-clones")
        B = os.path.join(d, "B")
        os.makedirs(B)
        live, roots = undo_fixture(os.path.join(d, "one"))
        second = S.live(os.path.join(d, "two", "second"))
        runs = {}
        for n, repo in ((1, live), (2, second)):                                # both inventoried first (one yes)
            runs[n] = run("inventory", repo, S.old, "--out", os.path.join(B, "inv-%d.json" % n), "--archive",
                          os.path.join(B, "rehome-%d" % n), "--clone-url", S.purged)
            self.assertEqual(runs[n].returncode, 0, runs[n].stdout)
        again = run("inventory", second, S.old, "--out", os.path.join(B, "inv-1.json"), "--archive",
                    os.path.join(B, "rehome-3"), "--clone-url", S.purged)
        self.assertEqual(again.returncode, 2, again.stdout)
        self.assertTrue(again.stdout.startswith("REFUSED: the --out file exists"), again.stdout)
        self.assertIn("pick the next <n>", again.stdout)
        self.assertNotIn(BEGIN, again.stdout)
        with open(os.path.join(B, "inv-1.json"), encoding="utf-8") as fh:        # clone 1's file untouched
            self.assertEqual(norm(json.load(fh)["repo"]), norm(live))
        before, state = snapshot(roots), git_state(live)
        cmds = [l for l in block(runs[1].stdout, BEGIN, UNDO_A) if not l.startswith("#")]
        clone_at = [i for i, l in enumerate(cmds) if l.startswith(NC + "git clone")][0]
        follow(cmds[:clone_at + 1])                                             # clone 1 stops after its clone line
        follow(block(runs[1].stdout, UNDO_B, END))
        self.assertEqual(snapshot_diff(before, snapshot(roots)), [])
        self.assertEqual(git_state(live), state)
        bad = os.path.join(d, "bad.json")                                       # a refused run writes nothing
        git(second, "worktree", "add", "-q", "--orphan", "-b", "unborn-x", os.path.join(d, "two", "unborn"))
        r = run("inventory", second, S.old, "--out", bad)
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertIn("unborn", r.stdout)
        self.assertFalse(os.path.lexists(bad))

    def test_r10_05_reused_archive_stops_at_the_first_line_every_move_guarded_undo_a_of_the_first_clone(self):
        d = fresh("r10-05-same-archive")
        live, roots = undo_fixture(os.path.join(d, "one"))
        second = S.live(os.path.join(d, "two", "second"))
        A = os.path.join(d, "B", "rehome-1")
        os.makedirs(os.path.dirname(A))
        runs = {n: run("inventory", repo, S.old, "--out", os.path.join(d, "B", "inv-%d.json" % n), "--archive", A,
                       "--clone-url", S.purged) for n, repo in ((1, live), (2, second))}
        for n in runs:
            self.assertEqual(runs[n].returncode, 0, runs[n].stdout)
        before, state = snapshot(roots), git_state(live)
        sec_before, sec_state = snapshot([second]), (refs(second), wt_list(second))
        lines1 = block(runs[1].stdout, BEGIN, UNDO_A)
        follow(lines1[:lines1.index("# 6.4 clone the purged remote, freeze its pushes, bring the kept work across")])
        lines2 = [l for l in block(runs[2].stdout, BEGIN, UNDO_A) if not l.startswith("#")]
        res = sh(lines2[0])                                                     # check-unchanged --archive
        self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
        self.assertIn("REFUSED: the archive dir exists", res.stdout)
        everything = snapshot([d])
        moves = lines2[1:[i for i, l in enumerate(lines2) if l.startswith(NC + "git clone")][0]]
        self.assertTrue(moves[0].startswith("mkdir -p ") and " && mkdir " in moves[0], moves[0])
        self.assertTrue(any(" mv " in l or l.startswith("mv ") for l in moves), moves)
        for line in moves:                                                      # past the check: each line alone
            if line.startswith("mkdir") or " mv " in line or line.startswith("mv "):
                res = sh(line)
                self.assertNotEqual(res.returncode, 0, line)
        self.assertEqual(snapshot_diff(everything, snapshot([d])), [])          # nothing nested, nothing moved
        wrong = follow_until_refused(block(runs[2].stdout, UNDO_A, UNDO_B))      # second's Undo A: not its archive
        self.assertIsNotNone(wrong)
        self.assertEqual(wrong.stderr.strip(), MSG_OWNER)
        self.assertEqual(snapshot_diff(everything, snapshot([d])), [])
        follow(block(runs[1].stdout, UNDO_A, UNDO_B))                            # the first clone's Undo A
        self.assertEqual(snapshot_diff(before, snapshot(roots)), [])
        self.assertEqual(git_state(live), state)
        self.assertEqual(snapshot_diff(sec_before, snapshot([second])), [])
        self.assertEqual((refs(second), wt_list(second)), sec_state)

    def push_fixture(self, name):
        d = fresh(name)
        live = S.live(os.path.join(d, "live"))
        git(live, "remote", "set-url", "origin", S.purged)
        forks = []
        for n in ("fork", "upA", "upB"):
            forks.append(os.path.join(d, n + ".git"))
            subprocess.run(["git", "clone", "-q", "--bare", S.purged, forks[-1]], check=True, env=ENV)
        git(live, "remote", "add", "fork", forks[0])
        git(live, "update-ref", "refs/heads/kept", commit_on(live, S.new_main, "kept work"))
        git(live, "config", "branch.kept.remote", "origin")
        git(live, "config", "branch.kept.merge", "refs/heads/kept")
        return d, live, forks

    def step6_with_freeze(self, d, live):
        """SKILL.md Step 0 freeze, inventory's printed Step 6 lines, then item 8, each as written."""
        freeze, unfreeze = freeze_recipes()
        B = os.path.join(d, "B").replace(os.sep, "/")
        res = sh(freeze.replace("<B>", B).replace("<date>", "2026-11-28"), cwd=live)
        self.assertEqual(res.stdout.strip().splitlines()[-1], "every push URL is frozen", res.stdout + res.stderr)
        r = run("inventory", live, S.old, "--out", os.path.join(d, "B", "inv-1.json"), "--archive",
                os.path.join(d, "B", "rehome-1"), "--clone-url", S.purged)
        self.assertEqual(r.returncode, 0, r.stdout)
        cmds = block(r.stdout, BEGIN, UNDO_A)
        follow(cmds)
        res = sh(unfreeze.replace("<B>", B), cwd=live)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        return cmds

    def test_r10_02_push_targets_named_by_remote_carried(self):
        d, live, forks = self.push_fixture("r10-02-push-names")
        git(live, "config", "remote.pushDefault", "fork")
        git(live, "config", "branch.kept.pushRemote", "fork")
        before = push_view(live)
        fork = os.path.basename(forks[0])
        self.assertTrue(before["main"] and before["kept"], before)
        self.assertTrue(all(fork in l for b in ("main", "kept") for l in before[b]), before)
        cmds = self.step6_with_freeze(d, live)
        g = G(live)
        self.assertIn(g + "config --replace-all remote.pushdefault fork", cmds)     # v2.4.5: as git lists the key
        self.assertIn(g + "config --replace-all branch.kept.pushremote fork", cmds)
        self.assertEqual(push_view(live), before)

    def test_r10_02_push_target_naming_no_remote_refused_then_printed_fix(self):
        d, live, _forks = self.push_fixture("r10-02-push-gone")
        git(live, "config", "branch.kept.pushRemote", "gone")
        r, inv = inventory(live, os.path.join(d, "inv.json"), None, "--archive", os.path.join(d, "a"),
                           "--clone-url", S.purged)
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertNotIn(BEGIN, r.stdout)
        fix = printed_fix(r.stdout, live, "push target branch.kept.pushremote")
        self.assertEqual(run_fix(fix[0], live, key="branch.kept.pushremote").returncode, 0)
        r, inv = inventory(live, os.path.join(d, "inv.json"), None, "--archive", os.path.join(d, "a"),
                           "--clone-url", S.purged)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn(G(live) + "config --replace-all branch.kept.pushremote origin",
                      r.stdout.splitlines())
        glob = os.path.join(d, "global.gitconfig")                              # global scope: the new clone reads
        write(glob, "[remote]\n\tpushDefault = nowhere\n")                      # it there too; neither refused nor set
        r = subprocess.run([sys.executable, "-I", SCRIPT, "inventory", live, S.old, "--out", os.path.join(d, "g.json"),
                            "--archive", os.path.join(d, "g"), "--clone-url", S.purged], capture_output=True,
                           encoding="utf-8", env=dict(ENV, GIT_CONFIG_GLOBAL=glob))
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertNotIn("pushDefault", r.stdout)

    def test_r10_07_remote_with_several_url_entries_carried_in_order(self):
        d, live, forks = self.push_fixture("r10-07-multi-url")
        git(live, "remote", "add", "upstream", forks[1])
        git(live, "remote", "set-url", "--add", "upstream", forks[2])
        want = (git(live, "config", "--get-all", "remote.upstream.url"),
                git(live, "remote", "get-url", "--push", "--all", "upstream"))
        self.assertEqual(len(want[0].splitlines()), 2, want)
        cmds = self.step6_with_freeze(d, live)
        g = G(live)
        i = cmds.index(g + "remote add -- upstream %s" % shlex.quote(forks[1]))
        self.assertEqual(cmds[i + 1], g + "remote set-url --add -- upstream %s" % shlex.quote(forks[2]))
        self.assertEqual((git(live, "config", "--get-all", "remote.upstream.url"),
                          git(live, "remote", "get-url", "--push", "--all", "upstream")), want)

    def test_r10_03_alternates_refused_then_printed_fix_both_clones_survive_step_6(self):
        d = fresh("r10-03-alternates")
        live = S.live(os.path.join(d, "live"))
        second = os.path.join(d, "second")
        subprocess.run(["git", "clone", "-q", "--no-local", "--reference", live, S.src, second], check=True, env=ENV)
        git(second, "remote", "set-url", "origin", S.purged)                    # as Steps 0-5 leave it (R12-08)
        alt = os.path.join(second, ".git", "objects", "info", "alternates")
        self.assertTrue(os.path.isfile(alt))
        for n, repo in ((1, live), (2, second)):                                # SKILL.md item 2: every clone first
            r = run("inventory", repo, S.old, "--out", os.path.join(d, "check-%d.json" % n))
            self.assertEqual(r.returncode, 2 if repo == second else 0, r.stdout)
        fix = printed_fix(r.stdout, second, "objects/info/alternates")
        self.assertEqual(fix[:2], [NC + "git repack -a -d", "mv .git/objects/info/alternates <B>/alternates-<n>"])
        for cmd in fix:
            res = run_fix(cmd, second, B=shlex.quote(d.replace(os.sep, "/")), n="2")
            self.assertEqual(res.returncode, 0, (cmd, res.stdout, res.stderr))
        self.assertFalse(os.path.exists(alt))
        self.assertTrue(os.path.isfile(os.path.join(d, "alternates-2")))
        for n, repo in ((1, live), (2, second)):                                # lender first: the harder order
            r = run("inventory", repo, S.old, "--out", os.path.join(d, "inv-%d.json" % n), "--archive",
                    os.path.join(d, "rehome-%d" % n), "--clone-url", S.purged)
            self.assertEqual(r.returncode, 0, r.stdout)
            follow(block(r.stdout, BEGIN, UNDO_A))
        for repo in (live, second, os.path.join(d, "rehome-1", "repo"), os.path.join(d, "rehome-2", "repo")):
            res = subprocess.run(["git", "-C", repo, "fsck", "--full"], capture_output=True, encoding="utf-8",
                                 errors="replace", env=ENV)
            self.assertEqual(res.returncode, 0, (repo, res.stdout, res.stderr))
            self.assertTrue(git(repo, "rev-parse", "HEAD"))

    def test_r10_04_default_path_hooks_copied_byte_for_byte_and_run(self):
        d = fresh("r10-04-hooks")
        live = S.live(os.path.join(d, "live"))
        hooks = os.path.join(live, ".git", "hooks")
        body = {"pre-push": b"#!/bin/sh\necho r10-04-pre-push-ran >&2\nexit 0\n", "pre-commit": b"#!/bin/sh\nexit 0\n"}
        for name, data in body.items():
            write(os.path.join(hooks, name), data)
            os.chmod(os.path.join(hooks, name), 0o755)
        write(os.path.join(hooks, "archive", "pre-push.v1"), "#!/bin/sh\n")    # a sub-folder: git never runs it
        write(os.path.join(hooks, "pre-rebase.sample"), "#!/bin/sh\n# a sample\n")
        arch, r, inv, cmds, undo = step6(live, d)
        self.assertEqual(inv["hooks"], ["pre-commit", "pre-push"])
        self.assertIn("hooks in .git/hooks (6.4 copies them into the new clone; git clone brings none): pre-commit, "
                      "pre-push", r.stdout.splitlines())
        new = os.path.join(live, ".git", "hooks")
        self.assertEqual(cmds[-4:-1], ["mkdir -p %s" % shlex.quote(new)] + [      # then only the config check
            "cp -p %s %s" % (shlex.quote(os.path.join(arch, "repo", ".git", "hooks", h)),
                             shlex.quote(os.path.join(new, h))) for h in ("pre-commit", "pre-push")])
        for name, data in body.items():
            self.assertEqual(read(os.path.join(new, name)), data)
            self.assertEqual(read(os.path.join(arch, "repo", ".git", "hooks", name)), data)
        self.assertFalse(os.path.exists(os.path.join(new, "archive")))
        bare = os.path.join(d, "hook-check.git")                                # SKILL.md item 6's check
        subprocess.run(["git", "init", "-q", "--bare", bare], check=True, env=ENV)
        res = subprocess.run(["git", "-C", live, "push", "--dry-run", bare, "HEAD:refs/heads/hook-check"],
                             capture_output=True, encoding="utf-8", errors="replace", env=ENV)
        self.assertIn("r10-04-pre-push-ran", res.stderr, res.stdout + res.stderr)
        pre, check = undo_b_check(undo)
        follow(pre)
        res = sh(check)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)            # the copies are not "work"

    def test_r10_06_step_0_record_block_run_twice_item_8_restores_the_originals(self):
        freeze, unfreeze = freeze_recipes()
        d = fresh("r10-06-rerun")
        B, up = d.replace(os.sep, "/"), os.path.join(d, "up.git")
        subprocess.run(["git", "init", "-q", "--bare", up], check=True, env=ENV)
        live = os.path.join(d, "live")
        subprocess.run(["git", "init", "-q", "-b", "main", live], check=True, env=ENV)
        git(live, "remote", "add", "origin", up)
        git(live, "config", "remote.origin.pushurl", "https://example.invalid/push-mirror-0155.git")
        git(live, "config", "branch.main.pushRemote", "https://example.invalid/direct-0156.git")
        keys = r"^(remote\..*\.pushurl|branch\..*\.pushremote)$"
        before = sorted(git(live, "config", "--get-regexp", keys).splitlines())
        for _ in range(2):
            res = sh(freeze.replace("<B>", B).replace("<date>", "2026-11-28"), cwd=live)
            self.assertEqual(res.stdout.strip().splitlines()[-1], "every push URL is frozen", res.stdout + res.stderr)
        self.assertNotIn("DISABLED", read(os.path.join(d, "pushurls-before-live.txt")).decode())
        git(live, "config", "--replace-all", "remote.origin.pushurl", MARK)     # the new clone, item 8
        res = sh(unfreeze.replace("<B>", B), cwd=live)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(sorted(git(live, "config", "--get-regexp", keys).splitlines()), before)
        d2 = fresh("r10-06-half-frozen")                                         # a value frozen before the record
        B2, live2 = d2.replace(os.sep, "/"), os.path.join(d2, "live")
        subprocess.run(["git", "init", "-q", "-b", "main", live2], check=True, env=ENV)
        git(live2, "remote", "add", "origin", up)
        git(live2, "config", "--add", "remote.origin.pushurl", "https://example.invalid/push-mirror-0157.git")
        git(live2, "remote", "add", "fork", up)
        git(live2, "config", "remote.fork.pushurl", "DISABLED-history-purge-2026-11-27")
        res = sh(freeze.replace("<B>", B2).replace("<date>", "2026-11-28"), cwd=live2)
        self.assertEqual(res.stdout.strip().splitlines()[-1], "every push URL is frozen", res.stdout + res.stderr)
        self.assertEqual(read(os.path.join(d2, "pushurls-before-live.txt")).decode().splitlines(),
                         ["remote.origin.pushurl https://example.invalid/push-mirror-0157.git"])
        self.assertEqual(sh(unfreeze.replace("<B>", B2), cwd=live2).returncode, 0)
        self.assertEqual(git(live2, "config", "--get-regexp", r"^remote\..*\.pushurl$"),
                         "remote.origin.pushurl https://example.invalid/push-mirror-0157.git")


def local_config(repo, scope="--local"):
    """{key: [values]} of a repository's own config (or a worktree's config.worktree), as git lists it."""
    keys = {}
    for e in git(repo, "config", scope, "--list", "-z", check=False).split("\0"):
        if e:
            k, _nl, v = e.partition("\n")
            keys.setdefault(k, []).append(v)
    return keys


CLONE_WRITES = ("core.repositoryformatversion", "core.bare")       # git clone writes them for the new repository


def item6_lines():
    """SKILL.md Step 6 item 6's commands, as written: (the init line, the traced dry-run push line, the --ignored
    restore check)."""
    with open(SKILL_MD, encoding="utf-8") as fh:
        md = fh.read()
    item6 = [p for p in md.split("\n") if p.startswith("6. Hooks, before anything else")]
    assert len(item6) == 1, item6
    init = re.findall(r"`(git init --bare <B>/hook-check-<n>\.git)`", item6[0])
    push = re.findall(r"`([^`]*git -C <repo> push --dry-run <B>/hook-check-<n>\.git HEAD:refs/heads/hook-check[^`]*)`",
                      item6[0])
    ignored = re.findall(r"`([^`]*check-new-clone <repo> <B>/inv-<n>\.json <digest> --ignored)`", item6[0])
    assert len(init) == 1 and len(push) == 1 and len(ignored) == 1, item6[0]
    return init[0], push[0], ignored[0]


def item6_hook_check(B, n, repo, env=None):
    """Item 6's hook proof as written (init, then the traced dry-run push): (its stdout lines, the log it writes)."""
    init, push, _ignored = item6_lines()
    fill = lambda line: line.replace("<B>", shlex.quote(B.replace(os.sep, "/"))).replace("<n>", str(n)).replace(
        "<repo>", shlex.quote(repo))
    assert sh(fill(init)).returncode == 0
    res = subprocess.run([SH, script_file(fill(push))], capture_output=True, encoding="utf-8", errors="replace",
                         env=env or no_bytecode_env())
    log = read(os.path.join(B, "hook-check-%d.log" % n)).decode("utf-8", "replace")
    return res.stdout.splitlines(), log


def no_bytecode_env():
    """The operator's shell: PYTHONDONTWRITEBYTECODE unset unless the printed line sets it."""
    env = dict(ENV)
    env.pop("PYTHONDONTWRITEBYTECODE", None)
    return env


class Round11FixTest(unittest.TestCase):
    """Round-11 findings (v2.4.5): origin is cloned from its first url and keeps every entry (R11-01); every local
    config key is carried, set again or refused, and the last 6.4 line checks the result (R11-02); item 6's hook
    check leaves no bytecode, and Undo B accepts one a `python -I` hook leaves (R11-03); item 5 names what the
    home-config layout ignores (R11-04)."""

    def live_on_purged(self, d):
        """A checkout whose origin is the purged remote (the Step 6 case), with a kept local branch."""
        live = S.live(os.path.join(d, "live"))
        git(live, "remote", "set-url", "origin", S.purged)
        git(live, "update-ref", "refs/heads/kept", commit_on(live, S.new_main, "kept work"))
        return live

    def step6_as_written(self, d, live, *extra, follow_lines=True):
        """SKILL.md Step 0 freeze, inventory (no --clone-url unless given in extra), every printed Step 6 line, then
        item 8. Returns (inventory run, the Step 6 lines)."""
        freeze, unfreeze = freeze_recipes()
        B = os.path.join(d, "B")
        res = sh(freeze.replace("<B>", B.replace(os.sep, "/")).replace("<date>", "2026-11-30"), cwd=live)
        self.assertEqual(res.stdout.strip().splitlines()[-1], "every push URL is frozen", res.stdout + res.stderr)
        r = run("inventory", live, S.old, "--out", os.path.join(B, "inv-1.json"), "--archive",
                os.path.join(B, "rehome-1"), *extra)
        self.assertEqual(r.returncode, 0, r.stdout)
        cmds = block(r.stdout, BEGIN, UNDO_A)
        if follow_lines:
            follow(cmds)
            res = sh(unfreeze.replace("<B>", B.replace(os.sep, "/")), cwd=live)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        return r, cmds

    # ---- R11-01: multi-url origin
    def test_r11_01_origin_with_two_url_entries_cloned_from_the_first_every_entry_back_in_order(self):
        for first, second in ((0, 1), (1, 0)):
            with self.subTest(order=(first, second)):
                d = fresh("r11-01-%d%d" % (first, second))
                mirrors = [S.purged, os.path.join(d, "mirror.git")]
                subprocess.run(["git", "clone", "-q", "--bare", S.purged, mirrors[1]], check=True, env=ENV)
                live = S.live(os.path.join(d, "live"))
                git(live, "remote", "set-url", "origin", mirrors[first])
                git(live, "remote", "set-url", "--add", "origin", mirrors[second])
                want = (git(live, "config", "--get-all", "remote.origin.url"),
                        git(live, "remote", "get-url", "--push", "--all", "origin"))
                self.assertEqual(want[0].splitlines(), [mirrors[first], mirrors[second]])
                r, cmds = self.step6_as_written(d, live)
                arch = os.path.join(d, "B", "rehome-1")
                self.assertIn(clone_line(shlex.quote(os.path.abspath(mirrors[first])), live, arch), cmds)
                g = G(live)
                i = cmds.index(g + "remote set-url -- origin %s" % shlex.quote(mirrors[first]))
                self.assertEqual(cmds[i + 1], g + "remote set-url --add -- origin %s" % shlex.quote(mirrors[second]))
                self.assertEqual((git(live, "config", "--get-all", "remote.origin.url"),
                                  git(live, "remote", "get-url", "--push", "--all", "origin")), want)

    # ---- R11-02: local config as a class
    def test_r11_02_every_local_config_key_carried_set_again_or_left_with_its_old_branch(self):
        d = fresh("r11-02-config")
        live = self.live_on_purged(d)
        ups = {}
        for n in ("upA", "upB", "fork", "direct"):
            ups[n] = os.path.join(d, n + ".git")
            subprocess.run(["git", "clone", "-q", "--bare", S.purged, ups[n]], check=True, env=ENV)
        git(live, "remote", "add", "upstream", ups["upA"])
        git(live, "remote", "set-url", "--add", "upstream", ups["upB"])
        git(live, "remote", "add", "fork", ups["fork"])
        git(live, "remote", "add", "nofetch", ups["upB"])
        git(live, "config", "--unset-all", "remote.nofetch.fetch")              # remote add writes one: 6.4 unsets it
        git(live, "config", "remote.origin.pushurl", ups["direct"])             # Step 0 records it, item 8 restores
        git(live, "config", "branch.main.pushRemote", ups["direct"].replace(os.sep, "/"))   # a URL: Step 0's
        git(live, "config", "remote.pushDefault", "fork")
        git(live, "config", "branch.kept.remote", "origin")
        git(live, "config", "branch.kept.merge", "refs/heads/kept")
        git(live, "config", "branch.kept.pushRemote", "upstream")
        git(live, "config", "branch.kept.rebase", "true")
        git(live, "config", "remote.origin.push", "refs/heads/main:refs/heads/release")
        git(live, "config", "remote.origin.prune", "true")
        git(live, "config", "remote.upstream.tagOpt", "--no-tags")
        git(live, "config", "--replace-all", "remote.fork.fetch", "+refs/heads/main:refs/remotes/fork/main")
        git(live, "config", "--add", "remote.fork.fetch", "+refs/heads/kept:refs/remotes/fork/kept")
        git(live, "config", "user.email", "12345+fixture@users.noreply.github.com")
        git(live, "config", "core.autocrlf", "input")
        git(live, "config", "--add", "ora.fixture", "second")                   # several values: order kept
        git(live, "config", "--add", "ora.fixture", "first")
        git(live, "config", "branch.gone.description", "a branch that no longer exists")   # inert: carried
        git(live, "branch", "old-x", S.c[2])                                    # an OLD branch: stays in the archive
        git(live, "config", "branch.old-x.rebase", "true")
        git(live, "config", "extensions.worktreeConfig", "true")
        wt = os.path.join(d, "wt")
        git(live, "worktree", "add", "-q", "-b", "wt-br", wt, S.new_main)
        git(wt, "config", "--worktree", "core.longpaths", "true")
        git(live, "config", "--worktree", "ora.mainonly", "x")
        before = {"local": local_config(live), "wt": local_config(wt, "--worktree"),
                  "main": local_config(live, "--worktree")}
        self.assertEqual(before["local"]["ora.fixture"], ["second", "first"])
        r, cmds = self.step6_as_written(d, live)
        self.assertIn("local config, stays in the archive with its OLD branch: branch.old-x.rebase",
                      r.stdout.splitlines())
        carried = [l for l in r.stdout.splitlines() if l.startswith("local config, set by 6.4 config lines: ")]
        self.assertEqual(len(carried), 1, r.stdout)
        for key in ("user.email", "core.autocrlf", "remote.origin.push", "remote.origin.prune",
                    "remote.upstream.tagopt", "remote.fork.fetch", "branch.kept.rebase", "branch.kept.pushremote",
                    "remote.pushdefault", "ora.fixture", "branch.gone.description", "extensions.worktreeconfig"):
            self.assertIn(key, carried[0].split(": ", 1)[1].split(", "), key)
        self.assertTrue(cmds[-1].startswith(PY + " check-new-clone ") and cmds[-1].endswith(" --config"), cmds[-1])
        after = {"local": local_config(live), "wt": local_config(wt, "--worktree"),
                 "main": local_config(live, "--worktree")}
        want = {k: v for k, v in before["local"].items() if k != "branch.old-x.rebase" and k not in CLONE_WRITES}
        self.assertEqual({k: v for k, v in after["local"].items() if k not in CLONE_WRITES}, want)
        self.assertEqual((after["wt"], after["main"]), (before["wt"], before["main"]))
        self.assertEqual(before["wt"], {"core.longpaths": ["true"]})
        self.assertNotIn("refs/heads/old-x", refs(live))
        self.assertEqual(git(os.path.join(d, "B", "rehome-1", "repo"), "config", "branch.old-x.rebase"), "true")

    def test_r11_02_the_last_6_4_line_fails_on_a_key_no_line_set_or_an_extra_one(self):
        d = fresh("r11-02-check")
        live = self.live_on_purged(d)
        git(live, "config", "user.email", "12345+fixture@users.noreply.github.com")
        r, cmds = self.step6_as_written(d, live, follow_lines=False)
        g = G(live)
        skipped = g + "config --replace-all user.email 12345+fixture@users.noreply.github.com"
        self.assertIn(skipped, cmds)
        check = cmds[-1]
        follow([l for l in cmds[:-1] if l != skipped])                          # as if classification missed it
        res = sh(check)
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("CHANGED", res.stdout)
        self.assertIn("user.email: 1 value(s) expected, 0 found", res.stdout)
        self.assertNotIn("12345+fixture", res.stdout)                           # key names and counts, never values
        follow([skipped])
        res = sh(check)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        git(live, "config", "--local", "ora.extra", "x")
        res = sh(check)
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertIn("ora.extra: 0 value(s) expected, 1 found", res.stdout)

    def test_r11_02_hooks_path_outside_the_checkout_refused_then_confirmed_and_item_6_runs_it(self):
        d = fresh("r11-02-hooks")
        live = self.live_on_purged(d)
        hooks = os.path.join(d, "shared-hooks")
        write(os.path.join(hooks, "pre-push"), "#!/bin/sh\necho r11-shared-pre-push-ran >&2\nexit 0\n")
        os.chmod(os.path.join(hooks, "pre-push"), 0o755)
        value = hooks.replace(os.sep, "/")
        git(live, "config", "core.hooksPath", value)
        r = run("inventory", live, S.old, "--out", os.path.join(d, "check-1.json"))
        self.assertEqual(r.returncode, 2, r.stdout)
        fix = printed_fix(r.stdout, live, "local config core.hookspath")
        self.assertEqual(shlex.split(fix[0]), ["--hooks-path", value])
        self.assertIn("item 6 must show its pre-push hook running", r.stdout)
        r, cmds = self.step6_as_written(d, live, *shlex.split(fix[0]))
        g = G(live)
        self.assertEqual(cmds[-2:], [g + "config --replace-all core.hookspath %s" % shlex.quote(value), cmds[-1]])
        self.assertEqual(git(live, "config", "--get-all", "core.hooksPath"), value)
        printed, log = item6_hook_check(os.path.join(d, "B"), 1, live)
        self.assertEqual(printed[0], "push exit 0", printed)
        self.assertGreaterEqual(int(printed[1]), 1, log)                       # git's trace: the hook ran
        self.assertIn("r11-shared-pre-push-ran", log)
        r = run("inventory", live, S.old, "--out", os.path.join(d, "x.json"), "--hooks-path", value + "-other")
        self.assertEqual(r.returncode, 2, r.stdout)                             # confirms only the exact value

    def test_r11_02_include_path_core_worktree_inside_path_and_valueless_refused_then_printed_fixes(self):
        d = fresh("r11-02-refused")
        live = self.live_on_purged(d)
        inc = os.path.join(d, "included.gitconfig")
        write(inc, "[user]\n\temail = 777+included@users.noreply.github.com\n")
        git(live, "config", "include.path", inc.replace(os.sep, "/"))
        git(live, "config", "core.excludesFile",
            os.path.join(live, ".git", "info", "more-excludes").replace(os.sep, "/"))
        git(live, "config", "core.worktree", live.replace(os.sep, "/"))
        with open(os.path.join(live, ".git", "config"), "a", encoding="utf-8") as fh:
            fh.write("[ora]\n\tflag\n")                                         # a key without '=' (reads as true)
        r = run("inventory", live, S.old, "--out", os.path.join(d, "check-1.json"), "--archive",
                os.path.join(d, "a"))
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertNotIn(BEGIN, r.stdout)
        self.assertFalse(os.path.exists(os.path.join(d, "check-1.json")))
        fixes = {k: printed_fix(r.stdout, live, "local config %s " % k)
                 for k in ("include.path", "core.excludesfile", "core.worktree", "ora.flag")}
        self.assertEqual(run_fix(fixes["include.path"][0], live, name="user.email",
                                 value="777+included@users.noreply.github.com").returncode, 0)
        for key, k in (("include.path", 1), ("core.excludesfile", 1), ("core.worktree", 0), ("ora.flag", 0)):
            res = run_fix(fixes[key][k], live, key=key)
            self.assertEqual(res.returncode, 0, (key, fixes[key], res.stderr))
        r, cmds = self.step6_as_written(d, live)
        self.assertEqual(git(live, "config", "--get-all", "user.email"), "777+included@users.noreply.github.com")
        self.assertEqual(git(live, "config", "--get-all", "ora.flag"), "true")
        self.assertEqual(git(live, "config", "--get-all", "include.path", check=False), "")

    # ---- R11-03: item 6's hook check, then Undo B
    def test_r11_03_item_6_hook_check_as_printed_then_undo_b_restores(self):
        for isolated in (False, True):
            with self.subTest(python_I=isolated):
                d = fresh("r11-03-%s" % ("I" if isolated else "plain"))
                live = S.live(os.path.join(d, "live"))
                write(os.path.join(live, ".gitignore"), "*.log\n**/__pycache__/\n*.pyc\n")
                write(os.path.join(live, "hooks", "gate.py"),
                      "import os, sys\nsys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "
                      "'lib'))\nfrom gate_lib import describe  # noqa: E402\nprint('r11-03 gate ran: ' + describe())\n")
                write(os.path.join(live, "hooks", "lib", "gate_lib.py"), "def describe():\n    return 'terms loaded'\n")
                git(live, "add", "-A")
                git(live, "commit", "-q", "-m", "a hook written in Python")
                py = sys.executable.replace(os.sep, "/")
                write(os.path.join(live, ".git", "hooks", "pre-push"), '#!/bin/sh\nROOT="$(git rev-parse '
                      '--show-toplevel)"\n"%s" %s"$ROOT/hooks/gate.py" >&2\n' % (py, "-I " if isolated else ""))
                os.chmod(os.path.join(live, ".git", "hooks", "pre-push"), 0o755)
                pre = os.path.join(d, "pre.git")
                subprocess.run(["git", "init", "-q", "--bare", pre], check=True, env=ENV)
                subprocess.run(["git", "-C", live, "push", "-q", "--dry-run", pre, "HEAD:refs/heads/x"], check=True,
                               env=no_bytecode_env(), capture_output=True)       # an earlier push: the archive has it
                self.assertTrue(os.listdir(os.path.join(live, "hooks", "lib", "__pycache__")))
                before, state = snapshot([live]), (refs(live), wt_list(live), local_config(live))
                arch, _r, _inv, cmds, undo = step6(live, d)
                self.assertFalse(os.path.exists(os.path.join(live, "hooks", "lib", "__pycache__")))
                printed, log = item6_hook_check(d, 1, live)
                self.assertEqual(printed, ["push exit 0", "1"], log)
                self.assertIn("r11-03 gate ran: terms loaded", log)
                cache = os.path.join(live, "hooks", "lib", "__pycache__")
                self.assertEqual(os.path.isdir(cache), isolated)                # python -I ignores the variable
                follow(undo["B"])
                self.assertEqual(snapshot_diff(before, snapshot([live])), [])
                self.assertEqual((refs(live), wt_list(live), local_config(live)), state)

    # ---- R11-04: item 5's home-config list
    def test_r11_04_item_5_names_what_inventory_lists_as_ignored_in_a_home_config_layout(self):
        with open(SKILL_MD, encoding="utf-8") as fh:
            item5 = [p for p in fh.read().split("\n") if p.startswith("5. Ignored files")]
        self.assertEqual(len(item5), 1)
        home = item5[0][item5[0].index("In `~/.claude`"):item5[0].index("check `inventory`'s")]
        self.assertNotIn(".claude/settings.local.json", home)
        named = [n for n in re.findall(r"`([^`]+)`", home)
                 if ("/" in n or "." in n) and not n.startswith("~")]           # path names, not `inventory`
        for required in ("settings.local.json", "session-context.md", "hooks/state/", "hooks/overrides/",
                         "hooks/sessions/", "hooks/active-work/", "hooks/_state/", "maintenance/_state/",
                         "ora-ops-panel/", "hooks/confidential-terms.json", "projects/",
                         "statusline-command.py", "data/loan-terms.json",                 # R12-09
                         "skills/county-parcel-screen/"):                                # folder: see SKILL item 5
            self.assertIn(required, named)
        with open(SKILL_MD, encoding="utf-8") as fh:                                    # tools/test_package_private_deps
            self.assertNotIn("rct-table.local.json", fh.read())
        d = fresh("r11-04-home")
        live = S.live(os.path.join(d, "live"))
        write(os.path.join(live, ".git", "info", "exclude"), "\n".join([           # as the live layout ignores them
            "/settings.local.json", "session-context.md", ".credentials.json", ".claude.json", ".secrets/",
            "hooks/confidential-terms.json", "history.jsonl", "plugins/", "projects/", "hooks/state/",
            "hooks/overrides/", "hooks/sessions/", "hooks/active-work/", "hooks/_state/*.jsonl",
            "maintenance/_state/*.json", "ora-ops-panel/", "/statusline-command.py", "data/",
            "skills/county-parcel-screen/rct-table.local.json"]) + "\n")
        for rel in ("settings.local.json", "session-context.md", ".credentials.json", ".claude.json", ".secrets/k",
                    "hooks/confidential-terms.json", "history.jsonl", "plugins/p.json", "projects/t.jsonl",
                    "hooks/state/s.json", "hooks/overrides/o", "hooks/sessions/s", "hooks/active-work/a.json",
                    "hooks/_state/guard-telemetry.jsonl", "maintenance/_state/fleet.json", "ora-ops-panel/mod.js",
                    "statusline-command.py", "data/loan-terms.json",
                    "skills/county-parcel-screen/rct-table.local.json"):
            write(os.path.join(live, rel), "fixture\n")
        r, inv = inventory(live, os.path.join(d, "inv.json"))
        self.assertEqual(r.returncode, 0, r.stdout)
        listed = [w for w in inv["worktrees"] if w["main"]][0]["ignored"]
        for name in named:
            hits = [x for x in listed if x == name or (name.endswith("/") and x.startswith(name))
                    or (x.endswith("/") and name.startswith(x))]                # a file inside an ignored folder
            self.assertTrue(hits, (name, listed))


def purged_with_submodule(d):
    """A private copy of the purged remote whose main gained a commit adding S.lib as submodule libsub."""
    up = os.path.join(d, "purged.git")
    subprocess.run(["git", "clone", "-q", "--mirror", S.purged, up], check=True, env=ENV)
    seed = os.path.join(d, "seed")
    subprocess.run(["git", "clone", "-q", up, seed], check=True, env=ENV)
    git(seed, "submodule", "add", "-q", S.lib, "libsub")
    git(seed, "commit", "-q", "-m", "add libsub")
    git(seed, "push", "-q", "origin", "main")
    return up


def raw_git(repo, *args):
    """git with the repository's own config only (no -c overrides): a checkout as the checkout's config makes it."""
    return subprocess.run(["git", "-C", repo] + list(args), capture_output=True, check=True, env=ENV)


class Round12FixTest(unittest.TestCase):
    """Round-12 findings (v2.4.6): 6.4 fetches before any carried key is set, sets only checkout-shaping keys before a
    checkout and every other key after (R12-01, R12-05, R12-06); Undo B accepts a failed checkout's files (R12-01);
    a config value with a control character is refused (R12-02); item 6 restores ignored files its hook rewrote
    (R12-03) and proves the hook ran by git's trace (R12-04); info/attributes is copied (R12-07); a --clone-url
    serving other refs than origin is refused (R12-08); item 5 names three more home-config files (R12-09); test gaps
    TV-1..TV-4 (R12-10..R12-13)."""

    def undo_b_then_a_restores(self, before, live, undo):
        follow(undo["B"])
        self.assertEqual(snapshot_diff(before, snapshot([live])), [])
        follow(undo["A"])                                                       # nothing left to move: a no-op
        self.assertEqual(snapshot_diff(before, snapshot([live])), [])

    # ---- R12-01: submodule.recurse is set after the checkout
    def test_r12_01_submodule_recurse_kept_main_step6_completes_then_undo_b_and_a_restore(self):
        d = fresh("r12-01-kept")
        up = purged_with_submodule(d)
        live = os.path.join(d, "live")
        subprocess.run(["git", "clone", "-q", up, live], check=True, env=ENV)
        git(live, "submodule", "init")                                          # url + active, nothing cloned
        git(live, "config", "submodule.recurse", "true")
        self.assertFalse(os.path.exists(os.path.join(live, "libsub", ".git")))
        before = snapshot([live])
        _arch, _r, _inv, cmds, undo = step6(live, d, url=up)                    # every line exits 0
        self.assertEqual(local_config(live)["submodule.recurse"], ["true"])
        i = [k for k, l in enumerate(cmds) if " checkout -f " in l][0]
        self.assertGreater([k for k, l in enumerate(cmds) if "submodule.recurse" in l][0], i)
        self.undo_b_then_a_restores(before, live, undo)

    def test_r12_01_submodule_recurse_old_main_with_initialised_submodule_then_undo_b_and_a_restore(self):
        d = fresh("r12-01-old")
        up = purged_with_submodule(d)
        live = os.path.join(d, "live")
        subprocess.run(["git", "clone", "-q", S.src, live], check=True, env=ENV)   # main stays OLD
        git(live, "remote", "set-url", "origin", up)
        add_submodule(live, "libsub")                                           # fully initialised (.git inside)
        git(live, "config", "submodule.recurse", "true")
        before = snapshot([live])
        _arch, _r, inv, _cmds, undo = step6(live, d, url=up)
        self.assertTrue([w for w in inv["worktrees"] if w["main"]][0]["old"])
        self.assertEqual(git(live, "rev-parse", "HEAD"), git(up, "rev-parse", "main"))
        self.undo_b_then_a_restores(before, live, undo)

    def test_r12_01_checkout_that_fails_part_way_then_undo_b_restores(self):
        d = fresh("r12-01-fail")
        live = S.live(os.path.join(d, "live"))
        flag, smudge = os.path.join(d, "fail-now"), os.path.join(d, "smudge.sh")
        write(smudge, "#!/bin/sh\nif [ -e '%s' ]; then exit 1; fi\ncat\n" % flag.replace(os.sep, "/"))
        os.chmod(smudge, 0o755)
        git(live, "config", "filter.fx.smudge", "sh %s" % smudge.replace(os.sep, "/"))
        git(live, "config", "filter.fx.clean", "cat")
        git(live, "config", "filter.fx.required", "true")
        write(os.path.join(live, ".gitattributes"), "g.txt filter=fx\n")
        git(live, "add", ".gitattributes")
        git(live, "commit", "-q", "-m", "attributes")
        before = snapshot([live])
        _arch, _r, _inv, cmds, undo = step6(live, d, follow_it=False)
        g = G(live)
        i = [k for k, l in enumerate(cmds) if l.startswith(g + "checkout -f ")][0]
        follow(cmds[:i])
        write(flag, "x\n")                                                      # the smudge filter now fails
        res = sh(cmds[i])
        self.assertNotEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertTrue(os.path.exists(os.path.join(live, "README.md")))       # written before g.txt failed
        self.assertEqual(git(live, "ls-files"), "")                             # no index entry yet
        follow(undo["B"])                                                       # its files are the checkout's own
        self.assertEqual(snapshot_diff(before, snapshot([live])), [])

    def test_r12_01_a_file_edited_after_a_failed_checkout_is_still_someones_work(self):
        d = fresh("r12-01-edit")
        live = S.live(os.path.join(d, "live"))
        _arch, _r, _inv, cmds, undo = step6(live, d, follow_it=False)
        g = G(live)
        i = [k for k, l in enumerate(cmds) if l.startswith(g + "checkout -f ")][0]
        follow(cmds[:i])
        write(os.path.join(live, "README.md"), "someone's edit\n")              # no index: reads as untracked
        pre, check = undo_b_check(undo)
        follow(pre)
        res = sh(check)
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertIn("CHANGED", res.stdout)

    # ---- R12-02: control characters refused; every other value carried exactly
    def test_r12_02_description_with_a_newline_refused_and_the_printed_fix_works(self):
        d = fresh("r12-02-nl")
        live = S.live(os.path.join(d, "live"))
        ed = os.path.join(d, "ed.sh")
        write(ed, "#!/bin/sh\nprintf 'Work on the 2027 budget\\n' > \"$1\"\n")
        subprocess.run(["git", "-C", live, "branch", "--edit-description", "main"], check=True, capture_output=True,
                       env=dict(ENV, GIT_EDITOR="sh " + ed.replace(os.sep, "/")))
        value = git(live, "config", "--get", "branch.main.description")
        r = run("inventory", live, S.old, "--out", os.path.join(d, "check-1.json"), "--archive", os.path.join(d, "a"))
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertNotIn(BEGIN, r.stdout)
        fix = printed_fix(r.stdout, live, "local config branch.main.description")
        B = d.replace(os.sep, "/")
        for cmd in fix[:2]:
            self.assertEqual(run_fix(cmd, live, B=B, n="1").returncode, 0, cmd)
        files = [f for f in os.listdir(d) if f.startswith("config-1-") and f.endswith(".bin")]
        self.assertEqual(len(files), 1, files)
        self.assertEqual(read(os.path.join(d, files[0])), value.encode() + b"\n\0")   # R13-04: NUL-separated
        _arch, _r, _inv, cmds, _undo = step6(live, d)                           # every line exits 0
        self.assertEqual(len([c for c in cmds if c.startswith("(cd ") and "import subprocess" in c]), 1, cmds)
        self.assertEqual(git(live, "config", "--get", "branch.main.description"), value)   # R16-03: Step 6 restored it
        self.assertNotEqual(run_fix(fix[2], live, B=B, n="1").returncode, 0, fix[2])       # again: set already
        self.assertEqual(git(live, "config", "--get", "branch.main.description"), value)

    def test_r12_02_value_matrix_carried_exactly_or_refused(self):
        d = fresh("r12-02-matrix")
        live = S.live(os.path.join(d, "live"))
        carried = {"ora.v1": "it's \"quoted\"", "ora.v2": "back\\slash \\n", "ora.v3": "$HOME and $(echo x) `x`",
                   "ora.v4": "-x --flag", "ora.v5": "ünïcødé ✓", "ora.v6": "a;b|c&d >e <f",
                   "ora.v7": "*glob? [x]",
                   "ora.v8": " lead and trail ", "ora.v9": "tab\there",               # a tab is quoted
                   "ora.v10": "a\\b", "ora.v11": "trail\\", "ora.v12": "\\lead \\ one",    # R14-07: backslashes
                   "ora.v13": "two \\\\ in a row", "ora.v14": "\\\\server\\share"}         # R15-04: runs of them
        refused = {"ora.c1": "a\x1bb", "ora.c2": "a\rb", "ora.c3": "a\nb", "ora.c4": "back\\\nslash\\"}
        for k, v in list(carried.items()) + list(refused.items()):
            git(live, "config", k, v)
        r = run("inventory", live, S.old, "--out", os.path.join(d, "check-1.json"), "--archive", os.path.join(d, "a"))
        self.assertEqual(r.returncode, 2, r.stdout)
        got = {x["problem"].split(" ")[2] for x in refused_lines(r.stdout)}
        self.assertEqual(got, set(refused), r.stdout)
        for k in refused:
            git(live, "config", "--unset-all", k)
        step6(live, d)
        have = local_config(live)
        self.assertEqual({k: have.get(k) for k in carried}, {k: [v] for k, v in carried.items()})

    # ---- R12-03 / R12-04: item 6 as written
    def test_r12_03_04_item_6_proves_a_silent_hook_ran_restores_what_it_rewrote_then_undo_b_restores(self):
        d = fresh("r12-03")
        live = S.live(os.path.join(d, "live"))
        write(os.path.join(live, ".git", "info", "exclude"), "maintenance/_state/\n")
        write(os.path.join(live, "maintenance", "_state", "status.json"), '{"ts": 1}\n')
        hook = os.path.join(live, ".git", "hooks", "pre-push")                  # silent; rewrites ignored state
        write(hook, '#!/bin/sh\nROOT="$(git rev-parse --show-toplevel)"\nmkdir -p "$ROOT/maintenance/_state"\n'
                    'echo "{\\"ts\\": $$}" > "$ROOT/maintenance/_state/status.json"\n'
                    'echo "{\\"new\\": $$}" > "$ROOT/maintenance/_state/new.json"\nexit 0\n')
        os.chmod(hook, 0o755)
        before = snapshot([live])
        arch, _r, _inv, _cmds, undo = step6(live, d)
        rel = os.path.join("maintenance", "_state", "status.json")
        os.makedirs(os.path.dirname(os.path.join(live, rel)))
        shutil.copy2(os.path.join(arch, "repo", rel), os.path.join(live, rel))  # item 5: copied back unchanged
        printed, log = item6_hook_check(d, 1, live)
        self.assertEqual(printed, ["push exit 0", "1"], log)                    # silent hook, proven by the trace
        self.assertNotEqual(read(os.path.join(live, rel)), read(os.path.join(arch, "repo", rel)))
        _init, _push, ignored = item6_lines()
        digest = undo_b_check(undo)[1].split()[-1]
        line = ignored.replace('python -I "$S/local_cleanup.py"', PY).replace("<repo>", shlex.quote(live)).replace(
            "<B>/inv-<n>.json", shlex.quote(os.path.join(d, "inv.json"))).replace("<digest>", digest)
        res = sh(line)
        self.assertEqual(res.returncode, 1, res.stdout)
        restore = res.stdout.splitlines()[1:]
        self.assertEqual(len(restore), 2, res.stdout)
        for x in restore:
            self.assertEqual(sh(x).returncode, 0, x)
        self.assertEqual(sh(line).returncode, 0)
        self.assertEqual(read(os.path.join(live, rel)), read(os.path.join(arch, "repo", rel)))   # R13-11: restored
        self.assertTrue(os.path.isfile(os.path.join(arch, "item6-aside", "repo", "maintenance", "_state", "new.json")))
        follow(undo["B"])
        self.assertEqual(snapshot_diff(before, snapshot([live])), [])

    def test_r12_04_item_6_fails_when_no_pre_push_hook_runs(self):
        d = fresh("r12-04")
        repo = os.path.join(d, "repo")
        subprocess.run(["git", "clone", "-q", S.purged, repo], check=True, env=ENV)
        printed, log = item6_hook_check(d, 1, repo)
        self.assertEqual(printed, ["push exit 0", "0"], log)                   # no hook: count 0, stop
        hook = os.path.join(repo, ".git", "hooks", "pre-push")
        write(hook, "#!/bin/sh\nexit 0\n")                                      # silent and present
        os.chmod(hook, 0o755)
        printed, log = item6_hook_check(d, 2, repo)
        self.assertEqual(printed, ["push exit 0", "1"], log)

    # ---- R12-05: protocol.version cannot break the stash fetch
    def test_r12_05_protocol_version_0_carried_after_the_stash_fetches(self):
        d = fresh("r12-05")
        live = S.live(os.path.join(d, "live"))
        for i in (1, 2, 3):
            write(os.path.join(live, "README.md"), "stash %d\n" % i)
            git(live, "stash", "-q")
        stash = reflog(live, "refs/stash")
        git(live, "config", "protocol.version", "0")
        step6(live, d)                                                          # every line exits 0
        self.assertEqual(reflog(live, "refs/stash"), stash)
        self.assertEqual(git(live, "config", "protocol.version"), "0")

    # ---- R12-06: a kept worktree's config.worktree shapes its checkout
    def test_r12_06_worktree_autocrlf_and_filter_in_config_worktree_apply_to_its_checkout(self):
        d = fresh("r12-06")
        live = S.live(os.path.join(d, "live"))
        git(live, "config", "extensions.worktreeConfig", "true")
        wt = os.path.join(d, "wt")
        git(live, "worktree", "add", "-q", "-b", "wt-br", wt, S.new_main)
        write(os.path.join(wt, ".gitattributes"), "*.up filter=upper\n")
        write(os.path.join(wt, "x.up"), "hello\n")
        write(os.path.join(wt, "y.txt"), "plain\n")
        git(wt, "add", "-A")
        git(wt, "commit", "-q", "-m", "worktree files")
        git(wt, "config", "--worktree", "core.autocrlf", "true")
        git(wt, "config", "--worktree", "filter.upper.smudge", "tr a-z A-Z")
        git(wt, "config", "--worktree", "filter.upper.clean", "tr A-Z a-z")
        for f in ("x.up", "y.txt"):
            os.remove(os.path.join(wt, f))
        raw_git(wt, "checkout", "--", ".")                                      # as its own config writes them
        want = {f: read(os.path.join(wt, f)) for f in ("x.up", "y.txt")}
        self.assertEqual(want, {"x.up": b"HELLO\r\n", "y.txt": b"plain\r\n"})
        step6(live, d)
        self.assertEqual({f: read(os.path.join(wt, f)) for f in ("x.up", "y.txt")}, want)
        self.assertEqual(local_config(wt, "--worktree")["core.autocrlf"], ["true"])

    # ---- R12-07: info/attributes
    def test_r12_07_info_attributes_copied_before_the_checkout(self):
        d = fresh("r12-07")
        live = S.live(os.path.join(d, "live"))
        write(os.path.join(live, ".git", "info", "attributes"), "*.txt text eol=crlf\n")
        os.remove(os.path.join(live, "g.txt"))
        raw_git(live, "checkout", "--", "g.txt")
        want = read(os.path.join(live, "g.txt"))
        self.assertTrue(want.endswith(b"\r\n"))
        step6(live, d)
        self.assertEqual(read(os.path.join(live, ".git", "info", "attributes")), b"*.txt text eol=crlf\n")
        self.assertEqual(read(os.path.join(live, "g.txt")), want)

    # ---- R12-08: --clone-url against a fork origin
    def test_r12_08_clone_url_serving_other_refs_than_origin_refused_then_printed_fix(self):
        d = fresh("r12-08-fork")
        live = S.live(os.path.join(d, "live"))
        fork = os.path.join(d, "fork.git")
        subprocess.run(["git", "clone", "-q", "--mirror", S.src, fork], check=True, env=ENV)   # unpurged
        git(live, "remote", "set-url", "origin", fork)
        r = run("inventory", live, S.old, "--out", os.path.join(d, "inv.json"), "--archive", os.path.join(d, "a"),
                "--clone-url", S.purged)
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertNotIn(BEGIN, r.stdout)
        fix = printed_fix(r.stdout, live, "--clone-url")
        for cmd in fix:
            if cmd.startswith(NC + "git config "):
                self.assertEqual(run_fix(cmd, live).returncode, 0, cmd)
        self.assertEqual(git(live, "config", "--get-all", "remote.origin.url"), S.purged)
        step6(live, d)
        self.assertEqual(git(live, "config", "--get-all", "remote.origin.url"), S.purged)

    def test_r12_08_clone_url_with_the_same_refs_as_origin_proceeds(self):
        d = fresh("r12-08-same")
        live = S.live(os.path.join(d, "live"))
        mirror = os.path.join(d, "mirror.git")
        subprocess.run(["git", "clone", "-q", "--mirror", S.purged, mirror], check=True, env=ENV)
        git(live, "remote", "set-url", "origin", mirror)
        step6(live, d, url=S.purged)                                            # not refused; every line exits 0
        self.assertEqual(git(live, "config", "--get-all", "remote.origin.url"), mirror)

    # ---- TV-1 (R12-10): probed core.* keys the checkout lacks
    def test_r12_10_checkout_without_probed_core_keys_config_check_passes(self):
        d = fresh("r12-10")
        live = S.live(os.path.join(d, "live"))
        for key in ("core.symlinks", "core.logallrefupdates", "core.filemode", "core.ignorecase"):
            git(live, "config", "--unset-all", key, check=False)
        lacks = [k for k in ("core.symlinks", "core.logallrefupdates") if k not in local_config(live)]
        self.assertEqual(lacks, ["core.symlinks", "core.logallrefupdates"])
        _arch, _r, _inv, cmds, _undo = step6(live, d)                           # the --config line exits 0
        self.assertTrue(cmds[-1].endswith(" --config"))
        self.assertIn("core.logallrefupdates", local_config(live))              # git clone wrote it

    # ---- TV-2 (R12-11): a skipped config.worktree line is caught
    def test_r12_11_skipped_config_worktree_line_fails_the_config_check(self):
        d = fresh("r12-11")
        live = S.live(os.path.join(d, "live"))
        git(live, "config", "extensions.worktreeConfig", "true")
        wt = os.path.join(d, "wt")
        git(live, "worktree", "add", "-q", "-b", "wt-br", wt, S.new_main)
        git(wt, "config", "--worktree", "ora.wtkey", "x")
        _arch, _r, _inv, cmds, _undo = step6(live, d, follow_it=False)
        skipped = [l for l in cmds if " config --worktree " in l and "ora.wtkey" in l]
        self.assertEqual(len(skipped), 1, cmds)
        follow([l for l in cmds[:-1] if l != skipped[0]])
        res = sh(cmds[-1])
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertIn("config.worktree ora.wtkey: 1 value(s) expected, 0 found", res.stdout)

    # ---- TV-3 (R12-12): an OLD main worktree's config.worktree
    def test_r12_12_old_main_worktree_config_worktree_carried(self):
        d = fresh("r12-12")
        live = os.path.join(d, "live")
        subprocess.run(["git", "clone", "-q", S.src, live], check=True, env=ENV)   # main stays OLD
        git(live, "remote", "set-url", "origin", S.purged)
        git(live, "config", "extensions.worktreeConfig", "true")
        git(live, "config", "--worktree", "ora.mainonly", "x")
        _arch, _r, inv, _cmds, _undo = step6(live, d)
        self.assertTrue([w for w in inv["worktrees"] if w["main"]][0]["old"])
        self.assertEqual(local_config(live, "--worktree"), {"ora.mainonly": ["x"]})

    # ---- TV-4 (R12-13): no origin remote
    def test_r12_13_only_remote_not_origin_with_clone_url_no_origin_gained_then_undo_b(self):
        d = fresh("r12-13-github")
        live = S.live(os.path.join(d, "live"))
        git(live, "remote", "rename", "origin", "github")
        before = snapshot([live])
        _arch, r, _inv, cmds, undo = step6(live, d)                              # --config exits 0
        self.assertIn(" --origin github --config remote.github.pushurl=%s " % MARK, cmds[[
            k for k, l in enumerate(cmds) if l.startswith(NC + "git clone ")][0]])
        self.assertEqual(git(live, "remote").split(), ["github"])               # no origin it never had
        self.assertEqual(git(live, "config", "remote.github.pushurl"), MARK)
        follow(undo["B"])
        self.assertEqual(snapshot_diff(before, snapshot([live])), [])

    def test_r12_13_no_remote_at_all_with_clone_url_step6_and_config_check(self):
        d = fresh("r12-13-none")
        live = S.live(os.path.join(d, "live"))
        git(live, "remote", "remove", "origin")
        _arch, _r, _inv, _cmds, _undo = step6(live, d)                           # --config exits 0
        self.assertEqual(git(live, "remote").split(), ["origin"])               # documented: holds the marker
        self.assertEqual(git(live, "config", "--get-all", "remote.origin.url"), os.path.abspath(S.purged))


def env_with_global(path):
    """ENV with a global config file of the test's own (the operator's ~/.gitconfig)."""
    if not os.path.exists(path):
        write(path, "")
    return dict(ENV, GIT_CONFIG_GLOBAL=path)


def run_env(env, *args, cwd=None):
    return subprocess.run([sys.executable, "-I", SCRIPT] + list(args), capture_output=True, encoding="utf-8",
                          errors="strict", env=env, cwd=cwd)


def sh_env(env, script, cwd=None):
    return sh(script, cwd=cwd, env=env)


def raw_values(repo, key, scope="--local"):
    """Every value of key exactly as stored (NUL-separated bytes)."""
    return subprocess.run(["git", "-C", repo, "config", scope, "--null", "--get-all", key], capture_output=True,
                          env=ENV).stdout


class Round13FixTest(unittest.TestCase):
    """Round-13 findings (v2.4.7): remote names starting with `-` (R13-02); the purged remote read as the printed clone
    line reads it, without the checkout's config (R13-03); a control-character key saved and restored byte for byte
    (R13-04); test gaps T16, T18, T13, T03, T11, T02 (R13-09..R13-14). R13-05..R13-08 (SKILL.md) further down."""

    # ---- R13-02: remote names starting with `-`
    def test_r13_02_remote_names_starting_with_a_dash_step6_config_check_and_undo_b(self):
        for case in ("dash-second", "dash-only", "dashdash-only"):
            with self.subTest(case=case):
                d = fresh("r13-02-" + case)
                live = S.live(os.path.join(d, "live"))
                mirror = os.path.join(d, "mirror.git")
                subprocess.run(["git", "clone", "-q", "--bare", S.purged, mirror], check=True, env=ENV)
                if case == "dash-second":                                       # origin + `-x` with two urls
                    git(live, "remote", "add", "--", "-x", S.purged)
                    git(live, "config", "--add", "remote.-x.url", mirror)
                    git(live, "fetch", "-q", "--", "-x")
                else:
                    name = "-x" if case == "dash-only" else "--help"
                    git(live, "remote", "remove", "origin")
                    git(live, "remote", "add", "--", name, S.purged)
                    git(live, "fetch", "-q", "--", name)
                    git(live, "branch", "-q", "--set-upstream-to=%s/main" % name, "main")
                want = {r: git(live, "config", "--get-all", "remote.%s.url" % r) for r in git(live, "remote").split()}
                before = snapshot([live])
                _arch, _r, _inv, cmds, undo = step6(live, d)                    # every line exits 0, --config last
                self.assertTrue(cmds[-1].endswith(" --config"))
                self.assertEqual({r: git(live, "config", "--get-all", "remote.%s.url" % r)
                                  for r in git(live, "remote").split()}, want)
                for r in want:
                    self.assertEqual(git(live, "config", "remote.%s.pushurl" % r), MARK)
                follow(undo["B"])
                self.assertEqual(snapshot_diff(before, snapshot([live])), [])

    # ---- R13-03: replaced in round 14 (its fix wrote the global config): see Round14FixTest (R14-01)
    def test_r13_03_unreachable_url_still_refused_outright(self):
        d = fresh("r13-03-none")
        live = S.live(os.path.join(d, "live"))
        git(live, "remote", "set-url", "origin", os.path.join(d, "missing.git"))
        r = run("inventory", live, S.old, "--out", os.path.join(d, "inv.json"), "--archive", os.path.join(d, "a"))
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertIn("REFUSED: cannot read the purged remote", r.stdout)

    # ---- R13-04: control-character values saved unambiguously and restored byte for byte
    def test_r13_04_multi_valued_control_key_saved_unambiguously_and_restored_exactly(self):
        saved = {}
        for label, vals in (("a", ["x\ny", "z"]), ("b", ["x", "y\nz"]), ("c", ["", "tail\n", "two\n\nblank"]),
                            ("d", ["back\\\nslash", "trail\\", "a\\b\n"])):                 # R14-07: backslashes
            with self.subTest(values=vals):
                d = fresh("r13-04-" + label)
                live = S.live(os.path.join(d, "live"))
                for v in vals:
                    git(live, "config", "--local", "--add", "ora.note", v)
                orig = raw_values(live, "ora.note")
                r = run("inventory", live, S.old, "--out", os.path.join(d, "check-1.json"), "--archive",
                        os.path.join(d, "a"))
                self.assertEqual(r.returncode, 2, r.stdout)
                fix = printed_fix(r.stdout, live, "local config ora.note")
                self.assertEqual(len(fix), 3, fix)                              # save, unset, restore
                B = d.replace(os.sep, "/")
                for cmd in fix[:2]:
                    self.assertEqual(run_fix(cmd, live, B=B, n="1").returncode, 0, cmd)
                files = [f for f in os.listdir(d) if f.startswith("config-1") and f.endswith(".bin")]
                self.assertEqual(len(files), 1, files)
                saved[label] = read(os.path.join(d, files[0]))
                self.assertEqual(run_fix(fix[0], live, B=B, n="1").returncode, 0)      # R14-03: skips an existing
                self.assertEqual(read(os.path.join(d, files[0])), saved[label])           # file, never overwrites it
                step6(live, d)                                                  # every line exits 0; R16-03: one
                self.assertEqual(raw_values(live, "ora.note"), orig)            # restores it, byte for byte, in order
                self.assertNotEqual(run_fix(fix[2], live, B=B, n="1").returncode, 0, fix[2])
                self.assertEqual(raw_values(live, "ora.note"), orig)            # run again: refused, nothing added
        self.assertNotEqual(saved["a"], saved["b"])

    def test_r13_04_two_control_keys_get_two_files_and_a_worktree_key_restores_there(self):
        d = fresh("r13-04-two")
        live = S.live(os.path.join(d, "live"))
        git(live, "config", "extensions.worktreeConfig", "true")
        wt = os.path.join(d, "wt")
        git(live, "worktree", "add", "-q", "-b", "wt-br", wt, S.new_main)
        git(live, "config", "--local", "ora.one", "a\nb")
        git(live, "config", "--local", "ora.two", "c\rd")
        git(wt, "config", "--worktree", "ora.three", "e\nf")
        orig = {k: raw_values(p, k, s) for p, k, s in ((live, "ora.one", "--local"), (live, "ora.two", "--local"),
                                                       (wt, "ora.three", "--worktree"))}
        r = run("inventory", live, S.old, "--out", os.path.join(d, "check-1.json"), "--archive", os.path.join(d, "a"))
        self.assertEqual(r.returncode, 2, r.stdout)
        B = d.replace(os.sep, "/")
        fixes = {"ora.one": (live, printed_fix(r.stdout, live, "local config ora.one")),
                 "ora.two": (live, printed_fix(r.stdout, live, "local config ora.two")),
                 "ora.three": (wt, printed_fix(r.stdout, wt, "worktree config ora.three"))}
        for key, (where, fix) in fixes.items():
            for cmd in fix[:2]:
                self.assertEqual(run_fix(cmd, where, B=B, n="1").returncode, 0, cmd)
        self.assertEqual(len([f for f in os.listdir(d) if f.startswith("config-1") and f.endswith(".bin")]), 3)
        step6(live, d)                                                          # R16-03: its lines restore all three
        for key, (where, fix) in fixes.items():
            self.assertNotEqual(run_fix(fix[2], where, B=B, n="1").returncode, 0, fix[2])   # set already
        self.assertEqual({k: raw_values(p, k, s) for p, k, s in ((live, "ora.one", "--local"),
                                                                 (live, "ora.two", "--local"),
                                                                 (wt, "ora.three", "--worktree"))}, orig)

    # ---- R13-09 (T16): the main worktree's own shaping config.worktree keys
    def test_r13_09_main_worktree_config_worktree_autocrlf_and_filter_shape_the_main_checkout(self):
        d = fresh("r13-09")
        live = S.live(os.path.join(d, "live"))
        git(live, "config", "extensions.worktreeConfig", "true")
        write(os.path.join(live, ".gitattributes"), "*.up filter=upper\n")
        write(os.path.join(live, "x.up"), "hello\n")
        write(os.path.join(live, "y.txt"), "plain\n")
        git(live, "add", "-A")
        git(live, "commit", "-q", "-m", "main files")
        git(live, "config", "--worktree", "core.autocrlf", "true")
        git(live, "config", "--worktree", "filter.upper.smudge", "tr a-z A-Z")
        git(live, "config", "--worktree", "filter.upper.clean", "tr A-Z a-z")
        for f in ("x.up", "y.txt"):
            os.remove(os.path.join(live, f))
        raw_git(live, "checkout", "--", ".")                                    # as its own config writes them
        want = {f: read(os.path.join(live, f)) for f in ("x.up", "y.txt")}
        self.assertEqual(want, {"x.up": b"HELLO\r\n", "y.txt": b"plain\r\n"})
        step6(live, d)
        self.assertEqual({f: read(os.path.join(live, f)) for f in ("x.up", "y.txt")}, want)

    # ---- R13-10 (T18): the main worktree's shaping key that worktree add copies is unset in a kept worktree
    def test_r13_10_main_shaping_key_not_left_in_a_kept_worktree_without_its_own(self):
        d = fresh("r13-10")
        live = S.live(os.path.join(d, "live"))
        git(live, "config", "extensions.worktreeConfig", "true")
        wt = os.path.join(d, "wt")
        git(live, "worktree", "add", "-q", "-b", "wt-br", wt, S.new_main)
        write(os.path.join(wt, "y.txt"), "plain\n")
        git(wt, "add", "-A")
        git(wt, "commit", "-q", "-m", "wt file")
        git(live, "config", "--worktree", "core.autocrlf", "true")
        want, wcfg = read(os.path.join(wt, "y.txt")), local_config(wt, "--worktree")
        self.assertNotIn("core.autocrlf", wcfg)
        _arch, _r, _inv, cmds, _undo = step6(live, d)                           # the --config line exits 0
        self.assertTrue(cmds[-1].endswith(" --config"))
        self.assertEqual(read(os.path.join(wt, "y.txt")), want)
        self.assertEqual(local_config(wt, "--worktree"), wcfg)

    # ---- R13-12 (T03): a failed main checkout on a kept non-default branch
    def test_r13_12_failed_main_checkout_on_a_kept_feature_branch_then_undo_b_restores(self):
        d = fresh("r13-12")
        live = S.live(os.path.join(d, "live"))
        flag, smudge = os.path.join(d, "fail-now"), os.path.join(d, "smudge.sh")
        write(smudge, "#!/bin/sh\nif [ -e '%s' ]; then exit 1; fi\ncat\n" % flag.replace(os.sep, "/"))
        os.chmod(smudge, 0o755)
        git(live, "config", "filter.fx.smudge", "sh %s" % smudge.replace(os.sep, "/"))
        git(live, "config", "filter.fx.clean", "cat")
        git(live, "config", "filter.fx.required", "true")
        git(live, "checkout", "-q", "-b", "feature")
        write(os.path.join(live, ".gitattributes"), "g.txt filter=fx\n")
        write(os.path.join(live, "feat.txt"), "feature work\n")              # only on the feature branch
        git(live, "add", ".gitattributes", "feat.txt")
        git(live, "commit", "-q", "-m", "feature")
        before = snapshot([live])
        _arch, _r, _inv, cmds, undo = step6(live, d, follow_it=False)
        g = G(live)
        i = [k for k, l in enumerate(cmds) if l.startswith(g + "checkout -f ")][0]
        follow(cmds[:i])
        write(flag, "x\n")                                                      # the smudge filter now fails
        res = sh(cmds[i])
        self.assertNotEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertTrue(os.path.exists(os.path.join(live, "feat.txt")))        # written before g.txt failed
        self.assertEqual(git(live, "ls-files"), "")
        pre, check = undo_b_check(undo)
        follow(pre)
        chk = sh(check)
        self.assertEqual(chk.returncode, 0, chk.stdout)
        follow(undo["B"])
        self.assertEqual(snapshot_diff(before, snapshot([live])), [])

    # ---- R13-13 (T11): only remote `github`, no local main
    def test_r13_13_only_remote_github_and_no_local_main_config_check_passes(self):
        d = fresh("r13-13")
        live = S.live(os.path.join(d, "live"))
        git(live, "remote", "rename", "origin", "github")
        git(live, "checkout", "-q", "-b", "dev")
        git(live, "branch", "-D", "main", "newmain")
        _arch, _r, _inv, cmds, _undo = step6(live, d, follow_it=False)
        follow(cmds[:-1])
        self.assertEqual(git(live, "config", "branch.main.remote"), "github")    # git clone made main
        res = sh(cmds[-1])
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    # ---- R13-14 (T02): a staged deletion in a completed new clone
    def test_r13_14_git_rm_in_a_completed_new_clone_stops_undo_b(self):
        d = fresh("r13-14")
        live = S.live(os.path.join(d, "live"))
        _arch, _r, _inv, _cmds, undo = step6(live, d)
        git(live, "rm", "-q", "g.txt")
        pre, check = undo_b_check(undo)
        follow(pre)
        res = sh(check)
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertIn("CHANGED", res.stdout)
        self.assertEqual(follow_until_refused(undo["B"]).returncode, 1)         # the full Undo B stops there too
        self.assertTrue(os.path.isdir(os.path.join(live, ".git")))              # nothing set aside


def sandbox_env(d):
    """ENV with HOME, XDG_CONFIG_HOME and GIT_CONFIG_GLOBAL in the test's own folder, never the real ones; (env, the
    global config file)."""
    home = os.path.join(d, "home")
    os.makedirs(os.path.join(home, ".config"), exist_ok=True)
    glob = os.path.join(home, ".gitconfig")
    if not os.path.exists(glob):
        write(glob, "")
    return dict(ENV, HOME=home, XDG_CONFIG_HOME=os.path.join(home, ".config"), GIT_CONFIG_GLOBAL=glob), glob


def follow_env(env, lines):
    """follow() with env: every non-comment line exactly as printed, each must exit 0."""
    for line in lines:
        if not line.startswith("#"):
            r = sh_env(env, line)
            if r.returncode:
                raise AssertionError("exit %d: %s\n%s%s" % (r.returncode, line, r.stdout, r.stderr))


def step6_env(env, live, d, n, extra=()):
    """inventory --out <d>/inv-<n>.json --archive <d>/rehome-<n> [extra] with env, then every printed Step 6 line."""
    r = run_env(env, "inventory", live, S.old, "--out", os.path.join(d, "inv-%d.json" % n), "--archive",
                os.path.join(d, "rehome-%d" % n), *extra)
    if r.returncode:
        raise AssertionError("inventory exit %d\n%s%s" % (r.returncode, r.stdout, r.stderr))
    cmds = block(r.stdout, BEGIN, UNDO_A)
    follow_env(env, cmds)
    return r, cmds, {"A": block(r.stdout, UNDO_A, UNDO_B), "B": block(r.stdout, UNDO_B, END)}


def fwd(path):
    return path.replace(os.sep, "/")


GLOBAL_SEED = ("[http]\n\tsslVerify = true\n[core]\n\tsshCommand = ssh -o FakeGlobal=yes\n"
               "[url \"https://example.invalid/other/\"]\n\tinsteadOf = other:\n[credential]\n\thelper = global-fake\n")


class Round14FixTest(unittest.TestCase):
    """Round-14 findings (v2.4.8): nothing printed writes the global config, the clone line sets the transport keys
    itself (R14-01, R14-06); control-character save files named per key (R14-03); Git Bash path conversion (R14-04);
    test gaps (R14-07). The tag-rename recipe (R14-05) is in TagRenameRecipeTest."""

    # ---- R14-01: the clone line sets the local transport keys; the global config is never written
    def test_r14_01_transport_keys_on_the_clone_line_global_config_byte_identical_run_twice_undo_b_restores(self):
        d = fresh("r14-01")
        env, glob = sandbox_env(d)
        write(glob, GLOBAL_SEED)                                                # the operator's existing values
        seed = read(glob)
        live = S.live(os.path.join(d, "live"))
        base = fwd(os.path.dirname(os.path.abspath(S.purged))) + "/"
        keys = [("url.%s.insteadOf" % base, "fakeproto::"), ("core.sshCommand", "/usr/bin/ssh -o BatchMode=yes"),
                ("http.sslVerify", "false"), ("http.https://example.invalid/.extraHeader", "X-Fake: 1"),
                ("credential.helper", ""), ("credential.helper", "fake-helper --flag"), ("ssh.variant", "ssh"),
                ("remote.origin.proxy", "http://proxy.invalid:3128")]
        for k, v in keys:
            git(live, "config", "--add", k, v)
        git(live, "remote", "set-url", "origin", "fakeproto::purged.git")       # only the local insteadOf reaches it
        self.assertNotEqual(sh_env(env, "git ls-remote fakeproto::purged.git", cwd=d).returncode, 0)
        known = {"url.%s.insteadof" % base, "core.sshcommand", "http.sslverify", "credential.helper", "ssh.variant",
                 "http.https://example.invalid/.extraheader", "remote.origin.proxy"}
        names = [k for k in local_config(live) if k in known]                    # in the order git lists them
        self.assertEqual(len(names), 7, names)
        orig = {k: raw_values(live, k) for k in names}
        sets = "".join(" --config %s" % shlex.quote("%s=%s" % (k, v)) for k in names
                       for v in orig[k].decode("utf-8").split("\0")[:-1])
        before = snapshot([live])
        for n in (1, 2):                                                        # the whole sequence, twice
            r, cmds, undo = step6_env(env, live, d, n)                          # every line exits 0, --config last
            self.assertNotIn("--global", r.stdout)
            self.assertNotIn("--system", r.stdout)
            self.assertEqual([l for l in cmds if l.startswith(NC + "git clone")],
                             [clone_line("fakeproto::purged.git", live, os.path.join(d, "rehome-%d" % n), sets)])
            self.assertTrue(cmds[-1].endswith(" --config"))
            self.assertEqual({k: raw_values(live, k) for k in names}, orig)    # set once, in order, byte for byte
            self.assertEqual(sh_env(env, "git -C %s ls-remote origin" % shlex.quote(live)).returncode, 0)
            self.assertEqual(git(live, "rev-parse", "origin/main"), S.new_main)   # the clone worked
            self.assertEqual(read(glob), seed)                                  # the global config untouched
            follow_env(env, undo["B"])
            self.assertEqual(snapshot_diff(before, snapshot([live])), [])
            self.assertEqual(read(glob), seed)

    def test_r14_01_archive_path_a_url_insteadof_rewrites_refused_another_archive_proceeds(self):
        d = fresh("r14-01-arch")
        env, glob = sandbox_env(d)
        live = S.live(os.path.join(d, "live"))
        git(live, "config", "url.%s.insteadOf" % fwd(S.backup), os.path.abspath(os.path.join(d, "rehome-1")))
        r = run_env(env, "inventory", live, S.old, "--out", os.path.join(d, "inv-1.json"), "--archive",
                    os.path.join(d, "rehome-1"))
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertIn("rewrites the archive path", r.stdout)
        self.assertNotIn(BEGIN, r.stdout)
        step6_env(env, live, d, 2)                                               # the fix: another --archive
        self.assertEqual(read(glob), b"")

    def test_r14_01_key_holding_equals_refused_then_the_printed_clone_url_works(self):
        d = fresh("r14-01-eq")
        env, glob = sandbox_env(d)
        eqdir = os.path.join(d, "a=b")
        os.makedirs(eqdir)
        subprocess.run(["git", "clone", "-q", "--bare", S.purged, os.path.join(eqdir, "purged.git")], check=True,
                       env=ENV)
        live = S.live(os.path.join(d, "live"))
        key = "url.%s/.insteadOf" % fwd(eqdir)
        git(live, "config", key, "fakeproto::")
        git(live, "remote", "set-url", "origin", "fakeproto::purged.git")
        r = run_env(env, "inventory", live, S.old, "--out", os.path.join(d, "inv-1.json"), "--archive",
                    os.path.join(d, "rehome-1"))
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertNotIn("--global", r.stdout)
        line = [l for l in r.stdout.splitlines() if l.startswith("REFUSED ") and "clone line cannot read" in l]
        self.assertEqual(len(line), 1, r.stdout)
        name = "url.%s/.insteadof" % fwd(eqdir)                                   # as git lists it
        self.assertIn("%s (local config: holds `=`" % name, line[0])
        url = shlex.split(re.search(r"`--clone-url ([^`]+)`", line[0]).group(1))[0]
        _r, cmds, _undo = step6_env(env, live, d, 2, ("--clone-url", url))     # --config passes: the key is
        self.assertIn(G(live) + "config --replace-all %s fakeproto::" % shlex.quote(name), cmds)   # carried later
        self.assertEqual(git(live, "config", "--get-all", "remote.origin.url"), "fakeproto::purged.git")
        self.assertEqual(read(glob), b"")

    # ---- R14-06: a transport key only in the main worktree's config.worktree
    def test_r14_06_transport_key_only_in_main_config_worktree_named_then_the_printed_move_works(self):
        d = fresh("r14-06")
        env, glob = sandbox_env(d)
        write(glob, GLOBAL_SEED)
        seed = read(glob)
        live = S.live(os.path.join(d, "live"))
        base = fwd(os.path.dirname(os.path.abspath(S.purged))) + "/"
        git(live, "config", "extensions.worktreeConfig", "true")
        git(live, "config", "--worktree", "url.%s.insteadOf" % base, "fakeproto::")
        git(live, "remote", "set-url", "origin", "fakeproto::purged.git")
        r = run_env(env, "inventory", live, S.old, "--out", os.path.join(d, "inv-1.json"), "--archive",
                    os.path.join(d, "rehome-1"))
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertNotIn("--global", r.stdout)
        self.assertNotIn("--system", r.stdout)
        row = [x for x in refused_lines(r.stdout) if "clone line cannot read" in x["problem"]]
        self.assertEqual(len(row), 1, r.stdout)
        self.assertIn("url.%s.insteadof (config.worktree of the main worktree" % base, row[0]["fix"])
        fix = printed_fix(r.stdout, live, "clone line cannot read")
        show = [c for c in fix if "--show-scope" in c]
        res = sh_env(env, show[0])
        self.assertEqual(res.returncode, 0, show[0])
        self.assertIn("worktree\t", res.stdout)                                  # names where the key lives
        moves = [c for c in fix if "--worktree" in c and "--show-scope" not in c]
        self.assertEqual(len(moves), 2, fix)
        for c in moves:
            self.assertEqual(sh_env(env, c).returncode, 0, c)
        self.assertEqual(git(live, "config", "--local", "url.%s.insteadOf" % base), "fakeproto::")
        step6_env(env, live, d, 2)                                               # the clone line sets it now
        self.assertEqual(read(glob), seed)

    def test_r14_06_config_worktree_key_sending_the_checkout_elsewhere_refused_as_other_refs(self):
        d = fresh("r14-06-other")
        env, _glob = sandbox_env(d)
        live = S.live(os.path.join(d, "live"))
        git(live, "config", "extensions.worktreeConfig", "true")
        git(live, "config", "--worktree", "url.%s.insteadOf" % S.backup, S.purged)   # the checkout reads the backup
        r = run_env(env, "inventory", live, S.old, "--out", os.path.join(d, "inv-1.json"), "--archive",
                    os.path.join(d, "rehome-1"))
        self.assertEqual(r.returncode, 2, r.stdout)
        row = [x for x in refused_lines(r.stdout) if "reads other refs" in x["problem"]]
        self.assertEqual(len(row), 1, r.stdout)
        self.assertIn("config.worktree of the main worktree", row[0]["fix"])
        self.assertNotIn("--global", r.stdout)

    # ---- R14-03: control-character save files survive a re-run
    def test_r14_03_fix_one_key_rerun_inventory_each_key_keeps_its_own_file_and_restores_to_itself(self):
        for n2 in ("1", "2"):                                                    # the same <n> again, or the next
            with self.subTest(n2=n2):
                d = fresh("r14-03-" + n2)
                live = S.live(os.path.join(d, "live"))
                git(live, "config", "--add", "ora.one", "a\nb")
                git(live, "config", "--add", "ora.two", "c\\\nd")
                git(live, "config", "--add", "ora.two", "trail\\")
                orig = {k: raw_values(live, k) for k in ("ora.one", "ora.two")}
                B = d.replace(os.sep, "/")
                r1 = run("inventory", live, S.old, "--out", os.path.join(d, "check-1.json"))
                self.assertEqual(r1.returncode, 2, r1.stdout)
                one, two1 = printed_fix(r1.stdout, live, "ora.one"), printed_fix(r1.stdout, live, "ora.two")
                self.assertEqual((len(one), len(two1)), (3, 3))
                for cmd in one[:2]:                                              # fix ora.one only
                    self.assertEqual(run_fix(cmd, live, B=B, n="1").returncode, 0, cmd)
                r2 = run("inventory", live, S.old, "--out", os.path.join(d, "check-2.json"))
                self.assertEqual(r2.returncode, 2, r2.stdout)
                self.assertNotIn("ora.one", r2.stdout)
                two = printed_fix(r2.stdout, live, "ora.two")
                self.assertEqual(two, two1)                                     # the same file, every run
                for cmd in two[:2]:
                    self.assertEqual(run_fix(cmd, live, B=B, n=n2).returncode, 0, cmd)
                self.assertEqual(local_config(live).get("ora.one"), None)
                self.assertEqual(local_config(live).get("ora.two"), None)
                step6(live, d)                                                  # R16-03: its lines restore both
                self.assertEqual({k: raw_values(live, k) for k in orig}, orig)   # no value lost, each to its own key
                self.assertNotEqual(run_fix(one[2], live, B=B, n="1").returncode, 0, one[2])   # set already
                again = run_fix(two[2], live, B=B, n=n2)                         # a second restore adds nothing
                self.assertNotEqual(again.returncode, 0)
                self.assertEqual({k: raw_values(live, k) for k in orig}, orig)

    def test_r14_03_unset_refused_while_the_save_file_holds_other_values(self):
        d = fresh("r14-03-stale")
        live = S.live(os.path.join(d, "live"))
        git(live, "config", "ora.note", "x\ny")
        orig = raw_values(live, "ora.note")
        r = run("inventory", live, S.old, "--out", os.path.join(d, "check-1.json"))
        fix = printed_fix(r.stdout, live, "ora.note")
        name = re.search(r"<B>/(config-<n>-[0-9a-f]+\.bin)", fix[0]).group(1).replace("<n>", "1")
        write(os.path.join(d, name), b"stale\0")                                 # an earlier run's file, other values
        self.assertEqual(run_fix(fix[0], live, B=d.replace(os.sep, "/"), n="1").returncode, 0)   # kept as it is
        res = run_fix(fix[1], live, B=d.replace(os.sep, "/"), n="1")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("not unset", res.stderr)
        self.assertEqual(raw_values(live, "ora.note"), orig)                    # nothing lost
        self.assertEqual(read(os.path.join(d, name)), b"stale\0")

    # ---- R14-04: Git Bash (MSYS) path conversion
    def test_r14_04_values_starting_with_a_slash_carried_exactly_every_git_line_prefixed(self):
        d = fresh("r14-04")
        live = S.live(os.path.join(d, "live"))
        vals = {"ora.p1": "/tmp/notes", "ora.p2": "x=/tmp/y", "ora.p3": "!/bin/true",
                "core.sshcommand": "/usr/bin/ssh -o BatchMode=yes"}             # the last is set by the clone line
        for k, v in vals.items():
            git(live, "config", k, v)
        git(live, "remote", "add", "second", "/srv/fake/second.git")
        wt = os.path.join(d, "wt")
        git(live, "worktree", "add", "-q", "-b", "wt-br", wt, S.new_main)
        git(live, "worktree", "lock", "--reason", "/tmp/lock reason", wt)
        git(live, "config", "ora.ctl", "/tmp/notes\nsecond line")
        git(live, "config", "--add", "ora.unc", "\\\\server\\share\\notes")    # a run of backslashes: carried by
        git(live, "config", "--add", "ora.unc", "/tmp/x \\\\ y")                 # the config lines (R15-04)
        want = {k: raw_values(live, k) for k in list(vals) + ["remote.second.url", "ora.ctl", "ora.unc"]}
        r = run("inventory", live, S.old, "--out", os.path.join(d, "check-1.json"))
        fix = printed_fix(r.stdout, live, "ora.ctl")
        self.assertNotIn("ora.unc", "".join(l for l in r.stdout.splitlines() if l.startswith("REFUSED")))
        B = d.replace(os.sep, "/")
        for cmd in fix[:2]:
            self.assertEqual(run_fix(cmd, live, B=B, n="1").returncode, 0, cmd)
        self.assertIn(" -I -c 'import subprocess, sys; ", fix[2])            # values reach git through Python
        before = snapshot([live, wt])
        _arch, _r, _inv, cmds, undo = step6(live, d, follow_it=False)
        for line in cmds + undo["A"] + undo["B"]:                               # every git invocation, on every OS
            self.assertEqual(len(re.findall(r"(?:^|[\s;&|(])git (?:-C |clone --|config --)", line)),
                             line.count(NC + "git "), line)
        follow(cmds)                                                             # --config (last) exits 0
        self.assertEqual({k: raw_values(live, k) for k in want}, want)         # ora.unc: every backslash, in order;
        self.assertEqual([w["locked"] for w in wt_list(live) if norm(w["path"]) == norm(wt)], ["/tmp/lock reason"])
        self.assertEqual(raw_values(live, "ora.ctl"), want["ora.ctl"])          # ora.ctl (R16-03: restored by a
        self.assertNotEqual(run_fix(fix[2], live, B=B, n="1").returncode, 0)    # Step 6 line) not C:/.../Temp/notes
        follow(undo["B"])
        self.assertEqual(snapshot_diff(before, snapshot([live, wt])), [])
        item2 = [p for p in skill_text().split("\n") if p.startswith("2. In Git Bash")][0]
        self.assertIn("Every printed `git` line starts with `MSYS2_ARG_CONV_EXCL='*'`", item2)
        self.assertIn("MSYS2_ARG_CONV_EXCL='*' git config --add", freeze_recipes()[1])   # item 8 puts values back
        if os.name == "nt":                                                      # Git Bash: the prefix is what keeps
            t = os.path.join(d, "t")                                             # the value (off Windows only the
            subprocess.run(["git", "init", "-q", t], check=True, env=ENV)        # text is checked above)
            sh("git -C %s config ora.x /tmp/notes" % shlex.quote(t))
            self.assertNotEqual(git(t, "config", "ora.x"), "/tmp/notes")


UPLOAD = "/opt/git/bin/git-upload-pack"                     # a NAS whose git-upload-pack is not on PATH
NAS = "ssh://nas.invalid/r.git"
DASH = shutil.which("dash")


def fake_ssh(d, purged):
    """A stand-in for ssh (no network; core.sshCommand runs it): it serves purged only when asked for UPLOAD."""
    fake = fwd(os.path.join(d, "fakessh.sh"))
    write(fake, "#!/bin/sh\nfor c; do :; done\ncase \"$c\" in\n  \"%s '/r.git'\") exec git upload-pack \"%s\" ;;\n"
                "  *) echo \"fakessh: $c: not found\" >&2; exit 127 ;;\nesac\n" % (UPLOAD, fwd(purged)))
    os.chmod(fake, 0o755)
    return fake


def ssh_env(d):
    """sandbox_env with ssh allowed (the fake ssh above): (env, the global config file)."""
    env, glob = sandbox_env(d)
    return dict(env, GIT_ALLOW_PROTOCOL="file:ssh"), glob


def git_env(env, repo, *args):
    return subprocess.run(["git", "-C", repo] + list(args), capture_output=True, encoding="utf-8", errors="replace",
                          env=env)


def prefixed_problems(text):
    """Backticked commands in text holding a git or python invocation without MSYS2_ARG_CONV_EXCL='*' first."""
    bad = []
    for cmd in re.findall(r"`([^`]+)`", text):
        gits = len(re.findall(r"(?:^|[\s;&|(!{])git ", cmd))
        if gits != cmd.count(NC + "git ") + cmd.count(NC + "xargs -0 -n 1 git "):
            bad.append(cmd)
        if cmd.count(" -I -c ") != cmd.count(NC + shlex.quote(PYEXE) + " -I -c "):
            bad.append(cmd)
    return bad


CRED_G1 = "!f() { :; }; f"
CRED_U = "!f() { echo username=from-U; echo password=pw-U; }; f"
CRED_G2 = "!f() { echo username=from-G2; echo password=pw-G2; }; f"


def credential_user(env, repo):
    r = subprocess.run(["git", "-C", repo, "credential", "fill"], input="protocol=https\nhost=host.invalid\n\n",
                       capture_output=True, encoding="utf-8", errors="replace", env=dict(env, GIT_TERMINAL_PROMPT="0"))
    return [l for l in r.stdout.splitlines() if l.startswith("username=")]


class Round15FixTest(unittest.TestCase):
    """Round-15 findings (v2.4.9): remote.<lead>.uploadpack carried with `git clone -u`, the remote read as the clone
    reads it (R15-01); a non-UTF-8 control value refused without a printed restore (R15-02); interleaved credential /
    http keys refused, their order checked (R15-03); backslashes carried, printed lines run from a script file
    (R15-04); the interpreter printed with forward slashes (R15-05); every REFUSED fix prefixed, a failed save leaves
    no file (R15-06); test gaps Z03, Z10, Z17, Z18, Z19 (R15-09; Z26 in TagRenameRecipeTest)."""

    # ---- R15-01: remote.<lead>.uploadpack
    def test_r15_01_uploadpack_carried_with_clone_u_step6_config_check_and_undo_b(self):
        d = fresh("r15-01")
        env, glob = ssh_env(d)
        live = S.live(os.path.join(d, "live"))
        git(live, "config", "core.sshCommand", "sh " + fake_ssh(d, S.purged))
        git(live, "config", "ssh.variant", "simple")
        git(live, "config", "remote.origin.uploadpack", UPLOAD)
        git(live, "remote", "set-url", "origin", NAS)
        self.assertEqual(git_env(env, live, "ls-remote", "origin").returncode, 0)        # the checkout reads it
        self.assertNotEqual(git_env(env, live, "ls-remote", NAS).returncode, 0)          # a bare url read does not
        before = snapshot([live])
        r, cmds, undo = step6_env(env, live, d, 1)                              # every line exits 0, --config last
        clone = [l for l in cmds if l.startswith(NC + "git clone ")]
        self.assertEqual(len(clone), 1, cmds)
        self.assertIn(" -u %s %s " % (shlex.quote(UPLOAD), NAS), clone[0])
        self.assertNotIn("uploadpack=", clone[0])                               # git clone ignores the key
        self.assertTrue(cmds[-1].endswith(" --config"))
        self.assertEqual(raw_values(live, "remote.origin.uploadpack"), (UPLOAD + "\0").encode())   # 6.4 sets it
        self.assertEqual(git(live, "rev-parse", "origin/main"), S.new_main)
        follow_env(env, undo["B"])
        self.assertEqual(snapshot_diff(before, snapshot([live])), [])
        self.assertEqual(read(glob), b"")

    def test_r15_01_uploadpack_only_in_main_config_worktree_transport_refusal_then_the_printed_move(self):
        d = fresh("r15-01-wt")
        env, glob = ssh_env(d)
        live = S.live(os.path.join(d, "live"))
        git(live, "config", "core.sshCommand", "sh " + fake_ssh(d, S.purged))
        git(live, "config", "ssh.variant", "simple")
        git(live, "config", "extensions.worktreeConfig", "true")
        git(live, "config", "--worktree", "remote.origin.uploadpack", UPLOAD)
        git(live, "remote", "set-url", "origin", NAS)
        r = run_env(env, "inventory", live, S.old, "--out", os.path.join(d, "inv-1.json"), "--archive",
                    os.path.join(d, "rehome-1"))
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertNotIn("check the URL and the network", r.stdout)             # the checkout reads it by name
        row = [x for x in refused_lines(r.stdout) if "clone line cannot read" in x["problem"]]
        self.assertEqual(len(row), 1, r.stdout)
        self.assertIn("remote.origin.uploadpack (config.worktree of the main worktree", row[0]["fix"])
        fix = printed_fix(r.stdout, live, "clone line cannot read")
        moves = [c for c in fix if "--worktree" in c and "--show-scope" not in c]
        self.assertEqual(len(moves), 2, fix)
        for c in moves:
            self.assertEqual(sh_env(env, c).returncode, 0, c)
        _r, cmds, _undo = step6_env(env, live, d, 2)
        self.assertIn(" -u %s " % shlex.quote(UPLOAD), [l for l in cmds if l.startswith(NC + "git clone ")][0])
        self.assertEqual(git(live, "rev-parse", "origin/main"), S.new_main)
        self.assertEqual(read(glob), b"")

    def test_r15_01_vcs_remote_helper_reached_by_name_on_the_clone_line_and_in_the_inventory_read(self):
        d = fresh("r15-01-vcs")
        env, glob = sandbox_env(d)
        bindir = os.path.join(d, "bin")
        helper = os.path.join(bindir, "git-remote-fakevcs")                      # a remote helper (no network): it
        write(helper, "#!/bin/sh\nwhile read -r line; do\n  case \"$line\" in\n"   # serves the purged repository
                      "    capabilities) printf 'connect\\n\\n' ;;\n"
                      "    'connect git-upload-pack') printf '\\n'; exec git upload-pack \"%s\" ;;\n"
                      "    *) echo \"fakevcs: $line\" >&2; exit 1 ;;\n  esac\ndone\n" % fwd(S.purged))
        os.chmod(helper, 0o755)
        env = dict(env, PATH=bindir + os.pathsep + env["PATH"], GIT_ALLOW_PROTOCOL="file:fakevcs")
        live = S.live(os.path.join(d, "live"))
        git(live, "config", "remote.origin.vcs", "fakevcs")
        git(live, "remote", "set-url", "origin", "https://host.invalid/r.git")
        self.assertEqual(git_env(env, live, "ls-remote", "origin").returncode, 0)        # the checkout reads it
        before = snapshot([live])
        _r, cmds, undo = step6_env(env, live, d, 1)                              # every line exits 0, --config last
        self.assertIn(" --config remote.origin.vcs=fakevcs ", [l for l in cmds if l.startswith(NC + "git clone ")][0])
        self.assertEqual(git(live, "rev-parse", "origin/main"), S.new_main)
        follow_env(env, undo["B"])
        self.assertEqual(snapshot_diff(before, snapshot([live])), [])
        self.assertEqual(read(glob), b"")

    # ---- R15-02: a control-character value that is not valid UTF-8
    def test_r15_02_non_utf8_control_value_refused_saved_byte_for_byte_never_restored_changed(self):
        d = fresh("r15-02")
        live = S.live(os.path.join(d, "live"))
        with open(os.path.join(live, ".git", "config"), "ab") as fh:
            fh.write(b'[ora]\n\tlat = "caf\xe9\\nline2"\n')                     # latin-1 e-acute, then a newline
        orig = raw_values(live, "ora.lat")
        self.assertEqual(orig, b"caf\xe9\nline2\0")
        r = run("inventory", live, S.old, "--out", os.path.join(d, "check-1.json"))
        self.assertEqual(r.returncode, 2, r.stdout)
        line = [l for l in r.stdout.splitlines() if l.startswith("REFUSED ") and "ora.lat" in l]
        self.assertEqual(len(line), 1, r.stdout)
        self.assertIn("not valid UTF-8", line[0])
        fix = printed_fix(r.stdout, live, "ora.lat")
        self.assertFalse([c for c in fix if "import subprocess" in c], fix)    # no printed restore
        self.assertTrue(fix[2:] and all(c.endswith(" --edit") for c in fix[2:]), fix)
        B = d.replace(os.sep, "/")
        for cmd in fix[:2]:
            self.assertEqual(run_fix(cmd, live, B=B, n="1").returncode, 0, cmd)
        files = [f for f in os.listdir(d) if f.startswith("config-1") and f.endswith(".bin")]
        self.assertEqual(len(files), 1, files)
        self.assertEqual(read(os.path.join(d, files[0])), orig)                # every byte saved
        step6(live, d)                                                          # now accepted, every line exits 0
        self.assertEqual(raw_values(live, "ora.lat"), b"")                       # never set to other bytes

    # ---- R15-03: credential / http entries interleaved across their generic and URL-specific keys
    def test_r15_03_interleaved_credential_and_http_keys_refused_regrouped_by_hand_then_carried_in_order(self):
        cases = {"credential": ('[credential]\n\thelper = "%s"\n[credential "https://host.invalid"]\n\thelper = "%s"\n'
                                '[credential]\n\thelper = "%s"\n' % (CRED_G1, CRED_U, CRED_G2),
                                '[credential "https://host.invalid"]\n\thelper = "%s"\n[credential]\n\thelper = "%s"\n'
                                '\thelper = "%s"\n' % (CRED_U, CRED_G1, CRED_G2)),
                 "http": ('[http]\n\textraHeader = X-Fake-A: 1\n[http "https://host.invalid/"]\n\textraHeader = '
                          'X-Fake-U: 1\n[http]\n\textraHeader = X-Fake-B: 1\n',
                          '[http "https://host.invalid/"]\n\textraHeader = X-Fake-U: 1\n[http]\n\textraHeader = '
                          'X-Fake-A: 1\n\textraHeader = X-Fake-B: 1\n')}
        for label, (interleaved, regrouped) in cases.items():
            with self.subTest(case=label):
                d = fresh("r15-03-" + label)
                env, glob = sandbox_env(d)
                live = S.live(os.path.join(d, "live"))
                cfg = os.path.join(live, ".git", "config")
                base = read(cfg)
                write(cfg, base + interleaved.encode())
                if label == "credential":
                    self.assertEqual(credential_user(env, live), ["username=from-U"])
                r = run_env(env, "inventory", live, S.old, "--out", os.path.join(d, "inv-1.json"), "--archive",
                            os.path.join(d, "rehome-1"))
                self.assertEqual(r.returncode, 2, r.stdout)
                rows = [x for x in refused_lines(r.stdout) if "interleave" in x["problem"]]
                self.assertEqual(len(rows), 1, r.stdout)
                self.assertIn("regroup them by hand", rows[0]["fix"])
                self.assertNotIn(BEGIN, r.stdout)
                write(cfg, base + regrouped.encode())                           # the fix, as `git config --edit`
                order = local_config_entries(live)
                _r, cmds, undo = step6_env(env, live, d, 2)                     # --config (last) exits 0
                self.assertEqual(local_config_entries(live), order)              # the same order in the new clone
                if label == "credential":
                    self.assertEqual(credential_user(env, live), ["username=from-U"])
                section = "credential.https://host.invalid" if label == "credential" else "http.https://host.invalid/"
                key = section + (".helper" if label == "credential" else ".extraheader")
                vals = raw_values(live, key)
                git(live, "config", "--remove-section", section)                 # the same values, another order:
                for v in vals.decode().split("\0")[:-1]:                         # the section comes back last
                    git(live, "config", "--add", key, v)
                self.assertNotEqual(local_config_entries(live), order)
                res = sh_env(env, cmds[-1])
                self.assertEqual(res.returncode, 1, res.stdout)
                self.assertIn("credential.* / http.* entries", res.stdout)
                self.assertEqual(read(glob), b"")

    # ---- R15-04: backslashes are carried; the printed lines run from a script file
    def test_r15_04_unc_remote_url_and_double_backslash_value_carried_through_step6_and_item_8(self):
        freeze, unfreeze = freeze_recipes()
        d = fresh("r15-04")
        B = d.replace(os.sep, "/")
        live = S.live(os.path.join(d, "live"))
        unc, val = "\\\\srv\\share\\r.git", "a\\\\b"                             # \\srv\share\r.git and a\\b
        git(live, "remote", "add", "unc", unc)
        git(live, "config", "ora.bs", val)
        git(live, "config", "remote.unc.pushurl", unc)
        want = {k: raw_values(live, k) for k in ("remote.unc.url", "ora.bs", "remote.unc.pushurl")}
        self.assertEqual(want["remote.unc.url"], unc.encode() + b"\0")
        self.assertEqual(want["ora.bs"], b"a\\\\b\0")
        res = sh(freeze.replace("<B>", B).replace("<date>", "2026-12-01"), cwd=live)     # Step 0, as written
        self.assertEqual(res.stdout.strip().splitlines()[-1], "every push URL is frozen", res.stdout + res.stderr)
        _arch, r, _inv, cmds, _undo = step6(live, d)                            # every line exits 0, --config last
        self.assertIn("remote add -- unc %s" % shlex.quote(unc), r.stdout)
        self.assertIn(shlex.quote(val), r.stdout)
        self.assertEqual({k: raw_values(live, k) for k in ("remote.unc.url", "ora.bs")},
                         {k: want[k] for k in ("remote.unc.url", "ora.bs")})
        res = sh(unfreeze.replace("<B>", B), cwd=live)                          # item 8, as written
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(raw_values(live, "remote.unc.pushurl"), want["remote.unc.pushurl"])
        self.assertEqual(raw_values(live, "ora.bs"), want["ora.bs"])
        if os.name == "nt":                                                      # what round 15 tripped over: `sh -c`
            t = os.path.join(d, "t")                                             # from a native program halves `\\`
            subprocess.run(["git", "init", "-q", t], check=True, env=ENV)
            line = NC + "git -C %s config ora.x %s" % (shlex.quote(t), shlex.quote(val))
            subprocess.run([SH, "-c", line], check=True, env=ENV)
            self.assertEqual(raw_values(t, "ora.x"), b"a\\b\0")
            self.assertEqual(sh(line).returncode, 0)                             # a script file keeps it
            self.assertEqual(raw_values(t, "ora.x"), b"a\\\\b\0")

    # ---- R15-05: the interpreter path printed with forward slashes runs under dash
    def test_r15_05_interpreter_printed_with_forward_slashes_restore_and_undo_b_run_under_dash(self):
        d = fresh("r15-05")
        live = S.live(os.path.join(d, "live"))
        git(live, "config", "ora.note", "x\ny")
        orig = raw_values(live, "ora.note")
        r = run("inventory", live, S.old, "--out", os.path.join(d, "check-1.json"))
        fix = printed_fix(r.stdout, live, "ora.note")
        self.assertIn(NC + shlex.quote(PYEXE) + " -I -c ", fix[2])
        self.assertNotIn("\\", PYEXE)
        B = d.replace(os.sep, "/")
        for cmd in fix[:2]:
            self.assertEqual(run_fix(cmd, live, B=B, n="1").returncode, 0, cmd)
        before = snapshot([live])
        _arch, r2, _inv, cmds, undo = step6(live, d)
        for line in r2.stdout.splitlines():
            if " -I " in line and not line.startswith("#"):
                self.assertIn(shlex.quote(PYEXE) + " -I ", line)
        self.assertEqual(raw_values(live, "ora.note"), orig)                    # R16-03: a Step 6 line restored it
        git(live, "config", "--unset-all", "ora.note")                           # the printed restore, under dash:
        shell = DASH or SH                                                       # Ubuntu's sh is dash already
        res = sh(fix[2].replace("<B>", B).replace("<n>", "1"), cwd=live, shell=shell)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(raw_values(live, "ora.note"), orig)
        git(live, "config", "--unset-all", "ora.note")                           # Undo B: the new clone untouched
        for line in undo["B"]:
            if not line.startswith("#"):
                res = sh(line, shell=shell)
                self.assertEqual(res.returncode, 0, (line, res.stdout, res.stderr))
        self.assertEqual(snapshot_diff(before, snapshot([live])), [])

    # ---- R15-06: every REFUSED fix prefixed; a failed save leaves no file the guard trusts
    def test_r15_06_every_refusal_fix_prefixed_and_a_slash_key_saved_unset_restored_exactly(self):
        d = fresh("r15-06")
        live = S.live(os.path.join(d, "live"))
        git(live, "config", "extensions.worktreeConfig", "true")
        wt = os.path.join(d, "wt")
        git(live, "worktree", "add", "-q", "-b", "wt-br", wt, S.new_main)
        write(os.path.join(wt, "dirty.txt"), "untracked\n")
        git(wt, "config", "--worktree", "core.hooksPath", "/x/hooks")
        key = "branch.x=/tmp.description"                                        # a key starting a path after `=`
        git(live, "config", key, "line1\nline2")
        git(live, "config", "include.path", "/x/inc")
        git(live, "config", "remote.pushDefault", "nosuch")
        with open(os.path.join(live, ".git", "config"), "ab") as fh:
            fh.write(b"[ora]\n\tflag\n"                                          # a key without `=`, and interleaved
                     b'[credential]\n\thelper = a\n[credential "https://host.invalid"]\n\thelper = u\n'
                     b"[credential]\n\thelper = b\n")                             # credential sections
        orig = raw_values(live, key)
        r = run("inventory", live, S.old, "--out", os.path.join(d, "check-1.json"))
        self.assertEqual(r.returncode, 2, r.stdout)
        refused = [l for l in r.stdout.splitlines() if l.startswith("REFUSED ")]
        self.assertGreaterEqual(len(refused), 7, refused)
        for l in refused:
            self.assertEqual(prefixed_problems(l), [], l)
        fix = printed_fix(r.stdout, live, key)
        B = d.replace(os.sep, "/")
        nope = dict(ENV, GIT_DIR=os.path.join(d, "no-such-git-dir"))           # the save's git fails
        save = fix[0].replace("<B>", B).replace("<n>", "1")
        self.assertNotEqual(sh(save, cwd=live, env=nope).returncode, 0)
        self.assertEqual([f for f in os.listdir(d) if f.startswith("config-1") and f.endswith(".bin")], [])
        for cmd in fix[:2]:                                                      # run again: it saves now
            self.assertEqual(run_fix(cmd, live, B=B, n="1").returncode, 0, cmd)
        files = [f for f in os.listdir(d) if f.startswith("config-1") and f.endswith(".bin")]
        self.assertEqual(len(files), 1, files)
        self.assertEqual(read(os.path.join(d, files[0])), orig)
        self.assertEqual(raw_values(live, key), b"")
        res = run_fix(fix[2], live, B=B, n="1")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(raw_values(live, key), orig)                            # the same key, the same bytes
        self.assertEqual([k for k in local_config(live) if k.startswith("branch.x=")], [key])

    def test_r15_06_lock_reason_refusal_and_transport_fix_prefixed(self):
        d = fresh("r15-06-lock")
        live = S.live(os.path.join(d, "live"))
        wt = os.path.join(d, "wt")
        git(live, "worktree", "add", "-q", "-b", "wt-br", wt, S.new_main)
        git(live, "worktree", "lock", "--reason", "two\nlines", wt)
        r = run("inventory", live, S.old, "--out", os.path.join(d, "inv-1.json"), "--archive",
                os.path.join(d, "rehome-1"))
        self.assertEqual(r.returncode, 2, r.stdout)
        line = [l for l in r.stdout.splitlines() if l.startswith("REFUSED: printed command")]
        self.assertEqual(len(line), 1, r.stdout)
        self.assertEqual(prefixed_problems(line[0]), [], line[0])

    # ---- R15-09: Z03, Z10 (the inventory read), Z17/Z18 (save-file names), Z19 (main-worktree move lines)
    def test_r15_09_z03_multi_valued_insteadof_second_value_reaches_the_remote(self):
        d = fresh("r15-09-z03")
        env, glob = sandbox_env(d)
        live = S.live(os.path.join(d, "live"))
        base = fwd(os.path.dirname(os.path.abspath(S.purged))) + "/"
        key = "url.%s.insteadOf" % base
        git(live, "config", "--add", key, "otherproto::")
        git(live, "config", "--add", key, "fakeproto::")
        git(live, "remote", "set-url", "origin", "fakeproto::purged.git")
        self.assertEqual(git(live, "ls-remote", "--get-url", "origin"), base + "purged.git")
        step6_env(env, live, d, 1)                                               # inventory exit 0, every line
        self.assertEqual(git(live, "rev-parse", "origin/main"), S.new_main)
        self.assertEqual(read(glob), b"")

    def test_r15_09_z10_clone_url_only_the_local_transport_keys_reach(self):
        d = fresh("r15-09-z10")
        env, glob = sandbox_env(d)
        live = S.live(os.path.join(d, "live"))                                   # origin: the purged path
        base = fwd(os.path.dirname(os.path.abspath(S.purged))) + "/"
        git(live, "config", "url.%s.insteadOf" % base, "fakeproto::")
        step6_env(env, live, d, 1, ("--clone-url", "fakeproto::purged.git"))
        self.assertEqual(git(live, "rev-parse", "origin/main"), S.new_main)
        self.assertEqual(read(glob), b"")

    def test_r15_09_z17_z18_one_key_in_local_main_and_linked_config_worktree_three_files_each_restored(self):
        d = fresh("r15-09-z17")
        live = S.live(os.path.join(d, "live"))
        git(live, "config", "extensions.worktreeConfig", "true")
        wt = os.path.join(d, "wt")
        git(live, "worktree", "add", "-q", "-b", "wt-br", wt, S.new_main)
        git(live, "config", "--add", "ora.one", "a\nb")
        git(live, "config", "--worktree", "--add", "ora.one", "w\nx")             # main config.worktree: same folder
        git(wt, "config", "--worktree", "--add", "ora.one", "y\rz")               # linked: same scope
        orig = {"local": raw_values(live, "ora.one"), "main": raw_values(live, "ora.one", "--worktree"),
                "wt": raw_values(wt, "ora.one", "--worktree")}
        r = run("inventory", live, S.old, "--out", os.path.join(d, "check-1.json"))
        self.assertEqual(r.returncode, 2, r.stdout)
        fixes = {"local": (live, printed_fix(r.stdout, live, "local config ora.one")),
                 "main": (live, printed_fix(r.stdout, live, "worktree config ora.one")),
                 "wt": (wt, printed_fix(r.stdout, wt, "worktree config ora.one"))}
        names = {s: re.search(r"<B>/config-<n>-[0-9a-f]+\.bin", f[0]).group(0) for s, (_w, f) in fixes.items()}
        self.assertEqual(len(set(names.values())), 3, names)                    # scope and folder both name it
        B = d.replace(os.sep, "/")
        for s, (where, fix) in fixes.items():
            for cmd in fix[:2]:
                self.assertEqual(run_fix(cmd, where, B=B, n="1").returncode, 0, (s, cmd))
        step6(live, d)                                                          # R16-03: its lines restore all three
        for s, (where, fix) in fixes.items():
            self.assertNotEqual(run_fix(fix[2], where, B=B, n="1").returncode, 0, (s, fix[2]))   # set already
        self.assertEqual({"local": raw_values(live, "ora.one"), "main": raw_values(live, "ora.one", "--worktree"),
                          "wt": raw_values(wt, "ora.one", "--worktree")}, orig)

    def test_r15_09_z19_main_worktree_move_lines_prefixed_and_a_slash_value_moved_exactly(self):
        d = fresh("r15-09-z19")
        env, glob = sandbox_env(d)
        live = S.live(os.path.join(d, "live"))
        base = fwd(os.path.dirname(os.path.abspath(S.purged))) + "/"
        git(live, "config", "extensions.worktreeConfig", "true")
        git(live, "config", "--worktree", "url.%s.insteadOf" % base, "/srv/fake-0157/")
        git(live, "remote", "set-url", "origin", "/srv/fake-0157/purged.git")
        r = run_env(env, "inventory", live, S.old, "--out", os.path.join(d, "inv-1.json"), "--archive",
                    os.path.join(d, "rehome-1"))
        self.assertEqual(r.returncode, 2, r.stdout)
        fix = printed_fix(r.stdout, live, "clone line cannot read")
        moves = [c for c in fix if "--worktree" in c and "--show-scope" not in c]
        self.assertEqual(len(moves), 2, fix)
        self.assertEqual(prefixed_problems(" ".join("`%s`" % c for c in fix)), [], fix)
        for c in moves:
            self.assertEqual(sh_env(env, c).returncode, 0, c)
        self.assertEqual(raw_values(live, "url.%s.insteadOf" % base), b"/srv/fake-0157/\0")
        self.assertEqual(read(glob), b"")


CRED_FROM = "!f() { echo username=from-%s; echo password=pw-%s; }; f"


def cfg_append(repo, data):
    with open(os.path.join(repo, ".git", "config"), "ab") as fh:
        fh.write(data)


def wt_config_path(wt):
    return git(wt, "rev-parse", "--path-format=absolute", "--git-path", "config.worktree")


def urlmatch(repo, section, url):
    """What git reads for every variable of section at url (`git config --get-urlmatch`), as lines."""
    return subprocess.run(["git", "-C", repo, "config", "--get-urlmatch", section, url], capture_output=True,
                          encoding="utf-8", errors="replace", env=ENV).stdout.splitlines()


def get_all(repo, key):
    return subprocess.run(["git", "-C", repo, "config", "--get-all", key], capture_output=True, encoding="utf-8",
                          errors="replace", env=ENV).stdout.splitlines()


class Round16FixTest(unittest.TestCase):
    """Round-16 findings (v2.4.10): the config check compares each credential.* / http.* variable's order, and
    inventory refuses every layout whose order the printed lines would change, by where git writes each entry (R16-01);
    the printed lines run in Git Bash's bash on Windows, the restore takes its key from the save's record (R16-02); a
    pending restore is carried through Step 6, the unset line ends once the key is unset (R16-03); a key or value that
    is not valid UTF-8 refused by name (R16-04); a lead remote name holding `=` refused (R16-05); test gaps N01, N10,
    N16, N17 (R16-07)."""

    # ---- R16-01: layouts v2.4.8 carried (and v2.4.9 false-failed at the last line) pass every line
    V248_LAYOUTS = {
        "gitcfg": None,                                                          # two `git config` commands (below)
        "xvar": b"[http]\n\textraHeader = X-Fake-A: 1\n[credential]\n\thelper = cache\n[http]\n"
                b"\textraHeader = X-Fake-B: 2\n",
        "before": b'[http "https://h.invalid/?a=b"]\n\tsslVerify = false\n[credential]\n\thelper = cache\n',
        "after": b'[credential]\n\thelper = cache\n[http "https://h.invalid/?a=b"]\n\tsslVerify = false\n',
        "p3a-http": b'[http]\n\textraHeader = "X-Fake-A: 1"\n\tsslVerify = true\n\textraHeader = "X-Fake-B: 2"\n',
        "p3a-cred": b'[credential]\n\thelper = \n[credential "https://host.invalid"]\n\tusername = u123457\n'
                    b'[credential]\n\thelper = "!f() { :; }; f"\n',
        "http-cred-http": b"[http]\n\tsslVerify = true\n[credential]\n\thelper = a\n[http]\n\tpostBuffer = 1048576\n",
        "http-url-http": b'[http]\n\tsslVerify = true\n[http "https://host.invalid/"]\n\textraHeader = X-Fake: 1\n'
                         b"[http]\n\tpostBuffer = 1048576\n",
    }

    def test_r16_01_layouts_v248_carried_pass_inventory_and_every_line_and_git_reads_the_same(self):
        for label, data in self.V248_LAYOUTS.items():
            with self.subTest(case=label):
                d = fresh("r16-01-" + label)
                live = S.live(os.path.join(d, "live"))
                if data is None:
                    git(live, "config", "http.https://h.invalid/?a=b.sslVerify", "false")
                    git(live, "config", "credential.helper", "cache")
                else:
                    cfg_append(live, data)
                reads = {u: (urlmatch(live, "http", u), urlmatch(live, "credential", u))
                         for u in ("https://h.invalid/?a=b", "https://host.invalid/")}
                values = {k: get_all(live, k) for k in ("http.extraheader", "credential.helper")}
                arch, _r, _inv, cmds, _undo = step6(live, d)                    # inventory exit 0, every line exits 0
                self.assertTrue(cmds[-1].endswith(" --config"), cmds[-1])
                self.assertEqual({u: (urlmatch(live, "http", u), urlmatch(live, "credential", u)) for u in reads},
                                 reads)
                self.assertEqual({k: get_all(live, k) for k in values}, values)
                self.assertEqual(urlmatch(os.path.join(arch, "repo"), "http", "https://host.invalid/"),
                                 reads["https://host.invalid/"][0])
                if label == "xvar":                                              # a real reorder of one variable
                    git(live, "config", "--unset-all", "http.extraheader")
                    git(live, "config", "--add", "http.extraheader", "X-Fake-B: 2")
                    git(live, "config", "--add", "http.extraheader", "X-Fake-A: 1")
                    res = sh(cmds[-1])
                    self.assertEqual(res.returncode, 1, res.stdout)
                    self.assertIn("credential.* / http.* entries of http.*extraheader", res.stdout)

    def test_r16_01_a_section_written_first_that_the_file_holds_later_refused_by_inventory_then_carried(self):
        d = fresh("r16-01-section")
        env, glob = sandbox_env(d)
        live = S.live(os.path.join(d, "live"))
        cfg = os.path.join(live, ".git", "config")
        base = read(cfg)
        layout = ('[credential "https://host.invalid"]\n\tuseHttpPath = false\n[credential]\n\thelper = "%s"\n'
                  '[credential "https://host.invalid"]\n\thelper = "%s"\n' % (CRED_FROM % ("G", "G"),
                                                                             CRED_FROM % ("U", "U")))
        write(cfg, base + layout.encode())
        self.assertEqual(credential_user(env, live), ["username=from-G"])        # the generic helper comes first
        t = os.path.join(d, "as-written")                                        # what the printed lines would write:
        subprocess.run(["git", "init", "-q", t], check=True, env=ENV)            # the URL section first, both helpers
        for k, v in (("credential.https://host.invalid.usehttppath", "false"),     # of it before the generic one
                     ("credential.helper", CRED_FROM % ("G", "G")),
                     ("credential.https://host.invalid.helper", CRED_FROM % ("U", "U"))):
            git(t, "config", "--add", k, v)
        self.assertEqual(credential_user(env, t), ["username=from-U"])           # another helper answers
        r = run_env(env, "inventory", live, S.old, "--out", os.path.join(d, "inv-1.json"), "--archive",
                    os.path.join(d, "rehome-1"))
        self.assertEqual(r.returncode, 2, r.stdout)
        rows = [x for x in refused_lines(r.stdout) if "another order" in x["problem"]]
        self.assertEqual(len(rows), 1, r.stdout)
        self.assertIn("credential.*helper", rows[0]["problem"])
        self.assertIn("each section's keys in one block", rows[0]["fix"])
        regrouped = ('[credential]\n\thelper = "%s"\n[credential "https://host.invalid"]\n\tuseHttpPath = false\n'
                     '\thelper = "%s"\n' % (CRED_FROM % ("G", "G"), CRED_FROM % ("U", "U")))
        write(cfg, base + regrouped.encode())                                   # the fix, as `git config --edit`
        self.assertEqual(credential_user(env, live), ["username=from-G"])        # the same result
        _r, cmds, _undo = step6_env(env, live, d, 2)                            # every line, --config last, exit 0
        self.assertEqual(credential_user(env, live), ["username=from-G"])
        self.assertEqual(read(glob), b"")

    def test_r16_01_unit_written_order_models_git_and_order_refusals_per_variable(self):
        mod = load_module()
        printed = [["credential.https://x.username", ["u"]], ["credential.helper", ["a", "b"]],
                   ["credential.https://x.helper", ["u2"]]]
        self.assertEqual(mod.written_order(printed), [["credential.https://x.username", "u"],
                                                      ["credential.https://x.helper", "u2"],
                                                      ["credential.helper", "a"], ["credential.helper", "b"]])
        d = fresh("r16-01-unit")
        t = os.path.join(d, "t")
        subprocess.run(["git", "init", "-q", t], check=True, env=ENV)
        for k, values in printed:                                                # git writes them exactly so
            for i, v in enumerate(values):
                git(t, "config", "--replace-all" if i == 0 else "--add", k, v)
        self.assertEqual([list(e) for e in local_config_entries(t)], mod.written_order(printed))
        entries = [["http.sslverify", "true"], ["credential.helper", "a"], ["http.postbuffer", "1"]]
        self.assertEqual(mod.order_refusals(t, "local", entries, [["http.sslverify", ["true"]],
                                                                    ["http.postbuffer", ["1"]],
                                                                    ["credential.helper", ["a"]]]), [])

    # ---- R16-02: the restore takes the key from the save's record; Windows dash converts, bash does not
    def test_r16_02_restore_refuses_a_key_the_record_does_not_name_and_restores_exactly_in_bash(self):
        d = fresh("r16-02")
        live = S.live(os.path.join(d, "live"))
        key = "branch.x=/tmp.description"
        git(live, "config", key, "line1\nline2")
        orig = raw_values(live, key)
        r = run("inventory", live, S.old, "--out", os.path.join(d, "check-1.json"))
        fix = printed_fix(r.stdout, live, key)
        B = d.replace(os.sep, "/")
        for cmd in fix[:2]:
            self.assertEqual(run_fix(cmd, live, B=B, n="1").returncode, 0, cmd)
        files = [f for f in os.listdir(d) if f.startswith("config-1") and f.endswith(".bin")]
        self.assertEqual(len(files), 1, files)
        self.assertEqual(read(os.path.join(d, files[0] + ".key")), ("--local\n" + key).encode())
        other = "branch.x=C:/Program Files/Git/tmp.description"                  # what dash hands a native program
        res = run_fix(fix[2].replace(shlex.quote(key), shlex.quote(other)), live, B=B, n="1")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("records another key", res.stderr)
        self.assertEqual([k for k in local_config(live) if k.startswith("branch.x=")], [])   # nothing written
        if os.name == "nt" and DASH:                                             # Git for Windows' dash: refused
            res = sh(fix[2].replace("<B>", B).replace("<n>", "1"), cwd=live, shell=DASH)
            self.assertNotEqual(res.returncode, 0, res.stdout)
            self.assertEqual([k for k in local_config(live) if k.startswith("branch.x=")], [])
        res = run_fix(fix[2], live, B=B, n="1")                                  # bash (Git Bash's sh): exact
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(raw_values(live, key), orig)
        self.assertEqual([k for k in local_config(live) if k.startswith("branch.x=")], [key])
        text = skill_text()
        self.assertNotIn("in Git Bash and in `dash` alike", text)
        self.assertIn("Git Bash's `bash`", text)

    # ---- R16-03: a pending restore carried through Step 6
    def test_r16_03_saves_listed_by_every_inventory_run_restored_by_step6_lines_and_checked(self):
        d = fresh("r16-03")
        live = S.live(os.path.join(d, "live"))
        git(live, "config", "extensions.worktreeConfig", "true")
        wt = os.path.join(d, "wt")
        git(live, "worktree", "add", "-q", "-b", "wt-br", wt, S.new_main)
        git(live, "config", "ora.note", "x\ny")
        git(wt, "config", "--worktree", "ora.wnote", "w\rz")
        orig = {"local": raw_values(live, "ora.note"), "wt": raw_values(wt, "ora.wnote", "--worktree")}
        other = S.live(os.path.join(d, "other"))                                 # another clone's save, same <B>
        git(other, "config", "ora.note", "o\np")
        r = run("inventory", live, S.old, "--out", os.path.join(d, "check-1.json"))
        B = d.replace(os.sep, "/")
        fixes = [(live, printed_fix(r.stdout, live, "ora.note")), (wt, printed_fix(r.stdout, wt, "ora.wnote"))]
        r2 = run("inventory", other, S.old, "--out", os.path.join(d, "check-9.json"))
        fixes.append((other, printed_fix(r2.stdout, other, "ora.note")))
        for where, fix in fixes:
            for cmd in fix[:2]:
                self.assertEqual(run_fix(cmd, where, B=B, n="1").returncode, 0, cmd)
        again = run_fix(fixes[0][1][1], live, B=B, n="1")                        # the unset line once more: done
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertIn("unset already: the save is done", again.stdout)
        self.assertNotIn("move it aside", again.stderr)
        tag = load_module().control_file("ora.note", "local", live).rsplit("-", 1)[1]     # the same save again under
        for ext in ("", ".key"):                                                 # another <n>: restored once
            shutil.copy(os.path.join(d, "config-1-" + tag + ext), os.path.join(d, "config-2-" + tag + ext))
        for n in (1, 2):                                                         # every run lists them (a re-run with
            r = run("inventory", live, S.old, "--out", os.path.join(d, "inv-%d.json" % n), "--archive",   # the same
                    os.path.join(d, "rehome-%d" % n))                            # <n> overwrote a tee'd output)
            self.assertEqual(r.returncode, 0, r.stdout)
            self.assertEqual(len([l for l in r.stdout.splitlines() if l.startswith("saved control-character key")]),
                             2, r.stdout)
            self.assertIn("restored once", r.stdout)
        cmds = block(r.stdout, BEGIN, UNDO_A)
        restores = [i for i, c in enumerate(cmds) if c.startswith("(cd ") and "import subprocess" in c]
        self.assertEqual(len(restores), 2, cmds)
        self.assertEqual(max(restores), len(cmds) - 2)                           # right before the config check
        follow([c for i, c in enumerate(cmds[:-1]) if i not in restores])        # every line but the restores
        res = sh(cmds[-1])
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertIn("ora.note: still unset; its save file", res.stdout)
        follow([cmds[i] for i in restores] + [cmds[-1]])                         # the restores, then the check: exit 0
        self.assertEqual({"local": raw_values(live, "ora.note"), "wt": raw_values(wt, "ora.wnote", "--worktree")},
                         orig)

    def test_r16_03_a_save_without_its_record_refused_and_the_printed_record_line_works(self):
        d = fresh("r16-03-rec")
        live = S.live(os.path.join(d, "live"))
        git(live, "config", "ora.note", "x\ny")
        r = run("inventory", live, S.old, "--out", os.path.join(d, "check-1.json"))
        B = d.replace(os.sep, "/")
        fix = printed_fix(r.stdout, live, "ora.note")
        for cmd in fix[:2]:
            self.assertEqual(run_fix(cmd, live, B=B, n="1").returncode, 0, cmd)
        rec = [f for f in os.listdir(d) if f.endswith(".bin.key")][0]
        os.rename(os.path.join(d, rec), os.path.join(d, "record-aside"))         # a save written before v2.4.10
        r = run("inventory", live, S.old, "--out", os.path.join(d, "inv-1.json"), "--archive",
                os.path.join(d, "rehome-1"))
        self.assertEqual(r.returncode, 2, r.stdout)
        row = [x for x in refused_lines(r.stdout) if "has no record of its key" in x["problem"]]
        self.assertEqual(len(row), 1, r.stdout)
        cmd = re.findall(r"`([^`]+)`", row[0]["fix"])[0]
        res = run_fix(cmd.replace("<--local or --worktree>", "--local"), live,
                      file=os.path.join(d, rec[:-len(".key")]).replace(os.sep, "/"), key="ora.note")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(read(os.path.join(d, rec)), b"--local\nora.note")
        _arch, _r, _inv, _cmds, _undo = step6(live, d)                           # restored by its Step 6 line
        self.assertEqual(raw_values(live, "ora.note"), b"x\ny\0")

    # ---- R16-04: a key or value that is not valid UTF-8
    def test_r16_04_non_utf8_value_without_a_control_character_refused_by_name_saved_typed_back_by_hand(self):
        d = fresh("r16-04-val")
        live = S.live(os.path.join(d, "live"))
        cfg_append(live, b"[ora]\n\tlat = caf\xe9\n")
        orig = raw_values(live, "ora.lat")
        r = run("inventory", live, S.old, "--out", os.path.join(d, "check-1.json"))   # strict UTF-8 output
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertNotIn("output line", r.stdout)
        line = [l for l in r.stdout.splitlines() if l.startswith("REFUSED ") and "ora.lat" in l]
        self.assertEqual(len(line), 1, r.stdout)
        self.assertIn("not valid UTF-8", line[0])
        fix = printed_fix(r.stdout, live, "ora.lat")
        self.assertFalse([c for c in fix if "import subprocess" in c], fix)
        B = d.replace(os.sep, "/")
        for cmd in fix[:2]:
            self.assertEqual(run_fix(cmd, live, B=B, n="1").returncode, 0, cmd)
        files = [f for f in os.listdir(d) if f.startswith("config-1") and f.endswith(".bin")]
        self.assertEqual(read(os.path.join(d, files[0])), orig)
        _arch, r2, _inv, cmds, _undo = step6(live, d)                           # every line exits 0, key unset
        self.assertIn("not valid UTF-8: type it back by hand after Step 6", r2.stdout)
        self.assertEqual(raw_values(live, "ora.lat"), b"")
        cfg_append(live, b"[ora]\n\tlat = caf\xe9\n")                             # typed back by hand: still accepted
        res = sh(cmds[-1])
        self.assertEqual(res.returncode, 0, res.stdout)

    def test_r16_04_non_utf8_key_refused_with_a_fix_that_never_names_it(self):
        for label, data in (("plain", b'[ora "caf\xe9"]\n\tnote = x\n'),
                            ("control", b'[ora "caf\xe9"]\n\tnote = "x\\ny"\n')):
            with self.subTest(case=label):
                d = fresh("r16-04-key-" + label)
                live = S.live(os.path.join(d, "live"))
                cfg = os.path.join(live, ".git", "config")
                base = read(cfg)
                write(cfg, base + data)
                r = run("inventory", live, S.old, "--out", os.path.join(d, "check-1.json"))   # strict UTF-8 output
                self.assertEqual(r.returncode, 2, r.stdout)
                self.assertNotIn("output line", r.stdout)
                row = [x for x in refused_lines(r.stdout) if "local config ora.caf" in x["problem"]]
                self.assertEqual(len(row), 1, r.stdout)
                self.assertIn('[ora "caf\\xe9"]', row[0]["fix"])
                self.assertEqual(prefixed_problems(row[0]["fix"]), [], row[0]["fix"])
                cp = re.findall(r"`([^`]+)`", row[0]["fix"])[0]
                B = d.replace(os.sep, "/")
                self.assertEqual(run_fix(cp, live, B=B, n="1").returncode, 0, cp)
                copies = [f for f in os.listdir(d) if f.startswith("config-1") and f.endswith(".conf")]
                self.assertEqual(len(copies), 1, copies)
                self.assertEqual(read(os.path.join(d, copies[0])), base + data)
                write(cfg, base)                                                 # the edit: its entries deleted
                self.assertEqual(run_fix(cp, live, B=B, n="1").returncode, 0)    # never overwrites the copy
                self.assertEqual(read(os.path.join(d, copies[0])), base + data)
                step6(live, d)                                                   # now accepted, every line exits 0

    # ---- R16-05: a lead remote whose name holds `=`
    def test_r16_05_lead_remote_name_with_equals_refused_up_front_and_the_rename_fix_works(self):
        d = fresh("r16-05")
        live = S.live(os.path.join(d, "live"))
        git(live, "remote", "rename", "origin", "up=1")
        r = run("inventory", live, S.old, "--out", os.path.join(d, "inv-1.json"), "--archive",
                os.path.join(d, "rehome-1"), "--clone-url", S.purged)
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertNotIn("cannot read", r.stdout)
        fix = [c for c in printed_fix(r.stdout, live, "its name holds `=`") if "remote rename" in c]
        self.assertEqual(fix, [NC + "git remote rename -- %s <new>" % shlex.quote("up=1")])
        self.assertEqual(run_fix(fix[0], live, new="up1").returncode, 0)
        _arch, _r, _inv, cmds, _undo = step6(live, d)                           # every line exits 0, --config last
        self.assertIn("--origin up1 ", [c for c in cmds if c.startswith(NC + "git clone ")][0])
        self.assertEqual(git(live, "rev-parse", "up1/main"), S.new_main)

    # ---- R16-06: text
    def test_r16_06_texts_match_the_code(self):
        text = skill_text()
        self.assertNotIn("a failed save leaves no file", text)
        self.assertNotIn("Every printed git and python invocation", load_module().__doc__)
        self.assertNotIn("`sh -c`) and then", __doc__)

    # ---- R16-07: test gaps N01, N10, N16, N17 (test-validity round 16)
    def test_r16_07_n01_two_uploadpack_values_clone_u_takes_the_first(self):
        d = fresh("r16-07-n01")
        env, glob = ssh_env(d)
        live = S.live(os.path.join(d, "live"))
        git(live, "config", "core.sshCommand", "sh " + fake_ssh(d, S.purged))
        git(live, "config", "ssh.variant", "simple")
        bogus = "/opt/nope-0157/git-upload-pack"
        git(live, "config", "--add", "remote.origin.uploadpack", UPLOAD)
        git(live, "config", "--add", "remote.origin.uploadpack", bogus)
        git(live, "remote", "set-url", "origin", NAS)
        self.assertEqual(git_env(env, live, "ls-remote", "origin").returncode, 0)        # git uses the first value
        _r, cmds, _undo = step6_env(env, live, d, 1)
        clone = [l for l in cmds if l.startswith(NC + "git clone ")]
        self.assertIn(" -u %s %s " % (shlex.quote(UPLOAD), NAS), clone[0])
        self.assertEqual(raw_values(live, "remote.origin.uploadpack"), (UPLOAD + "\0" + bogus + "\0").encode())
        self.assertEqual(read(glob), b"")

    def test_r16_07_n10_multi_valued_control_key_utf8_checked_on_every_value(self):
        cases = {"cp1252-first": b'[ora]\n\tmix = "caf\xe9\\nA"\n\tmix = "ok\\nB"\n',
                 "surrogate-first": b'[ora]\n\tmix = "s\xed\xa0\x80\\nA"\n\tmix = "ok\\nB"\n'}
        for label, data in cases.items():
            with self.subTest(case=label):
                d = fresh("r16-07-n10-" + label)
                live = S.live(os.path.join(d, "live"))
                cfg_append(live, data)
                orig = raw_values(live, "ora.mix")
                r = run("inventory", live, S.old, "--out", os.path.join(d, "check-1.json"))
                self.assertEqual(r.returncode, 2, r.stdout)
                line = [l for l in r.stdout.splitlines() if l.startswith("REFUSED ") and "ora.mix" in l]
                self.assertEqual(len(line), 1, r.stdout)
                self.assertIn("not valid UTF-8", line[0])
                fix = printed_fix(r.stdout, live, "ora.mix")
                self.assertFalse([c for c in fix if "import subprocess" in c], fix)
                self.assertEqual(prefixed_problems(line[0]), [], line[0])
                B = d.replace(os.sep, "/")
                for cmd in fix[:2]:
                    self.assertEqual(run_fix(cmd, live, B=B, n="1").returncode, 0, cmd)
                files = [f for f in os.listdir(d) if f.startswith("config-1") and f.endswith(".bin")]
                self.assertEqual(len(files), 1, files)
                self.assertEqual(read(os.path.join(d, files[0])), orig)
                self.assertEqual(raw_values(live, "ora.mix"), b"")

    def test_r16_07_n17_interleaved_credential_in_a_kept_worktree_config_worktree_refused(self):
        d = fresh("r16-07-n17")
        live = S.live(os.path.join(d, "live"))
        git(live, "config", "extensions.worktreeConfig", "true")
        wt = os.path.join(d, "wt")
        git(live, "worktree", "add", "-q", "-b", "wt-br", wt, S.new_main)
        write(wt_config_path(wt), b'[credential]\n\thelper = a\n[credential "https://host.invalid"]\n\thelper = u\n'
                                  b'[credential]\n\thelper = b\n')
        r = run("inventory", live, S.old, "--out", os.path.join(d, "check-1.json"))
        self.assertEqual(r.returncode, 2, r.stdout)
        rows = [x for x in refused_lines(r.stdout) if "interleave" in x["problem"]]
        self.assertEqual(len(rows), 1, r.stdout)
        self.assertEqual(norm(rows[0]["path"]), norm(wt))

    def test_r16_07_n16_kept_worktree_credential_order_checked_by_the_config_check(self):
        d = fresh("r16-07-n16")
        live = S.live(os.path.join(d, "live"))
        git(live, "config", "extensions.worktreeConfig", "true")
        wt = os.path.join(d, "wt")
        git(live, "worktree", "add", "-q", "-b", "wt-br", wt, S.new_main)
        write(wt_config_path(wt), b'[credential "https://host.invalid"]\n\thelper = u\n[credential]\n\thelper = a\n'
                                  b'\thelper = b\n')
        order = local_config_entries(wt, "--worktree")
        _arch, _r, _inv, cmds, _undo = step6(live, d)                            # every line exits 0, --config last
        self.assertTrue(cmds[-1].endswith(" --config"), cmds[-1])
        self.assertEqual(local_config_entries(wt, "--worktree"), order)
        sec, key = "credential.https://host.invalid", "credential.https://host.invalid.helper"
        git(wt, "config", "--worktree", "--remove-section", sec)                 # same values, other order
        git(wt, "config", "--worktree", "--add", key, "u")
        self.assertNotEqual(local_config_entries(wt, "--worktree"), order)
        res = sh(cmds[-1])
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("credential.* / http.* entries", res.stdout)


def local_config_entries(repo, scope="--local"):
    """[(key, value)] of the config file in file order (every entry, credential.* and http.* included)."""
    out = subprocess.run(["git", "-C", repo, "config", scope, "--list", "-z"], capture_output=True,
                         env=ENV).stdout.decode("utf-8", "surrogateescape")
    return [tuple(e.split("\n", 1)) for e in out.split("\0") if e and (e.startswith("credential.") or
                                                                      e.startswith("http."))]


def skill_text():
    with open(SKILL_MD, encoding="utf-8") as fh:
        return fh.read()


class Round13SkillTextTest(unittest.TestCase):
    """R13-05..R13-08: SKILL.md text."""

    def test_r13_06_item_5_ora_skills_list_names_what_inventory_lists(self):
        item5 = [p for p in skill_text().split("\n") if p.startswith("5. Ignored files")]
        self.assertEqual(len(item5), 1)
        orask = item5[0][item5[0].index("In ora-skills"):item5[0].index("In `~/.claude`")]
        named = re.findall(r"`([^`]+)`", orask)
        self.assertEqual(sorted(named), sorted(["_staging/", "tools/real-identifiers.local.json",
                                                ".claude/settings.local.json"]))
        d = fresh("r13-06")
        live = S.live(os.path.join(d, "live"))
        write(os.path.join(live, ".claude", "keep.md"), "tracked\n")              # as in ora-skills: both folders
        write(os.path.join(live, "tools", "t.py"), "tracked\n")                  # hold tracked files
        git(live, "add", "-A")
        git(live, "commit", "-q", "-m", "tracked .claude and tools folders")
        excludes = os.path.join(d, "global-excludes").replace(os.sep, "/")
        write(excludes, ".claude/settings.local.json\n")                        # the user's global excludes
        env = env_with_global(os.path.join(d, "global.gitconfig"))
        self.assertEqual(sh_env(env, "git config --global core.excludesFile %s" % shlex.quote(excludes)).returncode, 0)
        write(os.path.join(live, ".git", "info", "exclude"), "_staging/\ntools/*.local.json\n")
        for rel in ("_staging/PENDING_REIMPORT.md", "tools/real-identifiers.local.json", ".claude/settings.local.json"):
            write(os.path.join(live, rel), "fixture\n")
        r = run_env(env, "inventory", live, S.old, "--out", os.path.join(d, "inv.json"))
        self.assertEqual(r.returncode, 0, r.stdout)
        with open(os.path.join(d, "inv.json"), encoding="utf-8") as fh:
            listed = [w for w in json.load(fh)["worktrees"] if w["main"]][0]["ignored"]
        self.assertEqual(sorted(listed), sorted(named))
        self.assertNotIn(".claude/", listed)                                     # the file, never the folder

    def test_r13_07_header_version_is_the_top_changelog_version(self):
        md = skill_text()
        head = re.search(r"^# Git history purge \(v([0-9.]+)\)$", md, re.M)
        top = re.search(r"^## Changelog\n- v([0-9.]+) ", md, re.M)
        self.assertTrue(head and top, "header or changelog not found")
        self.assertEqual(head.group(1), top.group(1))
        self.assertEqual(head.group(1), "2.4.10")
        entry = md[top.start():].split("\n")[1]
        self.assertLessEqual(len(entry), 820, len(entry))

    def test_r13_08_clone_url_default_documented_as_the_code_picks_it(self):
        mod = load_module()
        self.assertEqual(mod.lead_remote({"remotes": [["remote.up.url", "u"], ["remote.origin.url", "o"]]}), "origin")
        self.assertEqual(mod.lead_remote({"remotes": [["remote.up.url", "u"], ["remote.fork.url", "f"]]}), "up")
        r = run("inventory", "--help")
        self.assertEqual(r.returncode, 0)
        flat = " ".join(r.stdout.split())
        self.assertIn("default: the first url of origin, or of the first remote when there is no origin", flat)
        item2 = [p for p in skill_text().split("\n") if p.startswith("2. In Git Bash")][0]
        self.assertIn("defaults to the FIRST url of `origin`, or of the first remote when there is no `origin`", item2)
        self.assertNotIn("defaults to the FIRST `remote.origin.url` entry", item2)


class TagRenameRecipeTest(unittest.TestCase):
    """R7-07 (D12/D14/D15): SKILL.md Step 3's tag-rename block, run as written."""

    def test_tag_rename_block_leaves_no_old_tag_object(self):
        blocks = [b for b in skill_blocks() if "tag -a <new>" in b]
        self.assertEqual(len(blocks), 1, skill_blocks())
        d = fresh("tag-rename")
        src = os.path.join(d, "src")
        subprocess.run(["git", "init", "-q", "-b", "main", src], check=True, env=ENV)
        git(src, "commit", "-q", "--allow-empty", "-m", "c0")
        git(src, "tag", "-a", "v-123457", "-m", "release notes\n\nsecond line")
        work = os.path.join(d, "work.git")
        subprocess.run(["git", "clone", "-q", "--mirror", src, work], check=True, env=ENV)
        old_obj, peeled = git(work, "rev-parse", "v-123457"), git(work, "rev-parse", "v-123457^{}")
        msg = git(work, "tag", "-l", "--format=%(contents)", "v-123457")
        script = blocks[0].replace("<B>", d.replace(os.sep, "/")).replace("<old>", "v-123457").replace("<new>", "v-x")
        res = sh(script)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertFalse(exists(work, old_obj))                                 # the old tag object is gone
        self.assertEqual(git(work, "cat-file", "-t", "v-x"), "tag")             # annotated, not lightweight
        self.assertEqual(git(work, "rev-parse", "v-x^{}"), peeled)
        self.assertEqual(git(work, "tag", "-l", "--format=%(contents)", "v-x"), msg)
        self.assertEqual(git(work, "tag", "-l"), "v-x")

    def test_r13_05_tag_rename_keeps_hash_lines_and_blank_lines_byte_for_byte(self):
        blocks = [b for b in skill_blocks() if "tag -a <new>" in b]
        d = fresh("tag-rename-r13")
        src = os.path.join(d, "src")
        subprocess.run(["git", "init", "-q", "-b", "main", src], check=True, env=ENV)
        git(src, "commit", "-q", "--allow-empty", "-m", "c0")
        msgfile = os.path.join(d, "msg.txt")
        write(msgfile, "Release 1.0\n\n#42 fixed the importer\n  indented note\n# trailing hash line\n")
        git(src, "tag", "-a", "--cleanup=verbatim", "-F", msgfile, "v1-acct123457")
        work = os.path.join(d, "work.git")
        subprocess.run(["git", "clone", "-q", "--mirror", src, work], check=True, env=ENV)

        def body(tag):
            raw = subprocess.run(["git", "-C", work, "cat-file", "tag", tag], capture_output=True, env=ENV).stdout
            return raw.split(b"\n\n", 1)[1]
        old = body("v1-acct123457")
        self.assertEqual(old, read(msgfile))
        script = blocks[0].replace("<B>", d.replace(os.sep, "/")).replace("<old>", "v1-acct123457").replace(
            "<new>", "v1")
        res = sh(script)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(body("v1"), old)


    def test_r14_05_signature_block_dropped_every_other_byte_kept(self):
        blocks = [b for b in skill_blocks() if "tag -a <new>" in b]
        self.assertEqual(len(blocks), 1)
        sig = "-----BEGIN PGP SIGNATURE-----\n\nFAKEFAKEFAKE\n=fake\n-----END PGP SIGNATURE-----\n"
        ssh = "-----BEGIN SSH SIGNATURE-----\nFAKESSH\n-----END SSH SIGNATURE-----\n"
        cases = {"hash": ("#42 fixed the importer\n# heading\n", ""),
                 "lead": ("\nleading blank line\n", ""),
                 "trail": ("trailing spaces  \n\n\n", ""),                    # two trailing blank lines
                 "double": ("one\n\n\ntwo  \n", ""),
                 "nonl": ("no final newline  ", ""),
                 "crlf": ("l1\r\nl2\r\n", ""),
                 "pgp": ("release  \n\n", sig),
                 "ssh": ("rel\r\n", ssh),
                 "quoted": ("q\n" + sig + "more\n", sig),                     # git reads the LAST block
                 "pgpmsg": ("msg\n", "-----BEGIN PGP MESSAGE-----\nFAKE\n-----END PGP MESSAGE-----\n"),   # R15-09
                 "x509": ("msg  \n\n", "-----BEGIN SIGNED MESSAGE-----\nFAKE\n-----END SIGNED MESSAGE-----\n")}
        for label, (msg, signature) in cases.items():
            with self.subTest(case=label):
                d = fresh("tag-rename-r14-" + label)
                src = os.path.join(d, "src")
                subprocess.run(["git", "init", "-q", "-b", "main", src], check=True, env=ENV)
                git(src, "commit", "-q", "--allow-empty", "-m", "c0")
                work = os.path.join(d, "work.git")
                subprocess.run(["git", "clone", "-q", "--mirror", src, work], check=True, env=ENV)
                raw = os.path.join(d, "raw-tag")                                 # a signed tag object without any key
                write(raw, ("object %s\ntype commit\ntag old-123457\ntagger t <t@example.com> 1700000000 +0000\n\n"
                            % git(work, "rev-parse", "main")) + msg + signature)
                obj = git(work, "hash-object", "-t", "tag", "-w", raw)
                git(work, "update-ref", "refs/tags/old-123457", obj)
                self.assertEqual(git(work, "for-each-ref", "--format=%(contents:signature)", "refs/tags/old-123457"),
                                 signature.rstrip("\n"))
                script = blocks[0].replace("<B>", d.replace(os.sep, "/")).replace("<old>", "old-123457").replace(
                    "<new>", "v1")
                res = sh(script)
                self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
                body = subprocess.run(["git", "-C", work, "cat-file", "tag", "v1"], capture_output=True,
                                      env=ENV).stdout.split(b"\n\n", 1)[1]
                self.assertEqual(body, msg.encode())                            # byte for byte, no signature
                self.assertFalse(exists(work, obj))
                self.assertEqual(git(work, "tag", "-l"), "v1")


class UnitTest(unittest.TestCase):
    def test_index_only_status_codes(self):
        mod = load_module()
        self.assertTrue(all(mod.index_only(x) for x in ("MM", "AM", "RM", "MD", "AD")))
        self.assertFalse(any(mod.index_only(x) for x in (" M", "M ", "A ", "??", " D")))

    def test_config_classes(self):                                              # R11-02: each class pinned
        mod = load_module()
        repo = os.path.abspath(os.path.join(TMP.name, "unit-repo"))
        inv = {"repo": repo, "worktrees": [{"path": repo}], "remotes": [["remote.origin.url", "u"]],
               "refs": [{"name": "refs/heads/old", "kind": "heads", "carry": False},
                        {"name": "refs/heads/kept", "kind": "heads", "carry": True}]}
        ora = os.path.join(repo, ".git", "ora-hooks").replace(os.sep, "/")
        cases = [("includeif.gitdir:x.path", ["y"], ("refuse", "config include")),
                 ("include.path", ["y"], ("refuse", "config include")),
                 ("core.worktree", ["y"], ("refuse", "config worktree")),
                 ("extensions.preciousobjects", ["true"], ("refuse", "config extension")),
                 ("extensions.objectformat", ["sha1"], ("clone", None)),
                 ("extensions.worktreeconfig", ["true"], ("carry", None)),
                 ("core.repositoryformatversion", ["0"], ("clone", None)),
                 ("core.sparsecheckout", ["true"], ("refuse", "config sparse")),
                 ("core.sparsecheckout", ["false"], ("carry", None)),
                 ("ora.flag", [None], ("refuse", "config valueless")),
                 ("core.hookspath", [ora], ("recreated", None)),
                 ("core.hookspath", [".git/other-hooks"], ("refuse", "config hooks git dir")),
                 ("core.hookspath", ["/x/shared"], ("refuse", "hooks path")),
                 ("core.excludesfile", [os.path.join(repo, ".git", "x")], ("refuse", "config path")),
                 ("commit.template", [".git/msg"], ("refuse", "config path")),
                 ("remote.origin.url", ["u"], ("recreated", None)),
                 ("remote.origin.pushurl", ["DISABLED-history-purge-x"], ("recreated", None)),
                 ("remote.origin.fetch", ["+refs/heads/*:refs/remotes/origin/*"], ("recreated", None)),
                 ("remote.origin.fetch", ["+refs/heads/main:refs/remotes/origin/main"], ("carry", None)),
                 ("remote.gone.pushurl", ["x"], ("carry", None)),
                 ("branch.old.rebase", ["true"], ("dropped", None)),
                 ("branch.kept.rebase", ["true"], ("carry", None)),
                 ("core.fsmonitor", ["true"], ("late", None)),
                 ("user.email", ["1+x@users.noreply.github.com"], ("carry", None))]
        for key, values, (kind, fix) in cases:
            got = mod.classify_config(inv, key, values, None)
            self.assertEqual(got[0], kind, (key, values, got))
            if fix:
                self.assertEqual(got[1] if isinstance(got[1], str) else got[1][0], fix, (key, got))
        self.assertEqual(mod.classify_config(inv, "core.hookspath", ["/x/shared"], "/x/shared")[0], "late")
        for key, lead, want in (("url.https://x/.insteadof", "origin", True), ("core.sshcommand", "origin", True),
                                 ("http.sslverify", "origin", True), ("credential.helper", "origin", True),
                                 ("ssh.variant", "origin", True), ("remote.origin.proxy", "origin", True),
                                 ("remote.up.vcs", "up", True), ("remote.fork.proxy", "origin", False),
                                 ("remote.up.uploadpack", "up", False), ("remote.up.proxyauthmethod", "up", False),
                                 ("url.https://x/?a=b.insteadof", "origin", False), ("protocol.version", "origin", False),
                                 ("user.email", "origin", False)):               # R14-01: set by the clone line
            self.assertEqual(mod.clone_sets(key, lead), want, key)
            self.assertEqual(mod.clone_reads(key, lead), want or key == "remote.up.uploadpack", key)   # R15-01: -u


if __name__ == "__main__":
    unittest.main()
