"""Tests for `extract_revisions.py --text` (readable, revision-marked text for the
psa-redline-checker agent, which cannot open a .docx). Stdlib unittest."""
import os, subprocess, sys, tempfile, unittest, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "scripts", "extract_revisions.py")
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def r(text, fmt="", tag="t"):
    return f'<w:r><w:rPr>{fmt}</w:rPr><w:{tag} xml:space="preserve">{text}</w:{tag}></w:r>'


STRIKE = '<w:strike/><w:color w:val="FF0000"/>'
DBL = '<w:u w:val="double"/><w:color w:val="0000FF"/>'
LINK = '<w:rStyle w:val="Hyperlink"/><w:u w:val="single"/><w:color w:val="0000FF"/>'


def run(body, name="psa.docx", extra=None):
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, name)
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("word/document.xml",
                       f'<w:document xmlns:w="{W}"><w:body>{body}</w:body></w:document>')
            for n, x in (extra or {}).items():
                z.writestr(n, x)
        p = subprocess.run([sys.executable, SCRIPT, path, "--text"], capture_output=True,
                           text=True, encoding="utf-8", timeout=60)
        return p.returncode, p.stdout, p.stderr


class MarkedText(unittest.TestCase):
    def test_tracked_changes_are_marked_in_place(self):
        body = ('<w:p>' + r("Deposit is ")
                + '<w:del w:author="S">' + r("refundable", tag="delText") + '</w:del>'
                + '<w:ins w:author="S">' + r("non-refundable") + '</w:ins>' + r(" at signing.") + '</w:p>')
        code, out, err = run(body)
        self.assertEqual(code, 0, err)
        self.assertIn("Deposit is [DELETE: refundable][INSERT: non-refundable] at signing.", out)

    def test_moves_are_marked(self):
        body = '<w:p><w:moveFrom w:author="S">' + r("old spot") + '</w:moveFrom></w:p>'
        self.assertIn("[MOVE-FROM: old spot]", run(body)[1])

    def test_compare_tool_formatting_is_marked(self):
        body = '<w:p>' + r("Survival: ") + r("twelve", STRIKE) + r("three", DBL) + r(" months") + '</w:p>'
        code, out, err = run(body)
        self.assertEqual(code, 0, err)
        self.assertIn("Survival: [DELETE: twelve][INSERT: three] months", out)

    def test_clean_document_keeps_every_word_and_marks_nothing(self):
        body = '<w:p>' + r("See ") + r("the site", LINK) + '</w:p><w:p>' + r("Second.") + '</w:p>'
        code, out, _ = run(body)
        self.assertEqual(code, 1)
        self.assertIn("See the site", out)
        self.assertIn("Second.", out)
        text = out.split("=== word/document.xml ===", 1)[1]  # skip the legend line
        self.assertNotIn("[INSERT", text)
        self.assertNotIn("[DELETE", text)

    def test_characters_outside_cp1252_survive_a_redirect(self):
        code, out, err = run('<w:p>' + r("Cap \u2264 \u201cten\u201d \u2192 closing") + '</w:p>')
        self.assertEqual(code, 1, err)
        self.assertIn("Cap \u2264 \u201cten\u201d \u2192 closing", out)

    def test_ambiguous_document_keeps_the_hard_stop_code(self):
        code, out, _ = run('<w:p>' + r("Plain.") + '</w:p>', name="PSA seller redline.docx")
        self.assertEqual(code, 2)
        self.assertIn("AMBIGUOUS", out)

    def test_footnotes_comments_and_automatic_numbers(self):
        body = '<w:p><w:pPr><w:numPr><w:numId w:val="1"/></w:numPr></w:pPr>' + r("Cap applies.") + '</w:p>'
        extra = {
            "word/footnotes.xml": f'<w:footnotes xmlns:w="{W}"><w:footnote><w:p>{r("Except fraud.")}</w:p></w:footnote></w:footnotes>',
            "word/comments.xml": f'<w:comments xmlns:w="{W}"><w:comment w:author="Counsel"><w:p>{r("Client will not agree.")}</w:p></w:comment></w:comments>',
        }
        code, out, _ = run(body, extra=extra)
        self.assertEqual(code, 0)
        self.assertIn("(auto-number) Cap applies.", out)
        self.assertIn("Except fraud.", out)
        self.assertIn("Counsel: Client will not agree.", out)


if __name__ == "__main__":
    unittest.main()
