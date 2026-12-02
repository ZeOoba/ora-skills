"""Tie-out: HBU_Summary workbook, value bridge and charts against a fresh ora_walk run of the same deal.json.

The workbook is read with its formulas (openpyxl) and every formula is evaluated here (a small evaluator for cell
references, + - * /, MIN and SUM), so no spreadsheet application is needed and a cached value can never stand in
for a formula. PASS needs: at least one check, every strategy row present once and in order, 0 failures.

Checks:
  * structure: sheet, headers, tags in order, the recommendation block and bridge where the layout puts them;
  * every strategy row: floor = MAX(10%, UST + 550 bp) + its listed add-ons, and the add-ons match what the deal
    derives (majority vacant, single tenant, tertiary, environmental, judgment); each leg equals ora_walk's; each leg
    is re-verified at its price (the floor holds at the leg and fails USD 2 above it); the walk cells are exactly
    MIN of their legs (formula text) and evaluate to ora_walk's base / downside / binding walks; the governing cell
    is =L when GOVERNING and blank otherwise, with the status and reason ora_walk / the gates give; bear, bull,
    IRR at ask, after-tax IRR at ask and eligibility match;
  * the recommendation block and the bridge: start = the doctrine governing cell, each step references a governing
    row only, the end evaluates to the recommended walk;
  * the charts: chart_data.json equals the data re-derived from the evaluated workbook, and each SVG's data-hash
    equals the hash of its block.
"""
from __future__ import annotations

import json
import math
from copy import copy
import os
import re
import sys
import tempfile

from openpyxl import load_workbook

from ora_walk import components as C
from ora_walk import doctrine as D
from ora_walk.solver import basis_context, max_allin_basis, normalize_market, npv

from . import charts, engine, layout, summary
from .config import Deal

MONEY_TOL, RATE_TOL = 1.0, 1e-9


# ---------- formula evaluation ----------
_TOK = re.compile(r"\s*(?:(\d+\.?\d*(?:[eE][-+]?\d+)?)|([A-Z]{1,3}\d+(?::[A-Z]{1,3}\d+)?)|(MIN|SUM|MAX)|(.))")


class FormulaError(ValueError):
    pass


def _cells(ref: str) -> list:
    if ":" not in ref:
        return [ref]
    a, b = ref.split(":")
    ca, ra = re.match(r"([A-Z]+)(\d+)", a).groups()
    cb, rb = re.match(r"([A-Z]+)(\d+)", b).groups()
    if ca != cb:
        raise FormulaError(f"range {ref} spans columns")
    return [f"{ca}{r}" for r in range(int(ra), int(rb) + 1)]


def evaluate(ws, ref: str, _seen=None):
    """Value of a cell: a number, a string, None, or the evaluated formula."""
    _seen = set() if _seen is None else _seen
    if ref in _seen:
        raise FormulaError(f"circular reference at {ref}")
    v = ws[ref].value
    if not (isinstance(v, str) and v.startswith("=")):
        return v
    toks = [m for m in _TOK.findall(v[1:]) if any(m)]
    pos = [0]

    def peek():
        return toks[pos[0]] if pos[0] < len(toks) else ("", "", "", "")

    def take():
        t = peek()
        pos[0] += 1
        return t

    def cell(r):
        x = evaluate(ws, r, _seen | {ref})
        if not isinstance(x, (int, float)) or isinstance(x, bool):
            raise FormulaError(f"{ref} reads non-numeric {r} ({x!r})")
        return float(x)

    def atom():
        num, cref, fn, op = take()
        if num:
            return float(num)
        if cref:
            if ":" in cref:
                raise FormulaError(f"bare range {cref} in {ref}")
            return cell(cref)
        if fn:
            if take()[3] != "(":
                raise FormulaError(f"{fn} without ( in {ref}")
            args = []
            while True:
                t = peek()
                if t[1] and ":" in t[1]:
                    take()
                    args += [cell(c) for c in _cells(t[1])]
                else:
                    args.append(expr())
                sep = take()[3]
                if sep == ")":
                    break
                if sep != ",":
                    raise FormulaError(f"bad argument list in {ref}")
            return {"MIN": min, "MAX": max, "SUM": sum}[fn](args)
        if op == "(":
            x = expr()
            if take()[3] != ")":
                raise FormulaError(f"unbalanced ( in {ref}")
            return x
        if op == "-":
            return -atom()
        raise FormulaError(f"unexpected token in {ref}: {v}")

    def term():
        x = atom()
        while peek()[3] in ("*", "/"):
            op = take()[3]
            y = atom()
            x = x * y if op == "*" else x / y
        return x

    def expr():
        x = term()
        while peek()[3] in ("+", "-"):
            op = take()[3]
            y = term()
            x = x + y if op == "+" else x - y
        return x

    out = expr()
    if pos[0] != len(toks):
        raise FormulaError(f"trailing tokens in {ref}: {v}")
    return out


# ---------- the tie-out ----------
class TieOut:
    def __init__(self):
        self.checks, self.fails = 0, []

    def ok(self, cond: bool, msg: str) -> bool:
        self.checks += 1
        if not cond:
            self.fails.append(msg)
        return cond

    def num(self, got, want, where: str, tol: float) -> bool:
        good = (isinstance(got, (int, float)) and not isinstance(got, bool) and want is not None
                and math.isfinite(got) and abs(got - want) <= tol)
        return self.ok(good, f"{where}: workbook {got!r} vs engine {want!r}")


def _verify_leg(t: TieOut, cd, res, case: str, leg: str, price: float, where: str) -> None:
    """The leg is the largest price at which its floor holds: holds at the leg, fails USD 2 above it."""
    zero = price <= 1.0      # ora_walk reports 0 when no positive price clears the leg: check USD 2 fails
    gdeal = engine.governing_deal(cd, res)
    down = case == "downside"
    flags: list = []
    basis = basis_context(C._whole_view(cd), normalize_market(cd.market), flags)
    s = C._stab_year(gdeal) - 1

    def gap(p):
        if leg == "irr":
            return npv(res["irr_floor"], C.model(gdeal, p, down)["cf_floor_test"])
        if leg == "yield":
            return C.model(gdeal, p, down)["rows"]["noi"][s] - D.YOC_FLOOR * C.lease_up_allin(gdeal, p)
        return max_allin_basis(basis["replacement"], basis["v_floor"], basis["land"]) - C.lease_up_allin(gdeal, p)
    if zero:
        t.ok(gap(2.0) < 0, f"{where}: {leg} leg reported 0, but the floor holds at USD 2")
        return
    t.ok(gap(price) >= -1e-6 and gap(price + 2.0) < 0, f"{where}: {leg} floor does not bind at USD {price:,.2f}")


def _look(cell) -> tuple:
    """Whole style objects (theme colour, tint, every font / fill / border / alignment / protection field), never
    picked fields: a theme or tint colour can turn a figure white while its rgb stays unset (round 5)."""
    return (cell.number_format, copy(cell.font), copy(cell.fill), copy(cell.border), copy(cell.alignment),
            copy(cell.protection),         # copy() unwraps openpyxl's StyleProxy, which compares by identity
            cell.comment.text if cell.comment is not None else None, cell.hyperlink.target if cell.hyperlink else None)


# docProps/core.xml changes on every write only in its created / modified timestamps: those two are stripped, the
# rest (title, subject, keywords, ...) must match like every other part
VOLATILE_PARTS = {"docProps/core.xml"}
_STAMPS = re.compile(rb"<dcterms:(created|modified)[^>]*>[^<]*</dcterms:(created|modified)>")


def _part(z, n: str) -> bytes:
    b = z.read(n)
    return _STAMPS.sub(b"", b) if n in VOLATILE_PARTS else b


def _view(ws) -> tuple:
    v = ws.sheet_view
    return (v.showZeros, v.showGridLines, v.showRowColHeaders, v.zoomScale, v.rightToLeft, v.showFormulas,
            ws.sheet_format.defaultRowHeight, ws.sheet_format.defaultColWidth, ws.sheet_format.zeroHeight)


def _cached(t: TieOut, workbook: str, ws) -> None:
    """A value cached beside a formula (what a spreadsheet shows before it recalculates) must equal the formula's
    evaluation; the engine writes none."""
    cached = load_workbook(workbook, data_only=True)[summary.SHEET]
    for row in ws.iter_rows():
        for c in row:
            if isinstance(c.value, str) and c.value.startswith("="):
                got = cached[c.coordinate].value
                if got is not None:
                    try:
                        want = evaluate(ws, c.coordinate)
                    except FormulaError:
                        want = None
                    t.ok(_same(got, want), f"{summary.SHEET}!{c.coordinate} caches {got!r}, the formula gives {want!r}")


def _same(a, b) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool) and not isinstance(b, bool):
        return abs(a - b) <= 1e-6 * max(1.0, abs(b))
    return a == b


def _whole_book(t: TieOut, wb, res: dict, workbook: str = None) -> None:
    """Every cell of every sheet equals the workbook the engine writes (values and formula text): no stray cell, no
    edited note, no removed flag survives, wherever it sits."""
    with tempfile.TemporaryDirectory() as tmp:
        p = os.path.join(tmp, "expected.xlsx")
        summary.write(res, p)
        want = load_workbook(p)
        if workbook is not None:      # no part the engine never writes: drawings, images, comments, VML, views
            import zipfile
            with zipfile.ZipFile(workbook) as zg, zipfile.ZipFile(p) as zw:
                names = zg.namelist()
                t.ok(len(names) == len(set(names)), "the workbook repeats a part name (a reader may show either copy)")
                extra = sorted(set(zg.namelist()) - set(zw.namelist()))
                missing = sorted(set(zw.namelist()) - set(zg.namelist()))
                edited = sorted(n for n in set(zg.namelist()) & set(zw.namelist())
                                if _part(zg, n) != _part(zw, n))
            t.ok(not extra and not missing, f"workbook parts differ from the engine's: extra {extra[:6]}, "
                                            f"missing {missing[:6]}")
            # byte for byte (theme, styles, sheet XML, ...): an edited theme recolours every default-styled figure
            t.ok(not edited, f"workbook parts edited after the engine wrote them: {edited[:6]}")
    t.ok(len(list(wb.defined_names)) == len(list(want.defined_names)), "the workbook defines names the engine never writes")
    t.ok(wb.sheetnames == want.sheetnames, f"sheets {wb.sheetnames} vs {want.sheetnames}")
    for name in want.sheetnames:
        if name not in wb.sheetnames:
            continue
        a, b = wb[name], want[name]
        rows = max(a.max_row, b.max_row)
        cols = max(a.max_column, b.max_column)
        bad = [f"{name}!{a.cell(row=r, column=c).coordinate}" for r in range(1, rows + 1) for c in range(1, cols + 1)
               if not _same(a.cell(row=r, column=c).value, b.cell(row=r, column=c).value)]
        t.ok(not bad, f"{len(bad)} cell(s) differ from the engine's workbook: {bad[:8]}")
        # what a reader SEES: number formats, fonts, fills, protection, hidden rows / columns / sheet
        looks = [f"{name}!{a.cell(row=r, column=c).coordinate}" for r in range(1, rows + 1) for c in range(1, cols + 1)
                 if _look(a.cell(row=r, column=c)) != _look(b.cell(row=r, column=c))]
        t.ok(not looks, f"{len(looks)} cell(s) are formatted differently from the engine's workbook: {looks[:8]}")
        hid = [r for r in range(1, rows + 1) if a.row_dimensions[r].hidden != b.row_dimensions[r].hidden]
        hid += [k for k in set(a.column_dimensions) | set(b.column_dimensions)
                if a.column_dimensions[k].hidden != b.column_dimensions[k].hidden]
        t.ok(not hid, f"{name}: hidden rows / columns differ: {hid[:8]}")
        t.ok(a.sheet_state == b.sheet_state, f"{name} is {a.sheet_state}")
        widths = [k for k in set(a.column_dimensions) | set(b.column_dimensions)
                  if a.column_dimensions[k].width != b.column_dimensions[k].width]
        heights = [r for r in range(1, rows + 1) if a.row_dimensions[r].height != b.row_dimensions[r].height]
        t.ok(not widths and not heights, f"{name}: column widths {widths[:6]} / row heights {heights[:6]} differ")
        t.ok(_view(a) == _view(b), f"{name}: sheet view settings differ from the engine's (zero display, zoom, ...)")
        t.ok(not a._images and not getattr(a, "_charts", []), f"{name} carries images or charts the engine never writes")
        t.ok(not a.conditional_formatting and not a.data_validations.dataValidation,
             f"{name} carries conditional formatting or data validation the engine never writes")
    calc = getattr(wb, "calculation", None)
    t.ok(calc is None or getattr(calc, "calcMode", None) in (None, "auto"), "workbook calculation is not automatic")


def _expected_addons(deal: Deal, st: dict, cd, res) -> list:
    out = []
    if res["majority_vacant"]:
        out.append(D.MAJORITY_VACANT_PREMIUM)
    if deal.single_tenant(st):
        out.append(D.SINGLE_TENANT_PREMIUM)
    if deal.market in D.TERTIARY_MARKETS or cd.satellite:
        out.append(D.TERTIARY_MARKET_PREMIUM)
    if deal.environmental(st) and not cd.clean_phase_ii:
        out.append(D.ENVIRONMENTAL_PREMIUM)
    if cd.new_operating_competency:
        out.append(D.NEW_COMPETENCY_PREMIUM)
    out += [v["addon"] for _, v in sorted((st.get("judgment_addons") or {}).items())]
    return out


def tieout(deal: Deal, workbook: str, chart_dir: str) -> TieOut:
    """Never raises on a malformed workbook or chart: an exception is a failed check (never a pass)."""
    t = TieOut()
    try:
        _tieout(t, deal, workbook, chart_dir)
    except Exception as e:      # noqa: BLE001 - any crash on tampered input is a FAIL
        t.ok(False, f"tie-out aborted: {type(e).__name__}: {e}")
    return t


def _tieout(t: TieOut, deal: Deal, workbook: str, chart_dir: str) -> None:
    res = engine.run(deal)
    wb = load_workbook(workbook)        # formulas, not cached values
    if not t.ok(summary.SHEET in wb.sheetnames, f"sheet {summary.SHEET} missing"):
        return
    ws = wb[summary.SHEET]
    hdr = [ws.cell(row=summary.HEADER_ROW, column=i + 1).value for i in range(len(summary.HEADERS))]
    if not t.ok(hdr == summary.HEADERS, f"header row is {hdr}"):
        return
    lay = summary.layout(res)
    _whole_book(t, wb, res, workbook)
    _cached(t, workbook, ws)
    n = len(res["strategies"])
    got_tags = [ws[f"A{summary.FIRST_ROW + i}"].value for i in range(n)]
    t.ok(got_tags == [s["tag"] for s in res["strategies"]], f"strategy rows {got_tags}")
    t.ok(ws[f"A{summary.FIRST_ROW + n}"].value is None, "an extra row follows the strategy rows")

    def ev(ref):
        try:
            return evaluate(ws, ref)
        except FormulaError as e:
            t.ok(False, str(e))
            return None
    evaluated = {}
    for s in res["strategies"]:
        r, tag = lay["rows"][s["tag"]], s["tag"]
        st = deal.by_tag(tag)
        t.ok(ws[f"N{r}"].value == s["status"], f"{tag} status {ws[f'N{r}'].value!r} vs {s['status']!r}")
        t.ok((ws[f"O{r}"].value or "") == s["reason"], f"{tag} note differs from the gate reason")
        t.ok(ws[f"T{r}"].value == ("YES" if s["eligible"] else "NO"), f"{tag} eligibility")
        t.ok((ws[f"U{r}"].value or "") == s["replace_gap"], f"{tag} evidence-missing text")
        if s["status"] == engine.NO_WALK:
            blank = [c for c in "CDEFGHIJKLMPQRS" if ws[f"{c}{r}"].value is not None]
            t.ok(not blank, f"{tag} has no walk but cells {blank} are filled")
            evaluated[tag] = {"M": None, "L": None}
            continue
        cd = deal.component_deal(tag)
        resw = C.solve_components(cd, deal.ust)
        base = max(D.IRR_FLOOR_MIN, deal.ust + D.IRR_FLOOR_UST_SPREAD)
        want_addons = _expected_addons(deal, st, cd, resw)
        t.ok(sorted(v for _, v in resw["irr_floor_addons"]) == sorted(want_addons),
             f"{tag} add-ons {resw['irr_floor_addons']} vs derived {want_addons}")
        t.num(ws[f"C{r}"].value, base + sum(want_addons), f"{tag} IRR floor", RATE_TOL)
        for (case, leg), col in summary.LEG_COLS.items():
            want = resw[f"legs_{case}"][leg]
            t.num(ws[f"{col}{r}"].value, want, f"{tag} {case} {leg} leg", MONEY_TOL)
            _verify_leg(t, cd, resw, case, leg, want, f"{tag} {case} {leg}")
        f = summary.formulas(r)
        for col in ("G", "K", "L"):
            t.ok(ws[f"{col}{r}"].value == f[col], f"{tag} {col}{r} formula {ws[f'{col}{r}'].value!r} is not {f[col]}")
        t.num(ev(f"G{r}"), resw["base_walk"], f"{tag} Base walk", MONEY_TOL)
        t.num(ev(f"K{r}"), resw["downside_walk"], f"{tag} Downside walk", MONEY_TOL)
        t.num(ev(f"L{r}"), resw["binding_walk"], f"{tag} binding walk", MONEY_TOL)
        gate = deal.land_gate(st)
        if gate:
            t.ok(ws[f"M{r}"].value is None, f"{tag} is a land lever without its evidence but carries a governing walk")
            t.ok(s["status"] == engine.SENSITIVITY, f"{tag} land gate not applied")
        else:
            t.ok(ws[f"M{r}"].value == f["M"], f"{tag} governing cell {ws[f'M{r}'].value!r} is not {f['M']}")
            t.num(ev(f"M{r}"), resw["binding_walk"], f"{tag} governing walk", MONEY_TOL)
        for col, key in (("P", "bear"), ("Q", "bull")):
            t.num(ws[f"{col}{r}"].value, s[key], f"{tag} {key} walk", MONEY_TOL)
        t.num(ws[f"R{r}"].value, s["irr_at_ask"], f"{tag} IRR at ask", RATE_TOL)
        if s["aftertax_irr_at_ask"] is None:
            t.ok(ws[f"S{r}"].value is None, f"{tag} after-tax IRR")
        else:
            t.num(ws[f"S{r}"].value, s["aftertax_irr_at_ask"], f"{tag} after-tax IRR at ask", RATE_TOL)
        evaluated[tag] = {"M": ev(f"M{r}") if ws[f"M{r}"].value is not None else None, "L": ev(f"L{r}")}
    # recommendation block
    rec = lay["rec"]
    for lb, r in rec.items():
        t.ok(ws[f"A{r}"].value == lb, f"recommendation label at A{r}")
    t.num(ws[f"B{rec['Ask']}"].value, res["ask"], "ask", MONEY_TOL)
    if res["recommended"] is None:
        t.ok(ws[f"B{rec['Recommended walk']}"].value is None, "a recommended walk with no doctrine walk")
    else:
        t.ok(ws[f"B{rec['Recommended strategy']}"].value == res["recommended"], "recommended strategy")
        doc_row, rec_row = lay["rows"][res["doctrine_tag"]], lay["rows"][res["recommended"]]
        t.ok(ws[f"B{rec['Doctrine walk']}"].value == f"=M{doc_row}", "doctrine walk cell")
        t.ok(ws[f"B{rec['Recommended walk']}"].value == f"=M{rec_row}", "recommended walk cell")
        t.num(ev(f"B{rec['Recommended walk']}"), next(s["governing"] for s in res["strategies"]
                                                       if s["tag"] == res["recommended"]), "recommended walk", MONEY_TOL)
        t.num(ev(f"B{rec['Recommended walk vs ask']}"), evaluated[res["recommended"]]["M"] - res["ask"],
              "recommended walk vs ask", MONEY_TOL)
    # bridge: governing rows only, telescoping to the recommended walk
    t.ok(ws[f"A{lay['bridge_head']}"].value == summary.BRIDGE_HEADER, "bridge header")
    want_rows = summary.bridge_rows(res)
    governing_rows = {f"M{lay['rows'][s['tag']]}" for s in res["strategies"] if s["status"] == engine.GOVERNING}
    for i, (label, formula) in enumerate(want_rows):
        r = lay["bridge_first"] + i
        got = ws[f"B{r}"].value
        t.ok(ws[f"A{r}"].value == label and got == formula, f"bridge row {r}: {got!r} is not {formula}")
        for m in re.findall(r"M\d+", str(got or "")):
            t.ok(m in governing_rows, f"bridge row {r} reads {m}, which is not a governing walk")
    t.ok(ws[f"A{lay['bridge_first'] + len(want_rows)}"].value is None, "extra rows after the bridge")
    if want_rows:
        end = lay["bridge_first"] + len(want_rows) - 1
        t.num(ev(f"B{end}"), evaluated[res["recommended"]]["M"], "bridge end vs recommended walk", MONEY_TOL)
        t.num(ev(f"B{lay['bridge_first']}"), evaluated[res["doctrine_tag"]]["M"], "bridge start vs doctrine", MONEY_TOL)
    # charts re-derived from the evaluated workbook
    path = os.path.join(chart_dir, "chart_data.json")
    if t.ok(os.path.exists(path), "chart_data.json missing"):
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        eligible_rows = {f"M{lay['rows'][s['tag']]}" for s in res["strategies"] if s["eligible"] or s["doctrine"]}
        for i, (_label, formula) in enumerate(want_rows):
            for m in re.findall(r"M\d+", formula):
                t.ok(m in eligible_rows, f"bridge row {lay['bridge_first'] + i} reads {m}, which may not replace the "
                                         "doctrine walk")
        for row in data.get("walk_by_strategy", []):
            e = evaluated.get(row["tag"], {})
            if row["value"] is not None:
                t.num(row["value"], e.get("M"), f"chart walk {row['tag']}", MONEY_TOL)
            else:
                t.ok(e.get("M") is None, f"chart shows {row['tag']} without a value but the workbook governs it")
            if row["sensitivity"] is not None:
                t.num(row["sensitivity"], e.get("L"), f"chart sensitivity {row['tag']}", MONEY_TOL)
        t.ok([r["tag"] for r in data.get("walk_by_strategy", [])] == [s["tag"] for s in res["strategies"]],
             "chart strategy list")
        steps = data.get("value_bridge", [])
        t.ok(len(steps) == len(want_rows), "chart bridge length")
        for i, st in enumerate(steps):
            v = ev(f"B{lay['bridge_first'] + i}")
            t.num(st["value"], v, f"chart bridge step {i}", MONEY_TOL)
            t.ok(st["tag"] in res["bridge"] + [res["recommended"]] and
                 next(s for s in res["strategies"] if s["tag"] == st["tag"])["status"] == engine.GOVERNING,
                 f"chart bridge uses non-governing {st['tag']}")
        for row in data.get("bear_binding_bull", []):
            r = lay["rows"][row["tag"]]
            t.num(row["bear"], ws[f"P{r}"].value, f"chart bear {row['tag']}", MONEY_TOL)
            t.num(row["bull"], ws[f"Q{r}"].value, f"chart bull {row['tag']}", MONEY_TOL)
            t.num(row["binding"], evaluated[row["tag"]]["L"], f"chart binding {row['tag']}", MONEY_TOL)
        t.ok(data == charts.chart_data(res), "chart_data.json differs from the engine's chart data")
        for name, block in (("walk_by_strategy.svg", {"walk_by_strategy": data["walk_by_strategy"], "ask": data["ask"]}),
                            ("value_bridge.svg", data["value_bridge"]), ("bear_binding_bull.svg", data["bear_binding_bull"])):
            p = os.path.join(chart_dir, name)
            if t.ok(os.path.exists(p), f"{name} missing"):
                with open(p, encoding="utf-8") as fh:
                    got_svg = fh.read()
                t.ok(f'data-hash="{charts.digest(block)}"' in got_svg, f"{name} was not drawn from chart_data.json")
                want_svg = {"walk_by_strategy.svg": charts.walk_svg, "value_bridge.svg": charts.bridge_svg,
                            "bear_binding_bull.svg": charts.bbb_svg}[name](charts.chart_data(res))
                t.ok(got_svg == want_svg, f"{name} differs from the drawing of the engine's chart data")


def main(deal: Deal, out_dir: str) -> int:
    t = tieout(deal, os.path.join(out_dir, "hbu_summary.xlsx"), os.path.join(out_dir, "charts"))
    res = engine.run(deal)
    p = os.path.join(out_dir, "results.json")
    if t.ok(os.path.exists(p), "results.json missing"):
        with open(p, encoding="utf-8") as fh:
            got = json.load(fh)
        t.ok(got == json.loads(json.dumps(res)), "results.json differs from a fresh engine run")
    # the demising plans: regenerated and compared byte for byte (a plan is a deliverable, like the charts)
    with tempfile.TemporaryDirectory() as tmp:
        want = layout.write(deal, tmp)
        for p in want:
            name = os.path.basename(p)
            got = os.path.join(out_dir, "layouts", name)
            if t.ok(os.path.exists(got), f"layouts/{name} missing"):
                with open(got, encoding="utf-8") as a, open(p, encoding="utf-8") as b:
                    t.ok(a.read() == b.read(), f"layouts/{name} differs from the engine's plan")
        d = os.path.join(out_dir, "layouts")
        extra = sorted(set(os.listdir(d)) - {os.path.basename(p) for p in want}) if os.path.isdir(d) else []
        t.ok(not extra, f"layouts/ carries files the engine never writes: {extra[:6]}")
    # nothing the engine never writes, anywhere in the output folder (a stray "FINAL" chart or memo is tampering)
    cdir = os.path.join(out_dir, "charts")
    want_charts = {"chart_data.json", "walk_by_strategy.svg", "value_bridge.svg", "bear_binding_bull.svg"}
    extra = sorted(set(os.listdir(cdir)) - want_charts) if os.path.isdir(cdir) else []
    t.ok(not extra, f"charts/ carries files the engine never writes: {extra[:6]}")
    extra = sorted(set(os.listdir(out_dir)) - {"results.json", "hbu_summary.xlsx", "charts", "layouts"})
    t.ok(not extra, f"the output folder carries files the engine never writes: {extra[:6]}")
    if not res["complete"]:
        print("NOTE: no walk exists (RCT TABLE UNAVAILABLE): a PASS here ties out blanks only, never a price")
    for f in t.fails:
        print("FAIL", f)
    good = t.checks > 0 and not t.fails
    print(f"{t.checks} checks, {len(t.fails)} failed -> {'PASS' if good else 'FAIL'}")
    if good and not res["complete"]:
        return 2          # tied out, but there is no walk to quote (RCT TABLE UNAVAILABLE)
    return 0 if good else 1


if __name__ == "__main__":   # pragma: no cover
    sys.exit("run as: python -m hbu tieout --deal deal.json --out DIR")
