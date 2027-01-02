#!/usr/bin/env python3
"""
addendum_qc.py -- QC gate for ORA lease addenda (lease-addendum skill v1.0)

Usage: python3 addendum_qc.py <addendum.docx|pdf> [more ...] [--allow-tokens] [--m3b] [--m4]
                              [--state ST]

Exit 0 = no BLOCK-severity failures across all readable files.
Exit 1 = at least one BLOCK found on a readable file (takes priority over exit 2 even if
         another file in the same run was unreadable -- there is a real, actionable defect).
Exit 2 = a file could not be read to at least 150 words and got no QC result at all.
Severity is BLOCK / HIGH / MED / LOW, same convention as lease-form-qc/scripts/lease_qc.py.

Pattern (zip + regex over word/document.xml, no python-docx dependency for scanning) and the
(id, severity, label, test) check-tuple convention are ported directly from
lease-form-qc/scripts/lease_qc.py -- see that script for the source of the text_of() shape.

--m3b flags this run as a tenant-substitution/novation addendum, which turns on checks 4, 5, 6,
11, 12, 16 (the M3b package) as BLOCK-severity even when the document doesn't self-declare a
substitution (the acceptance-test failure mode this gate exists to catch is exactly a
substitution that was drafted -- and therefore reads -- as if it were a ministerial name change).

WHAT THE ora_doc_qc RETROFIT CHANGED
-------------------------------------
This file's former text_of() was unconditional `zipfile.ZipFile(path)` -- no format branch at
all. A PDF (or any non-.docx path) raised an uncaught zipfile.BadZipFile, crashing the whole run
at exit code 1 -- indistinguishable, at the exit code, from "found a real BLOCK-severity defect".
There was also no word-count floor, so a near-empty .docx ran all 16 checks against a handful of
words instead of being flagged as unreadable. Same root cause as the false-clean/false-BLOCK bugs
ora_doc_qc.py was extracted to fix in pma-qc/listing-agreement-qc/lease-form-qc (no real format
detection before applying a format-specific parser to file bytes), a third failure shape: a hard
crash rather than a false result. extract() now does real format detection, tries pdftotext then
OCR for a PDF, and returns UNREADABLE (exit 2) for anything that will not yield 150 words.
Verified in tests/test_addendum_qc.py against a synthetic no-text-layer PDF fixture and a
near-empty DOCX fixture.

Checks 2 and 3 read the rent schedule through scripts/rent_schedule.py (2026-12-22): a DOCX from
its table cells, text line by line. They never read ctx["t"], because ora_doc_qc.norm() collapses
newlines and would silently remove every row. The earlier line parser skipped any row it could not
read; a rent row that cannot be read is now a BLOCK.

Check 9 (ordinal consistency) previously depended on a `[[CORE_TITLE]] <title>` marker that
text_of() spliced onto the body, then re-parsed back out with a regex -- the same pattern that
caused lease-form-qc's F18 to trip on its own `[[FOOTER]]` marker (this one happened not to
collide with TOKEN_RE, since TOKEN_RE's character class lacks '_', but that was luck, not design).
It now reads a cleanly-extracted `ctx["core_title"]` (via the local _docx_title() helper, mirroring
how ora_doc_qc.extract() already reads dc:creator/Company from the same docProps/core.xml part)
instead of re-parsing a marker out of scanned text. The title text is still appended to ctx["t"]
(unmarked) so check 14's token scan keeps the same coverage of metadata-embedded tokens it had
before.
"""

import json
import os
import re
import sys
import zipfile
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

# Dev-checkout fallback: Python already puts this script's own directory at sys.path[0] on
# startup, so append (not insert) the repo-root tools/ directory as a lower-priority fallback --
# a packaged .skill ships ora_doc_qc.py alongside this script (via SHARED_ROOT_DEPS), so that
# co-located copy is always tried first; a raw repo/worktree checkout has no such co-located
# copy, so the appended repo-root tools/ path is what resolves ora_doc_qc there. Mirrors
# lease-form-qc/scripts/lease_qc.py's identical shim -- the ora_doc_qc retrofit added the import
# below to this file but omitted the shim its sibling already carries, leaving every invocation
# of this script (and its whole test suite) unable to import ora_doc_qc at all outside a
# packaged .skill.
sys.path.append(str(Path(__file__).resolve().parent.parent.parent / 'tools'))

import rent_schedule
from ora_doc_qc import DEFAULT_MIN_WORDS, SEV_ORDER, extract, header_footer_text, norm, run_checks

TOKEN_RE = re.compile(r"\[[A-Z][A-Z0-9 /,.'&-]{2,}\]")
Q = '["“”‘’«»]'

DATE_RE = re.compile(
    r"(January|February|March|April|May|June|July|August|September|October|November|December)"
    r"\s+\d{1,2},\s*(\d{4})"
)
def load_state_overlay():
    ref = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "references", "state-overlay.json")
    if not os.path.exists(ref):
        return {}
    with open(ref, encoding="utf-8") as f:
        return json.load(f)


def _docx_title(path):
    """dc:title from docProps/core.xml, "" if the part or the tag is absent.
    Mirrors how ora_doc_qc.extract() already reads dc:creator/Company from the
    same part -- see the module docstring for why this replaced the old
    [[CORE_TITLE]] marker-splice-and-re-parse."""
    try:
        with zipfile.ZipFile(path) as z:
            if "docProps/core.xml" not in z.namelist():
                return ""
            core_xml = z.read("docProps/core.xml").decode("utf-8", "replace")
    except (zipfile.BadZipFile, KeyError, OSError):
        return ""
    m = re.search(r"<dc:title>(.*?)</dc:title>", core_xml, re.S)
    return re.sub(r"<[^>]+>", "", m.group(1)).strip() if m else ""


def _defined(t, term):
    return bool(re.search(Q + r"\s*" + re.escape(term) + r"\s*" + Q + r"\s*(shall\s+)?means?\b", t))


def _has_signature_block_for(t, name_fragment):
    """Crude but conservative: a signature block exists for a party if its name appears
    within 200 chars of a 'By:' / 'Its:' / signature-line marker."""
    idx = t.find(name_fragment)
    if idx < 0:
        return False
    window = t[max(0, idx - 200): idx + 200]
    return bool(re.search(r"\bBy:|\bIts:|_{5,}|Signature", window))


def check_circular_effective_date(t):
    return bool(re.search(r"on or before\s+the\s+(date|Effective Date)\s+of\s+(execution|this Addendum)", t, re.I))


def _schedule(ctx):
    """The rent schedule, read once per file: from the DOCX tables, else from the text."""
    if "schedule" not in ctx:
        is_docx = ctx["meta"]["format"] == "docx" and ctx.get("path")
        try:
            ctx["schedule"] = rent_schedule.from_docx(ctx["path"]) if is_docx else rent_schedule.from_text(ctx["raw"])
        except Exception as e:                                     # noqa: BLE001
            ctx["schedule"] = rent_schedule.Schedule()
            ctx["schedule"].unread.append(f"the rent schedule could NOT be verified: reading it failed ({e!r}); check it by hand")
    return ctx["schedule"]


def _or_block(check, *args):
    """A rent check that fails to run has verified nothing, so it blocks, and says to check by hand."""
    try:
        return check(*args) or None
    except Exception as e:                                         # noqa: BLE001
        return f"the rent schedule could NOT be verified: the check failed ({e!r}); check it by hand"


def check_rent_row_no_clause(t, sched=None):
    """Rent rows with no operative clause obliging payment, as a message, or False."""
    return "; ".join(rent_schedule.clause_problems(sched or rent_schedule.from_text(t), t)) or False


def check_rent_arithmetic(t, sched=None):
    """Monthly against annual or period total, periods, and compounding at the stated rate, as a
    message, or False. "Could not check" is a message too, never a pass."""
    problems = rent_schedule.arithmetic_problems(sched or rent_schedule.from_text(t), lambda annual: _per_sf_rsf(t, annual))
    return "; ".join(problems) or False


_RSF_RE = re.compile(r"(?<![\d,])(\d{1,3}(?:,\d{3})+|\d{3,7})\s*(?:rentable\s+)?(?:square\s+feet|RSF|SF)\b", re.I)
_PSF_RE = re.compile(r"\$\s*(\d{1,3}\.\d{2})\s*(?:per|/)\s*(?:rentable\s+)?(?:square\s+(?:foot|feet)|RSF|SF)\b", re.I)


def _per_sf_rsf(t, row1_annual):
    """The premises RSF for per-SF convention (v), or None. Accepted only when ONE sentence
    that names rent states both a per-SF rate and an RSF whose product is exactly the row-1
    annual rent. A project or building area, or an operating-cost rate per SF, stated in some
    other sentence can never be paired with it (REFUTE round 3: '$0.60 per square foot'
    operating costs x a 40,000 SF project coincidentally equalled the row-1 annual)."""
    for sentence in _SENTENCE_SPLIT_RE.split(t):
        # A rent sentence, or a Premises-size sentence that is not about expenses or share
        # ('The Premises contain 10,000 rentable square feet at $8.00 per square foot').
        if not (_RENT_WORD_RE.search(sentence)
                or (_PREMISES_RE.search(sentence) and not _EXPENSE_WORD_RE.search(sentence))):
            continue
        # Expense, share or additional-rent sentences never pair, even when they name rent
        # (REFUTE round 5 optional hardening).
        if (_ALLOWANCE_RE.search(sentence) or _EXPENSE_WORD_RE.search(sentence)
                or _ADDITIONAL_RENT_RE.search(sentence)):
            continue
        # Round 4: the per-SF rate must come AFTER a rent term in the sentence ('Base Rent
        # ... is $12.00 per square foot'), and an RSF followed by Building/Project/Park is the
        # project area, never the premises.
        rent_pos = [m.end() for m in _RENT_WORD_RE.finditer(sentence)]
        rates = {Decimal(m.group(1)) for m in _PSF_RE.finditer(sentence)
                 if any(p <= m.start() for p in rent_pos)}
        for m in _RSF_RE.finditer(sentence):
            if _PROJECT_AFTER_RE.match(sentence, m.end()):
                continue
            rsf = Decimal(m.group(1).replace(",", ""))
            if rsf > 0 and any(_cents(r * rsf) == row1_annual for r in rates):
                return rsf
    return None


_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.;!?])\s+")
_RENT_WORD_RE = re.compile(r"\brent\b", re.I)
_PREMISES_RE = re.compile(r"\bpremises\b", re.I)
_ALLOWANCE_RE = re.compile(r"\ballowance\b", re.I)
_ADDITIONAL_RENT_RE = re.compile(r"\badditional\s+rent\b", re.I)
_PROJECT_AFTER_RE = re.compile(
    r"\s*(?:\w+\s+){0,2}?(?:building|project|park|center|centre|complex)\b", re.I)
_EXPENSE_WORD_RE = re.compile(
    r"\b(?:operating|expenses?|CAM|common\s+area|tax(?:es)?|insurance|proportionate|share)\b", re.I)


def _cents(value):
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


# The outgoing party by the name the instrument gives it: 'Old Co LLC (collectively, "Prior Tenant")'.
# build_addendum_docx.py writes this form.
_PRIOR_ROLE = r"(?:Prior|Outgoing|Former|Original|Existing|Previous|Departing|Assigning)\s+Tenants?|Assignors?"
_PRIOR_DEFINED_RE = re.compile(r"\([^()]{0,60}?[\"']?\b(?:" + _PRIOR_ROLE + r")[\"']?\s*\)", re.I)
# An entity by its legal suffix; capitalized words only, so a comma or a lower-case word ends the name.
_SUFFIX = r"(?:LLC|L\.L\.C\.|LLP|L\.P\.|LP|Inc\b\.?|INC\b\.?|Corp\b\.?|CORP\b\.?|Corporation|CORPORATION|Company|COMPANY|Co\b\.?|CO\b\.?|Ltd\b\.?|LTD\b\.?)"
_ENTITY_RE = re.compile(
    r"(?:(?:[A-Z]|Co|St|Mt|Bros)\.\s+|[A-Z0-9](?:[\w&'-]|\.(?=\w))*\s+(?:(?:of|the|&)\s+)?){1,8}?(?:,\s*)?"
    + _SUFFIX + r"(?:,?\s+" + _SUFFIX + r")?(?![\w])")
_ENTITY_KIND_RE = re.compile(
    r",?\s+an?\s+[\w ]{0,40}?(?:limited liability company|corporation|(?:limited |general )?partnership|individual|trust)\b,?", re.I)
_NOT_A_NAME_RE = re.compile(r"^(?:(?:WHEREAS|Landlord|Tenant|Between|The|And)\b[\s,]*)+", re.I)
_ROLE_HEADING_RE = re.compile(r"\b(?:LANDLORD|TENANTS?|GUARANTOR|ASSIGNEE|ASSIGNORS?)\b[^:]{0,20}:")
# A date, address or contact blank is not a signature line.
_SIGNATURE_RE = re.compile(r"\bBy\s*:|/s/|\bSignature\s*:|(?<!Attn: )(?<!Date: )(?<!Phone: )(?<!Email: )(?<!Name: )(?<!Title: )(?<!_)_{5,}")


def _prior_tenants(t):
    """The names defined as the outgoing party, one list per definition. Names are read back from the
    definition, and only as far as they are joined by "and" or a comma."""
    out = []
    for m in _PRIOR_DEFINED_RE.finditer(t):
        before = t[max(0, m.start() - 400):m.start()]
        before = _ENTITY_KIND_RE.sub(" ", before.rsplit('")', 1)[-1].rsplit("\u201d)", 1)[-1])
        names, edge = [], None
        for e in reversed(list(_ENTITY_RE.finditer(before))):
            between = before[e.end():edge]
            if not re.fullmatch(r"[\s,;&]*(?:d/?b/?a\b[^()]{0,60}?)?[\s,;&]*(?:and\b)?[\s,;&]*", between, re.I):
                break
            edge = e.start()
            names.append(_NOT_A_NAME_RE.sub("", e.group()).strip(" ,"))
        # "among Sample Landlord LLC, Old Co LLC": Landlord is the party in its own signature block
        others = [n for n in names if not re.search(r"\bLANDLORD\s*:\s*" + re.escape(n), t, re.I)]
        names = others or names
        if not names:  # a person: the capitalized words just before the definition, in the same sentence
            last = re.split(r"(?<=\w{3})\.\s+", before.rstrip(" ,"))[-1]
            tail = re.search(r"((?:[A-Z][\w.'-]*\s+(?:and\s+)?){1,8})$", last + " ")
            names = [_NOT_A_NAME_RE.sub("", n).strip(" ,") for n in re.split(r"\s+and\s+", tail[1])] if tail else []
        out.append([n for n in names if n])
    return out


def _plain(name):
    """A name without case, punctuation or spacing, so "Old Co, L.L.C." matches "Old Co LLC"."""
    return " ".join(re.sub(r"[^a-z0-9 ]", "", name.lower()).split())


def _prior_tenant_signs(t, names):
    """True when every outgoing party is named in a signature block headed by its role ("PRIOR TENANT:").
    One block may name them all, or each may have its own. A notice address is not a signature block."""
    signed = []
    for m in re.finditer(r"\b(?:" + _PRIOR_ROLE + r")\s*:", t, re.I):
        rest = t[m.end():m.end() + 600]
        nxt = _ROLE_HEADING_RE.search(rest)
        block = rest[:nxt.start()] if nxt else rest
        if _SIGNATURE_RE.search(block):
            signed.append(_plain(block))
    return all(any(_plain(n) in b for b in signed) for n in names)


def check_party_consent(t, m3b):
    if not m3b:
        return False
    prior = _prior_tenants(t)
    if prior:
        return not all(names and _prior_tenant_signs(t, names) for names in prior)
    outgoing = re.findall(r"Tenant\s+shall\s+be\s+([^,\.]+),?\s+d/?b/?a", t, re.I)
    if not outgoing:
        # --m3b says a tenant is being replaced. If no outgoing party can be found, its consent
        # cannot be confirmed, so this blocks; it used to pass.
        return True
    # Use the PARSED outgoing-party name(s), not a hardcoded literal -- an earlier version
    # tested one hardcoded fixture name (shown here as "QXR"), which meant every real substitution (any
    # party name other than "QXR") always found no signature block and was always flagged
    # BLOCK regardless of whether a genuine consent/signature block was present.
    #
    # all(), not any(): a multi-tenant/co-tenant substitution can release MORE THAN ONE
    # outgoing party in the same instrument. any() would clear (no BLOCK) the moment ONE
    # of them has a discoverable signature block, silently missing that a second released
    # party's consent is unconfirmed -- consent completeness means EVERY named outgoing
    # party must have one, not just one of them.
    return (not all(_has_signature_block_for(t, n.strip()) for n in outgoing)
            # the outgoing party's consent; Landlord's own consent does not release anyone for them
            and not re.search(r"(?<!Landlord )(?<!Landlord hereby )consent(s)?\s+to\s+(this\s+)?release", t, re.I))


def check_security_deposit(t, m3b):
    if not m3b:
        return False
    return "security deposit" not in t.lower()


def check_entity_dropped(t, m3b):
    if not m3b:
        return False
    return not re.search(r"\brelease(d|s)?\b.{0,80}\bTenant\b|\bassum(e|ption|es)\b.{0,80}\bobligations\b", t, re.I | re.S)


def check_term_vs_recordation(t, overlay, state):
    """Extract the earliest 'dated <date>' (Prime Lease commencement proxy) and the latest year
    referenced anywhere in the document (new expiration proxy), and flag if the cumulative span
    exceeds the state's recordation/acknowledgment threshold. Coarse (year-granularity) by
    design -- this is a QC flag to trigger human/counsel review, not a legal conclusion."""
    if not state or state not in overlay:
        return False
    threshold = overlay[state].get("threshold_years")
    if threshold is None:
        return False
    dates = DATE_RE.findall(t)
    if not dates:
        return False
    years = [int(y) for _, y in dates]
    commencement_match = re.search(r"dated\s+\w+\s+\d{1,2},\s*(\d{4})", t, re.I)
    start_year = int(commencement_match.group(1)) if commencement_match else min(years)
    end_year = max(years)
    return (end_year - start_year) > threshold


def check_ratification(t):
    return "all other terms of the prime lease will remain in effect" not in t.lower() and \
           "remain in full force and effect" not in t.lower()


def check_ordinal(t, core_title):
    body_ord = re.search(r"\b(First|Second|Third|Fourth|Fifth|Sixth|Seventh|Eighth|Ninth|Tenth)\b\s+Addendum", t, re.I)
    title_ord = re.search(r"\b(First|Second|Third|Fourth|Fifth|Sixth|Seventh|Eighth|Ninth|Tenth)\b\s+Addendum", core_title, re.I) if core_title else None
    if core_title and body_ord and title_ord:
        return body_ord.group(1).lower() != title_ord.group(1).lower()
    return False


def check_defined_terms(t):
    if "Demised Premises" in t and not _defined(t, "Demised Premises") and '"Premises"' in t:
        return True
    return False


def check_insurance(t, m3b):
    if not m3b:
        return False
    return "insurance" not in t.lower()


def check_notice_address(t, party_changed):
    if not party_changed:
        return False
    return "notice" not in t.lower() and "address" not in t.lower()


def check_counterparts(t):
    return "counterpart" not in t.lower()


FORMATTING_MARKERS = ("[SIGNATURE PAGE TO FOLLOW]",)


def check_unfilled_token(t, allow_tokens):
    """Flags an unfilled [TOKEN] placeholder. Intentional formatting cues (the signature-page
    marker) are not drafting tokens and must not trip this check -- exempted explicitly rather
    than by loosening TOKEN_RE, so a real [TENANT NAME]-style placeholder still fires."""
    if allow_tokens:
        return False
    for m in TOKEN_RE.finditer(t):
        if m.group(0) not in FORMATTING_MARKERS:
            return True
    return False


def resolve_state(value, overlay):
    """Overlay key for a --state value in any case, or for the state's full name; None if there is none."""
    want = (value or "").strip().lower()
    for key, entry in overlay.items():
        if not key.startswith("_") and want in (key.lower(), str(entry.get("state_name", "")).lower()):
            return key
    return None


def check_premises_pro_rata(t, m4):
    if not m4:
        return False
    return "pro rata" not in t.lower() and "pro-rata" not in t.lower() and "proportionate share" not in t.lower()


def check_guaranty_attached(t, m3b):
    if not m3b:
        return False
    return "guaranty" not in t.lower()


# (id, severity, title, position, fn(ctx)) -- fn returns None to PASS, True to
# FAIL with the title as the detail (run_checks() sugar, see ora_doc_qc.py).
# Most checks are parameterized by CLI flags (m3b/m4/state/overlay) in addition
# to text, so unlike lease_qc.py's mostly-uniform bool_check() port, these stay
# direct ctx-aware closures over the original check_*() bodies (unchanged).
# Checks 2/3 read the parsed schedule, not ctx["t"] -- see the module docstring.
CHECKS = [
    ("1", "HIGH", "Circular effective date", None,
     lambda ctx: True if check_circular_effective_date(ctx["t"]) else None),
    # 2 and 3 are BLOCK (2026-12-22): only a BLOCK makes the script exit non-zero, so at HIGH a
    # draft with wrong rent arithmetic passed the gate.
    ("2", "BLOCK", "Rent-table row with no operative clause", None,
     lambda ctx: _or_block(check_rent_row_no_clause, ctx["raw"], _schedule(ctx))),
    ("3", "BLOCK", "Rent arithmetic / compounding verified", None,
     lambda ctx: _or_block(check_rent_arithmetic, ctx["raw"], _schedule(ctx))),
    ("4", "BLOCK", "Party-consent completeness (M3b)", None,
     lambda ctx: True if check_party_consent(ctx["t"], ctx["m3b"]) else None),
    ("5", "BLOCK", "Security deposit disposition stated (M3b)", None,
     lambda ctx: True if check_security_deposit(ctx["t"], ctx["m3b"]) else None),
    ("6", "BLOCK", "Entity dropped/added without release or joinder (M3b)", None,
     lambda ctx: True if check_entity_dropped(ctx["t"], ctx["m3b"]) else None),
    ("7", "HIGH", "Cumulative term vs. state recordation threshold", None,
     lambda ctx: True if check_term_vs_recordation(ctx["t"], ctx["overlay"], ctx["state"]) else None),
    ("8", "BLOCK", "Ratification / conflict-control clause present", None,
     lambda ctx: True if check_ratification(ctx["t"]) else None),
    ("9", "MED", "Ordinal consistent: body title vs. document metadata Title", None,
     lambda ctx: True if check_ordinal(ctx["t"], ctx["core_title"]) else None),
    ("10", "MED", "Defined terms match the Prime Lease", None,
     lambda ctx: True if check_defined_terms(ctx["t"]) else None),
    ("11", "BLOCK", "Insurance condition on tenant change (M3b)", None,
     lambda ctx: True if check_insurance(ctx["t"], ctx["m3b"]) else None),
    ("12", "BLOCK", "Notice addresses present where a party changed", None,
     lambda ctx: True if check_notice_address(ctx["t"], ctx["m3b"] or ctx["m4"]) else None),
    ("13", "MED", "Counterparts / e-signature clause", None,
     lambda ctx: True if check_counterparts(ctx["t"]) else None),
    ("14", "BLOCK", "Unfilled [TOKEN] on non-template file", None,
     # headers and footers print on every page, so an unfilled token there counts too
     lambda ctx: True if check_unfilled_token(ctx["t"] + "\n" + header_footer_text(ctx["meta"]),
                                              ctx["allow_tokens"]) else None),
    ("15", "HIGH", "Premises change without recomputed pro-rata share (M4)", None,
     lambda ctx: True if check_premises_pro_rata(ctx["t"], ctx["m4"]) else None),
    ("16", "BLOCK", "Guaranty attached where M3b applies", None,
     lambda ctx: True if check_guaranty_attached(ctx["t"], ctx["m3b"]) else None),
]


def scan(path, m3b=False, m4=False, allow_tokens=False, state=None, overlay=None):
    """Returns "unreadable", True (a BLOCK fired), or False (readable, no BLOCK).
    Always prints a report line to stdout for the file, same as before."""
    print(f"\n{path}")
    if not os.path.exists(path):
        print("  ERROR: no such file")
        return "unreadable"
    try:
        body, meta = extract(path, min_words=DEFAULT_MIN_WORDS, want_footer=True)
    except Exception as e:                                         # noqa: BLE001
        print(f"  ERROR: extraction failed: {e}")
        return "unreadable"

    if body is None:
        print(f"  UNREADABLE - {meta['words']} words extracted ({meta['format']}, "
              f"extraction={meta['extraction']}); no QC result. Install "
              "poppler-utils + tesseract, or supply a text-layer copy.")
        return "unreadable"

    core_title = _docx_title(path) if meta["format"] == "docx" else ""
    is_template = "TEMPLATE" in os.path.basename(path).upper()
    combined = body + (f"\n{core_title}" if core_title else "")
    ctx = {"t": norm(combined), "raw": body, "path": path, "meta": meta, "core_title": core_title,
           "m3b": m3b, "m4": m4, "state": state, "overlay": overlay or {},
           "allow_tokens": allow_tokens or is_template}

    results = run_checks(ctx, CHECKS)
    results.sort(key=lambda r: (SEV_ORDER[r["severity"]], int(r["id"])))

    notes = list(dict.fromkeys(_schedule(ctx).notes))  # what the rent check did not compare; not a failure
    for note in notes:
        print(f"  [NOTE ] 3   {note}")
    if not state:
        print("  [NOTE ] 7   recordation threshold NOT checked: no --state given")
    open_items = f"{len(notes)} item{'' if len(notes) == 1 else 's'} NOT compared"
    if not results:
        print(f"  ---- 0 of {len(CHECKS)} failed, {open_items}")
        return False
    for r in results:
        print(f"  [{r['severity']:<5}] {r['id']:<3} FAIL  {r['title']}")
        if r["detail"] != r["title"]:
            print(f"              {r['detail']}")
    counts = {s: sum(1 for r in results if r["severity"] == s) for s in SEV_ORDER}
    print(f"  ---- {len(results)} of {len(CHECKS)} failed "
          f"(BLOCK {counts.get('BLOCK', 0)} / HIGH {counts.get('HIGH', 0)} / "
          f"MED {counts.get('MED', 0)} / LOW {counts.get('LOW', 0)}), {open_items}")
    return any(r["severity"] == "BLOCK" for r in results)


if __name__ == "__main__":
    args = sys.argv[1:]
    m3b = "--m3b" in args
    m4 = "--m4" in args
    allow = "--allow-tokens" in args
    state = None
    for i, a in enumerate(args):
        if a == "--state" and i + 1 < len(args):
            state = args[i + 1]
    args = [a for a in args if not a.startswith("--") and a != state]
    if not args:
        sys.exit(__doc__)
    overlay = load_state_overlay()
    if state is not None or "--state" in sys.argv[1:]:
        key = resolve_state(state, overlay)
        if key is None:  # check 7 would pass without running
            print(f"ERROR: no overlay for --state {state!r}. Known: "
                  f"{', '.join(k for k in overlay if not k.startswith('_')) or 'none (state-overlay.json missing)'}.")
            sys.exit(2)
        state = key
    any_block = False
    any_unreadable = False
    for p in args:
        r = scan(p, m3b=m3b, m4=m4, allow_tokens=allow, state=state, overlay=overlay)
        if r == "unreadable":
            any_unreadable = True
        elif r:
            any_block = True
    if any_block:
        sys.exit(1)
    sys.exit(2 if any_unreadable else 0)
