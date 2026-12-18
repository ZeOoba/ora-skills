"""Tests for doctrine_hash -- the SKILL.md + operative-references hash and snapshot helper."""

import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lib.doctrine_hash import doctrine_hash, snapshot  # noqa: E402
from lib.doctrine_skip_gate import OPERATIVE_REFERENCES  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = """---
name: x
---

# Skill (v1.0)

## BODY
rule one
"""


def put(path, text, newline="\n"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text.replace("\n", newline))


def make_skill(root):
    put(os.path.join(root, "SKILL.md"), SKILL)
    for name in OPERATIVE_REFERENCES:
        put(os.path.join(root, "references", name), "# " + name + "\nbody of " + name + "\n")
    put(os.path.join(root, "references", "version-index.md"), "| v1 | 2026-01-01 |\n")
    put(os.path.join(root, "references", "non-operative.md"), "reporting text\n")


class HashTests(unittest.TestCase):
    def setUp(self):
        self._d = tempfile.TemporaryDirectory()
        self.addCleanup(self._d.cleanup)
        self.root = os.path.join(self._d.name, "skill")
        make_skill(self.root)
        self.base = doctrine_hash(self.root)

    def test_stable_and_hex(self):
        self.assertEqual(doctrine_hash(self.root), self.base)
        self.assertEqual(len(self.base), 64)

    def test_changes_when_skill_or_any_operative_file_changes(self):
        for name in ["SKILL.md"] + list(OPERATIVE_REFERENCES):
            path = os.path.join(self.root, name if name == "SKILL.md" else os.path.join("references", name))
            with open(path, "a", encoding="utf-8") as f:
                f.write("changed\n")
            self.assertNotEqual(doctrine_hash(self.root), self.base, name)
            make_skill(self.root)
            self.assertEqual(doctrine_hash(self.root), self.base)

    def test_unchanged_by_version_index_or_non_operative_reference(self):
        put(os.path.join(self.root, "references", "version-index.md"), "| v2 | 2026-12-18 |\n")
        put(os.path.join(self.root, "references", "non-operative.md"), "different\n")
        put(os.path.join(self.root, "references", "brand-new.md"), "new\n")
        self.assertEqual(doctrine_hash(self.root), self.base)

    def test_crlf_is_normalized(self):
        put(os.path.join(self.root, "SKILL.md"), SKILL, newline="\r\n")
        self.assertEqual(doctrine_hash(self.root), self.base)

    def test_missing_operative_file_changes_hash(self):
        os.remove(os.path.join(self.root, "references", OPERATIVE_REFERENCES[0]))
        self.assertNotEqual(doctrine_hash(self.root), self.base)

    def test_snapshot_round_trip_feeds_skip_gate(self):
        snap = os.path.join(self._d.name, "snap")
        put(os.path.join(snap, "references", "stale-leftover.md"), "old\n")
        snapshot(self.root, snap)
        self.assertFalse(os.path.exists(os.path.join(snap, "references", "stale-leftover.md")))
        self.assertTrue(os.path.isfile(os.path.join(snap, "SKILL.md")))
        for name in OPERATIVE_REFERENCES:
            self.assertTrue(os.path.isfile(os.path.join(snap, "references", name)), name)
        self.assertFalse(os.path.exists(os.path.join(snap, "references", "version-index.md")))
        self.assertEqual(doctrine_hash(snap), self.base)

        def gate():
            return subprocess.run(
                [sys.executable, os.path.join(HERE, "doctrine_skip_gate.py"),
                 "--prior", os.path.join(snap, "SKILL.md"), "--current", os.path.join(self.root, "SKILL.md"),
                 "--prior-refs", os.path.join(snap, "references"),
                 "--current-refs", os.path.join(self.root, "references")],
                capture_output=True, text=True).returncode

        self.assertEqual(gate(), 0)  # nothing changed -> SKIP
        with open(os.path.join(self.root, "references", OPERATIVE_REFERENCES[3]), "a", encoding="utf-8") as f:
            f.write("edit\n")
        self.assertEqual(gate(), 10)  # operative reference changed -> RUN

    def test_cli_prints_hash_and_snapshots(self):
        snap = os.path.join(self._d.name, "cli-snap")
        res = subprocess.run([sys.executable, os.path.join(HERE, "doctrine_hash.py"),
                              "--skill-dir", self.root, "--snapshot", snap],
                             capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stdout.strip(), self.base)
        self.assertTrue(os.path.isfile(os.path.join(snap, "SKILL.md")))

    def test_missing_skill_md_is_exit_2_no_stdout_no_snapshot(self):
        os.remove(os.path.join(self.root, "SKILL.md"))
        snap = os.path.join(self._d.name, "never-written")
        for extra in ([], ["--snapshot", snap]):
            res = subprocess.run([sys.executable, os.path.join(HERE, "doctrine_hash.py"),
                                  "--skill-dir", self.root] + extra, capture_output=True, text=True)
            self.assertEqual(res.returncode, 2)
            self.assertEqual(res.stdout, "")
            self.assertIn("SKILL.md", res.stderr)
        self.assertFalse(os.path.exists(snap))

    def test_missing_skill_dir_is_exit_2(self):
        res = subprocess.run([sys.executable, os.path.join(HERE, "doctrine_hash.py"),
                              "--skill-dir", os.path.join(self._d.name, "nope")],
                             capture_output=True, text=True)
        self.assertEqual((res.returncode, res.stdout), (2, ""))

    def test_snapshot_directory_hash_equals_source_hash(self):
        snap = os.path.join(self._d.name, "snap-eq")
        res = subprocess.run([sys.executable, os.path.join(HERE, "doctrine_hash.py"),
                              "--skill-dir", self.root, "--snapshot", snap],
                             capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        again = subprocess.run([sys.executable, os.path.join(HERE, "doctrine_hash.py"),
                                "--skill-dir", snap], capture_output=True, text=True)
        self.assertEqual(again.stdout.strip(), res.stdout.strip())
        self.assertEqual(again.stdout.strip(), doctrine_hash(self.root))

    def _cli(self, skill_dir, snap):
        return subprocess.run([sys.executable, os.path.join(HERE, "doctrine_hash.py"),
                               "--skill-dir", skill_dir, "--snapshot", snap], capture_output=True, text=True)

    def _assert_refused_sources_survive(self, skill_dir, snap):
        before = {n: open(os.path.join(self.root, *n.split("/")), "rb").read()
                  for n in ["SKILL.md"] + ["references/" + r for r in OPERATIVE_REFERENCES]}
        res = self._cli(skill_dir, snap)
        self.assertEqual(res.returncode, 2, res.stderr)
        self.assertEqual(res.stdout, "")
        self.assertTrue(res.stderr.strip())
        for n, data in before.items():
            with open(os.path.join(self.root, *n.split("/")), "rb") as f:
                self.assertEqual(f.read(), data, n)

    def test_snapshot_equal_to_skill_dir_is_refused_sources_survive(self):
        self._assert_refused_sources_survive(self.root, self.root)

    def test_snapshot_inside_skill_dir_is_refused_sources_survive(self):
        self._assert_refused_sources_survive(self.root, os.path.join(self.root, "references"))

    def test_skill_dir_inside_snapshot_is_refused_sources_survive(self):
        self._assert_refused_sources_survive(self.root, os.path.dirname(self.root))

    def test_path_alias_of_skill_dir_is_refused_sources_survive(self):
        # Each platform gets a real alias, so this never skips: CI runs on Linux with a zero-skip baseline.
        if os.name == "nt":
            alias = "\\\\?\\" + os.path.abspath(self.root)
        else:
            alias = os.path.join(self._d.name, "alias")
            os.symlink(os.path.abspath(self.root), alias)
        self._assert_refused_sources_survive(self.root, alias)
        self._assert_refused_sources_survive(self.root, os.path.join(alias, "snap"))

    def test_prior_halves_from_one_snapshot_catch_a_skill_md_only_revert(self):
        # SKILL.md and an operative reference change together and are snapshotted; SKILL.md alone is then
        # reverted. Both prior halves come from the snapshot, so the skip gate must return RUN, not SKIP.
        skill = os.path.join(self.root, "SKILL.md")
        ref = os.path.join(self.root, "references", OPERATIVE_REFERENCES[3])
        original = open(skill, "rb").read()
        with open(skill, "ab") as f:
            f.write(b"rule two\n")
        with open(ref, "ab") as f:
            f.write(b"edit\n")
        snap = os.path.join(self._d.name, "snap-revert")
        snapshot(self.root, snap)
        with open(skill, "wb") as f:
            f.write(original)

        def gate(prior_skill):
            return subprocess.run(
                [sys.executable, os.path.join(HERE, "doctrine_skip_gate.py"),
                 "--prior", prior_skill, "--current", skill,
                 "--prior-refs", os.path.join(snap, "references"),
                 "--current-refs", os.path.join(self.root, "references")],
                capture_output=True, text=True).returncode

        self.assertEqual(gate(os.path.join(snap, "SKILL.md")), 10)


if __name__ == "__main__":
    unittest.main()
