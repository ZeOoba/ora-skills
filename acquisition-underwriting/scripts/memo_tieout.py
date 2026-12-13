#!/usr/bin/env python3
"""ORA IC Memo <-> Model Tie-Out Gate.

Deterministically ties every figure stated in an IC memo (.docx) to a cell in the
paired underwriting model (.xlsx). Read-only: it never edits either file, and it
refuses an --out/--json path that is the memo, the model, or any Office file.

Each memo figure ($, %, x, SF) is classified:
  TIED      - a model cell matches within the memo's own display rounding
  NEAR      - a model cell is within --near-pct (default 0.5%) but outside rounding
  CONFLICT  - the figure carries a metric (DSCR, NOI, cap rate ...) and the model's
              cells with that metric in their label hold a different value
  UNTIED    - no model cell supports the figure

No false pass: when the memo names a metric and the model has cells labelled with it,
ONLY those cells can tie the figure; a coincidental equal value elsewhere is a note,
never a TIED. Threshold cells (Min DSCR, Max LTV, floor, covenant, target ...) tie only
a memo figure that is itself stated as a threshold. Count and year cells (tenant count,
analysis year, hold years) never tie a $, % or x figure by value alone.

Two readers must both pass (v4.74): this file's, and the frozen v4.72 one in memo_tieout_v472.py. A figure that either
reader fails is reported as failing, so a memo that failed on v4.72 cannot pass here.

Exit codes: 0 = no CONFLICT/UNTIED (NEAR is reported, never fails) · 1 = CONFLICT/UNTIED
present · 2 = input error: missing or unreadable file, a memo with no figures, an output
path that would overwrite an input, or ANY formula cell without a cached value (a model
saved by a script; open and save it in Excel first). --allow-uncached downgrades the
last to a warning. A verified null beats an inferred null.

Usage:
  python memo_tieout.py MEMO.docx MODEL.xlsx [--out report.md] [--json report.json]
                        [--near-pct 0.5] [--ignore-pattern REGEX ...] [--allow-uncached]
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
import zipfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from xml.etree import ElementTree as ET

import memo_tieout_v472 as v472  # the frozen v4.72 reader; the gate needs both readers to pass (see both_pass)

W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

# Metric vocabulary: canonical key -> regex matched against memo context and model labels.
METRICS: dict[str, str] = {
    "dscr": r"\bdscr\b|\bdcr\b|debt service coverage|debt coverage|coverage ratio|\bcoverage\b",
    "ltv": r"\bltv\b|loan[- ]to[- ]value|\bleverage\b",
    "cap_rate": r"cap(?:italization)?\.? rate|(?<!rate )\bcap\b(?!\s*strike)",  # not an interest-rate cap
    "irr": r"\birr\b|internal rate of return",
    "noi": r"\bnoi\b|net operating income",
    "price": r"purchase price|\bprice\b|\bbid\b|offer|acquisition cost|basis",
    "equity_multiple": r"equity multiple|\bmoic\b|\bem\b",
    "cash_on_cash": r"cash[- ]on[- ]cash|\bcoc\b",
    "yield_on_cost": r"yield on cost|\byoc\b",
    "debt_yield": r"debt yield",
    "loan": r"loan amount|\bloan\b|debt proceeds|mortgage",
    "equity": r"\bequity\b",
    "rent_psf": r"\brent\b|\bnnn\b",
    "occupancy": r"occupan|vacan|leased",
    "replacement_cost": r"replacement cost",
    "sf": r"\bsf\b|square feet|sq\.? ?ft|rentable|\bnra\b|\bgla\b",
}
METRIC_RE = {k: re.compile(v, re.I) for k, v in METRICS.items()}
# Which figure kinds a metric can describe: "exit cap" next to "$2.26M" is not a cap-rate claim.
METRIC_KINDS = {
    "dscr": {"mult"}, "equity_multiple": {"mult"},
    "ltv": {"pct"}, "cap_rate": {"pct"}, "irr": {"pct"}, "cash_on_cash": {"pct"},
    "yield_on_cost": {"pct"}, "debt_yield": {"pct"}, "occupancy": {"pct"},
    "noi": {"money"}, "price": {"money"}, "loan": {"money"}, "equity": {"money"},
    "rent_psf": {"money"}, "replacement_cost": {"money"}, "sf": {"sf"},
}
# A threshold, limit or target rather than a computed result (model label or memo context).
THRESH_RE = re.compile(r"\b(?:min(?:imum)?|max(?:imum)?|floor|ceiling|covenant|hurdle|target|"
                       r"required|requirement|threshold|limit)\b", re.I)
# After the figure only an unambiguous limit word makes it a threshold ("1.25x minimum");
# "1.25x lender-underwritten" reports a result.
NEXT_THRESH_RE = re.compile(r"\s{0,2}(?:min(?:imum)?|max(?:imum)?|floor|ceiling|limit)\b", re.I)
# Area types: "rentable area of 24,500 SF" must tie a rentable-SF cell, not land area.
SF_TYPE_RE = re.compile(r"\b(rentable|building|land|site|lot|warehouse|office|mezzanine|nra|gla)\b", re.I)
# Count, period and year cells: never a $, % or x figure's support by value alone.
COUNT_RE = re.compile(r"\b(?:years?|yrs?|months?|period|count|number|units|tenants|buildings|hold|term)\b|#",
                      re.I)
# Qualifiers that split one metric into different figures ("going-in" vs "exit" cap rate).
QUALIFIERS = {
    "going_in": r"going[- ]in|\bentry\b|in[- ]place", "exit": r"\bexit\b|terminal|reversion",
    "levered": r"(?<!un)\blevered\b", "unlevered": r"\bunlevered\b", "stabilized": r"stabili[sz]ed",
    "base": r"\bbase\b", "bear": r"\bbear\b|downside", "bull": r"\bbull\b|upside",
    "pre_tax": r"pre[- ]tax", "after_tax": r"after[- ]tax|post[- ]tax",
}
QUALIFIER_RE = {k: re.compile(v, re.I) for k, v in QUALIFIERS.items()}
YEAR_TOKEN_RE = re.compile(r"\b(?:year|yr)[\s-]?(\d{1,2})\b", re.I)
ERROR_VALUES = {"#DIV/0!", "#REF!", "#VALUE!", "#N/A", "#NAME?", "#NUM!", "#NULL!"}
# A cell that stores a whole-number percent (3.0 meaning 3%) says so in its label.
PCT_LABEL_RE = re.compile(r"%|percent|\brate\b|growth|yield|vacan|occupan|escalat|\birr\b|\bltv\b|"
                          r"\bcap\b|return|margin", re.I)

FAILING = ("CONFLICT", "AMBIGUOUS", "UNTIED")  # statuses that fail the gate (exit 1)

SCALE = {"k": 1e3, "thousand": 1e3, "m": 1e6, "mm": 1e6, "million": 1e6, "b": 1e9, "billion": 1e9}

# Order matters: money before bare percent/multiple; SF last.
CLAIM_RE = re.compile(
    r"(?P<money>\$\s?(?P<mparen>\()?(?P<mnum>\d[\d,]*(?:\.\d+)?)\s*(?P<mscale>billion|million|thousand|mm|[kmb])?"
    r"(?![a-z]))"
    r"|(?P<pct>(?<![\w.])(?P<pnum>-?\d+(?:\.\d+)?)\s?%)"
    r"|(?P<mult>(?<![\w.$])(?P<xnum>\d+(?:\.\d+)?)\s?x(?![a-z])(?!\s*\d))"
    r"|(?P<sf>(?<![\w.$])(?P<snum>\d[\d,]*(?:\.\d+)?)\s?(?P<sk>k)?\s?-?\s?"
    r"(?:rsf|sf|s\.f\.|sq\.?\s?ft\.?|square feet)(?![a-z]))",
    re.I,
)
_UNIT = r"(?:%|x|/sf|[kmb]|mm|million|thousand)?"
# A figure that is one end of a range ("$9.00–$9.60", "$1.1M–$1.2M", "14–17%", "8 to 10%").
RANGE_PRE = re.compile(r"\d" + _UNIT + r"\s*[–—-]\s*\$?$|\d" + _UNIT + r"\s+to\s+\$?$", re.I)
RANGE_POST = re.compile(r"\s*[–—-]\s*\$?\d|\s+to\s+\$?\d")
BETWEEN_PRE = re.compile(r"\bbetween\b(?:(?!\.\s)[^;:]){0,30}$", re.I)  # stops at a sentence end, not a decimal point
APPROX_PRE = re.compile(r"(?:[~≈]|\bapprox(?:imately|\.)?|\babout|\broughly|\bcirca|"
                        r"\bestimated(?:\s+at)?|\best\.)\s*\$?$", re.I)


@dataclass
class Claim:
    text: str
    kind: str          # money | pct | mult | sf
    value: float       # in model units: money in $, pct as fraction, mult raw, sf raw
    half_unit: float   # display rounding half-step, in the same units as value
    context: str
    metric: str | None
    paragraph: int
    in_range: bool = False
    digits: str = ""      # the figure's numeric text as printed, for transposition checks
    approx: bool = False  # "~$100K", "estimated at 1.5x": a narrative estimate, never a CONFLICT
    threshold: bool = False  # stated as a floor/limit/target, so it may tie a threshold cell
    bound: bool = False   # metric keyword adjacent to the figure (CONFLICT is reserved for these)
    year: str | None = None  # "Year 1 DSCR": prefer cells labelled for the same year
    quals: list[str] = field(default_factory=list)  # going-in / exit / levered / stabilized ...
    sf_type: str | None = None  # rentable / land / building ... for SF figures
    held: bool = False    # a metric word right after the figure was not allowed to bind it, and nothing else did:
                          # the figure is UNTIED, never tied by value to some other cell (fail closed, v4.72 gate)


@dataclass
class Cell:
    sheet: str
    ref: str
    value: float
    is_pct_fmt: bool
    label: str


@dataclass
class Result:
    claim: Claim
    status: str
    cell: str | None = None
    cell_value: float | None = None
    cell_label: str | None = None
    note: str = ""
    candidates: list[str] = field(default_factory=list)


# ---------------------------------------------------------------- memo parsing
# ora_memo_kit prints [EST], [FORECAST], [DATA-GAP], [UNVERIFIED] and [SPECULATIVE] as a superscript letter right after
# the figure. Read as text it would join the figure ("$1,250,000E", "1.92xE"), which is then misread or skipped (v4.72).
SOURCE_MARK = re.compile(r"[EFGUS]+")
# A superscript footnote reference typed as digits or a dagger ("1.32x" + superscript "1"). Read as text it joins the
# figure ("1.32x1"), which then is not read as a figure at all (v4.73). It is left out only when it is not part of a
# number: the text before it does not end in a digit, '.' or ',', and the text after it does not start with a digit,
# '.' or ',' then a digit, '%', 'x' or '$' ("1.3" + superscript "8" + "x" stays "1.38x", never "1.3x").
FOOTNOTE_MARK = re.compile(r"[\d,*\u2020\u2021]{1,4}")


def _source_marks(p) -> set:
    """the text elements of paragraph p that hold only source markers."""
    texts = list(p.iter(f"{W_NS}t"))
    sup = set()
    for r in p.iter(f"{W_NS}r"):
        va = r.find(f"{W_NS}rPr/{W_NS}vertAlign")
        if va is not None and va.get(f"{W_NS}val") == "superscript":
            sup.update(r.iter(f"{W_NS}t"))
    marks = {t for t in texts if t in sup and SOURCE_MARK.fullmatch(t.text or "")}
    for i, t in enumerate(texts):
        if t in sup and t not in marks and FOOTNOTE_MARK.fullmatch(t.text or ""):
            prev = "".join(x.text or "" for x in texts[:i] if x not in marks)
            nxt = "".join(x.text or "" for x in texts[i + 1:] if x not in marks)
            if not re.search(r"[\d.,]$", prev) and not re.match(r"\d|[.,]\d|[%xX$]", nxt):
                marks.add(t)
    return marks


def read_docx_paragraphs(path: Path) -> list[str]:
    """Body plus footnotes/endnotes. Raises ValueError on anything that is not a readable .docx."""
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            if "word/document.xml" not in names:
                raise ValueError(f"{path.name} is not a Word document (no word/document.xml)")
            parts = ["word/document.xml"] + sorted(
                n for n in names if re.match(r"word/(footnotes|endnotes)\.xml$", n))
            paras: list[str] = []
            for part in parts:
                root = ET.fromstring(z.read(part))
                for p in root.iter(f"{W_NS}p"):
                    marks = _source_marks(p)
                    txt = "".join(
                        (t.text or "") if t.tag == f"{W_NS}t" else "\t"
                        for t in p.iter()
                        if t.tag in (f"{W_NS}t", f"{W_NS}tab") and t not in marks
                    ).strip()
                    if txt:
                        paras.append(txt)
    except zipfile.BadZipFile as e:
        raise ValueError(f"{path.name} is not a readable .docx: {e}") from e
    except ET.ParseError as e:
        raise ValueError(f"{path.name} has malformed XML: {e}") from e
    return paras


def _decimals(num: str) -> int:
    return len(num.split(".")[1]) if "." in num else 0


def _kind_of(m: re.Match) -> str:
    return next(k for k in ("money", "pct", "mult", "sf") if m.group(k))


def _qual_bind(gap: str, rest: str) -> bool:
    """A metric word after a figure also binds it across qualifier words only ("8.39% going-in cap rate", "14.1%
    levered IRR", "1.32x Year 1 DSCR"); across an opening bracket the bracket must close right after the word (v4.73)."""
    g = QUAL_GAP.fullmatch(gap)
    return bool(g) and ("(" not in g.group(1) or re.match(r"\s*\)", rest) is not None)


def _metric_for(before: str, after: str, kind: str, lead_rest: tuple[str, str] | None = None
                ) -> tuple[str | None, int, bool, str | None]:
    """(metric, chars between keyword and figure, held, qualifier gap).
    qualifier gap: the figure is bound by a metric word after qualifier words only (QUAL_GAP, v4.73), and the caller
    reads the qualifiers, year and limit words in it. That binding applies only when no metric word stands before the
    figure: in run-on text the qualifier words may open the next clause ("Year 1 DSCR 1.45x Year 3 DSCR 1.45x").
    With the same metric before it the figure keeps that reading; with a different one it fails closed, unless the
    word after the figure leads a figure of its own ("Going-in cap rate of 8.39% levered IRR of 14.1%"): then that word
    is the next figure's and the word before stands.
    lead_rest: (metric, text) when the figure just before this one bound a metric word across qualifier words, with
    the text between the end of that word and this figure. When the word before this figure is exactly that word
    ("an 8.39% going-in cap rate and a 9.0% exit cap rate", "8.39% going-in cap rate, 60% LTV"), it is the earlier
    figure's, so it neither blocks a binding after this figure nor makes a lead/trail conflict (v4.73 review round 3:
    any figure in between, of any kind, even one inside a source tag, ends that exception).
    held: a metric word sits right after the figure (only punctuation and spaces between, TRAIL_NEAR) but
    TRAIL_GAP rejects the gap, or a named metric follows later in the same sentence (_far_held, v4.73). The caller fails
    that figure closed when nothing else binds it. A metric word right after the figure, or after qualifier words only
    ("65% LTV", "14.1% levered IRR": QUAL_GAP, v4.73) wins at distance 0; else the nearest one before it. Only spaces, a hyphen or an
    opening bracket may sit between the figure and that word (TRAIL_GAP): "1.32x. DSCR of ..." starts a new
    sentence, so DSCR does not bind the figure before the full stop (v4.72 gate)."""
    trailing, held, qualified = None, False, None
    for key, rx in METRIC_RE.items():
        if kind not in METRIC_KINDS[key]:
            continue
        m = rx.search(after)
        if m and _qual_bind(after[:m.start()], after[m.end():]):
            if qualified is None or m.start() < qualified[1]:
                qualified = (key, m.start(), m.end())
            continue
        if not m or not TRAIL_NEAR.fullmatch(after[:m.start()]):
            continue
        if not _trail_ok(after[:m.start()], after[m.end():]):
            held = True
        elif trailing is None or m.start() < trailing[1]:
            trailing = (key, m.start(), m.end())
    best, dist = _leading(before, kind)
    lead_owned = bool(best and lead_rest and best == lead_rest[0]
                      and FOOTNOTE_CHARS.sub("", before[len(before) - dist:]) == lead_rest[1])
    contested = best and not lead_owned
    if trailing:
        # v4.73: "Leverage is 65% occupancy" names two metrics for one figure, one hugging each side: the memo does
        # not say which it means, so the figure fails closed rather than tie either reading.
        # A word right after the figure always binds it, even one that leads a figure of its own: _leading gives that
        # word to this figure under the two-character rule, so the next figure would be left with no metric and tie by
        # value ("Going-in cap rate of 8.39% IRR of 9.0%", round-3 fuzz).
        if contested and best != trailing[0] and dist <= BIND_DISTANCE:
            return None, 999, True, None
        return trailing[0], 0, False, None
    if qualified:
        if not contested:
            return qualified[0], 0, False, after[:qualified[1]]
        if best != qualified[0] and not _leads_own(after, qualified[2], qualified[0]):
            return None, 999, True, None   # "Leverage is 65% stabilized occupancy": fail closed
        # the same metric before the figure, or the word after it leads its own figure: the reading before stands
    far_held, far_bind = _far_scan(after, kind, best)
    if far_bind and not best:  # "1.92x, well above the equity multiple hurdle": the figure is that metric
        return far_bind, 999, held, None
    return best, dist, held or far_held or bool(far_bind), None


def _qualified_word(after: str, kind: str) -> tuple[str, int] | None:
    """(metric, end of word) of the first metric word bound across qualifier words only after a figure of this kind."""
    hit = None
    for key, rx in METRIC_RE.items():
        m = rx.search(after) if kind in METRIC_KINDS[key] else None
        if m and _qual_bind(after[:m.start()], after[m.end():]) and (hit is None or m.start() < hit[2]):
            hit = (key, m.end(), m.start())
    return hit[:2] if hit else None


def _leads_own(after: str, word_end: int, key: str) -> bool:
    """The metric word ending at word_end leads a figure of its own ("levered IRR of 14.1%")."""
    own = CLAIM_RE.search(after, word_end)
    return bool(own) and own.start() - word_end <= BIND_DISTANCE and _kind_of(own) in METRIC_KINDS[key]


def _leading(before: str, kind: str) -> tuple[str | None, int]:
    """The nearest metric word before the figure that no other figure owns, and its distance."""
    best, best_pos, best_start = None, -1, -1
    for key, rx in METRIC_RE.items():
        if kind not in METRIC_KINDS[key]:
            continue
        for m in rx.finditer(before):
            if m.end() > best_pos:
                best, best_pos, best_start = key, m.end(), m.start()
    # The keyword already belongs to another figure when one sits between it and this figure
    # ("LTV 65%, 6.0%") or a figure trails into it ("65% LTV, 6.0%"). A bare number does not
    # count: in "Year 3 DSCR of 1.40x" the year number does not steal DSCR from the figure.
    if best:
        ok = METRIC_KINDS[best]
        between = [m for m in CLAIM_RE.finditer(before[best_pos:]) if _kind_of(m) in ok]
        # Only the v4.72 two-character rule decides that an earlier figure owns the word. A figure that binds it across
        # qualifier words ("1.45x Year 1 DSCR rising to 1.92x") does NOT take it from the next figure: that left 1.92x
        # with no metric to tie by value (v4.73 review, A1-A3); here 1.92x stays a DSCR claim and is checked as one.
        trailing = [m for m in CLAIM_RE.finditer(before[:best_start])
                    if best_start - 2 <= m.end() <= best_start and _kind_of(m) in ok
                    and _trail_ok(before[m.end():best_start], before[best_pos:])   # same rule as the binding above
                    # not when that figure has the same word right before it: in "Year 1 DSCR 1.32x [EST] DSCR
                    # 1.92x" the second DSCR is the 1.92x's; v4.72 tied that 1.92x by value (v4.74 review round 5)
                    and not any(w.end() >= m.start() - BIND_DISTANCE for w in METRIC_RE[best].finditer(before[:m.start()]))]
        if between or trailing:  # only a figure of a kind the metric describes can own it
            best = None
    return best, (len(before) - best_pos if best else 999)


# v4.73: a NAMED metric later in the same sentence ("1.92x - the DSCR", "1.92x (on a DSCR basis)", "1.92x, which is
# the DSCR") also holds a % or x figure. Only the metric names (the acronyms and their spelled-out forms) count here:
# generic words like "leased", "coverage" or "leverage" sit near unrelated figures in ordinary prose and would fail
# correct memos. Ratios are where values coincide (an equity multiple of 1.92x and a DSCR of 1.92x; occupancy and LTV
# both 65%), so every name below is a % or x metric: $ and SF figures carry enough digits that an unrelated equal cell
# is rare, and "$40,000 of capex protects NOI" is ordinary prose (no NOI, price or loan here).
FAR_METRICS: dict[str, str] = {
    "dscr": r"\bdscr\b|\bdcr\b|debt service coverage", "ltv": r"\bltv\b|loan[- ]to[- ]value",
    "cap_rate": r"cap(?:italization)?\.? rate", "irr": r"\birr\b|internal rate of return",
    "equity_multiple": r"equity multiple|\bmoic\b",
    "cash_on_cash": r"cash[- ]on[- ]cash", "yield_on_cost": r"yield on cost|\byoc\b", "debt_yield": r"debt yield",
    "occupancy": r"\boccupancy\b",
}
FAR_RE = {k: re.compile(v, re.I) for k, v in FAR_METRICS.items()}
FAR_WINDOW = 48
# A full stop that ends a sentence: not a decimal point, not a one-letter abbreviation ("i.e.", "e.g.") and not a
# common abbreviation ("vs.", "approx.").
SENTENCE_END = re.compile(r"(?<!\b\w)(?<!\bvs)(?<!\bcf)(?<!\bno)(?<!\best)(?<!\bincl)(?<!\bapprox)\.(?=\s|$)|[!?]", re.I)
# A threshold word right after a named metric: "1.92x, well above the equity multiple hurdle" compares the figure
# with that metric's threshold, so the figure is that metric.
NEXT_LIMIT_RE = re.compile(r"\s+" + THRESH_RE.pattern, re.I)


def _far_scan(after: str, kind: str, metric: str | None) -> tuple[bool, str | None]:
    """(held, bind) from the first named metric (FAR_METRICS) of a kind this figure can carry, other than the metric
    already bound from before the figure, that appears later in the same sentence, within FAR_WINDOW characters and
    before any other figure. bind: that word is followed by a threshold word ("above the DSCR floor"), so the figure
    is checked as that metric. Else it is skipped when it leads a figure of its own ("1.92x and DSCR of 1.32x": that
    DSCR is the 1.32x figure's); else held: the figure is UNTIED, never tied by value."""
    span = after[:FAR_WINDOW]
    end = SENTENCE_END.search(span)
    span = span[:end.start()] if end else span
    nxt = CLAIM_RE.search(span)
    span = span[:nxt.start()] if nxt else span
    hits = sorted((m.start(), key, m) for key, rx in FAR_RE.items()
                  if kind in METRIC_KINDS[key] and key != metric for m in rx.finditer(span))
    for _, key, m in hits:
        if NEXT_LIMIT_RE.match(after, m.end()):
            return False, key
        own = CLAIM_RE.search(after, m.end())
        if own and own.start() - m.end() <= BIND_DISTANCE and _kind_of(own) in METRIC_KINDS[key]:
            continue  # the word leads its own figure
        return True, None
    return False, None


# A provenance tag written inline after a figure (format v3 keeps them as written).
# Only a bare tag or a ":" body ("[EST]", "[EST: broker]"), as in v4.72: narrower than ora_memo_kit.TAG on purpose.
# Reading "[FORECAST; lender]" or "[EST, OM]" as a tag joined the words on both sides of it, and a wrong figure that v4.72
# fails then tied by value ("Year 1 NOI: $96,432 [FORECAST; lender], price: $690,000", v4.74 round 5; Gabriel's call).
INLINE_TAG = re.compile(r"\s*\[(?:EST|FORECAST|DATA-GAP|UNVERIFIED|SPECULATIVE)(?::[^\]]*)?\]", re.I)
# Footnote markers typed as characters right after a figure ("1.32x" then a superscript one, then "- DSCR"): read as a word, they hid the metric word (v4.73).
FOOTNOTE_CHARS = re.compile(r"[\u00b9\u00b2\u00b3\u2070-\u2079\u2020\u2021]+")
# Spaces, then one optional hyphen or opening bracket ("65% LTV", "65%-LTV", "65% (LTV)"). A spaced
# dash or an en dash starts a new clause ("1.32x - DSCR of 1.32x"), so the word after it does not bind (v4.72 gate).
TRAIL_GAP = re.compile(r"\s*(?:-|\()?")
# A metric word this close after a figure (no letters or digits between) either binds it or holds it.
TRAIL_NEAR = re.compile(r"[^\w]{0,6}")
# Spaces (or an opening bracket, or an attached hyphen), then one to three qualifier words: "8.39% going-in cap rate",
# "14.1% levered IRR", "1.32x Year 1 DSCR", "65% maximum LTV" (a limit word also makes the figure a threshold
# statement). The metric word after them binds the figure (v4.73).
QUAL_GAP = re.compile(r"(\s+|\s*\(\s*|-)(?:(?:" + "|".join(QUALIFIERS.values())
                      + r"|\b(?:year|yr)[\s-]?\d{1,2}\b|\b(?:min(?:imum)?|max(?:imum)?|target|required|covenant)\b)"
                      r"[\s-]+){1,3}", re.I)
# A limit word right before the metric word that leads the figure ("Max LTV 65%", "the lender's minimum DSCR is
# 1.25x", "Target IRR: 15.0%"): the figure states the limit, not the result (v4.73 review round 3: "Max LTV 60%" tied
# the 60% LTV result cell, and the correct "Max LTV 65%" failed against it).
LIMIT_LEAD = re.compile(THRESH_RE.pattern + r"[\s-]+(?:" + "|".join(METRICS.values())
                        + r")\s*(?:of|at|is|:|=)?\s*\$?$", re.I)
# The same limit written after the metric word ("DSCR covenant 1.32x", "LTV limit of 65%"): the figure states the
# limit (v4.74 review round 5, R2: with the DSCR owned by the figure before, "covenant 1.32x" tied by value alone).
LIMIT_TRAIL = re.compile(r"(?:" + "|".join(METRICS.values()) + r")[\s-]+" + THRESH_RE.pattern
                         + r"\s*(?:of|at|is|:|=)?\s*\$?$", re.I)
# A limit word right after the metric word that binds a figure ("1.45x DSCR floor"): that figure is the limit, unless
# the limit word leads a figure of its own ("1.32x DSCR covenant 1.25x", round 5, R1) or opens the next metric's clause
# ("15.0% IRR minimum DSCR 1.25x"). Only a limit noun makes it a limit; "65% LTV max" may name the limit or the result
# with a note, so that figure is held (fails closed) rather than tied to either cell (round-5 fuzz: as a limit, a wrong
# 65% tied the Max LTV cell where v4.72 fails it).
LIMIT_AFTER = re.compile(r"[\s-]+" + THRESH_RE.pattern, re.I)
LIMIT_NOUN = re.compile(r"[\s-]+(?:floor|ceiling|covenant|hurdle|threshold|limit|requirement)\b", re.I)
NOUN_OF_METRIC = re.compile(r"(?:" + "|".join(METRICS.values()) + r")" + LIMIT_NOUN.pattern + r"[\s-]+(?:"
                            + "|".join(METRICS.values()) + r")\s*(?:of|at|is|:|=)?\s*\$?$", re.I)


def _lead_limit(text: str) -> re.Match | None:
    """LIMIT_LEAD, unless its limit word is a noun that ends the metric before it: in "1.32x DSCR floor LTV 65%" the floor
    is the DSCR's, so the 65% is a result, not a limit (v4.74 review round 5)."""
    m = LIMIT_LEAD.search(text)
    if m and NOUN_OF_METRIC.search(text[:m.end()]):
        return None
    return m


def _trail_ok(gap: str, rest: str) -> bool:
    """A metric word after a figure binds it across `gap` (TRAIL_GAP). Across an opening bracket the bracket
    must hold only the word: "65% (LTV)" binds, "1.32x (DSCR 1.32x)" does not (that bracket has its own figure)."""
    return bool(TRAIL_GAP.fullmatch(gap)) and ("(" not in gap or re.match(r"\s*\)", rest) is not None)


# A keyword this close binds the figure to its metric ("DSCR of 1.25x", "NOI: $250,000").
BIND_DISTANCE = 15


def extract_claims(paragraphs: list[str], ignore: list[re.Pattern]) -> list[Claim]:
    claims: list[Claim] = []
    carry = None   # the tail the last figure of the previous paragraph bound, when it is outside a source tag
    hands_on = False   # the last figure of the previous paragraph left its limit words to the next cell (opens_next)
    for pi, para in enumerate(paragraphs):
        carry_prev, carry = carry, None
        prev_hands_on, hands_on, last_opens = hands_on, False, False
        # Short paragraphs are usually table cells: borrow the previous cell as label context. Source tags written
        # inline (format v3: "1.32x [EST: broker]") do not count toward the length (v4.72).
        prev = paragraphs[pi - 1] if pi and len(INLINE_TAG.sub("", para)) < 30 else ""
        # (metric, end of figure, length of its qualifier tail) when the figure just before this one bound a metric
        # word across qualifier words ("8.39% going-in cap rate"); any other figure in between, even an ignored one or
        # one inside a source tag, clears it (v4.73 review round 3).
        # vis_tail: the same for the last figure outside a source tag, which is the figure the words before this one
        # are read after (tags are left out of them); only its tail is cut from this figure's qualifiers.
        prev_tail, vis_tail, first = None, None, True
        tags = [t.span() for t in INLINE_TAG.finditer(para)]
        for m in CLAIM_RE.finditer(para):
            raw = m.group(0).strip()
            s, e = m.start(), m.end()
            tagged = any(a <= s < b for a, b in tags)
            last_tagged, last_opens = tagged, False
            tail_info, prev_tail = prev_tail, None
            vis_info = vis_tail
            if not tagged:
                vis_tail = None
            lead_cell, first = first, False   # no figure before this one in the paragraph
            if any(rx.search(raw) for rx in ignore):
                continue
            # The text from the end of that tail to this figure, tags and footnote marks left out as in `after`.
            since = FOOTNOTE_CHARS.sub("", INLINE_TAG.sub("", para[tail_info[1]: s])) if tail_info else ""
            lead_rest = (tail_info[0], since[tail_info[2]:]) if tail_info and len(since) >= tail_info[2] else None
            # The words around a figure are read with inline source tags left out, so "65% [EST] LTV" binds
            # the figure to LTV as "65% LTV" does (v4.72 gate round 13).
            pre = INLINE_TAG.sub("", para[max(0, s - 120): s])
            post = FOOTNOTE_CHARS.sub("", INLINE_TAG.sub("", para[e: e + 120]))
            lead = (prev[-48:] + " / ") if prev else ""
            before = lead + pre[-48:]
            # A table cell's first figure: the previous cell may end in a figure's qualifier tail ("8.39% going-in cap
            # rate" | "60% LTV"); that word is the earlier figure's, as within one paragraph (round-3 fuzz).
            # Only when that figure did bind it: in "Year 1 DSCR 1.32x Year 3 DSCR" | "1.60x Year 5 DSCR" the 1.32x
            # kept the DSCR before it, so "Year 3 DSCR" labels the next cell (round-4 review, C1).
            if lead and lead_cell and carry_prev:
                tail2 = FOOTNOTE_CHARS.sub("", INLINE_TAG.sub("", prev[carry_prev[1]:]))
                if len(tail2) >= carry_prev[2]:
                    lead_rest = (carry_prev[0], tail2[carry_prev[2]:] + " / " + FOOTNOTE_CHARS.sub("", pre[-48:]))
            after = post  # the whole word must be read: "1.32x (equity multiple)" cut at 16 characters lost it (v4.73 R4)
            ctx = (lead + para[max(0, s - 70): e + 40]).replace("\n", " ")
            in_range = bool(RANGE_PRE.search(pre[-12:]) or RANGE_POST.match(post[:8])
                            or BETWEEN_PRE.search(pre[-40:]))
            approx = bool(APPROX_PRE.search(pre[-16:]))
            # Only a threshold word hugging the figure ("floor of 1.25x", "1.25x minimum") makes it a
            # threshold statement; "against the lender's minimum, DSCR is 1.25x" reports a result.
            threshold = bool(re.search(THRESH_RE.pattern + r"\s*(?:of|at|is|:)?\s*\$?$", pre[-24:], re.I))
            next_limit = bool(NEXT_THRESH_RE.match(post[:16]))
            # Qualifiers and area types come only from text after the previous figure, so
            # "Exit cap 8.0%; going-in cap 8.0%" does not leak "exit" into the second figure.
            own = before[-40:]
            prior = list(CLAIM_RE.finditer(own))
            own = FOOTNOTE_CHARS.sub("", own[prior[-1].end():] if prior else own)   # as `since_vis` reads it
            # "8.39% going-in cap rate and a 9.0% exit cap rate": "going-in" is the first figure's. Only when that figure
            # did bind it, and it is the figure right before this one: in "$1,150,000 bear IRR is 14.1%" the "bear" is
            # the IRR figure's own (v4.73 review N2).
            year_text = before[-30:]
            since_vis = FOOTNOTE_CHARS.sub("", INLINE_TAG.sub("", para[vis_info[1]: s])) if vis_info else ""
            tail_cut = bool(prior and vis_info and len(since_vis) >= vis_info[2] and own == since_vis)
            if tail_cut:
                n = vis_info[2]
                own = own[n:]
            quals = {k for k, rx in QUALIFIER_RE.items() if rx.search(own)}
            sf_type = SF_TYPE_RE.findall(own)
            if m.group("money"):
                num = m.group("mnum").replace(",", "")
                scale = SCALE.get((m.group("mscale") or "").lower(), 1.0)
                lead_ch = para[s - 1] if s else ""
                closes = para[e: e + 1] == ")"
                negative = ((lead_ch == "(" or m.group("mparen")) and closes) or (
                    lead_ch in ("-", "−") and not re.search(r"\d(?:%|x|mm|[kmb])?\s*$", para[: s - 1], re.I))
                val = float(num) * scale * (-1 if negative else 1)
                half = 0.5 * 10 ** (-_decimals(num)) * scale
                kind = "money"
            elif m.group("pct"):
                num = m.group("pnum")
                val = float(num) / 100
                half = 0.5 * 10 ** (-_decimals(num)) / 100
                kind = "pct"
            elif m.group("mult"):
                num = m.group("xnum")
                val = float(num)
                half = 0.5 * 10 ** (-_decimals(num))
                kind = "mult"
            else:
                num = m.group("snum").replace(",", "")
                scale = 1e3 if m.group("sk") else 1.0
                val = float(num) * scale
                half = 0.5 * 10 ** (-_decimals(num)) * scale
                kind = "sf"
            metric, dist, held, gap = ("sf", 999, False, None) if kind == "sf" else _metric_for(before, after, kind, lead_rest)
            force_hold = False   # "65% LTV max": limit or result, the memo does not say (round 5)
            # "1.25x minimum" is a limit; in "IRR 15.0% max LTV 65%" the limit word opens the next figure's clause
            # (any metric, of any kind: "IRR 15.0% minimum DSCR 1.25x")
            # or labels the next table cell, which opens with a figure ("LTV 65% max LTV" | "65%", round-4 fuzz)
            nxt = paragraphs[pi + 1] if pi + 1 < len(paragraphs) else ""
            labels_next = len(INLINE_TAG.sub("", nxt)) < 30 and bool(CLAIM_RE.match(nxt.strip()))
            opens_next = next_limit and gap is None and any(
                (q := _qualified_word(after, k)) and (_leads_own(after, q[1], q[0]) or (labels_next and not after[q[1]:].strip()))
                for k in ("money", "pct", "mult"))
            threshold = threshold or (next_limit and not opens_next)
            last_opens = opens_next
            if gap is not None:  # bound across qualifier words only: "14.1% levered IRR" is levered
                quals |= {k for k, rx in QUALIFIER_RE.items() if rx.search(gap)}
                threshold = threshold or bool(THRESH_RE.search(gap))   # "65% maximum LTV" is a limit
            elif metric and gap is None and dist == 0:
                w = METRIC_RE[metric].search(after)
                lt = LIMIT_AFTER.match(after, w.end()) if w else None
                noun = bool(lt and LIMIT_NOUN.match(after, w.end()))   # "1.25x DSCR floor LTV 60%": never the LTV's
                if lt and not _leads_own(after, lt.end(), metric) and (noun or not any(
                        rx.match(after, lt.end() + len(after[lt.end():]) - len(after[lt.end():].lstrip(" -")))
                        for rx in METRIC_RE.values())):
                    threshold = threshold or noun
                    force_hold = not threshold
            elif not metric and kind != "sf" and (lt := LIMIT_TRAIL.search(own)):
                # the metric word before the figure went to the figure before it ("Year 1 DSCR 1.32x DSCR covenant
                # 1.32x"); followed by a limit word, it labels this figure as that limit
                metric = next((k for k, rx in METRIC_RE.items() if kind in METRIC_KINDS[k] and rx.match(lt.group(0))), None)
                threshold, dist, held = bool(metric), (len(own) - lt.start()) if metric else 999, held and not metric
            elif metric and 0 < dist <= BIND_DISTANCE and (lim := _lead_limit(own) or LIMIT_TRAIL.search(own) or (
                    # a "Max LTV" label cell before a figure that opens its own cell; not "LTV / Max LTV" | "60% / 65%",
                    # where the label cell holds two labels (round-4 review, C3), and not "1.25x minimum DSCR" | "1.25x",
                    # where the label is the first cell's own figure's (round-5 review, R3)
                    lead_cell and lead and "/" not in prev and (prev_hands_on or not CLAIM_RE.search(prev))
                    and not pre.strip()
                    and _lead_limit(prev))):
                # "Max LTV 65%": only when the word after the limit word is the one this figure is bound to, and it
                # comes after the previous figure ("65% max LTV 15.0% IRR": that limit is the 65% figure's)
                threshold = threshold or bool(METRIC_RE[metric].search(lim.group(0)))
            # A limit takes a year only from its own words, after the figure before it: not the Year 3 in "Year 3 DSCR
            # 1.45x; 1.45x DSCR floor", nor the year of an income figure earlier in the sentence (round 3 C4d, round 5 R1).
            # A result keeps the earlier figure's year. Both read the same 30-character window: a wider one reached that
            # earlier year and tied a wrong covenant to that year's result.
            own_year = own[-len(FOOTNOTE_CHARS.sub("", year_text)):]
            ym = YEAR_TOKEN_RE.findall(own_year if threshold else year_text)
            if gap is not None:
                ym = ym + YEAR_TOKEN_RE.findall(gap)
            if gap is not None:
                word = METRIC_RE[metric].match(after, len(gap))
                prev_tail = (metric, e, word.end()) if word else None
                if not tagged:
                    vis_tail = prev_tail
            claims.append(Claim(raw, kind, val, half, ctx, metric, pi + 1, in_range, num, approx, threshold,
                                bound=bool(metric) and kind != "sf" and dist <= BIND_DISTANCE,
                                year=ym[-1] if ym else None, quals=sorted(quals),
                                sf_type=sf_type[-1].lower() if kind == "sf" and sf_type else None,
                                held=force_hold or (held and not (metric and dist <= BIND_DISTANCE))))
        if prev_tail and not last_tagged:
            carry = prev_tail
        hands_on = last_opens
    return claims


# --------------------------------------------------------------- model parsing
def _row_label(ws, row: int, col: int) -> str:
    parts = []
    for c in range(col - 1, max(0, col - 6), -1):
        v = ws.cell(row=row, column=c).value
        if isinstance(v, str) and v.strip():
            parts.append(v.strip())
            break
    for r in range(row - 1, max(0, row - 3), -1):
        v = ws.cell(row=r, column=col).value
        if isinstance(v, str) and v.strip():
            parts.append(v.strip())
            break
    return " | ".join(parts)


def read_model_cells(path: Path) -> tuple[list[Cell], int]:
    """Return numeric cells with cached values, and the count of formula cells lacking one."""
    import openpyxl  # local import: keeps --help usable without openpyxl

    try:
        wb_vals = openpyxl.load_workbook(path, data_only=True, read_only=False)
        wb_form = openpyxl.load_workbook(path, data_only=False, read_only=False)
    except Exception as e:  # InvalidFileException, BadZipFile, encrypted CFB, corrupt parts
        raise ValueError(f"{path.name} is not a readable workbook: {type(e).__name__}: {e}") from e
    cells: list[Cell] = []
    uncached = 0
    for ws in wb_vals.worksheets:
        wf = wb_form[ws.title]
        for row in ws.iter_rows():
            for c in row:
                v = c.value
                f = wf.cell(row=c.row, column=c.column).value
                if v is None and isinstance(f, str) and f.startswith("="):
                    uncached += 1
                    continue
                if isinstance(v, bool) or not isinstance(v, (int, float)):
                    continue
                if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
                    continue
                fmt = c.number_format or ""
                cells.append(Cell(ws.title, c.coordinate, float(v), "%" in fmt,
                                  _row_label(ws, c.row, c.column)))
    return cells, uncached


# --------------------------------------------------------------------- matching
def _labelled(cell: Cell, metric: str | None) -> bool:
    return bool(metric) and bool(METRIC_RE[metric].search(cell.label))


def _is_threshold(cell: Cell) -> bool:
    return bool(THRESH_RE.search(cell.label))


def _is_count(cell: Cell) -> bool:
    # Counts, terms and calendar years are small integers; an $11M price under a "Year" header is not one.
    if not float(cell.value).is_integer() or abs(cell.value) > 2200 or not COUNT_RE.search(cell.label):
        return False
    # "Year 1 NOI" names a metric, so it is not a count cell.
    return not any(rx.search(cell.label) for k, rx in METRIC_RE.items() if k != "sf")


def _candidate_values(claim: Claim, cell: Cell) -> list[float]:
    """Model value(s) expressed in the claim's units; [] when the cell cannot support the claim."""
    if claim.kind == "pct":
        if cell.is_pct_fmt:
            return [cell.value]
        # A whole-number percent (6.85 meaning 6.85%) only from a cell whose label says percent.
        return [cell.value, cell.value / 100] if PCT_LABEL_RE.search(cell.label) else [cell.value]
    return [] if cell.is_pct_fmt else [cell.value]


def _eligible(claim: Claim, cell: Cell) -> bool:
    if _is_threshold(cell) and not claim.threshold:
        return False
    if claim.kind != "sf" and _is_count(cell) and not _labelled(cell, claim.metric):
        return False
    return True


def transposition_hint(claim: Claim, cells: list[Cell]) -> str:
    """Find a model cell whose printed digits are the memo's digits with two swapped."""
    d = claim.digits
    if not d or float(d) == 0:
        return ""
    dec = _decimals(d)
    key = d.replace(".", "").lstrip("-")
    if len(key.strip("0")) < 4:  # "520" vs "250" is coincidence, not a typo signal
        return ""
    unit = abs(claim.value / float(d))  # model units per printed unit (1e6 for "$1.15M", 0.01 for "%")
    for cell in cells:
        for cv in _candidate_values(claim, cell):
            s = f"{abs(cv / unit):.{dec}f}".replace(".", "")
            if len(s) == len(key) and s != key and sorted(s) == sorted(key):
                if sum(a != b for a, b in zip(s, key)) == 2:
                    return f"possible digit transposition: {cell.sheet}!{cell.ref} = {cv / unit:,.{dec}f}"
    return ""


def _match(claim: Claim, pool: list[Cell], near_pct: float):
    tol = claim.half_unit * 1.0001 + 1e-9
    exact, near = [], []
    for cell in pool:
        for cv in _candidate_values(claim, cell):
            d = abs(cv - claim.value)
            if d <= tol:
                exact.append((cell, cv))
            elif claim.value and d / abs(claim.value) <= near_pct / 100:
                near.append((cell, cv, d))
    exact.sort(key=lambda t: (t[0].sheet, t[0].ref))
    near.sort(key=lambda t: (t[2], t[0].sheet, t[0].ref))
    return exact, near


def _soft(cl: Claim) -> str:
    return ("range endpoint — " if cl.in_range else "") + ("approximate figure — " if cl.approx else "")


def tie(claims: list[Claim], cells: list[Cell], near_pct: float) -> list[Result]:
    results: list[Result] = []
    for cl in claims:
        if cl.held:  # fail closed: the memo puts a metric word on this figure that the binding rule cannot read
            results.append(Result(cl, "UNTIED", note=_soft(cl) + "a metric word follows this figure across a dash, "
                                  "bracket, sentence break or other words, so it is not tied by value; write it as "
                                  "'1.32x DSCR' or 'DSCR of 1.32x'"))
            continue
        eligible = [c for c in cells if _eligible(cl, c)]
        labelled = [c for c in eligible if _labelled(c, cl.metric)]
        # No false pass: a figure the memo attaches to a metric ties ONLY to a cell labelled with that
        # metric. With no such cell it is UNTIED, never tied to an equal value somewhere else.
        strict = bool(cl.metric) and cl.kind != "sf"  # SF breakdowns are matched by value...
        if cl.kind == "sf" and cl.sf_type:  # ...unless the memo names the area type
            typed = [c for c in eligible if re.search(rf"\b{cl.sf_type}\b", c.label, re.I)]
            if typed:
                labelled, strict = typed, True
        if strict and cl.kind != "sf":
            labelled = [c for c in cells if _labelled(c, cl.metric)]  # threshold split happens below
        pool = labelled if strict else eligible
        if strict and cl.year:  # "Year 1 DSCR 1.10x" must tie the Year 1 cell, not Year 5
            pool = [c for c in pool if any(y == cl.year for y in YEAR_TOKEN_RE.findall(c.label))]
        if strict:
            for q in cl.quals:  # "going-in cap" ties only going-in cells when the model labels them
                narrowed = [c for c in pool if QUALIFIER_RE[q].search(c.label)]
                if narrowed:
                    pool = narrowed
        # Threshold statements compete only with threshold cells (Min DSCR, Max LTV), results only
        # with result cells. Threshold labels are the narrow limit vocabulary, so "Lender DSCR" or
        # "DSCR (lender test)" is a result and competes for AMBIGUOUS.
        if strict and cl.threshold:
            pool = [c for c in pool if _is_threshold(c)] or pool
        elif strict:
            pool = [c for c in pool if not _is_threshold(c)]
        amb_pool = pool
        exact, near = _match(cl, pool, near_pct)
        if exact:
            cell, cv = exact[0]
            # Same quantity = same sign and within 3x of the memo figure; "Vacancy loss -$50,800"
            # next to a vacancy % is a different quantity, not a competing reading.
            # Each competitor is read in the claim's units (a whole-percent cell 72 is 0.72), and a
            # zero counts: "Year 1 CoC 0.0%" competes with a 2.0% pro forma cell.
            def _closest(c: Cell) -> float | None:
                vals = _candidate_values(cl, c)
                return min(vals, key=lambda v: abs(v - cl.value)) if vals else None

            differing = sorted({fmt_val(cl, v) for c in amb_pool if c is not cell
                                for v in [_closest(c)] if v is not None
                                and abs(v - cl.value) > cl.half_unit * 1.0001
                                and (v == 0 or (v * cl.value > 0 and 1 / 5 <= v / cl.value <= 5))})
            if strict and differing:
                # Several cells carry this metric and the memo does not say which one it means.
                results.append(Result(cl, "AMBIGUOUS", f"{cell.sheet}!{cell.ref}", cv, cell.label,
                                      f"ambiguous: ties {cell.sheet}!{cell.ref} but other '{cl.metric}' cells "
                                      f"hold {', '.join(differing[:3])}; name the year or case in the memo"))
                continue
            results.append(Result(cl, "TIED", f"{cell.sheet}!{cell.ref}", cv, cell.label, "",
                                  [f"{c.sheet}!{c.ref}" for c, _ in exact[:5]]))
            continue
        if near:
            cell, cv, _ = near[0]
            results.append(Result(cl, "NEAR", f"{cell.sheet}!{cell.ref}", cv, cell.label,
                                  "within tolerance but outside the memo's display rounding"))
            continue
        elsewhere = ""
        if strict:
            others, _ = _match(cl, [c for c in eligible if c not in labelled], near_pct)
            if others:
                c, _ = others[0]
                elsewhere = (f"; the same value sits at {c.sheet}!{c.ref} ('{c.label[:40]}'), "
                             f"which is not a '{cl.metric}' cell")
        vals = sorted(((c, v) for c in pool for v in _candidate_values(cl, c)), key=lambda t: abs(t[1] - cl.value))
        if strict and cl.bound and vals and not (cl.in_range or cl.approx or cl.threshold):
            c, v = vals[0]
            results.append(Result(cl, "CONFLICT", f"{c.sheet}!{c.ref}", v, c.label,
                                  f"memo states {cl.text}; nearest '{cl.metric}'-labelled model cell holds "
                                  f"{fmt_val(cl, v)}{elsewhere}",
                                  [f"{x.sheet}!{x.ref}={fmt_val(cl, y)}" for x, y in vals[:4]]))
            continue
        why = (f"no '{cl.metric}'-labelled model cell matches" if strict and vals
               else f"the model has no usable '{cl.metric}'-labelled cell" if strict
               else "no model cell supports this figure")
        results.append(Result(cl, "UNTIED", note=_soft(cl) + why + elsewhere))
    for r in results:
        if r.status != "TIED":
            hint = transposition_hint(r.claim, cells)
            if hint:
                r.note = f"{hint}; {r.note}"
    return results


# ---------------------------------------------------------------------- report
def fmt_val(cl: Claim, v: float) -> str:
    if cl.kind == "money":
        return f"${v:,.0f}" if abs(v) >= 10_000 else f"${v:,.2f}"
    if cl.kind == "pct":
        return f"{v * 100:.2f}%" if abs(v) < 5 else f"{v:.2f}"
    if cl.kind == "mult":
        return f"{v:.2f}x"
    return f"{v:,.0f}"


def _version(name: str) -> str | None:
    m = re.search(r"v(\d+(?:\.\d+)?)", name, re.I)
    return m.group(1) if m else None


def render_md(memo: Path, model: Path, results: list[Result], uncached: int, warnings: list[str]) -> str:
    counts = {s: sum(r.status == s for r in results) for s in ("TIED", "NEAR", *FAILING)}
    total = len(results) or 1
    lines = [
        "# IC Memo ↔ Model Tie-Out",
        "",
        f"- **Memo:** `{memo.name}`",
        f"- **Model:** `{model.name}`",
        f"- **Figures checked:** {len(results)} · TIED {counts['TIED']} · NEAR {counts['NEAR']} · "
        f"CONFLICT {counts['CONFLICT']} · AMBIGUOUS {counts['AMBIGUOUS']} · UNTIED {counts['UNTIED']} · "
        f"tie rate {counts['TIED'] / total:.0%}",
        f"- **Verdict:** {'PASS' if not any(counts[s] for s in FAILING) else 'FAIL'}",
    ]
    for w in warnings:
        lines.append(f"- ⚠ {w}")
    if uncached:
        lines.append(f"- ⚠ {uncached} formula cell(s) had no cached value and were skipped (--allow-uncached)")
    for status, title in (("CONFLICT", "Conflicts — memo contradicts the model"),
                          ("AMBIGUOUS", "Ambiguous — several model cells carry this metric; name the year or case"),
                          ("UNTIED", "Untied — no model support"),
                          ("NEAR", "Near — rounding/presentation drift")):
        rows = [r for r in results if r.status == status]
        if not rows:
            continue
        lines += ["", f"## {title} ({len(rows)})", "",
                  "| ¶ | Memo figure | Metric | Model cell | Model value | Note | Context |",
                  "|---|---|---|---|---|---|---|"]
        for r in rows:
            cv = fmt_val(r.claim, r.cell_value) if r.cell_value is not None else "—"
            ctx = r.claim.context.replace("|", "/")
            lines.append(f"| {r.claim.paragraph} | {r.claim.text} | {r.claim.metric or '—'} | "
                         f"{r.cell or '—'} | {cv} | {r.note.replace('|', '/')} | …{ctx}… |")
    tied = [r for r in results if r.status == "TIED"]
    if tied:
        lines += ["", f"## Tied ({len(tied)})", "", "| ¶ | Memo figure | Model cell | Label | Note |", "|---|---|---|---|---|"]
        for r in tied:
            lines.append(f"| {r.claim.paragraph} | {r.claim.text} | {r.cell} | "
                         f"{(r.cell_label or '').replace('|', '/')[:60]} | {r.note} |")
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------------ main
def both_pass(new: list[Result], old: list, same_text: set[int]) -> list[Result]:
    """the results of this reader, with every figure the v4.72 reader fails marked as failing.

    Each v4.72 failure ends up in the list as a failing result, so the list fails whenever either reader fails. It goes
    on the same figure's row only in a paragraph whose text both readers read the same (`same_text`, paragraph numbers).
    Elsewhere (a footnote mark read as text by one reader can hide a figure from it) which row it belongs to is not
    known, so it gets a row of its own: the report may name a figure twice, but never blames or hides the wrong one.
    Equal figure lists do not prove equal figures: two footnotes can hide a different 1.25x from each reader."""
    def by_paragraph(results):
        out: dict = {}
        for i, r in enumerate(results):
            out.setdefault(r.claim.paragraph, []).append((i, r))
        return out

    out, rows = list(new), by_paragraph(new)
    for para, olds in by_paragraph(old).items():
        news = rows.get(para, [])
        same = para in same_text and [r.claim.text for _, r in news] == [o.claim.text for _, o in olds]
        for k, (_, o) in enumerate(olds):
            if o.status not in FAILING:
                continue
            i, n = news[k] if same else (None, None)
            if n is not None and n.status in FAILING:
                continue
            read = (f"this version reads it as {n.status} to {n.cell}" if n is not None
                    else "the two versions do not read this memo's paragraphs alike, so compare this with the other "
                         "rows (the paragraph number here is v4.72's)")
            row = Result(n.claim if n is not None else Claim(**asdict(o.claim)), o.status, o.cell, o.cell_value,
                         o.cell_label, "; ".join(x for x in (o.note, f"fails on the v4.72 reading; {read}") if x),
                         list(o.candidates))
            if n is not None:
                out[i] = row
            else:
                out.append(row)
    return out


def run(memo: Path, model: Path, near_pct: float = 0.5, ignore: list[str] | None = None,
        allow_uncached: bool = False):
    """the gate: both readers. An input error in either one is an input error here."""
    new, uncached, warnings = run_reader(memo, model, near_pct, ignore, allow_uncached)
    old, _, _ = v472.run(memo, model, near_pct, ignore, allow_uncached)
    ours, theirs = read_docx_paragraphs(memo), v472.read_docx_paragraphs(memo)
    # This reader drops every paragraph v4.72 drops, so an equal count means the same numbering. With another count a
    # number can stand for two paragraphs that happen to read alike, so no row is shared.
    same_text = {i for i, (a, b) in enumerate(zip(ours, theirs), 1) if a == b} if len(ours) == len(theirs) else set()
    return both_pass(new, old, same_text), uncached, warnings


def run_reader(memo: Path, model: Path, near_pct: float = 0.5, ignore: list[str] | None = None,
               allow_uncached: bool = False):
    """this version's reader alone. Not the gate: use run()."""
    for p, exts in ((memo, (".docx",)), (model, (".xlsx", ".xlsm"))):
        if not p.is_file():
            raise FileNotFoundError(f"not found: {p}")
        if p.suffix.lower() not in exts:
            raise ValueError(f"unexpected file type: {p.name}")
    paras = read_docx_paragraphs(memo)
    claims = extract_claims(paras, [re.compile(x, re.I) for x in (ignore or [])])
    if not claims:
        raise ValueError(f"no $, %, x or SF figures found in {memo.name} — wrong file or unreadable memo")
    cells, uncached = read_model_cells(model)
    if uncached and not allow_uncached:
        raise RuntimeError(f"{uncached} formula cell(s) in {model.name} have no cached value (saved by a "
                           "script, not Excel); open and save it in Excel, then re-run, or pass --allow-uncached")
    if not cells:
        raise RuntimeError(f"{model.name} has no numeric cells with values")
    warnings = []
    mv, xv = _version(memo.name), _version(model.name)
    if mv and xv and mv != xv:
        warnings.append(f"version mismatch: memo v{mv} vs model v{xv}")
    return tie(claims, cells, near_pct), uncached, warnings


def _guard_outputs(memo: Path, model: Path, outs: list[Path | None]) -> None:
    import os

    inputs = {memo.resolve(), model.resolve()}
    for out in outs:
        if out is None:
            continue
        if ":" in out.name:  # NTFS alternate data stream ("model.xlsx:ads") writes into the input file
            raise ValueError(f"refusing to write a report to {out.name}: ':' in a file name")
        if out.resolve() in inputs or out.suffix.lower() in (".docx", ".xlsx", ".xlsm", ".xls", ".doc"):
            raise ValueError(f"refusing to write a report to {out.name}: it is an input or an Office file")
        if out.exists() and any(p.exists() and os.path.samefile(out, p) for p in (memo, model)):
            raise ValueError(f"refusing to write a report to {out.name}: it is a link to an input")
        if not out.resolve().parent.is_dir():
            raise ValueError(f"report directory does not exist: {out.resolve().parent}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("memo", type=Path)
    ap.add_argument("model", type=Path)
    ap.add_argument("--out", type=Path, help="write Markdown report here (default: stdout)")
    ap.add_argument("--json", type=Path, help="also write machine-readable JSON")
    ap.add_argument("--near-pct", type=float, default=0.5)
    ap.add_argument("--ignore-pattern", action="append", default=[], help="regex; matching memo figures are skipped")
    ap.add_argument("--allow-uncached", action="store_true",
                    help="warn instead of failing when formula cells have no cached value")
    a = ap.parse_args(argv)
    try:
        _guard_outputs(a.memo, a.model, [a.out, a.json])
        results, uncached, warnings = run(a.memo, a.model, a.near_pct, a.ignore_pattern, a.allow_uncached)
    except (FileNotFoundError, ValueError, RuntimeError, KeyError, re.error) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    md = render_md(a.memo, a.model, results, uncached, warnings)
    if a.out:
        a.out.write_text(md, encoding="utf-8")
    else:
        sys.stdout.reconfigure(encoding="utf-8")
        print(md)
    if a.json:
        a.json.write_text(json.dumps({"warnings": warnings, "uncached": uncached,
                                      "results": [asdict(r) for r in results]}, indent=2), encoding="utf-8")
    counts = {s: sum(r.status == s for r in results) for s in FAILING}
    print(f"RESULT_JSON={json.dumps({'figures': len(results), **counts, 'near': sum(r.status == 'NEAR' for r in results)})}",
          file=sys.stderr)
    return 1 if any(counts.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
