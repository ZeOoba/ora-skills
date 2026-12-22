"""Tests for `extract_revisions.py --text` (readable, revision-marked text for the
psa-redline-checker agent, which cannot open a .docx) and for the shared detector
rules it depends on. Stdlib unittest."""
import json, os, subprocess, sys, tempfile, unittest, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "scripts", "extract_revisions.py")
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
STRICT = "http://purl.oclc.org/ooxml/wordprocessingml/main"
NS = (f'xmlns:w="{W}" xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
      'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"')


def r(text, fmt="", tag="t"):
    return f'<w:r><w:rPr>{fmt}</w:rPr><w:{tag} xml:space="preserve">{text}</w:{tag}></w:r>'


def p(*runs, ppr=""):
    return f'<w:p>{"<w:pPr>" + ppr + "</w:pPr>" if ppr else ""}{"".join(runs)}</w:p>'


def ins(x):
    return f'<w:ins w:author="S">{x}</w:ins>'


def dele(text):
    return '<w:del w:author="S">' + r(text, tag="delText") + '</w:del>'


STRIKE = '<w:strike/><w:color w:val="FF0000"/>'
DBL = '<w:u w:val="double"/><w:color w:val="0000FF"/>'
LINK = '<w:rStyle w:val="Hyperlink"/><w:u w:val="single"/><w:color w:val="0000FF"/>'


class Base(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.addCleanup(self._t.cleanup)

    def make(self, body, name="psa.docx", extra=None, raw=None):
        path = os.path.join(self._t.name, name)
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("word/document.xml",
                       raw or f'<w:document {NS}><w:body>{body}</w:body></w:document>')
            for n, x in (extra or {}).items():
                z.writestr(n, x)
        return path

    def call(self, path, *flags):
        q = subprocess.run([sys.executable, SCRIPT, path, *flags], capture_output=True,
                           text=True, encoding="utf-8", timeout=60)
        return q.returncode, q.stdout, q.stderr

    def text(self, body, **kw):
        code, out, err = self.call(self.make(body, **kw), "--text")
        return code, out.split("=== word/document.xml ===", 1)[-1], out + err


class MarkedText(Base):
    def test_tracked_changes_are_marked_in_place(self):
        code, t, _ = self.text(p(r("Deposit is "), dele("refundable"), ins(r("non-refundable")), r(" now.")))
        self.assertEqual(code, 0)
        self.assertIn("Deposit is {{DELETE: refundable}}{{INSERT: non-refundable}} now.", t)

    def test_moves(self):
        self.assertIn("{{MOVE-FROM: old}}",
                      self.text(p('<w:moveFrom w:author="S">' + r("old") + '</w:moveFrom>'))[1])

    def test_insertion_inside_a_move_from_reads_as_gone(self):
        t = self.text(p('<w:moveFrom w:author="S">' + ins(r("late text")) + '</w:moveFrom>'))[1]
        self.assertIn("{{MOVE-FROM: late text}}", t)

    def test_compare_tool_formatting(self):
        t = self.text(p(r("Survival: "), r("twelve", STRIKE), r("three", DBL), r(" months")))[1]
        self.assertIn("Survival: {{DELETE: twelve}}{{INSERT: three}} months", t)

    def test_clean_document(self):
        code, t, _ = self.text(p(r("See "), r("the site", LINK)) + p(r("Second.")))
        self.assertEqual(code, 1)
        self.assertIn("See the site", t)
        self.assertIn("Second.", t)
        self.assertNotIn("{{", t)

    def test_text_box_prints_once_and_never_as_live_deleted_text(self):
        box = p(r("Box "), dele("refundable"), ins(r("firm")))
        body = p('<w:r><mc:AlternateContent><mc:Choice><w:drawing><w:txbxContent>' + box
                 + '</w:txbxContent></w:drawing></mc:Choice><mc:Fallback><w:pict><w:txbxContent>' + box
                 + '</w:txbxContent></w:pict></mc:Fallback></mc:AlternateContent></w:r>', r("Anchor"))
        path = self.make(body)
        t = self.call(path, "--text")[1].split("===")[-1]
        self.assertEqual(t.count("refundable"), 1)
        self.assertIn("Box {{DELETE: refundable}}{{INSERT: firm}}", t)
        self.assertIn("Anchor", t)
        self.assertEqual(json.loads(self.call(path, "--json")[1])["delete_runs"], 1)

    def test_special_characters_are_never_dropped(self):
        run = ('<w:r><w:t>Unit 12</w:t><w:noBreakHyphen/><w:t>14 </w:t><w:sym w:font="Wingdings" w:char="F0FE"/></w:r>')
        eq = '<m:oMath><m:r><m:t>NOI/cap</m:t></m:r></m:oMath>'
        box = '<w:r><w:fldChar w:fldCharType="begin"><w:ffData><w:checkBox><w:checked/></w:checkBox></w:ffData></w:fldChar></w:r>'
        t = self.text(p(run, r(" Price = "), eq, box))[1]
        for s in ("Unit 12-14", "[symbol F0FE]", "Price = [equation: NOI/cap]", "[checkbox: checked]"):
            self.assertIn(s, t)

    def test_table_cells_and_rows_are_labelled(self):
        c = lambda x: f'<w:tc>{x}</w:tc>'
        body = ('<w:tbl><w:tr>' + c(p(r("Suite A"))) + c(p(r("5,000"))) + '</w:tr>'
                '<w:tr><w:trPr><w:del w:author="S"/></w:trPr>' + c(p(r("Suite B"))) + '</w:tr></w:tbl>')
        code, t, _ = self.text(body)
        self.assertEqual(code, 0)
        self.assertIn("[table 1 row 1 col 2] 5,000", t)
        self.assertIn("{{ROW DELETED}} Suite B", t)

    def test_deleted_paragraph_mark_is_a_revision(self):
        code, t, _ = self.text(p(r("One."), ppr='<w:rPr><w:del w:author="S"/></w:rPr>'))
        self.assertEqual(code, 0)
        self.assertIn("One.{{PARAGRAPH BREAK DELETED}}", t)

    def test_automatic_numbers_direct_and_through_style(self):
        styles = (f'<w:styles {NS}><w:style w:type="paragraph" w:styleId="H"><w:pPr><w:numPr/></w:pPr></w:style>'
                  '<w:style w:type="paragraph" w:styleId="H2"><w:basedOn w:val="H"/></w:style></w:styles>')
        t = self.text(p(r("Direct."), ppr='<w:numPr><w:numId w:val="1"/></w:numPr>')
                      + p(r("Styled."), ppr='<w:pStyle w:val="H2"/>'), extra={"word/styles.xml": styles})[1]
        self.assertIn("(auto-number) Direct.", t)
        self.assertIn("(auto-number) Styled.", t)

    def test_footnotes_and_comments(self):
        extra = {"word/footnotes.xml": f'<w:footnotes {NS}><w:footnote w:id="2">{p(r("Except fraud."))}</w:footnote></w:footnotes>',
                 "word/comments.xml": f'<w:comments {NS}><w:comment w:author="Counsel">{p(r("No."))}{p(r("Call me."))}</w:comment></w:comments>'}
        t = self.text(p(r("Cap applies."), '<w:r><w:footnoteReference w:id="2"/></w:r>'), extra=extra)[1]
        self.assertIn("Cap applies.[footnote 2]", t)
        self.assertIn("[footnote 2] Except fraud.", t)
        self.assertIn("Counsel: No. / Call me.", t)

    def test_paragraph_numbers_match_the_revision_list(self):
        path = self.make(p(r("Intro.")) + p(ins(r("New."))))
        self.assertIn("[para 1]", self.call(path)[1])
        self.assertIn("[para 1] {{INSERT: New.}}", self.call(path, "--text")[1])


class Detector(Base):
    def test_switched_off_strike_and_underline_are_live_text(self):
        for fmt in ('<w:strike w:val="false"/>', '<w:strike w:val="0"/>', '<w:dstrike w:val="off"/>'):
            code, t, _ = self.text(p(r("Live text.", fmt)))
            self.assertEqual(code, 1, fmt)
            self.assertNotIn("{{", t)
        t = self.text(p(r("gone", STRIKE), r("plain", '<w:u w:val="none"/><w:color w:val="0000FF"/>')))[1]
        self.assertIn("{{DELETE: gone}}plain", t)

    def test_summary_report_wording_in_a_clause_does_not_end_detection(self):
        t = self.text(p(r("Seller shall deliver a summary report. Original Price: ten."))
                      + p(r("refundable", STRIKE), r("firm", DBL)))[1]
        self.assertIn("{{DELETE: refundable}}{{INSERT: firm}}", t)

    def test_real_summary_block_is_still_recognised(self):
        body = (p(r("x", STRIKE)) + p(r("Summary report: Litera Compare for Word")) + p(r("Document comparison done on 1/2/2026"))
                + p(r("Original DMS: base.docx")) + p(r("Legend", STRIKE)))
        d = json.loads(self.call(self.make(body), "--json")[1])
        self.assertEqual(d["summary_block"]["compare_base"], "base.docx")
        self.assertEqual(d["delete_runs"], 1)

    def test_compare_formatting_in_a_footnote_is_found(self):
        extra = {"word/footnotes.xml": f'<w:footnotes {NS}><w:footnote w:id="1">{p(r("old cap", STRIKE))}</w:footnote></w:footnotes>'}
        code, t, _ = self.text(p(r("Body.")), extra=extra)
        self.assertEqual(code, 0)
        self.assertIn("{{DELETE: old cap}}", t)

    def test_strike_carried_by_a_character_style(self):
        styles = (f'<w:styles {NS}><w:style w:type="character" w:styleId="DVD"><w:rPr><w:strike/></w:rPr></w:style></w:styles>')
        t = self.text(p(r("old", '<w:rStyle w:val="DVD"/>')), extra={"word/styles.xml": styles})[1]
        self.assertIn("{{DELETE: old}}", t)

    def test_struck_hyperlink_is_a_deletion(self):
        self.assertIn("{{DELETE: link}}", self.text(p(r("link", LINK + "<w:strike/>")))[1])

    def test_struck_text_inside_a_tracked_insertion_is_flagged(self):
        self.assertIn("{{INSERT, STRUCK: x}}", self.text(p(ins(r("x", STRIKE))))[1])

    def test_strict_ooxml_is_read(self):
        raw = f'<w:document xmlns:w="{STRICT}"><w:body>{p(r("Strict text."))}</w:body></w:document>'
        self.assertIn("Strict text.", self.text("", raw=raw)[1])

    def test_text_outside_any_known_paragraph_is_an_error_not_clean(self):
        code, _, allout = self.text("", raw='<x:document xmlns:x="urn:x"><x:p>Terms</x:p></x:document>')
        self.assertEqual(code, 3, allout)

    def test_ambiguous_keeps_the_hard_stop_code(self):
        code, _, allout = self.text(p(r("Plain.")), name="PSA seller redline.docx")
        self.assertEqual(code, 2)
        self.assertIn("AMBIGUOUS", allout)


class OutFile(Base):
    def test_out_writes_utf8_itself(self):
        path = self.make(p(r("\u00a7 4.2 \u201cDeposit\u201d \u2264 5%")))
        out = os.path.join(self._t.name, "psa.txt")
        code, stdout, err = self.call(path, "--text", "--out", out)
        self.assertEqual(code, 1, err)
        with open(out, encoding="utf-8") as f:
            self.assertIn("\u00a7 4.2 \u201cDeposit\u201d \u2264 5%", f.read())

    def test_out_never_overwrites_a_document(self):
        path = self.make(p(r("Body.")))
        with open(path, "rb") as f:
            before = f.read()
        self.assertEqual(self.call(path, "--text", "--out", path)[0], 3)
        with open(path, "rb") as f:
            self.assertEqual(f.read(), before)

    def test_out_needs_text_and_a_value(self):
        path = self.make(p(r("Body.")))
        self.assertEqual(self.call(path, "--out", os.path.join(self._t.name, "a.txt"))[0], 3)
        self.assertEqual(self.call(path, "--text", "--out")[0], 3)


if __name__ == "__main__":
    unittest.main()
