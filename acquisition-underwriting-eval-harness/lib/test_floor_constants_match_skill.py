"""diff_verdict.py keeps its own copies of the DSCR and yield-on-cost floors. The governor drift
probe does not read .py files in this repo, so a copy could drift unnoticed (OI-204). These tests
compare each copy with the floor stated in acquisition-underwriting/SKILL.md, and fail if that
line can no longer be found."""
import re
import sys
import unittest
from pathlib import Path

LIB = Path(__file__).resolve().parent
sys.path.insert(0, str(LIB))
import diff_verdict  # noqa: E402

SKILL = LIB.parents[1] / "acquisition-underwriting" / "SKILL.md"


def stated_floor(text, bullet, number):
    """The one floor value stated in the bullet that starts with `bullet`."""
    lines = [ln for ln in text.splitlines() if ln.startswith("- **" + bullet)]
    if len(lines) != 1:
        raise AssertionError("expected one %r bullet in SKILL.md, found %d" % (bullet, len(lines)))
    found = {float(v) for v in re.findall(number, lines[0])}
    if len(found) != 1:  # a history note ("raised from ...") must not be read as the floor
        raise AssertionError("expected one floor value in the %r bullet, found %s" % (bullet, sorted(found)))
    return found.pop()


DSCR = ("DSCR floor", r"(?:≥|>=|>)\s*(\d+\.\d+)x")
YOC = ("Yield floor:", r"YoC\s*(?:≥|>=|>)\s*(\d+(?:\.\d+)?)%")


class FloorConstantsMatchSkill(unittest.TestCase):
    def setUp(self):
        self.text = SKILL.read_text(encoding="utf-8")

    def test_dscr(self):
        self.assertEqual(diff_verdict._CANON_DSCR_FLOOR, stated_floor(self.text, *DSCR))

    def test_yield_on_cost(self):
        self.assertEqual(diff_verdict._CANON_YOC_FLOOR, stated_floor(self.text, *YOC))

    def test_a_missing_or_doubled_bullet_fails(self):
        for text in ("", "- **Yield floor:** YoC >9%\n- **Yield floor:** YoC >8%"):
            with self.assertRaises(AssertionError):
                stated_floor(text, *YOC)

    def test_a_bullet_stating_two_floors_fails(self):
        for text, spec in (("- **DSCR floor:** raised from \u22651.11x; must be \u22652.22x", DSCR),
                           ("- **Yield floor:** was YoC >1%, now YoC >2%", YOC)):
            with self.assertRaises(AssertionError):
                stated_floor(text, *spec)


if __name__ == "__main__":
    unittest.main()
