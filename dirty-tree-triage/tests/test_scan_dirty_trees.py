#!/usr/bin/env python3
"""
Regression tests for scan_dirty_trees.discover_clones_by_remote()'s role
classification.

Stdlib only -- run with `python dirty-tree-triage/tests/test_scan_dirty_trees.py`.
No pytest, matching lease-form-qc/tests and tools/test_*.py.

WHY THIS FILE EXISTS
--------------------
The 2026-09-16 run mislabeled two classes of checkout:
1. Every registered `git worktree` (a `.git` FILE, listed by
   `git -C <primary> worktree list`) came out `stray`, because the classifier
   only knew "first found" vs "everything else".
2. `primary` was simply the first child in sort order, so a linked worktree of
   the canonical site repo (wc-seo-fixes) was labeled primary and the canonical
   checkout itself was labeled stray.

Fixtures are real git repos (a bare "remote", clones of it, and linked
worktrees) under a temp root, so the tests exercise the same git plumbing the
live scan uses rather than a mocked subprocess.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import scan_dirty_trees as sdt  # noqa: E402


class GitFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="scan_dirty_trees_test_")).resolve()
        # Keep any global/ORA git hooks (commit-provenance etc.) out of fixture commits.
        self.nohooks = self.tmp / "nohooks"
        self.nohooks.mkdir()
        self.root = self.tmp / "root"
        self.root.mkdir()
        self.remote = self.tmp / "remote.git"
        self._git(self.tmp, "init", "-q", "--bare", "-b", "main", str(self.remote))
        seed = self.tmp / "seed"
        self._git(self.tmp, "clone", "-q", str(self.remote), str(seed))
        self._git(seed, "checkout", "-q", "-b", "main")
        (seed / "README.md").write_text("seed\n", encoding="utf-8")
        self._git(seed, "add", "README.md")
        self._git(seed, "commit", "-q", "-m", "seed")
        self._git(seed, "push", "-q", "origin", "main")

    def tearDown(self):
        def _onerror(func, path, _exc):
            os.chmod(path, 0o700)
            func(path)
        shutil.rmtree(self.tmp, onerror=_onerror)

    def _git(self, cwd, *args):
        proc = subprocess.run(
            ["git", "-c", f"core.hooksPath={self.nohooks}",
             "-c", "user.name=test", "-c", "user.email=test@example.invalid",
             *args],
            cwd=str(cwd), capture_output=True, text=True, check=False,
        )
        if proc.returncode != 0:
            self.fail(f"git {' '.join(args)} failed: {proc.stderr}")
        return proc.stdout

    def _clone(self, name):
        dest = self.root / name
        self._git(self.tmp, "clone", "-q", str(self.remote), str(dest))
        return dest

    def _worktree(self, main, name, branch):
        dest = self.root / name
        self._git(main, "worktree", "add", "-q", "-b", branch, str(dest))
        return dest

    def _roles(self, roster=None):
        # roster=None -> an empty roster, so the live DEFAULT_REPOS never leak into a fixture.
        result = sdt.discover_clones_by_remote(root=str(self.root), roster=list(roster or []))
        self.assertNotIn("error", result)
        groups = result["remote_groups_with_duplicates"]
        self.assertEqual(len(groups), 1, groups)
        return {Path(c["path"]).name: c for c in groups[0]["clones"]}


class LinkedWorktreesAreNotStray(GitFixture):
    def test_registered_worktree_gets_worktree_role(self):
        canon = self._clone("canon")
        self._worktree(canon, "canon-wt-feature", "feat/x")

        roles = self._roles()

        self.assertEqual(roles["canon"]["role"], "primary")
        self.assertEqual(roles["canon-wt-feature"]["role"], "worktree")

    def test_worktree_reports_branch_and_main_worktree(self):
        canon = self._clone("canon")
        self._worktree(canon, "canon-wt-feature", "feat/x")

        wt = self._roles()["canon-wt-feature"]

        self.assertEqual(wt["branch"], "feat/x")
        self.assertEqual(Path(wt["main_worktree"]).resolve(), canon.resolve())

    def test_worktree_at_default_branch_tip_is_merged(self):
        canon = self._clone("canon")
        self._worktree(canon, "canon-wt-feature", "feat/x")

        self.assertIs(self._roles()["canon-wt-feature"]["merged"], True)

    def test_fresh_worktree_with_uncommitted_work_reports_dirty(self):
        # A just-created worktree sits AT the default branch tip, so merged=True
        # alone would read "finished" while a live session has WIP in it.
        canon = self._clone("canon")
        wt = self._worktree(canon, "canon-wt-feature", "feat/new")
        (wt / "wip.txt").write_text("wip\n", encoding="utf-8")

        entry = self._roles()["canon-wt-feature"]

        self.assertIs(entry["merged"], True)
        self.assertIs(entry["dirty"], True)

    def test_clean_worktree_reports_not_dirty(self):
        canon = self._clone("canon")
        self._worktree(canon, "canon-wt-feature", "feat/x")

        self.assertIs(self._roles()["canon-wt-feature"]["dirty"], False)

    def test_worktree_with_unmerged_commit_is_not_merged(self):
        canon = self._clone("canon")
        wt = self._worktree(canon, "canon-wt-feature", "feat/y")
        (wt / "new.txt").write_text("wip\n", encoding="utf-8")
        self._git(wt, "add", "new.txt")
        self._git(wt, "commit", "-q", "-m", "wip")

        self.assertIs(self._roles()["canon-wt-feature"]["merged"], False)

    def test_worktree_whose_upstream_branch_was_deleted_reports_upstream_gone(self):
        # Squash-merged PR branches never become ancestors of main; a deleted
        # upstream is the observable signal that the PR landed.
        canon = self._clone("canon")
        wt = self._worktree(canon, "canon-wt-feature", "feat/z")
        (wt / "z.txt").write_text("z\n", encoding="utf-8")
        self._git(wt, "add", "z.txt")
        self._git(wt, "commit", "-q", "-m", "z")
        self._git(wt, "push", "-q", "-u", "origin", "feat/z")
        self._git(canon, "push", "-q", "origin", "--delete", "feat/z")

        wt_entry = self._roles()["canon-wt-feature"]

        self.assertIs(wt_entry["merged"], False)
        self.assertIs(wt_entry["upstream_gone"], True)

    def test_managed_build_root_worktree_keeps_managed_role(self):
        canon = self._clone("canon")
        self._worktree(canon, "canon-deploy-build", "deploy")

        self.assertEqual(self._roles()["canon-deploy-build"]["role"], "managed-build-root")


class PrimaryIsNotFirstFound(GitFixture):
    def test_main_worktree_is_primary_even_when_a_linked_worktree_sorts_first(self):
        # The wc-seo-fixes / website-canonical shape: the linked worktree's
        # name sorts ahead of the checkout that owns it.
        canon = self._clone("website")
        self._worktree(canon, "aaa-seo-fixes", "fix/seo")

        roles = self._roles()

        self.assertEqual(roles["website"]["role"], "primary")
        self.assertEqual(roles["aaa-seo-fixes"]["role"], "worktree")

    def test_main_worktree_beats_earlier_sorting_reclone_without_roster(self):
        # Two full clones, no roster: only the main-worktree rule can pick the
        # later-sorting one -- first-found would pick aaa-reclone.
        self._clone("aaa-reclone")
        canon = self._clone("zzz-canon")
        self._worktree(canon, "zzz-canon-wt", "feat/a")

        roles = self._roles()

        self.assertEqual(roles["zzz-canon"]["role"], "primary")
        self.assertEqual(roles["aaa-reclone"]["role"], "stray")
        self.assertEqual(roles["zzz-canon-wt"]["role"], "worktree")

    def test_roster_repo_is_primary_over_an_earlier_sorting_independent_clone(self):
        self._clone("aaa-reclone")
        canon = self._clone("zzz-canonical")

        roles = self._roles(roster=[str(canon)])

        self.assertEqual(roles["zzz-canonical"]["role"], "primary")
        self.assertEqual(roles["aaa-reclone"]["role"], "stray")

    def test_roster_match_is_case_and_separator_insensitive(self):
        self._clone("aaa-reclone")
        canon = self._clone("zzz-canonical")
        roster_spelling = str(canon).upper().replace("\\", "/") if os.name == "nt" else str(canon)

        self.assertEqual(self._roles(roster=[roster_spelling])["zzz-canonical"]["role"], "primary")

    def test_independent_reclone_without_roster_is_still_stray(self):
        # The original OI-200 case (oxford-command-center-1) must keep flagging.
        self._clone("occ")
        self._clone("occ-1")

        roles = self._roles()

        self.assertEqual(roles["occ"]["role"], "primary")
        self.assertEqual(roles["occ-1"]["role"], "stray")

    def test_independent_reclone_is_stray_alongside_worktrees(self):
        canon = self._clone("occ")
        self._worktree(canon, "occ-wt-a", "feat/a")
        self._clone("occ-1")

        roles = self._roles(roster=[str(canon)])

        self.assertEqual(roles["occ"]["role"], "primary")
        self.assertEqual(roles["occ-wt-a"]["role"], "worktree")
        self.assertEqual(roles["occ-1"]["role"], "stray")


class WorktreeHelpers(GitFixture):
    """Helpers only -- no tests, so subclasses don't re-run each other's."""

    def _nested_worktree(self, main, rel, *add_args):
        dest = self.root.joinpath(*rel.split("/"))
        dest.parent.mkdir(parents=True, exist_ok=True)
        self._git(main, "worktree", "add", "-q", *add_args, str(dest))
        return dest

    def _discover(self, roster=None):
        result = sdt.discover_clones_by_remote(root=str(self.root), roster=list(roster or []))
        self.assertNotIn("error", result)
        return result

    def _linked(self, result):
        return {Path(w["path"]).name: w for w in result["linked_worktrees"]}

    def _registered(self, main):
        out = self._git(main, "worktree", "list", "--porcelain")
        return [Path(l[len("worktree "):]).name for l in out.splitlines() if l.startswith("worktree ")]


class NestedWorktreesAreEnumerated(WorktreeHelpers):
    """The 2026-12-09 run reported 10 linked worktrees while `git worktree list`
    across the roster returned 69: the home-folder scan only sees direct
    children of root, and most worktrees live in nested folders
    (ora-worktrees/, <repo>/.claude/worktrees/, AppData/Local/Temp/claude/...).
    Every primary's own worktree list is now enumerated too."""

    def test_nested_worktree_of_roster_repo_is_reported(self):
        canon = self._clone("canon")
        self._nested_worktree(canon, "canon-worktrees/deep/feat-a", "-b", "feat/a")

        wt = self._linked(self._discover(roster=[str(canon)]))["feat-a"]

        self.assertEqual(wt["role"], "worktree")
        self.assertEqual(wt["branch"], "feat/a")
        self.assertIs(wt["detached"], False)
        self.assertEqual(Path(wt["main_worktree"]).resolve(), canon.resolve())
        self.assertIs(wt["dirty"], False)
        self.assertEqual(wt["dirty_count"], 0)
        self.assertIs(wt["merged"], True)
        self.assertIs(wt["locked"], False)
        self.assertIs(wt["missing"], False)
        self.assertRegex(wt["last_commit_date"], r"^\d{4}-\d{2}-\d{2}T")

    def test_nested_worktree_of_primary_found_by_remote_grouping_is_reported(self):
        # No roster: canon is only known because it shares a remote with a re-clone.
        canon = self._clone("canon")
        self._clone("canon-1")
        wt = self._nested_worktree(canon, "nested/wts/feat-b", "-b", "feat/b")
        (wt / "wip.txt").write_text("wip\n", encoding="utf-8")

        entry = self._linked(self._discover())["feat-b"]

        self.assertEqual(entry["branch"], "feat/b")
        self.assertIs(entry["dirty"], True)
        self.assertEqual(entry["dirty_count"], 1)

    def test_locked_worktree_reports_locked_and_reason(self):
        canon = self._clone("canon")
        wt = self._nested_worktree(canon, "nested/locked-wt", "-b", "feat/l")
        self._git(canon, "worktree", "lock", "--reason", "session in flight", str(wt))

        entry = self._linked(self._discover(roster=[str(canon)]))["locked-wt"]

        self.assertIs(entry["locked"], True)
        self.assertEqual(entry["locked_reason"], "session in flight")

    def test_detached_worktree_with_no_containing_ref(self):
        # A commit made on a detached HEAD lives in no branch/tag: removing the
        # worktree would orphan it. head_in_any_ref must say so.
        canon = self._clone("canon")
        wt = self._nested_worktree(canon, "nested/detached-orphan", "--detach")
        (wt / "orphan.txt").write_text("x\n", encoding="utf-8")
        self._git(wt, "add", "orphan.txt")
        self._git(wt, "commit", "-q", "-m", "orphan commit")

        entry = self._linked(self._discover(roster=[str(canon)]))["detached-orphan"]

        self.assertIsNone(entry["branch"])
        self.assertIs(entry["detached"], True)
        self.assertIs(entry["head_in_any_ref"], False)
        self.assertEqual(entry["head_contained_by_refs"], [])
        self.assertIs(entry["merged"], False)

    def test_detached_worktree_at_main_tip_is_contained(self):
        canon = self._clone("canon")
        self._nested_worktree(canon, "nested/detached-tip", "--detach")

        entry = self._linked(self._discover(roster=[str(canon)]))["detached-tip"]

        self.assertIs(entry["detached"], True)
        self.assertIs(entry["head_in_any_ref"], True)
        self.assertIn("refs/heads/main", entry["head_contained_by_refs"])

    def test_worktree_whose_folder_is_missing_is_reported_and_not_pruned(self):
        canon = self._clone("canon")
        wt = self._nested_worktree(canon, "nested/gone-wt", "-b", "feat/gone")
        shutil.rmtree(wt)

        entry = self._linked(self._discover(roster=[str(canon)]))["gone-wt"]

        self.assertIs(entry["missing"], True)
        self.assertTrue(entry["prunable"])
        self.assertEqual(entry["branch"], "feat/gone")
        self.assertIsNone(entry["dirty"])
        self.assertIsNone(entry["dirty_count"])
        self.assertRegex(entry["last_commit_date"], r"^\d{4}-\d{2}-\d{2}T")
        # Report-only: the scan must not prune the stale registration.
        self.assertIn("gone-wt", self._registered(canon))

    def test_home_scan_worktree_is_not_reported_twice(self):
        canon = self._clone("canon")
        self._worktree(canon, "canon-wt-top", "feat/top")
        self._nested_worktree(canon, "nested/canon-wt-deep", "-b", "feat/deep")

        result = self._discover(roster=[str(canon)])
        linked = self._linked(result)
        group_paths = {Path(c["path"]).name: c for g in result["remote_groups_with_duplicates"]
                       for c in g["clones"]}

        self.assertNotIn("canon-wt-top", linked)
        self.assertIn("canon-wt-deep", linked)
        self.assertEqual(group_paths["canon-wt-top"]["role"], "worktree")
        # Home-scan worktrees carry the same enriched fields.
        self.assertIs(group_paths["canon-wt-top"]["locked"], False)
        self.assertIn("last_commit_date", group_paths["canon-wt-top"])
        self.assertEqual(result["linked_worktrees_total"], 2)

    def test_managed_build_root_worktree_is_not_reported_twice(self):
        # A `-deploy-build` root is itself a registered worktree; it keeps its
        # managed role in the group and must not reappear as a linked worktree.
        canon = self._clone("canon")
        self._worktree(canon, "canon-deploy-build", "deploy")
        self._clone("canon-1")

        result = self._discover(roster=[str(canon)])

        self.assertNotIn("canon-deploy-build", self._linked(result))
        self.assertEqual(result["linked_worktrees_total"], 1)

    def test_roster_entry_that_is_a_worktree_does_not_duplicate(self):
        # Two roster spellings of one repository (main + its linked worktree)
        # share one worktree list; each worktree must still appear once.
        canon = self._clone("canon")
        deep = self._nested_worktree(canon, "nested/deep-1", "-b", "feat/d1")

        result = self._discover(roster=[str(canon), str(deep)])

        names = [Path(w["path"]).name for w in result["linked_worktrees"]]
        self.assertEqual(names.count("deep-1"), 1)


class ReviewFixesV181(WorktreeHelpers):
    """Adversarial review of #347 (v1.8): a broken nested worktree read the
    PARENT repo's status, plain `git status` rewrote other sessions' indexes,
    failures were silent, and non-ASCII paths decoded wrong."""

    def test_broken_nested_worktree_is_not_reported_clean(self):
        # Parent ignores .claude/worktrees/, so once the worktree's .git file is
        # gone, `git -C inner status` resolves to the parent and reads clean.
        canon = self._clone("canon")
        (canon / ".gitignore").write_text(".claude/worktrees/\n", encoding="utf-8")
        self._git(canon, "add", ".gitignore")
        self._git(canon, "commit", "-q", "-m", "ignore worktrees")
        inner = canon / ".claude" / "worktrees" / "inner"
        inner.parent.mkdir(parents=True)
        self._git(canon, "worktree", "add", "-q", "-b", "feat/inner", str(inner))
        (inner / ".git").unlink()
        (inner / "wip.txt").write_text("wip\n", encoding="utf-8")

        entry = self._linked(self._discover(roster=[str(canon)]))["inner"]

        self.assertIsNone(entry["dirty"])
        self.assertIsNone(entry["dirty_count"])
        self.assertTrue(entry["prunable"])
        self.assertIn("PRUNABLE(", sdt._format_worktree(entry))

    def test_broken_worktree_does_not_report_parent_dirt(self):
        canon = self._clone("canon")
        inner = canon / "sub" / "inner2"
        inner.parent.mkdir(parents=True)
        self._git(canon, "worktree", "add", "-q", "-b", "feat/inner2", str(inner))
        (inner / ".git").unlink()
        (canon / "parent-wip.txt").write_text("x\n", encoding="utf-8")

        entry = self._linked(self._discover(roster=[str(canon)]))["inner2"]

        self.assertIsNone(entry["dirty"])

    def test_scan_does_not_rewrite_a_worktree_index(self):
        # Report-only: a stat-dirty tracked file makes plain `git status`
        # refresh and rewrite the index of a worktree another session owns.
        canon = self._clone("canon")
        wt = self._nested_worktree(canon, "nested/idx-wt", "-b", "feat/idx")
        index = Path(self._git(wt, "rev-parse", "--path-format=absolute", "--git-dir").strip()) / "index"
        readme = wt / "README.md"
        st = readme.stat()
        os.utime(readme, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
        before = index.stat().st_mtime_ns

        self._discover(roster=[str(canon)])
        sdt.scan_repo(str(wt))

        self.assertEqual(index.stat().st_mtime_ns, before)

    def test_roster_repo_that_cannot_be_listed_is_recorded(self):
        notarepo = self.tmp / "not-a-repo"
        notarepo.mkdir()
        missing = self.tmp / "does-not-exist"

        result = self._discover(roster=[str(notarepo), str(missing)])

        errs = {Path(e["repo"]).name: e for e in result["worktree_list_errors"]}
        self.assertIn("not-a-repo", errs)
        self.assertIn("does-not-exist", errs)

    def test_git_timeout_or_oserror_returns_none(self):
        real = sdt.subprocess.run
        try:
            def hang(*a, **k):
                raise sdt.subprocess.TimeoutExpired(cmd=a[0], timeout=k.get("timeout"))
            sdt.subprocess.run = hang
            self.assertIsNone(sdt._git_out(str(self.tmp), "status"))
            def boom(*a, **k):
                raise OSError("git not found")
            sdt.subprocess.run = boom
            self.assertIsNone(sdt._git_out(str(self.tmp), "status"))
        finally:
            sdt.subprocess.run = real

    def test_every_git_call_has_a_timeout_and_no_optional_locks(self):
        seen = []
        real = sdt.subprocess.run
        def spy(cmd, *a, **k):
            seen.append((cmd, k))
            return real(cmd, *a, **k)
        canon = self._clone("canon")
        self._nested_worktree(canon, "nested/spy-wt", "-b", "feat/spy")
        try:
            sdt.subprocess.run = spy
            self._discover(roster=[str(canon)])
            sdt.scan_repo(str(canon))
        finally:
            sdt.subprocess.run = real
        self.assertTrue(seen)
        for cmd, k in seen:
            self.assertIsNotNone(k.get("timeout"), cmd)
            self.assertIn("--no-optional-locks", cmd, cmd)

    def test_non_ascii_worktree_path(self):
        canon = self._clone("canon")
        self._nested_worktree(canon, "nested/caf\u00e9-wt", "-b", "feat/cafe")

        entry = self._linked(self._discover(roster=[str(canon)]))["caf\u00e9-wt"]

        self.assertIs(entry["missing"], False)
        self.assertIs(entry["dirty"], False)


class IdentityGuardV182(WorktreeHelpers):
    """Review of #348: the v1.8.1 B1 tests were all caught by the earlier
    `prunable` return, so nothing exercised the identity check itself. Each
    case here is one git does NOT mark prunable, so only an identity check
    (does git resolve this path to THIS registered worktree?) can catch it."""

    def _assert_unknown(self, entry):
        self.assertIsNone(entry["prunable"])  # proves prunable didn't short-circuit
        self.assertIsNone(entry["dirty"])
        self.assertIsNone(entry["dirty_count"])

    def test_locked_worktree_with_deleted_git_file(self):
        canon = self._clone("canon")
        (canon / ".gitignore").write_text("wts/\n", encoding="utf-8")
        self._git(canon, "add", ".gitignore")
        self._git(canon, "commit", "-q", "-m", "ignore wts")
        wt = self._nested_worktree(canon, "canon/wts/locked-broken", "-b", "feat/lb")
        self._git(canon, "worktree", "lock", "--reason", "held", str(wt))
        (wt / ".git").unlink()
        (wt / "wip.txt").write_text("wip\n", encoding="utf-8")

        self._assert_unknown(self._linked(self._discover(roster=[str(canon)]))["locked-broken"])

    def test_git_file_replaced_by_empty_folder(self):
        canon = self._clone("canon")
        (canon / ".gitignore").write_text("wts/\n", encoding="utf-8")
        self._git(canon, "add", ".gitignore")
        self._git(canon, "commit", "-q", "-m", "ignore wts")
        wt = self._nested_worktree(canon, "canon/wts/emptydir", "-b", "feat/ed")
        self._git(canon, "worktree", "lock", str(wt))
        (wt / ".git").unlink()
        (wt / ".git").mkdir()
        (wt / "wip.txt").write_text("wip\n", encoding="utf-8")

        self._assert_unknown(self._linked(self._discover(roster=[str(canon)]))["emptydir"])

    def test_folder_recloned_from_unrelated_repo(self):
        # --show-toplevel matches the path here; only a git-dir identity check
        # sees that the folder is now a different repository.
        canon = self._clone("canon")
        wt = self._nested_worktree(canon, "n/wt", "-b", "feat")
        (wt / "wip.txt").write_text("wip\n", encoding="utf-8")
        shutil.rmtree(wt)
        other_remote = self.tmp / "other.git"
        self._git(self.tmp, "init", "-q", "--bare", "-b", "main", str(other_remote))
        self._git(self.tmp, "clone", "-q", str(other_remote), str(wt))

        entry = self._linked(self._discover(roster=[str(canon)]))["wt"]

        self.assertEqual(entry["branch"], "feat")
        self._assert_unknown(entry)

    def test_healthy_worktree_still_reads_dirty(self):
        canon = self._clone("canon")
        wt = self._nested_worktree(canon, "n/healthy", "-b", "feat/h")
        (wt / "wip.txt").write_text("wip\n", encoding="utf-8")

        entry = self._linked(self._discover(roster=[str(canon)]))["healthy"]

        self.assertIs(entry["dirty"], True)
        self.assertEqual(entry["dirty_count"], 1)


class AdminDirIdentityV183(WorktreeHelpers):
    """Review of #350: nothing exercised the per-worktree admin-dir check --
    the common-dir fallback alone passed every test -- and a relative
    `gitdir` (worktree.useRelativePaths) was resolved against the scanner's
    cwd, so the admin-dir lookup silently missed."""

    def _admin_dir(self, wt):
        return Path(self._git(wt, "rev-parse", "--path-format=absolute", "--git-dir").strip())

    def _cross_point(self, wt_a, wt_b, relative):
        # A's .git now names B's admin dir: same repo (common dir matches),
        # top level is still A, but git reads B's index/HEAD.
        admin_b = self._admin_dir(wt_b)
        target = os.path.relpath(admin_b, wt_a) if relative else str(admin_b)
        gitfile = wt_a / ".git"
        # Rewrite in place: Windows refuses "w" (create/truncate) on the
        # hidden .git file git creates for a worktree.
        with open(gitfile, "r+", encoding="utf-8") as f:
            f.seek(0)
            f.write(f"gitdir: {target}\n")
            f.truncate()

    def test_git_file_pointing_at_another_worktree_is_unknown(self):
        canon = self._clone("canon")
        a = self._nested_worktree(canon, "n/wt-a", "-b", "feat/a")
        b = self._nested_worktree(canon, "n/wt-b", "-b", "feat/b")
        (b / "b-wip.txt").write_text("b\n", encoding="utf-8")
        self._cross_point(a, b, relative=False)

        entry = self._linked(self._discover(roster=[str(canon)]))["wt-a"]

        self.assertIsNone(entry["prunable"])
        self.assertIsNone(entry["dirty"])
        self.assertIsNone(entry["dirty_count"])

    def test_cross_pointing_worktree_under_relative_paths_is_unknown(self):
        canon = self._clone("canon")
        self._git(canon, "config", "worktree.useRelativePaths", "true")
        a = self._nested_worktree(canon, "relwts/R1", "-b", "feat/r1")
        b = self._nested_worktree(canon, "relwts/R2", "-b", "feat/r2")
        admin_a = self._admin_dir(a)
        gitdir_line = (admin_a / "gitdir").read_text(encoding="utf-8").strip()
        self.assertFalse(os.path.isabs(gitdir_line), gitdir_line)  # fixture really is relative
        (b / "b-wip.txt").write_text("b\n", encoding="utf-8")
        self._cross_point(a, b, relative=True)

        entry = self._linked(self._discover(roster=[str(canon)]))["R1"]

        self.assertIsNone(entry["prunable"])
        self.assertIsNone(entry["dirty"])

    def test_healthy_worktree_under_relative_paths_reads_dirty(self):
        canon = self._clone("canon")
        self._git(canon, "config", "worktree.useRelativePaths", "true")
        wt = self._nested_worktree(canon, "relwts/ok", "-b", "feat/ok")
        (wt / "wip.txt").write_text("wip\n", encoding="utf-8")

        entry = self._linked(self._discover(roster=[str(canon)]))["ok"]

        self.assertIs(entry["dirty"], True)
        self.assertEqual(entry["dirty_count"], 1)

    def test_admin_dirs_resolve_relative_gitdir_against_admin_dir(self):
        canon = self._clone("canon")
        self._git(canon, "config", "worktree.useRelativePaths", "true")
        wt = self._nested_worktree(canon, "relwts/map", "-b", "feat/map")
        common = self._git(canon, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()

        mapping = sdt._worktree_admin_dirs(common)

        self.assertIn(sdt._path_key(str(wt)), mapping)


class LinkedWorktreeProbeFailureIsUnknown(GitFixture):
    """If the git-dir probe in `_is_linked_worktree` fails (timeout), a
    home-folder linked worktree must not be classed as a full clone
    (`stray`/`primary`); its role is `unknown`."""

    def test_probe_failure_gives_unknown_role(self):
        canon = self._clone("canon")
        self._worktree(canon, "canon-wt", "feat/x")
        real = sdt._run_git

        def flaky(repo_path, *args):
            if "--git-dir" in args and "--git-common-dir" in args and Path(repo_path).name == "canon-wt":
                return None
            return real(repo_path, *args)

        try:
            sdt._run_git = flaky
            result = sdt.discover_clones_by_remote(root=str(self.root), roster=[])
        finally:
            sdt._run_git = real
        roles = {Path(c["path"]).name: c["role"]
                 for g in result["remote_groups_with_duplicates"] for c in g["clones"]}

        self.assertEqual(roles["canon-wt"], "unknown")
        self.assertEqual(roles["canon"], "primary")

    def test_is_linked_worktree_is_tristate(self):
        canon = self._clone("canon")
        wt = self._worktree(canon, "canon-wt", "feat/x")
        self.assertIs(sdt._is_linked_worktree(str(wt)), True)
        self.assertIs(sdt._is_linked_worktree(str(canon)), False)
        self.assertIsNone(sdt._is_linked_worktree(str(self.tmp / "nope")))


class TrivialHintsMatchDirectoriesNotFilenames(unittest.TestCase):
    """The 2026-09-22 run bucketed a spec doc and a memory file as
    `untracked-trivial` because "scratch" appeared in their FILENAMES. The hints
    describe scratch/archive DIRECTORIES; a file's own name is content."""

    def cat(self, line):
        return sdt.classify(line)[0]

    def test_scratch_in_filename_is_not_trivial(self):
        self.assertEqual(self.cat("?? docs/2026-09-18_eos-plan-gate-scratch-exclusion_spec.md"),
                         "untracked-file")
        self.assertEqual(self.cat(
            "?? projects/x/memory/feedback_website_canonical_slug_blocks_scratchpad_and_memory.md"),
            "untracked-file")

    def test_preview_deploy_in_filename_is_not_trivial(self):
        self.assertEqual(self.cat("?? docs/preview-deploy-runbook.md"), "untracked-file")

    def test_scratch_directory_is_trivial(self):
        self.assertEqual(self.cat("?? scratch/"), "untracked-trivial")
        self.assertEqual(self.cat("?? tools/archive-scratch/"), "untracked-trivial")
        self.assertEqual(self.cat("?? scratchpad/notes.md"), "untracked-trivial")

    def test_archive_paths_stay_trivial(self):
        self.assertEqual(self.cat("?? maintenance/_archive/session-audit-logs/"), "untracked-trivial")
        self.assertEqual(self.cat(
            "?? maintenance/_state/_archive/2026-09-12_fleet-pause-windows_v1.json"),
            "untracked-trivial")

    def test_temp_files_stay_trivial(self):
        self.assertEqual(self.cat("?? memory/event_log.md.tmp-append.123.456"), "untracked-trivial")
        self.assertEqual(self.cat("?? foo.tmp"), "untracked-trivial")
        self.assertEqual(self.cat("?? tmpindex.8812"), "untracked-trivial")

    def test_windows_separators(self):
        self.assertEqual(self.cat("?? docs\\plan-scratch-notes.md"), "untracked-file")
        self.assertEqual(self.cat("?? scratch\\x.md"), "untracked-trivial")


if __name__ == "__main__":
    unittest.main(verbosity=2)
