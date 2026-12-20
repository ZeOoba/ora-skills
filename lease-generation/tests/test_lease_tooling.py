#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Regression tests for three defects found while building leases on the real ORA masters
(2026-12-19 review of lease-generation v1.4-v1.7).

A. docx_edit_engine: new H1/H2/H3 paragraphs came out unstyled and unnumbered on every ORA
   master. The auto-templates only accepted a heading WITHOUT its own <w:numPr>, and every
   heading on those masters carries one, so the template fell back to an empty <w:pPr>.
B. docx_edit_engine: the documented {"kind":"PAGEBREAK"} crashed with KeyError.
C. xref_audit: an unfilled {PARAM} from clause-modules.md was never reported, and tokens
   inside a table (where a rent schedule sits) were never looked at.

Run directly or through pytest; needs lxml and python-docx, like the other tests here.
"""

import glob
import io
import os
import re
import shutil
import sys
import tempfile
import unittest
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'scripts'))
import docx_edit_engine as dee  # noqa: E402
import xref_audit  # noqa: E402

from lxml import etree  # noqa: E402
from docx import Document  # noqa: E402
from docx.oxml import OxmlElement  # noqa: E402
from docx.oxml.ns import qn  # noqa: E402

FIXTURES = os.path.join(HERE, '..', '..', 'masterlease-jurisdiction-rebase', 'scripts', 'fixtures')
MASTERS = sorted(glob.glob(os.path.join(FIXTURES, '*_TEMPLATE.docx'))
                 + glob.glob(os.path.join(FIXTURES, 'v3.0_expected', '*_TEMPLATE.docx')))
LEVEL = {'H1': '0', 'H2': '1', 'H3': '2'}


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def engine(self, path, track=False):
        d = tempfile.mkdtemp(dir=self.tmp)
        dee._unpack(path, os.path.join(d, 'u'))
        return dee.Engine(os.path.join(d, 'u'), track=track)

    def make(self, build):
        doc = Document()
        build(doc)
        path = os.path.join(tempfile.mkdtemp(dir=self.tmp), 'lease.docx')
        doc.save(path)
        return path

    @staticmethod
    def num(p):
        """(numId, ilvl) set directly on the paragraph, or None."""
        n = p.find('w:pPr/w:numPr', dee.NS)
        if n is None:
            return None
        val = lambda tag: n.find('w:' + tag, dee.NS).get(dee.q('val')) if n.find('w:' + tag, dee.NS) is not None else None
        return val('numId'), val('ilvl')

    def last_heading1(self, e):
        return [p for p in e.P if e.style_of(p) == 'Heading1' and (self.num(p) or ('x',))[0] != '0'
                and e.text_of(p).strip()][-1]


class TestHeadingsOnRealMasters(Case):
    def test_masters_are_found(self):
        self.assertGreaterEqual(len(MASTERS), 5, MASTERS)

    def test_inserted_headings_are_styled_and_numbered_on_every_master(self):
        specs = [{'kind': 'H1', 'title': 'LANDLORD WORK', 'text': '.  Landlord shall perform the work.'},
                 {'kind': 'H2', 'title': 'Standard', 'text': '.  Workmanlike.'},
                 {'kind': 'H3', 'text': 'first item;'}]
        for path in MASTERS:
            for track in (False, True):
                with self.subTest(master=os.path.basename(path), track=track):
                    e = self.engine(path, track)
                    at = e.P.index(self.last_heading1(e))
                    # insert after the last numbered section, past its own sub-paragraphs
                    e.insert_after(at, specs)
                    new = [p for p in e.body.findall('w:p', dee.NS) if p not in e.P]
                    self.assertEqual(len(new), 3)
                    for p, kind in zip(new, ('H1', 'H2', 'H3')):
                        self.assertEqual(e.style_of(p), 'Heading' + kind[1])
                        num = self.num(p)
                        if num is not None:
                            self.assertNotEqual(num[0], '0', 'numId 0 switches numbering off')
                            self.assertEqual(num[1], LEVEL[kind])

    def test_new_section_gets_the_next_number_and_resolves_by_title(self):
        for path in MASTERS:
            with self.subTest(master=os.path.basename(path)):
                e = self.engine(path)
                before = xref_audit.number(e.root)
                anchor = self.last_heading1(e)
                label = [n for n in before if n[1] == 0 and n[3] == e.text_of(anchor)][0][0]
                # place it directly before the last section, so it must take that number
                e.insert_after(e.P.index(anchor) - 1, [{'kind': 'H1', 'title': 'LANDLORD WORK', 'text': '.  X.'}])
                after = {n[2]: n[0] for n in xref_audit.number(e.root) if n[1] == 0}
                self.assertEqual(after.get('LANDLORD WORK'), label)

    def test_template_never_carries_a_section_break_or_tracked_mark(self):
        for path in MASTERS:
            e = self.engine(path)
            for key in ('H1', 'H2', 'H3', 'BODY', 'SIG'):
                for tag in ('sectPr', 'pPrChange'):
                    self.assertIsNone(e.templates[key].find('w:' + tag, dee.NS), (path, key, tag))

    @staticmethod
    def _heading(doc, text, num_id, ilvl=0, style='Heading 1'):
        p = doc.add_paragraph(text, style=style)._p
        n = p.get_or_add_pPr().get_or_add_numPr()
        n.get_or_add_ilvl().val = ilvl
        n.get_or_add_numId().val = num_id
        return p

    def test_template_takes_only_style_and_numbering_from_a_numbered_heading(self):
        """One paragraph's own layout or tracked marks must not spread to new headings."""
        def build(doc):
            p = self._heading(doc, 'RENT.', 3)
            pp = p.pPr
            for tag in ('w:pageBreakBefore', 'w:ind', 'w:rPr', 'w:sectPr', 'w:pPrChange'):
                pp.append(OxmlElement(tag))
            pp.find(qn('w:ind')).set(qn('w:left'), '5000')
            for tag in ('w:ins', 'w:del', 'w:moveTo', 'w:rPrChange'):
                pp.find(qn('w:rPr')).append(OxmlElement(tag))
            pp.find(qn('w:numPr')).append(OxmlElement('w:ins'))
        e = self.engine(self.make(build))
        t = e.templates['H1']
        self.assertEqual([c.tag for c in t], [dee.q('pStyle'), dee.q('numPr')])
        self.assertEqual([c.tag for c in t.find('w:numPr', dee.NS)], [dee.q('ilvl'), dee.q('numId')])

    def test_style_numbered_template_drops_section_breaks_and_tracked_marks(self):
        def build(doc):
            pp = doc.add_paragraph('RENT.', style='Heading 1')._p.get_or_add_pPr()
            for tag in ('w:pageBreakBefore', 'w:rPr', 'w:sectPr', 'w:pPrChange'):
                pp.append(OxmlElement(tag))
            for tag in ('w:b', 'w:ins', 'w:del', 'w:moveFrom', 'w:moveTo', 'w:rPrChange'):
                pp.find(qn('w:rPr')).append(OxmlElement(tag))
        t = self.engine(self.make(build)).templates['H1']
        self.assertEqual([c.tag for c in t], [dee.q('pStyle'), dee.q('rPr')])
        self.assertEqual([c.tag for c in t.find('w:rPr', dee.NS)], [dee.q('b')])

    def test_numbered_heading_at_the_wrong_level_is_skipped(self):
        def build(doc):
            self._heading(doc, 'odd one', 3, ilvl=2)
            self._heading(doc, 'RENT.', 4, ilvl=0)
        e = self.engine(self.make(build))
        self.assertEqual(e.templates['H1'].find('w:numPr/w:numId', dee.NS).get(dee.q('val')), '4')

    def test_form_with_no_heading_warns_on_insert_and_restyle(self):
        path = self.make(lambda d: d.add_paragraph('Plain paragraph.'))
        for act in (lambda e: e.insert_after(0, [{'kind': 'H1', 'title': 'NEW', 'text': '.'}]), lambda e: e.restyle(0, 'H1')):
            err, old = io.StringIO(), sys.stderr
            sys.stderr = err
            try:
                act(self.engine(path))
            finally:
                sys.stderr = old
            self.assertIn('unnumbered', err.getvalue())

    def test_unknown_kind_is_refused(self):
        with self.assertRaises(SystemExit):
            self.engine(MASTERS[0]).insert_after(0, [{'kind': 'H9', 'text': 'x'}])

    def test_heading_without_its_own_numbering_is_still_preferred(self):
        """Forms numbered by style alone keep the behaviour they had."""
        def build(doc):
            a = doc.add_paragraph('NUMBERED DIRECTLY.', style='Heading 1')
            pp = a._p.get_or_add_pPr()
            n = pp.get_or_add_numPr()
            n.get_or_add_ilvl().val = 0
            n.get_or_add_numId().val = 7
            doc.add_paragraph('NUMBERED BY STYLE.', style='Heading 1')
        e = self.engine(self.make(build))
        self.assertIsNone(e.templates['H1'].find('w:numPr', dee.NS))
        self.assertEqual(e.templates['H1'].find('w:pStyle', dee.NS).get(dee.q('val')), 'Heading1')

    def test_unnumbered_heading_is_not_used_as_the_template(self):
        """numId 0 means "no number" (the masters use it for "Signature Page to Follow")."""
        def build(doc):
            for num_id, text in ((0, 'Signature Page to Follow'), (3, 'RENT.')):
                pp = doc.add_paragraph(text, style='Heading 1')._p.get_or_add_pPr()
                n = pp.get_or_add_numPr()
                n.get_or_add_ilvl().val = 0
                n.get_or_add_numId().val = num_id
        e = self.engine(self.make(build))
        self.assertEqual(e.templates['H1'].find('w:numPr/w:numId', dee.NS).get(dee.q('val')), '3')


class TestPageBreak(Case):
    def test_pagebreak_paragraph_in_clean_and_redline(self):
        for track in (False, True):
            with self.subTest(track=track):
                e = self.engine(MASTERS[0], track)
                n = len(e.body.findall('w:p', dee.NS))
                e.insert_after(5, [{'kind': 'PAGEBREAK'}, {'kind': 'TITLE', 'text': 'EXHIBIT C'}])
                paras = e.body.findall('w:p', dee.NS)
                self.assertEqual(len(paras), n + 2)
                br = [b for b in paras[6].iter(dee.q('br')) if b.get(dee.q('type')) == 'page']
                self.assertEqual(len(br), 1)
                self.assertEqual(e.text_of(paras[7]), 'EXHIBIT C')
                self.assertEqual(len(list(paras[6].iter(dee.q('ins')))) > 0, track)


# CT_PPr children that must come after <w:ind>, per the WordprocessingML schema
AFTER_IND = {dee.q(x) for x in ('contextualSpacing', 'mirrorIndents', 'suppressOverlap', 'jc', 'textDirection', 'textAlignment',
                                'textboxTightWrap', 'outlineLvl', 'divId', 'cnfStyle', 'rPr', 'sectPr', 'pPrChange')}


class TestParagraphProperties(Case):
    def assert_ind_in_order(self, p):
        tags = [c.tag for c in p.find('w:pPr', dee.NS)]
        self.assertEqual(tags.count(dee.q('ind')), 1)
        self.assertFalse([t for t in tags[:tags.index(dee.q('ind'))] if t in AFTER_IND], tags)

    def test_indented_paragraph_is_valid_when_inserted_or_restyled(self):
        for path in MASTERS:
            for track in (False, True):
                with self.subTest(master=os.path.basename(path), track=track):
                    e = self.engine(path, track)
                    e.insert_after(5, [{'kind': 'IND', 'text': 'Lease Year 1', 'indent': 720}])
                    p = e.body.findall('w:p', dee.NS)[6]
                    self.assert_ind_in_order(p)
                    self.assertEqual(p.find('w:pPr/w:ind', dee.NS).get(dee.q('left')), '720')
                    e.restyle(8, 'IND')
                    self.assert_ind_in_order(e.P[8])

    def test_restyle_keeps_a_section_break(self):
        def build(doc):
            doc.add_paragraph('RENT.', style='Heading 1')
            doc.add_paragraph('last paragraph of a section')._p.get_or_add_pPr().append(OxmlElement('w:sectPr'))
        for track in (False, True):
            e = self.engine(self.make(build), track)
            e.restyle(1, 'H1')
            tags = [etree.QName(c).localname for c in e.P[1].find('w:pPr', dee.NS)]
            self.assertEqual(tags.count('sectPr'), 1)
            self.assertEqual(tags[-2:] if track else tags[-1:], ['sectPr', 'pPrChange'] if track else ['sectPr'])


class TestUnfilledBlanks(Case):
    def blanks(self, build):
        _, findings = xref_audit.audit(self.make(build))
        return sorted(d for sev, kind, d in findings if kind == 'unfilled token' and sev == 'BLOCK')

    def test_param_in_the_body(self):
        got = self.blanks(lambda d: d.add_paragraph('The later of {TARGET_DATE} and the Delivery Date on Exhibit {LW_EXHIBIT}.'))
        self.assertEqual(got, ['{LW_EXHIBIT}', '{TARGET_DATE}'])

    def test_option_groups_from_the_rent_module(self):
        text = ('Monthly Rent is a {gross|modified gross} rent {and includes Tenant’s share of Taxes, '
                'Landlord’s insurance premiums and Operating Costs for the Project.}')
        got = self.blanks(lambda d: d.add_paragraph(text))
        self.assertEqual(len(got), 2)
        self.assertIn('{gross|modified gross}', got)

    def test_param_split_across_runs(self):
        def build(d):
            p = d.add_paragraph('Expires {ANTICI')
            p.add_run('PATED_EXPIRATION}').bold = True
        self.assertEqual(self.blanks(build), ['{ANTICIPATED_EXPIRATION}'])

    def test_both_kinds_inside_a_table(self):
        def build(d):
            t = d.add_table(rows=1, cols=2)
            t.cell(0, 0).text = 'Lease Year {N}'
            t.cell(0, 1).text = '[MONTHLY RENT]'
        self.assertEqual(self.blanks(build), ['[MONTHLY RENT]', '{N}'])

    def test_long_and_odd_square_blanks(self):
        for text in ('[UNIT ADDRESS — 384 to 420]', '[RENT SCHEDULE TABLE — LEASE YEAR · PERIOD — REQUIRED]',
                     '[OPTIONAL MODULE — INCLUDE ONLY IF TENANT WILL INSTALL MACHINERY; OTHERWISE DELETE THIS SECTION.]',
                     '[ADDITIONAL USE PROHIBITIONS, e.g. NO AUTOMOTIVE WORK — OR DELETE]', '[LANDLORD_ENTITY]',
                     '[TENANT\u00a0ENTITY]', '[TENANT’S ADDRESS]', '[ TENANT ENTITY ]',
                     '[2203 Marvel Road / 2205 Northwood Drive / 2207 Northwood Drive]'):
            with self.subTest(text=text):
                self.assertEqual(len(self.blanks(lambda d: d.add_paragraph('At ' + text + ' herein.'))), 1)

    def test_half_a_square_blank(self):
        self.assertEqual(len(self.blanks(lambda d: d.add_paragraph('Tenant: [TENANT ENTITY, a company'))), 1)

    def test_bracketed_words_of_a_finished_lease_are_not_blanks(self):
        for text in ('[Signature page follows]', '[see Exhibit A]', '[sic]', '[a]', '[12]', '[Intentionally omitted]'):
            with self.subTest(text=text):
                self.assertEqual(self.blanks(lambda d: d.add_paragraph('X ' + text)), [])

    def test_every_bracket_on_every_master_is_reported(self):
        for path in MASTERS:
            with self.subTest(master=os.path.basename(path)):
                z = zipfile.ZipFile(path)
                parts = [etree.fromstring(z.read(n)) for n in z.namelist() if re.match(r'word/(document|header\d*|footer\d*)\.xml', n)]
                want = {b for r in parts for p in r.iter(dee.q('p')) for b in re.findall(r'\[[^\[\]]*\]', xref_audit.text_of(p))}
                got = {d for _, kind, d in xref_audit.audit(path)[1] if kind == 'unfilled token'}
                self.assertEqual({xref_audit.short(b) for b in want - set(xref_audit.COUNSEL_NOTES)}, got)

    def test_required_counsel_note_is_flagged_but_does_not_block(self):
        _, findings = xref_audit.audit(self.make(lambda d: d.add_paragraph('X. [COUNSEL REVIEW REQUIRED BEFORE FIRST USE] Y.')))
        self.assertEqual([(s, k) for s, k, _ in findings], [('LOW', 'counsel review still open')])

    def test_param_in_the_header(self):
        self.assertEqual(self.blanks(lambda d: d.sections[0].header.paragraphs[0].add_run('{ADDRESS} lease')), ['{ADDRESS}'])

    def test_param_in_the_footer(self):
        self.assertEqual(self.blanks(lambda d: d.sections[0].footer.paragraphs[0].add_run('{ADDRESS} lease')), ['{ADDRESS}'])

    def test_half_a_blank_is_reported(self):
        self.assertEqual(len(self.blanks(lambda d: d.add_paragraph('Commences on {TARGET_DATE, as stated.'))), 1)
        self.assertEqual(len(self.blanks(lambda d: d.add_paragraph('Commences on TARGET_DATE}, as stated.'))), 1)

    def test_long_detail_is_shortened(self):
        got = self.blanks(lambda d: d.add_paragraph('{' + 'x' * 400 + '}'))
        self.assertLess(len(got[0]), 90)

    def test_finished_text_is_clean(self):
        self.assertEqual(self.blanks(lambda d: d.add_paragraph('Rent of $2,000 (two thousand) starts [see Exhibit A] 3/1/2027.')), [])

    def test_masters_report_the_same_square_tokens_as_before_and_no_braces(self):
        for path in MASTERS:
            with self.subTest(master=os.path.basename(path)):
                _, findings = xref_audit.audit(path)
                blanks = [d for _, kind, d in findings if kind == 'unfilled token']
                self.assertTrue(blanks)
                self.assertFalse([b for b in blanks if not b.startswith('[')])


if __name__ == '__main__':
    unittest.main(verbosity=2)
