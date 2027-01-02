"""The walk-price validity table must cover every doctrine version that can move a walk, and every
skill that acts on a stored walk must read that table instead of keeping its own list of versions.

Four skills each kept a hand-written list, and none was updated for v4.88. Stdlib only.
Run: python tools/test_walk_validity.py
"""
import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TABLE = REPO / "acquisition-underwriting" / "references" / "walk-validity.md"
INDEX = REPO / "acquisition-underwriting" / "references" / "version-index.md"
POINTER = "references/walk-validity.md"
READERS = ("loi-generation/SKILL.md", "loi-generation/references/qc-gate.md", "loi-generation/references/notion-logging.md",
           "deal-execution/SKILL.md", "acquisition-proposal-generation/SKILL.md",
           "acquisition-underwriting/references/floors-and-scorecard.md")
FIRST = (4, 37)  # the blanket rule: every walk solved before v4.37 is stale


def version(text):
    return tuple(int(n) for n in text.split("."))


def rows(path):
    """{version: [cells, ...]} for the table rows that start with a version (v4.40 has two in the index)."""
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"\|\s*v(\d+\.\d+)\s*\|", line)
        if m:
            out.setdefault(version(m.group(1)), []).append([c.strip() for c in line.strip().strip("|").split("|")])
    return out


def body(path):
    """A skill's text without its changelog, which may quote old rules."""
    return re.split(r"^## Changelog", path.read_text(encoding="utf-8"), flags=re.M)[0]


class WalkValidityTests(unittest.TestCase):
    def test_every_version_that_changed_a_constant_has_a_row(self):
        index, table = rows(INDEX), rows(TABLE)
        self.assertGreater(len(index), 40, "version index not parsed")
        # Column 5 is "Constants changed". Anything but "none" can move a walk, so it needs a ruling.
        need = {v for v, found in index.items() if v >= FIRST
                and any(not c[4].lower().startswith(("none", "n/a")) for c in found)}
        self.assertEqual(sorted(need - set(table)), [], "add a row to walk-validity.md, even if the answer is 'No'")

    def test_each_row_is_dated_as_in_the_index_and_answers_yes_or_no(self):
        index = rows(INDEX)
        for v, found in rows(TABLE).items():
            [cells] = found
            self.assertIn(cells[1], [c[1] for c in index[v]], v)
            self.assertRegex(cells[2], r"^(Yes|No)\b", v)
            self.assertTrue(cells[3], v)

    def test_v4_88_is_in_force(self):
        [row] = rows(TABLE)[(4, 88)]
        self.assertTrue(row[2].startswith("Yes"))
        self.assertIn("1970", row[3])
        self.assertIn("lease-up", row[3])

    def test_solver_and_noi_changes_marked_none_have_a_row(self):
        # "Constants changed: none", but each changed how a walk is computed.
        for v in ((4, 52), (4, 54), (4, 64), (4, 66)):
            self.assertIn(v, rows(TABLE))

    def test_readers_point_at_the_table_and_keep_no_list(self):
        for name in READERS:
            text = body(REPO / name)
            self.assertIn(POINTER, text, name)
            self.assertNotRegex(text, r"re-solved under v4\.5|solved before v4\.5|solved (?:on or after|under) (?:`acquisition-underwriting` )?v4\.37 or later", name)


if __name__ == "__main__":
    unittest.main()
