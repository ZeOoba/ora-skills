"""build_pdf.py: bare Operating Prompt files, line wrapping, and refusal of an unreadable file."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_pdf  # noqa: E402

VERSIONS = Path(__file__).resolve().parent.parent / "versions"


class ParseTests(unittest.TestCase):
    def test_bare_operating_prompt_is_used_whole(self):
        src = VERSIONS / "20261218_ORA_CoworkGlobalOperatingPrompt_v4_0.md"
        meta = build_pdf.parse_markdown(src)
        self.assertEqual((meta["version"], meta["effective"]), ("4.0", "2026-12-18"))
        self.assertEqual(meta["settings_block"], src.read_text(encoding="utf-8").strip())

    def test_fenced_version_is_still_read_from_its_fence(self):
        meta = build_pdf.parse_markdown(VERSIONS / "20261017_ORA_CoworkGlobalSettings_v3_0.md")
        self.assertTrue(meta["settings_block"].startswith("# IDENTITY"))

    def test_unreadable_file_is_refused_not_built_empty(self):
        with tempfile.TemporaryDirectory() as d:
            bad = Path(d) / "notes.md"
            bad.write_text("just some notes\n", encoding="utf-8")
            with self.assertRaises(SystemExit):
                build_pdf.parse_markdown(bad)


class WrapTests(unittest.TestCase):
    def test_long_bullet_folds_with_indent_and_loses_nothing(self):
        line = "- " + "word " * 60
        out = build_pdf.wrap_block(line)
        self.assertTrue(all(len(x) <= build_pdf.WRAP_COLS for x in out.split("\n")))
        self.assertTrue(all(x.startswith("  ") for x in out.split("\n")[1:]))
        self.assertEqual(out.split(), line.split())

    def test_short_lines_are_untouched(self):
        self.assertEqual(build_pdf.wrap_block("# A\n\n- b  c"), "# A\n\n- b  c")


if __name__ == "__main__":
    unittest.main()
