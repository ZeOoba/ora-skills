"""Tests for split_preservation_check.py (unittest, temp dirs only)."""
import contextlib
import io
import tempfile
import unittest
from pathlib import Path

import split_preservation_check as chk

FM = "---\nname: demo\n---"
BASE_BODY = [
    "# Demo skill (v1.0.0)",
    "Intro line one.",
    "- rule alpha: DSCR 1.25",
    "- rule beta: LTV 65",
    "## Section Two",
    "- rule gamma: Basis 10",
    "- rule delta: Yield 8",
    "- rule epsilon: IRR 12",
]
POINTER = "Section Two: moved VERBATIM to `references/two.md`; read it first."
REF_H1 = "# demo - section two (moved VERBATIM)"
PROV = "Moved VERBATIM from SKILL.md in the test split."
CLEAN_ADDED = [POINTER, REF_H1, PROV]


def write(path, lines):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="")


class Case:
    def __init__(self, tmp):
        self.t = Path(tmp)
        self.base_refs = self.t / "base" / "references"
        self.new_refs = self.t / "new" / "references"
        write(self.base_refs / "old.md", ["# pre-existing", "- stays"])
        write(self.new_refs / "old.md", ["# pre-existing", "- stays"])
        write(self.t / "base" / "SKILL.md", FM.split("\n") + BASE_BODY)
        self.skill = FM.split("\n") + [
            "# Demo skill (v1.1.0)", "Intro line one.", "- rule alpha: DSCR 1.25",
            "- rule beta: LTV 65", POINTER]
        self.ref = [REF_H1, PROV, "## Section Two",
                    "- rule gamma: Basis 10", "- rule delta: Yield 8", "- rule epsilon: IRR 12"]
        self.allowed = list(CLEAN_ADDED)

    def run(self, version="1.1.0", extra=()):
        write(self.t / "new" / "SKILL.md", self.skill)
        write(self.new_refs / "two.md", self.ref)
        write(self.t / "allow.txt", self.allowed)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = chk.main([
                "--base-skill", str(self.t / "base" / "SKILL.md"),
                "--base-refs", str(self.base_refs),
                "--new-skill", str(self.t / "new" / "SKILL.md"),
                "--new-refs", str(self.new_refs),
                "--new-version", version,
                "--allow-line-file", str(self.t / "allow.txt"), *extra])
        return rc, out.getvalue()


class SplitCheckTests(unittest.TestCase):
    def case(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        return Case(d.name)

    def test_clean_split_passes_with_three_part_h1_bump(self):
        c = self.case()
        rc, out = c.run()
        self.assertEqual(rc, 0, out)
        self.assertIn("PASS", out)

    def test_undeclared_added_line_fails(self):
        c = self.case()
        c.ref.append("- brand new doctrine: Basis 5")
        rc, out = c.run()
        self.assertEqual(rc, 1)
        self.assertIn("UNDECLARED ADDED LINE", out)

    def test_declared_but_unused_fails(self):
        c = self.case()
        c.allowed.append("- never added line")
        rc, out = c.run()
        self.assertEqual(rc, 1)
        self.assertIn("declared but not added", out)

    def test_heading_with_new_doctrine_fails_unless_declared(self):
        c = self.case()
        c.ref.insert(0, "## Floor is now 9 percent (new rule)")
        rc, out = c.run()
        self.assertEqual(rc, 1)
        self.assertIn("UNDECLARED ADDED LINE", out)
        c.allowed.append("## Floor is now 9 percent (new rule)")
        rc, out = c.run()
        self.assertEqual(rc, 0, out)

    def test_pointer_with_new_doctrine_fails_unless_declared(self):
        c = self.case()
        sneaky = "See `references/two.md`: DSCR floor is now 1.10 for small deals."
        c.skill.append(sneaky)
        rc, out = c.run()
        self.assertEqual(rc, 1)
        self.assertIn("UNDECLARED ADDED LINE", out)
        c.allowed.append(sneaky)
        rc, out = c.run()
        self.assertEqual(rc, 0, out)

    def test_lost_line_fails(self):
        c = self.case()
        c.ref.remove("- rule delta: Yield 8")
        rc, out = c.run()
        self.assertEqual(rc, 1)
        self.assertIn("LOST", out)

    def test_duplicated_moved_line_fails(self):
        c = self.case()
        c.skill.append("- rule alpha: DSCR 1.25")
        rc, out = c.run()
        self.assertEqual(rc, 1)
        self.assertIn("DUPLICATED", out)

    def test_duplicate_declared_passes(self):
        c = self.case()
        c.skill.append("- rule alpha: DSCR 1.25")
        c.allowed.append("- rule alpha: DSCR 1.25")
        rc, out = c.run()
        self.assertEqual(rc, 0, out)

    def test_bullet_moved_out_of_order_fails(self):
        c = self.case()
        c.ref = [REF_H1, PROV, "## Section Two",
                 "- rule gamma: Basis 10", "- rule epsilon: IRR 12", "- rule delta: Yield 8"]
        rc, out = c.run()
        self.assertEqual(rc, 1)
        self.assertIn("ORDER BREAK at two.md:", out)

    def test_reorder_after_added_line_is_allowed(self):
        c = self.case()
        c.ref = [REF_H1, PROV, "## Section Two", "- rule gamma: Basis 10", "Note one.",
                 "- rule epsilon: IRR 12", "Note two.", "- rule delta: Yield 8"]
        c.allowed += ["Note one.", "Note two."]
        rc, out = c.run()
        self.assertEqual(rc, 0, out)

    def test_allow_line_file_is_required(self):
        with self.assertRaises(SystemExit):
            with contextlib.redirect_stderr(io.StringIO()):
                chk.main(["--base-skill", "a", "--base-refs", "b", "--new-skill", "c",
                          "--new-refs", "d", "--new-version", "1"])

    def test_preexisting_reference_changed_fails(self):
        c = self.case()
        write(c.new_refs / "old.md", ["# pre-existing", "- stays", "- sneaked"])
        rc, out = c.run()
        self.assertEqual(rc, 1)
        self.assertIn("pre-existing reference changed", out)

    def test_new_non_md_reference_fails(self):
        c = self.case()
        write(c.new_refs / "data.json", ["{}"])
        rc, out = c.run()
        self.assertEqual(rc, 1)
        self.assertIn("new non-.md reference: data.json", out)

    def test_permitted_move_is_reported_but_does_not_fail(self):
        c = self.case()
        c.ref = [REF_H1, PROV, "## Section Two", "- rule gamma: Basis 10", "Note one.",
                 "- rule epsilon: IRR 12", "Note two.", "- rule delta: Yield 8"]
        c.allowed += ["Note one.", "Note two."]
        rc, out = c.run()
        self.assertEqual(rc, 0, out)
        self.assertIn("PERMITTED MOVE at two.md:", out)

    def test_preamble_only_fails_for_line_below_first_heading(self):
        c = self.case()
        rc, out = c.run(extra=["--preamble-only", "two.md"])
        self.assertEqual(rc, 1)
        self.assertIn("base line from below the first '## ' heading", out)

    def test_preamble_only_clean_file_passes(self):
        c = self.case()
        # only preamble lines (Intro, alpha, beta) are moved into two.md; the rest stays in SKILL.md
        c.skill = FM.split("\n") + ["# Demo skill (v1.1.0)", POINTER, "## Section Two",
                                    "- rule gamma: Basis 10", "- rule delta: Yield 8", "- rule epsilon: IRR 12"]
        c.ref = [REF_H1, PROV, "Intro line one.", "- rule alpha: DSCR 1.25", "- rule beta: LTV 65"]
        rc, out = c.run(extra=["--preamble-only", "two.md"])
        self.assertEqual(rc, 0, out)
        self.assertNotIn("PREAMBLE-ONLY", out)

    def test_preamble_only_unknown_name_fails(self):
        c = self.case()
        rc, out = c.run(extra=["--preamble-only", "nope.md"])
        self.assertEqual(rc, 1)
        self.assertIn("not a created .md reference", out)


if __name__ == "__main__":
    unittest.main()
