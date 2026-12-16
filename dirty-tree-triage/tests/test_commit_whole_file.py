#!/usr/bin/env python3
"""Tests for scripts/commit_whole_file.py (guarded one-file-per-commit whole-file commits).

Stdlib only -- run with `python dirty-tree-triage/tests/test_commit_whole_file.py`.
Real git fixtures, same convention as test_scan_dirty_trees.py.
"""
import io
import json
import os
import stat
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
    def old_snapshot(self, minutes=20):
        """Snapshot of the current dirty set, back-dated so the interval has passed."""
        snap = ind.take_snapshot(str(self.repo))
        snap["taken_at"] -= minutes * 60
        f = self.tmp / "snap.json"
        f.write_text(json.dumps(snap), encoding="utf-8")
        return f

    def plan(self, *entries, body="Approved in-turn: \"commit these\"."):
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

    def commit_count(self):
        return int(self.git("rev-list", "--count", "HEAD").stdout.strip())


class HappyPath(Base):
    def test_commits_each_file_alone_and_leaves_other_dirty_files_untouched(self):
        self.write("tracked.md", "one\ntwo\n")
        self.write("docs/new.md", "new file\n")
        self.write("unrelated.md", "someone else's work\n")
        snap = self.old_snapshot()
        plan = self.plan(("tracked.md", "chore: sync tracked"), ("docs/new.md", "chore: record new"))
        before = self.commit_count()
        rc, out = self.run_cli("--plan", str(plan), "--snapshot", str(snap))
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.commit_count(), before + 2)
        self.assertEqual(self.commit_paths("HEAD"), ["docs/new.md"])
        self.assertEqual(self.commit_paths("HEAD~1"), ["tracked.md"])
        self.assertEqual(self.git("status", "--porcelain").stdout.strip(), "?? unrelated.md")
        msg = self.git("log", "-1", "--format=%B", "HEAD~1").stdout
        self.assertTrue(msg.startswith("chore: sync tracked\n\nApproved in-turn"), msg)
        self.assertEqual(self.staged(), [])

    def test_result_json_lists_the_commits(self):
        self.write("tracked.md", "one\ntwo\n")
        rc, out = self.run_cli("--plan", str(self.plan(("tracked.md", "s"))),
                               "--snapshot", str(self.old_snapshot()))
        line = [l for l in out.splitlines() if l.startswith("RESULT_JSON=")][0]
        res = json.loads(line[len("RESULT_JSON="):])
        self.assertEqual(res["verdict"], "COMMITTED")
        self.assertEqual(res["committed"][0]["path"], "tracked.md")
        self.assertEqual(res["committed"][0]["sha"], self.head())

    def test_check_mode_writes_nothing(self):
        self.write("tracked.md", "one\ntwo\n")
        head = self.head()
        rc, out = self.run_cli("--plan", str(self.plan(("tracked.md", "s"))),
                               "--snapshot", str(self.old_snapshot()), "--check")
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.head(), head)
        self.assertEqual(self.staged(), [])
        self.assertEqual(self.git("status", "--porcelain").stdout.strip(), "M tracked.md")

    def test_a_file_already_clean_is_skipped_not_failed(self):
        self.write("tracked.md", "one\ntwo\n")
        snap = self.old_snapshot()
        self.git("checkout", "-q", "--", "tracked.md")
        rc, out = self.run_cli("--plan", str(self.plan(("tracked.md", "s"))), "--snapshot", str(snap))
        self.assertEqual(rc, 0, out)
        self.assertIn("SKIPPED", out)


class Refusals(Base):
    """Every refusal exits 1 and leaves HEAD, the index and the working tree as they were."""

    def assert_refused(self, rc, out, needle):
        self.assertEqual(rc, 1, out)
        self.assertIn(needle, out)
        self.assertEqual(self.staged(), self._staged_before)
        self.assertEqual(self.head(), self._head_before)

    def arm(self):
        self._staged_before = self.staged()
        self._head_before = self.head()

    def test_refuses_when_the_index_already_holds_a_staged_path(self):
        self.write("tracked.md", "one\ntwo\n")
        self.write("other.md", "theirs\n")
        snap = self.old_snapshot()
        self.git("add", "other.md")
        self.arm()
        rc, out = self.run_cli("--plan", str(self.plan(("tracked.md", "s"))), "--snapshot", str(snap))
        self.assert_refused(rc, out, "already staged")

    def test_refuses_on_the_default_branch(self):
        self.git("checkout", "-q", "main")
        self.write("tracked.md", "one\ntwo\n")
        self.arm()
        rc, out = self.run_cli("--plan", str(self.plan(("tracked.md", "s"))),
                               "--snapshot", str(self.old_snapshot()))
        self.assert_refused(rc, out, "default branch")

    def test_refuses_on_a_detached_head(self):
        self.git("checkout", "-q", "--detach")
        self.write("tracked.md", "one\ntwo\n")
        self.arm()
        rc, out = self.run_cli("--plan", str(self.plan(("tracked.md", "s"))),
                               "--snapshot", str(self.old_snapshot()))
        self.assert_refused(rc, out, "detached")

    def test_refuses_governance_paths(self):
        for rel in ("hooks/guard.py", "settings.json", "settings.local.json", "CLAUDE.md",
                    "sub/.env.local", "hooks/confidential-terms.json", "x/scheduled-tasks.json",
                    "aws_credentials.txt"):
            with self.subTest(rel=rel):
                self.write(rel, "x\n")
                self.arm()
                rc, out = self.run_cli("--plan", str(self.plan((rel, "s"))),
                                       "--snapshot", str(self.old_snapshot()))
                self.assert_refused(rc, out, "governance")

    def test_hook_runtime_folders_are_not_governance_paths(self):
        self.assertIsNone(cwf.gated_reason("hooks/sessions/abc/touched-files.txt"))
        self.assertIsNone(cwf.gated_reason("hooks/state/x.json"))
        self.assertIsNone(cwf.gated_reason("skills/foo/SKILL.md"))
        self.assertIsNotNone(cwf.gated_reason("Hooks\\lib\\x.py"))

    def test_refuses_a_file_edited_after_the_snapshot(self):
        p = self.write("tracked.md", "one\ntwo\n")
        snap = self.old_snapshot()
        p.write_text("one\ntwo\nthree\n", encoding="utf-8", newline="")
        os.utime(p, (time.time() + 5, time.time() + 5))
        self.arm()
        rc, out = self.run_cli("--plan", str(self.plan(("tracked.md", "s"))), "--snapshot", str(snap))
        self.assert_refused(rc, out, "moved since the snapshot")

    def test_refuses_a_file_that_was_not_in_the_snapshot(self):
        self.write("tracked.md", "one\ntwo\n")
        snap = self.old_snapshot()
        self.write("late.md", "late\n")
        self.arm()
        rc, out = self.run_cli("--plan", str(self.plan(("late.md", "s"))), "--snapshot", str(snap))
        self.assert_refused(rc, out, "not in the snapshot")

    def test_refuses_a_snapshot_younger_than_the_interval(self):
        self.write("tracked.md", "one\ntwo\n")
        snap = self.old_snapshot(minutes=3)
        self.arm()
        rc, out = self.run_cli("--plan", str(self.plan(("tracked.md", "s"))), "--snapshot", str(snap))
        self.assert_refused(rc, out, "minutes old")

    def test_refuses_a_snapshot_taken_in_another_repo(self):
        self.write("tracked.md", "one\ntwo\n")
        snap = self.old_snapshot()
        data = json.loads(snap.read_text(encoding="utf-8"))
        data["repo"] = str(self.tmp / "elsewhere")
        snap.write_text(json.dumps(data), encoding="utf-8")
        self.arm()
        rc, out = self.run_cli("--plan", str(self.plan(("tracked.md", "s"))), "--snapshot", str(snap))
        self.assert_refused(rc, out, "different repo")

    def test_refuses_directories_missing_files_and_paths_outside_the_repo(self):
        self.write("adir/f.md", "x\n")
        self.write("tracked.md", "one\ntwo\n")
        snap = self.old_snapshot()
        self.arm()
        for rel, needle in (("adir", "not a file"), ("nope.md", "not a file"),
                            ("../outside.md", "outside the repo")):
            with self.subTest(rel=rel):
                rc, out = self.run_cli("--plan", str(self.plan((rel, "s"))), "--snapshot", str(snap))
                self.assert_refused(rc, out, needle)

    def test_refuses_an_empty_subject_and_a_duplicate_path(self):
        self.write("tracked.md", "one\ntwo\n")
        snap = self.old_snapshot()
        self.arm()
        rc, out = self.run_cli("--plan", str(self.plan(("tracked.md", "  "))), "--snapshot", str(snap))
        self.assert_refused(rc, out, "subject")
        rc, out = self.run_cli("--plan", str(self.plan(("tracked.md", "a"), ("tracked.md", "b"))),
                               "--snapshot", str(snap))
        self.assert_refused(rc, out, "listed twice")

    def test_one_bad_entry_refuses_the_whole_plan_before_any_commit(self):
        self.write("tracked.md", "one\ntwo\n")
        self.write("settings.json", "{}\n")
        snap = self.old_snapshot()
        self.arm()
        rc, out = self.run_cli("--plan", str(self.plan(("tracked.md", "s"), ("settings.json", "s"))),
                               "--snapshot", str(snap))
        self.assert_refused(rc, out, "governance")


class MidRunStops(Base):
    def test_a_rejecting_commit_hook_stops_with_the_index_left_empty(self):
        hooks = self.tmp / "failhooks"
        hooks.mkdir()
        hook = hooks / "pre-commit"
        hook.write_text("#!/bin/sh\necho rejected by hook >&2\nexit 1\n", encoding="utf-8", newline="\n")
        hook.chmod(hook.stat().st_mode | stat.S_IEXEC)
        self.git("config", "core.hooksPath", str(hooks))
        self.write("tracked.md", "one\ntwo\n")
        self.write("second.md", "s\n")
        head = self.head()
        rc, out = self.run_cli("--plan", str(self.plan(("tracked.md", "a"), ("second.md", "b"))),
                               "--snapshot", str(self.old_snapshot()))
        self.assertEqual(rc, 2, out)
        self.assertIn("rejected by hook", out)
        self.assertEqual(self.head(), head)
        self.assertEqual(self.staged(), [])
        self.assertEqual(sorted(self.git("status", "--porcelain").stdout.split()),
                         sorted(["M", "tracked.md", "??", "second.md"]))

    def test_a_commit_that_swept_in_another_path_is_reported_as_a_stop(self):
        self.write("tracked.md", "one\ntwo\n")
        self.write("other.md", "theirs\n")
        snap = self.old_snapshot()
        real_add = cwf._stage

        def racing_stage(repo, rel):
            real_add(repo, rel)
            self.git("add", "other.md")   # another session stages in the window

        cwf._stage = racing_stage
        try:
            rc, out = self.run_cli("--plan", str(self.plan(("tracked.md", "s"))), "--snapshot", str(snap))
        finally:
            cwf._stage = real_add
        self.assertEqual(rc, 2, out)
        self.assertIn("staged set", out)
        # nothing was committed, and the other session's staged path was left alone
        self.assertEqual(self.commit_count(), 1)
        self.assertEqual(self.staged(), ["other.md"])


if __name__ == "__main__":
    unittest.main()
