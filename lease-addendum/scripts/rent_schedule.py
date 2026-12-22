#!/usr/bin/env python3
"""
rent_schedule.py -- reads and verifies the rent schedule in an ORA lease addendum.
Used by addendum_qc.py checks 2 (operative clause) and 3 (arithmetic).

A DOCX is read from its real table cells (word/document.xml), so column headings decide what
each amount is. Text (a PDF, or a schedule typed as paragraphs) is read line by line.

THE RULE THAT MATTERS: a row that looks like rent and cannot be read, or a figure that cannot
be decided, is a problem with a message naming the row and what to confirm. Every message for
such a case contains "could NOT be verified". Something that was read but not compared goes to
Schedule.notes, which the report prints without blocking.

Rents stated in sentences are read too (_statements): each amount is compared with its row, monthly
x 12 with annual, the clause start with the first row, and the last row with the termination date.
With no table, rents given by period are checked as if they were rows.

Not supported, and therefore blocked: two different escalation rates, simple (non-compounding)
or fixed-dollar increases that the clause does not spell out, an increase with no single yearly
rate, total rows, one row covering several lease years while a rate runs, partial-month proration,
open-ended or worded rows, several units in one clause, and rent tables that do not run on from one
another. Amounts written in words are not compared with their figures.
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
ABATED_CELL_RE = re.compile(r"^(?:abated|free|free rent|no rent)(?:\s*\([^)\d$]*\))?$", re.I)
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
_INCREASE = (r"(?:escalat\w*|increas\w*|compound\w*|bump\w*|step(?:s|ped)?\b|adjust\w*|"
             r"(?<![\w-])(?<!give )(?<!gives )(?:rises?|rising|go(?:es|ing)?\s+up)\b)")
RATE_RES = (
    re.compile(_INCREASE + r"[^.]{0,60}?(?<![\d.])(\d{1,2}(?:\.\d+)?)\s*(?:%|percent\b)", re.I),
    re.compile(r"(?<![\d.])(\d{1,2}(?:\.\d+)?)\s*(?:%|percent\b)\)?[^.;%]{0,40}?"
               r"\b(?:escalat\w*|increas\w*|compound\w*|bump\w*|per\s+annum|per\s+year|annual(?:ly)?|"
               r"each\s+year|yearly)", re.I),
    re.compile(r"\bmultiplied\s+by\s+(?:\(\w{1,3}\)\s*)?(\d{1,2}(?:\.\d+)?)\s*(?:%|percent\b)", re.I),
)
SIMPLE_RE = re.compile(r"\bnot?n?[- ]compound|\bnot\s+(?:be\s+)?compound|\bsimple\b", re.I)
ABATE_RE = re.compile(
    r"(?P<abat>\babat\w*)|\bfree\s+rent|\brent[- ]free|\bno\s+(?:base\s+)?rent|"
    r"(?P<waive>\bwaiv\w*[^.;]{0,60}?\brent\b|\brent\b[^.;]{0,60}?\bwaived\b)", re.I)
NOT_ABATED_RE = re.compile(r"\b(?:not|no|without|never|nor)\b[^.;]{0,25}\babat", re.I)
HOLDOVER_RE = re.compile(r"\bhold(?:s|ing)?[\s-]?over\b", re.I)
# The only wording that lets a rent the clause states differ from the stated rate without an option.
RESET_RE = re.compile(
    r"\breset|\b(?:notwithstanding|in\s+lieu\s+of|instead\s+of)\s+(?:the|any|such|an?)\s+(?:\S+\s+){0,3}?"
    r"(?:increase|escalation|escalator)s?\b", re.I)
FIXED_RE = re.compile(r"\bfixed\b[^.]{0,40}\b(?:steps|amounts|increases)\b", re.I)
UNCHANGED_RE = re.compile(
    r"\bunchanged\b|\bunmodified\b|\bnot\s+(?:be(?:en|ing)?\s+)?(?:modified|changed|amended|altered)\b|"
    r"\b(?:remains?|continues?)\s+in\s+(?:full\s+force|effect)", re.I)
START_RE = re.compile(
    r"\b(?:commencing|beginning|starting|effective|from|period)\s+(?:on\s+|as\s+of\s+|and\s+after\s+)*("
    + _DATE + ")", re.I)
# A sentence binds the schedule when it is about Base Rent, uses a payment or increase verb, and
# points at the schedule. The accepted wording is listed in SKILL.md, "Accepted binding wording".
POINTS_RE = re.compile(
    r"\b(?:in\s+accordance\s+with|according\s+to|pursuant\s+to|per|as\s+(?:set\s+forth|shown|stated|provided)\s+(?:in|on))\s+"
    r"(?:the|this)\s+(?:\w+\s+){0,4}?(?:schedule|table)\b(?![^.;]{0,40}\b(?:in|of|to)\s+the\s+(?:prime\s+|original\s+)?lease\b)",
    re.I)
# These point only at what comes next, so they count only when the table follows the paragraph.
POINTS_NEXT_RE = re.compile(r"\bas\s+(?:follows|(?:set\s+forth|shown|stated|provided)\s+below)\b", re.I)
PAY_RE = re.compile(r"\b(?:pay|pays|payable|paid)\b", re.I)
OBLIGE_RE = re.compile(r"\b(?:pay|pays|payable|paid|shall|will|is|are|increas\w*|escalat\w*)\b", re.I)
NOT_PAID_RE = re.compile(r"\bnot\s+(?:be\s+)?(?:payable|paid|pay|due)\b", re.I)

INDEX_RE = re.compile(
    r"\bCPI\b|\bconsumer\s+price|\b(?:greater|lesser|higher|lower)\s+of\b|\bmarket\s+(?:rent|rate)|"
    r"\bnot\s+(?:to\s+exceed|less\s+than|more\s+than)\b|\bat\s+least\b|\bup\s+to\b|\bat\s+(?:a|the)\s+rate\s+to\s+be\b", re.I)
GROWS_RE = re.compile(
    r"\b(?:shall|will|may|to|automatically)\s+(?:\w+\s+){0,3}?(?:increased?|escalated?|adjusted|step\s+up|(?<!give )rise|go\s+up)\b|"
    r"\b(?:increases|escalates|increasing|escalating|rises|goes\s+up)\b|\bmultiplied\s+by\b|"
    r"\b(?:subject\s+to|with|plus)\s+(?:an?\s+)?(?:annual|yearly)\s+(?:rent\s+)?(?:increase|escalation|escalator|adjustment)s?\b", re.I)
NO_GROWTH_RE = re.compile(r"\b(?:not|no|without|never)\b[^.;]{0,40}\b(?:increas|escalat|adjust)\w*", re.I)
OPTION_TEXT_RE = re.compile(r"\boptions?\b|\boptional\b", re.I)
IF_OPTION_RE = re.compile(r"\b(?:if|should|in\s+the\s+event|during|option\s+(?:term|period)|renewal\s+term)\b", re.I)
# An increase that is not one step a year from the second year: every row would be checked wrongly.
_LATER = "|".join("second third fourth fifth sixth seventh eighth ninth tenth".split())
ODD_STEP_RE = re.compile(
    r"\b(?:every|each)\s+(?:other|two|three|four|five|[2-9]|second|third|fourth|fifth)\s+(?:\(\d\)\s*)?(?:lease\s+)?"
    r"(?:years?|anniversar\w+)\b|\bbiennial|\bsemi-?annual|\bquarterly\b|"
    r"\b(?:on|with|in|after|until|day\s+of)\s+the\s+(?:(?:" + _LATER + r")\s+(?:\(\w+\)\s+)?anniversary|"
    r"(?:" + _LATER.replace("second|", "") + r")\s+(?:\(\w+\)\s+)?(?:lease\s+)?year)\b", re.I)
FALLS_RE = re.compile(r"\bdecreas\w*|\breduc(?:e|es|ed|ing)\b", re.I)
NO_FALL_RE = re.compile(r"\b(?:not|no|without|never|nor)\b[^.;]{0,60}\b(?:decreas|reduc)", re.I)
# Money that is not a rent payable, and the wording that makes a figure in the same sentence one.
NOT_RENT_RE = re.compile(
    r"\bdeposits?\b|\ballowance|\btermination\s+fee|\babate[ds]?\b|\babatement|\bfree\s+rent|\bwaive|\bindebted|\bpast[- ]due|"
    r"\bguarant|\breimburs", re.I)
RENT_PAID_RE = re.compile(r"\b(?:pay|payable)\b[^$]*\brent\b|\brent\b[^$]*\b(?:shall\s+be|is|will\s+be)\b", re.I)

# Money in a sentence: any "$" figure, well formed or not, and a bare figure that shows cents.
CLAUSE_MONEY_RE = re.compile(r"\$\s*((?:\d[\d,.]*)?\d)|(?<![\d$,./])(\d{1,3}(?:,\d{3})+\.\d{2}|\d{3,}\.\d{2})(?![\d%])")
GOOD_MONEY_RE = re.compile(r"(?:\d{1,3}(?:,\d{3})+|\d+)?(?:\.\d{2})?")
_AFTER = r"^\W{0,3}(?:dollars\b\W*)?"
_PER = r"(?:per|an?|each|every|/)\s*"
ROLE_AFTER = (
    ("psf", re.compile(_AFTER + _PER + r"(?:rentable\s+)?(?:square\s+f|sq\b|r?sf\b)", re.I)),
    ("monthly", re.compile(_AFTER + "(?:" + _PER + r"(?:calendar\s+)?(?:month|mo)\b|(?:on\s+a\s+)?monthly\b)", re.I)),
    ("annual", re.compile(_AFTER + "(?:" + _PER + r"(?:year|yr|annum)\b|annually\b|yearly\b|on\s+an\s+annual\s+basis)", re.I)),
)
ROLE_BEFORE = re.compile(
    r"(?P<monthly>\bmonthly\s+(?:\w+\s+){0,2}?(?:rent|rental|installments?|payments?|amount|rate|sum|total)\b|\binstallments?\b|\bper\s+month\b)|"
    r"(?P<annual>\bannual\s+(?:\w+\s+){0,2}?(?:rent|rental|amount|rate|sum|total)\b|\bper\s+(?:year|annum)\b|\byearly\s+(?:rent|total))",
    re.I)
# "The annual total is $12,000": a sentence that only restates the rent in the sentence before it.
FOLLOW_RE = re.compile(
    r"\W*(?:(?:the|this|that|it)\b\s*)?(?:(?:total|annual|yearly|annualized|monthly|aggregate|amount|sum|totals|equals)\b\s*){0,3}"
    r"(?:(?:is|are|equals?|of|to|(?:shall|will)\s+be)\b)?\W*", re.I)
OLD_RENT_RE = re.compile(
    r"\b(?:current(?:ly)?|existing|present(?:ly)?|previous(?:ly)?|prior|former(?:ly)?|in\s+lieu\s+of|instead\s+of|"
    r"replac\w+(?!\s+(?:with|by)\b)|increased\s+from)\b", re.I)
# After "in lieu of the existing rent," these words start the new rent.
NEW_DUTY_RE = re.compile(r"\b(?:shall|will|must|agrees?\s+to)\b(?!\s+(?:\w+\s+)?(?:continue|remain))", re.I)
WORDS_RE = re.compile(r"\b(?:hundred|thousand|dollars?)\b[^.;$]{0,40}\(\s*\$", re.I)
REL_PCT_RE = re.compile(
    r"\b1([0-2]\d(?:\.\d+)?)\s*(?:%|percent\b)\)?\s+of\s+"
    r"(?=[^.;]{0,80}?\b(?:prior|preceding|previous)\b[^.;]{0,30}?\b(?:year|rent)\b)", re.I)
_WORD_ORD = {w: i for i, w in enumerate(
    "first second third fourth fifth sixth seventh eighth ninth tenth".split(), 1)}
WORD_YEAR_RE = re.compile(r"\b(" + "|".join(_WORD_ORD) + r")\s+(?:lease\s+)?year\b", re.I)
SPAN_RE = re.compile(
    rf"({_DATE})\s*,?\s*(?:-|–|—|(?:and\s+)?(?:continuing\s+)?(?:to|through|thru|until)\b|"
    rf"(?:and\s+)?(?:ending|terminating|expiring)(?:\s+on)?\b)\s*({_DATE})", re.I)
FROM_RE = re.compile(
    r"\b(?:commencing|beginning|starting|effective|from|period|on)\s+(?:on\s+|as\s+of\s+|and\s+after\s+)*(" + _DATE + ")", re.I)
VERB_RE = re.compile(
    r"(?P<up>\b(?:shall|will|to|automatically|be)\s+(?:\w+\s+){0,2}?(?:(?:increase|escalate|adjust)(?:d|ed)?|rise|go\s+up)\b|"
    r"\b(?:increases|escalates|rises|goes\s+up)\b)|"
    r"(?P<pay>\b(?:pay|payable|paid|be|is|equals?|totals?|continue)\b)", re.I)

TERM_RES = (
    re.compile(r"\b(?:terminat\w*|expir\w*)\b(?P<gap>[^.;$\d]{0,45}?)(?P<date>" + _DATE + ")", re.I),
    re.compile(r"\bextend\w*\b[^.;]{0,160}?\b(?:through|to|until|ending(?:\s+on)?)\s+(?P<end>" + _DATE + ")", re.I),
)
OLD_TERM_RE = re.compile(
    r"\b(?:otherwise|scheduled|currently|existing|original(?:ly)?|prior\s+to|previously|was|were|whereas|before|notice)\b", re.I)

_SMALL = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen".split())}
_PART = {"half": "0.5", "quarter": "0.25", "quarters": "0.75"}
WORD_PCT_RE = re.compile(
    r"\b(" + "|".join(_SMALL) + r")(?:\s+and\s+(?:(?:one|a)[\s-]+(half|quarter)|three[\s-]+(quarters)))?\s+per\s?cent\b", re.I)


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
        self.off = Decimal(0)           # monthly x months against the row's own total, when accepted
        self.grows = False              # a prose rent whose own sentence also gives its yearly increase
        self.shows_year = any(r in ("annual", "annualized", "total") for r, _ in amounts) or len(amounts) > 1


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
        self.at = []            # for each table, how many paragraphs came before it
        self.asides = []        # titles and notes inside a rent table: checked, but they bind nobody
        self.doubtful = []      # tables under a cost title: cost if a rent table exists, else unknown
        self.notes = []         # messages that do not block

    def add(self, rows, at=None):
        self.tables.append(rows)
        self.at.append(len(self.paras) if at is None else at)

    @property
    def rows(self):
        return [r for t in self.tables for r in t]

    @property
    def sentences(self):
        return [s for p in self.paras for s in SENTENCE_RE.split(p)]


def _unread(sched, cells, why):
    label = " | ".join(" ".join(c.split()) for c in cells if c.strip())
    sched.unread.append(f"row '{label[:90]}' {UNVERIFIED}: {why}")


def _filled(cells):
    return [c for c in cells if c.strip()]


def _is_header(cells):
    return (sum(bool(_role(c)) for c in cells if len(c.split()) <= 8) >= 2
            and not any(re.search(r"\d", c) for c in cells))


def _cost_title(caption):
    """A bare heading that names a cost ("Estimated Operating Costs"). A sentence is not one."""
    return bool(EXPENSE_RE.search(caption) and not RENT_RE.search(EXPENSE_RE.sub(" ", caption)) and len(caption.split()) <= 10
                and not re.search(r"[.:;]\s*$|\b(?:is|are|shall|will|remains?|unchanged|with|pays?)\b", caption, re.I))


def _read_table(sched, rows, caption):
    # Merged title rows above the headings ("RENT SCHEDULE", the premises and tenant line).
    lead = 0
    while lead < len(rows) and len(rows[lead]) > 1 and len(_filled(rows[lead])) == 1:
        lead += 1
    if lead and lead < len(rows) and _is_header(rows[lead]):
        titles = [_filled(r)[0] for r in rows[:lead]]
        sched.asides += titles
        caption, rows = titles[0], rows[lead:]
    header, data = [], []
    for cells in rows:
        if header and cells == header[0]:            # headings repeated after a page break
            continue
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
    named = " ".join(heads)
    # A table is set aside only when its own headings, or a bare heading above it, name a cost. A
    # sentence that merely mentions one ("Insurance: unchanged.") does not say what the table is.
    cost_heads = EXPENSE_RE.search(named) and not RENT_RE.search(EXPENSE_RE.sub(" ", named))
    if cost_heads or _cost_title(caption) and not RENT_RE.search(named):
        if any(MONEY_RE.search(c) for r in data for c in r) and any(parse_period(c, True)[0] for r in data for c in r):
            sched.doubtful.append(" | ".join(_filled(heads)) or caption)
        return
    head_is_rent = bool(RENT_RE.search(EXPENSE_RE.sub(" ", title)))
    option = bool(OPTION_TEXT_RE.search(named))
    parsed, held = [], []
    for cells in data:
        only = _filled(cells)
        if len(cells) > 1 and len(only) == 1 and header and _is_header(header[-1]) and (len(only[0].split()) > 12 or not re.search(r"\d", only[0])):
            sched.asides.append(only[0])             # a note or subheading across the table
            option = option or bool(OPTION_TEXT_RE.search(only[0])) and len(only[0].split()) <= 12
            continue
        # Clause tables ("Base Rent | Tenant shall pay ...") hold prose, not a schedule row.
        prose = [c for c in cells if len(c.split()) > 12]
        if prose and header and _is_header(header[-1]) and len(only) > 1 and (head_is_rent or parsed) and not any(
                MONEY_RE.search(c) for c in prose):
            held.append((cells, "the row is worded, not a period and amounts; check it by hand"))
            continue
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
            period.option = period.option or option
            row = Row(cells[min(p_at)], period, amounts)
            row.rsf, row.pct = rsf, pct
            parsed.append(row)
        elif rentlike and (amounts or bad or period):
            held.append((cells, f"cannot read '{bad}'" if bad else
                         "no lease period it can read; use M/YYYY - M/YYYY" if not period else "no rent amount"))
        elif head_is_rent and not any(_role(c) for c in cells):
            held.append((cells, "no lease period or amount it can read"))
    if parsed:
        sched.add(parsed)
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
    # A sentence about a period ("Effective ... through ..., the Base Rent shall be ...") is prose; its
    # amounts are checked as a clause, not as a row.
    if period and words and (re.search(r"\b(?:shall|will|is|are)\b", tokens, re.I)
                             or all(w.lower() in ("the", "sum", "of", "at", "rate", "amount", "rent", "base", "payable",
                                                  "and", "or", "in", "equal", "installments") for w in words)):
        return None, None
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
    held, lone, at = [], [], None

    def flush():
        if prose:
            sched.paras.append(" ".join(([label + ":"] if label else []) + prose))
            prose.clear()

    def found_row(row):
        nonlocal at
        flush()
        at = len(sched.paras) if at is None else at
        parsed.append(row)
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
                found_row(Row(line, period, amounts))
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
                row.shows_year = row.shows_year or any(r in ("annual", "total") for r in roles)
            found_row(row)
        elif why:
            held.append((line, why))
        else:
            prose.append(line)
        i += 1
    flush()
    if parsed:
        sched.add(parsed, at)
        held += [(ln, "no rent amount") for ln in lone]
    for line, why in held:
        _unread(sched, [line], why)


def _plain(text):
    """One line, with 'USD 1,500' and '1,500 dollars' written as '$1,500'."""
    text = re.sub(r"\b(?:USD\s*\$?|US\s*\$)\s*(?=\d)", "$", " ".join(text.split()))
    return re.sub(r"(?<![$\d.,/])(?<!/ )((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{2})?)\s+dollars\b", r"$\1", text, flags=re.I)


def from_text(text):
    s = Schedule()
    _read_text(s, text.replace("\f", "\n"))
    s.paras = [_plain(p) for p in s.paras]
    return s


def from_docx(path):
    s, caption, run = Schedule(), "", []

    def flush():
        # A sentence typed across two paragraphs ("... shall be paid by" / "Tenant in accordance ...").
        for i in range(len(run) - 1, 0, -1):
            if re.search(r"(?:,|\b(?:by|to|of|the|and|or|shall|be|in|at|for|with|from))\s*$", run[i - 1], re.I):
                run[i - 1:i + 1] = [run[i - 1].rstrip() + " " + run[i].lstrip()]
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
    s.paras = [_plain(p) for p in s.paras]
    for name in s.doubtful:
        if s.rows:
            s.notes.append(f"table '{name[:90]}' sits under a cost heading and was not read as rent; confirm it is not rent")
        else:
            s.unread.append(f"table '{name[:90]}' {UNVERIFIED}: it sits under a cost heading and no rent table was found; "
                            "confirm whether it is the rent schedule and head its columns Monthly Rent and Annual Rent")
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
        row.off = max(row.off, min(abs(m * k - a) for k in allowed))
        if n == 12:
            yearly = a
    if m is not None and "annualized" in roles and abs(m * 12 - roles["annualized"]) > ROW_TOL:
        problems.append(f"row '{row.label}': {_money(m)} a month x 12 is not {_money(roles['annualized'])}")
        return
    row.monthly, row.year = m, yearly if yearly is not None else m * 12


def _rent_sentence(s):
    return bool(RENT_RE.search(EXPENSE_RE.sub(" ", s)))


def _holdover(s, at):
    """True if the increase at s[at:] is a holdover charge, not a yearly step."""
    return bool(HOLDOVER_RE.search(s[:at])) and not re.search(
        r"\b(?:annual|yearly|each\s+(?:lease\s+)?year|per\s+(?:year|annum)|anniversar)", s, re.I)


def _rates(sched):
    """(rates, unclear, start): the percentages that escalate RENT, any percentage whose subject
    cannot be decided, and the date the first increase takes effect when the clause gives one."""
    rates, unclear, start = [], [], None
    for para in map(_digits, sched.paras):
        pos = 0
        for s in SENTENCE_RE.split(para):
            at = para.find(s, pos)
            pos = at + len(s)
            found = {m.start(1): m for rx in RATE_RES for m in rx.finditer(s)}
            for i, m in sorted(found.items()):
                if _holdover(s, i):
                    continue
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
                    dates = [d for d in START_RE.finditer(s) if re.match(r"beginning|starting", d.group(0), re.I)
                             or re.match(r"commencing|effective", d.group(0), re.I) and _growth_date(s, d.start(), d.end())]
                    if dates:
                        start = _parse_date(dates[-1].group(1))
                elif rent >= at + clause_from and not (
                        PENALTY_RE.match(para, other) and not re.search(r"increas|escalat", s, re.I)):
                    unclear.append(m.group(0))
    return sorted(set(rates)), unclear, start


def _option_rate_only(sched):
    """True if every rate the document states is for an option term, so none governs the base rows."""
    keep, terms = Schedule(), _option_terms(sched.paras)
    keep.paras = [" ".join(s for s, option in _sents(p, terms) if not (option and IF_OPTION_RE.search(s))) for p in sched.paras]
    return not _rates(keep)[0]


def _option_terms(paras):
    """Terms an option sentence defines, such as (the "Renewal Term")."""
    return {t for p in paras for s in SENTENCE_RE.split(p) if OPTION_TEXT_RE.search(s)
            for t in re.findall(r"[\"\u201c]([^\"\u201c\u201d]{3,30}\bTerm)[\"\u201d]", s)}


def _sents(para, terms=()):
    """[(sentence, True if it is about an option term)]. Once a paragraph grants an option to renew or
    extend, its later sentences about the renewal or extension term belong to the option, as does
    any sentence that uses a term the option defines."""
    out, granted = [], False
    for s in SENTENCE_RE.split(para):
        own = bool(OPTION_TEXT_RE.search(s)) or any(t in s for t in terms)
        out.append((s, own or granted and bool(re.search(r"\brenewal|\bextension\s+term|\bextended\s+term", s, re.I))))
        granted = granted or own and bool(re.search(r"\boptions?\b[^.;]{0,30}\b(?:renew|extend)", s, re.I))
    return out


def _about(text):
    """'rent', 'cost' or None: what the last subject named in `text` is."""
    text = re.sub(r",?\s*\b(?:exclusive\s+of|excluding|net\s+of|not\s+including)\s+[^,.;$]*,?", " ", text, flags=re.I)
    text = re.sub(r"(\brent\b),?\s+(?:plus|together\s+with|along\s+with)\s+[^,.;$]*,", r"\1 ", text, flags=re.I)
    text = re.sub(r"\bin\s+addition\s+to\s+(?:\w+\s+){0,3}?rent\b|\ban?\s+additional\b(?!\s+rent)", " fees ", text, flags=re.I)
    rent = max((m.start() for m in RENT_RE.finditer(text)
                if not re.search(r"additional\s+$", text[:m.start()], re.I)), default=-1)
    cost = max((m.start() for m in EXPENSE_RE.finditer(text)), default=-1)
    return None if rent == cost == -1 else "rent" if rent > cost else "cost"


def _growth_date(s, a, b):
    """True if the date at s[a:b] is when rent goes up, not when a rent starts."""
    if re.match(r"\W{0,3}(?:increasing|escalating)\b", s[b:], re.I):
        return True
    after = VERB_RE.search(s, b)
    if after:
        return after.lastgroup == "up"
    back = [m.lastgroup for m in VERB_RE.finditer(s[:a])]
    return bool(back) and back[-1] == "up"


class Stated:
    """One rent stated in a sentence: its amounts and the period it is for, as far as given."""

    def __init__(self, sentence, option=False):
        self.sentence, self.option = sentence, option
        self.start = self.end = self.ordinal = self.months = None
        self.amounts, self.bad = [], []
        self.grows = bool(GROWS_RE.search(sentence))

    def get(self, role):
        return next((v for r, v in self.amounts if r == role), None)

    @property
    def dated(self):
        return self.start is not None or self.ordinal is not None or self.months is not None

    @property
    def label(self):
        return (f"{self.start:%B %d, %Y}" if self.start else f"Lease Year {self.ordinal}" if self.ordinal
                else f"Months {self.months[0]}-{self.months[1]}" if self.months else "no period given")


def _markers(s):
    """[(position, {start, end, ordinal, months})] and any date that is not a real date."""
    out, bad, taken = [], [], []
    for m in SPAN_RE.finditer(s):
        a, b = _parse_date(m.group(1)), _parse_date(m.group(2), end=True)
        bad += [g for g, d in ((m.group(1), a), (m.group(2), b)) if d is None]
        taken.append(m.span())
        out.append((m.start(), {"start": a, "end": b}))
    for m in FROM_RE.finditer(s):
        if any(x <= m.start(1) < y for x, y in taken) or _growth_date(s, m.start(), m.end()):
            continue
        d = _parse_date(m.group(1))
        bad += [m.group(1)] if d is None else []
        out.append((m.start(), {"start": d}))
    for rx in (ORD_RE, WORD_YEAR_RE):
        for m in rx.finditer(s):
            if not _growth_date(s, m.start(), m.end()):
                g = m.group(1).lower()
                out.append((m.start(), {"ordinal": _NUM_WORDS.get(g) or _WORD_ORD.get(g) or int(g)}))
    out += [(m.start(), {"months": (int(m.group(1)), int(m.group(2)))}) for m in MONTHS_RE.finditer(s)]
    return sorted(out, key=lambda x: x[0]), bad


def _not_rent(s, a):
    """True if the amount at s[a:] is a deposit, an allowance, a guaranty cap, a reimbursement, or an
    abated or past-due sum."""
    words = list(NOT_RENT_RE.finditer(s))
    before = [w for w in words if w.end() <= a]
    if before:
        return not RENT_PAID_RE.search(s[before[-1].end():a])
    after = [w for w in words if not re.match("deposit|allowance|termination", w.group(0), re.I)]
    return bool(after) and not RENT_PAID_RE.search(s[:a])


def _replaced(before):
    """True if the amount after `before` is the rent being replaced, not the new one."""
    old = list(OLD_RENT_RE.finditer(before))
    return bool(old) and not NEW_DUTY_RE.search(before[old[-1].end():])


def _read_sentence(s, option, inherited, follows=False):
    found = [m for m in CLAUSE_MONEY_RE.finditer(s) if not _not_rent(s, m.start())]
    if not found:
        return []
    markers, bad_dates = _markers(s)
    groups, last = [], 0                    # [Stated, first amount start, last amount end]
    for m in found:
        before, after = s[last:m.start()], s[m.end():]
        period_between = any(last <= p < m.start() for p, _ in markers)
        last = m.end()
        about = _about(s[:m.start()])
        if about is None and follows and FOLLOW_RE.fullmatch(s[:m.start()]):
            about = "rent"
        elif about is None:
            r, c = RENT_RE.search(after), EXPENSE_RE.search(after)
            about = "rent" if r and (not c or r.start() < c.start()) or not r and not c and inherited and (
                markers or re.match(r"\W*(?:the\s+)?(?:monthly|annual|equal)\s+(?:installment|payment)", s, re.I)) else None
        if about != "rent" or m.group(2) and re.match(r"\s*(?:rentable\s+)?(?:square|r?sf\b)", after, re.I):
            continue
        up = [x for x in re.finditer(_INCREASE, before, re.I)]
        if up and not re.search(r"\b(?:to|be|is|equals?|totals?|pay|at)\b", before[up[-1].end():], re.I):
            continue                        # a dollar increment, not a rent; _vague() reports it
        if not markers and (_replaced(before[-80:]) or re.match(r"\W*(?:\w+\s+){0,2}increased\s+by", after, re.I)):
            continue                        # the rent being replaced
        raw = m.group(1) or m.group(2)
        role = next((name for name, rx in ROLE_AFTER if rx.match(after)), None)
        if role is None:
            words = [x.lastgroup for x in ROLE_BEFORE.finditer(before.rsplit(":", 1)[-1])]
            role = words[-1] if words else "unknown"
        value = Decimal(raw.replace(",", "")) if GOOD_MONEY_RE.fullmatch(raw) else None
        if not groups or role in [r for r, _ in groups[-1][0].amounts] and (period_between or groups[-1][0].get(role) != value):
            groups.append([Stated(s, option), m.start(), m.end()])
        g = groups[-1]
        g[2] = m.end()
        if value is None:
            g[0].bad.append(m.group(0))
        else:
            g[0].amounts.append((role, value))
    leading = groups and any(p < groups[0][1] for p, _ in markers)
    for i, (st, a, b) in enumerate(groups):
        lo, hi = ((groups[i - 1][2] if i else 0, a) if leading else (b, groups[i + 1][1] if i + 1 < len(groups) else len(s)))
        for _, mark in [x for x in markers if lo <= x[0] < hi][:: 1 if leading else -1]:
            for k, v in mark.items():
                setattr(st, k, v)
        if not st.dated and re.search(_INCREASE + r"[^$]*\bto\b[^$]*$", s[:a], re.I):
            # "On January 1, 2027, Base Rent shall increase by 3% to $1,030": the new rent starts that day.
            when = [_parse_date(x.group(1)) for x in FROM_RE.finditer(s[:a])]
            years = [x.group(1).lower() for rx in (ORD_RE, WORD_YEAR_RE) for x in rx.finditer(s[:a])]
            if when:
                st.start = when[-1]
            elif years:
                st.ordinal = _NUM_WORDS.get(years[0]) or _WORD_ORD.get(years[0]) or int(years[0])
        st.bad += bad_dates
        if st.get("unknown") is not None and st.get("monthly") is not None and st.get("annual") is None:
            st.amounts = [("implied" if r == "unknown" else r, v) for r, v in st.amounts]
        elif st.get("unknown") is not None and st.get("annual") is not None and st.get("monthly") is None:
            st.amounts = [("monthly" if r == "unknown" else r, v) for r, v in st.amounts]
    return [g[0] for g in groups if g[0].amounts or g[0].bad]


def _statements(paras):
    """Every rent stated in prose. A line under "... the following schedule:" that names no subject
    of its own is read as rent."""
    out, inherit, terms = [], False, _option_terms(paras)
    for para in paras:
        here, last = [], []
        for s, opt in _sents(para, terms):
            found = _read_sentence(s, opt, inherit or _rent_sentence(para), bool(last))
            first = CLAUSE_MONEY_RE.search(s)
            if last and len(found) == 1 and not found[0].dated and FOLLOW_RE.fullmatch(s[:first.start()]) and not any(
                    last[-1].get(role) is not None for role, _ in found[0].amounts):
                # "$1,000 per month. The annual total is $12,000." is one rent.
                last[-1].amounts += [("implied" if r == "unknown" else r, v) for r, v in found[0].amounts]
                last[-1].bad += found[0].bad
                continue
            here, last = here + found, found
        out += here
        inherit = para.rstrip().endswith(":") and _rent_sentence(para) or inherit and bool(here)
    return out


def _clause_math(st, problems):
    """Monthly x 12 against the annual rent inside one statement."""
    for raw in st.bad:
        problems.append(f"rent clause {UNVERIFIED}: '{raw}' is not a readable amount or date")
    m, a, implied = st.get("monthly"), st.get("annual"), st.get("implied")
    for value in (a, implied):
        if m is None or value is None or abs(m * 12 - value) <= ROW_TOL:
            continue
        n = Period("date", st.start, st.end).months if st.start and st.end else None
        if value is implied and n and abs(m * n - value) <= ROW_TOL:
            continue
        problems.append(f"rent clause: {_money(m)} a month x 12 is {_money(m * 12)}, not {_money(value)}")


def _areas(text):
    return {Decimal(m.group(1).replace(",", "")) for m in re.finditer(
        r"(?<![\d,$])(\d{1,3}(?:,\d{3})+|\d{3,7})\s*(?:rentable\s+)?(?:square\s+feet|RSF|SF)\b", text, re.I)}


def _agrees(sched, st, row, problems):
    """Every amount the clause states for this row against the row. Reports the first that differs."""
    n, ok = row.period.months, True
    for role, v in st.amounts:
        if role == "psf":
            if row.psf:
                good = abs(v - row.psf) <= Decimal("0.005")
            else:
                areas = _areas(st.sentence) or _areas(" ".join(sched.paras))
                if not areas:
                    sched.notes.append(f"the clause's {_money(v)} per square foot was not compared: no floor area is stated")
                    continue
                good = any(abs(v * k - row.year) <= ROW_TOL for k in areas)
            if not good:
                problems.append(f"rent clause {UNVERIFIED}: {_money(v)} per square foot does not give the rent of row "
                                f"'{row.label}' on any floor area stated; confirm the rate and the rentable square feet")
                ok = False
            continue
        monthly = row.monthly is not None and abs(v - row.monthly) <= Decimal("0.01") or (
            row.monthly is None and abs(v * 12 - row.year) <= ROW_TOL)
        annual = abs(v - row.year) <= (CENT_TOL_YEAR if row.shows_year else ROW_TOL)
        total = row.monthly is not None and n and n < 12 and abs(v - row.monthly * n) <= ROW_TOL
        if not {"monthly": monthly, "annual": annual}.get(role, monthly or annual or total):
            when = "for that start date " if st.dated else ""
            problems.append(f"row '{row.label}': the rent clause {when}says {_money(v)}, which is not this row's rent")
            return False
    return ok


def _whole_months(a, b):
    return (b.year - a.year) * 12 + b.month - a.month if a.day == b.day else None


def _anchor(rows, sts):
    """The date the first lease-year (or month-number) row starts, from the clause, else None."""
    if not rows or rows[0].period.kind == "date":
        return rows[0].period.a if rows else None
    dates = [st.start for st in sts if st.start and not st.option
             and not (st.end and (_whole_months(st.start, st.end + timedelta(days=1)) or 12) < 12)]
    return min(dates) if dates else None


def _clause_vs_rows(sched, sts, problems):
    """Ties each stated rent to its row and compares them. Returns {id(row): statement} for the rows
    the clause states."""
    stated, rows = {}, [r for r in sched.rows if not r.zero and r.year is not None]
    base = [r for r in rows if not r.period.option]
    kind, anchor = sched.rows[0].period.kind, _anchor(sched.rows, sts)
    for st in sts:
        if not st.amounts:
            continue
        pool = [r for r in rows if r.period.option] if st.option else base
        if not pool:                                  # an option rent with no option row, or the reverse
            if st.option:
                sched.notes.append(f"the option rent in the clause ({_money(st.amounts[0][1])}) has no row in the table and was "
                                   "not compared; confirm it")
            continue
        offset = None                                 # months from the first row, for number labels
        if st.start and kind != "date" and anchor:
            offset = _whole_months(anchor, st.start)
        if kind == "date" and st.start:
            hit = [r for r in pool if r.period.a == st.start]
            if not hit and st.end and st.end < pool[0].period.a:
                continue                              # an interim period the table does not show
            if not hit:
                inside = [r for r in pool if r.period.a < st.start <= r.period.b]
                if inside and not st.option and _agrees(sched, st, inside[0], []):
                    continue
                if st.option and len(pool) and not inside:
                    hit = pool[:1]
                else:
                    problems.append(f"the rent clause states a rent from {st.label}, but no row starts then "
                                    f"(the first row starts {pool[0].period.a:%B %d, %Y}); make the clause and the table agree")
                    continue
            elif st.end and not st.grows:
                hit += [r for r in pool if r.period.a > st.start and r.period.b <= st.end]
        elif kind == "year" and st.ordinal is not None:
            hit = [r for r in pool if r.period.a == st.ordinal]
        elif kind == "year" and offset is not None:
            hit = [r for r in pool if offset % 12 == 0 and r.period.a == sched.rows[0].period.a + offset // 12]
        elif kind == "month" and (st.months or offset is not None):
            first = st.months[0] if st.months else sched.rows[0].period.a + offset
            hit = [r for r in pool if r.period.a == first]
        elif kind == "date" and st.ordinal is not None:
            full = [r for r in pool if r.period.months == 12]
            hit = full[st.ordinal - 1:st.ordinal]
        elif st.dated:
            hit = []
        else:                                         # no period: the first rent, or the first after a stub
            hit = pool[:1]
            if len(pool) > 1 and (pool[0].period.months or 0) < 12 and not _agrees(sched, st, pool[0], []):
                hit = pool[1:2]
        if not hit:
            problems.append(f"rent clause {UNVERIFIED}: it states a rent for {st.label}, which cannot be tied to a row; use "
                            "the same dates in the clause and the table")
            continue
        for r in hit:
            if _agrees(sched, st, r, problems) and any(role != "psf" for role, _ in st.amounts):
                stated[id(r)] = st
    return stated


def _prose_rows(sts, problems):
    """Rents stated by period in prose, as rows, when the document has no rent table."""
    rows, seen = [], {}
    for st in sts:
        a, m = st.get("annual") or st.get("implied"), st.get("monthly") or st.get("unknown")
        if st.option or a is None and m is None:
            continue
        key = (st.start, st.ordinal, st.months)
        if key in seen:
            (a0, m0), i = seen[key], next(i for i, r in enumerate(rows) if (r[0].start, r[0].ordinal, r[0].months) == key)
            if (a is None) != (a0 is None) and (m is None) != (m0 is None):       # annual in one sentence, monthly in the next
                year, month = a if a is not None else a0, m if m is not None else m0
                if abs(month * 12 - year) > ROW_TOL:
                    problems.append(f"rent clause: {_money(month)} a month x 12 is {_money(month * 12)}, not {_money(year)}")
                seen[key], rows[i] = (year, month), (rows[i][0], year, month)
            elif (a, m) != (a0, m0):
                problems.append(f"rent clause {UNVERIFIED}: it states two rents for {st.label}; confirm which applies")
            continue
        seen[key] = (a, m)
        rows.append((st, a, m))

    def restates(row):                               # "the total Annual Rent of ..." after a dated monthly rent
        year = row[1] if row[1] is not None else row[2] * 12
        return not row[0].dated and any(
            o[0].dated and abs((o[1] if o[1] is not None else o[2] * 12) - year) <= ROW_TOL for o in rows)
    rows = [r for r in rows if not restates(r)]
    if len(rows) < 2:
        return [_prose_row(*r) for r in rows if r[0].start and r[0].end]
    if any(not st.dated for st, _, _ in rows):
        problems.append(f"rent clause {UNVERIFIED}: it states more than one rent and gives no period for one of them; "
                        "state the dates each rent applies")
        return []
    if len({(st.start is None, st.ordinal is None) for st, _, _ in rows}) > 1:
        problems.append(f"rent clause {UNVERIFIED}: give every rent period the same way, as dates or as lease years")
        return []
    rows.sort(key=lambda r: r[0].start or date(1, 1, 1) + timedelta(days=(r[0].ordinal or r[0].months[0])))
    out = []
    for i, (st, a, m) in enumerate(rows):
        nxt = rows[i + 1][0].start if i + 1 < len(rows) and st.start else None
        out.append(_prose_row(st, a, m, nxt))
    return out


def _prose_row(st, a, m, following=None):
    if st.start:
        end = st.end or following and following - timedelta(days=1) or date(
            st.start.year + 1, st.start.month, min(st.start.day, 28)) - timedelta(days=1)
        period = Period("date", st.start, end)
    else:
        period = Period("year", st.ordinal, st.ordinal) if st.ordinal else Period("month", *st.months)
    row = Row(st.label, period, [])
    row.monthly, row.year, row.grows = m, a if a is not None else m * 12, st.grows
    return row


def _term_ends(sched):
    """The dates the document gives as the new end of the term."""
    out = set()
    terms = _option_terms(sched.paras)
    for s, option in (x for p in sched.paras for x in _sents(p, terms)):
        if option or re.match(r"\W*whereas", s, re.I):
            continue
        for m in (x for rx in TERM_RES for x in rx.finditer(s)):
            if "end" in m.re.groupindex:
                text, d = m.group(0), m.group("end")
            else:
                text, d = s[max(0, m.start() - 60):m.end("gap")], m.group("date")
                if re.search(r"\bfrom\b|\bcommission\b|\bpolic(?:y|ies)\b", text, re.I):
                    continue
            if not OLD_TERM_RE.search(text) and _parse_date(d, end=True):
                out.add(_parse_date(d, end=True))
    return out


def _term_starts(sched):
    """The date the extended term starts, as its own clause gives it: "extended from X through Y", or
    the day after "would otherwise expire on X". None unless exactly one date is found."""
    out, terms = set(), _option_terms(sched.paras)
    for s, option in (x for p in sched.paras for x in _sents(p, terms)):
        if option or not re.search(r"\bextend", s, re.I):
            continue
        for m in re.finditer(rf"\bextend\w*\b[^.;$]{{0,80}}?\bfrom\s+({_DATE})\s+(?:through|to|until)\b", s, re.I):
            out.add(_parse_date(m.group(1)))
        for m in re.finditer(rf"\botherwise\s+(?:expires?|terminates?|ends?)\s+(?:on\s+)?({_DATE})", s, re.I):
            old = _parse_date(m.group(1), end=True)
            out.add(old and old + timedelta(days=1))
    return out.pop() if len(out) == 1 else None


def _check_dates(sched, rows, sts, problems, prose=False):
    """The clause start against the first row, and the last row against the new termination date."""
    first = rows[0].period
    if first.kind == "date" and not prose and not first.option:
        early = [d for d in _pay_starts(sched) if d < first.a and not any(
            st.start == d and st.end and st.end < first.a for st in sts)]
        if early and not any("states a rent from" in p for p in problems):
            problems.append(f"the rent clause starts {min(early):%B %d, %Y} but the first row starts {first.a:%B %d, %Y}; "
                            "make the clause and the table agree")
        mid = [d for d in _pay_starts(sched) if (d.year, d.month) == (first.a.year, first.a.month) and d > first.a]
        if mid:
            problems.append(f"the rent clause starts {min(mid):%B %d, %Y} but the first row starts {first.a:%B %d, %Y}; "
                            "give the row its exact dates")
    ends = _term_ends(sched)
    for d in {_parse_date(m.group(1), end=True) for t in sched.asides
              for m in re.finditer(r"\bterm\s+(?:through|ends?|expires?)\s+(" + _DATE + ")", t, re.I)}:
        if d and ends and d not in ends:
            problems.append(f"the schedule's title says the term runs through {d:%B %d, %Y}, but the clause ends it "
                            + " and ".join(f"{e:%B %d, %Y}" for e in sorted(ends)))
    if not ends:
        sched.notes.append("no new termination date could be read, so the last rent period was not compared with it; "
                           "confirm they agree")
        return
    ends_text = " and ".join(f"{d:%B %d, %Y}" for d in sorted(ends))
    base = [r.period for r in rows if not r.period.option]
    if not base:
        if first.kind == "date" and first.a != max(ends) + timedelta(days=1):
            problems.append(f"the option rows start {first.a:%B %d, %Y}, but the term ends {ends_text}; confirm the dates")
        return
    last, anchor = base[-1], _anchor(rows, sts) or _term_starts(sched)
    if last.kind == "date":
        end = last.b
    elif anchor:
        n = (last.b - base[0].a + 1) * (12 if last.kind == "year" else 1)
        y, mo = divmod(anchor.year * 12 + anchor.month - 1 + n, 12)
        end = date(y, mo + 1, min(anchor.day, 28)) - timedelta(days=1)
    elif last.kind == "year" and last.a >= 1900 and max(ends).year - last.a not in (0, 1):
        end = date(last.a, 12, 31)
    else:
        sched.notes.append(f"the rows are numbered and no clause dates the first one, so the last row was not compared with "
                           f"the termination date ({ends_text}); confirm they agree")
        return
    if end == max(ends):
        return
    # One dated rent and "increases 3% a year after that" covers the later years. A list of periods does not.
    if prose and len(rows) == 1 and end < max(ends) and any(GROWS_RE.search(s) and _rent_sentence(s) for s in sched.sentences):
        return
    problems.append(f"the last rent period ends {end:%B %d, %Y}, but the term ends {ends_text}; make the "
                    f"{'clause' if prose else 'table'} and the termination date agree")


def _pay_starts(sched):
    """The dates from which a rent clause makes rent payable: the clause that binds the schedule,
    else any other Base Rent clause."""
    terms = _option_terms(sched.paras)

    def starts(paras):
        return [d for p in paras for s, option in _sents(p, terms) if _rent_sentence(s) and not option
                for m in START_RE.finditer(s) if re.match(r"commencing|beginning|starting|effective|from and", m.group(0), re.I)
                and not _growth_date(s, m.start(), m.end()) for d in [_parse_date(m.group(1))] if d]
    bound = [p for i, p in enumerate(sched.paras) if _binds(sched, i)]
    return starts(bound) or starts([p for p in sched.paras if p not in bound])


def _binds(sched, i):
    """True if paragraph i obliges Tenant to pay Base Rent by the schedule."""
    para, pos = sched.paras[i], 0
    next_up = any(i == at - 1 or i == at - 2 and len(sched.paras[at - 1].split()) <= 14
                  and not PAY_RE.search(sched.paras[at - 1]) for at in sched.at)
    for s in SENTENCE_RE.split(para):
        pos = para.find(s, pos) + len(s)
        if NOT_PAID_RE.search(s) or not (_rent_sentence(s) or _about(para[:pos]) == "rent"):
            continue
        if POINTS_RE.search(s) and OBLIGE_RE.search(s) or next_up and (
                POINTS_NEXT_RE.search(s) and PAY_RE.search(s) or re.search(r"\bshall\s+be\s+as\s+follows\b", s, re.I)):
            return True
    return False


def _mentions_schedule(sched):
    return any(not UNCHANGED_RE.search(s) and (
        "rent schedule" in s.lower() or _rent_sentence(s) and POINTS_RE.search(s) and OBLIGE_RE.search(s))
        for s in sched.sentences)


def _digits(text):
    """Percentages written in words, as figures: 'two and one-half percent' becomes '2.5%', and
    '103% of the prior year's rent' becomes an increase of 3%."""
    text = REL_PCT_RE.sub(lambda m: f"increased by {Decimal(m.group(1)).normalize():f}% over ", text)

    def number(m):
        part = _PART[(m.group(2) or m.group(3)).lower()] if m.group(2) or m.group(3) else "0"
        return f"{(Decimal(_SMALL[m.group(1).lower()]) + Decimal(part)).normalize():f}%"
    return WORD_PCT_RE.sub(number, text)


def _vague(sched):
    """The first Base Rent increase that gives no single number to check, else None."""
    terms = _option_terms(sched.paras)
    for para in sched.paras:
        para = _digits(para)
        for s, option in _sents(para, terms):
            falls = None if NO_FALL_RE.search(s) else FALLS_RE.search(s)
            grows = GROWS_RE.search(s) or re.search(_INCREASE, s, re.I) or falls
            if not grows or option or _holdover(s, grows.start()):
                continue
            about = _about(s[:grows.start()])
            if about == "cost" or about is None and not _rent_sentence(s):
                continue
            two = re.search(r"(\d+(?:\.\d+)?)%\s*\((\d+(?:\.\d+)?)\s*%\)", s)
            if INDEX_RE.search(s) or ODD_STEP_RE.search(s) or falls and PCT_RE.search(s) or two and Decimal(two.group(1)) != Decimal(two.group(2)):
                return " ".join(s.split())[:110]
            if (GROWS_RE.search(s) and not any(rx.search(s) for rx in RATE_RES) and not NO_GROWTH_RE.search(s)
                    and not FIXED_RE.search(s)
                    and not any(rx.search(s, grows.end()) for rx in (POINTS_RE, POINTS_NEXT_RE))
                    and not re.search(r"\bto\b[^.;]{0,80}\$", s[grows.start():], re.I)):
                return " ".join(s.split())[:110]
    return None


def _fixed_steps(sched):
    """True if a Base Rent sentence says the increases are fixed steps or amounts."""
    for s in sched.sentences:
        m = FIXED_RE.search(s)
        if m and (_about(s[:m.start()]) or ("rent" if _rent_sentence(s) else None)) == "rent":
            return True
    return False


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
    problems, sts = list(sched.unread), _statements(sched.paras)
    for st in sts:
        _clause_math(st, problems)
    rows = sched.rows
    if not rows:
        rows = [] if sched.unread else _prose_rows(sts, problems)
        if len(rows) < 2 and not problems and _mentions_schedule(sched):
            problems.append(f"rent schedule mentioned but no rent table could be read; it {UNVERIFIED}. Add the table, or "
                            "confirm the table format by hand")
        sched.notes += [f"the option rent in the clause ({_money(st.amounts[0][1])}) was not compared with the rent before it; "
                        "confirm it" for st in sts if st.option and st.amounts]
        if rows:
            _check_steps(sched, rows, problems, None, {})
            _check_dates(sched, rows, sts, problems, prose=True)
        sched.notes += _uncompared(sched, sts, []) if sts else []
        return problems
    notes = _statements(["Rent schedule:", *sched.asides])
    for st in notes:
        _clause_math(st, problems)
    for r in rows:
        _resolve(r, problems)
    sched.notes += _uncompared(sched, sts, rows)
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
    stated = _clause_vs_rows(sched, sts, problems)
    _clause_vs_rows(sched, notes, problems)
    _check_dates(sched, rows, sts, problems)
    _check_steps(sched, _with_lead(sched, rows, sts), problems, rsf, stated)
    return list(dict.fromkeys(problems))


def _with_lead(sched, rows, sts):
    """An option-only table is checked from the rent the clause states for the term before it."""
    if not all(r.period.option for r in rows) or rows[0].period.kind != "date":
        return rows
    before = [st for st in sts if st.start and st.start < rows[0].period.a and not st.option]
    lead = _prose_rows(before[-1:], [])
    if not lead and before:
        st = before[-1]
        a, m = st.get("annual") or st.get("implied"), st.get("monthly") or st.get("unknown")
        lead = [_prose_row(st, a, m, rows[0].period.a)] if a is not None or m is not None else []
    if lead and lead[0].period.months == 12:
        return lead + rows
    sched.notes.append(f"the first option rent (row '{rows[0].label}') was not compared with the rent before it; confirm it")
    return rows


def _abates_rent(s):
    """True if the sentence abates or waives rent, not a cost, a fee or a right."""
    if NOT_ABATED_RE.search(s):
        return False
    for m in ABATE_RE.finditer(s):
        if m.group("waive"):
            if not EXPENSE_RE.search(m.group(0)):
                return True
        elif not m.group("abat") or _about(s[:m.start()]) == "rent":
            return True
        elif re.match(r"\s+(?:of\s+)?(?:the\s+)?(?:(?:annual|monthly|base)\s+){0,3}rent\b", s[m.end():], re.I):
            return True
    return False


def _free_periods(s, first):
    """([(start, end) dates, end exclusive], [(from, to) month numbers from the first row], loose months):
    the periods an abatement sentence names."""
    # "October and November 2025", "October 1 through December 31, 2025": give each month its year.
    s = re.sub(rf"\b({_MON})(\s+\d{{1,2}})?(?=(?:(?:\s*(?:,|and|&|-|–|\bthrough|\bthru|\bto)\s*)+{_MON}(?:\s+\d{{1,2}})?)+,?\s+(\d{{4}})\b)",
               lambda m: f"{m.group(1)}{(m.group(2) or '') + ',' if m.group(2) else ''} {m.group(3)}", s, flags=re.I)
    day, dates, single, taken = timedelta(days=1), [], [], []
    for m in SPAN_RE.finditer(s):
        a, b = _parse_date(m.group(1)), _parse_date(m.group(2), end=True)
        taken.append(m.span())
        if a and b:
            dates.append((a, b + day))
    for m in DATE_RE.finditer(s):
        a, b = _parse_date(m.group(0)), _parse_date(m.group(0), end=True)
        if a is None or any(x <= m.start() < y for x, y in taken):
            continue
        if re.search(r"\b(?:through|until|ending(?:\s+on)?)\s*$", s[:m.start()], re.I):
            if first:
                dates.append((first, b + day))
        else:
            single.append((a, b + day, a != b))      # a whole month, or the day something starts
    spans = [(int(m.group(1)) - 1, int(m.group(2))) for m in MONTHS_RE.finditer(s)]
    for rx in (ORD_RE, WORD_YEAR_RE):
        for m in rx.finditer(s):
            g = m.group(1).lower()
            k = _NUM_WORDS.get(g) or _WORD_ORD.get(g) or int(g)
            spans.append((12 * (k - 1), 12 * k))
    count = re.search(r"\b(\d{1,2}|" + "|".join(_SMALL) + r")(?:\s*\(\d{1,2}\))?[\s-]+(?:(?:full|calendar|consecutive)\s+)*months?\b", s, re.I)
    loose = 0
    if count and len(single) < 2 and not MONTHS_RE.search(s):
        n = int(count.group(1)) if count.group(1).isdigit() else _SMALL[count.group(1).lower()]
        if single:
            y, mo = divmod(single[0][0].year * 12 + single[0][0].month - 1 + n, 12)
            dates.append((single[0][0], date(y, mo + 1, min(single[0][0].day, 28))))
        elif re.search(r"\bfirst\s*$", s[:count.start()], re.I):
            spans.append((0, n))
        else:
            loose = n
    else:
        dates += [(a, b) for a, b, whole in single if whole]
        if re.search(r"\bfirst\s+month\b", s, re.I):
            spans.append((0, 1))
    return dates, spans, loose


def _not_abated(sched, rows):
    """The rows that show no rent for a period no clause abates."""
    zero = [r for r in rows if r.zero]
    clauses = [s for s in sched.sentences if _abates_rent(s)] if zero else []
    if any(POINTS_RE.search(s) or POINTS_NEXT_RE.search(s) for s in clauses):
        return []                                     # "Base Rent is abated as shown in the schedule below"
    kind, base = rows[0].period.kind, rows[0].period.a
    anchor = _anchor(rows, _statements(sched.paras)) or _term_starts(sched)

    def month(k):                                     # the date k months after the first row starts
        y, mo = divmod(base.year * 12 + base.month - 1 + k, 12)
        return date(y, mo + 1, min(base.day, 28))
    free, loose = [], 0
    for s in clauses:
        dates, spans, n = _free_periods(s, anchor)
        loose = max(loose, n)
        if kind == "date":
            free += dates + [(month(a), month(b)) for a, b in spans]
        else:
            free += spans
            for a, b in dates if anchor else ():
                x, y = _whole_months(anchor, a), _whole_months(anchor, b)
                free += [(x, y)] if x is not None and y is not None else []
    left = []
    for r in zero:
        if kind == "date":
            at, end = r.period.a, r.period.b + timedelta(days=1)
        elif kind == "year":
            at, end = 12 * (r.period.a - base), 12 * (r.period.b - base + 1)
        else:
            at, end = r.period.a - base, r.period.b - base + 1
        for a, b in sorted(free):
            at = max(at, b) if a <= at else at
        if at < end:
            left.append(r)
    if left and loose and sum(r.period.months or 99 for r in left) <= loose:
        sched.notes.append("the abatement clause gives a number of months but no dates, so only the number was compared with the "
                           "rows that show no rent; confirm which months are abated")
        return []
    return left


def _uncompared(sched, sts, rows):
    """Notes for what was read but not compared: percentages and indexes in a rent sentence that are not
    a readable increase, amounts in words, and differences inside the tolerance."""
    out, rates, terms = [], _rates(sched)[0], _option_terms(sched.paras)
    for para in map(_digits, sched.paras):
        for s, option in _sents(para, terms):
            if option or EXPENSE_RE.search(s) or HOLDOVER_RE.search(s) or not _rent_sentence(s):
                continue
            grows = GROWS_RE.search(s) or re.search(_INCREASE, s, re.I)
            odd = [m.group(0) for m in re.finditer(r"(?<![\d.])(\d{1,3}(?:\.\d+)?)\s*(?:%|percent\b)", s, re.I)
                   if Decimal(m.group(1)) not in rates and _about(s[:m.start()]) == "rent"]
            index = re.search(r"\bCPI\b|\bconsumer\s+price", s, re.I)
            if odd or index and not grows:
                out.append(f"'{odd[0] if odd else index.group(0)}' in \"{s[:90]}\" was not read as an increase and not compared; "
                           "confirm what it does to the rent")
    if any(WORDS_RE.search(st.sentence) for st in sts):
        out.append("the rent amounts in words were not compared with their figures; read them against each other")
    for r in rows:
        if r.off > CENT_TOL_YEAR:
            out.append(f"row '{r.label}': the monthly rent and the total differ by {_money(r.off)}, inside the {_money(ROW_TOL)} "
                       "tolerance; confirm the figures")
    for st in sts:
        m, a = st.get("monthly"), st.get("annual")
        if m is not None and a is not None and CENT_TOL_YEAR < abs(m * 12 - a) <= ROW_TOL:
            out.append(f"the clause's monthly rent x 12 and annual rent differ by {_money(abs(m * 12 - a))}, inside the "
                       f"{_money(ROW_TOL)} tolerance; confirm the figures")
    return out


def _check_steps(sched, rows, problems, rsf, stated):
    """Each row against the one before it at the stated rate."""
    rates, unclear, start = _rates(sched)
    charged = [r for r in rows if not r.zero]
    several = len(charged) > 1 or any((r.period.months or 0) > 12 for r in charged)
    if len(charged) > 1 and (len(rates) > 1 or unclear):
        what = ", ".join(f"{r}%" for r in rates) if len(rates) > 1 else f"'{unclear[0]}'"
        problems.append(f"escalation {UNVERIFIED}: confirm which rate applies to Base Rent and when ({what})")
        return
    vague = _vague(sched) if several else None
    if vague:
        problems.append(f"escalation {UNVERIFIED}: '{vague}' gives no single yearly rate; state the Base Rent increase as one "
                        "number a year")
        return
    text = " ".join(sched.paras)
    if len(charged) > 1 and rates and SIMPLE_RE.search(text):
        problems.append(f"escalation {UNVERIFIED}: the clause describes a non-compounding increase; check it by hand")
        return
    problems += [f"row '{r.label}' shows no rent, but no clause abates it for that whole period; confirm the abatement and "
                 "state its dates or number of months" for r in _not_abated(sched, rows)]
    clause_rate = rates[0] / 100 if rates else None
    prev, since, seen = None, 0, []
    option_only = clause_rate is not None and _option_rate_only(sched)
    for r in rows:
        n = r.period.months or (r.period.b - r.period.a).days // 30
        if r.zero:
            since += n
            continue
        rate = None if option_only and not r.period.option else clause_rate
        if r.pct is not None and prev is not None:
            if rate is not None and r.pct / 100 not in (rate, 0):
                problems.append(f"row '{r.label}': the table says {r.pct}% but the clause says {rate * 100:.2f}%")
            rate = r.pct / 100 if rate is None else rate
        if rate and n > 12 and not r.grows and not (start and r.period.kind == "date" and start > r.period.b):
            problems.append(f"row '{r.label}' {UNVERIFIED}: one rent for {n} months under a stated {rate * 100:.2f}% "
                            "escalation; show one row per lease year")
        if prev is None:
            prev, since, seen = r, since + n, seen + [r.year]
            continue
        same = abs(r.year - prev.year) <= CENT_TOL_YEAR
        after_stub = len(seen) == 1 and (prev.period.months or 0) < 12
        if not same and r.year not in seen and id(r) in stated:
            told = stated[id(r)].sentence
            if rate and not after_stub and not _step_ok(prev, r, rate, rsf)[0] and not r.period.option and not RESET_RE.search(told):
                problems.append(f"row '{r.label}' {UNVERIFIED}: the clause states {_money(r.year)} a year for this period and also "
                                f"a {rate * 100:.2f}% increase, which would be {_money(_step_ok(prev, r, rate, rsf)[1][0])}; confirm "
                                "which governs")
            elif not after_stub and not (rate and _step_ok(prev, r, rate, rsf)[0]):
                sched.notes.append(f"row '{r.label}': the rent is a figure the clause states, not an increase at the stated "
                                   "rate; confirm the reset is agreed")
        elif rate is None:
            if not same and not _fixed_steps(sched):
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


def _clause_covers(sched):
    """True if the clause binds without pointing at the table: it states the first rent and, when the
    rent changes, one rate. Check 3 has compared every row with that rent and rate."""
    rows, quiet = sched.rows, []
    if not rows or sched.unread:
        return False
    for r in rows:
        _resolve(r, quiet)
    charged = [r for r in rows if not r.zero]
    if quiet or not charged or any(r.year is None for r in charged):
        return False
    sts = [st for st in _statements(sched.paras) if OBLIGE_RE.search(st.sentence)]
    full = [r for r in charged if (r.period.months or 0) >= 12] or charged
    ties = id(full[0]) in _clause_vs_rows(sched, sts, []) or all(r.period.option for r in rows) and any(
        st.start and not st.option for st in sts)
    rates, unclear, _ = _rates(sched)
    flat = len({r.year for r in full}) == 1
    return ties and (flat or len(rates) == 1 and not unclear and not _vague(sched))


def clause_problems(sched, text=None):
    """Rows with no operative clause obliging the tenant to pay them."""
    if not sched.rows and not sched.unread and not _mentions_schedule(sched):
        return []
    saved = list(sched.notes)
    covered = any(_binds(sched, i) for i in range(len(sched.paras))) or _clause_covers(sched)
    sched.notes = saved
    if not covered:
        return ["no clause binds the rent schedule; say Base Rent is payable in accordance with the following schedule"]
    found = _pay_starts(sched)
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
