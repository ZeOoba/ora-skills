"""hash_diff_buckets.py must never archive a canonical file."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "hash_diff_buckets.py"


class HashDiffTests(unittest.TestCase):
    def setUp(self):
        self._d = tempfile.TemporaryDirectory()
        self.addCleanup(self._d.cleanup)
        self.root = Path(self._d.name)
        self.canon = self.root / "canon"
        self.cand = self.root / "cand"
        for d in (self.canon, self.cand):
            d.mkdir()
            (d / "lease.txt").write_text("same", encoding="utf-8")

    def run_tool(self, cand, canon, *flags):
        return subprocess.run(
            [sys.executable, str(SCRIPT), str(cand), str(canon), "--report",
             str(self.root / "r.md"), *flags], capture_output=True, text=True)

    def test_refuses_equal_and_nested_trees(self):
        for cand, canon in ((self.canon, self.canon), (self.root, self.canon),
                            (self.canon, self.root)):
            p = self.run_tool(cand, canon, "--apply")
            self.assertEqual(p.returncode, 1, p.stdout)
            self.assertTrue((self.canon / "lease.txt").exists())

    def test_apply_archives_only_the_candidate_and_does_not_rescan_it(self):
        self.assertEqual(self.run_tool(self.cand, self.canon, "--apply").returncode, 0)
        self.assertTrue((self.canon / "lease.txt").exists())
        self.assertTrue((self.cand / "_archived" / "lease.txt").exists())
        again = self.run_tool(self.cand, self.canon, "--apply")
        self.assertIn("IDENTICAL: 0", again.stdout)
        self.assertTrue((self.cand / "_archived" / "lease.txt").exists())

    def test_archive_or_report_inside_canonical_is_refused(self):
        (self.canon / "sub").mkdir()
        (self.canon / "sub" / "copy.txt").write_text("same", encoding="utf-8")
        (self.canon / "lease.txt").write_text("different", encoding="utf-8")
        p = self.run_tool(self.cand, self.canon, "--apply", "--archive-dir", str(self.canon))
        self.assertEqual(p.returncode, 1)
        p = self.run_tool(self.cand, self.canon, "--apply", "--archive-dir", str(self.root))
        self.assertEqual(p.returncode, 1)
        p = self.run_tool(self.cand, self.canon, "--report", str(self.canon / "lease.txt"))
        self.assertEqual(p.returncode, 1)
        self.assertEqual((self.canon / "lease.txt").read_text(encoding="utf-8"), "different")

    def test_earlier_archive_copy_is_not_overwritten(self):
        self.run_tool(self.cand, self.canon, "--apply")
        (self.cand / "lease.txt").write_text("same", encoding="utf-8")
        (self.cand / "_archived" / "lease.txt").write_text("first", encoding="utf-8")
        self.run_tool(self.cand, self.canon, "--apply")
        self.assertEqual((self.cand / "_archived" / "lease.txt").read_text(encoding="utf-8"), "first")
        self.assertTrue((self.cand / "lease.txt").exists())

    def test_other_spellings_and_links_never_move_canonical(self):
        link = self.cand / "link"
        if os.name == "nt":
            alias = "\\\\?\\" + str(self.canon.resolve())
            subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(self.canon)],
                           check=True, capture_output=True)
            self.addCleanup(os.rmdir, link)
        else:
            alias = self.root / "alias"
            alias.symlink_to(self.canon, target_is_directory=True)
            link.symlink_to(self.canon, target_is_directory=True)
        self.assertEqual(self.run_tool(alias, self.canon, "--apply").returncode, 1)
        self.run_tool(self.cand, self.canon, "--apply")
        self.assertEqual((self.canon / "lease.txt").read_text(encoding="utf-8"), "same")


if __name__ == "__main__":
    unittest.main()
