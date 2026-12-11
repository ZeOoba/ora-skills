#!/usr/bin/env python3
"""xlsx_format_lint.py — formatting gate for ORA underwriting workbooks (model layout v2, piloted on Pursuit P-07 v17; acquisition-underwriting v4.67).

Run AFTER recalc (cached values must exist). Checks every visible cell and reports:
  FAIL  not-recalculated    more than 2% of formulas carry no cached value (a formula that shows blank text has one)
  FAIL  formula-error       an Excel error literal in a cached value (hidden rows and columns included)
  FAIL  text-cut            unwrapped text longer than the room Excel gives it: its own column (or merge) plus the empty,
                            unmerged cells it spills into (to the right; to the left when right-aligned; both when centred)
  FAIL  wrap-clipped        wrapped text at least half a line taller than its row (or the rows of its merge). Plain text
                            in a row without a saved height is not checked: Excel fits that row when it opens the file
                            text-cut and wrap-clipped estimate Excel's text width from the letter widths of the brand
                            fonts (ora_model_kit, text measurement): a borderline cell can be judged wrong either way,
                            so a PASS does not replace looking at the tabs
  FAIL  status-uncolored    a PASS / SOLVED / FLAG / FAIL / CHECK / FLOOR-FLAGGED cell that does not carry exactly the
                            two rules ora_model_kit.pass_fail_cf writes (same formulas read from the range's own anchor
                            cell, same red and green fills). Any other rule on the cell, a static fill or one of the two
                            alone fails: whether some other rule really paints in Excel is not guessed
  FAIL  layout              a required v2 tab is missing, or the Dashboard has no chart or no notes
  WARN  number-general      a number shown in General format
  WARN  off-brand-font      a font other than DM Sans / IBM Plex Mono
  WARN  input-not-blue      a typed number on Inputs not in blue
  WARN  no-freeze           a data tab with no frozen panes
Usage: python xlsx_format_lint.py model.xlsx [--layout v2] [--no-freeze-ok "Scenarios,QC & Sources"] [--out lint.md]
Exit 0 = PASS (warnings allowed); 1 = FAIL; 2 = input error.
"""
import argparse, posixpath, re, sys, zipfile
import xml.etree.ElementTree as ET
import openpyxl
from openpyxl.utils import get_column_letter as CL, range_boundaries
from ora_model_kit import GREEN, RED, cf_anchor, COL_PX, column_widths, drawn, label_px, line_pt, needed_height, status_formulas

V2_TABS = ['Dashboard', 'Assumptions', 'Inputs', 'Property & Leases', 'Cash Flow Base', 'Scenario Viewer', 'Scenarios', 'Returns, Debt & Tax', 'QC & Sources']
BRAND = {'DM Sans', 'IBM Plex Mono'}
ERR = re.compile(r'^#(?:[A-Z0-9/]+[!?]|N/A)$')
STATUS = re.compile(r'^(PASS|SOLVED|FLAG|FAIL|CHECK|FLOOR-FLAGGED)\b')   # upper case: "Pass-through" is a label, not a status


def merged_width(width, cell, mranges):
    for m in mranges:
        if m.min_row == cell.row and m.min_col == cell.column:
            return sum(width(i) for i in range(m.min_col, m.max_col + 1)), True
        if cell.coordinate in m:
            return None, True
    return width(cell.column), False


def spill_room(ws, width, cell, mranges, need):
    """the width an unwrapped, unmerged text shows in (verified in Excel 365, 2026-12-06): its column plus the empty cells
    beside it. Spill stops at any filled cell (a formula showing blank is filled), at a merged area, even an empty one,
    and at the sheet edge; hidden columns do not stop it."""
    own, h = width(cell.column), cell.alignment.horizontal if cell.alignment else None

    def side(step, want):
        got, c = 0, cell.column + step
        while got < want and 1 <= c <= 16384:
            if not width(c): c += step; continue                      # a hidden column is passed over, filled or not
            nxt = ws._cells.get((cell.row, c))                        # ws.cell() would create the cell
            if nxt is not None and nxt.value is not None: break
            if any(m.min_row <= cell.row <= m.max_row and m.min_col <= c <= m.max_col for m in mranges): break
            got += width(c); c += step
        return got
    if h == 'fill': return own                                        # repeats inside its own cell
    if h in ('center', 'centerContinuous'):
        half = (need - own) / 2
        return own + 2 * min(side(-1, half), side(1, half))
    return own + side(-1 if h == 'right' else 1, need - own)


def text_results(path):
    """{sheet name: cells whose formula was calculated to a text}, blank text included. Excel saves those as t="str";
    openpyxl reads a blank one as None, the same as a formula that was never calculated (which has no t)."""
    out = {}
    with zipfile.ZipFile(path) as z:
        target = {r.get('Id'): r.get('Target') for r in ET.fromstring(z.read('xl/_rels/workbook.xml.rels'))}
        for s in ET.fromstring(z.read('xl/workbook.xml')).findall('.//{*}sheet'):
            rid = next(v for k, v in s.attrib.items() if k.endswith('}id'))
            part = posixpath.normpath(posixpath.join('/xl', target[rid])).lstrip('/')
            out[s.get('name')] = {c.get('r') for c in ET.fromstring(z.read(part)).findall('.//{*}c') if c.get('t') == 'str'}
    return out


def _paints(rule, rgb):
    """the rule's fill shows as rgb in Excel, which takes the colour of a solid conditional-format fill from bgColor;
    a fill with only fgColor set renders nothing (verified in Excel 365, 2026-12-06)."""
    fill = rule.dxf.fill if rule.dxf is not None else None
    c = fill.bgColor if fill is not None and fill.patternType in (None, 'solid') else None
    return c is not None and c.type == 'rgb' and str(c.rgb)[-6:].upper() == rgb


def rule_kind(rule, anchor):
    """'red' or 'green' for the two rules pass_fail_cf writes for a range evaluated from `anchor`; else 'other'."""
    if rule.type == 'expression' and len(rule.formula) == 1:
        red, green = status_formulas(anchor)
        if rule.formula[0] == red and _paints(rule, RED): return 'red'
        if rule.formula[0] == green and _paints(rule, GREEN): return 'green'
    return 'other'


def cf_rules(ws):
    """[(box, rule kind)] for every conditional-format rule and every area of its range."""
    return [(range_boundaries(sq), rule_kind(rule, cf_anchor(cf.sqref)))
            for cf in ws.conditional_formatting for rule in cf.rules for sq in str(cf.sqref).split()]


def status_problem(rules, row, col):
    """why the status cell is not reliably coloured, or None."""
    kinds = {k for (c1, r1, c2, r2), k in rules if c1 <= col <= c2 and r1 <= row <= r2}
    if not {'red', 'green'} <= kinds: return 'no pass_fail_cf rules'
    return 'another conditional format also covers it' if 'other' in kinds else None


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('xlsx'); ap.add_argument('--layout', default='v2')
    ap.add_argument('--no-freeze-ok', default='Dashboard,Assumptions,Scenarios,QC & Sources,Property & Leases'); ap.add_argument('--out')
    a = ap.parse_args()
    if hasattr(sys.stdout, 'reconfigure'): sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    try:
        wf = openpyxl.load_workbook(a.xlsx); wv = openpyxl.load_workbook(a.xlsx, data_only=True)
        texts = text_results(a.xlsx)
    except Exception as e:
        print(f'xlsx_format_lint: cannot open {a.xlsx}: {e}'); sys.exit(2)
    fails, warns = [], []
    F = lambda kind, where, msg='': fails.append(f'FAIL {kind:18} {where} {msg}'.rstrip())
    W = lambda kind, where, msg='': warns.append(f'WARN {kind:18} {where} {msg}'.rstrip())
    if a.layout == 'v2':
        for t in V2_TABS:
            if t not in wf.sheetnames: F('layout', t, 'required tab missing')
        if 'Dashboard' in wf.sheetnames:
            d = wf['Dashboard']
            if not d._charts: F('layout', 'Dashboard', 'no chart')
            if not any(c.comment for r in d.iter_rows() for c in r): F('layout', 'Dashboard', 'no notes on key figures')
    nform = ncached = 0
    for ws in wf.worksheets:
        vs = wv[ws.title]; mr = list(ws.merged_cells.ranges); rules = cf_rules(ws); width = column_widths(ws)
        hidden_rows = {r for r, d in ws.row_dimensions.items() if d.hidden}
        hidden_cols = {CL(i) for k, d in ws.column_dimensions.items() if d.hidden
                       for i in range(d.min or openpyxl.utils.column_index_from_string(k), (d.max or d.min or openpyxl.utils.column_index_from_string(k)) + 1)}
        counts = {}
        def tally(kind, where, msg, fn):
            counts[kind] = counts.get(kind, 0) + 1
            if counts[kind] <= 6: fn(kind, f'{ws.title}!{where}', msg)
        if ws.freeze_panes is None and ws.title not in a.no_freeze_ok.split(','): W('no-freeze', ws.title)
        for row in ws.iter_rows():
            for c in row:
                if c.value is None: continue
                v = vs[c.coordinate].value
                isf = c.data_type == 'f'
                if isf:
                    nform += 1
                    if v is not None or c.coordinate in texts[ws.title]: ncached += 1
                if isinstance(v, str) and ERR.match(v): tally('formula-error', c.coordinate, v, F)   # hidden or not
                if c.row in hidden_rows or CL(c.column) in hidden_cols: continue
                if c.font and c.font.name and c.font.name not in BRAND: tally('off-brand-font', c.coordinate, c.font.name, W)
                if isinstance(v, (int, float)) and not isinstance(v, bool) and c.number_format == 'General' and c.column > 2:
                    tally('number-general', c.coordinate, '', W)
                if ws.title == 'Inputs' and isinstance(c.value, (int, float)) and not isf and c.column == 3:
                    col = (c.font.color.rgb if c.font and c.font.color is not None else None) or ''
                    if not str(col).upper().endswith('0000FF'): tally('input-not-blue', c.coordinate, '', W)
                if isinstance(v, str) and STATUS.match(v.strip()):
                    bad = status_problem(rules, c.row, c.column)
                    if not bad and not STATUS.match(v.strip(' ')): bad = 'a tab, line break or odd space before the status word hides it from the rule'
                    if bad: tally('status-uncolored', c.coordinate, f'{v.strip()} ({bad})', F)
                if isinstance(v, str):
                    text = v
                    w, merged = merged_width(width, c, mr)
                    if w is None: continue
                    wrap = bool(c.alignment and c.alignment.wrap_text)
                    if wrap:
                        span = next((m for m in mr if m.min_row == c.row and m.min_col == c.column), None)
                        if not span and not isf and ws.row_dimensions[c.row].height is None: continue   # Excel fits it on opening
                        rows = range(c.row, (span.max_row if span else c.row) + 1)   # a vertical merge shows every row
                        need = needed_height(text, w, c, drawn(c) * 1.01)
                        have = sum((ws.row_dimensions[r].height or 15) for r in rows if r not in hidden_rows) or 15
                        if need > have + line_pt(c) / 2: tally('wrap-clipped', c.coordinate, f'needs ~{need:.0f}pt, row is {have:.0f}pt', F)
                    elif not (c.alignment and c.alignment.shrink_to_fit):
                        need = label_px(text, c) / COL_PX
                        if need > w and (merged or need > spill_room(ws, width, c, mr, need)):
                            tally('text-cut', c.coordinate, f'"{text[:40]}…"', F)
        for k, n in counts.items():
            if n > 6: (fails if k in ('formula-error', 'status-uncolored', 'wrap-clipped', 'text-cut') else warns).append(f'     … {ws.title}: {n - 6} more {k}')
    if nform and (nform - ncached) > 0.02 * nform:
        F('not-recalculated', 'workbook', f'{nform - ncached} of {nform} formulas have no cached value; run recalc first')
    status = 'FAIL' if fails else 'PASS'
    rep = [f'# Format lint: {status} — {a.xlsx}', f'- tabs: {len(wf.sheetnames)} · formulas: {nform} · fails: {len([f for f in fails if f.startswith("FAIL")])} · warnings: {len([w for w in warns if w.startswith("WARN")])}', ''] + fails + warns
    print('\n'.join(rep))
    if a.out: open(a.out, 'w', encoding='utf-8').write('\n'.join(rep) + '\n')
    sys.exit(1 if fails else 0)


if __name__ == '__main__':
    main()
