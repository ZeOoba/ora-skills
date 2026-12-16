#!/usr/bin/env python3
"""Tests for scripts/inspect_dirty.py (read-only triage inspection + settlement snapshot).

Stdlib only -- run with `python dirty-tree-triage/tests/test_inspect_dirty.py`.
Real git fixtures, same convention as test_scan_dirty_trees.py.
"""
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
import inspect_dirty as ind  # noqa: E402


class DirtyListing(RepoFixture):
    def test_lists_modified_and_untracked_files_with_facts(self):
        self.write("tracked.md", "one\ntwo\n")
        self.write("newdir/a.txt", "a\n")
        self.write("newdir/b.txt", "b\n")
        rows = {r["path"]: r for r in ind.dirty_files(str(self.repo))}
        self.assertEqual(sorted(rows), ["newdir/a.txt", "newdir/b.txt", "tracked.md"])
        self.assertEqual(rows["tracked.md"]["status"].strip(), "M")
        self.assertEqual(rows["newdir/a.txt"]["status"], "??")
        self.assertEqual(rows["tracked.md"]["size"], 8)
        self.assertAlmostEqual(rows["tracked.md"]["mtime"],
                               os.path.getmtime(self.repo / "tracked.md"), places=3)

    def test_path_with_spaces_is_not_quoted(self):
        self.write("a dir/my file.md", "x\n")
        paths = [r["path"] for r in ind.dirty_files(str(self.repo))]
        self.assertEqual(paths, ["a dir/my file.md"])

    def test_staged_entries_are_reported_as_staged(self):
        self.write("tracked.md", "one\ntwo\n")
        self.git("add", "tracked.md")
        rows = ind.dirty_files(str(self.repo))
        self.assertTrue(rows[0]["staged"])
        self.assertEqual(ind.staged_paths(str(self.repo)), ["tracked.md"])

    def test_listing_does_not_change_the_repo(self):
        self.write("tracked.md", "one\ntwo\n")
        before = self.git("status", "--porcelain").stdout
        head = self.head()
        ind.dirty_files(str(self.repo))
        ind.take_snapshot(str(self.repo))
        self.assertEqual(self.git("status", "--porcelain").stdout, before)
        self.assertEqual(self.head(), head)
        self.assertEqual(self.staged(), [])


class MirrorState(RepoFixture):
    def setUp(self):
        super().setUp()
        self.source = self.tmp / "skills-source"
        (self.source / "alpha").mkdir(parents=True)
        (self.source / "alpha" / "SKILL.md").write_text("alpha v2\n", encoding="utf-8", newline="")
        (self.source / "beta").mkdir()
        (self.source / "beta" / "SKILL.md").write_text("beta v2\n", encoding="utf-8", newline="")

    def test_same_differs_missing_and_no_source(self):
        self.write("skills/alpha/SKILL.md", "alpha v2\r\n")      # same modulo line endings
        self.write("skills/beta/SKILL.md", "beta v1\n")          # behind the source
        self.write("skills/beta/extra.md", "local\n")            # not in the source folder
        self.write("skills/gamma/SKILL.md", "gamma\n")           # no source folder at all
        self.write("notes.md", "x\n")                            # not a mirror path
        src = str(self.source)
        repo = str(self.repo)
        self.assertEqual(ind.mirror_state(repo, "skills/alpha/SKILL.md", src), "same")
        self.assertEqual(ind.mirror_state(repo, "skills/beta/SKILL.md", src), "differs")
        self.assertEqual(ind.mirror_state(repo, "skills/beta/extra.md", src), "not-in-source")
        self.assertEqual(ind.mirror_state(repo, "skills/gamma/SKILL.md", src), "no-source")
        self.assertIsNone(ind.mirror_state(repo, "notes.md", src))
        self.assertIsNone(ind.mirror_state(repo, "skills/alpha/SKILL.md", None))

    def test_local_only_skills_lists_folders_without_a_source_even_when_ignored(self):
        self.write("skills/alpha/SKILL.md", "alpha v2\n")
        self.write("skills/gamma/SKILL.md", "gamma\n")
        self.write("skills/_archive_2026/old/SKILL.md", "old\n")
        self.write(".gitignore", "/skills/*/\n")
        self.assertEqual(ind.local_only_skills(str(self.repo), str(self.source)), ["gamma"])

    def test_local_only_skills_is_empty_without_a_source_root(self):
        self.write("skills/gamma/SKILL.md", "gamma\n")
        self.assertEqual(ind.local_only_skills(str(self.repo), str(self.tmp / "nope")), [])


class Settlement(RepoFixture):
    def test_unchanged_files_settle_once_the_interval_has_passed(self):
        self.write("tracked.md", "one\ntwo\n")
        self.write("new.txt", "n\n")
        snap = ind.take_snapshot(str(self.repo))
        early = ind.compare_snapshot(str(self.repo), snap, min_minutes=15, now=snap["taken_at"] + 60)
        self.assertFalse(early["ok"])
        self.assertTrue(early["too_soon"])
        late = ind.compare_snapshot(str(self.repo), snap, min_minutes=15, now=snap["taken_at"] + 16 * 60)
        self.assertTrue(late["ok"])
        self.assertEqual(sorted(late["settled"]), ["new.txt", "tracked.md"])
        self.assertEqual(late["moved"], [])

    def test_an_edited_file_is_moved_and_a_new_dirty_file_is_new(self):
        p = self.write("tracked.md", "one\ntwo\n")
        snap = ind.take_snapshot(str(self.repo))
        p.write_text("one\ntwo\nthree\n", encoding="utf-8", newline="")
        os.utime(p, (time.time() + 5, time.time() + 5))
        self.write("later.txt", "x\n")
        res = ind.compare_snapshot(str(self.repo), snap, min_minutes=0, now=snap["taken_at"] + 1)
        self.assertFalse(res["ok"])
        self.assertEqual(res["moved"], ["tracked.md"])
        self.assertEqual(res["new"], ["later.txt"])

    def test_same_mtime_but_different_size_counts_as_moved(self):
        p = self.write("tracked.md", "one\ntwo\n")
        snap = ind.take_snapshot(str(self.repo))
        m = os.path.getmtime(p)
        p.write_text("one\ntwo\nthree\n", encoding="utf-8", newline="")
        os.utime(p, (m, m))
        res = ind.compare_snapshot(str(self.repo), snap, min_minutes=0, now=snap["taken_at"] + 1)
        self.assertEqual(res["moved"], ["tracked.md"])

    def test_a_file_no_longer_dirty_is_gone_not_moved(self):
        self.write("tracked.md", "one\ntwo\n")
        snap = ind.take_snapshot(str(self.repo))
        self.git("checkout", "-q", "--", "tracked.md")
        res = ind.compare_snapshot(str(self.repo), snap, min_minutes=0, now=snap["taken_at"] + 1)
        self.assertEqual(res["gone"], ["tracked.md"])
        self.assertEqual(res["moved"], [])

    def test_head_move_is_reported(self):
        self.write("tracked.md", "one\ntwo\n")
        snap = ind.take_snapshot(str(self.repo))
        self.write("other.md", "o\n")
        self.git("add", "other.md")
        self.git("commit", "-q", "-m", "other")
        res = ind.compare_snapshot(str(self.repo), snap, min_minutes=0, now=snap["taken_at"] + 1)
        self.assertTrue(res["head_moved"])
        self.assertFalse(res["ok"])


class Cli(RepoFixture):
    def run_cli(self, *args):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = ind.main(["--repo", str(self.repo), *args])
        return rc, buf.getvalue()

    def test_snapshot_then_compare_round_trip(self):
        self.write("tracked.md", "one\ntwo\n")
        snap_file = self.tmp / "snap.json"
        rc, _ = self.run_cli("--snapshot", str(snap_file))
        self.assertEqual(rc, 0)
        self.assertIn("tracked.md", json.loads(snap_file.read_text(encoding="utf-8"))["files"])
        rc, out = self.run_cli("--compare", str(snap_file))
        self.assertEqual(rc, 3, out)          # too soon
        snap = json.loads(snap_file.read_text(encoding="utf-8"))
        snap["taken_at"] -= 20 * 60
        snap_file.write_text(json.dumps(snap), encoding="utf-8")
        rc, out = self.run_cli("--compare", str(snap_file))
        self.assertEqual(rc, 0, out)

    def test_snapshot_refuses_to_write_inside_the_inspected_repo(self):
        self.write("tracked.md", "one\ntwo\n")
        rc, out = self.run_cli("--snapshot", str(self.repo / "snap.json"))
        self.assertEqual(rc, 1)
        self.assertFalse((self.repo / "snap.json").exists())

    def test_diff_prints_the_change_for_a_tracked_file(self):
        self.write("tracked.md", "one\ntwo\n")
        rc, out = self.run_cli("--diff", "tracked.md")
        self.assertEqual(rc, 0)
        self.assertIn("+two", out)

    def test_default_listing_prints_each_dirty_file(self):
        self.write("tracked.md", "one\ntwo\n")
        self.write("new.txt", "n\n")
        rc, out = self.run_cli()
        self.assertEqual(rc, 0)
        self.assertIn("tracked.md", out)
        self.assertIn("new.txt", out)


if __name__ == "__main__":
    unittest.main()
