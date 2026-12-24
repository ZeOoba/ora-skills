"""Regression tests for pma_qc.py, run against the shipped fixtures.

The expected check ids are the recorded behaviour of the 34-check registry.
If a deliberate rule change moves them, update the sets in the same commit.
"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "scripts" / "pma_qc.py"


def run(path, *flags):
    p = subprocess.run([sys.executable, str(SCRIPT), str(path), "--json", *flags],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p


def failed_ids(p):
    data = json.loads(p.stdout)
    doc = data[0] if isinstance(data, list) else data
    rows = doc.get("failures") or doc.get("findings") or doc.get("results")
    return {r["id"] for r in rows}


class PmaQcTests(unittest.TestCase):
    def test_defective_form_blocks(self):
        p = run(HERE / "pm19_defective_fixture.txt")
        self.assertEqual(p.returncode, 1)
        ids = failed_ids(p)
        self.assertEqual(len(ids), 23)
        self.assertTrue({"P1", "P3", "P6", "P32", "P33"} <= ids, ids)

    def test_pm19_language_clears_both_pm19_checks(self):
        ids = failed_ids(run(HERE / "pm19_remediated_fixture.txt"))
        self.assertFalse({"P32", "P33"} & ids, ids)

    def test_remediated_form_fails_only_p33(self):
        # The fixture predates P33 and has no Owner countersignature threshold.
        p = run(HERE / "remediated_fixture.txt")
        self.assertEqual(failed_ids(p), {"P33"})
        self.assertEqual(p.returncode, 1)

    def test_unfilled_token_blocks_unless_allowed(self):
        text = (HERE / "remediated_fixture.txt").read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "agreement.txt"
            f.write_text(text + "\nThe fee is [FEE AMOUNT] per month.\n", encoding="utf-8")
            self.assertIn("P5", failed_ids(run(f)))
            self.assertNotIn("P5", failed_ids(run(f, "--allow-tokens")))

    def test_missing_file_is_an_error_not_clean(self):
        self.assertEqual(run(HERE / "does_not_exist.txt").returncode, 2)


if __name__ == "__main__":
    unittest.main()
