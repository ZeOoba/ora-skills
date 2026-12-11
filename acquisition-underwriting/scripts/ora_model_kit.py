"""ora_model_kit.py — ORA underwriting workbook layout v2 helpers (piloted on Pursuit P-07 models v16–v18, 2026-12-02/03; acquisition-underwriting v4.67).

What this module does in the repo (v4.72):
  - standard_move_map(): the v2 tab plan as {source sheet: (v2 tab, row offset)};
  - translate_expected() / final_ref(): apply that plan to uw_tieout expected-value keys and to single addresses;
  - formatting helpers for v2 workbooks: pass_fail_cf, landscape, autoheight, add_note, k_format_rows, group_rows.

The automated formula mover (consolidate / preflight) is NOT in the repo. The v4.67 branch version decided whether a
move was exact from an allowlist of formula shapes, and the v4.72 merge gate found a new shape that moved silently
wrong in each of rounds 3 and 4 (a SUM changed value, an implicit intersection became #VALUE!) while preflight
reported nothing. Gabriel 2026-12-05: split it out and redesign it in its own PR, verified by recalculating the
workbook before and after the move and comparing every formula's value, not by an allowlist. Until that lands, a v2
workbook is built in the v2 tabs directly (references/model-layout-v2.md).
"""
import re
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import PatternFill, Font
from openpyxl.utils import column_index_from_string, get_column_letter as CL, range_boundaries
from openpyxl.worksheet.properties import PageSetupProperties
from openpyxl.comments import Comment

CELL = re.compile(r'(\$?)([A-Z]{1,3})(\$?)(\d+)', re.I)
ADDR = re.compile(r'^\$?[A-Z]{1,3}\$?\d+(?::\$?[A-Z]{1,3}\$?\d+)?$', re.I)    # C3 or C3:D9, nothing else
REF = re.compile(r"^(?:('(?:[^']|'')+'|[^!']+)!)?(.+)$")
# conditional-format fills: Excel paints a solid dxf fill from bgColor (fgColor alone renders no fill), so set both
GREEN, RED = '3E7D5A', 'A23B3B'
GREEN_F = PatternFill('solid', fgColor=GREEN, bgColor=GREEN)
RED_F = PatternFill('solid', fgColor=RED, bgColor=RED)
K_FMT = '$#,##0,;($#,##0,);-'


class MoveError(ValueError):
    pass


def q(name):
    return "'" + name.replace("'", "''") + "'"


def standard_move_map(scenario_sheets, base_sheet='PF_Base', block_rows=132, first_block_row=33, extra=None):
    """v2 destinations: Cash Flow Base, Scenarios (summary rows 1-19, EV rows 21-30, one block per scenario),
    Property & Leases, Returns, Debt & Tax, QC & Sources. `extra` adds/overrides {src: (dst, offset)}."""
    m = {base_sheet: ('Cash Flow Base', 0), 'Sensitivity': ('Scenarios', 0), 'EV_Rollover': ('Scenarios', 20),
         'Area_Breakdown': ('Property & Leases', 0), 'Rent Roll': ('Property & Leases', 21), 'OpEx & Carrying Cost': ('Property & Leases', 33),
         'Returns': ('Returns, Debt & Tax', 0), 'After_Tax': ('Returns, Debt & Tax', 64), 'QC_Log': ('QC & Sources', 0)}
    off = first_block_row
    for s in scenario_sheets:
        m[s] = ('Scenarios', off); off += block_rows
    m.update(extra or {})
    return m


def _live(wb_or_names, move):
    """the part of the map that applies: sources present in the workbook, as {lower source: (source, dest, offset)}.
    Sheet names match case-insensitively (Excel's rule) on both sides: a destination resolves to the existing sheet
    of that name in any case, else to the first spelling the map uses."""
    names = wb_or_names.sheetnames if hasattr(wb_or_names, 'sheetnames') else list(wb_or_names)
    lower = {n.lower(): n for n in names}
    canon, out = {}, {}
    for k, (d, o) in move.items():
        if k.lower() not in lower:
            continue
        d = canon.setdefault(d.lower(), lower.get(d.lower(), d))
        out[k.lower()] = (lower[k.lower()], d, o)
    return out


def _shift(body, o):
    return CELL.sub(lambda mm: f"{mm.group(1)}{mm.group(2).upper()}{mm.group(3)}{int(mm.group(4)) + o}", body)


def _split(ref, home):
    """(qualified?, target sheet, body) for a range operand."""
    m = REF.match(ref)
    sh, body = m.group(1), m.group(2)
    return bool(sh), (sh.strip("'").replace("''", "'") if sh else home), body


def xref(ref, home, live):
    """re-point one range operand. `live` from _live(). None = not a reference to a moved sheet (leave as is).
    Raises MoveError for a 3-D reference or a non-address on a moved sheet."""
    if ref.startswith('['):                                     # external workbook
        return None
    qual, tgt, body = _split(ref, home)
    if qual and ':' in tgt:
        raise MoveError(f'{ref!r} on {home!r}: a 3-D reference cannot be moved exactly; replace it first')
    hit = live.get(tgt.lower())
    if hit is None:
        return None
    if not ADDR.match(body):
        if not qual:                                            # a defined name: not an address, left as is
            return None
        raise MoveError(f'{ref!r} on {home!r}: not a plain cell or bounded range on moved sheet {tgt!r}')
    return q(hit[1]) + '!' + _shift(body, hit[2])


def final_ref(src_sheet, cell, move):
    return xref(f"{q(src_sheet)}!{cell}", src_sheet, _live([src_sheet], move)) or f"{q(src_sheet)}!{cell}"


def translate_expected(expected, move, sheetnames=None):
    """apply the move map to an uw_tieout expected-values dict ({cells, rows, ratios, tolerances}); other keys kept.
    Pass the PRE-move sheet names so a source the workbook lacks is skipped, and a destination resolves to the
    existing spelling. Raises MoveError when two different cells land on one address (a source tab longer than the
    rows the map leaves it): one check would silently replace the other."""
    live = _live(sheetnames if sheetnames is not None else list(move), move)

    def tr(key):
        sh, body = key.split('!', 1)
        hit = live.get(sh.strip("'").replace("''", "'").lower())
        if hit is None: return key
        if not ADDR.match(body):
            raise MoveError(f'expected key {key!r} is not a cell or bounded range')
        return hit[1] + '!' + _shift(body, hit[2])

    def cells_of(key):
        sh, body = key.split('!', 1)
        if not ADDR.match(body): return []
        c1, r1, c2, r2 = range_boundaries(body.upper())
        return [(sh.strip("'").replace("''", "'").lower(), c, r) for r in range(r1, r2 + 1) for c in range(c1, c2 + 1)]
    came_from = {}
    for key in [k for part in ('cells', 'rows', 'ratios') for k in expected.get(part, ())]:
        for src, dst in zip(cells_of(key), cells_of(tr(key))):
            if came_from.setdefault(dst, (src, key))[0] != src:
                raise MoveError(f'{came_from[dst][1]!r} and {key!r} both land on {tr(key).split("!")[0]}!{CL(dst[1])}{dst[2]}: the first '
                                'tab is longer than its space. Place the second lower with extra={sheet: (tab, offset)}')
    out = {k: v for k, v in expected.items() if k not in ('tolerances', 'cells', 'rows', 'ratios')}
    out.update(tolerances=expected.get('tolerances', {}), cells={tr(k): v for k, v in expected.get('cells', {}).items()},
               rows={tr(k): v for k, v in expected.get('rows', {}).items()}, ratios=[tr(k) for k in expected.get('ratios', [])])
    return out


# ---------------------------------------------------------------- formatting
def cf_anchor(rng):
    """the cell Excel evaluates a conditional-format formula from: the top-left corner of the box around every area
    of the range ("B7:B8 D5:D6" is evaluated from B5, which is in neither area)."""
    areas = [range_boundaries(a) for a in str(rng).split()]
    return f'{CL(min(a[0] for a in areas))}{min(a[1] for a in areas)}'


def status_formulas(anchor):
    """(red, green) rule formulas for a status range evaluated from `anchor`. Green: the text starts with PASS or
    SOLVED. Red: anything else that contains FLAG (FLOOR-FLAGGED too), FAIL or CHECK. Upper case only, so a
    "Pass-through" label or "checks tie" in a sentence is not a status, and "PASS (0 FAIL)" stays green.
    xlsx_format_lint accepts exactly these two formulas."""
    green = 'OR(' + ','.join(f'EXACT(LEFT(TRIM({anchor}),{len(s)}),"{s}")' for s in ('PASS', 'SOLVED')) + ')'
    red = f'AND(NOT({green}),OR(' + ','.join(f'ISNUMBER(FIND("{s}",{anchor}))' for s in ('FLAG', 'FAIL', 'CHECK')) + '))'
    return red, green


def pass_fail_cf(ws, rng):
    """colour a status range: green PASS / SOLVED, red FLAG / FAIL / CHECK / FLOOR-FLAGGED (status_formulas). rng may
    hold several areas separated by spaces. Keep other conditional formats off status cells: the lint refuses them.
    The rules change colours only: a size or bold in a rule would make the text larger than autoheight measured."""
    white = Font(color='FFFFFF')
    red, green = status_formulas(cf_anchor(rng))
    ws.conditional_formatting.add(rng, FormulaRule(formula=[red], fill=RED_F, font=white))
    ws.conditional_formatting.add(rng, FormulaRule(formula=[green], fill=GREEN_F, font=white))


def column_widths(ws):
    """width(column index) as Excel shows it. Excel saves equal neighbouring columns as one <col min max> record,
    which openpyxl keeps under the first letter only, and reading column_dimensions[letter] of a column without a
    record creates one; so every record is spread over its columns here. A hidden column is 0 wide."""
    default, w = ws.sheet_format.defaultColWidth or 9.14, {}             # a saved width includes the cell margin: 8.43 + 5/7
    recs = []
    for k, d in ws.column_dimensions.items():
        first = d.min or column_index_from_string(k)
        recs.append((first, max(first, d.max or first), 0 if d.hidden else (d.width or default)))
    for first, last, wd in sorted(recs, key=lambda x: x[0] - x[1]):          # widest span first: a single column wins
        for i in range(first, last + 1): w[i] = wd
    return lambda c: w.get(c, default)


# Text measurement (v4.72). Advance widths of DM Sans in 1/1000 of the type size, regular (False) and bold (True), read
# from the font files; IBM Plex Mono is 600 for every character and Calibri (openpyxl's default) runs at about 0.88 of
# DM Sans. Any other font is measured as DM Sans, and a character not listed counts a full 1000. This is an ESTIMATE of
# what Excel does. Compared with Excel 365's own AutoFit (2026-12-06, one screen at 200% scaling) in both brand fonts,
# regular and bold: autoheight left none of 3,400 wrapped rows (8 to 12 pt) a line short; the lint reported 33 of those
# rows although they fit and missed 11 of 1,654 made a line short; it reported none of 840 label columns (8 to 20 pt)
# that Excel had fitted and missed 3 of them made one unit narrower. The wrapped-row rates depend on the text: on two
# other samples the lint reported 4 to 5% of the rows that fit and missed 2 to 3% of those made a line short.
_GLYPHS = [chr(i) for i in range(32, 127)] + list('–—‘’“”·•…≥≤×±§°²½')
_EM = {bold: dict(zip(_GLYPHS, (int(n) / 1000 for n in widths.split()))) for bold, widths in {
    False: ('265 248 284 814 578 773 732 157 372 372 478 583 178 513 195 391 693 302 572 588 605 612 630 533 610 630 199 '
             '223 499 525 499 516 1013 664 602 720 696 564 534 757 679 232 499 582 525 847 689 784 579 789 593 578 560 656 '
             '668 967 602 579 535 307 391 307 620 642 254 541 628 570 628 569 333 552 572 239 242 504 222 895 572 592 628 '
             '628 363 500 387 572 521 754 498 556 452 425 232 425 508 641 846 212 213 370 370 195 358 563 482 481 495 603 '
             '584 343 330 674 '),
    True:  ('238 296 348 860 597 872 772 189 399 399 506 597 231 527 240 421 710 345 571 596 641 620 634 534 629 634 242 '
             '266 521 542 521 527 1047 701 631 737 711 578 551 773 706 264 532 640 551 883 721 791 607 788 623 597 591 681 '
             '699 1010 659 625 566 360 421 360 665 681 258 577 652 600 652 598 359 569 608 267 268 568 259 937 608 606 652 '
             '652 396 525 421 608 553 802 561 597 479 462 264 462 573 648 868 264 264 456 456 240 380 665 500 500 514 617 '
             '609 360 357 748 ')}.items()}
SAFE = 1.06                                                           # widen the text to be sure it fits (autoheight)
# Excel draws each type size at its own share of those widths and with its own line height (a multiple of the type
# size), both measured with AutoFit. Any other font or size counts as OTHER.
_SIZES, OTHER = (7, 8, 9, 10, 11, 12, 13, 14, 16, 18, 20, 22, 24), (.95, 1.35)
_DRAWN = {name: dict(zip(_SIZES, zip(shares, lines))) for name, shares, lines in (
    ('DM Sans', (.968, .938, .947, .952, .938, .943, .955, .942, .954, .947, .944, .954, .949),
     (1.394, 1.36, 1.334, 1.35, 1.331, 1.345, 1.357, 1.313, 1.337, 1.334, 1.313, 1.331, 1.329)),
    ('IBM Plex Mono', (.931, .963, .922, .949, .917, .939, .958, .932, .964, .955, .949, .943, .939),
     (1.34, 1.407, 1.418, 1.388, 1.364, 1.375, 1.385, 1.34, 1.36, 1.334, 1.332, 1.331, 1.36)))}
COL_PX, MARGIN_PX, INDENT_PX = 7, 3, 10                               # per width unit, cell, indent step
_BREAK = re.compile(r'[^\s\-–—]*[\-–—]+\s*|[^\s\-–—]+\s*|\s+')       # Excel wraps at spaces and after hyphens and dashes


def type_size(c):
    return (c.font.sz or 11) if c.font else 11                # Excel shows a font without a size at 11


def text_px(text, c):
    """pixels `text` takes on one line in the font of cell c, line breaks not counted."""
    name, em = c.font.name if c.font else None, _EM[bool(c.font and c.font.b)]
    ems = sum(.6 if name == 'IBM Plex Mono' else em.get(ch, 1.0) for ch in text if ch not in '\r\n')
    return ems * (.88 if name == 'Calibri' else 1) * type_size(c) * 96 / 72


def drawn(c):
    """the share of text_px that Excel typically draws in the font and size of cell c (what the lint measures with)."""
    return _DRAWN.get(c.font.name if c.font else None, {}).get(type_size(c), OTHER)[0]


def line_pt(c):
    """points one line takes in the font and size of cell c."""
    return type_size(c) * _DRAWN.get(c.font.name if c.font else None, {}).get(type_size(c), OTHER)[1]


def label_px(text, c):
    """pixels an unwrapped label needs in cell c: what Excel draws, the indent and a margin that grows with the type."""
    return text_px(text, c) * drawn(c) + indent_px(c) + max(0, .3 * type_size(c) - 1.2)


def indent_px(c):
    return INDENT_PX * ((c.alignment.indent or 0) if c.alignment else 0)


def wrapped_lines(text, w, c, scale):
    """lines `text` wraps to in cell c when its column (or merge) is w wide."""
    room, n = max(1.0, w * COL_PX - MARGIN_PX - indent_px(c)), 0
    for part in text.split('\n'):
        used, n = 0, n + 1
        for word in _BREAK.findall(part):
            bare, full = text_px(word.rstrip(), c) * scale, text_px(word, c) * scale
            if used and used + bare > room: used, n = 0, n + 1
            while bare > room: bare, full, n = bare - room, full - room, n + 1          # a word longer than the cell
            used += full
    return n


def needed_height(text, w, c, scale=SAFE):
    """points the wrapped text of cell c needs in a column (or merge) w wide."""
    return wrapped_lines(text, w, c, scale) * line_pt(c)


def landscape(ws, header='Oxford Realty Advisors'):
    ws.page_setup.orientation = 'landscape'; ws.page_setup.paperSize = ws.PAPERSIZE_LETTER
    ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True); ws.page_setup.fitToWidth = 1; ws.page_setup.fitToHeight = 0
    ws.oddHeader.left.text = header; ws.oddHeader.left.size = 8
    ws.oddFooter.right.text = '&A · page &P of &N'; ws.oddFooter.right.size = 8


LITERAL = re.compile(r'"((?:[^"]|"")*)"|\bCHAR\(10\)', re.I)


def _shown(v):
    """the text a cell shows, or for a formula its text literals joined (its value is not known before recalc)."""
    if not v.startswith('='):
        return v
    return ''.join('\n' if m.group(1) is None else m.group(1).replace('""', '"') for m in LITERAL.finditer(v))


def autoheight(ws, first=2, cap=409):
    """set row heights for wrapped text cells (Excel fits only plain text rows when it opens the file, not merged
    cells or formulas), from the estimate
    above, so a row can be a line taller than it needs. Call it after fonts and widths are set. Excel allows no row
    over 409 points (cap): a longer note needs a wider column or a merge over several rows. A row it sets is also tall
    enough for the largest type in it. A formula is sized
    from its own text literals; one that pulls long text from another cell needs its row height set by hand."""
    width = column_widths(ws)
    merged = {(m.min_row, m.min_col): sum(width(i) for i in range(m.min_col, m.max_col + 1)) for m in ws.merged_cells.ranges}
    for row in ws.iter_rows(min_row=first):
        need = tall = 0
        for c in row:
            if c.value is not None and width(c.column): tall = max(tall, line_pt(c))    # a large figure beside the note
            if isinstance(c.value, str) and c.alignment is not None and c.alignment.wrap_text:
                w, text = merged.get((c.row, c.column), width(c.column)), _shown(c.value)
                if w and text:                                  # w 0 = hidden
                    need = max(need, needed_height(text, w, c) + 3)
        if need > 16 and not ws.row_dimensions[row[0].row].hidden:
            ws.row_dimensions[row[0].row].height = min(max(need, tall), cap)


def add_note(ws, ref, text, w=320, h=120):
    c = Comment(text, 'ORA underwriting'); c.width, c.height = w, h; ws[ref].comment = c


def k_format_rows(ws, rows, c1=4, c2=14):
    for r in rows:
        for c in range(c1, c2 + 1): ws.cell(r, c).number_format = K_FMT


def group_rows(ws, r1, r2, level=1, hidden=True):
    for r in range(r1, r2 + 1):
        ws.row_dimensions[r].outlineLevel = max(ws.row_dimensions[r].outlineLevel or 0, level); ws.row_dimensions[r].hidden = hidden
    ws.sheet_properties.outlinePr.summaryBelow = False
