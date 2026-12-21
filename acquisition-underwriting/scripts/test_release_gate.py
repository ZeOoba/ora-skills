"""Tests for the v4.67 release gate: xlsx_format_lint.py, docx_page_check.findings() and release_check.py.
Run: python acquisition-underwriting/scripts/test_release_gate.py

Every workbook and memo here is INVENTED. Never use a real deal figure in this file: ora-skills is a public repo.
The page check's rendering (LibreOffice + poppler) is not exercised here; its decision logic is, through findings().
"""
import contextlib
import io
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import types
import unittest
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import openpyxl  # noqa: E402
from openpyxl.chart import BarChart, Reference  # noqa: E402
from openpyxl.comments import Comment  # noqa: E402
from openpyxl.styles import Alignment, Font  # noqa: E402

import docx_page_check as PC  # noqa: E402
import ora_memo_kit as K  # noqa: E402
import ora_memo_v3 as M3  # noqa: E402
import ora_model_kit as MK  # noqa: E402
import release_check as RC  # noqa: E402
import xlsx_format_lint as LINT  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


def _w(path, text):
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write(text)


def _r(path):
    with open(path, encoding='utf-8') as fh:
        return fh.read()


V2 = LINT.V2_TABS


def v2_workbook(path, status_colored=True, clipped=False, drop_tab=None):
    """a values-only v2 workbook (no formulas, so nothing needs recalculating)."""
    wb = openpyxl.Workbook(); wb.remove(wb.active)
    for t in V2:
        if t == drop_tab: continue
        ws = wb.create_sheet(t); ws.freeze_panes = 'A2'
        ws['A1'] = t; ws['A1'].font = Font(name='DM Sans')
    d = wb['Dashboard']; d.column_dimensions['A'].width = 24
    d['A2'], d['B2'] = 'Yield', 0.081; d['B2'].number_format = '0.0%'; d['B2'].font = Font(name='IBM Plex Mono')
    d['A3'], d['B3'] = 'Floor test', 'PASS'; d['B3'].font = Font(name='DM Sans')
    if status_colored:
        MK.pass_fail_cf(d, 'B3:B3')
    d['B2'].comment = Comment('8.1% yield on all-in cost', 'test')
    ch = BarChart(); ch.add_data(Reference(d, min_col=2, min_row=2, max_row=2)); d.add_chart(ch, 'D2')
    if clipped:
        q = wb['QC & Sources']; q.column_dimensions['A'].width = 10
        q['A5'] = 'a long wrapped note ' * 12; q['A5'].alignment = Alignment(wrap_text=True); q['A5'].font = Font(name='DM Sans', size=10)
        q.row_dimensions[5].height = 15
    wb.save(path)


def lint(path):
    p = subprocess.run([sys.executable, os.path.join(HERE, 'xlsx_format_lint.py'), path],
                       capture_output=True, text=True, encoding='utf-8', errors='replace')
    return p.returncode, p.stdout


def cache_values(path, sheet, values):
    """give formula cells a cached value, as a recalculated file has (openpyxl writes none): {cell: text, number, '#...'
    error or None for no value}. Empty text is written the way Excel writes a formula that shows blank."""
    n = openpyxl.load_workbook(path).sheetnames.index(sheet) + 1
    part, out = f'xl/worksheets/sheet{n}.xml', path + '.tmp'
    with zipfile.ZipFile(path) as zi, zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as zo:
        for name in zi.namelist():
            data = zi.read(name)
            if name == part:
                x = data.decode('utf-8')
                for cell, v in values.items():
                    t = '' if not isinstance(v, str) else ' t="e"' if v.startswith('#') else ' t="str"'
                    x, k = re.subn(rf'<c r="{cell}"((?: s="\d+")?)[^>]*><f>(.*?)</f><v ?/?>(?:</v>)?</c>',
                                   lambda m: f'<c r="{cell}"{m.group(1)}{t}><f>{m.group(2)}</f><v>{"" if v is None else v}</v></c>', x)
                    assert k == 1, (cell, k)
                data = x.encode('utf-8')
            zo.writestr(name, data)
    os.replace(out, path)


class FormatLint(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, self.d, True)

    def test_clean_v2_workbook_passes(self):
        p = os.path.join(self.d, 'ok.xlsx'); v2_workbook(p)
        rc, out = lint(p)
        self.assertEqual(rc, 0, out); self.assertIn('Format lint: PASS', out)

    def test_uncolored_status_cell_fails(self):
        p = os.path.join(self.d, 'st.xlsx'); v2_workbook(p, status_colored=False)
        rc, out = lint(p)
        self.assertEqual(rc, 1, out); self.assertIn('status-uncolored', out)

    def test_clipped_wrapped_text_fails(self):
        p = os.path.join(self.d, 'wrap.xlsx'); v2_workbook(p, clipped=True)
        rc, out = lint(p)
        self.assertEqual(rc, 1, out); self.assertIn('wrap-clipped', out)

    def test_autoheight_clears_the_clip(self):
        p = os.path.join(self.d, 'wrap2.xlsx'); v2_workbook(p, clipped=True)
        wb = openpyxl.load_workbook(p); MK.autoheight(wb['QC & Sources'], first=1); wb.save(p)
        rc, out = lint(p)
        self.assertEqual(rc, 0, out)

    def test_missing_v2_tab_fails(self):
        self.assertEqual(V2, ['Dashboard', 'Assumptions', 'Inputs', 'Property & Leases', 'Cash Flow Base', 'Scenario Viewer', 'Scenarios',
                              'Returns, Debt & Tax', 'QC & Sources'])
        p = os.path.join(self.d, 'tab.xlsx')
        for tab in V2:                                                        # gate round 7 (F-109)
            v2_workbook(p)
            wb = openpyxl.load_workbook(p); wb[tab].title = 'Other'; wb.save(p)
            rc, out = lint(p)
            self.assertEqual(rc, 1, out); self.assertRegex(out, rf'layout +{re.escape(tab)} required tab missing')

    def test_unrecalculated_formulas_fail(self):
        p = os.path.join(self.d, 'nr.xlsx'); v2_workbook(p)
        wb = openpyxl.load_workbook(p); wb['Inputs']['C5'] = '=1+1'; wb.save(p)
        rc, out = lint(p)
        self.assertEqual(rc, 1, out); self.assertIn('not-recalculated', out)

    # ---- v4.72 gate round 1: guards that survived mutation
    def _edited(self, name, fn):
        p = os.path.join(self.d, name); v2_workbook(p)
        wb = openpyxl.load_workbook(p); fn(wb); wb.save(p)
        return p

    def test_dashboard_without_chart_fails(self):
        def nochart(wb): wb['Dashboard']._charts = []
        rc, out = lint(self._edited('nochart.xlsx', nochart))
        self.assertEqual(rc, 1, out); self.assertIn('no chart', out)

    def test_dashboard_without_notes_fails(self):
        def nonotes(wb): wb['Dashboard']['B2'].comment = None
        rc, out = lint(self._edited('nonotes.xlsx', nonotes))
        self.assertEqual(rc, 1, out); self.assertIn('no notes on key figures', out)

    def test_text_cut_by_a_filled_neighbour_fails(self):
        def cut(wb):
            q = wb['QC & Sources']; q.column_dimensions['A'].width = 8; q['A7'] = 'x' * 60; q['B7'] = 'neighbour'
        rc, out = lint(self._edited('cut.xlsx', cut))
        self.assertEqual(rc, 1, out); self.assertIn('text-cut', out)

    def test_unreadable_file_is_an_input_error(self):
        p = os.path.join(self.d, 'bad.xlsx'); _w(p, 'not a workbook')
        rc, _ = lint(p)
        self.assertEqual(rc, 2)


class PageCheck(unittest.TestCase):
    CHROME = 'ORA · IC Memo v1 · Internal'
    SUMMARY = ['RECOMMENDATION: BUY WITH CONDITIONS', 'Why buy', 'What could go wrong', 'DECISIONS NEEDED', 'one more line']

    _page = 0

    def body(self, n=12):
        self._page += 1   # unique per page: identical lines on most pages read as header/footer chrome
        return [f'page {chr(64 + self._page)} body line {chr(97 + i)} with text' for i in range(n)]

    def test_clean_memo_passes(self):
        pages = [[self.CHROME] + self.SUMMARY] + [[self.CHROME] + self.body() for _ in range(4)]
        self.assertEqual(PC.findings(pages, {}, ['RECOMMENDATION', 'DECISIONS NEEDED']), [])

    def test_summary_spill_fails(self):
        pages = [[self.CHROME] + self.SUMMARY[:3] + self.body(3)] + [[self.CHROME, 'DECISIONS NEEDED'] + self.body()] + \
                [[self.CHROME] + self.body() for _ in range(2)]
        f = PC.findings(pages, {}, ['RECOMMENDATION', 'DECISIONS NEEDED'])
        self.assertTrue(any(x.startswith('SUMMARY') and 'DECISIONS NEEDED' in x for x in f), f)

    def test_orphan_and_blank_pages_fail(self):
        pages = [[self.CHROME] + self.SUMMARY, [self.CHROME] + self.body(), [self.CHROME, 'a spilled line'], [self.CHROME]]
        f = PC.findings(pages, {}, [])
        self.assertTrue(any(x.startswith('ORPHAN   page 3') for x in f), f)
        self.assertTrue(any(x.startswith('BLANK    page 4') for x in f), f)

    def test_an_image_page_is_not_an_orphan(self):
        pages = [[self.CHROME] + self.SUMMARY, [self.CHROME, 'Figure 1'], [self.CHROME] + self.body(), [self.CHROME] + self.body()]
        self.assertEqual(PC.findings(pages, {2: 1}, []), [])

    def test_overrun_and_empty_render(self):
        pages = [[self.CHROME] + self.SUMMARY] + [[self.CHROME] + self.body() for _ in range(5)]
        self.assertTrue(any(x.startswith('OVERRUN') for x in PC.findings(pages, {}, [], max_pages=4)))
        self.assertTrue(PC.findings([], {}, []))

    # ---- v4.72 landing: the format v2 required-content set (ora-v2-kit check; Pursuit P-07 memo v13 lesson)
    def test_required_content_missing_fails_and_present_passes(self):
        pages = [[self.CHROME] + self.SUMMARY] + [[self.CHROME] + self.body() for _ in range(4)]
        f = PC.findings(pages, {}, [], require=PC.V2_REQUIRED)
        self.assertEqual(sorted(x for x in f if x.startswith('MISSING')), sorted(f), f)
        self.assertEqual(len(f), len(PC.V2_REQUIRED), f)
        pages[2] = pages[2] + ['Risks and pre-mortem', 'Upside and edge scan', 'QUESTIONS FOR GABRIEL',
                               'Bottom line: buy at the walk']
        self.assertEqual(PC.findings(pages, {}, [], require=PC.V2_REQUIRED, headings=['Lease-Type Register', 'Glossary']), [])

    def test_required_content_is_case_insensitive_and_one_item_missing_is_named(self):
        pages = [[self.CHROME] + self.SUMMARY] + [[self.CHROME] + self.body() for _ in range(3)]
        pages[1] = pages[1] + ['risks and PRE-MORTEM', 'edge scan', 'questions for gabriel']
        f = PC.findings(pages, {}, [], require=PC.V2_REQUIRED, headings=['LEASE-TYPE register', 'glossary'])
        self.assertEqual(f, ['MISSING  required content "Bottom line" not found'], f)

    def test_v2_required_set_matches_the_doctrine(self):
        self.assertEqual(PC.V2_REQUIRED, ['pre-mortem', 'edge scan', 'QUESTIONS FOR GABRIEL', 'Lease-Type Register',
                                          'Glossary', 'Bottom line'])

    def _miss(self, headings, lines=()):
        """the MISSING findings of a memo with every other required text, these Word headings and these body lines."""
        pages = [[self.CHROME] + self.SUMMARY] + [[self.CHROME] + self.body() for _ in range(3)]
        pages[1] += ['Risks and pre-mortem', 'edge scan', 'QUESTIONS FOR GABRIEL', 'Bottom line: x'] + list(lines)
        return re.findall(r'no heading names the "([^"]+)"', '\n'.join(PC.findings(pages, {}, [], require=PC.V2_REQUIRED, headings=headings)))

    def test_the_register_and_glossary_count_only_in_a_heading(self):      # gate rounds 4-6 (F-039, F-063, F-073)
        for reg in ('Lease-Type Register', '2.1 Lease-Type Register', '2 · Lease-Type Register', 'Section 2: Lease-Type Register',
                    'Tenants & leases (Lease-Type Register)', 'Lease-Type Register (suite by suite)'):
            for gl in ('Glossary', 'Appendix F: Glossary', 'F · Glossary', 'Glossary (plain English)', 'Appendix I — Glossary'):
                self.assertEqual(self._miss([reg, gl]), [], (reg, gl))
        text = ['Lease-Type Register', 'See the Lease-Type Register for each suite.', 'Glossary', 'Appendix F — Glossary']
        self.assertEqual(self._miss([], text), ['Lease-Type Register', 'Glossary'])     # text alone is never the section
        self.assertEqual(self._miss(['Glossary'], text), ['Lease-Type Register'])
        self.assertEqual(self._miss(['Lease-Type Register'], text), ['Glossary'])

    def _memo(self, build):
        d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, d, True)
        p = os.path.join(d, 'm.docx')
        K.start('header'); build(); K.save(p)
        return p

    def test_headings_are_read_from_the_word_file(self):
        def build():
            K.h1('Tenants and leases'); K.doc.add_heading('Lease\u2011Type Register', 2)
            K.para('See the Glossary for terms.'); K.bullet('Lease-Type Register'); K.title_block('k', 'Glossary of nothing', 's', 'm')
            t = K.table(['Glossary'], [['Lease-Type Register']], [2.0]); t.rows[1].cells[0].paragraphs[0].style = K.doc.styles['Heading 2']
            st = K.doc.styles.add_style('ORA Head', 1); st.base_style = K.doc.styles['Heading 2']
            K.doc.add_paragraph('Custom style', style='ORA Head')
            K.h1('Appendix F: Glossary'); K.glossary([('NNN', 'triple net')])
            K.doc.add_heading('Third level', 3)                                # gate round 7 (F-110)
            r = K.doc.add_heading('', 2).add_run('Lease'); r._r.append(K.OxmlElement('w:noBreakHyphen'))
            t = K.OxmlElement('w:t'); t.text = 'Type'; r._r.append(t); r.add_break(); r.add_text('Register')
        heads = PC.docx_headings(self._memo(build))
        self.assertEqual(heads, ['Tenants and leases', 'Lease\u2011Type Register', 'Custom style', 'Appendix F: Glossary', 'Third level',
                                 'Lease-Type Register'])
        self.assertEqual(self._miss(heads[-1:] + ['Glossary']), [])

    def test_a_hyphen_and_a_space_match_each_other(self):           # gate round 2 (F-019)
        base = [[self.CHROME] + self.SUMMARY] + [[self.CHROME] + self.body() for _ in range(3)]
        base[1] += ['Risks and pre mortem', 'Upside and Edge-scan', 'QUESTIONS FOR GABRIEL', 'Bottom-line: x']
        self.assertEqual(PC.findings(base, {}, [], require=PC.V2_REQUIRED, headings=['Lease Type Register', 'Glossary']), [])

    def test_unicode_hyphens_match_too(self):                        # gate round 3 (F-027)
        base = [[self.CHROME] + self.SUMMARY] + [[self.CHROME] + self.body() for _ in range(3)]
        base[1] += ['Risks and pre\u2011mortem', 'edge\u2010scan', 'QUESTIONS FOR GABRIEL', 'Bottom line: x']
        self.assertEqual(PC.findings(base, {}, [], require=PC.V2_REQUIRED, headings=['Lease\u2010Type Register', 'Glossary']), [])

    def _cli(self, pages, *argv, docx=None):
        """run docx_page_check.main() on a real .docx with the LibreOffice/poppler layer stubbed out."""
        docx = docx or self._memo(lambda: K.para('x'))
        saved = (PC.render, PC.pages_text, PC.images_per_page, sys.argv)
        PC.render = lambda d, o: 'x.pdf'; PC.pages_text = lambda p: pages; PC.images_per_page = lambda p: {}
        sys.argv = ['docx_page_check.py', docx] + list(argv)
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf), self.assertRaises(SystemExit) as cm:
                PC.main()
        finally:
            PC.render, PC.pages_text, PC.images_per_page, sys.argv = saved
        return cm.exception.code, buf.getvalue()

    def test_cli_v2_required_fails_closed_and_is_off_without_the_flag(self):
        pages = [[self.CHROME] + self.SUMMARY] + [[self.CHROME] + self.body() for _ in range(3)]
        code, out = self._cli(pages, '--v2-required')
        self.assertEqual(code, 1, out)
        self.assertEqual(out.count('MISSING'), len(PC.V2_REQUIRED), out)
        code, out = self._cli(pages)
        self.assertEqual(code, 0, out); self.assertNotIn('MISSING', out)
        code, out = self._cli(pages, '--require', 'Appendix G')
        self.assertEqual(code, 1, out); self.assertIn('"Appendix G"', out)

    def test_cli_passes_the_word_headings_to_the_check(self):
        pages = [[self.CHROME] + self.SUMMARY] + [[self.CHROME] + self.body() for _ in range(3)]
        pages[1] += ['pre-mortem', 'edge scan', 'QUESTIONS FOR GABRIEL', 'Bottom line: x']
        memo = self._memo(lambda: (K.h1('Lease-Type Register'), K.h1('Glossary')))
        self.assertEqual(self._cli(pages, '--v2-required', docx=memo)[0], 0)
        self.assertEqual(self._cli(pages, '--v2-required')[0], 1)

    def test_cli_every_layout_option_reaches_the_check(self):                  # gate round 6 (F-086)
        pages = [[self.CHROME] + self.SUMMARY, [self.CHROME, 'Deal at a glance'] + self.body(), [self.CHROME] + self.body()]
        ok = ['--expect-p1', 'RECOMMENDATION', '--expect-p2-first', 'Deal at a glance', '--max-pages', '3']
        self.assertEqual(self._cli(pages, *ok)[0], 0)
        for bad, word in ((['--expect-p1', 'NOT THERE'], 'NOT THERE'), (['--expect-p2-first', 'Financials'], 'Financials'),
                          (['--max-pages', '2'], 'OVERRUN'), (['--min-lines', '40'], 'ORPHAN')):
            code, out = self._cli(pages, *bad)
            self.assertEqual(code, 1, bad); self.assertIn(word, out)
        code, out = self._cli(pages + [[self.CHROME, 'one', 'two', 'three']])   # default --min-lines 3
        self.assertEqual(code, 1, out); self.assertIn('ORPHAN', out)

    def test_cli_a_file_that_is_not_a_word_document_is_an_input_error(self):
        d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, d, True)
        p = os.path.join(d, 'x.docx'); _w(p, 'stub')
        self.assertEqual(self._cli([[self.CHROME]], docx=p)[0], 2)

    def _tools(self, missing=(), pdf=True, info='Pages:          4\n'):
        """run main() with LibreOffice and poppler replaced by stand-ins: page 2 holds one image, page 3 one stray line
        between blank ones."""
        docx, saved = self._memo(lambda: K.para('x')), (PC.shutil.which, PC.subprocess.run, sys.argv)
        text = {1: '\n\n'.join(self.body()), 2: 'Figure 1', 3: '\n\n  \n'.join(['', 'a stray line', '', '', '', '']), 4: '\n'.join(self.body())}

        def run(cmd, **k):
            out = ''
            if cmd[0] == 'soffice' and pdf: _w(os.path.join(cmd[cmd.index('--outdir') + 1], 'm.pdf'), '')
            if cmd[0] == 'pdfinfo': out = info
            if cmd[0] == 'pdftotext': out = '\n'.join(text[p] for p in range(int(cmd[cmd.index('-f') + 1]), (int(cmd[cmd.index('-l') + 1]) if '-l' in cmd else 4) + 1))
            if cmd[0] == 'pdfimages': out = 'page num type\n-------------\n   2   0 image\n'
            return types.SimpleNamespace(stdout=out, returncode=0)
        PC.shutil.which, PC.subprocess.run = (lambda n: None if n in missing else n), run
        sys.argv = ['docx_page_check.py', docx]; buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf), self.assertRaises(SystemExit) as cm:
                PC.main()
        finally:
            PC.shutil.which, PC.subprocess.run, sys.argv = saved
        return cm.exception.code, buf.getvalue()

    def test_cli_a_check_that_cannot_run_is_exit_2(self):                     # gate round 7 (F-105)
        for word, kw in (('LibreOffice', dict(missing=('soffice', 'libreoffice'))), ('render failed', dict(pdf=False)),
                         ('page count', dict(info='')), ('pdfinfo', dict(missing=('pdfinfo',))),
                         ('pdftotext', dict(missing=('pdftotext',))), ('pdfimages', dict(missing=('pdfimages',)))):
            code, out = self._tools(**kw)
            self.assertEqual(code, 2, kw); self.assertIn(word, out); self.assertNotIn('PASS', out)

    def test_cli_reads_every_page_and_its_images(self):
        code, out = self._tools()
        self.assertEqual(code, 1, out); self.assertIn('4 pages', out)
        self.assertEqual(re.findall(r'(?:ORPHAN|BLANK) +page (\d)', out), ['3'], out)

    # ---- v4.72 gate round 12 (F-152): memo format v3, adopted by Gabriel 12/07/2026
    V3_HEADS = ['1. Executive Summary & Recommendation', '1A. What Has to Be True', '1B. Key Findings, Scenarios and the 20-Year View',
                '1C. Public-Record Checks', '2. Investment Thesis', '3. Property Description', '4. Market & Submarket Analysis',
                '5. Tenancy & Lease Analysis', '6. Financial Analysis', '7. Debt & Capital Structure', '8. Risk Register & Pre-Mortem',
                '9. Value-Add, Edge Scan, Pros & Cons', '10. Replacement Cost Analysis', '11. Exit / Hold Strategy',
                '12. Recommendation & Next Steps', '12A. Questions for the Broker', 'Appendix A. Model Integrity Review',
                'Appendix B. Revision History']
    V3_PAGE1 = ['OXFORD REALTY ADVISORS · INVESTMENT COMMITTEE MEMORANDUM · v3', 'DEAL AT A GLANCE',
                'ASK $1,150,000 IS $85,000 ABOVE THE WALK', 'What has to be true at $1,065,000', 'Succeeds if  Fails if',
                'Recommendation: offer at the walk.']
    V3_WORDS = ['the pre-mortem in section 8', 'the edge scan in section 9', 'see the Lease-Type Register']

    def v3_pages(self, n=5):
        return [[self.CHROME] + self.V3_PAGE1] + [[self.CHROME] + self.body() + self.V3_WORDS[i:i + 1] for i in range(n - 1)]

    def v3(self, pages=None, heads=None, imgs=None):
        return PC.findings(pages or self.v3_pages(), imgs or {}, headings=self.V3_HEADS if heads is None else heads, v3=True)

    def test_v3_a_complete_memo_passes(self):
        self.assertEqual(self.v3(), [])
        self.assertEqual(PC.V3_SECTIONS, ['1. Executive Summary', '1A. What Has to Be True', '1B. Key Findings', '2. Investment Thesis',
                                          '3. Property', '4. Market', '5. Tenancy', '6. Financial Analysis', '7. Debt', '8. Risk',
                                          '9. Value-Add', '10. Replacement Cost', '11. Exit', '12. Recommendation', '12A. Questions',
                                          'Appendix A.'])   # the v3 spec's sections, in order (gate round 13)
        self.assertEqual(PC.V3_P1, ['DEAL AT A GLANCE', 'What has to be true', 'Recommendation:'])

    def test_v3_page_one_must_hold_every_summary_item(self):
        for i, want in ((1, 'DEAL AT A GLANCE'), (3, 'What has to be true'), (5, 'Recommendation:')):
            pages = self.v3_pages(); moved = pages[0].pop(i + 1); pages[1].insert(1, moved)
            f = self.v3(pages)
            self.assertEqual(f, [f'SUMMARY  page 1 does not contain "{want}" (summary spilled or missing)'], (want, f))

    def test_v3_every_section_needs_its_own_heading(self):
        for sec in PC.V3_SECTIONS:
            heads = [h for h in self.V3_HEADS if not h.lower().startswith(sec.lower())]
            self.assertEqual(len(heads), len(self.V3_HEADS) - 1, sec)
            pages = self.v3_pages(); pages[2].append(sec + ' (named in a sentence, not a heading)')
            self.assertEqual(self.v3(pages, heads), [f'MISSING  no heading starts with v3 section "{sec}" (Heading style)'], sec)

    def test_v3_sections_must_be_in_order(self):
        heads = self.V3_HEADS[:]; i = heads.index('9. Value-Add, Edge Scan, Pros & Cons'); heads[i - 1], heads[i] = heads[i], heads[i - 1]
        self.assertEqual(self.v3(heads=heads), ['ORDER    v3 section "9. Value-Add" comes before the section above it'])

    def test_v3_a_section_is_its_number_and_its_key_words(self):
        for heading, want in (("12A. Broker Questions and the Seller's Answer", True), ('12A. Seller answers', False),
                              ('12. Questions for the Broker', False), ('1. Executive Summary', False), ('Appendix A — Replacement cost', False)):
            heads = [heading if h.startswith('12A.') else h for h in self.V3_HEADS]
            self.assertEqual(self.v3(heads=heads) == [], want, heading)
        self.assertFalse(PC.v3_section('10. Executive Summary', '1. Executive Summary'))
        self.assertFalse(PC.v3_section('1.1 Executive Summary in brief', '1. Executive Summary'))
        self.assertFalse(PC.v3_section('Notes to Appendix A. Model Integrity Review', 'Appendix A.'))
        self.assertTrue(PC.v3_section('APPENDIX A. Model Integrity Review', 'Appendix A.'))
        self.assertTrue(PC.v3_section('8. Risk Analysis, Regulatory Register & Pre-Mortem', '8. Risk'))

    def test_v3_only_the_first_and_last_page_may_end_short(self):
        pages = self.v3_pages(); pages[2] = [self.CHROME] + self.body(5)
        pages[1] += self.V3_WORDS[1:2]
        self.assertEqual(self.v3(pages), ['SHORT    page 3: ends after 5 body line(s) (only the last page may end short)'])
        pages = self.v3_pages(); pages[-1] = [self.CHROME] + self.body(5); pages[1] += self.V3_WORDS
        self.assertEqual(self.v3(pages), [])
        pages = self.v3_pages(); pages[2] = [self.CHROME] + self.body(5) + self.V3_WORDS[1:2]
        self.assertEqual(self.v3(pages, imgs={3: 1}), [])                        # a chart page is not short
        self.assertNotIn('SHORT', ' '.join(PC.findings(pages, {}, [])))         # only with v3
        pages = self.v3_pages(); pages[2] = [self.CHROME, 'one', 'two']
        f = self.v3(pages); self.assertEqual([x[:8] for x in f], ['ORPHAN  ', 'MISSING '], f)   # one finding per page

    def test_v3_version_history_belongs_in_appendix_b(self):
        for line in ('What moved from v9: the walk fell', 'what moved from V12'):
            pages = self.v3_pages(); pages[2].append(line)
            self.assertEqual(self.v3(pages), [f'HISTORY  version history in the body: "{line}" (it belongs in Appendix B)'], line)
        pages = self.v3_pages(); pages[2].append('What moved from vendor quotes: roof and paving')
        self.assertEqual(self.v3(pages), [])
        pages = self.v3_pages(); pages[2].append('v9  12/05  What moved from v8: the walk')     # a row of the Appendix B table
        self.assertEqual(self.v3(pages), [])
        pages = self.v3_pages(); pages[2].append('What moved from v9')
        self.assertEqual(PC.findings(pages, {}, [], headings=self.V3_HEADS), [])

    def test_v3_required_words_appear_as_text(self):
        self.assertEqual(PC.V3_REQUIRED, ['pre-mortem', 'edge scan', 'Lease-Type Register'])
        for i, want in enumerate(PC.V3_REQUIRED):
            pages = self.v3_pages(); pages[i + 1].remove(self.V3_WORDS[i])
            self.assertEqual(self.v3(pages), [f'MISSING  required content "{want}" not found'], want)
        pages = self.v3_pages(); pages[1][-1] = 'the Pre Mortem and the EDGE-SCAN'; pages[2].pop(); pages[3][-1] = 'lease type register'
        self.assertEqual(self.v3(pages), [])

    def test_v3_builder_writes_the_headings_the_check_reads(self):
        d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, d, True); p = os.path.join(d, 'v3.docx')
        M3.start(); M3.cover('OXFORD REALTY ADVISORS · INVESTMENT COMMITTEE MEMORANDUM · v1', 'Sample Flex Building', 'FULL v1 · 12/10/2026', 'first version')
        M3.glance(); M3.verdict_bar('ASK $1,150,000 IS $85,000 ABOVE THE WALK', 'red')
        M3.kpi_grid([('Price tested', '$1,150,000', 'ask', False), ('ORA walk', '$1,065,000', 'yield leg', True)] * 4)
        M3.table(['Required', 'Base case', 'Verdict'], [['NOI $98,000', '$91,000', 'FAIL']], [2.5, 2.0, 2.0])
        M3.recommendation('offer at the walk.')
        for i, h in enumerate(self.V3_HEADS):
            M3.h1(h, newpage=i == 0); M3.para('Text.', lead='Lead.')
        M3.h2('Lease-Type Register'); M3.bullet('one'); M3.numbered([('A', 'b')]); M3.note('n'); M3.question('Q1', 'Is it?', 'the walk')
        M3.save(p)
        self.assertEqual(PC.docx_headings(p), self.V3_HEADS + ['Lease-Type Register'])
        self.assertEqual(self.v3(heads=PC.docx_headings(p)), [])
        code, out = self._cli(self.v3_pages(), '--v3-required', docx=p)
        self.assertEqual(code, 0, out)
        code, out = self._cli(self.v3_pages(), '--v3-required')                 # a memo without the v3 headings
        self.assertEqual((code, out.count('MISSING  no heading')), (1, len(PC.V3_SECTIONS)), out)
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(self._cli(self.v3_pages(), '--v3-required', '--v2-required', docx=p)[0], 2)


# D33 (v4.79 doctrine): nothing is promoted without the independent verifier's PASS. Stub memos carry the line; model-only
# promotions pass a verifier record. Invented agent id; a past date so the line never reads as future-dated.
PASS_LINE = 'Independent verifier: PASS (verifier-sample-01, claude-opus-5-6, 2026-01-02, 0 findings resolved)'
STUB = 'stub\n' + PASS_LINE
MEMO = 'memo\n' + PASS_LINE


FAKE_RECALC = "import json,sys; print(json.dumps({'status': 'success', 'total_errors': %d}))\n"
FAKE_TIEOUT = "import sys; print('# tie-out'); print(''); print('%s: 3 checks'); sys.exit(%d)\n"


class ReleaseCheck(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, self.d, True)
        self.model = os.path.join(self.d, 'draft.xlsx'); v2_workbook(self.model)
        self.exp = os.path.join(self.d, 'expected.json'); _w(self.exp, '{}')
        self.vrec = os.path.join(self.d, 'verifier_report.md'); _w(self.vrec, '# Verifier\n' + PASS_LINE + '\n')

    def gate(self, recalc_errors=0, tieout_rc=0, extra=(), verifier=True):
        rc_py = os.path.join(self.d, 'recalc.py'); _w(rc_py, FAKE_RECALC % recalc_errors)
        to_py = os.path.join(self.d, 'tieout.py'); _w(to_py, FAKE_TIEOUT % ('PASS' if tieout_rc == 0 else 'FAIL', tieout_rc))
        self.release = os.path.join(self.d, '20990101_Sample_Model_v02.xlsx')
        cmd = [sys.executable, os.path.join(HERE, 'release_check.py'), '--model', self.model, '--expected', self.exp,
               '--recalc', rc_py, '--tieout', to_py, '--promote-model', self.release,
               '--report', os.path.join(self.d, 'release_check.md')] + (['--verifier-record', self.vrec] if verifier else []) + list(extra)
        return subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace')

    def test_full_pass_promotes(self):
        p = self.gate()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr); self.assertIn('RELEASED', p.stdout)
        self.assertTrue(os.path.exists(self.release))

    def _run(self, *extra):
        """the gate with its own tie-out and lint; only recalc is a stand-in."""
        rc_py = os.path.join(self.d, 'rc.py'); _w(rc_py, FAKE_RECALC % 0); rel = os.path.join(self.d, 'rel.xlsx')
        p = subprocess.run([sys.executable, os.path.join(HERE, 'release_check.py'), '--model', self.model, '--expected', self.exp, '--recalc', rc_py,
                            '--verifier-record', self.vrec] + [rel if x == 'REL' else x for x in extra], capture_output=True, text=True, encoding='utf-8', errors='replace')
        return p.returncode, p.stdout, os.path.exists(rel)

    def test_the_default_tieout_and_lint_decide(self):                        # gate round 8 (F-121)
        _w(self.exp, '{"cells": {"Dashboard!B2": 0.09}}')
        rc, out, released = self._run('--promote-model', 'REL')
        self.assertEqual((rc, released), (1, False), out); self.assertIn('2. engine tie-out: FAIL', out)
        _w(self.exp, '{"cells": {"Dashboard!B2": 0.081}}'); v2_workbook(self.model, drop_tab='Scenario Viewer')
        rc, out, released = self._run('--promote-model', 'REL')
        self.assertEqual((rc, released), (1, False), out); self.assertIn('2. engine tie-out: PASS', out); self.assertIn('Scenario Viewer required tab missing', out)
        v2_workbook(self.model)
        rc, out, released = self._run('--promote-model', 'REL')
        self.assertEqual((rc, released), (0, True), out); self.assertIn('**RELEASED**', out)

    def test_the_default_page_check_decides(self):                            # gate round 9 (F-130)
        _w(self.exp, '{"cells": {"Dashboard!B2": 0.081}}'); memo = os.path.join(self.d, 'memo.docx')
        K.start('h'); K.para('A memo without one of the required parts.'); K.save(memo)
        rel = os.path.join(self.d, 'rel.docx')
        rc, out, released = self._run('--promote-model', 'REL', '--memo', memo, '--promote-memo', rel)
        self.assertEqual((rc, released, os.path.exists(rel)), (1, False, False), out); self.assertIn('4. memo page check: FAIL\n```\n', out)
        self.assertRegex(out, 'docx_page_check|MISSING')                      # its own words, with or without LibreOffice

    def test_a_memo_released_alone_says_released(self):                       # gate round 9 (F-132)
        _w(self.exp, '{"cells": {"Dashboard!B2": 0.081}}'); memo, pc = os.path.join(self.d, 'memo.docx'), os.path.join(self.d, 'pc.py')
        _w(memo, MEMO); _w(pc, ''); rel = os.path.join(self.d, 'rel.docx')
        rc, out, _ = self._run('--memo', memo, '--page-check', pc, '--promote-memo', rel)
        self.assertEqual((rc, os.path.exists(rel)), (0, True), out); self.assertIn('**RELEASED**', out); self.assertNotIn('PASSED', out)

    def test_the_report_says_why_a_step_failed(self):                         # gate round 9 (F-132)
        for step in ('--recalc', '--page-check'):
            memo, pc = os.path.join(self.d, 'memo.docx'), os.path.join(self.d, 'bad.py'); _w(memo, MEMO)
            _w(pc, "import sys; print('reason on stdout'); print('reason on stderr', file=sys.stderr); sys.exit(1)\n"); _w(self.exp, '{"cells": {"Dashboard!B2": 0.081}}')
            rc, out, _ = self._run('--memo', memo, step, pc)
            self.assertEqual(rc, 1, out); self.assertIn('reason on stdout', out); self.assertIn('reason on stderr', out)

    def test_ctrl_c_during_the_cleanup_leaves_no_snapshot_behind(self):       # gate round 10 (F-137)
        for where in ('_discard', 'rmtree'):
            d = tempfile.mkdtemp(dir=self.d); _w(os.path.join(d, 'a.xlsx'), 'a'); _w(os.path.join(d, 'b.docx'), 'b')
            owner = RC if where == '_discard' else RC.shutil
            real, calls = getattr(owner, where), []

            def once(*a, **k):
                calls.append(a)
                if len(calls) == 1: raise KeyboardInterrupt
                return real(*a, **k)
            setattr(owner, where, once)
            try:
                with self.assertRaises(KeyboardInterrupt): RC._remove_snapshot(d, [])
            finally: setattr(owner, where, real)
            self.assertFalse(os.path.exists(d), where)

    def test_read_only_drafts_leave_no_snapshot_behind(self):                 # gate round 9 (F-124)
        _w(self.exp, '{"cells": {"Dashboard!B2": 0.081}}'); memo, pc = os.path.join(self.d, 'memo.docx'), os.path.join(self.d, 'pc.py')
        _w(memo, MEMO); _w(pc, ''); tmp = os.path.join(self.d, 'tmp'); os.mkdir(tmp); rel = os.path.join(self.d, 'rel.docx')
        os.chmod(memo, 0o400); self.addCleanup(lambda: [os.chmod(p, 0o600) for p in (memo, rel) if os.path.exists(p)])
        env = {k: os.environ.get(k) for k in ('TMP', 'TEMP', 'TMPDIR')}
        try:
            for k in env: os.environ[k] = tmp
            rc, out, _ = self._run('--memo', memo, '--page-check', pc, '--promote-memo', rel)
        finally:
            for k, v in env.items(): os.environ.pop(k) if v is None else os.environ.__setitem__(k, v)
        self.assertEqual((rc, _r(rel), _r(memo)), (0, MEMO, MEMO), out)
        self.assertEqual([f for f in os.listdir(tmp) if f.startswith('release_check_')], [])

    def test_a_pass_without_a_release_name_does_not_say_released(self):       # gate round 8 (F-113)
        _w(self.exp, '{"cells": {"Dashboard!B2": 0.081}}')
        rc, out, released = self._run()
        self.assertEqual((rc, released), (0, False), out); self.assertIn('**PASSED, nothing released**', out); self.assertNotIn('RELEASED', out)
        _w(self.exp, '{}'); rc, out, released = self._run()
        self.assertEqual(rc, 1); self.assertIn('**BLOCKED**', out); self.assertNotIn('PASSED', out)

    def test_recalc_errors_block_and_never_promote(self):
        p = self.gate(recalc_errors=2)
        self.assertEqual(p.returncode, 1); self.assertIn('BLOCKED', p.stdout); self.assertFalse(os.path.exists(self.release))

    def test_tieout_fail_blocks(self):
        p = self.gate(tieout_rc=1)
        self.assertEqual(p.returncode, 1); self.assertIn('2. engine tie-out: FAIL', p.stdout)
        self.assertFalse(os.path.exists(self.release))

    def test_a_check_that_could_not_run_blocks(self):                         # gate round 7 (F-105): exit 2 is never a pass
        p = self.gate(tieout_rc=2)
        self.assertEqual(p.returncode, 1); self.assertIn('2. engine tie-out: FAIL', p.stdout); self.assertFalse(os.path.exists(self.release))
        p = self.memo_gate(2)
        self.assertEqual(p.returncode, 1); self.assertIn('4. memo page check: FAIL', p.stdout)
        self.assertFalse(os.path.exists(self.release)); self.assertFalse(os.path.exists(self.memo_release))
        _w(self.model, 'not a workbook')
        p = self.gate()
        self.assertEqual(p.returncode, 1); self.assertIn('3. format lint: FAIL', p.stdout); self.assertFalse(os.path.exists(self.release))

    def test_each_report_has_its_own_tieout_detail(self):                     # gate round 7 (F-096)
        rc_py, to_py = os.path.join(self.d, 'rc.py'), os.path.join(self.d, 'to.py'); _w(rc_py, FAKE_RECALC % 0)
        for n in ('gate.md', 'gate.txt'):
            _w(to_py, f"import sys\nwith open(sys.argv[sys.argv.index('--out') + 1], 'w') as fh: fh.write('{n}')\n")
            p = subprocess.run([sys.executable, os.path.join(HERE, 'release_check.py'), '--model', self.model, '--expected', self.exp,
                                '--recalc', rc_py, '--tieout', to_py, '--report', os.path.join(self.d, n)], capture_output=True)
            self.assertEqual(p.returncode, 0, p.stdout)
        details = [f for f in os.listdir(self.d) if f.startswith('gate_')]
        self.assertEqual(sorted(_r(os.path.join(self.d, f)) for f in details), ['gate.md', 'gate.txt']); self.assertIn('gate_tieout.md', details)

    def test_a_tieout_detail_that_cannot_be_created_blocks(self):
        real, lines = RC._reserve_report, []

        def refuse(path): raise OSError('no space')
        RC._reserve_report = refuse
        try:
            a = types.SimpleNamespace(recalc=os.path.join(self.d, 'rc.py'), report=os.path.join(self.d, 'r.md')); _w(a.recalc, FAKE_RECALC % 0)
            self.assertFalse(RC._steps(a, self.model, None, lines))
        finally:
            RC._reserve_report = real
        self.assertIn('no space', lines[-1])

    def test_lint_fail_blocks(self):
        v2_workbook(self.model, status_colored=False)
        p = self.gate()
        self.assertEqual(p.returncode, 1); self.assertIn('3. format lint: FAIL', p.stdout)
        self.assertFalse(os.path.exists(self.release))

    def test_promote_memo_without_memo_is_refused(self):
        p = self.gate(extra=['--promote-memo', os.path.join(self.d, 'memo.docx')])
        self.assertEqual(p.returncode, 2); self.assertFalse(os.path.exists(self.release))

    def test_report_is_utf8(self):
        self.gate()
        with open(os.path.join(self.d, 'release_check.md'), encoding='utf-8') as fh:
            txt = fh.read()
        self.assertIn('RELEASED', txt); self.assertIn('—', txt)

    # ---- round-2 review: memo leg, recalc parsing, same-path promote
    def memo_gate(self, page_rc):
        memo = os.path.join(self.d, 'draft.docx'); _w(memo, STUB)
        pc = os.path.join(self.d, 'pagecheck.py')
        self.argv_file = os.path.join(self.d, 'pc_argv.txt')
        _w(pc, "import sys\nwith open(%r, 'w') as fh: fh.write(' '.join(sys.argv[1:]))\nsys.exit(%d)\n" % (self.argv_file, page_rc))
        self.memo_release = os.path.join(self.d, '2099-01-01_Sample_IC-Memo_v02.docx')
        return self.gate(extra=['--memo', memo, '--page-check', pc, '--expect-p1', 'VERDICT',
                                '--expect-p2-first', 'Summary table', '--promote-memo', self.memo_release])

    def test_memo_pass_promotes_both(self):
        p = self.memo_gate(0)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertTrue(os.path.exists(self.release)); self.assertTrue(os.path.exists(self.memo_release))
        with open(self.argv_file) as fh:
            argv = fh.read()
        self.assertIn('--expect-p2-first Summary table', argv); self.assertIn('--expect-p1 VERDICT', argv)
        for default in ('RECOMMENDATION', 'DECISIONS NEEDED', 'Deal at a glance'): self.assertNotIn(default, argv)     # F-106

    def test_v2_memo_page_checks_with_memo_format_v2(self):
        memo = os.path.join(self.d, 'draft.docx'); _w(memo, STUB)
        pc = os.path.join(self.d, 'pagecheck.py'); self.argv_file = os.path.join(self.d, 'pc_argv.txt')
        _w(pc, "import sys\nwith open(%r, 'w') as fh: fh.write(' '.join(sys.argv[1:]))\nsys.exit(0)\n" % self.argv_file)
        p = self.gate(extra=['--memo', memo, '--page-check', pc, '--memo-format', 'v2'])
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        with open(self.argv_file) as fh:
            argv = fh.read()
        for want in ('--expect-p1 RECOMMENDATION', '--expect-p1 DECISIONS NEEDED', '--expect-p2-first Deal at a glance'):
            self.assertIn(want, argv)
        os.remove(self.release)   # a release never overwrites (v4.72)
        p = self.gate(extra=['--memo', memo, '--page-check', pc, '--memo-format', 'v2', '--expect-p2-first', ''])
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        with open(self.argv_file) as fh:
            self.assertNotIn('--expect-p2-first', fh.read())

    def test_memo_format_v3_is_the_default(self):                            # gate round 12 (F-152)
        memo = os.path.join(self.d, 'draft.docx'); _w(memo, STUB)
        pc = os.path.join(self.d, 'pagecheck.py'); self.argv_file = os.path.join(self.d, 'pc_argv.txt')
        _w(pc, "import sys\nwith open(%r, 'w') as fh: fh.write(repr(sys.argv[2:]))\nsys.exit(0)\n" % self.argv_file)
        for fmt, want in ((None, ['--v3-required']), ('v3', ['--v3-required']), ('plain', []),
                          ('v2', ['--expect-p1', 'RECOMMENDATION', '--expect-p1', 'DECISIONS NEEDED', '--expect-p2-first', 'Deal at a glance', '--v2-required'])):
            if os.path.exists(getattr(self, 'release', '')): os.remove(self.release)   # a release never overwrites (v4.72)
            p = self.gate(extra=['--memo', memo, '--page-check', pc] + (['--memo-format', fmt] if fmt else []))
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            with open(self.argv_file) as fh:
                self.assertEqual(fh.read(), repr(want), fmt)
        os.remove(self.release)
        p = self.gate(extra=['--memo', memo, '--page-check', pc, '--expect-p1', 'VERDICT'])
        with open(self.argv_file) as fh:
            self.assertEqual(fh.read(), repr(['--expect-p1', 'VERDICT', '--v3-required']))
        p = self.gate(extra=['--memo', memo, '--page-check', pc, '--memo-format', 'v1'])
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)

    def test_memo_fail_blocks_both(self):
        p = self.memo_gate(1)
        self.assertEqual(p.returncode, 1); self.assertIn('4. memo page check: FAIL', p.stdout)
        self.assertFalse(os.path.exists(self.release)); self.assertFalse(os.path.exists(self.memo_release))

    def custom_recalc(self, body):
        rc_py = os.path.join(self.d, 'recalc_custom.py'); _w(rc_py, body)
        to_py = os.path.join(self.d, 'tieout.py'); _w(to_py, FAKE_TIEOUT % ('PASS', 0))
        rel = os.path.join(self.d, 'rel.xlsx')
        cmd = [sys.executable, os.path.join(HERE, 'release_check.py'), '--model', self.model, '--expected', self.exp,
               '--recalc', rc_py, '--tieout', to_py, '--promote-model', rel, '--report', os.path.join(self.d, 'r.md'),
               '--verifier-record', self.vrec]
        return subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace'), rel

    def test_recalc_output_that_is_not_a_clean_success_blocks(self):         # F-085
        for body in ("import json; print(json.dumps({'status': 'success'}))", "print('LibreOffice timed out')", "print('{broken json}')",
                     "import json; print(json.dumps({'status': 'errors_found', 'total_errors': 0}))", "pass"):
            p, rel = self.custom_recalc(body + '\n')
            self.assertEqual(p.returncode, 1, body); self.assertFalse(os.path.exists(rel), body); self.assertNotIn('Traceback', p.stderr)

    def test_recalc_stderr_warning_does_not_break_the_parse(self):
        p, rel = self.custom_recalc("import json,sys; print(json.dumps({'status': 'success', 'total_errors': 0})); "
                                    "print('UserWarning: {not json}', file=sys.stderr)\n")
        self.assertEqual(p.returncode, 0, p.stdout); self.assertTrue(os.path.exists(rel))

    def test_recalc_nonzero_exit_blocks(self):
        p, rel = self.custom_recalc("import json,sys; print(json.dumps({'status': 'success', 'total_errors': 0})); sys.exit(3)\n")
        self.assertEqual(p.returncode, 1); self.assertFalse(os.path.exists(rel))

    def test_promote_to_the_draft_path_is_refused(self):
        rc_py = os.path.join(self.d, 'recalc.py'); _w(rc_py, FAKE_RECALC % 0)
        p = subprocess.run([sys.executable, os.path.join(HERE, 'release_check.py'), '--model', self.model, '--expected', self.exp,
                            '--recalc', rc_py, '--promote-model', self.model], capture_output=True, text=True)
        self.assertEqual(p.returncode, 2)

    # ---- v4.72 gate round 1: snapshot release, no overwrite, per-model report, memo same-path guard
    def test_promote_memo_to_the_memo_path_is_refused(self):
        memo = os.path.join(self.d, 'draft.docx'); _w(memo, STUB)
        p = self.gate(extra=['--memo', memo, '--promote-memo', memo])
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr); self.assertIn('--promote-memo must differ', p.stderr)
        self.assertFalse(os.path.exists(self.release))

    def test_a_draft_rewritten_during_the_run_never_reaches_the_release_name(self):
        with open(self.model, 'rb') as fh:
            checked = fh.read()
        memo = os.path.join(self.d, 'draft.docx'); _w(memo, 'memo as checked\n' + PASS_LINE)
        with open(memo, 'rb') as fh:
            memo_checked = fh.read()            # bytes on disk: CRLF on Windows, LF on Linux
        pc = os.path.join(self.d, 'pagecheck_rewrites.py')
        _w(pc, "import sys\nfor p, t in ((%r, b'UNCHECKED-REBUILD'), (%r, b'UNCHECKED-MEMO')):\n"
               "    open(p, 'wb').write(t)\nsys.exit(0)\n" % (self.model, memo))
        memo_rel = os.path.join(self.d, 'IC-Memo_Sample_01012099.docx')
        p = self.gate(extra=['--memo', memo, '--page-check', pc, '--promote-memo', memo_rel])
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        with open(self.release, 'rb') as fh:
            self.assertEqual(fh.read(), checked)
        with open(memo_rel, 'rb') as fh:
            self.assertEqual(fh.read(), memo_checked)

    def test_an_existing_release_name_is_never_overwritten(self):
        self.release = os.path.join(self.d, '20990101_Sample_Model_v02.xlsx'); _w(self.release, 'released earlier')
        p = self.gate()
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr); self.assertIn('BLOCKED', p.stdout)
        self.assertIn('already exists', p.stdout)
        with open(self.release, encoding='utf-8') as fh:
            self.assertEqual(fh.read(), 'released earlier')

    def test_default_report_is_named_for_the_model(self):
        rc_py = os.path.join(self.d, 'recalc.py'); _w(rc_py, FAKE_RECALC % 0)
        to_py = os.path.join(self.d, 'tieout.py'); _w(to_py, FAKE_TIEOUT % ('PASS', 0))
        p = subprocess.run([sys.executable, os.path.join(HERE, 'release_check.py'), '--model', self.model, '--expected', self.exp,
                            '--recalc', rc_py, '--tieout', to_py], capture_output=True, text=True, encoding='utf-8', errors='replace')
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertTrue(os.path.exists(os.path.join(self.d, 'draft_release_check.md')))

    # ---- v4.72 gate round 2: all-or-nothing release, report never overwritten, steps run on the snapshot
    def test_equal_release_names_are_refused(self):                 # F-011
        memo = os.path.join(self.d, 'draft.docx'); _w(memo, STUB)
        p = self.gate(extra=['--memo', memo, '--promote-memo', os.path.join(self.d, '20990101_Sample_Model_v02.xlsx')])
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr); self.assertIn('must be different release names', p.stderr)
        self.assertFalse(os.path.exists(self.release))

    def test_a_release_name_equal_to_the_other_draft_is_a_usage_error(self):   # gate round 4 (F-057)
        memo = os.path.join(self.d, 'draft.docx'); _w(memo, STUB)
        p = self.gate(extra=['--memo', os.path.join(self.d, '20990101_Sample_Model_v02.xlsx')])
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr); self.assertIn('--promote-model must differ from --memo', p.stderr)
        p = self.gate(extra=['--memo', memo, '--promote-memo', self.model])
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr); self.assertIn('--promote-memo must differ from --model', p.stderr)
        self.assertFalse(os.path.exists(self.release))

    def test_a_report_in_a_missing_folder_is_a_usage_error(self):           # F-044
        p = self.gate(extra=['--report', os.path.join(self.d, 'no_such_dir', 'r.md')])
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr); self.assertNotIn('Traceback', p.stderr)
        self.assertFalse(os.path.exists(self.release))

    def test_main_blocks_when_a_draft_changes_between_the_two_copies(self):   # gate round 5 (F-060)
        import contextlib, io
        import release_check as RC
        memo = os.path.join(self.d, 'draft.docx'); _w(memo, MEMO)
        rc_py = os.path.join(self.d, 'recalc.py'); _w(rc_py, FAKE_RECALC % 0)
        to_py = os.path.join(self.d, 'tieout.py'); _w(to_py, FAKE_TIEOUT % ('PASS', 0))
        pc = os.path.join(self.d, 'pc_ok.py'); _w(pc, 'import sys; sys.exit(0)\n')
        rel, rel_memo = os.path.join(self.d, 'ORA_Model_M.xlsx'), os.path.join(self.d, 'IC-Memo_M.docx')
        real, argv = shutil.copy2, sys.argv

        def copy_then_touch(src, dst, *a, **k):
            out = real(src, dst, *a, **k)
            if src == memo: _w(self.model, 'rewritten')                 # the model changes while the memo is copied
            return out
        sys.argv = ['release_check.py', '--model', self.model, '--expected', self.exp, '--recalc', rc_py, '--tieout', to_py,
                    '--memo', memo, '--page-check', pc, '--promote-model', rel, '--promote-memo', rel_memo,
                    '--report', os.path.join(self.d, 'm.md')]
        RC.shutil.copy2 = copy_then_touch
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as cm:
                RC.main()
        finally:
            RC.shutil.copy2 = real; sys.argv = argv
        self.assertEqual(cm.exception.code, 1, out.getvalue()); self.assertIn('changed while it was being copied', out.getvalue())
        self.assertFalse(os.path.exists(rel)); self.assertFalse(os.path.exists(rel_memo))

    def test_max_pages_reaches_the_page_check(self):                         # F-086
        memo = os.path.join(self.d, 'draft.docx'); _w(memo, STUB)
        pc = os.path.join(self.d, 'pc.py'); _w(pc, "import sys; sys.exit('--max-pages 12' not in ' '.join(sys.argv))\n")
        p = self.gate(extra=['--memo', memo, '--page-check', pc, '--max-pages', '12'])
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_a_same_size_rewrite_with_the_same_time_blocks(self):            # F-090
        src, snap = os.path.join(self.d, 'a.xlsx'), os.path.join(self.d, 's.xlsx'); _w(src, 'OLD-OLD-')
        real = shutil.copy2

        def copy_then_rewrite(s, d, *a, **k):
            out = real(s, d, *a, **k); st = os.stat(s); _w(s, 'NEW-NEW-'); os.utime(s, ns=(st.st_atime_ns, st.st_mtime_ns))
            return out
        RC.shutil.copy2 = copy_then_rewrite
        try:
            self.assertFalse(RC._snapshot([(src, snap)], []))
        finally:
            RC.shutil.copy2 = real

    def test_no_private_copy_is_left_after_a_run(self):                      # F-090
        tmp = os.path.join(self.d, 'tmp'); os.mkdir(tmp)
        saved = {k: os.environ.get(k) for k in ('TMP', 'TEMP', 'TMPDIR')}
        os.environ.update({k: tmp for k in saved})
        try:
            for errors in (0, 1): self.gate(recalc_errors=errors)
        finally:
            for k, v in saved.items():
                if v is None: del os.environ[k]
                else: os.environ[k] = v
        self.assertEqual(os.listdir(tmp), [])

    def test_a_report_that_is_a_folder_or_a_release_name_is_a_usage_error(self):   # F-076
        os.mkdir(os.path.join(self.d, 'folder'))
        for rep in ('folder', '20990101_Sample_Model_v02.xlsx'):
            p = self.gate(extra=['--report', os.path.join(self.d, rep)])
            self.assertEqual(p.returncode, 2, rep); self.assertNotIn('Traceback', p.stderr); self.assertFalse(os.path.isfile(self.release))
        os.mkdir(os.path.join(self.d, 'r_is_folder_release_check.md'))        # the default name is taken by a folder
        _m = os.path.join(self.d, 'r_is_folder.xlsx'); shutil.copy(self.model, _m)
        p = subprocess.run([sys.executable, os.path.join(HERE, 'release_check.py'), '--model', _m, '--expected', self.exp,
                            '--recalc', self.exp], capture_output=True, text=True)
        self.assertNotIn('Traceback', p.stderr); self.assertIn(p.returncode, (1, 2))

    def _finish(self, locked):
        """_finish a RELEASED run when opening the report names for writing fails `locked` times."""
        import builtins
        rep = os.path.join(self.d, 'rep.md'); _w(rep, ''); real, left = builtins.open, [locked]

        def flaky(path, mode='r', *a, **k):
            if mode == 'w' and left[0]:
                left[0] -= 1; raise PermissionError(13, 'locked')
            return real(path, mode, *a, **k)
        buf = io.StringIO(); builtins.open = flaky
        try:
            with contextlib.redirect_stdout(buf), self.assertRaises(SystemExit) as cm:
                RC._finish(rep, ['# r', '**RELEASED**'], True)
        finally:
            builtins.open = real
        texts = [_r(os.path.join(self.d, f)) for f in sorted(os.listdir(self.d)) if f.startswith('rep')]
        return cm.exception.code, buf.getvalue(), texts

    def test_a_locked_report_never_hides_a_completed_release(self):          # F-079
        code, out, texts = self._finish(1)
        self.assertEqual(code, 0); self.assertIn('RELEASED', out); self.assertIn('# r\n**RELEASED**\n', texts)   # in a sibling
        code, out, _ = self._finish(2)
        self.assertEqual(code, 0); self.assertIn('RELEASED', out); self.assertIn('could not be written', out)

    def test_a_draft_that_cannot_be_snapshotted_blocks(self):              # F-036
        import release_check as RC
        lines = []
        self.assertFalse(RC._snapshot([(os.path.join(self.d, 'gone.xlsx'), os.path.join(self.d, 's.xlsx'))], lines))
        self.assertTrue(any('Cannot snapshot' in l for l in lines), lines)

    def test_a_draft_rewritten_between_the_two_copies_blocks(self):        # F-035
        import release_check as RC
        memo = os.path.join(self.d, 'draft.docx'); _w(memo, MEMO)
        s1, s2 = os.path.join(self.d, 's1.xlsx'), os.path.join(self.d, 's2.docx')
        real = shutil.copy2

        def copy_then_touch(src, dst, *a, **k):
            out = real(src, dst, *a, **k)
            if src == memo:                                          # the model changes while the memo is copied
                _w(self.model, 'rewritten')
            return out
        RC.shutil.copy2 = copy_then_touch
        try:
            lines = []
            self.assertFalse(RC._snapshot([(self.model, s1), (memo, s2)], lines))
        finally:
            RC.shutil.copy2 = real
        self.assertTrue(any('changed while it was being copied' in l for l in lines), lines)
        lines = []
        self.assertTrue(RC._snapshot([(memo, s2)], lines), lines)

    def test_a_memo_release_that_cannot_be_created_releases_nothing(self):   # F-011
        memo = os.path.join(self.d, 'draft.docx'); _w(memo, STUB)
        pc = os.path.join(self.d, 'pc_ok.py'); _w(pc, 'import sys; sys.exit(0)\n')
        memo_rel = os.path.join(self.d, 'no_such_dir', 'IC-Memo_Sample_01012099.docx')
        p = self.gate(extra=['--memo', memo, '--page-check', pc, '--promote-memo', memo_rel])
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr); self.assertIn('BLOCKED', p.stdout)
        self.assertIn('Nothing released', p.stdout); self.assertNotIn('Traceback', p.stderr)
        self.assertFalse(os.path.exists(self.release)); self.assertFalse(os.path.exists(memo_rel))

    def test_a_release_name_created_during_the_run_is_kept_and_nothing_is_released(self):   # F-012, F-018
        memo = os.path.join(self.d, 'draft.docx'); _w(memo, STUB)
        memo_rel = os.path.join(self.d, 'IC-Memo_Sample_01012099.docx')
        pc = os.path.join(self.d, 'pc_race.py')
        _w(pc, "import sys\nopen(%r, 'w').write('OTHER SESSION RELEASE')\nsys.exit(0)\n" % memo_rel)
        p = self.gate(extra=['--memo', memo, '--page-check', pc, '--promote-memo', memo_rel])
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr); self.assertIn('created during this run', p.stdout)
        with open(memo_rel, encoding='utf-8') as fh:
            self.assertEqual(fh.read(), 'OTHER SESSION RELEASE')
        self.assertFalse(os.path.exists(self.release))   # no model released without its memo

    def test_a_blocked_rerun_never_overwrites_the_passing_report(self):    # F-013
        report = os.path.join(self.d, 'release_check.md')
        p = self.gate()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        p = self.gate()
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        with open(report, encoding='utf-8') as fh:
            self.assertIn('**RELEASED**', fh.read())
        sib = [f for f in os.listdir(self.d) if f.startswith('release_check_') and f.endswith('.md')
               and not f.endswith('_tieout.md')]
        self.assertEqual(len(sib), 1, os.listdir(self.d))
        with open(os.path.join(self.d, sib[0]), encoding='utf-8') as fh:
            self.assertIn('**BLOCKED**', fh.read())

    def test_recalc_runs_on_the_snapshot_that_is_released(self):           # F-017
        rc_py = os.path.join(self.d, 'recalc_marks.py')
        _w(rc_py, "import json, sys, openpyxl\nwb = openpyxl.load_workbook(sys.argv[1]); wb.worksheets[0]['Z1'] = 'RECALCED'\n"
                  "wb.save(sys.argv[1]); print(json.dumps({'status': 'success', 'total_errors': 0}))\n")
        to_py = os.path.join(self.d, 'tieout.py'); _w(to_py, FAKE_TIEOUT % ('PASS', 0))
        rel = os.path.join(self.d, 'rel.xlsx')
        p = subprocess.run([sys.executable, os.path.join(HERE, 'release_check.py'), '--model', self.model, '--expected',
                            self.exp, '--recalc', rc_py, '--tieout', to_py, '--promote-model', rel,
                            '--report', os.path.join(self.d, 'r.md'), '--verifier-record', self.vrec],
                           capture_output=True, text=True, encoding='utf-8',
                           errors='replace')
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(openpyxl.load_workbook(rel).worksheets[0]['Z1'].value, 'RECALCED')
        self.assertIsNone(openpyxl.load_workbook(self.model).worksheets[0]['Z1'].value)

    def test_the_memo_check_reads_the_snapshot_not_the_draft(self):        # F-017
        memo = os.path.join(self.d, 'draft.docx'); _w(memo, 'BAD')
        rc_py = os.path.join(self.d, 'recalc_fixes_memo.py')
        _w(rc_py, "import json\nopen(%r, 'w').write('GOOD')\nprint(json.dumps({'status': 'success', 'total_errors': 0}))\n" % memo)
        to_py = os.path.join(self.d, 'tieout.py'); _w(to_py, FAKE_TIEOUT % ('PASS', 0))
        pc = os.path.join(self.d, 'pc_content.py')
        _w(pc, "import sys\nsys.exit(1 if open(sys.argv[1]).read() == 'BAD' else 0)\n")
        rel = os.path.join(self.d, 'rel.xlsx'); memo_rel = os.path.join(self.d, 'IC-Memo_Sample_01012099.docx')
        p = subprocess.run([sys.executable, os.path.join(HERE, 'release_check.py'), '--model', self.model, '--expected',
                            self.exp, '--recalc', rc_py, '--tieout', to_py, '--promote-model', rel, '--memo', memo,
                            '--page-check', pc, '--promote-memo', memo_rel, '--report', os.path.join(self.d, 'r.md')],
                           capture_output=True, text=True, encoding='utf-8', errors='replace')
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr); self.assertIn('4. memo page check: FAIL', p.stdout)
        self.assertFalse(os.path.exists(memo_rel)); self.assertFalse(os.path.exists(rel))

    # ---- v4.72 gate round 3 (F-020, F-024, F-025)
    def test_tieout_reads_the_snapshot_not_the_draft(self):
        seen = os.path.join(self.d, 'tieout_argv.txt')
        to_py = os.path.join(self.d, 'tieout_records.py')
        _w(to_py, "import sys\nopen(%r, 'w').write(sys.argv[1])\nprint('# t'); print(''); print('PASS: 1 check')\n" % seen)
        rc_py = os.path.join(self.d, 'recalc.py'); _w(rc_py, FAKE_RECALC % 0)
        p = subprocess.run([sys.executable, os.path.join(HERE, 'release_check.py'), '--model', self.model, '--expected',
                            self.exp, '--recalc', rc_py, '--tieout', to_py, '--report', os.path.join(self.d, 'r.md')],
                           capture_output=True, text=True, encoding='utf-8', errors='replace')
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        with open(seen, encoding='utf-8') as fh:
            got = fh.read()
        self.assertNotEqual(os.path.normcase(os.path.abspath(got)), os.path.normcase(os.path.abspath(self.model)))
        self.assertNotEqual(os.path.normcase(os.path.dirname(os.path.abspath(got))), os.path.normcase(os.path.abspath(self.d)))

    def test_lint_reads_the_snapshot_not_the_draft(self):
        v2_workbook(self.model, status_colored=False)            # the snapshot fails lint
        clean = os.path.join(self.d, 'clean.xlsx'); v2_workbook(clean)
        rc_py = os.path.join(self.d, 'recalc_cleans_draft.py')   # the draft is replaced by a clean file mid-run
        _w(rc_py, "import json, shutil\nshutil.copyfile(%r, %r)\nprint(json.dumps({'status': 'success', 'total_errors': 0}))\n"
                  % (clean, self.model))
        to_py = os.path.join(self.d, 'tieout.py'); _w(to_py, FAKE_TIEOUT % ('PASS', 0))
        rel = os.path.join(self.d, 'rel.xlsx')
        p = subprocess.run([sys.executable, os.path.join(HERE, 'release_check.py'), '--model', self.model, '--expected',
                            self.exp, '--recalc', rc_py, '--tieout', to_py, '--promote-model', rel,
                            '--report', os.path.join(self.d, 'r.md')], capture_output=True, text=True, encoding='utf-8',
                           errors='replace')
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr); self.assertIn('3. format lint: FAIL', p.stdout)
        self.assertFalse(os.path.exists(rel))

    def test_a_missing_input_is_a_usage_error_and_leaves_no_report(self):
        rc_py = os.path.join(self.d, 'recalc.py'); _w(rc_py, FAKE_RECALC % 0)
        missing = os.path.join(self.d, 'missing.xlsx')
        p = subprocess.run([sys.executable, os.path.join(HERE, 'release_check.py'), '--model', missing, '--expected', self.exp,
                            '--recalc', rc_py, '--promote-model', os.path.join(self.d, 'rel.xlsx')],
                           capture_output=True, text=True, encoding='utf-8', errors='replace')
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr); self.assertNotIn('Traceback', p.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.d, 'missing_release_check.md')))

    def test_a_write_failure_removes_every_release_and_releases_nothing(self):
        import release_check as RC
        src1, src2 = os.path.join(self.d, 's1.xlsx'), os.path.join(self.d, 's2.docx'); _w(src1, 'model'); _w(src2, 'memo')
        d1, d2 = os.path.join(self.d, 'ORA_Model_S.xlsx'), os.path.join(self.d, 'IC-Memo_S.docx')
        real, calls = shutil.copyfileobj, []

        def flaky(fin, fout, *a):
            calls.append(1)
            if len(calls) == 2:
                raise OSError(28, 'No space left on device')
            return real(fin, fout, *a)
        RC.shutil.copyfileobj = flaky
        try:
            lines = []
            self.assertFalse(RC._release([(src1, d1, 'model'), (src2, d2, 'memo')], lines))
        finally:
            RC.shutil.copyfileobj = real
        self.assertFalse(os.path.exists(d1)); self.assertFalse(os.path.exists(d2))
        self.assertTrue(any('Nothing released' in l for l in lines), lines)
        self.assertEqual([f for f in os.listdir(self.d) if '.partial-' in f], [])

    def _release_with(self, copy):
        import release_check as RC
        src1, src2 = os.path.join(self.d, 's1.xlsx'), os.path.join(self.d, 's2.docx'); _w(src1, 'model'); _w(src2, 'memo')
        d1, d2 = os.path.join(self.d, 'ORA_Model_T.xlsx'), os.path.join(self.d, 'IC-Memo_T.docx')
        real = shutil.copyfileobj
        RC.shutil.copyfileobj = lambda fin, fout, *a: copy(real, fin, fout, d1, d2)
        lines = []
        try:
            ok = RC._release([(src1, d1, 'model'), (src2, d2, 'memo')], lines)
        finally:
            RC.shutil.copyfileobj = real
        return ok, d1, d2, lines

    def test_no_release_name_exists_until_every_file_is_written(self):       # gate round 5 (F-059)
        seen = []

        def copy(real, fin, fout, d1, d2):
            seen.append(os.path.exists(d1) or os.path.exists(d2)); real(fin, fout)
            seen.append(os.path.exists(d1) or os.path.exists(d2))
        ok, d1, d2, lines = self._release_with(copy)
        self.assertTrue(ok, lines); self.assertEqual(seen, [False] * 4)
        with open(d1, encoding='utf-8') as fh: self.assertEqual(fh.read(), 'model')
        with open(d2, encoding='utf-8') as fh: self.assertEqual(fh.read(), 'memo')
        self.assertEqual([f for f in os.listdir(self.d) if '.partial-' in f], [])

    def test_an_interrupt_mid_write_leaves_nothing_under_a_release_name(self):   # gate round 5 (F-059)
        def copy(real, fin, fout, d1, d2):
            fout.write(b'half'); raise KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            self._release_with(copy)
        left = [f for f in os.listdir(self.d) if f.startswith(('ORA_Model_T', 'IC-Memo_T')) or '.partial-' in f]
        self.assertEqual(left, [])

    def test_an_interrupt_while_a_temporary_file_is_created_leaves_nothing(self):   # gate round 8 (F-116)
        def opening(path, mode='r', *a, **k):
            fh = open(path, mode, *a, **k)
            if 'x' in mode: fh.close(); raise KeyboardInterrupt                # the file exists, the caller never got it
            return fh
        RC.open = opening
        try:
            with self.assertRaises(KeyboardInterrupt): self._release_with(lambda real, fin, fout, d1, d2: real(fin, fout))
        finally:
            del RC.open
        self.assertEqual([f for f in os.listdir(self.d) if '.partial-' in f or f.startswith(('ORA_Model_T', 'IC-Memo_T'))], [])

    def test_a_temporary_name_that_is_taken_is_left_alone(self):              # gate round 8 (F-116)
        other = os.path.join(self.d, f'.IC-Memo_T.docx.partial-{os.getpid()}-1'); _w(other, 'other')
        ok, d1, d2, lines = self._release_with(lambda real, fin, fout, d1, d2: real(fin, fout))
        self.assertIs(ok, False); self.assertIn('Nothing released', lines[-1]); self.assertEqual(_r(other), 'other')
        self.assertEqual([f for f in os.listdir(self.d) if '.partial-' in f], [os.path.basename(other)])
        self.assertFalse(os.path.exists(d1) or os.path.exists(d2))

    def test_a_release_name_taken_after_the_model_published_takes_the_model_back(self):   # gate round 5 (F-059)
        def copy(real, fin, fout, d1, d2):
            real(fin, fout)
            if not os.path.exists(d2) and fin.name.endswith('s2.docx'): _w(d2, 'someone else')
        ok, d1, d2, lines = self._release_with(copy)
        self.assertFalse(ok, lines); self.assertFalse(os.path.exists(d1))
        with open(d2, encoding='utf-8') as fh: self.assertEqual(fh.read(), 'someone else')
        self.assertTrue(any('already exists' in l for l in lines), lines)

    def _publish_with(self, publish, readonly=False):
        """_release a model and a memo with _publish replaced by publish(real, tmp, dest, call number)."""
        s1, s2 = os.path.join(self.d, 's1.xlsx'), os.path.join(self.d, 's2.docx')
        d1, d2 = os.path.join(self.d, 'ORA_Model_P.xlsx'), os.path.join(self.d, 'IC-Memo_P.docx')
        for s, t in ((s1, 'model'), (s2, 'memo')):
            if os.path.exists(s): os.chmod(s, 0o600)
            _w(s, t)
            if readonly: os.chmod(s, stat.S_IREAD)
        real, n, lines = RC._publish, [0], []

        def stub(tmp, dest):
            n[0] += 1; publish(real, tmp, dest, n[0])
        RC._publish = stub
        try:
            ok = RC._release([(s1, d1, 'model'), (s2, d2, 'memo')], lines)
        except KeyboardInterrupt:
            ok = 'interrupted'
        finally:
            RC._publish = real
        return ok, {os.path.basename(p): _r(p) for p in (d1, d2) if os.path.exists(p)}, lines, \
            [f for f in os.listdir(self.d) if '.partial-' in f]

    def test_a_publish_error_takes_the_model_back(self):                     # F-076, F-084
        def locked(real, tmp, dest, n):
            if n == 2: raise PermissionError(32, 'in use')
            real(tmp, dest)
        for readonly in (False, True):
            ok, left, lines, temps = self._publish_with(locked, readonly)
            self.assertIs(ok, False); self.assertEqual((left, temps), ({}, []), lines)
            self.assertTrue(any('Nothing released' in l for l in lines), lines)

    def test_an_interrupt_right_after_a_publish_leaves_no_half_pair(self):   # F-078
        for at in (1, 2):
            def interrupt(real, tmp, dest, n, at=at):
                real(tmp, dest)
                if n == at: raise KeyboardInterrupt
            ok, left, lines, temps = self._publish_with(interrupt)
            self.assertEqual((ok, left, temps), ('interrupted', {}, []), lines)

    def test_taking_back_never_removes_another_sessions_file(self):          # F-077
        def swapped(real, tmp, dest, n):
            if n == 2:                                                       # the model was archived and replaced meanwhile
                m = os.path.join(self.d, 'ORA_Model_P.xlsx'); os.replace(m, os.path.join(self.d, 'archived.xlsx')); _w(m, 'other')
                raise PermissionError(32, 'in use')
            real(tmp, dest)
        ok, left, lines, temps = self._publish_with(swapped)
        self.assertIs(ok, False); self.assertEqual((left, temps), ({'ORA_Model_P.xlsx': 'other'}, []), lines)

    def test_a_clean_publish_releases_both(self):
        ok, left, lines, temps = self._publish_with(lambda real, tmp, dest, n: real(tmp, dest))
        self.assertIs(ok, True); self.assertEqual((left, temps), ({'ORA_Model_P.xlsx': 'model', 'IC-Memo_P.docx': 'memo'}, []))


class MemoKit(unittest.TestCase):
    def text(self, build):
        K.start('h'); build()
        runs = [r for p in K.doc.element.body.iter(K.qn('w:p')) for r in p.iter(K.qn('w:r'))]
        sup = [''.join(t.text for t in r.iter(K.qn('w:t'))) for r in runs if r.find('.//' + K.qn('w:vertAlign')) is not None]
        return ''.join(t.text or '' for t in K.doc.element.body.iter(K.qn('w:t'))), sup

    def test_only_a_provenance_tag_becomes_a_marker(self):                   # gate round 6 (F-075)
        txt, sup = self.text(lambda: K.para('A [EST] b [FORECAST: 2030] c [ESTOPPEL pending] d [DATA-GAP] e [UNVERIFIED] f [SPECULATIVE]'))
        self.assertEqual(sup, ['E', 'F', 'G', 'U', 'S']); self.assertIn('[ESTOPPEL pending]', txt); self.assertNotIn('[EST]', txt)

    def test_a_lower_case_est_is_a_marker_and_other_brackets_are_not(self):   # gate round 7 (F-101)
        txt, sup = self.text(lambda: K.para('Rent 9.50 [est] roof [est: 2 quotes] [establish] [forecast by seller]'))
        self.assertEqual(sup, ['E', 'E']); self.assertEqual(txt, 'Rent 9.50E roofE [establish] [forecast by seller]')

    def test_v3_headings_use_the_brand_font_not_the_theme_font(self):         # gate round 13 (checked in Word)
        M3.start()
        for lvl, sz in ((1, 13), (2, 11)):
            st = M3.doc.styles[f'Heading {lvl}']; a = st.element.rPr.rFonts.attrib
            self.assertEqual((a[K.qn('w:ascii')], a[K.qn('w:hAnsi')], st.font.size.pt), ('DM Sans', 'DM Sans', sz))
            self.assertFalse([k for k in a if k.lower().endswith('theme')], lvl)

    def test_headings_use_the_brand_font_not_the_theme_font(self):            # gate round 7 (F-100; checked in Word)
        K.start('h')
        for lvl, sz in ((1, 15), (2, 11.5), (3, 10.5)):
            st = K.doc.styles[f'Heading {lvl}']; a = st.element.rPr.rFonts.attrib
            self.assertEqual((a[K.qn('w:ascii')], a[K.qn('w:hAnsi')], st.font.size.pt), ('DM Sans', 'DM Sans', sz))
            self.assertFalse([k for k in a if k.lower().endswith('theme')], lvl)

    def test_header_legend_and_colours(self):                                 # gate round 9 (F-132)
        K.start('Internal, not for counterparty distribution'); s = K.sec
        self.assertEqual(s.header.paragraphs[0].text, 'Internal, not for counterparty distribution')
        for marker in ('\u1d31 ORA estimate', '\u1da0 forecast', '\u1d33 data gap', '\u1d41 unverified', '\u02e2 speculative'):
            self.assertIn(marker, s.footer.paragraphs[0].text)
        look = lambda c: ([x.get(K.qn('w:fill')) for x in c._tc.iter(K.qn('w:shd'))], [str(r.font.color.rgb) for p in c.paragraphs for r in p.runs if r.text])
        red, green, gold, navy, white = 'A23B3B', '3E7D5A', 'C9A96E', '1B2A4A', 'FFFFFF'
        want = {'PASS': (green, white), 'DONE': (green, white), 'GREEN': (green, white), 'FLAG': (red, white), 'HIGH': (red, white), 'RED': (red, white),
                'WATCH': (gold, navy), 'OPEN': (gold, navy), 'MED': ('E3C27A', navy), 'AMBER': ('E3C27A', navy), 'LOW': ('CFE3D6', navy)}
        t = K.table(['Risk'], [[w] for w in want], [2], badge_cols=(0,))
        self.assertEqual([look(r.cells[0]) for r in t.rows], [([navy], [white])] + [([f], [c]) for f, c in want.values()])
        last = lambda: K.doc.tables[-1].rows[0].cells
        K.verdict_banner('BUY', 'at the walk'); self.assertEqual(look(last()[0]), ([navy], [white, 'F5F3EF']))
        K.kpi_tiles([('A', '1', 'ok', False), ('B', '2', 'below floor', True)])
        self.assertEqual([look(c)[1][-1] for c in last()], ['555555', red])
        K.two_col(('Why buy', []), ('Risks', [])); edge = lambda c: [x.get(K.qn('w:color')) for x in c._tc.iter(K.qn('w:top')) if x.get(K.qn('w:color'))]
        self.assertEqual([(look(c)[1], edge(c)) for c in last()], [([green], [green]), ([red], [red])])

    def test_badges_bottom_line_and_new_page(self):                           # gate round 7 (F-110)
        K.start('h')
        t = K.table(['Test', 'Result'], [['PASS', 'PASS'], ['IRR', 'FLAG: 9.0%'], ['x', 'other']], [2, 2], badge_cols=(1,))
        fill = lambda c: [s.get(K.qn('w:fill')) for s in c._tc.iter(K.qn('w:shd'))]
        self.assertEqual([fill(r.cells[1]) for r in t.rows], [['1B2A4A'], ['3E7D5A'], ['A23B3B'], []])
        self.assertEqual(fill(t.rows[1].cells[0]), [])                        # a status word outside a badge column stays plain
        self.assertEqual(self.text(lambda: K.bottom_line('buy'))[0], 'Bottom line  buy')
        K.start('h')
        self.assertEqual([K.h1('a', newpage=True).paragraph_format.page_break_before, K.h1('b').paragraph_format.page_break_before], [True, False])

    def test_every_block_prints_each_argument_in_its_place(self):             # gate round 8 (F-118)
        def paras(build):
            K.start('h'); build()
            got = (''.join(t.text or '' for t in p.iter(K.qn('w:t'))) for p in K.doc.element.body.iter(K.qn('w:p')))
            return [t for t in got if t]
        for build, want in (
                (lambda: K.kpi_tiles([('PRICE', '$1.00M', 'walk 0.90M', False), ('IRR', '9.0%', 'floor 8.0%', True)]),
                 ['PRICE', '$1.00M', 'walk 0.90M', 'IRR', '9.0%', 'floor 8.0%']),
                (lambda: K.table(['Line', 'Amount', 'Test'], [['NOI', '81,000', 'FLAG: 9.0%'], ['Note', 'plain text', 'other']], [2, 2, 2], badge_cols=(2,)),
                 ['Line', 'Amount', 'Test', 'NOI', '81,000', 'FLAG: 9.0%', 'Note', 'plain text', 'other']),
                (lambda: K.callout('DECISIONS', [('Approve', 'the bid at 1.00M'), 'Order the survey'], numbered='box'),
                 ['DECISIONS', '\u2610 Approve the bid at 1.00M', '\u2610 Order the survey']),
                (lambda: K.callout('T', [('a', 'b'), 'c'], numbered=True), ['T', '1. a b', '2. c']),
                (lambda: K.callout('T', [('a', 'b'), 'c']), ['T', '\u2022 a b', '\u2022 c']),
                (lambda: K.verdict_banner('BUY', 'at the walk'), ['BUY', 'at the walk']),
                (lambda: K.two_col(('Why', ['cheap', 'full']), ('Risks', ['roof'])), ['Why', '\u2022 cheap', '\u2022 full', 'Risks', '\u2022 roof']),
                (lambda: K.title_block('kicker', 'title', 'subtitle', 'meta'), ['kicker', 'title', 'subtitle', 'meta']),
                (lambda: K.para('text', lead='Lead'), ['Lead  text']), (lambda: K.bullet('text', lead='Lead'), ['Lead text']),
                (lambda: K.note('a note'), ['a note']), (lambda: K.h1('Heading'), ['Heading']), (lambda: K.bottom_line('buy it'), ['Bottom line  buy it']),
                (lambda: K.glossary([('NNN', 'triple net')]), ['Term', 'Meaning', 'NNN', 'triple net'])):
            self.assertEqual(paras(build), want)

    def test_tags_become_markers_in_every_block(self):                       # gate round 6 (F-075)
        x = 'x [EST]'
        for name, build, n in (('kpi', lambda: K.kpi_tiles([(x, x, x, True)]), 3), ('callout', lambda: K.callout(x, [(x, x), x]), 4),
                               ('verdict', lambda: K.verdict_banner(x, x), 2), ('para', lambda: K.para(x, lead=x), 2),
                               ('bullet', lambda: K.bullet(x, lead=x), 2), ('h1', lambda: K.h1(x), 1), ('table', lambda: K.table([x], [[x]], [2]), 2),
                               ('two_col', lambda: K.two_col((x, [x]), (x, [x])), 4), ('title', lambda: K.title_block(x, x, x, x), 4),
                               ('bottom', lambda: K.bottom_line(x), 1), ('note', lambda: K.note(x), 1)):
            txt, sup = self.text(build)
            self.assertEqual(sup, ['E'] * n, name); self.assertNotIn('[EST]', txt, name)


class LintRound2(unittest.TestCase):
    """round-2 review: a status cell must carry a status CF rule; static fills and no-op rules do not count."""

    def setUp(self):
        self.d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, self.d, True)
        self.p = os.path.join(self.d, 'm.xlsx'); v2_workbook(self.p)

    def edit(self, fn):
        wb = openpyxl.load_workbook(self.p); fn(wb); wb.save(self.p)
        return lint(self.p)

    def test_static_green_fill_on_a_flag_fails(self):
        from openpyxl.styles import PatternFill

        def f(wb):
            c = wb['Dashboard']['B5']; c.value = 'FLAG: DSCR 1.10x'; c.fill = PatternFill('solid', fgColor='3E7D5A')
        rc, out = self.edit(f)
        self.assertEqual(rc, 1, out); self.assertIn('status-uncolored', out)

    def colour(self, rng, cells, red=None, green=None, red_fill=MK.RED_F, green_fill=MK.GREEN_F, extra=None):
        """lint a fresh workbook whose `cells` read FAIL under these two rules; default = what pass_fail_cf writes."""
        from openpyxl.formatting.rule import FormulaRule
        self.setUp()
        r0, g0 = MK.status_formulas(MK.cf_anchor(rng))

        def f(wb):
            d = wb['Dashboard']
            for c in cells.split(): d[c] = 'FAIL'
            for formula, fill in ((red or r0, red_fill), (green or g0, green_fill)):
                if fill is not None: d.conditional_formatting.add(rng, FormulaRule(formula=[formula], fill=fill))
            if extra is not None: d.conditional_formatting.add(*extra)
        rc, out = self.edit(f)
        return 'status-uncolored' in out

    def test_the_kit_pair_counts_on_one_cell_many_rows_and_many_areas(self):
        for rng, cells in (('B5', 'B5'), ('B5:B8', 'B5 B6 B7 B8'), ('B5:C5', 'B5 C5'), ('B5 B7', 'B5 B7'),
                           ('B7:B8 C5:C6', 'B7 B8 C5 C6'), ('C5:C6 B7:B8', 'B7 B8 C5 C6')):
            self.assertFalse(self.colour(rng, cells), rng)

    def test_the_anchor_is_the_corner_of_the_box_around_every_area(self):     # gate round 6 (F-068; checked in Excel)
        self.assertEqual([MK.cf_anchor(r) for r in ('B5', 'B5:B8', 'B7:B8 D5:D6', 'D5:D6 B7:B8', 'AA3 B9')],
                         ['B5', 'B5', 'B5', 'B5', 'B3'])
        red, green = MK.status_formulas('B7')                                 # the first area's corner is not the anchor
        self.assertTrue(self.colour('B7:B8 C5:C6', 'B7 B8 C5 C6', red, green))

    def test_a_rule_that_reads_another_or_a_fixed_cell_does_not_count(self):   # rounds 3-6 (F-023, F-061, F-088)
        for rng, cells, ref in (('B5', 'B5', 'Z99'), ('B5', 'B5', 'B6'), ('B5', 'B5', 'C5'), ('B5:B8', 'B5 B8', '$B$5'),
                                ('B5 B7', 'B5 B7', '$B$5'), ('B5:C5', 'B5 C5', '$B5'), ('B5:B8', 'B5 B8', 'B$5')):
            red, green = MK.status_formulas(ref)
            self.assertTrue(self.colour(rng, cells, red, green), (rng, ref))
            self.assertTrue(self.colour(rng, cells, red=red), (rng, ref)); self.assertTrue(self.colour(rng, cells, green=green), (rng, ref))

    def test_one_rule_of_the_pair_is_not_enough(self):
        self.assertTrue(self.colour('B5', 'B5', green_fill=None)); self.assertTrue(self.colour('B5', 'B5', red_fill=None))

    def test_the_fill_must_show_in_excel_in_the_right_colour(self):           # F-043, F-058, F-083
        from openpyxl.styles import Color, PatternFill
        self.assertFalse(self.colour('B5', 'B5', red_fill=PatternFill(bgColor='FFA23B3B')))     # as Excel saves it
        for fill in (PatternFill(), PatternFill('solid', fgColor='A23B3B'), PatternFill(bgColor=Color(indexed=64)), MK.GREEN_F,
                     PatternFill('gray125', bgColor='A23B3B'), PatternFill(bgColor='FFFFFF')):
            self.assertTrue(self.colour('B5', 'B5', red_fill=fill), fill)
        self.assertTrue(self.colour('B5', 'B5', green_fill=MK.RED_F))

    def test_any_other_rule_shape_or_an_extra_rule_fails(self):               # gate round 6 (F-069, F-070)
        from openpyxl.formatting.rule import CellIsRule, FormulaRule, Rule
        from openpyxl.styles.differential import DifferentialStyle
        dxf = DifferentialStyle(fill=MK.RED_F)
        for extra in (CellIsRule(operator='equal', formula=['"FAIL"'], fill=MK.RED_F), FormulaRule(formula=['FALSE'], fill=MK.RED_F),
                      Rule(type='containsText', operator='containsText', text='FAIL', dxf=dxf)):
            self.assertTrue(self.colour('B5', 'B5', extra=('A1:C9', extra)), extra.type)          # the pair plus another rule
            self.assertTrue(self.colour('B5', 'B5', red_fill=None, extra=('B5', extra)), extra.type)   # in place of one
            for at in ('C5', 'B9'): self.assertFalse(self.colour('B5', 'B5', extra=(at, extra)), (at, extra.type))   # elsewhere: no matter

    def test_pass_fail_cf_gives_each_status_its_colour(self):                 # gate round 6 (F-083)
        ws = openpyxl.Workbook().active; MK.pass_fail_cf(ws, '$B$5:$B$8')
        (cf,) = list(ws.conditional_formatting); self.assertEqual(str(cf.sqref), 'B5:B8')
        red, green = cf.rules
        self.assertEqual((red.formula[0], green.formula[0]), MK.status_formulas('B5'))
        self.assertEqual((red.dxf.fill.bgColor.rgb, green.dxf.fill.bgColor.rgb), ('00A23B3B', '003E7D5A'))
        is_green = 'OR(EXACT(LEFT(TRIM(B5),4),"PASS"),EXACT(LEFT(TRIM(B5),6),"SOLVED"))'
        self.assertEqual(green.formula[0], is_green)
        self.assertEqual(red.formula[0], f'AND(NOT({is_green}),OR(ISNUMBER(FIND("FLAG",B5)),ISNUMBER(FIND("FAIL",B5)),ISNUMBER(FIND("CHECK",B5))))')

    def test_every_status_word_needs_the_rules_and_pass_fail_cf_covers_it(self):   # F-087
        for w in ('PASS', 'SOLVED', 'FLAG', 'FAIL', 'CHECK', 'FLOOR-FLAGGED', '  FLAG: DSCR', 'PASS (0 FAIL)'):
            self.setUp()
            rc, out = self.edit(lambda wb: wb['Dashboard'].__setitem__('B6', w))
            self.assertEqual(rc, 1, w); self.assertIn('no pass_fail_cf rules', out)
            rc, out = self.edit(lambda wb: MK.pass_fail_cf(wb['Dashboard'], 'B6'))
            self.assertEqual(rc, 0, out)
        rc, out = self.edit(lambda wb: wb['Dashboard'].__setitem__('B6', '\nFLAG'))    # Excel's TRIM keeps a line break
        self.assertEqual(rc, 1, out); self.assertIn('hides it from the rule', out)

    def test_a_calculated_status_needs_the_rules(self):                       # F-087
        self.edit(lambda wb: wb['Dashboard'].__setitem__('B6', '=IF(B2<1,"FLAG: DSCR","PASS")'))
        cache_values(self.p, 'Dashboard', {'B6': 'FLAG: DSCR'})
        rc, out = lint(self.p)
        self.assertEqual(rc, 1, out); self.assertIn('status-uncolored', out); self.assertNotIn('not-recalculated', out)
        self.edit(lambda wb: MK.pass_fail_cf(wb['Dashboard'], 'B6')); cache_values(self.p, 'Dashboard', {'B6': 'FLAG: DSCR'})
        rc, out = lint(self.p)
        self.assertEqual(rc, 0, out)

    def test_every_excel_error_fails(self):                                   # F-087
        for e in ('#DIV/0!', '#N/A', '#REF!', '#VALUE!', '#NAME?', '#NUM!', '#NULL!', '#SPILL!'):
            self.setUp()
            rc, out = self.edit(lambda wb: wb['QC & Sources'].__setitem__('B20', e))
            self.assertEqual(rc, 1, e); self.assertIn('formula-error', out)

    def test_more_than_two_percent_of_formulas_without_a_value_fails(self):   # F-087
        def f(wb):
            for r in range(5, 105): wb['Inputs'][f'C{r}'] = '=1+1'
        for cached, want in ((97, 1), (98, 0)):
            self.setUp(); self.edit(f); cache_values(self.p, 'Inputs', {f'C{r}': 2 for r in range(5, 5 + cached)})
            rc, out = lint(self.p)
            self.assertEqual(rc, want, out); self.assertEqual('not-recalculated' in out, bool(want))

    def test_widths_are_read_the_way_excel_saves_them(self):                  # gate round 6 (F-067)
        ws = openpyxl.Workbook().active
        d = ws.column_dimensions['B']; d.width, d.min, d.max = 40, 2, 5       # one record for B:E, as Excel writes it
        ws.column_dimensions['D'].width = 12
        ws.column_dimensions['G'].width = 30; ws.column_dimensions['G'].hidden = True
        w = MK.column_widths(ws)
        self.assertEqual([w(i) for i in range(1, 9)], [9.14, 40, 40, 12, 40, 9.14, 0, 9.14])
        self.assertNotIn('F', ws.column_dimensions)                           # reading a width never creates a record
        ws.sheet_format.defaultColWidth = 20
        self.assertEqual(MK.column_widths(ws)(6), 20)

    def test_a_grouped_width_neither_fails_nor_hides_a_cut(self):
        def f(wb, width):
            q = wb['QC & Sources']; d = q.column_dimensions['B']; d.width, d.min, d.max = width, 2, 4
            q['C7'] = 'x' * 12; q['D7'] = 'next'
        rc, out = self.edit(lambda wb: f(wb, 60)); self.assertEqual(rc, 0, out)
        rc, out = self.edit(lambda wb: f(wb, 6)); self.assertEqual(rc, 1, out); self.assertIn('text-cut', out)

    def test_autoheight_uses_grouped_widths_and_sizes_formula_text(self):     # gate round 6 (F-067, F-072)
        ws = openpyxl.Workbook().active
        d = ws.column_dimensions['B']; d.width, d.min, d.max = 60, 2, 4
        ws.column_dimensions['F'].width = 5; ws.column_dimensions['F'].hidden = True
        long = 'word ' * 40
        ws['C2'], ws['C3'], ws['C4'], ws['F5'] = long, f'="{long}"&TEXT(A1,"0.0%")', '=SUM(A1:A9)', long
        ws['C6'] = '="a ""b"""&CHAR(10)&"c"'
        for c in ('C2', 'C3', 'C4', 'F5', 'C6'): ws[c].alignment = Alignment(wrap_text=True)
        MK.autoheight(ws)
        h = lambda r: ws.row_dimensions[r].height
        self.assertAlmostEqual(h(2), 62.4); self.assertAlmostEqual(h(3), h(2))                   # 4 lines of 11pt + 3
        self.assertEqual((h(4), h(5)), (None, None)); self.assertEqual(MK._shown(ws['C6'].value), 'a "b"\nc')

    # gate round 8 (F-112): heights and widths Excel 365's own AutoFit gave these cells (2026-12-06), not this kit's arithmetic
    NOTE = 'The seller pays for the roof work before closing, and the credit is shown as a separate line below the price.'
    CAPS = 'RENEWAL RENT IS SET AT MARKET WITH A FIVE PERCENT CAP'
    HYPH = 'A long-hold, low-basis, well-located flex building with drive-in doors and above-average clear height'
    EXCEL_ROWS = ((NOTE, 14, 'DM Sans', 10, False, 0, 108), (NOTE, 14, 'DM Sans', 10, True, 0, 121.5), (NOTE, 14, 'DM Sans', 10, False, 4, 216),
                  (NOTE, 14, 'DM Sans', 14, True, 0, 220.5), (NOTE, 14, 'IBM Plex Mono', 8, False, 0, 101.7), (NOTE, 14, 'Calibri', 11, False, 0, 114),
                  (NOTE, 24, 'DM Sans', 10, False, 0, 67.5), (NOTE, 40, 'DM Sans', 10, False, 0, 40.5), (NOTE * 4, 24, 'DM Sans', 10, False, 0, 229.5),
                  (CAPS, 12, 'DM Sans', 10, False, 0, 81), (CAPS, 30, 'DM Sans', 10, False, 0, 27), (CAPS, 30, 'DM Sans', 10, True, 0, 40.5),
                  (HYPH, 12, 'DM Sans', 10, False, 0, 121.5), (HYPH, 18, 'DM Sans', 10, True, 0, 81), ('x' * 60, 20, 'DM Sans', 10, False, 0, 40.5),
                  ('line one\nline two\n\nline four', 30, 'DM Sans', 10, False, 0, 54),
                  ('\n'.join(['item'] * 20), 30, 'IBM Plex Mono', 8, False, 0, 225))                  # gate round 9 (F-131)
    EXCEL_LABELS = (('Little fill-in units', 'DM Sans', 10, False, 0, 14.07), ('Little fill-in units', 'DM Sans', 10, True, 0, 15.0),
                    ('Little fill-in units', 'IBM Plex Mono', 8, False, 0, 18.2), ('Little fill-in units', 'Calibri', 11, False, 0, 13.66),
                    ('BINDING WALK PRICE', 'DM Sans', 10, False, 0, 18.66), ('BINDING WALK PRICE', 'DM Sans', 10, True, 0, 19.33),
                    ('BINDING WALK PRICE', 'DM Sans', 10, False, 3, 22.93), ('Management fee (4% of EGI)', 'DM Sans', 10, True, 0, 25.8),
                    ('WWW MMM 1,000', 'DM Sans', 10, False, 0, 16.33),
                    ('TENANT REIMBURSES PROPERTY TAXES', 'IBM Plex Mono', 9, False, 0, 30.93),            # gate round 9 (F-125)
                    ('Replacement cost, adjusted LOW ($/SF)', 'IBM Plex Mono', 12, True, 0, 48.33),
                    ('TENANT REIMBURSES PROPERTY TAXES', 'DM Sans', 8, False, 0, 26.4))

    # gate round 10 (F-140): for every size in the kit's table, the height of ten lines and the width of one label in Excel
    SIZES, LABEL = (7, 8, 9, 10, 11, 12, 13, 14, 16, 18, 20, 22, 24), 'Replacement cost, adjusted LOW ($/SF)'
    for _font, _pts, _wid in (('DM Sans', (98.3, 109.2, 120.4, 135, 146.3, 161.3, 176.3, 183.8, 213.8, 240, 262.5, 292.5, 318.8),
                               (24.4, 27, 30.86, 34.53, 37.53, 40.86, 44.93, 47.46, 55.33, 61.66, 68.13, 76.2, 81.93)),
                              ('IBM Plex Mono', (94.9, 112.9, 127.5, 138.8, 150, 165, 180, 187.5, 217.5, 240, 266.3, 292.5, 326.3),
                               (28, 33.2, 35.66, 40.66, 43.33, 48.33, 53.46, 56, 66.2, 73.8, 81.33, 89, 96.66))):
        for _s, _p, _w2 in zip(SIZES, _pts, _wid):
            EXCEL_ROWS += (('\n'.join(['item'] * 10), 30, _font, _s, False, 0, _p),); EXCEL_LABELS += ((LABEL, _font, _s, False, 0, _w2),)

    def test_wrapped_rows_match_what_excel_needs(self):
        def sheets(wb, height):
            """one tab per case; height(Excel's height, one line) sets the row, or None for autoheight."""
            for i, (text, w, font, sz, bold, indent, pts) in enumerate(self.EXCEL_ROWS):
                q = wb.create_sheet(f'N{i}'); q.freeze_panes = 'A2'; q.column_dimensions['B'].width = w; c = q['B3']; c.value = text
                c.font = Font(name=font, size=sz, bold=bold); c.alignment = Alignment(wrap_text=True, horizontal='left', indent=indent)
                if height: q.row_dimensions[3].height = height(pts, sz * 1.35)
                else:
                    MK.autoheight(q); self.assertGreater(q.row_dimensions[3].height, pts, (i, text))
                    self.assertLess(q.row_dimensions[3].height, pts * 1.2 + 20, (i, text))
        for height, want in ((None, set()), (lambda p, line: p, set()), (lambda p, line: p - line, {f'N{i}' for i in range(len(self.EXCEL_ROWS))})):
            self.setUp(); rc, out = self.edit(lambda wb: sheets(wb, height))
            self.assertEqual(set(re.findall(r'wrap-clipped +(N\d+)!B3', out)), want, out)

    def test_label_columns_match_what_excel_needs(self):
        for off, want in ((0, set()), (-1, {f'L{i}' for i in range(len(self.EXCEL_LABELS))})):
            def f(wb):
                for i, (text, font, sz, bold, indent, w) in enumerate(self.EXCEL_LABELS):
                    q = wb.create_sheet(f'L{i}'); q.freeze_panes = 'A2'; q.column_dimensions['B'].width = min(w + off, w * (1 + .03 * off)); c = q['B3']; c.value = text; q['C3'] = 'x'
                    c.font = Font(name=font, size=sz, bold=bold); c.alignment = Alignment(horizontal='left', indent=indent)
            self.setUp(); rc, out = self.edit(f)
            self.assertEqual(set(re.findall(r'text-cut +(L\d+)!B3', out)), want, out)

    # ---- gate round 10
    def test_a_font_without_a_size_counts_as_excel_shows_it(self):            # F-138: 11 pt, 146.3 high in Excel
        def f(wb, height=None):
            q = wb['Scenarios']; q.column_dimensions['M'].width = 14; c = q['M9']; c.value = self.NOTE
            c.font = Font(name='DM Sans'); c.alignment = Alignment(wrap_text=True); q.row_dimensions[9].height = height
            if height is None: MK.autoheight(q); self.assertGreater(q.row_dimensions[9].height, 146.2)
        for height, want in ((None, 0), (146.3, 0), (120, 1)):
            self.setUp(); rc, out = self.edit(lambda wb: f(wb, height)); self.assertEqual(out.count('Scenarios!M9 needs'), want, out)

    def test_only_rows_excel_fits_itself_may_have_no_height(self):            # F-136: Excel opens these at 108, 14.3 and 14.3
        for kind, want in (('text', 0), ('merged', 1), ('formula', 1)):
            def f(wb):
                q = wb['Scenarios']; q.column_dimensions['M'].width = 14; c = q['M9']; c.value = '="x"' if kind == 'formula' else self.NOTE
                c.font = Font(name='DM Sans', size=10); c.alignment = Alignment(wrap_text=True)
                if kind == 'merged': q.merge_cells('M9:N9')
            self.setUp(); rc, out = self.edit(f)
            if kind == 'formula': cache_values(self.p, 'Scenarios', {'M9': self.NOTE}); rc, out = lint(self.p)
            self.assertEqual((rc, out.count('wrap-clipped       Scenarios!M9')), (want, want), (kind, out))

    # ---- gate round 9
    def test_a_label_may_spill_over_default_columns(self):                    # F-127 (Excel shows all of it)
        t = 'Walk price legs against each offer made so far, and the overage at the current counter'
        for n, want in ((82, 0), (110, 1)):
            def f(wb):
                q = wb.create_sheet('Spill'); q.freeze_panes = 'A2'; q['B3'] = (t + ', before the buyer fee and closing costs')[:n]; q['J3'] = 'x'
                q['B3'].font = Font(name='DM Sans', size=10)
            self.setUp(); rc, out = self.edit(f); self.assertEqual(out.count('Spill!B3'), want, out)

    def test_autoheight_fits_every_cell_of_the_row(self):                     # F-126, F-132
        wrap, ten = Alignment(wrap_text=True), Font(name='DM Sans', size=10)

        def height(cells, merge=None, hidden=None):
            ws = openpyxl.Workbook().active; ws.column_dimensions['D'].width = 40; ws.column_dimensions['E'].width = 12
            for a, (v, font, al) in cells.items(): ws[a].value, ws[a].font, ws[a].alignment = v, font, al
            if merge: ws.merge_cells(merge)
            if hidden: ws.column_dimensions[hidden].hidden = True
            MK.autoheight(ws); return ws.row_dimensions[3].height
        note, big = ('Two lines\nof note', ten, wrap), (1250000, Font(name='DM Sans', size=24, bold=True), Alignment())
        self.assertAlmostEqual(height({'D3': note}), 30)                      # 2 lines of 13.5 + 3
        self.assertGreaterEqual(height({'B3': big, 'D3': note}), 31.8)        # Excel gives 24 pt type 31.9
        self.assertAlmostEqual(height({'B3': big, 'D3': note}, hidden='B'), 30)
        self.assertIsNone(height({'B3': big}))                                # Excel sizes a row without a wrapped note itself
        tall = ('one\ntwo\nthree\nfour', ten, wrap)
        self.assertAlmostEqual(height({'D3': tall, 'E3': note}), 57); self.assertAlmostEqual(height({'D3': note, 'E3': tall}), 57)
        wide = ('A note that needs the whole merged width to stay on two lines of text', ten, wrap)
        self.assertAlmostEqual(height({'E3': wide}, merge='E3:H3'), 30); self.assertGreater(height({'E3': wide}), 80)

    def test_a_group_of_hidden_columns_needs_no_colour(self):                 # F-132
        for hide, want in ((True, 0), (False, 1)):
            def f(wb):
                q = wb['Scenarios']; q['M9'] = 'FLAG'; d = q.column_dimensions['K']; d.min, d.max, d.width, d.hidden = 11, 14, 12, hide
            self.setUp(); rc, out = self.edit(f); self.assertEqual((rc, len(re.findall(r'status-uncolored +Scenarios!M9', out))), (want, want), out)

    def test_autoheight_stops_at_excels_row_limit(self):
        ws = openpyxl.Workbook().active; ws['A2'] = 'word ' * 900; ws['A2'].alignment = Alignment(wrap_text=True); MK.autoheight(ws)
        self.assertEqual(ws.row_dimensions[2].height, 409)

    # ---- gate round 8 (F-119, F-120)
    def test_every_tab_is_checked_also_one_outside_the_layout(self):
        for tab in V2 + ['Cost Seg']:
            def f(wb):
                q = wb[tab] if tab in wb.sheetnames else wb.create_sheet(tab)
                q['F40'] = 'FLAG: DSCR 1.10x'; q['H40'] = 'a label far too long for its column'; q['I40'] = 1; q['F41'] = '#REF!'
                q['F42'] = 'one\ntwo\nthree'; q['F42'].alignment = Alignment(wrap_text=True); q.row_dimensions[42].height = 15
            self.setUp(); rc, out = self.edit(f)
            self.assertEqual(rc, 1, out)
            self.assertEqual(set(re.findall(r'FAIL ([\w-]+) +' + re.escape(tab) + r'!(\w+)', out)),
                             {('status-uncolored', 'F40'), ('text-cut', 'H40'), ('formula-error', 'F41'), ('wrap-clipped', 'F42')}, tab)

    def test_a_calculated_error_fails_and_a_hidden_status_needs_no_colour(self):
        self.edit(lambda wb: wb['Scenarios'].__setitem__('F9', '=1/0')); cache_values(self.p, 'Scenarios', {'F9': '#DIV/0!'})
        rc, out = lint(self.p)
        self.assertEqual(rc, 1, out); self.assertRegex(out, r'formula-error +Scenarios!F9 #DIV/0!'); self.assertNotIn('not-recalculated', out)
        for hide, want in ((True, 0), (False, 1)):
            def f(wb): wb['Scenarios']['F9'] = 'FLAG'; MK.group_rows(wb['Scenarios'], 9, 9, hidden=hide)
            self.setUp(); self.assertEqual(self.edit(f)[0], want)

    def test_sheet_paths_written_the_way_excel_writes_them(self):
        self.edit(lambda wb: wb['Inputs'].__setitem__('C5', '=1+1')); cache_values(self.p, 'Inputs', {'C5': 2})
        with zipfile.ZipFile(self.p) as z: parts = {n: z.read(n) for n in z.namelist()}
        rels = parts['xl/_rels/workbook.xml.rels']; self.assertIn(b'"/xl/worksheets/', rels)       # openpyxl: absolute; Excel: relative
        parts['xl/_rels/workbook.xml.rels'] = rels.replace(b'"/xl/', b'"')
        with zipfile.ZipFile(self.p, 'w') as z:
            for n, data in parts.items(): z.writestr(n, data)
        rc, out = lint(self.p)
        self.assertEqual(rc, 0, out)

    def test_vertical_merge_counts_every_row_height(self):
        from openpyxl.styles import Alignment

        def f(wb):
            q = wb['QC & Sources']; q['B30'] = 'a fairly long note that wraps over several lines in a narrow column ' * 2
            q['B30'].alignment = Alignment(wrap_text=True); q.merge_cells('B30:B34')
            q.column_dimensions['B'].width = 30
            for r in range(30, 35): q.row_dimensions[r].height = 15
        rc, out = self.edit(f)
        self.assertNotIn('wrap-clipped', out)

    def test_pass_through_label_is_not_a_status(self):
        rc, out = self.edit(lambda wb: wb['Dashboard'].__setitem__('A9', 'Pass-through expenses'))
        self.assertEqual(rc, 0, out)

    def test_error_in_a_hidden_row_or_column_still_fails(self):
        def row(wb):
            q = wb['QC & Sources']; q['B20'] = '#REF!'; q.row_dimensions[20].hidden = True

        def col(wb):
            q = wb['QC & Sources']; q['C20'] = '#REF!'; q.column_dimensions['C'].hidden = True
        for f in (row, col):
            self.setUp(); rc, out = self.edit(f)
            self.assertEqual(rc, 1, out); self.assertIn('formula-error', out)

    def test_a_formula_calculated_to_blank_counts_as_calculated(self):        # gate round 7 (F-097; checked in Excel)
        def f(wb):
            for r in range(5, 15): wb['Inputs'][f'C{r}'] = '=IF(A1="x","",1)'
        for last, want in (('', 0), (None, 1)):                               # None: the tenth has no value at all
            self.setUp(); self.edit(f); cache_values(self.p, 'Inputs', {**{f'C{r}': '' for r in range(5, 14)}, 'C14': last})
            with zipfile.ZipFile(self.p) as z: parts = {n: z.read(n) for n in z.namelist()}
            book = parts['xl/workbook.xml'].decode('utf-8'); tabs = re.findall(r'<sheet .*?/>', book)
            parts['xl/workbook.xml'] = book.replace(''.join(tabs), ''.join(reversed(tabs))).encode('utf-8')     # tab order is not file order
            with zipfile.ZipFile(self.p, 'w') as z:
                for n, data in parts.items(): z.writestr(n, data)
            self.assertEqual(openpyxl.load_workbook(self.p).sheetnames, V2[::-1])
            rc, out = lint(self.p)
            self.assertEqual(rc, want, out); self.assertEqual('1 of 10 formulas have no cached value' in out, bool(want))

    def cuts(self, rows, widths=None, after=None, cached=None):
        """cells the lint reports as cut on a tab whose columns A:I are 12 wide: rows = {cell: value or (value, alignment)}."""
        self.setUp()

        def f(wb):
            q = wb['QC & Sources']
            for c in 'ABCDEFGHI': q.column_dimensions[c].width = (widths or {}).get(c, 12)
            for ref, v in rows.items():
                v, al = v if isinstance(v, tuple) else (v, None)
                q[ref] = v
                if al: q[ref].alignment = Alignment(**al)
            if after: after(q)
        self.edit(f)
        if cached: cache_values(self.p, 'QC & Sources', cached)
        return re.findall(r'text-cut +QC & Sources!(\w+)', lint(self.p)[1])

    def test_text_is_cut_where_excel_cuts_it(self):                           # gate round 7 (F-098; each case checked in Excel)
        t, hide = 'ABCDEFGHIJ KLMNOPQRST UVWXYZ 0123456789 END', lambda c: lambda q: setattr(q.column_dimensions[c], 'hidden', True)
        right, centre = dict(horizontal='right'), dict(horizontal='center')
        for name, want, rows, after in (
                ('empty cells to the right', [], {'D4': t}, None),
                ('enough empty cells', [], {'D4': t, 'H4': 1}, None),
                ('a filled cell further right', ['D4'], {'D4': t, 'F4': 1}, None),
                ('a blank-showing text cell', ['D4'], {'D4': t, 'E4': ' '}, None),
                ('a merged label', ['D4'], {'D4': t}, lambda q: q.merge_cells('D4:E4')),
                ('a wide enough merge', [], {'D4': t, 'H4': 1}, lambda q: q.merge_cells('D4:G4')),
                ('an empty merge beside it', ['D4'], {'D4': t}, lambda q: q.merge_cells('E4:H4')),
                ('an empty merge from the row above', ['D4'], {'D4': t}, lambda q: q.merge_cells('E3:H4')),
                ('a merge on another row', [], {'D4': t}, lambda q: q.merge_cells('E5:H6')),
                ('right-aligned, room on the left', [], {'E4': (t, right), 'F4': 1}, None),
                ('right-aligned, filled on the left', ['E4'], {'E4': (t, right), 'D4': 1}, None),
                ('right-aligned at the sheet edge', ['B4'], {'B4': (t, right)}, None),
                ('centred, room on both sides', [], {'D4': (t, centre)}, None),
                ('centred, filled on one side', ['D4'], {'D4': (t, centre), 'E4': 1}, None),
                ('centred, filled on the other', ['D4'], {'D4': (t, centre), 'C4': 1}, None),
                ('shrink to fit', [], {'D4': (t, dict(shrink_to_fit=True)), 'E4': 1}, None),
                ('fill alignment', ['D4'], {'D4': (t, dict(horizontal='fill'))}, None),
                ('a hidden filled column', [], {'D4': t, 'E4': 1}, hide('E')),
                ('a hidden empty column gives no room', ['D4'], {'D4': t, 'G4': 1}, hide('E'))):
            self.assertEqual(self.cuts(rows, after=after), want, name)

    def test_cut_text_from_a_formula_larger_type_and_an_indent(self):         # gate round 7 (F-109)
        self.assertEqual(self.cuts({'D4': '=A1&"x"', 'E4': 1}, cached={'D4': 'x' * 40}), ['D4'])
        self.assertEqual(self.cuts({'D4': 'x' * 40, 'E4': '=""'}, cached={'E4': ''}), ['D4'])

        def size(sz): return lambda q: setattr(q['D4'], 'font', Font(name='DM Sans', size=sz))
        self.assertEqual(self.cuts({'D4': 'x' * 12, 'E4': 1}, after=size(10)), [])
        self.assertEqual(self.cuts({'D4': 'x' * 12, 'E4': 1}, after=size(20)), ['D4'])
        self.assertEqual(self.cuts({'D4': ('x' * 10, dict(horizontal='left', indent=5)), 'E4': 1}, after=size(10)), ['D4'])

    def test_wrapped_text_is_measured_against_the_rows_that_show(self):       # gate round 7 (F-109)
        def f(wb, text, hidden=(), merge=None, height=15):
            q = wb['QC & Sources']; q.column_dimensions['B'].width = 30; q['B30'] = text
            q['B30'].alignment = Alignment(wrap_text=True); q['B30'].font = Font(name='DM Sans', size=10)
            if merge: q.merge_cells(merge)
            for r in range(30, 35): q.row_dimensions[r].height = height; q.row_dimensions[r].hidden = r in hidden
        note = 'x' * 160                                                      # 5 lines at width 30
        for want, kw in ((0, dict(text=note, merge='B30:B34')), (1, dict(text=note, merge='B30:B34', hidden=(31, 32, 33))),
                         (0, dict(text='one line')), (1, dict(text='line one\nline two')), (0, dict(text='line one\nline two', height=30))):
            self.setUp(); rc, out = self.edit(lambda wb: f(wb, **kw))
            self.assertEqual((rc, 'wrap-clipped' in out), (want, bool(want)), kw)

    def test_warnings_are_reported_and_do_not_fail(self):                     # gate round 7 (F-109)
        blue = Font(name='DM Sans', color='0000FF')

        def f(wb):
            i = wb['Inputs']; i.freeze_panes = None; i['A20'] = 'x'; i['A20'].font = Font(name='Arial')
            for ref, v, fmt, font in (('C21', 5, '0', Font(name='DM Sans', color='00FFFF')), ('C22', 5, '0', blue), ('D23', 5, 'General', blue), ('D24', 5, '0', blue)):
                i[ref] = v; i[ref].number_format = fmt; i[ref].font = font
        rc, out = self.edit(f)
        self.assertEqual(rc, 0, out)
        self.assertEqual(sorted(re.findall(r'WARN ([\w-]+) +(Inputs\S*)', out)),
                         [('input-not-blue', 'Inputs!C21'), ('no-freeze', 'Inputs'), ('number-general', 'Inputs!D23'), ('off-brand-font', 'Inputs!A20')])


class PageCheckRound2(unittest.TestCase):
    HDR, FTR = 'ORA · IC Memo v1 · Internal', 'Markers legend · Page 1 of 9'

    def page(self, n, lines):
        return [self.HDR] + lines + [self.FTR.replace('1', str(n))]

    def test_any_summary_spill_onto_page_two_fails(self):
        spill = ['☐ Item 4 of the decisions box', '☐ Item 5', '☐ Item 6', '☐ Item 7']
        pages = [self.page(1, ['RECOMMENDATION', 'DECISIONS NEEDED', '☐ Item 1', '☐ Item 2', '☐ Item 3']),
                 self.page(2, spill), self.page(3, ['Deal at a glance'] + [f'row {c}' for c in 'abcdefgh'])]
        f = PC.findings(pages, {}, ['RECOMMENDATION', 'DECISIONS NEEDED'], expect_p2_first='Deal at a glance')
        self.assertTrue(any('page 2 does not open with' in x for x in f), f)

    def test_clean_page_two_passes(self):
        pages = [self.page(1, ['RECOMMENDATION', 'DECISIONS NEEDED', '☐ Item 1', '☐ Item 2']),
                 self.page(2, ['Deal at a glance'] + [f'row {c}' for c in 'abcdefgh']),
                 self.page(3, [f'body {c}' for c in 'abcdefgh'])]
        self.assertEqual(PC.findings(pages, {}, ['RECOMMENDATION'], expect_p2_first='Deal at a glance'), [])

    def test_one_spilled_line_above_the_page_two_heading_or_no_page_two_fails(self):   # gate round 6 (F-086)
        p1 = self.page(1, ['RECOMMENDATION'] + [f'summary {c}' for c in 'abcdef'])
        p3 = self.page(3, [f'body {c}' for c in 'abcdefgh'])
        spilled = [p1, self.page(2, ['one spilled item', 'Deal at a glance'] + [f'row {c}' for c in 'abcdefgh']), p3]
        for pages in (spilled, [p1]):
            f = PC.findings(pages, {}, [], expect_p2_first='Deal at a glance')
            self.assertEqual([x[:7] for x in f], ['SUMMARY'], f)

    def test_two_page_spill_is_an_orphan(self):
        pages = [self.page(1, ['RECOMMENDATION'] + [f'summary {c}' for c in 'abcdef']), self.page(2, ['one spilled line'])]
        f = PC.findings(pages, {}, ['RECOMMENDATION'])
        self.assertTrue(any(x.startswith('ORPHAN   page 2') for x in f), f)

    def test_body_lines_differing_only_by_digits_are_not_chrome(self):
        pages = [self.page(i, [f'Year {y}: NOI {y * 1000}' for y in range(1, 9)]) for i in range(1, 5)]
        self.assertEqual(PC.findings(pages, {}, []), [])
        short = [self.page(i, [f'Year {y}: NOI {y * 1000}' for y in range(1, 5)]) for i in range(1, 5)]   # F-055
        self.assertEqual(PC.findings(short, {}, []), [])

    def test_page_numbers_are_chrome_so_a_three_line_page_is_an_orphan(self):   # F-056: digits normalized
        words = {1: 'alpha', 2: 'bravo', 3: 'charlie'}                   # no digits in the body, none shared
        pages = [self.page(i, [f'{words[i]} {w}' for w in ('one', 'two', 'three')]) for i in range(1, 4)]
        f = PC.findings(pages, {}, [])
        self.assertEqual([x[:15] for x in f], ['ORPHAN   page 1', 'ORPHAN   page 2', 'ORPHAN   page 3'], f)

    def test_a_page_with_only_an_image_is_not_blank(self):                    # F-056
        pages = [self.page(1, [f'alpha {c}' for c in 'abcdef']), [], self.page(3, [f'charlie {c}' for c in 'abcdef'])]
        self.assertEqual(PC.findings(pages, {2: 1}, []), [])
        self.assertEqual(PC.findings(pages, {}, []), ['BLANK    page 2'])


class IndependentVerifierGate(unittest.TestCase):
    """step 5 (D33, v4.79 doctrine): no model or memo is promoted without a valid `Independent verifier: PASS (...)` line.
    Agent ids and memo text are INVENTED."""
    import datetime as _dt
    TODAY = _dt.date(2026, 12, 18)

    def ok(self, line):
        return RC.verifier_problems(line, today=self.TODAY)

    def test_a_valid_pass_line_passes(self):
        for model in ('claude-opus-5-6', 'Opus 5.6', 'opus-5.6', 'claude-opus-6-0', 'Claude Opus 5.7'):
            self.assertEqual(self.ok(f'Independent verifier: PASS (agent-7, {model}, 2026-12-18, 3 findings resolved)'), [], model)
        self.assertEqual(self.ok('independent verifier : pass (a1, claude-opus-5-6, 2026-12-17, 1 finding resolved).'), [])

    def test_missing_line_blocks(self):
        probs = self.ok('Appendix A. Model Integrity Review\nTie-out PASS.')
        self.assertEqual(len(probs), 1); self.assertIn('no `Independent verifier', probs[0])

    def test_the_template_placeholder_blocks(self):
        self.assertTrue(self.ok('Independent verifier: PASS (agent id, model, date, n findings resolved)'))

    def test_non_pass_lines_block(self):
        for body in ('FAIL (a1, claude-opus-5-6, 2026-12-18, 2 findings open)', 'DRAFT', 'PENDING', 'PASS'):
            self.assertTrue(self.ok(f'Independent verifier: {body}'), body)

    def test_any_non_pass_line_blocks_even_beside_a_pass(self):
        good = 'Independent verifier: PASS (a1, claude-opus-5-6, 2026-12-18, 0 findings resolved)'
        self.assertTrue(self.ok(good + '\nIndependent verifier: FAIL (a2, claude-opus-5-6, 2026-12-18, 1 open)'))

    def test_model_floor(self):
        for model in ('claude-fable-5-2', 'Fable 5.2', 'claude-sonnet-5-5', 'Sonnet 5.5', 'claude-opus-4-1', 'Opus 5.4',
                      'opus', 'claude-haiku-5-5'):
            self.assertTrue(self.ok(f'Independent verifier: PASS (a1, {model}, 2026-12-18, 0 findings resolved)'), model)
        self.assertIn('Fable', ' '.join(self.ok('Independent verifier: PASS (a1, claude-fable-5-2, 2026-12-18, 0 findings resolved)')))

    def test_model_floor_by_verification_date(self):
        """D58 (Gabriel, 2026-12-21): Opus 5.6 from 2026-12-21; a 5.5 PASS dated earlier stays valid."""
        import datetime
        today = datetime.date(2027, 1, 15)
        def probs(model, date):
            return RC.verifier_problems(f'Independent verifier: PASS (a1, {model}, {date}, 0 findings resolved)', today=today)
        for model in ('claude-opus-5-5', 'Opus 5.5'):
            self.assertEqual(probs(model, '2026-12-20'), [], model)
            for date in ('2026-12-21', '2027-01-10'):
                self.assertIn('not Opus 5.6 or later', ' '.join(probs(model, date)), date)
        self.assertEqual(probs('claude-opus-5-6', '2026-12-21'), [])
        self.assertIn('not Opus 5.5 or later', ' '.join(probs('Opus 5.4', '2026-12-20')))
        self.assertIn('Fable', ' '.join(probs('claude-fable-5-2', '2026-12-20')))
        self.assertIn('not Opus 5.6 or later', ' '.join(probs('claude-opus-5-5', '20/12/2026')))   # unreadable date: strict

    def test_a_date_suffix_is_not_a_minor_version(self):
        def probs(model):
            return self.ok(f'Independent verifier: PASS (a1, {model}, 2026-12-18, 0 findings resolved)')
        for model in ('claude-opus-5-20260901', 'claude-opus-4-20250514', 'opus-20260901'):
            self.assertTrue(probs(model), model)
        for model in ('claude-opus-5-6-20261201', 'claude-opus-5-6[1m]'):
            self.assertEqual(probs(model), [], model)

    def test_fields(self):
        for body in ('(a1, claude-opus-5-6, 2026-12-18)', '(a1, claude-opus-5-6, 18/12/2026, 0 findings resolved)',
                     '(a1, claude-opus-5-6, 2027-01-30, 0 findings resolved)', '(a1, claude-opus-5-6, 2026-12-18, none)',
                     '(, claude-opus-5-6, 2026-12-18, 0 findings resolved)'):
            self.assertTrue(self.ok(f'Independent verifier: PASS {body}'), body)

    def test_a_word_memo_is_read_including_tables(self):
        import docx
        d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, d, True)
        path = os.path.join(d, 'memo.docx'); doc = docx.Document(); doc.add_paragraph('Appendix A. Model Integrity Review')
        doc.add_table(rows=1, cols=1).rows[0].cells[0].text = PASS_LINE; doc.save(path)
        self.assertEqual(RC.check_verifier_files([path]), {path: []})
        doc = docx.Document(); doc.add_paragraph('Appendix A. Model Integrity Review'); doc.save(path)
        self.assertTrue(RC.check_verifier_files([path])[path])

    def test_check_verifier_cli(self):
        d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, d, True)
        good, bad = os.path.join(d, 'good.md'), os.path.join(d, 'bad.md'); _w(good, PASS_LINE); _w(bad, 'Independent verifier: DRAFT')
        run = lambda *a: subprocess.run([sys.executable, os.path.join(HERE, 'release_check.py'), '--check-verifier', *a],
                                        capture_output=True, text=True, encoding='utf-8', errors='replace')
        self.assertEqual(run(good).returncode, 0)
        p = run(good, bad); self.assertEqual(p.returncode, 1); self.assertIn('BLOCKED', p.stdout)
        self.assertEqual(run().returncode, 2); self.assertEqual(run(os.path.join(d, 'missing.md')).returncode, 2)


class IndependentVerifierRelease(unittest.TestCase):          # reuses ReleaseCheck.setUp, not its tests
    def setUp(self):
        ReleaseCheck.setUp(self)
        _w(self.exp, '{"cells": {"Dashboard!B2": 0.081}}')
        self.rc_py = os.path.join(self.d, 'rc.py'); _w(self.rc_py, FAKE_RECALC % 0)
        self.pc = os.path.join(self.d, 'pc.py'); _w(self.pc, '')
        self.rel, self.memo_rel = os.path.join(self.d, 'rel.xlsx'), os.path.join(self.d, 'rel.docx')

    def run_gate(self, *extra):
        p = subprocess.run([sys.executable, os.path.join(HERE, 'release_check.py'), '--model', self.model, '--expected', self.exp,
                            '--recalc', self.rc_py, '--report', os.path.join(self.d, 'r.md')] + list(extra),
                           capture_output=True, text=True, encoding='utf-8', errors='replace')
        return p.returncode, p.stdout + p.stderr

    def test_a_full_model_without_any_verifier_evidence_is_never_promoted(self):
        rc, out = self.run_gate('--promote-model', self.rel)
        self.assertEqual(rc, 1, out); self.assertIn('5. independent verifier: FAIL', out); self.assertIn('--verifier-record', out)
        self.assertFalse(os.path.exists(self.rel))

    def test_a_full_model_with_a_valid_record_is_promoted(self):
        rc, out = self.run_gate('--promote-model', self.rel, '--verifier-record', self.vrec)
        self.assertEqual(rc, 0, out); self.assertIn('5. independent verifier: PASS', out); self.assertTrue(os.path.exists(self.rel))

    def test_a_bad_record_blocks(self):
        _w(self.vrec, 'Independent verifier: PASS (a1, claude-fable-5-2, 2026-01-02, 0 findings resolved)')
        rc, out = self.run_gate('--promote-model', self.rel, '--verifier-record', self.vrec)
        self.assertEqual(rc, 1, out); self.assertIn('Fable', out); self.assertFalse(os.path.exists(self.rel))

    def test_underwrite_mode_releases_a_model_alone(self):
        rc, out = self.run_gate('--promote-model', self.rel, '--mode', 'UNDERWRITE')
        self.assertEqual(rc, 0, out); self.assertIn('5. independent verifier: not required (UNDERWRITE', out)
        self.assertTrue(os.path.exists(self.rel))

    def test_a_memo_always_needs_its_own_pass_line(self):
        memo = os.path.join(self.d, 'memo.docx'); _w(memo, 'memo without the line')
        for mode in ('FULL', 'UNDERWRITE'):
            rc, out = self.run_gate('--memo', memo, '--page-check', self.pc, '--promote-memo', self.memo_rel,
                                    '--promote-model', self.rel, '--verifier-record', self.vrec, '--mode', mode)
            self.assertEqual(rc, 1, out); self.assertIn('5. independent verifier: FAIL', out)
            self.assertFalse(os.path.exists(self.rel)); self.assertFalse(os.path.exists(self.memo_rel))

    def test_the_memo_line_alone_covers_the_model(self):
        memo = os.path.join(self.d, 'memo.docx'); _w(memo, MEMO)
        rc, out = self.run_gate('--memo', memo, '--page-check', self.pc, '--promote-memo', self.memo_rel, '--promote-model', self.rel)
        self.assertEqual(rc, 0, out); self.assertTrue(os.path.exists(self.rel)); self.assertTrue(os.path.exists(self.memo_rel))

    def test_a_check_without_a_release_name_does_not_need_it(self):
        rc, out = self.run_gate()
        self.assertEqual(rc, 0, out); self.assertIn('not required (nothing promoted)', out)

    def test_a_missing_record_is_a_usage_error(self):
        rc, out = self.run_gate('--promote-model', self.rel, '--verifier-record', os.path.join(self.d, 'nope.md'))
        self.assertEqual(rc, 2, out); self.assertFalse(os.path.exists(self.rel))


if __name__ == '__main__':
    unittest.main()
