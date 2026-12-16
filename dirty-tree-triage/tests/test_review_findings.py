#!/usr/bin/env python3
"""Regression tests for the 2026-12-16 adversarial review of v1.9 (BLOCK verdict).

Each class names the finding it pins. Every test here failed against the first
v1.9 draft, or covers a guard the review showed could be deleted with the two
original suites still green. Stdlib only; real git fixtures.
"""
import hashlib
import io
import json
import os
import sys
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from _gitfixture import RepoFixture  # noqa: E402
import commit_whole_file as cwf  # noqa: E402
import inspect_dirty as ind  # noqa: E402


class Base(RepoFixture):
    def setUp(self):
        super().setUp()
        self.write("second.md", "s1\n")
        self.git("add", "second.md")
        self.git("commit", "-q", "-m", "second")

    def old_snapshot(self, minutes=20):
        snap = ind.take_snapshot(str(self.repo))
        snap["taken_at"] -= minutes * 60
        f = self.tmp / "snap.json"
        f.write_text(json.dumps(snap), encoding="utf-8")
        return f

    def plan(self, *entries, body="Approved in-turn."):
        f = self.tmp / "plan.json"
        f.write_text(json.dumps({"body": body,
                                 "files": [{"path": p, "subject": s} for p, s in entries]}),
                     encoding="utf-8")
        return f

    def run_cli(self, *args):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cwf.main(["--repo", str(self.repo), *args])
        return rc, buf.getvalue()

    def index_hash(self):
        return hashlib.sha256((self.repo / ".git" / "index").read_bytes()).hexdigest()

    def make_stat_dirty(self, rel="README.md"):
        """Same content, new mtime: git must re-read the file unless told not to refresh."""
        p = self.repo / rel
        t = time.time() + 30
        os.utime(p, (t, t))

    def count(self):
        return int(self.git("rev-list", "--count", "HEAD").stdout.strip())


class F1DefaultBranch(Base):
    def test_case_variant_of_the_default_branch_is_refused(self):
        if self.git("checkout", "-q", "MAIN", check=False).returncode != 0:
            self.git("checkout", "-q", "-b", "MAIN")
        self.write("tracked.md", "one\ntwo\n")
        main_before = self.git("rev-parse", "refs/heads/main").stdout.strip()
        rc, out = self.run_cli("--plan", str(self.plan(("tracked.md", "s"))),
                               "--snapshot", str(self.old_snapshot()))
        self.assertEqual(rc, 1, out)
        self.assertIn("default branch", out)
        self.assertEqual(self.git("rev-parse", "refs/heads/main").stdout.strip(), main_before)

    def test_branch_switched_mid_run_stops_before_the_next_commit(self):
        self.write("tracked.md", "one\ntwo\n")
        self.write("second.md", "s1\ns2\n")
        snap = self.old_snapshot()
        self.git("branch", "-f", "main", "HEAD")   # main holds second.md, so its edit survives a switch
        real = cwf.commit_one
        calls = []

        def switching_commit_one(*args):
            out = real(*args)
            if not calls:
                calls.append(1)
                self.git("checkout", "-q", "main")   # another session switches after commit 1
            return out

        cwf.commit_one = switching_commit_one
        try:
            main_before = self.git("rev-parse", "refs/heads/main").stdout.strip()
            rc, out = self.run_cli("--plan", str(self.plan(("tracked.md", "a"), ("second.md", "b"))),
                                   "--snapshot", str(snap))
        finally:
            cwf.commit_one = real
        self.assertEqual(rc, 2, out)
        self.assertIn("branch", out)
        self.assertEqual(self.git("rev-parse", "refs/heads/main").stdout.strip(), main_before)

    def test_remote_default_branch_name_is_refused(self):
        self.git("update-ref", "refs/remotes/origin/trunk", "HEAD")
        self.git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/trunk")
        self.git("checkout", "-q", "-b", "trunk")
        self.write("tracked.md", "one\ntwo\n")
        rc, out = self.run_cli("--plan", str(self.plan(("tracked.md", "s"))),
                               "--snapshot", str(self.old_snapshot()))
        self.assertEqual(rc, 1, out)
        self.assertIn("default branch", out)

    def test_remote_with_unknown_default_branch_is_refused(self):
        self.git("remote", "add", "origin", str(self.tmp / "nowhere.git"))
        self.write("tracked.md", "one\ntwo\n")
        rc, out = self.run_cli("--plan", str(self.plan(("tracked.md", "s"))),
                               "--snapshot", str(self.old_snapshot()))
        self.assertEqual(rc, 1, out)
        self.assertIn("default branch", out)


class F2ForeignStagedPaths(Base):
    def test_a_path_staged_by_another_session_mid_commit_is_not_committed(self):
        self.write("tracked.md", "one\ntwo\n")
        self.write("other.md", "theirs\n")
        snap = self.old_snapshot()
        real = cwf._commit

        def racing_commit(repo, rel, msg_path):
            self.git("add", "other.md")      # lands after every pre-commit check
            return real(repo, rel, msg_path)

        cwf._commit = racing_commit
        try:
            rc, out = self.run_cli("--plan", str(self.plan(("tracked.md", "s"))), "--snapshot", str(snap))
        finally:
            cwf._commit = real
        self.assertEqual(self.commit_paths("HEAD"), ["tracked.md"], out)
        self.assertEqual(self.staged(), ["other.md"])
        self.assertEqual(rc, 0, out)

    def test_other_tracked_modifications_are_never_swept_in(self):
        self.write("tracked.md", "one\ntwo\n")
        self.write("second.md", "s1\nsomeone else's edit\n")
        rc, out = self.run_cli("--plan", str(self.plan(("tracked.md", "s"))),
                               "--snapshot", str(self.old_snapshot()))
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.commit_paths("HEAD"), ["tracked.md"])
        self.assertEqual(self.git("status", "--porcelain").stdout.strip(), "M second.md")

    def test_commit_one_refuses_a_non_empty_index(self):
        self.write("tracked.md", "one\ntwo\n")
        self.write("other.md", "theirs\n")
        snap = ind.take_snapshot(str(self.repo))
        self.git("add", "other.md")
        with self.assertRaises(RuntimeError) as cm:
            cwf.commit_one(str(self.repo), "tracked.md", "s", "", snap, self.BRANCH)
        self.assertIn("index not empty", str(cm.exception))
        self.assertEqual(self.staged(), ["other.md"])

    def test_post_commit_check_reports_a_commit_that_touched_more_than_its_path(self):
        self.write("tracked.md", "one\ntwo\n")
        self.write("second.md", "s1\ns2\n")
        snap = ind.take_snapshot(str(self.repo))

        def sweeping_commit(repo, rel, msg_path):
            self.git("add", "second.md")
            self.git("commit", "-q", "-m", "swept")
            return 0, "", ""

        real = cwf._commit
        cwf._commit = sweeping_commit
        try:
            with self.assertRaises(RuntimeError) as cm:
                cwf.commit_one(str(self.repo), "tracked.md", "s", "", snap, self.BRANCH)
        finally:
            cwf._commit = real
        self.assertIn("touched", str(cm.exception))

    def test_post_commit_check_reports_a_file_still_dirty(self):
        p = self.write("tracked.md", "one\ntwo\n")
        snap = ind.take_snapshot(str(self.repo))
        real = cwf._commit

        def edit_after(repo, rel, msg_path):
            out = real(repo, rel, msg_path)
            p.write_text("one\ntwo\nlate\n", encoding="utf-8", newline="")
            return out

        cwf._commit = edit_after
        try:
            with self.assertRaises(RuntimeError) as cm:
                cwf.commit_one(str(self.repo), "tracked.md", "s", "", snap, self.BRANCH)
        finally:
            cwf._commit = real
        self.assertIn("still dirty", str(cm.exception))

    def test_a_failure_after_staging_unstages_our_path(self):
        self.write("tracked.md", "one\ntwo\n")
        snap = ind.take_snapshot(str(self.repo))
        real = ind.staged_paths
        n = []

        def flaky():
            def f(repo):
                n.append(1)
                if len(n) == 2:      # the read right after our add
                    raise RuntimeError("git diff --cached failed: simulated")
                return real(repo)
            return f

        ind.staged_paths = flaky()
        try:
            with self.assertRaises(RuntimeError):
                cwf.commit_one(str(self.repo), "tracked.md", "s", "", snap, self.BRANCH)
        finally:
            ind.staged_paths = real
        self.assertEqual(self.staged(), [])


class F3Settlement(Base):
    def test_a_file_edited_while_an_earlier_commit_ran_is_not_committed(self):
        self.write("tracked.md", "one\ntwo\n")
        second = self.write("second.md", "s1\nsettled\n")
        snap = self.old_snapshot()
        real = cwf._commit

        def editing_commit(repo, rel, msg_path):
            out = real(repo, rel, msg_path)
            if rel == "tracked.md":
                second.write_text("s1\nsettled\nUNSETTLED-EDIT\n", encoding="utf-8", newline="")
            return out

        cwf._commit = editing_commit
        try:
            rc, out = self.run_cli("--plan", str(self.plan(("tracked.md", "a"), ("second.md", "b"))),
                                   "--snapshot", str(snap))
        finally:
            cwf._commit = real
        self.assertEqual(rc, 2, out)
        self.assertIn("moved since the snapshot", out)
        self.assertEqual(self.commit_paths("HEAD"), ["tracked.md"])
        self.assertNotIn("UNSETTLED", self.git("show", "HEAD:second.md").stdout)

    def test_a_file_clean_at_validation_and_dirtied_later_is_not_committed(self):
        self.write("tracked.md", "one\ntwo\n")
        snap = self.old_snapshot()                      # second.md is clean: not in the snapshot
        real = cwf._commit

        def dirtying_commit(repo, rel, msg_path):
            out = real(repo, rel, msg_path)
            if rel == "tracked.md":
                self.write("second.md", "s1\nno settlement interval\n")
            return out

        cwf._commit = dirtying_commit
        try:
            rc, out = self.run_cli("--plan", str(self.plan(("tracked.md", "a"), ("second.md", "b"))),
                                   "--snapshot", str(snap))
        finally:
            cwf._commit = real
        self.assertEqual(rc, 2, out)
        self.assertIn("not in the snapshot", out)
        self.assertEqual(self.git("show", "HEAD:second.md").stdout, "s1\n")

    def test_the_interval_cannot_be_lowered_or_made_non_finite(self):
        self.write("tracked.md", "one\ntwo\n")
        snap = self.old_snapshot(minutes=1)
        for bad in ("0", "-5", "nan", "inf", "14.9"):
            with self.subTest(bad=bad):
                rc, out = self.run_cli("--plan", str(self.plan(("tracked.md", "s"))),
                                       "--snapshot", str(snap), "--min-minutes", bad)
                self.assertEqual(rc, 1, out)
                self.assertEqual(self.count(), 2)

    def test_same_size_edit_with_a_new_mtime_is_moved(self):
        p = self.write("tracked.md", "one\ntwo\n")
        snap = ind.take_snapshot(str(self.repo))
        p.write_text("one\nTWO\n", encoding="utf-8", newline="")
        t = time.time() + 10
        os.utime(p, (t, t))
        for path, e in snap["files"].items():
            e["blob"] = ind.blob_ids(str(self.repo), [path])[path]   # isolate the mtime comparison
        res = ind.compare_snapshot(str(self.repo), snap, min_minutes=0, now=snap["taken_at"] + 1)
        self.assertEqual(res["moved"], ["tracked.md"])

    def test_same_size_same_mtime_content_swap_is_moved(self):
        p = self.write("tracked.md", "one\ntwo\n")
        snap = ind.take_snapshot(str(self.repo))
        m = os.path.getmtime(p)
        p.write_text("ONE\nTWO\n", encoding="utf-8", newline="")
        os.utime(p, (m, m))
        res = ind.compare_snapshot(str(self.repo), snap, min_minutes=0, now=snap["taken_at"] + 1)
        self.assertEqual(res["moved"], ["tracked.md"])
        f = self.tmp / "snap.json"
        snap["taken_at"] -= 20 * 60
        f.write_text(json.dumps(snap), encoding="utf-8")
        rc, out = self.run_cli("--plan", str(self.plan(("tracked.md", "s"))), "--snapshot", str(f))
        self.assertEqual(rc, 1, out)
        self.assertIn("moved since the snapshot", out)

    def test_moved_alone_and_new_alone_each_fail_the_compare(self):
        p = self.write("tracked.md", "one\ntwo\n")
        snap = ind.take_snapshot(str(self.repo))
        self.write("later.txt", "x\n")
        res = ind.compare_snapshot(str(self.repo), snap, min_minutes=0, now=snap["taken_at"] + 1)
        self.assertEqual((res["moved"], res["new"], res["ok"]), ([], ["later.txt"], False))
        (self.repo / "later.txt").unlink()
        p.write_text("one\ntwo\nthree\n", encoding="utf-8", newline="")
        res = ind.compare_snapshot(str(self.repo), snap, min_minutes=0, now=snap["taken_at"] + 1)
        self.assertEqual((res["moved"], res["new"], res["ok"]), (["tracked.md"], [], False))

    def test_file_moved_handles_a_missing_file_on_either_side(self):
        gone = {"mtime": None, "size": None, "blob": None}
        here = {"mtime": 5.0, "size": 3, "blob": "a"}
        self.assertFalse(ind.file_moved(gone, None, None))
        self.assertTrue(ind.file_moved(gone, 5.0, 3))
        self.assertTrue(ind.file_moved(here, None, None))
        self.assertFalse(ind.file_moved(here, 5.0, 3, "a"))
        self.assertTrue(ind.file_moved(here, 5.0, 3, "b"))

    def test_directory_rows_are_reported_as_unsettleable(self):
        nested = self.repo / "nested"
        nested.mkdir()
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        import subprocess
        subprocess.run(["git", "-C", str(nested), "init", "-q"], check=True, env=env)
        (nested / "f.txt").write_text("x\n", encoding="utf-8")
        snap = ind.take_snapshot(str(self.repo))
        res = ind.compare_snapshot(str(self.repo), snap, min_minutes=0, now=snap["taken_at"] + 1)
        self.assertEqual(res["unsettleable"], ["nested/"])
        self.assertNotIn("nested/", res["settled"])
        self.assertFalse(res["ok"])


class F4TruthfulUnstage(Base):
    def test_a_failed_unstage_is_reported_as_still_staged(self):
        self.write("tracked.md", "one\ntwo\n")
        snap = ind.take_snapshot(str(self.repo))
        real_commit, real_write = cwf._commit, cwf._git_write

        def failing_commit(repo, rel, msg_path):
            return 1, "", "rejected by hook"

        def write_without_reset(repo, *args):
            if args and args[0] == "reset":
                return 1, "", "fatal: Unable to create index.lock"
            return real_write(repo, *args)

        cwf._commit, cwf._git_write = failing_commit, write_without_reset
        try:
            with self.assertRaises(RuntimeError) as cm:
                cwf.commit_one(str(self.repo), "tracked.md", "s", "", snap, self.BRANCH)
        finally:
            cwf._commit, cwf._git_write = real_commit, real_write
        self.assertIn("STILL STAGED", str(cm.exception))
        self.assertNotIn("nothing lost", str(cm.exception))
        self.assertEqual(self.staged(), ["tracked.md"])


class F5ReadOnly(Base):
    def run_inspect(self, *args):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = ind.main(["--repo", str(self.repo), *args])
        return rc, buf.getvalue()

    def test_no_inspect_mode_rewrites_the_index_of_a_stat_dirty_checkout(self):
        self.write("tracked.md", "one\ntwo\n")
        self.make_stat_dirty()
        before = self.index_hash()
        snap = self.tmp / "s.json"
        for args in ((), ("--json",), ("--snapshot", str(snap)),
                     ("--compare", str(snap)),
                     ("--diff", "README.md", "tracked.md")):
            with self.subTest(args=args):
                self.run_inspect(*args)
                self.assertEqual(self.index_hash(), before)

    def test_diff_still_shows_the_change(self):
        self.write("tracked.md", "one\ntwo\n")
        rc, out = self.run_inspect("--diff", "tracked.md")
        self.assertEqual(rc, 0)
        self.assertIn("+two", out)

    def test_check_and_refusal_leave_the_index_bytes_alone(self):
        self.write("tracked.md", "one\ntwo\n")
        self.make_stat_dirty()
        snap = self.old_snapshot()
        before = self.index_hash()
        rc, out = self.run_cli("--plan", str(self.plan(("tracked.md", "s"))),
                               "--snapshot", str(snap), "--check")
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.index_hash(), before)
        rc, out = self.run_cli("--plan", str(self.plan(("settings.json", "s"))), "--snapshot", str(snap))
        self.assertEqual(rc, 1, out)
        self.assertEqual(self.index_hash(), before)

    def test_snapshot_refuses_extended_length_path_into_the_repo(self):
        if os.name != "nt":
            return  # the \\?\ spelling exists only on Windows
        self.write("tracked.md", "one\ntwo\n")
        target = "\\\\?\\" + str(self.repo / "snap2.json")
        rc, out = self.run_inspect("--snapshot", target)
        self.assertEqual(rc, 1, out)
        self.assertFalse((self.repo / "snap2.json").exists())

    def test_compare_refuses_a_snapshot_from_another_repo(self):
        self.write("tracked.md", "one\ntwo\n")
        snap = ind.take_snapshot(str(self.repo))
        snap["repo"] = str(self.tmp / "elsewhere")
        f = self.tmp / "s.json"
        f.write_text(json.dumps(snap), encoding="utf-8")
        rc, out = self.run_inspect("--compare", str(f))
        self.assertEqual(rc, 1, out)
        self.assertIn("different repo", out)


class F7GovernancePaths(Base):
    def test_gated_reason_matrix(self):
        gated = ["hooks/guard.py", "hooks/lib/hooks/state/evil.py", "sub/hooks/x.py",
                 "hooks/sessions/../guard.py", "HOOKS/lib/x.py", "hooks\\lib\\x.py",
                 "settings.json", "a/settings.local.json", "settings.jsonc", "CLAUDE.md",
                 "x/claude.md", ".env", "a/.env.local", "credential.json", "aws_credentials.txt",
                 "secrets.json", "hooks/confidential-terms.json", "confidential-terms.json",
                 "scheduled-tasks.json", "x/scheduled_tasks.json", "hooks/state/hooks/x.py",
                 "secrets/prod.json", "a/credentials/token.json", "CLAUDE.local.md",
                 "confidential-repos.json", ".githooks/pre-push", ".husky/pre-commit",
                 "settings.json.bak", "key.pem", "id_rsa", ".npmrc"]
        free = ["hooks/sessions/abc/touched-files.txt", "hooks/state/x.json",
                "hooks/active-work/claim.json", "skills/foo/SKILL.md",
                "scheduled-tasks/ora-x/SKILL.md", "maintenance/_archive/a/b.py", "notes.md"]
        for rel in gated:
            with self.subTest(gated=rel):
                self.assertIsNotNone(cwf.gated_reason(rel))
        for rel in free:
            with self.subTest(free=rel):
                self.assertIsNone(cwf.gated_reason(rel))

    def test_non_normalized_spellings_are_refused(self):
        self.write("tracked.md", "one\ntwo\n")
        snap = self.old_snapshot()
        for rel in ("./tracked.md", "sub/../tracked.md", "tracked.md.", "tracked.md ",
                    "tracked.md::$DATA", str(self.repo / "tracked.md")):
            with self.subTest(rel=rel):
                rc, out = self.run_cli("--plan", str(self.plan((rel, "s"))), "--snapshot", str(snap))
                self.assertEqual(rc, 1, out)
                self.assertEqual(self.count(), 2)

    def test_a_folder_alias_of_a_governance_folder_is_refused(self):
        (self.repo / "hooks").mkdir()
        self.write("hooks/guard.py", "x\n")
        alias = self.repo / "alias"
        try:
            os.symlink(self.repo / "hooks", alias, target_is_directory=True)
        except OSError:
            import subprocess
            r = subprocess.run(["cmd", "/c", "mklink", "/J", str(alias), str(self.repo / "hooks")],
                               capture_output=True)
            if r.returncode != 0:
                return  # neither a symlink nor a junction can be made here
        snap = self.old_snapshot()
        rc, out = self.run_cli("--plan", str(self.plan(("alias/guard.py", "s"))), "--snapshot", str(snap))
        self.assertEqual(rc, 1, out)
        self.assertEqual(self.count(), 2)


class F8StatusParsing(Base):
    def test_worktree_rename_does_not_produce_a_phantom_row(self):
        os.replace(self.repo / "tracked.md", self.repo / "renamed.md")
        self.git("add", "-N", "renamed.md")
        rows = ind.dirty_files(str(self.repo))
        paths = [r["path"] for r in rows]
        for p in paths:
            self.assertIn(p, ("renamed.md", "tracked.md"), rows)
        self.assertIn("renamed.md", paths)

    def test_staged_rename_does_not_produce_a_phantom_row(self):
        self.git("mv", "tracked.md", "renamed.md")
        rows = ind.dirty_files(str(self.repo))
        self.assertEqual([r["path"] for r in rows], ["renamed.md"])


class MalformedInput(Base):
    def test_malformed_plan_or_snapshot_is_a_clean_refusal(self):
        self.write("tracked.md", "one\ntwo\n")
        good_snap = json.loads(self.old_snapshot().read_text(encoding="utf-8"))
        good_plan = {"body": "b", "files": [{"path": "tracked.md", "subject": "s"}]}
        e = dict(good_snap["files"]["tracked.md"])
        bad_snaps = [[], {**good_snap, "taken_at": "x"}, {**good_snap, "taken_at": None},
                     {**good_snap, "taken_at": 10 ** 400},
                     {**good_snap, "files": {"tracked.md": {**e, "mtime": 10 ** 400}}},
                     {**good_snap, "repo": None}, {**good_snap, "files": []},
                     {**good_snap, "files": {"tracked.md": {}}},
                     {**good_snap, "files": {"tracked.md": {**e, "mtime": "x"}}},
                     {**good_snap, "files": {"tracked.md": {"mtime": e["mtime"]}}}]
        bad_plans = [[], {"files": "x"}, {"files": ["x"]}, {"body": None, "files": good_plan["files"]},
                     {"body": "b", "files": [{"path": "tracked.md", "subject": "x \ud800 y"}]},
                     {"body": "b \ud800", "files": good_plan["files"]},
                     {"body": "b", "files": [{"path": "tracked.md", "subject": ["a"]}]},
                     {"body": "b", "files": [{"path": "tracked.md", "subject": "a\nb"}]},
                     {"body": "b", "files": []}, {"body": "b", "files": [{"path": 5, "subject": "s"}]}]
        sf, pf = self.tmp / "s.json", self.tmp / "p.json"
        cases = [(s, good_plan) for s in bad_snaps] + [(good_snap, p) for p in bad_plans]
        for i, (snap, plan) in enumerate(cases):
            with self.subTest(case=i):
                sf.write_text(json.dumps(snap), encoding="utf-8")
                pf.write_text(json.dumps(plan), encoding="utf-8")
                rc, out = self.run_cli("--plan", str(pf), "--snapshot", str(sf))
                self.assertEqual(rc, 1, out)
                self.assertIn('RESULT_JSON={"verdict": "REFUSED"', out)
                self.assertEqual(self.count(), 2)
                self.assertEqual(self.staged(), [])


class MirrorOrphans(Base):
    def test_tracked_files_inside_a_mirror_folder_with_no_source_file_are_listed(self):
        src = self.tmp / "src"
        (src / "alpha").mkdir(parents=True)
        (src / "alpha" / "SKILL.md").write_text("a\n", encoding="utf-8")
        self.write("skills/alpha/SKILL.md", "a\n")
        self.write("skills/alpha/scripts/probe.py", "only copy\n")
        self.write("skills/_archive_x/old/SKILL.md", "old\n")
        self.git("add", "-f", "skills")
        self.git("commit", "-q", "-m", "skills")
        self.assertEqual(ind.tracked_mirror_orphans(str(self.repo), str(src)),
                         ["skills/alpha/scripts/probe.py"])


class Round2(Base):
    """Second adversarial review (also BLOCK), 2026-12-16."""

    def test_a_tag_named_main_does_not_hide_the_main_branch(self):
        self.git("branch", "-f", "main", "HEAD")
        self.git("tag", "main")
        self.git("symbolic-ref", "HEAD", "refs/heads/main")
        self.write("tracked.md", "one\ntwo\n")
        before = self.git("rev-parse", "refs/heads/main").stdout.strip()
        rc, out = self.run_cli("--plan", str(self.plan(("tracked.md", "s"))),
                               "--snapshot", str(self.old_snapshot()))
        self.assertEqual(rc, 1, out)
        self.assertIn("default branch", out)
        self.assertEqual(self.git("rev-parse", "refs/heads/main").stdout.strip(), before)

    def test_an_existing_origin_main_is_not_proof_of_the_remote_default(self):
        self.git("remote", "add", "origin", str(self.tmp / "nowhere.git"))
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")   # exists, but is not the default
        self.git("checkout", "-q", "-b", "trunk")
        self.write("tracked.md", "one\ntwo\n")
        rc, out = self.run_cli("--plan", str(self.plan(("tracked.md", "s"))),
                               "--snapshot", str(self.old_snapshot()))
        self.assertEqual(rc, 1, out)
        self.assertIn("default branch cannot be read", out)
        self.assertEqual(self.count(), 2)

    def test_a_branch_switch_between_the_recheck_and_the_commit_is_reported(self):
        self.write("tracked.md", "one\ntwo\n")
        snap = self.old_snapshot()
        self.git("branch", "-f", "main", "HEAD")
        real = cwf._stage

        def switching_stage(repo, rel):
            self.git("checkout", "-q", "main")
            return real(repo, rel)

        cwf._stage = switching_stage
        try:
            rc, out = self.run_cli("--plan", str(self.plan(("tracked.md", "s"))), "--snapshot", str(snap))
        finally:
            cwf._stage = real
        self.assertEqual(rc, 2, out)
        self.assertIn("not the validated branch", out)
        self.assertIn('"verdict": "STOPPED"', out)

    def test_one_unhashable_file_does_not_switch_off_the_content_check(self):
        self.write("tracked.md", "one\ntwo\n")
        got = ind.blob_ids(str(self.repo), ["tracked.md", "no-such-file.txt"])
        self.assertIn("tracked.md", got)
        self.assertNotIn("no-such-file.txt", got)

    def test_a_snapshot_without_a_content_hash_is_not_settled(self):
        self.write("tracked.md", "one\ntwo\n")
        snap = ind.take_snapshot(str(self.repo))
        for e in snap["files"].values():
            e["blob"] = None
        res = ind.compare_snapshot(str(self.repo), snap, min_minutes=0, now=snap["taken_at"] + 1)
        self.assertEqual((res["moved"], res["ok"]), (["tracked.md"], False))
        snap["taken_at"] -= 20 * 60
        f = self.tmp / "snap.json"
        f.write_text(json.dumps(snap), encoding="utf-8")
        rc, out = self.run_cli("--plan", str(self.plan(("tracked.md", "s"))), "--snapshot", str(f))
        self.assertEqual(rc, 1, out)
        self.assertIn("could not be hashed", out)
        self.assertEqual(self.count(), 2)

    def test_any_exception_after_staging_unstages_and_is_a_clean_stop(self):
        self.write("tracked.md", "one\ntwo\n")
        snap = self.old_snapshot()
        real = cwf.tempfile.mkstemp

        def no_temp(*a, **k):
            raise OSError("disk full (simulated)")

        cwf.tempfile.mkstemp = no_temp
        try:
            rc, out = self.run_cli("--plan", str(self.plan(("tracked.md", "s"))), "--snapshot", str(snap))
        finally:
            cwf.tempfile.mkstemp = real
        self.assertEqual(rc, 2, out)
        self.assertIn("unstaged it", out)
        self.assertIn('"verdict": "STOPPED"', out)
        self.assertEqual(self.staged(), [])
        self.assertEqual(self.count(), 2)

    def test_a_bracket_filename_is_a_literal_path_not_a_glob(self):
        self.write("a[1].md", "mine\n")
        self.write("a1.md", "theirs\n")
        snap = self.old_snapshot()
        real = cwf._commit

        def racing_commit(repo, rel, msg_path):
            self.git("add", "a1.md")
            return real(repo, rel, msg_path)

        cwf._commit = racing_commit
        try:
            rc, out = self.run_cli("--plan", str(self.plan(("a[1].md", "s"))), "--snapshot", str(snap))
        finally:
            cwf._commit = real
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.commit_paths("HEAD"), ["a[1].md"])
        self.assertEqual(self.staged(), ["a1.md"])

    def test_non_ascii_path_commits_cleanly_on_a_cp1252_console(self):
        import subprocess
        name = "notes-\u65e5\u672c.md"
        self.write(name, "x\n")
        snap = self.old_snapshot()
        script = Path(cwf.__file__)
        env = dict(os.environ, PYTHONIOENCODING="cp1252")
        env.pop("PYTHONUTF8", None)
        proc = subprocess.run([sys.executable, str(script), "--repo", str(self.repo),
                               "--plan", str(self.plan((name, "add notes"))), "--snapshot", str(snap)],
                              capture_output=True, env=env)
        out = proc.stdout.decode("utf-8", "replace") + proc.stderr.decode("utf-8", "replace")
        self.assertEqual(proc.returncode, 0, out)
        self.assertIn('"verdict": "COMMITTED"', out)
        self.assertNotIn("Traceback", out)
        shown = self.git("-c", "core.quotepath=false", "show", "--name-only", "--format=", "HEAD").stdout
        self.assertEqual(shown.split(), [name])

    def test_inspect_cli_cannot_lower_the_interval(self):
        self.write("tracked.md", "one\ntwo\n")
        f = self.tmp / "s.json"
        f.write_text(json.dumps(ind.take_snapshot(str(self.repo))), encoding="utf-8")
        for bad in ("0", "nan", "-5"):
            with self.subTest(bad=bad):
                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = ind.main(["--repo", str(self.repo), "--compare", str(f), "--min-minutes", bad])
                self.assertEqual(rc, 1, buf.getvalue())

    def test_compare_with_an_unsettleable_folder_exits_not_settled(self):
        import subprocess
        nested = self.repo / "nested"
        nested.mkdir()
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        subprocess.run(["git", "-C", str(nested), "init", "-q"], check=True, env=env)
        (nested / "f.txt").write_text("x\n", encoding="utf-8")
        snap = ind.take_snapshot(str(self.repo))
        snap["taken_at"] -= 20 * 60
        f = self.tmp / "s.json"
        f.write_text(json.dumps(snap), encoding="utf-8")
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = ind.main(["--repo", str(self.repo), "--compare", str(f)])
        self.assertEqual(rc, 3, buf.getvalue())
        self.assertIn("NOT SETTLED", buf.getvalue())

    def test_first_commit_in_an_empty_repo(self):
        import subprocess
        repo = self.tmp / "unborn"
        repo.mkdir()
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}

        def g(*a):
            return subprocess.run(["git", "-C", str(repo), *a], check=True, env=env,
                                  capture_output=True, text=True).stdout
        g("init", "-q")
        g("symbolic-ref", "HEAD", "refs/heads/live/work")
        g("config", "user.email", "t@example.invalid")
        g("config", "user.name", "t")
        g("config", "core.hooksPath", str(self.tmp / "no-hooks"))
        (repo / "first.md").write_text("x\n", encoding="utf-8", newline="")
        snap = ind.take_snapshot(str(repo))
        snap["taken_at"] -= 20 * 60
        f = self.tmp / "s.json"
        f.write_text(json.dumps(snap), encoding="utf-8")
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cwf.main(["--repo", str(repo), "--plan", str(self.plan(("first.md", "first"))),
                           "--snapshot", str(f)])
        self.assertEqual(rc, 0, buf.getvalue())
        self.assertEqual(g("log", "--format=%s").strip(), "first")

    def test_snapshot_refuses_a_stream_on_the_repo_folder(self):
        if os.name != "nt":
            return  # alternate data streams exist only on NTFS
        self.write("tracked.md", "one\ntwo\n")
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = ind.main(["--repo", str(self.repo), "--snapshot", str(self.repo) + ":snap.json"])
        self.assertEqual(rc, 1, buf.getvalue())


class Round3(Base):
    """Third adversarial review, 2026-12-16 (narrow BLOCK on the CRLF false alarm)."""

    def test_crlf_file_under_autocrlf_commits_without_a_false_stop(self):
        self.git("config", "core.autocrlf", "false")
        (self.repo / "crlf.txt").write_bytes(b"a\r\nb\r\n")
        self.git("add", "crlf.txt")
        self.git("commit", "-q", "-m", "crlf in the index")
        self.git("config", "core.autocrlf", "true")
        (self.repo / "crlf.txt").write_bytes(b"a\r\nb\r\nc\r\n")
        (self.repo / "new.txt").write_bytes(b"x\r\ny\r\n")
        rc, out = self.run_cli("--plan", str(self.plan(("crlf.txt", "a"), ("new.txt", "b"))),
                               "--snapshot", str(self.old_snapshot()))
        self.assertEqual(rc, 0, out)
        self.assertIn('"verdict": "COMMITTED"', out)
        self.assertEqual(self.count(), 5)

    def test_a_stop_after_the_commit_landed_is_counted_in_the_result(self):
        p = self.write("tracked.md", "one\ntwo\n")
        snap = self.old_snapshot()
        real = cwf._commit

        def edit_after(repo, rel, msg_path):
            out = real(repo, rel, msg_path)
            p.write_text("one\ntwo\nlate\n", encoding="utf-8", newline="")
            return out

        cwf._commit = edit_after
        try:
            rc, out = self.run_cli("--plan", str(self.plan(("tracked.md", "s"))), "--snapshot", str(snap))
        finally:
            cwf._commit = real
        self.assertEqual(rc, 2, out)
        result = json.loads(out.split("RESULT_JSON=", 1)[1])
        self.assertEqual(len(result["committed"]), 1)
        self.assertTrue(result["committed"][0]["stopped_after"])
        self.assertEqual(result["committed"][0]["sha"], self.head())
        self.assertIn("1 commit(s) landed", out)

    def test_a_commit_that_exits_nonzero_but_landed_is_reported_as_landed(self):
        self.write("tracked.md", "one\ntwo\n")
        snap = self.old_snapshot()
        real = cwf._commit

        def landed_but_failed(repo, rel, msg_path):
            real(repo, rel, msg_path)
            return 1, "", "post-commit hook timed out"

        cwf._commit = landed_but_failed
        try:
            rc, out = self.run_cli("--plan", str(self.plan(("tracked.md", "s"))), "--snapshot", str(snap))
        finally:
            cwf._commit = real
        self.assertEqual(rc, 2, out)
        self.assertIn("the commit stands", out)
        self.assertEqual(len(json.loads(out.split("RESULT_JSON=", 1)[1])["committed"]), 1)

    def test_a_failed_commit_is_not_credited_with_someone_elses_commit(self):
        self.write("tracked.md", "one\ntwo\n")
        snap = self.old_snapshot()
        real = cwf._commit

        def fails_while_head_moves(repo, rel, msg_path):
            tree = self.git("rev-parse", "HEAD^{tree}").stdout.strip()
            other = self.git("commit-tree", tree, "-p", "HEAD", "-m", "other session").stdout.strip()
            self.git("update-ref", "HEAD", other)
            return 1, "", "rejected by pre-commit hook"

        cwf._commit = fails_while_head_moves
        try:
            rc, out = self.run_cli("--plan", str(self.plan(("tracked.md", "s"))), "--snapshot", str(snap))
        finally:
            cwf._commit = real
        self.assertEqual(rc, 2, out)
        result = json.loads(out.split("RESULT_JSON=", 1)[1])
        self.assertEqual(result["committed"], [])
        self.assertIn("NOT this file's commit", out)
        self.assertIn("unstaged it", out)
        self.assertEqual(self.staged(), [])
        self.assertEqual(self.git("log", "-1", "--format=%s").stdout.strip(), "other session")

    def test_an_interrupt_after_staging_unstages_and_ends_with_a_result(self):
        self.write("tracked.md", "one\ntwo\n")
        snap = self.old_snapshot()
        real = cwf._commit

        def interrupted(repo, rel, msg_path):
            raise KeyboardInterrupt

        cwf._commit = interrupted
        try:
            rc, out = self.run_cli("--plan", str(self.plan(("tracked.md", "s"))), "--snapshot", str(snap))
        finally:
            cwf._commit = real
        self.assertEqual(rc, 2, out)
        self.assertIn('"verdict": "STOPPED"', out)
        self.assertEqual(self.staged(), [])
        self.assertEqual(self.count(), 2)

    def test_an_edit_between_the_recheck_and_the_add_is_reported(self):
        p = self.write("tracked.md", "one\ntwo\n")
        snap = self.old_snapshot()
        real = cwf._stage

        def edit_then_stage(repo, rel):
            p.write_text("one\ntwo\nSNEAKED\n", encoding="utf-8", newline="")
            return real(repo, rel)

        cwf._stage = edit_then_stage
        try:
            rc, out = self.run_cli("--plan", str(self.plan(("tracked.md", "s"))), "--snapshot", str(snap))
        finally:
            cwf._stage = real
        self.assertEqual(rc, 2, out)
        self.assertIn("no longer matches the settled snapshot", out)

    def test_a_repo_nested_under_a_hooks_folder_is_refused(self):
        import subprocess
        repo = self.tmp / "outer" / "hooks" / "vendored"
        repo.mkdir(parents=True)
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True, env=env)
        subprocess.run(["git", "-C", str(repo), "symbolic-ref", "HEAD", "refs/heads/work"],
                       check=True, env=env)
        (repo / "gate.py").write_text("x\n", encoding="utf-8")
        snap = ind.take_snapshot(str(repo))
        snap["taken_at"] -= 20 * 60
        f = self.tmp / "s.json"
        f.write_text(json.dumps(snap), encoding="utf-8")
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cwf.main(["--repo", str(repo), "--plan", str(self.plan(("gate.py", "s"))),
                           "--snapshot", str(f), "--check"])
        self.assertEqual(rc, 1, buf.getvalue())
        self.assertIn("hooks/ folder", buf.getvalue())

    def test_an_ignored_untracked_file_is_refused_not_silently_skipped(self):
        self.write(".gitignore", "ignored.txt\n")
        self.git("add", ".gitignore")
        self.git("commit", "-q", "-m", "ignore")
        self.write("ignored.txt", "x\n")
        rc, out = self.run_cli("--plan", str(self.plan(("ignored.txt", "s"))),
                               "--snapshot", str(self.old_snapshot()))
        self.assertEqual(rc, 1, out)
        self.assertIn("does not force-add", out)


if __name__ == "__main__":
    unittest.main()
