"""ora_memo_kit.py — ORA IC memo building blocks (v2 format, piloted on Pursuit P-07 memo v12, 2026-12-02; acquisition-underwriting v4.67).
Superseded on 12/07/2026 by format v3 (scripts/ora_memo_v3.py, references/ic-memo-format-v3.md): use it only to
rebuild a memo already released in format v2.

Usage:
    import ora_memo_kit as K
    K.start(header='OXFORD REALTY ADVISORS · <address> · IC Memo v## · Internal — not for counterparty distribution')
    K.title_block(kicker, title, subtitle, meta)
    K.verdict_banner(headline, sentence)
    K.kpi_tiles([(LABEL, value_text, sub_text, is_flag), ...])          # 5 tiles fit 6.7"
    K.two_col(('WHY BUY', [...]), ('WHAT COULD GO WRONG', [...]))
    K.callout('DECISIONS NEEDED', [(lead, text), ...], numbered='box')
    K.h1('Deal at a glance', newpage=True); K.bottom_line('...')
    K.table(hdrs, rows, widths, badge_cols=(i,))                        # PASS/FLAG/RED/AMBER/GREEN/HIGH/MED/LOW badges
    K.fig(png, caption); K.para(text, lead); K.bullet(text, lead); K.note(text)
    K.glossary(rows)                                                     # [(term, meaning)]
    K.save(path)                                                         # Word .docx only
Provenance tags in any text ([EST] or [est], [FORECAST], [DATA-GAP], [UNVERIFIED], [SPECULATIVE]) render as gold superscripts
(E/F/G/U/S); the footer carries the legend. Run docx_page_check.py on the saved file before delivery.
"""
import re
from docx import Document
from docx.shared import Pt, RGBColor, Inches
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

def start(header):
    global doc, sec
    doc = Document()
    sec = doc.sections[0]; sec.page_width, sec.page_height = Inches(8.5), Inches(11)
    for m in ('left_margin', 'right_margin'): setattr(sec, m, Inches(0.9))
    sec.top_margin = Inches(0.75); sec.bottom_margin = Inches(0.7); sec.header_distance = Inches(0.35); sec.footer_distance = Inches(0.3)
    st = doc.styles['Normal']; st.font.name = 'EB Garamond'; st.font.size = Pt(11); st.font.color.rgb = INK
    st.element.rPr.rFonts.set(qn('w:eastAsia'), 'EB Garamond')
    for lvl, sz in ((1, 15), (2, 11.5), (3, 10.5)):
        h = doc.styles[f'Heading {lvl}']; h.font.name = 'DM Sans'; h.font.size = Pt(sz); h.font.bold = True; h.font.color.rgb = NAVY_R
        for a in ('asciiTheme', 'hAnsiTheme', 'eastAsiaTheme', 'cstheme'):          # a theme font wins over the named one in Word
            h.element.rPr.rFonts.attrib.pop(qn('w:' + a), None)
        h.paragraph_format.space_before = Pt(14 if lvl == 1 else 8); h.paragraph_format.space_after = Pt(4); h.paragraph_format.keep_with_next = True

    hp = sec.header.paragraphs[0]; hp.text = ''
    r = hp.add_run(header)
    r.font.name = 'DM Sans'; r.font.size = Pt(7.5); r.font.color.rgb = MUTE
    fp = sec.footer.paragraphs[0]; fp.text = ''
    r = fp.add_run('Markers: ᴱ ORA estimate  ·  ᶠ forecast  ·  ᴳ data gap  ·  ᵁ unverified  ·  ˢ speculative  ·  unmarked = signed document, public record or model output        Page ')
    r.font.name = 'DM Sans'; r.font.size = Pt(7); r.font.color.rgb = MUTE
    r = fp.add_run(); r.font.name = 'DM Sans'; r.font.size = Pt(7); fld(r, 'PAGE')
    r = fp.add_run(' of '); r.font.name = 'DM Sans'; r.font.size = Pt(7); r.font.color.rgb = MUTE
    r = fp.add_run(); r.font.name = 'DM Sans'; r.font.size = Pt(7); fld(r, 'NUMPAGES')



NAVY_R, GOLD_R, INK, MUTE = RGBColor(0x1B, 0x2A, 0x4A), RGBColor(0xC9, 0xA9, 0x6E), RGBColor(0x1A, 0x1A, 0x1A), RGBColor(0x55, 0x55, 0x55)
def fld(run, code):
    for t, v in (('begin', None), ('instr', code), ('separate', None), ('end', None)):
        if t == 'instr':
            e = OxmlElement('w:instrText'); e.set(qn('xml:space'), 'preserve'); e.text = v
        else:
            e = OxmlElement('w:fldChar'); e.set(qn('w:fldCharType'), t)
        run._r.append(e)
        if t == 'separate':
            tt = OxmlElement('w:t'); tt.text = '1'; run._r.append(tt)

TAG = re.compile(r'\[(EST|est|FORECAST|DATA-GAP|UNVERIFIED|SPECULATIVE)(?![\w-])[^\]]*\]')     # [EST], [est] and [EST: why], not [ESTOPPEL]
SUP = {'EST': 'E', 'FORECAST': 'F', 'DATA-GAP': 'G', 'UNVERIFIED': 'U', 'SPECULATIVE': 'S'}

def runs(p, text, font=None, size=None, bold=False, color=None, italic=False):
    pos = 0
    for m in list(TAG.finditer(text)) + [None]:
        seg = text[pos:m.start()] if m else text[pos:]
        seg = seg.rstrip(' ') if m else seg
        if seg:
            r = p.add_run(seg); r.bold = bold; r.italic = italic
            if font: r.font.name = font
            if size: r.font.size = Pt(size)
            if color: r.font.color.rgb = color
        if m:
            r = p.add_run(SUP[m.group(1).upper()]); r.font.superscript = True; r.bold = True; r.font.color.rgb = GOLD_R
            if size: r.font.size = Pt(size)
            pos = m.end()
    return p

def para(t, lead=None, size=None, after=5, color=None, italic=False, align=None):
    p = doc.add_paragraph(); p.paragraph_format.space_after = Pt(after)
    if align: p.alignment = align
    if lead:
        runs(p, lead + '  ', font='DM Sans', size=9.5, bold=True, color=NAVY_R)
    runs(p, t, size=size, color=color, italic=italic); return p

def note(t):
    return para(t, size=8.5, color=MUTE, after=4)

def bullet(t, lead=None, style='List Bullet'):
    p = doc.add_paragraph(style=style); p.paragraph_format.space_after = Pt(2)
    if lead:
        runs(p, lead + ' ', bold=True)
    runs(p, t); return p

def shade(cell, hexc):
    tcPr = cell._tc.get_or_add_tcPr(); s = OxmlElement('w:shd'); s.set(qn('w:val'), 'clear'); s.set(qn('w:color'), 'auto'); s.set(qn('w:fill'), hexc); tcPr.append(s)

def borders(cell, **kw):
    tcPr = cell._tc.get_or_add_tcPr(); b = OxmlElement('w:tcBorders')
    for side in ('top', 'left', 'bottom', 'right'):
        e = OxmlElement(f'w:{side}')
        if side in kw:
            sz, col = kw[side]; e.set(qn('w:val'), 'single'); e.set(qn('w:sz'), str(sz)); e.set(qn('w:color'), col)
        else:
            e.set(qn('w:val'), 'nil')
        b.append(e)
    tcPr.append(b)

def cell_pad(cell, l=90, r=90, t=50, b=50):
    tcPr = cell._tc.get_or_add_tcPr(); mar = OxmlElement('w:tcMar')
    for k, v in (('left', l), ('right', r), ('top', t), ('bottom', b)):
        e = OxmlElement(f'w:{k}'); e.set(qn('w:w'), str(v)); e.set(qn('w:type'), 'dxa'); mar.append(e)
    tcPr.append(mar)

def set_widths(t, widths):
    t.autofit = False
    for i, wd in enumerate(widths): t.columns[i].width = Inches(wd)
    for rw in t.rows:
        for i, wd in enumerate(widths): rw.cells[i].width = Inches(wd)

NUMRE = re.compile(r'^[\s$\-–+()]*[\d.,]+\s*(%|x|bp|K|M|/SF)?[\s)]*$')
BADGE = {'PASS': ('3E7D5A', 'FFFFFF'), 'FLAG': ('A23B3B', 'FFFFFF'), 'WATCH': ('C9A96E', '1B2A4A'), 'OPEN': ('C9A96E', '1B2A4A'),
         'DONE': ('3E7D5A', 'FFFFFF'), 'HIGH': ('A23B3B', 'FFFFFF'), 'MED': ('E3C27A', '1B2A4A'), 'LOW': ('CFE3D6', '1B2A4A'),
         'RED': ('A23B3B', 'FFFFFF'), 'AMBER': ('E3C27A', '1B2A4A'), 'GREEN': ('3E7D5A', 'FFFFFF')}

def table(hdrs, rows, widths, badge_cols=(), bold_first=False, size=9):
    t = doc.add_table(rows=1, cols=len(hdrs)); t.style = 'Table Grid'; t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, h in enumerate(hdrs):
        c = t.rows[0].cells[i]; c.text = ''; shade(c, '1B2A4A')
        runs(c.paragraphs[0], str(h), font='DM Sans', size=8.5, bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))
    for j, rw in enumerate(rows):
        cells = t.add_row().cells
        for i, v in enumerate(rw):
            c = cells[i]; c.text = ''; p = c.paragraphs[0]; v = str(v)
            c.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            word = v.split(' ')[0].rstrip(':').upper()                       # "FLAG: 9.0%" is a FLAG
            if i in badge_cols and word in BADGE:
                fill, fg = BADGE[word]; shade(c, fill); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                runs(p, v, font='DM Sans', size=8, bold=True, color=RGBColor.from_string(fg)); continue
            num = bool(NUMRE.match(v))
            runs(p, v, font='IBM Plex Mono' if num else 'DM Sans', size=size - (0.5 if num else 0), bold=(bold_first and i == 0))
            if num: p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            if j % 2 == 1: shade(c, 'F5F3EF')
    set_widths(t, widths)
    sp = doc.add_paragraph(); sp.paragraph_format.space_after = Pt(2); sp.paragraph_format.space_before = Pt(0)
    return t

def callout(title, lines, fill='F5F3EF', edge='C9A96E', numbered=False, width=6.7):
    t = doc.add_table(rows=1, cols=1); c = t.rows[0].cells[0]; shade(c, fill); borders(c, left=(36, edge)); cell_pad(c, 160, 120, 90, 90)
    runs(c.paragraphs[0], title, font='DM Sans', size=9.5, bold=True, color=NAVY_R)
    for i, ln in enumerate(lines):
        p = c.add_paragraph(); p.paragraph_format.space_after = Pt(2); p.paragraph_format.left_indent = Inches(0.15)
        if isinstance(ln, tuple):
            runs(p, ('☐ ' if numbered == 'box' else (f'{i+1}. ' if numbered else '• ')) + ln[0] + ' ', size=10, bold=True)
            runs(p, ln[1], size=10)
        else:
            r = p.add_run('☐ ' if numbered == 'box' else (f'{i+1}. ' if numbered else '• ')); r.font.size = Pt(10); runs(p, ln, size=10)
    set_widths(t, [width])
    sp = doc.add_paragraph(); sp.paragraph_format.space_after = Pt(2)

def bottom_line(t):
    tb = doc.add_table(rows=1, cols=1); c = tb.rows[0].cells[0]; borders(c, left=(36, 'C9A96E')); cell_pad(c, 140, 80, 40, 40)
    p = c.paragraphs[0]; r = p.add_run('Bottom line  '); r.bold = True; r.font.name = 'DM Sans'; r.font.size = Pt(9.5); r.font.color.rgb = GOLD_R
    runs(p, t, size=11, bold=False); set_widths(tb, [6.7])
    sp = doc.add_paragraph(); sp.paragraph_format.space_after = Pt(1)

def fig(path, cap, width=6.7):
    doc.add_picture(path, width=Inches(width)); doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.paragraphs[-1].paragraph_format.keep_with_next = True
    note(cap)

def page_break():
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)

def h1(t, newpage=False):
    h = runs(doc.add_heading('', 1), t, bold=True); h.paragraph_format.page_break_before = newpage; return h



def title_block(kicker, title, subtitle, meta):
    p = runs(doc.add_paragraph(), kicker, font='DM Sans', size=9, bold=True, color=GOLD_R)
    p.paragraph_format.space_after = Pt(0)
    p = runs(doc.add_paragraph(), title, font='DM Sans', size=20, bold=True, color=NAVY_R)
    p.paragraph_format.space_after = Pt(0)
    p = doc.add_paragraph(); runs(p, subtitle, size=10.5, color=MUTE)
    p = doc.add_paragraph(); runs(p, meta, font='DM Sans', size=8, color=MUTE); p.paragraph_format.space_after = Pt(6)

def verdict_banner(headline, sentence):
    t = doc.add_table(rows=1, cols=1); c = t.rows[0].cells[0]; shade(c, '1B2A4A'); cell_pad(c, 180, 180, 110, 110)
    runs(c.paragraphs[0], headline, font='DM Sans', size=11.5, bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))
    p = c.add_paragraph(); runs(p, sentence, size=10.5, color=RGBColor(0xF5, 0xF3, 0xEF))
    set_widths(t, [6.7]); doc.add_paragraph().paragraph_format.space_after = Pt(0)

def kpi_tiles(tiles):
    """tiles = [(LABEL, value_text, sub_text, is_flag)]; 4-6 tiles across 6.7 in."""
    n = len(tiles); t = doc.add_table(rows=1, cols=n)
    for i, (lab, val, sub, flag) in enumerate(tiles):
        c = t.rows[0].cells[i]; shade(c, 'F5F3EF'); borders(c, top=(24, 'C9A96E')); cell_pad(c, 80, 60, 70, 70)
        runs(c.paragraphs[0], lab, font='DM Sans', size=6.5, bold=True, color=MUTE)
        p = runs(c.add_paragraph(), val, font='DM Sans', size=17 if n <= 5 else 14, bold=True, color=NAVY_R)
        p.paragraph_format.space_after = Pt(0)
        runs(c.add_paragraph(), sub, font='DM Sans', size=7, color=RGBColor(0xA2, 0x3B, 0x3B) if flag else MUTE)
    set_widths(t, [6.7 / n] * n); doc.add_paragraph().paragraph_format.space_after = Pt(0)

def two_col(left, right):
    """left/right = (TITLE, [bullets]); green top rule left, red right."""
    t = doc.add_table(rows=1, cols=2)
    for i, ((ttl, items), col) in enumerate(((left, '3E7D5A'), (right, 'A23B3B'))):
        c = t.rows[0].cells[i]; borders(c, top=(24, col)); cell_pad(c, 100, 100, 60, 40)
        runs(c.paragraphs[0], ttl, font='DM Sans', size=9, bold=True, color=RGBColor.from_string(col))
        for it in items:
            p = c.add_paragraph(); p.paragraph_format.space_after = Pt(3); p.paragraph_format.left_indent = Inches(0.12); p.paragraph_format.first_line_indent = Inches(-0.12)
            runs(p, '• ' + it, size=10)
    set_widths(t, [3.35, 3.35]); doc.add_paragraph().paragraph_format.space_after = Pt(0)

def glossary(rows):
    table(['Term', 'Meaning'], rows, [1.8, 4.9], bold_first=True, size=8.5)

def drop_last_spacer():
    """call after a table that ends a page section, to avoid an orphan empty paragraph."""
    p = doc.paragraphs[-1]._p; p.getparent().remove(p)

def save(path):
    doc.save(path); return path
