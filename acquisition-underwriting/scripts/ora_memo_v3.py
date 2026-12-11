"""ora_memo_v3.py — ORA IC memo format v3 ("long form"), adopted by Gabriel on 12/07/2026 for every FULL /
UNDERWRITE memo, with the 12/07 cleanup rules. Spec: references/ic-memo-format-v3.md (acquisition-underwriting v4.72).
    import ora_memo_v3 as M
    M.start()
    M.cover(eyebrow, title, meta, note)             # eyebrow 'OXFORD REALTY ADVISORS · INVESTMENT COMMITTEE MEMORANDUM · v10'
    M.glance()                                      # 'DEAL AT A GLANCE' label
    M.verdict_bar(text, tone='red'|'green'|'gold')
    M.kpi_grid([(LABEL, value, sub, flag), ...])    # 8 tiles, 4 per row
    M.table(hdrs, rows, widths)                     # navy header (repeats), mono body on parchment
    M.recommendation(text)                          # ends page 1
    M.h1('1. Executive Summary & Recommendation', newpage=True); M.h2(...); M.para(text, lead); M.bullet(text, lead)
    M.fig(png, reading)                             # chart + 'Reading.' paragraph
    M.question(code, text, why)                     # broker question + 'Why it matters:' line
    M.save(path)
Currency is '$'. Provenance tags ([EST], [FORECAST], [SPECULATIVE], [DATA-GAP], [UNVERIFIED]) stay inline as written.
Gate: docx_page_check.py memo.docx --v3-required (release_check.py --memo passes it by default).
"""
from docx import Document
from docx.shared import Pt, RGBColor, Inches
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

NAVY, GOLD, RED, GREEN, INK, MUTE, BODY = '1B2A4A', 'C9A96E', 'A23B3B', '3E7D5A', '1A1A1A', '555555', '333333'
SANS, SERIF, MONO = 'DM Sans', 'EB Garamond', 'IBM Plex Mono'
FOOT = 'Oxford Realty Advisors · 9510 Persimmon Tree Road, Potomac MD 20854 · Confidential · Page '
W_IN = 6.5
doc = None


def _font(r, name, size=None, bold=None, color=None, italic=None):
    r.font.name = name
    rpr = r._r.get_or_add_rPr(); rf = rpr.find(qn('w:rFonts'))
    if rf is None: rf = OxmlElement('w:rFonts'); rpr.insert(0, rf)
    for a in ('w:ascii', 'w:hAnsi', 'w:cs', 'w:eastAsia'): rf.set(qn(a), name)
    if size: r.font.size = Pt(size)
    if bold is not None: r.bold = bold
    if italic is not None: r.italic = italic
    if color: r.font.color.rgb = RGBColor.from_string(color)
    return r


def _sp(p, before=0, after=4, keep=False):
    f = p.paragraph_format; f.space_before = Pt(before); f.space_after = Pt(after)
    if keep: f.keep_with_next = True
    return p


def _fld(run, code):
    for t in ('begin', 'instr', 'separate', 'end'):
        if t == 'instr':
            e = OxmlElement('w:instrText'); e.set(qn('xml:space'), 'preserve'); e.text = code
        else:
            e = OxmlElement('w:fldChar'); e.set(qn('w:fldCharType'), t)
        run._r.append(e)


def start():
    global doc
    doc = Document(); s = doc.sections[0]
    s.page_width, s.page_height = Inches(8.5), Inches(11)
    s.left_margin = s.right_margin = Inches(1.0); s.top_margin = s.bottom_margin = Inches(0.75)
    n = doc.styles['Normal']; n.font.name = SERIF; n.font.size = Pt(11); n.font.color.rgb = RGBColor.from_string(INK)
    n.element.rPr.rFonts.set(qn('w:eastAsia'), SERIF); n.paragraph_format.space_after = Pt(6)
    for lvl, sz, b, a in ((1, 13, 14, 6), (2, 11, 10, 4)):
        h = doc.styles['Heading %d' % lvl]; h.font.name = SANS; h.font.size = Pt(sz); h.font.bold = True
        h.font.color.rgb = RGBColor.from_string(NAVY); h.font.italic = False
        rf = h.element.rPr.rFonts
        for a_ in ('w:ascii', 'w:hAnsi', 'w:cs', 'w:eastAsia'): rf.set(qn(a_), SANS)
        for a_ in ('asciiTheme', 'hAnsiTheme', 'eastAsiaTheme', 'cstheme'):          # a theme font wins over the named one in Word
            rf.attrib.pop(qn('w:' + a_), None)
        h.paragraph_format.space_before = Pt(b); h.paragraph_format.space_after = Pt(a); h.paragraph_format.keep_with_next = True
    fp = s.footer.paragraphs[0]; fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _font(fp.add_run(FOOT), MONO, 7, color=MUTE); _fld(_font(fp.add_run(), MONO, 7, color=MUTE), 'PAGE')
    return doc


def _shade(cell, fill):
    tcPr = cell._tc.get_or_add_tcPr(); e = OxmlElement('w:shd'); e.set(qn('w:val'), 'clear'); e.set(qn('w:color'), 'auto'); e.set(qn('w:fill'), fill); tcPr.append(e)


def _mar(cell, l=80, r=80, t=50, b=50):
    tcPr = cell._tc.get_or_add_tcPr(); m = OxmlElement('w:tcMar')
    for k, v in (('top', t), ('left', l), ('bottom', b), ('right', r)):
        e = OxmlElement('w:' + k); e.set(qn('w:w'), str(v)); e.set(qn('w:type'), 'dxa'); m.append(e)
    tcPr.append(m)


def _borders(cell, **kw):
    tcPr = cell._tc.get_or_add_tcPr(); b = OxmlElement('w:tcBorders')
    for side in ('top', 'left', 'bottom', 'right'):
        e = OxmlElement('w:' + side)
        if side in kw:
            sz, col = kw[side]; e.set(qn('w:val'), 'single'); e.set(qn('w:sz'), str(sz)); e.set(qn('w:color'), col)
        else:
            e.set(qn('w:val'), 'nil')
        b.append(e)
    tcPr.append(b)


def _widths(t, widths):
    t.autofit = False
    tblPr = t._tbl.tblPr; lay = OxmlElement('w:tblLayout'); lay.set(qn('w:type'), 'fixed'); tblPr.append(lay)
    tw = tblPr.find(qn('w:tblW'))
    if tw is None: tw = OxmlElement('w:tblW'); tblPr.append(tw)
    tw.set(qn('w:type'), 'dxa'); tw.set(qn('w:w'), str(int(sum(widths) * 1440)))
    grid = t._tbl.tblGrid
    for i, gc in enumerate(grid.findall(qn('w:gridCol'))):
        if i < len(widths): gc.set(qn('w:w'), str(int(widths[i] * 1440)))
    for row in t.rows:
        trPr = row._tr.get_or_add_trPr(); cs = OxmlElement('w:cantSplit'); trPr.append(cs)
        for i, w in enumerate(widths): row.cells[i].width = Inches(w)


def _gap(after=4):
    return _sp(doc.add_paragraph(), 0, after)


def cover(eyebrow, title, meta, note=None):
    _font(_sp(doc.add_paragraph(), 0, 2).add_run(eyebrow), SANS, 9, True, GOLD)
    _font(_sp(doc.add_paragraph(), 0, 2).add_run(title), SERIF, 18, True, NAVY)
    _font(_sp(doc.add_paragraph(), 0, 4).add_run(meta), MONO, 8.5, color=MUTE)
    if note: _font(_sp(doc.add_paragraph(), 0, 4).add_run(note), MONO, 8.5, color=MUTE)
    p = _sp(doc.add_paragraph(), 0, 4); pPr = p._p.get_or_add_pPr(); bd = OxmlElement('w:pBdr'); e = OxmlElement('w:bottom')
    for k, v in (('w:val', 'single'), ('w:sz', '8'), ('w:space', '4'), ('w:color', GOLD)): e.set(qn(k), v)
    bd.append(e); pPr.append(bd)


def glance():
    _font(_sp(doc.add_paragraph(), 3, 4).add_run('DEAL AT A GLANCE'), SANS, 10, True, NAVY)


def verdict_bar(text, tone='red'):
    t = doc.add_table(rows=1, cols=1); t.alignment = WD_TABLE_ALIGNMENT.CENTER; c = t.rows[0].cells[0]
    _shade(c, {'red': RED, 'green': GREEN, 'gold': GOLD}[tone]); _mar(c, 140, 140, 90, 90); _borders(c)
    p = c.paragraphs[0]; p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _font(p.add_run(text), SANS, 10.5, True, 'FFFFFF' if tone != 'gold' else NAVY)
    _widths(t, [W_IN]); _gap(3)


def kpi_grid(tiles, per_row=4):
    rows = [tiles[i:i + per_row] for i in range(0, len(tiles), per_row)]
    t = doc.add_table(rows=len(rows), cols=per_row); t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for ri, row in enumerate(rows):
        for ci in range(per_row):
            c = t.rows[ri].cells[ci]; _shade(c, 'F5F3EF'); _mar(c, 70, 70, 50, 50)
            _borders(c, top=(12, NAVY), bottom=(2, 'D0CCC2'), left=(2, 'FFFFFF'), right=(2, 'FFFFFF'))
            if ci >= len(row): continue
            lab, val, sub, flag = row[ci]
            p = c.paragraphs[0]; p.alignment = WD_ALIGN_PARAGRAPH.CENTER; _sp(p, 0, 0); _font(p.add_run(lab.upper()), SANS, 7, True, MUTE)
            p = _sp(c.add_paragraph(), 2, 1); p.alignment = WD_ALIGN_PARAGRAPH.CENTER; _font(p.add_run(val), MONO, 14, True, RED if flag else NAVY)
            p = _sp(c.add_paragraph(), 0, 0); p.alignment = WD_ALIGN_PARAGRAPH.CENTER; _font(p.add_run(sub), SANS, 7, color=MUTE)
    _widths(t, [W_IN / per_row] * per_row); _gap(3)


def table(hdrs, rows, widths, size=8.5, first_bold=False):
    t = doc.add_table(rows=1, cols=len(hdrs)); t.style = 'Table Grid'; t.alignment = WD_TABLE_ALIGNMENT.CENTER
    trPr = t.rows[0]._tr.get_or_add_trPr(); th = OxmlElement('w:tblHeader'); trPr.append(th)
    for i, h in enumerate(hdrs):
        c = t.rows[0].cells[i]; _shade(c, NAVY); _mar(c); p = c.paragraphs[0]; _sp(p, 0, 0)
        _font(p.add_run(str(h)), SANS, size, True, 'FFFFFF')
    for rw in rows:
        cells = t.add_row().cells
        for i, v in enumerate(rw):
            c = cells[i]; _shade(c, 'F5F3EF'); _mar(c); c.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.TOP
            p = c.paragraphs[0]; _sp(p, 0, 0); _font(p.add_run(str(v)), MONO, size, bool(first_bold and i == 0), BODY)
    _widths(t, widths); _gap(4)
    return t


def recommendation(text):
    p = _sp(doc.add_paragraph(), 6, 0); _font(p.add_run('Recommendation: '), SERIF, 11, True, INK); _font(p.add_run(text), SERIF, 11, False, INK)


def h1(t, newpage=False):
    h = doc.add_heading(t, 1); h.paragraph_format.page_break_before = newpage; return h


def h2(t):
    return doc.add_heading(t, 2)


def para(t, lead=None, after=6):
    p = _sp(doc.add_paragraph(), 0, after)
    if lead: _font(p.add_run(lead + ' '), SERIF, 11, True, INK)
    _font(p.add_run(t), SERIF, 11, False, INK); return p


def bullet(t, lead=None):
    p = _sp(doc.add_paragraph(style='List Bullet'), 0, 3)
    if lead: _font(p.add_run(lead + ' '), SERIF, 11, True, INK)
    _font(p.add_run(t), SERIF, 11, False, INK); return p


def numbered(items):
    for i, (lead, t) in enumerate(items, 1):
        p = _sp(doc.add_paragraph(), 0, 3); p.paragraph_format.left_indent = Inches(0.25); p.paragraph_format.first_line_indent = Inches(-0.25)
        _font(p.add_run('%d. %s ' % (i, lead)), SERIF, 11, True, INK); _font(p.add_run(t), SERIF, 11, False, INK)


def note(t):
    p = _sp(doc.add_paragraph(), 0, 6); _font(p.add_run(t), MONO, 8, color=MUTE); return p


def fig(path, reading, width=6.3):
    doc.add_picture(path, width=Inches(width)); p = doc.paragraphs[-1]; p.alignment = WD_ALIGN_PARAGRAPH.CENTER; p.paragraph_format.keep_with_next = True
    if reading: para(reading, lead='Reading.')


def question(code, text, why):
    p = _sp(doc.add_paragraph(), 0, 1, keep=True); p.paragraph_format.left_indent = Inches(0.25); p.paragraph_format.first_line_indent = Inches(-0.25)
    _font(p.add_run('• %s. ' % code), SERIF, 11, True, INK); _font(p.add_run(text), SERIF, 11, False, INK)
    p = _sp(doc.add_paragraph(), 0, 6); p.paragraph_format.left_indent = Inches(0.25)
    _font(p.add_run('Why it matters: ' + why), MONO, 8.5, color=MUTE)


def save(path):
    doc.save(path); return path
