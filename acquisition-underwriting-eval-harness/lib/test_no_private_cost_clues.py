"""Private replacement-cost figures must stay out of the harness (2026-12-19).

This repo is public; the RCT rows are not. Goldens, fixtures, code and docs state only whether
the Basis floor breached or cleared. Reports the file and line or JSON path, never the value.
A pattern check, not proof: a rebaseline still needs a reader to look for other phrasings.
"""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASIS_CAP = 25.0
# Made-up, impossible values, exempt in these two files only.
SYNTHETIC = re.compile(r"Basis (?:99\.0|98\.0|98)%")
SYNTHETIC_FILES = {"diff_verdict.py", "test_diff_verdict.py"}

_NUM = r"~?\d+(?:\.\d+)?(?:\s*[-\u2013]\s*\d+(?:\.\d+)?)?"
_PCT = _NUM + r"\s*(?:%|percent)\+?"
_PATTERNS = tuple(re.compile(p, re.I) for p in (
    _PCT + r"\s+(?:discount|below\s+(?:the\s+)?(?:adjusted\s+)?(?:RCT|replacement|LOW\b|POINT\b|HIGH\b))",
    # "discount ... 12%" in one clause, unless the number is the public floor or cap
    r"discount(?:(?!floor|cap\b|top-of-scale|withheld)[^.;]){0,60}?(?<![\d.\u2265])" + _PCT
    + r"(?!\s+(?:vintage|floor|cap|top-of-scale))",
    r"\bwalk(?:[ -]price)?(?:\s+to\s+floors?)?\s*(?:of|at|is|was|=|:)?\s*~?(?:\$|USD)\s?\d",
    _PCT + r"\s+of the summed[^.;]{0,40}walk",
    r"clears at POINT\s+\d",
    # a Basis result percentage in the same clause, unless the number is the public floor or cap
    r"\bbasis\b(?:(?!floor|cap\b|yield|yoc|irr|dscr)[^.;]){0,40}?(?<![\d.])" + _PCT
    + r"(?!\s+(?:vintage|floor|cap|top-of-scale))",
    r"\bbasis score\s*(?:of|at|is|was|=|:)?\s*~?(?!0(?:\.0+)?(?![\d.])|25(?:\.0+)?(?![\d.]))\d",
    r"\bbasis\s*(?:of|at|is|was|=|:)?\s*~?(?!0(?:\.0+)?/|25(?:\.0+)?/)\d+(?:\.\d+)?/25\b",
))


def text_hits(text, name=""):
    if name in SYNTHETIC_FILES:
        text = SYNTHETIC.sub("", text)
    return [i for i, p in enumerate(_PATTERNS) if p.search(text)]


def partial_basis_paths(node, path="$"):
    """Paths of Basis scores strictly between 0 and the cap, and of Economics totals that are
    not explained by a 0 or capped Basis plus Yield. The pre-v03 archive block is
    skipped: it was scored on the retired RCT v02 table."""
    if isinstance(node, dict):
        econ = node.get("economics")
        if isinstance(econ, (int, float)) and econ:
            bd = node.get("category_breakdown") or {}
            basis, yld = bd.get("basis"), bd.get("yield") or 0
            ok = econ == BASIS_CAP if basis is None else abs(econ - basis - yld) < 0.05
            if not ok:
                yield f"{path}.economics"
        for k, v in node.items():
            if k == "archived_pre_v03_reference":
                continue
            if k.lower() == "basis" and isinstance(v, (int, float)) and 0 < v < BASIS_CAP:
                yield f"{path}.{k}"
            yield from partial_basis_paths(v, f"{path}.{k}")
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from partial_basis_paths(v, f"{path}[{i}]")


class TestShippedFilesCarryNoCostClues(unittest.TestCase):
    def test_text(self):
        files = [*ROOT.glob("golden_set/*"), *ROOT.glob("fixtures/*.*"),
                 *(p for p in ROOT.glob("lib/*.py") if p.name != Path(__file__).name),
                 *ROOT.glob("*.py"), ROOT / "SKILL.md", *ROOT.glob("references/*.md")]
        self.assertGreaterEqual(len(files), 10)
        for p in files:
            for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
                if text_hits(line, p.name):
                    self.fail(f"{p.name}:{n}: private replacement-cost detail")

    def test_scores(self):
        for p in [*ROOT.glob("golden_set/*.json"), *ROOT.glob("fixtures/*.json")]:
            with self.subTest(file=p.name):
                self.assertEqual(list(partial_basis_paths(json.loads(p.read_text(encoding="utf-8")))), [])


class TestCheckerCatchesClues(unittest.TestCase):
    def test_bad_text_is_flagged(self):  # synthetic numbers only
        for bad in ("Basis breached (12.3% discount to RCT)", "12.3-14.5% discount to the adjusted LOW",
                    "realized ~12% discount clears", "12%+ discount", "discount to ~12.3-14.5%",
                    "discount % moves (about 12.3%)", "Walk price to floors ~$1.00-2.00M",
                    "~10-12% of the summed per-building basis-floor walk", "clears at POINT 12.3%",
                    "Basis 12.3% vs 65% floor", "discount: 12.3%", "12.3 percent discount",
                    "discount to RCT v03 Columbus LOW was 12.3%", "walk price ~$1.2M", "Basis 12.3/25", "Basis breached (12.3% vs 65% floor)",
                    "Basis breached at 12.3% vs the 65% floor", "12.3% below LOW", "Basis score 7.1",
                    "walk price USD 1,234,000", "Basis 99.0% vs 65% floor"):
            with self.subTest(text=bad):
                self.assertTrue(text_hits(bad))

    def test_safe_text_passes(self):
        for ok in ("below the 65% vintage-ramp floor; discount withheld", "YoC 6.14-6.73% vs 8.0% floor",
                   "its discount stays above the 76% cap", "Basis 25.0/25", "Basis BREACHING (0/25)", "Basis score 25.0", "Basis score 0",
                   "Basis breached (below the 65% vintage-ramp floor for 1987)",
                   "scoring used the listed price, a discount to the 65% vintage-ramp floor"):
            with self.subTest(text=ok):
                self.assertEqual(text_hits(ok), [])

    def test_captured_scores_in_code_are_checked(self):
        import ast
        src = (ROOT / "fixtures" / "self_test_result.py").read_text(encoding="utf-8")
        for node in ast.walk(ast.parse(src)):
            if isinstance(node, ast.Dict):
                for k, v in zip(node.keys, node.values):
                    if isinstance(k, ast.Constant) and str(k.value).lower() == "basis":
                        self.assertIn(ast.literal_eval(v), (0.0, BASIS_CAP))

    def test_partial_basis_is_flagged(self):
        run = {"runs": [{"category_breakdown": {"basis": b}} for b in (0.0, 25.0, None, 1.5)]}
        self.assertEqual(list(partial_basis_paths({"Basis": 1.5})), ["$.Basis"])
        self.assertEqual(list(partial_basis_paths({"economics": 7.1, "category_breakdown": None})),
                         ["$.economics"])
        self.assertEqual(list(partial_basis_paths(run)), ["$.runs[3].category_breakdown.basis"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
