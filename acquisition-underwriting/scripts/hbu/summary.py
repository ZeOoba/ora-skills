"""HBU_Summary workbook: one row per strategy (legs as values from ora_walk, walks as live MIN formulas over those
legs), the recommendation block and the value bridge. The bridge holds governing walks only: a strategy whose walk
is a sensitivity (land lever without its evidence) or has no walk is listed as excluded, never as value.

Layout (tieout.py checks every cell named here):
  row 1 title, row 2 basis line, row 4 HEADERS, rows FIRST_ROW.. strategies in deal order;
  then a blank row, the recommendation block (REC_LABELS), a blank row, the bridge header and its rows.
"""
from __future__ import annotations

from openpyxl import Workbook
from openpyxl.styles import Font

from .engine import GOVERNING, NO_WALK

SHEET = "HBU_Summary"
FLAGS_SHEET = "HBU_Flags"
HEADERS = ["Tag", "Strategy", "IRR floor", "Base basis leg", "Base yield leg", "Base IRR leg", "Base walk",
           "Downside basis leg", "Downside yield leg", "Downside IRR leg", "Downside walk", "Binding walk",
           "Governing walk", "Status", "Note", "Bear walk", "Bull walk", "Floor-test IRR at ask",
           "After-tax IRR at ask (report only)", "May replace doctrine walk", "Evidence missing"]
HEADER_ROW, FIRST_ROW = 4, 5
COL = {h: chr(ord("A") + i) for i, h in enumerate(HEADERS)}
LEG_COLS = {("base", "basis"): "D", ("base", "yield"): "E", ("base", "irr"): "F",
            ("downside", "basis"): "H", ("downside", "yield"): "I", ("downside", "irr"): "J"}
REC_LABELS = ["Doctrine walk", "Recommended strategy", "Recommended walk", "Ask", "Recommended walk vs ask"]
BRIDGE_HEADER = "Value bridge (governing walks only)"
BRIDGE_END = "Recommended walk (bridge end)"


def layout(res: dict) -> dict:
    """Row numbers of every block, from the result alone (the tie-out recomputes them the same way)."""
    n = len(res["strategies"])
    rows = {s["tag"]: FIRST_ROW + i for i, s in enumerate(res["strategies"])}
    rec0 = FIRST_ROW + n + 1
    bridge_head = rec0 + len(REC_LABELS) + 1
    return {"rows": rows, "rec": {lb: rec0 + i for i, lb in enumerate(REC_LABELS)}, "bridge_head": bridge_head,
            "bridge_first": bridge_head + 1}


def formulas(r: int) -> dict:
    return {"G": f"=MIN(D{r},E{r},F{r})", "K": f"=MIN(H{r},I{r},J{r})", "L": f"=MIN(G{r},K{r})", "M": f"=L{r}"}


def bridge_rows(res: dict) -> list:
    """[(label, formula)] for the bridge, start to end."""
    lay = layout(res)
    rows, by = lay["rows"], {s["tag"]: s for s in res["strategies"]}
    out = []
    steps = res["bridge"]
    if not steps:
        return out
    first = steps[0]
    out.append((f"{first} {by[first]['name']} (doctrine walk)", f"=M{rows[first]}"))
    for prev, tag in zip(steps, steps[1:]):
        out.append((f"+ {tag} {by[tag]['name']} vs {prev}", f"=M{rows[tag]}-M{rows[prev]}"))
    b0 = lay["bridge_first"]
    out.append((BRIDGE_END, f"=SUM(B{b0}:B{b0 + len(out) - 1})"))
    return out


def write(res: dict, path: str) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = SHEET
    ws["A1"] = f"HBU strategy summary: {res['title']} ({res['deal_id']})"
    ws["A1"].font = Font(bold=True)
    ws["A2"] = (f"Every strategy priced through ora_walk component mode ({res['doctrine_version']}). UST "
                f"{res['ust']:.4%} ({res['ust_source']}). Walk = MIN(Basis, Yield, IRR) per case; binding = MIN(Base, "
                "Downside). A land lever without its evidence is a sensitivity, never value.")
    for i, h in enumerate(HEADERS):
        c = ws.cell(row=HEADER_ROW, column=i + 1, value=h)
        c.font = Font(bold=True)
    lay = layout(res)
    for s in res["strategies"]:
        r = lay["rows"][s["tag"]]
        ws[f"A{r}"], ws[f"B{r}"] = s["tag"], s["name"]
        ws[f"N{r}"], ws[f"O{r}"] = s["status"], s["reason"]
        ws[f"T{r}"] = "YES" if s["eligible"] else "NO"
        ws[f"U{r}"] = s["replace_gap"]
        if s["status"] == NO_WALK:
            continue
        ws[f"C{r}"] = s["irr_floor"]
        for (case, leg), col in LEG_COLS.items():
            ws[f"{col}{r}"] = s[f"legs_{case}"][leg]
        f = formulas(r)
        for col in ("G", "K", "L"):
            ws[f"{col}{r}"] = f[col]
        if s["status"] == GOVERNING:
            ws[f"M{r}"] = f["M"]
        ws[f"P{r}"], ws[f"Q{r}"] = s["bear"], s["bull"]
        ws[f"R{r}"], ws[f"S{r}"] = s["irr_at_ask"], s["aftertax_irr_at_ask"]
    rec = lay["rec"]
    rows = lay["rows"]
    for lb, r in rec.items():
        ws[f"A{r}"] = lb
    if res["recommended"] is not None:
        ws[f"B{rec['Doctrine walk']}"] = f"=M{rows[res['doctrine_tag']]}"
        ws[f"B{rec['Recommended strategy']}"] = res["recommended"]
        ws[f"B{rec['Recommended walk']}"] = f"=M{rows[res['recommended']]}"
        ws[f"B{rec['Recommended walk vs ask']}"] = f"=B{rec['Recommended walk']}-B{rec['Ask']}"
    else:
        ws[f"B{rec['Recommended strategy']}"] = "none: no governing doctrine walk"
    ws[f"B{rec['Ask']}"] = res["ask"]
    ws[f"A{lay['bridge_head']}"] = BRIDGE_HEADER
    ws[f"A{lay['bridge_head']}"].font = Font(bold=True)
    by = {s["tag"]: s for s in res["strategies"]}
    excl = ", ".join(f"{t} ({by[t]['status'] if by[t]['status'] != GOVERNING else 'not evidenced'})"
                     for t in res["bridge_excluded"])
    ws[f"C{lay['bridge_head']}"] = f"Excluded (may not replace the doctrine walk): {excl or 'none'}"
    for i, (label, formula) in enumerate(bridge_rows(res)):
        ws[f"A{lay['bridge_first'] + i}"], ws[f"B{lay['bridge_first'] + i}"] = label, formula
    fl = wb.create_sheet(FLAGS_SHEET)
    fl.append(["Tag", "IRR floor add-on / ora_walk flag"])
    for s in res["strategies"]:
        for name, v in s.get("irr_floor_addons") or []:
            fl.append([s["tag"], f"add-on {v:.2%}: {name}"])
        for f in s.get("flags") or []:
            fl.append([s["tag"], f])
    wb.save(path)
