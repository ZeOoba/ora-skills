"""assumptions_tab.py — writes the v2 'Assumptions' tab from the standard register + deal overrides.

    import assumptions_tab as AT
    AT.build(wb, input_rows={'price': 5, 'fee_pct': 10, ...},          # register key -> Inputs row (value in column C)
             scen_irr={'AsOperated': "'Scenarios'!$F$6", ...},       # scenario key -> cell holding its 10-yr IRR
             overrides={'tax_rec': {'why': 'The lease makes the tenant ...', 'source': 'Lease §2.3', 'impact': '...'}},
             extra=[('LEASES', 'Seller says option removed', 55, '1 = yes', 'why...', 'source', 'Data gap', 'impact')])
    # extra rows: (group, label, Inputs row, unit, why, source, confidence, impact)
Every row: # · assumption (Inputs label) · live value (=Inputs!C<row>, Inputs number format) · unit · why · source ·
confidence (color-coded) · if it is wrong (text or a live TEXT() of a scenario IRR via {IRR:<key>}).
"""
import json, os, re
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter as CL

NAVY, PARCH = '1B2A4A', 'F5F3EF'
CONF_FILL = {'Signed document': 'CFE3D6', 'Public record': 'CFE3D6', 'ORA decision': 'DCE3F0', 'Market data': 'DCE3F0', 'ORA estimate': 'F6E7C1', 'Data gap': 'F2C9C9'}
REG = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'assumption_register.json')


TOKEN = re.compile(r'\{IRR:(\w+)\}')


def _sheet(name):
    """sheet name as a formula prefix, always quoted: Excel accepts quotes on any name and refuses some bare ones
    (a digit start, a hyphen, a cell-like or R1C1-like name, TRUE / FALSE)."""
    return "'" + name.replace("'", "''") + "'"


def _impact(text, scen_irr):
    """impact text -> plain text, or a live formula when any {IRR:<key>} token resolves. Every token is handled;
    an unresolved one reads "see Scenarios"; double quotes in the text are escaped for the Excel string literal."""
    text = text or ''
    if not any(m.group(1) in scen_irr for m in TOKEN.finditer(text)):
        return TOKEN.sub('see Scenarios', text)
    parts, pos = [], 0
    for m in TOKEN.finditer(text):
        if m.start() > pos: parts.append(('t', text[pos:m.start()]))
        parts.append(('f', scen_irr[m.group(1)]) if m.group(1) in scen_irr else ('t', 'see Scenarios'))
        pos = m.end()
    if pos < len(text): parts.append(('t', text[pos:]))
    lit = lambda s: '"' + s.replace('"', '""') + '"'
    return '=' + '&'.join(lit(v) if k == 't' else f'TEXT({v},"0.0%")' for k, v in parts)


def build(wb, input_rows, scen_irr=None, overrides=None, extra=None, sheet='Assumptions', inputs='Inputs', register=REG, title=None):
    if isinstance(register, str):
        with open(register, encoding='utf-8') as fh:
            reg = json.load(fh)
    else:
        reg = register
    scen_irr = scen_irr or {}; overrides = overrides or {}
    if sheet.lower() == inputs.lower(): raise ValueError('the Assumptions tab cannot be built over the inputs sheet')
    inp = wb[inputs]; ws = wb[sheet] if sheet in wb.sheetnames else wb.create_sheet(sheet)
    ws.sheet_view.showGridLines = False
    for i, w in enumerate((2, 5, 40, 14, 11, 62, 30, 16, 44)): ws.column_dimensions[CL(i + 1)].width = w
    F = 'DM Sans'
    ws['B1'] = title or 'Assumptions — every input in plain English, with why it was chosen and what happens if it is wrong'
    ws['B1'].font = Font(name=F, size=14, bold=True, color=NAVY)
    ws['B2'] = 'Values link live to Inputs (change them there). Confidence: Signed document · Public record · ORA decision · Market data · ORA estimate · Data gap.'
    ws['B2'].font = Font(name='IBM Plex Mono', size=8, color='555555')
    for i, h in enumerate(['#', 'Assumption', 'Value', 'Unit', 'Why this value (plain English)', 'Source', 'Confidence', 'If it is wrong']):
        c = ws.cell(4, 2 + i, h); c.font = Font(name=F, size=10, bold=True, color='FFFFFF'); c.fill = PatternFill('solid', fgColor=NAVY)
        c.alignment = Alignment(horizontal='center', wrap_text=True)
    rows = {g: [] for g in reg['groups']}
    for key, row in input_rows.items():
        it = dict(reg['items'].get(key, {})); it.update(overrides.get(key, {}))
        if not it: raise KeyError(f'no register entry or override for {key}')
        rows.setdefault(it['group'], []).append((it['group'], None, row, it['unit'], it['why'], it['source'], it['confidence'], it.get('impact', '')))
    for e in extra or []: rows.setdefault(e[0], []).append(e)
    for m in [m for m in ws.merged_cells.ranges if m.max_row >= 5]: ws.unmerge_cells(str(m))   # a rebuild starts clean
    if ws.max_row >= 5: ws.delete_rows(5, ws.max_row - 4)
    for k in [k for k in ws.row_dimensions if k >= 5]: del ws.row_dimensions[k]
    r = 5; n = 0; fB = Font(name=F, size=10)
    for g in [g for g in reg['groups'] if rows.get(g)] + [g for g in rows if g not in reg['groups'] and rows[g]]:
        for c in range(2, 10): ws.cell(r, c).fill = PatternFill('solid', fgColor=PARCH)
        ws.cell(r, 2, g).font = Font(name=F, size=10, bold=True, color=NAVY); r += 1
        for (_, label, irow, unit, why, src, conf, impact) in rows[g]:
            n += 1
            ws.cell(r, 2, n).font = fB
            ws.cell(r, 3, label or inp.cell(irow, 2).value).font = fB
            v = ws.cell(r, 4, f"={_sheet(inputs)}!$C${irow}")
            v.font = Font(name=F, size=10, color='008000'); v.number_format = inp.cell(irow, 3).number_format
            ws.cell(r, 5, unit).font = fB; ws.cell(r, 6, why).font = fB
            ws.cell(r, 7, src).font = Font(name='IBM Plex Mono', size=8, color='555555')
            cc = ws.cell(r, 8, conf); cc.font = fB; cc.fill = PatternFill('solid', fgColor=CONF_FILL.get(conf, 'FFFFFF'))
            cc.alignment = Alignment(horizontal='center', vertical='top', wrap_text=True)
            ws.cell(r, 9, _impact(impact, scen_irr)).font = fB
            for c in (3, 6, 7, 9): ws.cell(r, c).alignment = Alignment(wrap_text=True, vertical='top')
            for c in (2, 4, 5): ws.cell(r, c).alignment = Alignment(vertical='top')
            r += 1
        r += 1
    ws.freeze_panes = 'D5'
    return ws
