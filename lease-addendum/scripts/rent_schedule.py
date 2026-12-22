#!/usr/bin/env python3
"""
rent_schedule.py -- reads and verifies the rent schedule in an ORA lease addendum.
Used by addendum_qc.py checks 2 (operative clause) and 3 (arithmetic).

A DOCX is read from its real table cells (word/document.xml), so column headings decide what
each amount is. Text (a PDF, or a schedule typed as paragraphs) is read line by line.

THE RULE THAT MATTERS: a row that looks like rent and cannot be read, or a figure that cannot
be decided, is a problem with a message naming the row and what to confirm. Nothing is skipped.
Every message for such a case contains "could NOT be verified".

Not supported, and therefore blocked: two different escalation rates, simple (non-compounding)
or fixed-dollar increases that the clause does not spell out, total rows, one row covering
several lease years while a rate runs, partial-month proration, and rent tables that do not
run on from one another.
"""

import calendar
import re
import zipfile
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from xml.etree import ElementTree

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"
UNVERIFIED = "could NOT be verified"

CENT_TOL_YEAR = Decimal("0.12")   # $0.01 per month: the most a cent-rounding convention can move a year
ROW_TOL = Decimal("1.00")         # monthly x months against the row's own annual or total figure


def _cents(v):
    return v.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _dollars(v):
    return v.quantize(Decimal("1"), rounding=ROUND_HALF_UP)


# ---------------------------------------------------------------- vocabulary

_MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_name) if m}
_MONTHS.update({m.lower(): i for i, m in enumerate(calendar.month_abbr) if m})
_MONTHS["sept"] = 9
_MON = r"(?:" + "|".join(sorted(_MONTHS, key=len, reverse=True)) + r")\b\.?"
_DATE = (r"(?:" + _MON + r"\s+(?:\d{1,2}(?:st|nd|rd|th)?,?\s+)?\d{4}"
         r"|\d{1,2}/\d{1,2}/(?:\d{4}|\d{2})|\d{1,2}[/-]\d{4})(?!\d)")
DATE_RE = re.compile(_DATE, re.I)
_SEP = r"\s*(?:-|–|—|\bto\b|\bthrough\b|\bthru\b)\s*"
RANGE_RE = re.compile(rf"(?<![\d/])({_DATE}){_SEP}({_DATE})", re.I)
_NUM_WORDS = {w: i for i, w in enumerate(
    "one two three four five six seven eight nine ten".split(), 1)}
ORD_RE = re.compile(r"\b(?:year|yr\.?|LY)\s*#?\s*(\d{1,2}|" + "|".join(_NUM_WORDS) + r")\b(?!\s*[-–/]\s*\d)", re.I)
MONTHS_RE = re.compile(r"\bmonths?\s+(\d{1,3})\s*(?:-|–|—|to|through)\s*(\d{1,3})\b", re.I)
OPTION_RE = re.compile(r"\b(?:option|renewal|extension)\b", re.I)

AMOUNT_RE = re.compile(r"(\$)?\s*(\d{1,3}(?:,\d{3})+|\d+)(\.\d{2})?(?![\d.,]*\d)")
MONEY_RE = re.compile(r"\$\s*(\d{1,3}(?:,\d{3})+|\d+)(\.\d{2})?(?![\d]|[.,]\d)")
PCT_RE = re.compile(r"(\d{1,2}(?:\.\d+)?)\s*(?:%|percent\b)", re.I)
ABATED_CELL_RE = re.compile(r"^(?:abated|free|free rent|no rent)$", re.I)
_UNIT_RE = re.compile(
    r"(?:\bper\b|\beach\b|/)?\s*\b(?:month(?:ly)?|mo|year(?:ly)?|yr|annum|annual(?:ly)?|"
    r"rentable|sq\.?\s*ft\.?|square\s+(?:foot|feet)|RSF|PSF|SF)\b\.?|\bper\b|[/*|]", re.I)

RENT_RE = re.compile(r"\brent(?:al)?\b", re.I)
EXPENSE_RE = re.compile(
    r"\b(?:operating|expenses?|CAM|common\s+area|tax(?:es)?|insurance|proportionate|share|"
    r"utilit(?:y|ies)|additional\s+rent|interest|late|default|overdue|holdover|holding\s+over|"
    r"fees?|commissions?|deposits?|allowances?)\b", re.I)
PENALTY_RE = re.compile(r"interest|late|default|overdue|hold", re.I)
SENTENCE_RE = re.compile(r"(?<=[.;!?])\s+")
CLAUSE_RE = re.compile(r";|,\s*(?:and|but|while|provided)\b|\bbut\b", re.I)
_INCREASE = r"(?:escalat\w*|increas\w*|compound\w*|bump\w*|step(?:s|ped)?\b|adjust\w*)"
RATE_RES = (
    re.compile(_INCREASE + r"[^.]{0,60}?(?<![\d.])(\d{1,2}(?:\.\d+)?)\s*(?:%|percent\b)", re.I),
    re.compile(r"(?<![\d.])(\d{1,2}(?:\.\d+)?)\s*(?:%|percent\b)\)?[^.;%]{0,40}?"
               r"\b(?:escalat\w*|increas\w*|compound\w*|bump\w*|per\s+annum|per\s+year|annual(?:ly)?|"
               r"each\s+year|yearly)", re.I),
)
SIMPLE_RE = re.compile(r"\bnot?n?[- ]compound|\bnot\s+(?:be\s+)?compound|\bsimple\b", re.I)
ABATE_TEXT_RE = re.compile(r"\babat\w*|\bfree\s+rent|\brent[- ]free|\bwaive\w*|\bno\s+(?:base\s+)?rent", re.I)
FIXED_RE = re.compile(r"\bfixed\b[^.]{0,40}\b(?:steps?|amounts?)\b", re.I)
UNCHANGED_RE = re.compile(
    r"\bunchanged\b|\bunmodified\b|\bnot\s+(?:be(?:en|ing)?\s+)?(?:modified|changed|amended|altered)\b|"
    r"\b(?:remains?|continues?)\s+in\s+(?:full\s+force|effect)", re.I)
START_RE = re.compile(
    r"\b(?:commencing|beginning|starting|effective|from|period)\s+(?:on\s+|as\s+of\s+|and\s+after\s+)*("
    + _DATE + ")", re.I)
BINDING_PHRASES = (
    "in accordance with the following schedule",
    "in accordance with the schedule below",
    "in accordance with the schedule set forth",
    "as set forth in the rent schedule",
)


def _parse_date(s, end=False):
    """date, or None if it is not a real calendar date. A month with no day is its first day,
    or its last day when it ends a period."""
    s = s.strip()
    m = re.match(r"([A-Za-z]+)\.?\s+(?:(\d{1,2})(?:st|nd|rd|th)?,?\s+)?(\d{4})$", s)
    if m:
        mo, d, y = _MONTHS.get(m.group(1).lower()), m.group(2), int(m.group(3))
    else:
        p = re.split(r"[/-]", s)
        mo, d, y = int(p[0]), (p[1] if len(p) == 3 else None), int(p[-1])
        y += 2000 if y < 100 else 0
    try:
        return date(y, mo, int(d) if d else (calendar.monthrange(y, mo)[1] if end else 1))
    except (ValueError, TypeError, calendar.IllegalMonthError):
        return None


class Period:
    """kind 'date' (start, end), 'year' (lease-year number) or 'month' (month numbers a-b)."""

    def __init__(self, kind, a, b, option=False):
        self.kind, self.a, self.b, self.option = kind, a, b, option

    @property
    def months(self):
        """Whole months covered, or None for a part-month."""
        if self.kind == "year":
            return 12
        if self.kind == "month":
            return self.b - self.a + 1
        nxt = self.b + timedelta(days=1)
        return (nxt.year - self.a.year) * 12 + nxt.month - self.a.month if nxt.day == self.a.day else None

    def follows(self, prev):
        """True / False, or None when the two labels cannot be compared."""
        if self.kind != prev.kind:
            return None
        if self.kind == "date":
            return self.a == prev.b + timedelta(days=1)
        if self.kind == "year" and self.option and not prev.option:
            return self.a in (1, prev.b + 1)
        return self.a == prev.b + 1


def parse_period(text, year_column=False):
    """(Period, span) for the period named in a cell or at the head of a line, else (None, None)."""
    option = bool(OPTION_RE.search(text))
    m = RANGE_RE.search(text)
    if m:
        a, b = _parse_date(m.group(1)), _parse_date(m.group(2), end=True)
        return (Period("date", a, b, option), m.span()) if a and b and a < b else (None, None)
    m = MONTHS_RE.search(text)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        return (Period("month", a, b, option), m.span()) if 0 < a <= b else (None, None)
    m = ORD_RE.search(text)
    if m:
        n = _NUM_WORDS.get(m.group(1).lower()) or int(m.group(1))
        return Period("year", n, n, option), m.span()
    m = re.fullmatch(r"\s*((?:19|20)\d{2}|\d{1,2})\s*", text)
    if m and (year_column or len(m.group(1)) == 4):
        return Period("year", int(m.group(1)), int(m.group(1)), option), m.span()
    return None, None


def _amount(text, bare_ok):
    """Decimal for a cell that holds one amount and nothing but a unit beside it, else None."""
    text = text.strip()
    if ABATED_CELL_RE.match(text):
        return Decimal(0)
    m = AMOUNT_RE.match(text)
    if not m or not (m.group(1) or bare_ok) or _UNIT_RE.sub("", text[m.end():]).strip(" ."):
        return None
    return Decimal(m.group(2).replace(",", "") + (m.group(3) or ""))


def _role(header):
    h = header.lower()
    if re.search(r"\bpsf\b|(?:per|/)\s*(?:rentable\s+)?(?:r?sf\b|sq|square)", h):
        return "psf"
    if "%" in h or "percent" in h or re.search(r"\bincrease\b|\bescalat", h):
        return "pct"
    if re.search(r"lease\s+(?:year|period|month)|^\s*(?:period|year|term|dates?|months?|from|to|start|end)\b", h):
        return "period"
    if "annualized" in h or "annualised" in h:
        return "annualized"
    if re.search(r"\btotal\b|\bperiod\b", h):
        return "total"
    if "month" in h or "installment" in h:
        return "monthly"
    if re.search(r"\bannual|\byear|\bannum", h):
        return "annual"
    if re.search(r"\br?sf\b|square\s+feet", h):
        return "rsf"
    return "rent" if RENT_RE.search(h) else None


class Row:
    def __init__(self, label, period, amounts):
        self.label, self.period = " ".join(label.split()), period
        self.amounts = amounts          # [(role or None, Decimal)]
        self.monthly = self.year = self.psf = self.rsf = self.pct = None
        self.zero = False


# ---------------------------------------------------------------- reading

def _para_text(p):
    out = []

    def walk(el):
        for c in el:
            if c.tag in (W + "del", W + "moveFrom", W + "tbl", W + "txbxContent", FALLBACK):
                continue
            if c.tag == W + "t":
                out.append(c.text or "")
            elif c.tag == W + "tab":
                out.append("\t")
            elif c.tag in (W + "br", W + "cr"):
                out.append("\n")
            elif c.tag == W + "noBreakHyphen":
                out.append("-")
            else:
                if c.tag != W + "pPr":
                    walk(c)
    walk(p)
    return "".join(out).replace("\xa0", " ").replace("‑", "-")


def _children(el, tag, stop):
    """Descendants with `tag`, looking through wrappers (content controls, insertions) but not
    into `stop` elements."""
    for c in el:
        if c.tag == tag:
            yield c
        elif c.tag not in stop and c.tag not in (W + "del", W + "moveFrom", FALLBACK):
            yield from _children(c, tag, stop)


def _table_rows(tbl):
    rows = []
    for tr in _children(tbl, W + "tr", (W + "tbl",)):
        pr = tr.find(W + "trPr")
        if pr is not None and pr.find(W + "del") is not None:
            continue
        cells = []
        before = pr.find(W + "gridBefore") if pr is not None else None
        if before is not None:
            cells += [""] * int(before.get(W + "val", "0"))
        for tc in _children(tr, W + "tc", (W + "tbl",)):
            cells.append("\n".join(_para_text(p) for p in _children(tc, W + "p", (W + "tbl",))).strip())
            span = tc.find(f"{W}tcPr/{W}gridSpan")
            if span is not None:
                cells += [""] * (int(span.get(W + "val", "1")) - 1)
        rows.append(cells)
    return rows


def _docx_blocks(path):
    """[("p", text) | ("t", rows)] in document order, nested tables and text boxes included."""
    with zipfile.ZipFile(path) as z:
        root = ElementTree.fromstring(z.read("word/document.xml"))
    blocks = []

    def walk(el):
        for c in el:
            if c.tag in (W + "del", W + "moveFrom", FALLBACK):
                continue
            if c.tag == W + "p":
                blocks.append(("p", _para_text(c)))
                for box in c.iter(W + "txbxContent"):
                    walk(box)
            elif c.tag == W + "tbl":
                blocks.append(("t", _table_rows(c)))
                for tc in c.iter(W + "tc"):
                    for nested in tc.findall(W + "tbl"):
                        blocks.append(("t", _table_rows(nested)))
            else:
                walk(c)
    walk(root)
    return blocks


class Schedule:
    def __init__(self):
        self.tables, self.paras, self.unread = [], [], []

    @property
    def rows(self):
        return [r for t in self.tables for r in t]

    @property
    def sentences(self):
        return [s for p in self.paras for s in SENTENCE_RE.split(p)]


def _unread(sched, cells, why):
    label = " | ".join(" ".join(c.split()) for c in cells if c.strip())
    sched.unread.append(f"row '{label[:90]}' {UNVERIFIED}: {why}")


def _read_table(sched, rows, caption):
    header, data = [], []
    for cells in rows:
        has_amount = any(_amount(c, False) is not None or MONEY_RE.search(c) for c in cells)
        has_period = any(parse_period(c)[0] for c in cells if len(c.split()) <= 12)
        if not data and not has_amount and not has_period and any(_role(c) for c in cells if len(c.split()) <= 8):
            header.append(cells)
        else:
            data.append(cells)
    width = max((len(c) for c in rows), default=0)
    heads = [" ".join(h[i] for h in header if i < len(h)) for i in range(width)]
    roles = [_role(h) for h in heads]
    title = " ".join(heads) + " " + (caption if len(caption.split()) <= 25 else "")
    if EXPENSE_RE.search(title) and not RENT_RE.search(EXPENSE_RE.sub(" ", title)):
        return
    head_is_rent = bool(RENT_RE.search(title))
    parsed, held = [], []
    for cells in data:
        # Clause tables ("Base Rent | Tenant shall pay ...") hold prose, not a schedule row.
        prose = [c for c in cells if len(c.split()) > 12]
        if prose:
            _read_text(sched, "\n".join(cells), cells[0] if len(cells[0].split()) <= 12 else "")
            continue
        if not any(c.strip() for c in cells):
            continue
        period, p_at, dates = None, None, []
        for i, c in enumerate(cells):
            role = roles[i] if i < len(roles) else None
            found, _ = parse_period(c, year_column=role == "period" and "year" in heads[i].lower())
            if found and period is None and not MONEY_RE.search(c):
                period, p_at = found, {i}
            elif DATE_RE.fullmatch(c.strip()):
                dates.append(i)
        if period is None and len(dates) == 2:
            a, b = _parse_date(cells[dates[0]]), _parse_date(cells[dates[1]], end=True)
            if a and b and a < b:
                period, p_at = Period("date", a, b), set(dates)
        amounts, bad, rsf, pct = [], None, None, None
        dollar = any("$" in c for c in cells)
        for i, c in enumerate(cells):
            role = roles[i] if i < len(roles) else None
            if i in (p_at or ()) or not c.strip():
                continue
            if role == "pct" or PCT_RE.fullmatch(c.strip()):
                m = PCT_RE.search(c) or re.fullmatch(r"\s*()(?:-|–|—|n/?a|none)\s*", c, re.I)
                pct = Decimal(m.group(1)) if m and m.group(1) else None
                if not m:
                    bad = c
                continue
            value = _amount(c, role is not None or dollar)
            if role == "rsf" and value is not None:
                rsf = value
            elif value is not None and (role != "period" or "$" in c):
                amounts.append((None if role in ("rent", "period") else role, value))
            elif role in ("monthly", "annual", "annualized", "total", "psf", "rent") or re.search(r"\d", c):
                bad = c
        named_rent = bool(RENT_RE.search(" ".join(cells))) and not EXPENSE_RE.search(" ".join(cells))
        rentlike = head_is_rent or period or named_rent or len(amounts) >= 2
        if bad is None and period and amounts:
            row = Row(cells[min(p_at)], period, amounts)
            row.rsf, row.pct = rsf, pct
            parsed.append(row)
        elif rentlike and (amounts or bad or period):
            held.append((cells, f"cannot read '{bad}'" if bad else
                         "no lease period it can read; use M/YYYY - M/YYYY" if not period else "no rent amount"))
        elif head_is_rent and not any(_role(c) for c in cells):
            held.append((cells, "no lease period or amount it can read"))
    if parsed:
        sched.tables.append(parsed)
    for cells, why in held:
        _unread(sched, cells, why)


def _only_amounts(line):
    """The amounts on a line that holds nothing else (percentages and units aside), else None."""
    text = PCT_RE.sub(" ", re.sub(r"\$\s+", "$", line))
    if not line.strip() or _UNIT_RE.sub(" ", AMOUNT_RE.sub(" ", text)).strip(" ."):
        return None
    return [Decimal(m.group(2).replace(",", "") + (m.group(3) or "")) for m in AMOUNT_RE.finditer(text)]


def _line_row(line):
    """(Row, None), (None, reason) for a line that looks like rent but cannot be read, or
    (None, None) for prose."""
    text = re.sub(r"\$\s+", "$", line.strip())
    period, span = parse_period(text)
    if period and MONEY_RE.search(text[:span[0]]):
        period = None
    if period:
        head, rest = text[:span[0]], text[span[1]:]
        tokens = re.sub(r"^[\s):.\-–—]+", "", rest)
    else:
        first = MONEY_RE.search(text)
        head, tokens = (text[:first.start()], text[first.start():]) if first else (text, "")
    amounts = [Decimal(m.group(2).replace(",", "") + (m.group(3) or ""))
               for m in AMOUNT_RE.finditer(PCT_RE.sub(" ", tokens)) if m.group(1) or period]
    left = _UNIT_RE.sub(" ", AMOUNT_RE.sub(" ", PCT_RE.sub(" ", tokens)))
    words = re.findall(r"[A-Za-z]{2,}", left) + (re.findall(r"[A-Za-z]{2,}", head) if not period else [])
    if period and len(amounts) >= 2 and len(head.split()) <= 2 and words:
        return None, "unexpected text in the row"
    if not amounts or len(words) >= 4 or (period and len(head.split()) > 6):
        return None, None
    if period and not words:
        return Row(text[:span[1]], period, [(None, a) for a in amounts]), None
    if period or len(amounts) >= 2 or re.match(
            r"(?:lease\s+)?(?:years?|yr|months?)\b|option\b|stub\b|\d{1,2}[/-]\d|" + _MON, head.strip(), re.I):
        return None, "no lease period it can read; use M/YYYY - M/YYYY" if not period else "unexpected text in the row"
    return None, None


def _read_text(sched, text, label=""):
    """Rows typed as lines (one row per line, or one cell per line); everything else is prose."""
    lines = [ln.strip() for ln in text.splitlines()]
    parsed, prose, roles, i = [], [], None, 0
    held, lone = [], []

    def flush():
        if prose:
            sched.paras.append(" ".join(([label + ":"] if label else []) + prose))
            prose.clear()
    while i < len(lines):
        line = lines[i]
        if not line:
            flush()
            i += 1
            continue
        period, span = parse_period(line)
        if period and not line[span[1]:].strip(" ):") and len(line.split()) <= 12:
            j, amounts = i + 1, []
            while j < len(lines) and j <= i + 6 and not parse_period(lines[j])[0]:
                found = _only_amounts(lines[j])
                if found is None:
                    break
                amounts += [(None, a) for a in found]
                j += 1
            if amounts:
                parsed.append(Row(line, period, amounts))
                i = j
                continue
            lone.append(line)
        row, why = _line_row(line)
        if row:
            if not parsed or roles is None:
                for back in reversed([p for p in lines[max(0, i - 4):i] if p]):
                    heads = [h for h in re.split(r"\s{2,}|\t+", back) if h.strip()]
                    if len(heads) >= 2 and any(_role(h) for h in heads) and not MONEY_RE.search(back):
                        roles = [_role(h) for h in heads if _role(h) not in ("period", "pct")]
                        break
            if roles and len(roles) == len(row.amounts) and None not in roles and "rsf" not in roles:
                row.amounts = [(None if r == "rent" else r, a) for r, (_, a) in zip(roles, row.amounts)]
            parsed.append(row)
        elif why:
            held.append((line, why))
        else:
            prose.append(line)
        i += 1
    flush()
    if parsed:
        sched.tables.append(parsed)
        held += [(ln, "no rent amount") for ln in lone]
    for line, why in held:
        _unread(sched, [line], why)


def from_text(text):
    s = Schedule()
    _read_text(s, text.replace("\f", "\n"))
    return s


def from_docx(path):
    s, caption, run = Schedule(), "", []

    def flush():
        if run:
            _read_text(s, "\n\n".join(run) if not any(_line_row(r)[0] for r in run) else "\n".join(
                r if _line_row(r)[0] or _line_row(r)[1] else f"\n{r}\n" for r in run))
            run.clear()
    for kind, value in _docx_blocks(path):
        if kind == "p":
            if value.strip():
                caption = value
                run.append(value)
        else:
            flush()
            _read_table(s, value, caption)
    flush()
    return s


# ---------------------------------------------------------------- checking

def _money(v):
    return f"${v:,.2f}"


def _resolve(row, problems):
    """Works out the row's monthly rent and yearly rate and checks them against each other."""
    n, roles = row.period.months, {}
    loose = [a for r, a in row.amounts if r is None]
    for r, a in row.amounts:
        if r is not None:
            if r in roles:
                problems.append(f"row '{row.label}' {UNVERIFIED}: two '{r}' columns")
                return
            roles[r] = a

    def fits(m, a):
        return any(k and abs(m * k - a) <= ROW_TOL for k in ({12} if n is None or n == 12 else {n, 12}))
    if loose and not roles:
        loose.sort()
        if len(loose) == 1:
            if n != 12 and loose[0]:
                problems.append(f"row '{row.label}' {UNVERIFIED}: one amount for a period that is not 12 months; "
                                "head the column monthly rent or period total")
                return
            roles["monthly"] = loose[0]
        elif len(loose) == 2:
            roles["monthly"], roles["other"] = loose
        elif len(loose) == 3 and loose[0] < 200 and fits(loose[1], loose[2]):
            roles["psf"], roles["monthly"], roles["other"] = loose
        else:
            loose = [None]
    elif loose and len(loose) == 1 and "monthly" not in roles:
        roles["monthly" if "annual" in roles or "total" in roles else "other"] = loose[0]
        loose = []
    elif loose:
        loose = [None]
    if loose == [None]:
        problems.append(f"row '{row.label}' {UNVERIFIED}: head each column monthly, annual, per SF or period total")
        return
    row.psf = roles.get("psf")
    m = roles.get("monthly")
    rent = [roles[k] for k in ("monthly", "annual", "annualized", "total", "other") if k in roles]
    if not rent:                                     # per-SF only: compare the per-SF rate itself
        row.monthly, row.year, row.psf = row.psf, row.psf * 12, None
        return
    if all(v == 0 for v in rent):
        row.zero = True
        return
    yearly = roles.get("annualized")
    for key in ("annual", "total", "other"):
        if key not in roles:
            continue
        a = roles[key]
        if n is None:
            problems.append(f"row '{row.label}' {UNVERIFIED}: the period is not whole months; confirm the proration")
            return
        if m is None:
            if key == "annual" and n < 12 or key == "other" and n != 12:
                problems.append(f"row '{row.label}' {UNVERIFIED}: covers {n} months with no monthly rent; confirm "
                                "whether the figure is the period total")
                return
            k = n if key == "total" else 12
            if k == 12:
                yearly = a
            else:
                m = _cents(a / k)
            continue
        allowed = {12} if n == 12 else {n} if n < 12 or key == "total" else {12} if key == "annual" else {n, 12}
        if not any(abs(m * k - a) <= ROW_TOL for k in allowed):
            if n < 12 and abs(m * 12 - a) <= ROW_TOL:
                problems.append(f"row '{row.label}' covers {n} months but shows a full 12-month figure "
                                f"{_money(a)}; the rent for the period is {_money(m * n)}")
            else:
                k = min(allowed)
                problems.append(f"row '{row.label}': {_money(m)} a month x {k} is {_money(m * k)}, "
                                f"not {_money(a)}")
            return
        if n == 12:
            yearly = a
    if m is not None and "annualized" in roles and abs(m * 12 - roles["annualized"]) > ROW_TOL:
        problems.append(f"row '{row.label}': {_money(m)} a month x 12 is not {_money(roles['annualized'])}")
        return
    row.monthly, row.year = m, yearly if yearly is not None else m * 12


def _rent_sentence(s):
    return bool(RENT_RE.search(EXPENSE_RE.sub(" ", s)))


def _rates(sched):
    """(rates, unclear, start): the percentages that escalate RENT, any percentage whose subject
    cannot be decided, and the date the first increase takes effect when the clause gives one."""
    rates, unclear, start = [], [], None
    for para in sched.paras:
        pos = 0
        for s in SENTENCE_RE.split(para):
            at = para.find(s, pos)
            pos = at + len(s)
            found = {m.start(1): m for rx in RATE_RES for m in rx.finditer(s)}
            for i, m in sorted(found.items()):
                rate = Decimal(m.group(1))
                before = para[:at + i]
                rent = max((x.start() for x in RENT_RE.finditer(before)
                            if not re.search(r"additional\s+$", before[:x.start()], re.I)), default=-1)
                other = max((x.start() for x in EXPENSE_RE.finditer(before)), default=-1)
                if rent < 0 and other < 0:
                    after = s[i:]
                    r, o = RENT_RE.search(after), EXPENSE_RE.search(after)
                    if r and (not o or r.start() < o.start()):
                        rates.append(rate)
                    continue
                clause_from = max((x.end() for x in CLAUSE_RE.finditer(s[:i])), default=0)
                if rent > other:
                    rates.append(rate)
                    dates = [d for d in START_RE.finditer(s) if re.match(r"beginning|starting", d.group(0), re.I)]
                    if dates:
                        start = _parse_date(dates[-1].group(1))
                elif rent >= at + clause_from and not (
                        PENALTY_RE.match(para, other) and not re.search(r"increas|escalat", s, re.I)):
                    unclear.append(m.group(0))
    return sorted(set(rates)), unclear, start


def _stated(sched, row, first_full):
    """True if a rent sentence states this row's rent and ties it to this row (its start month,
    its lease year, the option, or being the first full row after an interim one)."""
    for s in sched.sentences:
        if not _rent_sentence(s) or re.search(r"\bdeposit|\ballowance", s, re.I):
            continue
        amounts = {Decimal(m.group(1).replace(",", "") + (m.group(2) or "")) for m in MONEY_RE.finditer(s)}
        if not amounts & {row.monthly, row.year}:
            continue
        p = row.period
        months = {(d.year, d.month) for d in map(_parse_date, DATE_RE.findall(s)) if d}
        if (first_full or p.option and OPTION_RE.search(s)
                or p.kind == "date" and (p.a.year, p.a.month) in months
                or p.kind == "year" and any((_NUM_WORDS.get(g.lower()) or g) in (p.a, str(p.a))
                                            for g in ORD_RE.findall(s))):
            return True
    return False


def _clause_mismatch(sched, row):
    """The amounts a rent sentence gives for a start date that is this row's start, if none match."""
    if row.period.kind != "date" or row.monthly is None and row.year is None:
        return None
    for s in sched.sentences:
        if not _rent_sentence(s) or re.search(r"\bdeposit|\ballowance|\babat", s, re.I):
            continue
        if not any(_parse_date(m.group(1)) == row.period.a for m in START_RE.finditer(s)):
            continue
        amounts = [Decimal(m.group(1).replace(",", "") + (m.group(2) or "")) for m in MONEY_RE.finditer(s)
                   if not re.match(r"\s*(?:per|/)\s*(?:rentable\s+)?(?:r?sf|sq)", s[m.end():], re.I)]
        targets = [v for v in (row.monthly, row.year) if v is not None]
        if amounts and not any(abs(a - v) <= Decimal("0.01") for a in amounts for v in targets):
            return amounts[0]
    return None


def _step_ok(prev, row, rate, rsf):
    step, expected = 1 + rate, [_cents(prev.year * (1 + rate)), _dollars(prev.year * (1 + rate))]
    if prev.monthly is not None:
        expected += [_cents(prev.monthly * step) * 12, _dollars(prev.monthly * step) * 12]
    if rsf:
        expected.append(_cents(_cents(prev.year / rsf) * step) * rsf)
    return any(abs(row.year - e) <= CENT_TOL_YEAR for e in expected), expected


def _check_psf(sched, rows, problems):
    """The per-SF column must imply one floor area. Returns it when the text states it."""
    rows = [r for r in rows if r.psf]
    if not rows:
        return None
    half = Decimal("0.005")
    stated = {r.rsf for r in rows if r.rsf}
    if not stated:
        for m in re.finditer(r"(?<![\d,$])(\d{1,3}(?:,\d{3})+|\d{3,7})\s*(?:rentable\s+)?(?:square\s+feet|RSF|SF)\b",
                             " ".join(sched.paras), re.I):
            stated.add(Decimal(m.group(1).replace(",", "")))
    spans = []
    for basis in ("year", "monthly"):
        vals = [(getattr(r, basis), r.psf) for r in rows]
        if any(v is None for v, _ in vals):
            continue
        lo = max((v - 1) / (p + half) for v, p in vals)
        hi = min((v + 1) / (p - half) for v, p in vals)
        if lo <= hi:
            spans.append((lo, hi))
    if not spans:
        problems.append("per-SF column: the per-SF rates do not match the rents on one floor area; "
                        "confirm the rentable square feet")
        return None
    fit = [a for a in stated if any(lo <= a <= hi for lo, hi in spans)]
    if stated and not fit or not stated and len(rows) == 1:
        problems.append(f"per-SF column {UNVERIFIED}: confirm the Premises' rentable square feet; the rents imply about "
                        f"{spans[0][0]:,.0f}")
    return fit[0] if len(fit) == 1 else None


def arithmetic_problems(sched, text_rsf=None):
    """Every rent-schedule defect found, as messages. Empty means verified (or no schedule)."""
    if not sched.rows and not sched.unread:
        if any("rent schedule" in s.lower() and not UNCHANGED_RE.search(s) for s in sched.sentences):
            return [f"rent schedule mentioned but no rent table could be read; it {UNVERIFIED}. Add the table, or "
                    "confirm the table format by hand"]
        return []
    problems = list(sched.unread)
    rows = sched.rows
    for r in rows:
        _resolve(r, problems)
    for prev, r in zip(rows, rows[1:]):
        ok = r.period.follows(prev.period)
        if ok is None:
            problems.append(f"rows '{prev.label}' and '{r.label}' {UNVERIFIED}: give both periods as dates")
        elif not ok:
            problems.append(f"row '{r.label}' does not start where '{prev.label}' ends (gap, overlap or order); "
                            "confirm the periods")
    if any(r.year is None and not r.zero for r in rows):
        return problems
    rsf = _check_psf(sched, rows, problems)
    if rsf is None and text_rsf:
        first = next((r for r in rows if not r.zero), None)
        rsf = text_rsf(first.year) if first else None
    rates, unclear, start = _rates(sched)
    charged = [r for r in rows if not r.zero]
    if len(charged) > 1 and (len(rates) > 1 or unclear):
        what = ", ".join(f"{r}%" for r in rates) if len(rates) > 1 else f"'{unclear[0]}'"
        return problems + [f"escalation {UNVERIFIED}: confirm which rate applies to Base Rent and when ({what})"]
    text = " ".join(sched.paras)
    if len(charged) > 1 and rates and SIMPLE_RE.search(text):
        return problems + [f"escalation {UNVERIFIED}: the clause describes a non-compounding increase; check it by hand"]
    if any(r.zero for r in rows) and not ABATE_TEXT_RE.search(text):
        problems.append(f"row '{next(r for r in rows if r.zero).label}' shows no rent, but no clause abates it; "
                        "confirm the abatement")
    clause_rate = rates[0] / 100 if rates else None
    prev, since, seen = None, 0, []
    for r in rows:
        n = r.period.months or (r.period.b - r.period.a).days // 30
        if r.zero:
            since += n
            continue
        wrong = _clause_mismatch(sched, r)
        if wrong is not None:
            problems.append(f"row '{r.label}': the rent clause for that start date says {_money(wrong)}, which is not "
                            "this row's rent")
        rate = clause_rate
        if r.pct is not None and prev is not None:
            if rate is not None and r.pct / 100 not in (rate, 0):
                problems.append(f"row '{r.label}': the table says {r.pct}% but the clause says {rate * 100:.2f}%")
            rate = r.pct / 100 if rate is None else rate
        if rate and n > 12 and not (start and r.period.kind == "date" and start > r.period.b):
            problems.append(f"row '{r.label}' {UNVERIFIED}: one rent for {n} months under a stated {rate * 100:.2f}% "
                            "escalation; show one row per lease year")
        if prev is None:
            prev, since, seen = r, since + n, seen + [r.year]
            continue
        same = abs(r.year - prev.year) <= CENT_TOL_YEAR
        after_stub = len(seen) == 1 and (prev.period.months or 0) < 12
        if not same and r.year not in seen and _stated(sched, r, after_stub):
            pass                                    # a rent the clause itself states for this row
        elif rate is None:
            if not same and not FIXED_RE.search(text):
                problems.append(f"row '{r.label}' {UNVERIFIED}: rent changes from {_money(prev.year)} to "
                                f"{_money(r.year)} a year and no escalation rate was found; state the rate, or confirm "
                                "the steps are agreed fixed amounts")
        else:
            ok, expected = _step_ok(prev, r, rate, rsf)
            if start and r.period.kind == "date":
                due = r.period.a >= start and r.period.a.day == start.day and (r.period.a.month == start.month)
            else:
                due = since >= 12
            if due and not ok:
                problems.append(
                    f"row '{r.label}': annual rent {_money(r.year)} does not compound onto '{prev.label}' at the stated "
                    f"{rate * 100:.2f}% (expected {_money(expected[0])}; monthly-rounded and whole-dollar"
                    + (" and per-SF" if rsf else "") + " conventions also tried)")
            elif not due and not same and not (after_stub and ok):
                problems.append(f"row '{r.label}': rent changes to {_money(r.year)} a year before an increase is due; "
                                "confirm the start date or state the new rent in the clause")
        since = since + n if same else n
        prev = r
        seen.append(r.year)
    return problems


def clause_problems(sched, text):
    """Rows with no operative clause obliging the tenant to pay them."""
    lower = " ".join(text.split()).lower()
    mentions = any("rent schedule" in s.lower() and not UNCHANGED_RE.search(s) for s in sched.sentences)
    if not sched.rows and not sched.unread and not mentions:
        return []
    if not any(p in lower for p in BINDING_PHRASES):
        return ["no clause binds the rent schedule; say Base Rent is payable in accordance with the following schedule"]

    def starts(paras):
        out = []
        for p in paras:
            for s in SENTENCE_RE.split(p):
                if not _rent_sentence(s) or OPTION_RE.search(s) or PCT_RE.search(s) and not any(b in s.lower() for b in BINDING_PHRASES):
                    continue
                out += [(m.group(0).lower(), _parse_date(m.group(1))) for m in START_RE.finditer(s)]
        return [d for word, d in out if d and re.match(r"commencing|beginning|starting|effective|from and", word)]
    bound = [p for p in sched.paras if any(b in " ".join(p.split()).lower() for b in BINDING_PHRASES)]
    # An increase date ("Beginning on ..., Base Rent shall increase by 3%") is not the clause's start.
    found = starts([re.sub(r"\b(?:beginning|starting)\b(?=[^.]*%)", "", p, flags=re.I) for p in bound]) or starts(
        [p for p in sched.paras if p not in bound])
    if not found:
        return []
    begins, out = min(found), []
    for r in sched.rows:
        if r.period.kind != "date" or r.period.a >= begins:
            continue
        month = (r.period.a.year, r.period.a.month)
        if not any(_rent_sentence(s) and month in {(d.year, d.month) for d in map(_parse_date, DATE_RE.findall(s)) if d}
                   for s in sched.sentences):
            out.append(f"row '{r.label}' starts before the rent clause does ({begins:%B %d, %Y}); add a clause that "
                       "makes the rent for that period payable")
    return out
