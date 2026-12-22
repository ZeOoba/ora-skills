#!/usr/bin/env python3
"""
lease_qc.py - Oxford Realty Advisors lease-form QC scanner.
Companion to the `lease-form-qc` skill. Scans a lease drafted on ORA paper for
the systemic defect classes documented in that skill.

Usage:
    python3 lease_qc.py <lease.docx|pdf|txt> [more ...] [--allow-tokens]
                        [--no-ocr] [--json]

Exit codes: 0 = all PASS, 1 = one or more FAIL,
            2 = usage / extraction / UNREADABLE error.

Severity: BLOCK (do not execute) / HIGH / MED / LOW.
Checks are written to FAIL on the DEFECT; a check that does not fire means the
protective language was found.

Extraction, the OCR fallback, the UNREADABLE gate, and the report/CLI harness
live in ora_doc_qc.py (shared with pma-qc and listing-agreement-qc).
ora_doc_qc.py itself is NOT vendored inside this skill's scripts/ directory —
it fans out from the repo-root tools/ora_doc_qc.py via package_skills.py's
SHARED_ROOT_DEPS (the same pattern target-markets.json already uses for four
other skills), landing at scripts/ora_doc_qc.py inside the packaged .skill so
this skill installs and runs standalone, mirroring pma-qc and
listing-agreement-qc. In a raw repo/worktree checkout (where nothing has been
packaged yet), the sys.path shim below falls back to the repo-root tools/
directory so `python lease-form-qc/scripts/lease_qc.py ...` still works for
local development.

WHAT THE 2026-08-17 RETROFIT CHANGED
------------------------------------
This file's former text_of() branched on `.docx` and sent everything else -
including PDFs - to open(path, encoding='utf-8', errors='replace').read(),
reading a PDF's binary container as prose. Measured on
tests/no_text_layer_fixture.pdf beforehand: 16 of 51 checks "FAILED", 2 of them
BLOCK, exit 1 - a damning verdict on a document the scanner never read, with
nothing in the output admitting it. That is the same root cause as the
false-clean bug ora_doc_qc.py was extracted to fix, in a different disguise.
extract() now does real format detection, tries pdftotext then OCR, and
returns UNREADABLE (exit 2) for anything that will not yield enough words to
be scanned. Intentional behavior changes, all documented in
tests/test_lease_qc.py:

  * exit 2 is new. There was previously no distinct code for "could not read
    this document"; the whole point of the retrofit is that such a document
    now gets no QC verdict at all instead of a fabricated one.
  * the printed report is ora_doc_qc.print_report()'s fuller
    FILE/EXTRACTION/ENC/RESULT block. Nothing in the repo parses this script's
    stdout - masterlease-revision-cycle and masterlease-jurisdiction-rebase
    gate on the "0 failures" exit code, which is unchanged.
  * T1 is a registered check rather than a finding synthesized inside the old
    scan(), so it participates in --json and the checks_run total (52, not 51).
    It reads BODY + meta["footer"] (see _t1) - the footer half is not optional
    coverage, ORA's own master carries real tokens down there.
  * F18 reads meta["footer"] instead of parsing a '[[FOOTER]]' marker that
    text_of() spliced onto the body. That splice also leaked footer
    boilerplate into every other check's body text; it is gone.

WHY THREE CHECKS ARE NOT bool_check()-WRAPPED
---------------------------------------------
bool_check() feeds a check ctx["t"], which is ora_doc_qc.norm()'d: \\s+
collapsed to single spaces, curly quotes and dashes folded to ASCII, \\xa0
rewritten to a plain space. Three checks test signals norm() destroys, so they
take ctx directly. Each is pinned by a parity test against a frozen copy of
the pre-retrofit logic in tests/test_lease_qc.py.

  A2  anchors with '^' under re.M to prove a section HEADING exists. norm()
      erases every newline, so '^' can only match offset 0 and A2 fires on any
      lease that merely mentions the section. Measured on the real v2.6
      master: old = pass, naively-wrapped = FAIL (HIGH). It reads _linewise().
  F9  tests for '\\xa0' literally. norm() rewrites \\xa0 to a space, so a
      wrapped F9 could never fire again - a silent false negative in a gate
      that exists to catch what silently passes. It reads ctx["raw"].
  F18 needs ctx["meta"], not text at all.

ctx["raw"] is not a second extraction path: ora_doc_qc.scan() populates it
from the same extract() call that produces ctx["t"], and the shared
unfilled_token_check() reads it the same way.

A2b / A3 / A9 DELIBERATELY WIDEN. They match an ASCII '"' character class
against document text. Word emits curly quotes, so pre-retrofit they silently
missed every smart-quoted dead cross-reference; norm() folds the quotes and
they now catch those. That is the check working as written. Neither fires on
the current v2.6 master, so ORA's own paper is unaffected.

TWO ADDITIONS FOR lease-generation's HANDOFF (added post-v2.5.1)
------------------------------------------------------------------
lease-generation's SKILL.md documents two handoffs to this scanner:

  * T2 -- a footer FILENAME/DOCPROPERTY field that resolves to a tenant name
    other than this lease's own defined Tenant, the cross-contamination
    failure mode this skill exists to catch generally (see "Why this
    exists" in SKILL.md), specific to a footer field left over from cloning
    a different tenant's executed lease. Registered in CHECKS like any other
    check; see its own comment block for why it is ctx-aware rather than
    bool_check()-wrapped, and for the real, documented limit on which kind
    of Word field it can see.
  * `--loi-conformance <deal-terms-register.json>` -- a second CLI mode
    (dispatched in main() before CHECKS/run_cli() ever runs) that replays
    lease-generation's own "LOI conformance matrix" gate (SKILL.md "3.
    Gates", item 4) as a scanner-owned, testable CONFORMS / CONFORMS+ /
    PARTIAL / MISSING / CONFLICT matrix instead of a manual judgment call.
    See the "--loi-conformance mode" section near the bottom of this file.

Both are additive: CHECKS keeps every existing entry, ID, and severity
unchanged.

FORM MODES + POWER-RIGHTS STANDARD (v2.10, 2026-10-15)
------------------------------------------------------
    python3 -I lease_qc.py <files> [--form v2.7|v3.0] [--power-rights] ...

The default CLI no longer calls ora_doc_qc.run_cli() directly: main() runs
_run_scan_cli(), which resolves each file's form line (footer tag ->
structure -> legacy v2.7 default), builds that file's registry
(build_registry), and then calls the same ora_doc_qc.scan()/print_report()
with the same flags and exit codes, appending FORM / N/A / PENDING lines
(and form/na/pending keys in --json). A v2.x document with no form conflict
is scanned with the CHECKS list object itself -- same 60 checks, same
result. v3.x documents get the v3.0 registry (re-anchors, F16 N/A, F0,
F22-F26); FP1-FP8 (power-rights standard) are enforced only on >= v2.8 /
>= v3.1 forms or with --power-rights, and are otherwise reported PENDING.
See the FORM MODES section below CHECKS and SKILL.md Classes 5f/5g.
"""

import argparse
import collections
import functools
import json
import os
import re
import sys
import zipfile
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

# Dev-checkout fallback: Python already puts this script's own directory at
# sys.path[0] on startup, so append (not insert) the repo-root tools/
# directory as a lower-priority fallback — a packaged .skill ships
# ora_doc_qc.py alongside this script (via SHARED_ROOT_DEPS, see module
# docstring above), so that co-located copy is always tried first,
# structurally, regardless of what does or doesn't exist under an install
# root's own tools/ directory. A raw repo/worktree checkout has no such
# co-located copy, so the appended repo-root tools/ path is what resolves
# ora_doc_qc there. Verified 2026-08-17 against both a raw worktree checkout
# and a real extracted .skill (see task-4-fix-report.md).
sys.path.append(str(Path(__file__).resolve().parent.parent.parent / 'tools'))
# `python3 -I` (isolated mode, the ORA standard for running scripts) does NOT
# put the script's own directory on sys.path, so the co-located
# ora_doc_qc.py was unimportable under -I (ModuleNotFoundError, measured
# 2026-10-15 on the unmodified v2.9 script). Put it first explicitly -- the
# same precedence plain `python3 lease_qc.py` already gives it.
_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from ora_doc_qc import (bool_check, run_cli, extract, norm, scan, print_report,  # noqa: E402
                        build_cli, run_checks)

Q = '["“”‘’«»]'


def _defined(t, term):
    """True if `term` is given an operative definition, in any quote style."""
    return bool(re.search(Q + r'\s*' + term + r'\s*' + Q + r'\s*(shall\s+)?means?\b', t))


def _linewise(ctx):
    """ctx["raw"] with runs of spaces/tabs collapsed but LINE BREAKS KEPT.

    This is exactly the normalization the pre-retrofit text_of() applied
    (`re.sub(r'[ \\t]+', ' ', tag_stripped_text)`), and it is what a check
    using re.MULTILINE needs. ctx["t"] cannot serve: ora_doc_qc.norm()
    collapses \\s+, newlines included. Every check that looks for a section
    HEADING reads this, and form detection uses the same text.
    """
    return _linewise_of(ctx["raw"])


# A PDF prints the numbers Word generates ("35.   TENANT BACKUP POWER ...", "(a) Definitions.  In");
# a .docx does not carry them in its text. Every heading check anchors at the line start, so the
# number hid the heading and the check passed, or skipped, without looking (v2.12.6). Dropped only
# (with the form feed a PDF puts at a page top) in front of a heading: a line in capitals ending in a period, or a short run-in title and period.
_PRINTED_NO_RE = re.compile(
    r"^[ \t\f]*(?:\d{1,2}\.|\([a-z]{1,2}\))[ \t]+"
    r"(?=[A-Z][A-Z0-9 ;,&'’-]{2,}\.(?:\s|$)|[A-Z][a-z'’]+(?:[ ;,]+[A-Za-z'’]+){0,6}\.\s{1,3}\S)", re.M)


@functools.lru_cache(maxsize=16)
def _linewise_of(raw):
    return re.sub(r'[ \t]+', ' ', _PRINTED_NO_RE.sub("", raw))


def _a2(ctx):
    """Dead cross-reference: the lease points at a 'RIGHTS RESERVED BY
    LANDLORD' section that does not exist as a heading. Body identical to the
    pre-retrofit lambda; only the text channel differs (see _linewise)."""
    t = _linewise(ctx)
    if 'RIGHTS RESERVED BY LANDLORD' not in re.sub(r'\s+', ' ', t).upper():    # a PDF can split it over two lines
        return None
    if re.search(r'^\s*(?:\d{1,2}\.\s*)?RIGHTS\s+RESERVED\s+BY\s+LANDLORD\.', t, re.M):
        return None
    return True


def _f9(ctx):
    """Non-breaking-space artifacts. Must read raw - norm() strips them."""
    return True if '\xa0' in ctx["raw"] else None


def _f18(ctx):
    """Footer lacks the ORA Master Lease form-version tag.

    Pre-retrofit this was:
        '[[FOOTER]]' in t and 'ORA Master Lease v' not in t.split('[[FOOTER]]')[1]
    where text_of() appended '\\n[[FOOTER]] ' + footer_text UNCONDITIONALLY to
    every .docx and never to anything else. Hand-derived truth table:
        docx, footer carries the tag  -> pass  (tail contains it)
        docx, footer lacks the tag    -> FAIL
        docx, no footer part at all   -> FAIL  (tail is empty; empty lacks it)
        non-docx                      -> pass  (no marker was ever appended)
    meta["footer"] defaults to "" when there is no footer part, and "" does not
    contain the tag, so the format guard plus a plain containment test
    reproduces all four rows. All four are asserted in
    tests/test_lease_qc.py::TestF18FooterRewrite, each against a frozen copy of
    the original logic rather than against this comment.
    """
    if ctx["meta"]["format"] != "docx":
        return None
    return None if 'ORA Master Lease v' in ctx["meta"]["footer"] else True


# --------------------------------------------------------------------------
# T2 -- footer FILENAME/DOCPROPERTY field names a different tenant
# --------------------------------------------------------------------------
# lease-generation's SKILL.md hands this scanner a second job: a lease
# cloned from a DIFFERENT tenant's executed lease as a drafting shortcut
# (rather than the property template -- see "Why this exists" above) can
# leave a Word FILENAME or DOCPROPERTY field in the footer that still
# resolves to the OLD tenant's name, even after every [BRACKETED] token in
# the body and footer has been filled. T1 cannot catch this: a field's
# cached result is not a token, it is ordinary-looking text that happens to
# be wrong.
#
# T2 is registered like any other check but, like A2/F9/F18, is NOT
# bool_check()-wrapped: it needs ctx["meta"]["footer"] (T1/F18's channel)
# and ctx["raw"] (the un-normalized body, for a reliable defined-Tenant
# quote match), not the norm()'d ctx["t"].

_ENTITY_SUFFIX_RE = re.compile(
    r'\b(l\.?\s?l\.?\s?c\.?|inc\.?|incorporated|corp\.?|corporation|company|'
    r'co\.?|ltd\.?|limited|l\.?\s?p\.?|limited\s+partnership|'
    r'limited\s+liability\s+compan(?:y|ies))\b', re.I)


def _normalize_entity_name(name):
    """Case/punctuation/whitespace/entity-suffix-insensitive form of an
    entity or individual name, for comparing a footer field's resolved
    value against the lease's own defined Tenant name(s). Squashes ALL
    remaining whitespace (not just runs of it) so 'Acme Holdings LLC' and a
    filename-derived 'AcmeHoldings' compare equal -- a FILENAME field's
    cached value is routinely word-concatenated, and a footer field is
    never going to be spaced exactly like the body's prose."""
    if not name:
        return ""
    n = name.lower().replace("&", " and ")
    n = re.sub(r'[.,]', ' ', n)
    n = _ENTITY_SUFFIX_RE.sub(' ', n)
    return re.sub(r'[^a-z0-9]+', '', n)


_TENANT_QUOTE_RE = re.compile(Q + r'\s*(?:the\s+)?Tenant\s*' + Q, re.I)
_LANDLORD_ANCHOR_RE = re.compile(Q + r'\s*Landlord\s*' + Q + r'\s*\)?', re.I)
_TRAILING_COLLECTIVE_RE = re.compile(
    r'\(?\s*(?:individually\s+and\s+collectively|collectively|'
    r'jointly\s+and\s+severally)\s*,?\s*\)?\s*$', re.I)

_TENANT_NAME_STOPWORDS = {
    "the", "by", "between", "and", "made", "this", "lease", "agreement", "is",
    "collectively", "individually", "jointly", "severally", "referred", "to",
    "as", "hereinafter", "landlord", "tenant", "a", "an", "of", "for", "with",
}


def _extract_tenant_names(text):
    """Best-effort name(s) bound to the lease's own defined "Tenant" term,
    read from its parties clause (e.g. '... 100 Example Way, LLC
    ("Landlord") and Acme Widget Technology LLC and Jordan Avery Example,
    individually (individually and collectively, "Tenant")' -> ["Acme Widget Technology LLC", "Jordan Avery Example"]).

    Anchors on the LANDLORD's own defined-term parenthetical (a reliable
    landmark in ORA's standard preamble: '<Landlord entity> ("Landlord")
    and <Tenant name(s)> ("Tenant")'), not on the first bare "and" in the
    sentence -- a naive '\\band\\s+' anchor matches whichever "and" comes
    first ("made AND entered into by AND between ...") and captures
    everything from there to the Tenant quote, including the Landlord's own
    name. Falls back to a bounded lookback window when no Landlord anchor
    is found (still conservative -- see below).

    Returns every name in a co-tenant list, not just one -- ratified
    position 2 (individuals joined as joint-and-several co-tenants, never a
    guaranty) means "the Tenant" routinely IS a list, and T2 must check a
    footer field against ALL of them before calling it a mismatch (a field
    correctly naming any one listed co-tenant is not stale boilerplate).

    Deliberately conservative: returns [] rather than guess whenever no
    confident "'Tenant'" quote is found at all. T2 must never fire on a
    Tenant name it is not sure of -- a false BLOCK on a signature-ready
    lease is the worst failure mode for a pre-execution gate.
    """
    window_text = text[:4000]
    names = []
    for qm in _TENANT_QUOTE_RE.finditer(window_text):
        anchor_end = None
        for lm in _LANDLORD_ANCHOR_RE.finditer(window_text[:qm.start()]):
            anchor_end = lm.end()          # nearest Landlord anchor before this quote
        start = anchor_end if anchor_end is not None else max(0, qm.start() - 300)
        prefix = window_text[start:qm.start()]
        prefix = _TRAILING_COLLECTIVE_RE.sub('', prefix).rstrip()
        prefix = re.sub(r'^\s*and\s+', '', prefix, flags=re.I)
        for piece in re.split(r'\s*(?:,\s*(?:and\s+)?|\s+and\s+|&)\s*', prefix):
            piece = piece.strip(' ,.\'"()')
            piece = re.sub(r',?\s*individually\s*$', '', piece, flags=re.I).strip()
            if not piece or piece.lower() in _TENANT_NAME_STOPWORDS:
                continue
            if not piece[:1].isalpha() or not piece[:1].isupper():
                continue
            words = piece.split()
            # Reject if ANY word is a sentence stopword, not just when the
            # WHOLE piece is one -- without this, the no-anchor fallback
            # window (used when no ("Landlord") parenthetical precedes the
            # Tenant quote) can capture a verb-phrase fragment like "This
            # Lease is made by" as if it were a party name; caught in
            # independent review. A real entity/person name never contains
            # "is", "made", "by", "the", ... as one of its own words.
            if any(w.lower().strip('.,') in _TENANT_NAME_STOPWORDS for w in words):
                continue
            names.append(piece)
    seen, out = set(), []
    for n in names:
        k = n.lower()
        if k not in seen:
            seen.add(k)
            out.append(n)
    return out


_FIELD_HEAD_RE = re.compile(r'\b(FILENAME|DOCPROPERTY)\b')
_SWITCH_NOISE_RE = re.compile(r'\\\*\s*MERGEFORMAT|\\[a-zA-Z]\b\s*', re.I)


def _footer_field_candidates(footer_text):
    """(kind, prop, result) for every FILENAME/DOCPROPERTY field visible in
    the STRIPPED footer text ora_doc_qc.extract() already produced.

    This is a real, documented limit, not an oversight: Word encodes a
    field two ways. A SIMPLE field (<w:fldSimple w:instr="...">...
    </w:fldSimple>) carries its instruction in a tag ATTRIBUTE, which
    ora_doc_qc._strip_xml() discards along with every other tag --
    invisible here, and there is no way to recover it from ctx (no file
    path, no raw-XML channel). A COMPLEX field (<w:fldChar .../> begin,
    <w:instrText>...</w:instrText>, another fldChar "separate", the cached
    result run(s), a final fldChar "end") keeps its instruction as ELEMENT
    TEXT, which _strip_xml() does NOT remove -- Word's own document order
    puts the instruction immediately before the cached result in the
    stripped stream, which is what this function anchors on. Widening this
    to catch fldSimple too is a change to the shared extraction module (ctx
    would need a raw-XML or file-path channel it does not carry today) --
    out of reach here: lease_qc.py must not regain its own zipfile-based
    extraction path (tests/test_lease_qc.py's
    test_module_imports_nothing_from_a_local_extraction_path pins that),
    and this file must not touch ora_doc_qc.py, shared with pma-qc and
    listing-agreement-qc.
    """
    text = re.sub(r'[ \t]+', ' ', footer_text or "")
    out = []
    for m in _FIELD_HEAD_RE.finditer(text):
        kind = m.group(1).upper()
        tail = text[m.end():]
        nl = tail.find('\n')
        if nl != -1:
            tail = tail[:nl]
        prop = None
        pm = re.match(r'\s*"([^"]*)"', tail)
        if pm:
            prop = pm.group(1)
            tail = tail[pm.end():]
        elif kind == "DOCPROPERTY":
            # Word writes a custom property name TWO ways: quoted
            # (' DOCPROPERTY "TenantName" \* MERGEFORMAT ') and, just as
            # commonly for a single-token name, unquoted
            # (' DOCPROPERTY  TenantName  \* MERGEFORMAT '). The
            # quoted-only parse above silently never matched the unquoted
            # form -- caught in independent review -- which left the
            # _TENANT_PROP_RE gate below unreachable for what is likely
            # the MORE common real-world encoding.
            pm2 = re.match(r'\s*([A-Za-z_][A-Za-z0-9_]*)\b', tail)
            if pm2:
                prop = pm2.group(1)
                tail = tail[pm2.end():]
        tail = _SWITCH_NOISE_RE.sub(' ', tail)
        # _strip_xml() leaves no delimiter where the field's own
        # <w:fldChar fldCharType="end"/> used to be, so an EMPTY field
        # (never refreshed) or a short one runs straight into whatever
        # footer text follows on the same line with nothing marking the
        # boundary between them -- caught in review: an empty field
        # immediately followed by page-numbering text on the same <w:p>
        # was captured as the field's "result" (e.g. "Page 1 of 12"). Cut
        # at ORA's own footer segment separators (bullet/pipe, or a dash
        # introducing "Page N") and at a bare "Page N" run even with no
        # separator, so a segment that was never part of THIS field never
        # gets treated as its cached value.
        tail = re.split(r'\s*[•|]\s*', tail, maxsplit=1)[0]
        tail = re.split(r'\s+-\s+(?=Page\s+\d)', tail, maxsplit=1, flags=re.I)[0]
        tail = re.split(r'\bPage\s+\d', tail, maxsplit=1, flags=re.I)[0]
        tail = tail.strip()
        if tail:
            out.append((kind, prop, tail))
    return out


_FILENAME_NOISE_RE = re.compile(
    r'^(?:lease|suite|redline|draft|vs|final|executed|clean|amendment|'
    r'addendum|v\d+[a-z]?|\d{1,8})$', re.I)

# A DOCPROPERTY field's custom property NAME must itself read as a
# tenant/party field before its value is trusted as a tenant claim -- see
# _entity_name_from_field()'s docstring for why an unfiltered value produced
# false BLOCKs on ordinary metadata fields ("Company", "Manager", "Title",
# a doc-ID) in review.
_TENANT_PROP_RE = re.compile(r'tenant|lessee', re.I)


def _entity_name_from_field(kind, prop, result):
    """The candidate entity/tenant name embedded in one field's cached
    result, or "" if the field does not plausibly carry a tenant claim at
    all -- T2 must never guess.

    DOCPROPERTY: used only when the property NAME itself is tenant/lessee-
    labeled (e.g. 'TenantName'); a custom document property can hold
    anything (a doc ID, ORA's own company name, a manager, a title), and
    treating an arbitrary property's value as a tenant claim produced real
    false BLOCKs in review. An untagged property returns "" -- not a
    guess, not a comparison.

    FILENAME: ORA's naming convention places the tenant token after a
    literal 'Lease' marker ('<Address> Suite <X> Lease <Tenant> <MM-YYYY>
    v0N.docx', or the test-fixture-style 'Lease_TenantName_MMDDYYYY.docx').
    Only tokens AFTER that marker are ever treated as a tenant claim --
    scanning the whole filename (address, suite, dates) reads unrelated
    tokens as "the tenant" whenever a filename happens to carry no real
    tenant name at all (an address-only filename, or a bare version tag
    after 'Lease'), which was the review's other reproduced false BLOCK.
    A filename with no 'Lease' marker returns "".
    """
    result = re.sub(r'\.(docx?|pdf)$', '', (result or "").strip(), flags=re.I)
    if kind == "DOCPROPERTY":
        if not prop or not _TENANT_PROP_RE.search(prop):
            return ""
        return result
    if kind == "FILENAME":
        m = re.search(r'\bLease[_\s]+(.*)$', result, re.I)
        if not m:
            return ""
        tokens = [t for t in re.split(r'[_\-\s]+', m.group(1)) if t]
        keep = [t for t in tokens if not _FILENAME_NOISE_RE.match(t)]
        return " ".join(keep)
    return ""


def _t2(ctx):
    """Footer FILENAME/DOCPROPERTY field resolves to a tenant name other
    than this lease's own defined Tenant. See _footer_field_candidates()
    for why only COMPLEX fields (fldChar+instrText) are detectable this
    way, and _extract_tenant_names() for why a co-tenant list is checked as
    a whole, never just its first name. No field in the footer at all --
    lease-generation's own output, which replaces the field with static
    text -- passes cleanly by design: the very first check below is the
    whole gate for that case."""
    if ctx["meta"]["format"] != "docx":
        return None
    fields = _footer_field_candidates(ctx["meta"].get("footer", ""))
    if not fields:
        return None
    tenant_names = _extract_tenant_names(ctx["raw"])
    if not tenant_names:
        return None
    norm_tenants = {n for n in (_normalize_entity_name(t) for t in tenant_names) if n}
    if not norm_tenants:
        return None
    for kind, prop, result in fields:
        candidate = _entity_name_from_field(kind, prop, result)
        norm_candidate = _normalize_entity_name(candidate)
        if not norm_candidate:
            continue
        if any(norm_candidate == nt or norm_candidate in nt or nt in norm_candidate
               for nt in norm_tenants):
            continue
        label = f'{kind} "{prop}"' if prop else kind
        return (f'footer {label} field resolves to "{candidate}", which does not '
                f'match this lease\'s defined Tenant ({", ".join(tenant_names)}) -- '
                f'verify this was not cloned from a different tenant\'s executed '
                f'lease and left as stale boilerplate.')
    return None


# ---- A1 / F21 (v2.11.3, 2026-12-10): false-positive fixes ------------------
# A1 used to count every 4xxxx ZIP in the document, so tenant home addresses
# in the notice block and the property manager's office tripped it on every
# multi-party lease. It now reads only the premises address:
#   - the Basic Lease Information premises / building / project / property lines;
#   - the first ZIP of the Sec.1 premises paragraph (DEMISED PREMISES. etc.);
#   - every body passage that locates the Building/Project/Premises/space
#     ("situated at", "with addresses of", "premises at 4601 ...") -- the first
#     ZIP after each locator. This keeps the case the original A1 was written
#     for: Sec.1 says 43213, the Sec.4 building block says 43232.
# An alternative address ("at the Premises or at <x>") and an "office space"
# are not the premises. A ZIP counts only after a state name or abbreviation
# (any case) or a two-letter postal code, so square footages and parcel
# numbers cannot be mistaken for one; the BLI lines alone also accept a bare
# 5-digit ZIP, since an address there may omit the state.
_US_STATES = ("Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|"
              "District of Columbia|Florida|Georgia|Hawaii|Idaho|Illinois|Indiana|Iowa|Kansas|"
              "Kentucky|Louisiana|Maine|Maryland|Massachusetts|Michigan|Minnesota|Mississippi|"
              "Missouri|Montana|Nebraska|Nevada|New Hampshire|New Jersey|New Mexico|New York|"
              "North Carolina|North Dakota|Ohio|Oklahoma|Oregon|Pennsylvania|Rhode Island|"
              "South Carolina|South Dakota|Tennessee|Texas|Utah|Vermont|Virginia|Washington|"
              "West Virginia|Wisconsin|Wyoming")
_USPS = ("AL|AK|AZ|AR|CA|CO|CT|DE|DC|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|"
         "NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY")
_AP_STATES = "Oh|Md|Mo|Ind|Wis|Kan|Kans|Tenn|Penn|Pa|Va|Mich|Ill|Ky"   # AP style, ORA footprint
_ZIP_AFTER_STATE = re.compile(r"\b(?:(?i:" + _US_STATES + r")|(?:" + _USPS + r")|(?<=, )(?:" + _AP_STATES
                              + r"))\.?,?\s*(\d{5})(?:-\d{4})?\b(?!,?\d)")
# BLI lines only: a bare ZIP right after the city ("202 Sample Road, Columbus 43213"). A
# leading street number ("29000 Information Lane, Easton") is never taken for a ZIP.
_BARE_ZIP_RE = re.compile(r",[^\S\n]*(?!(?i:suite|ste|unit|bldg|building|bay|room|rm|no)\b)[A-Za-z][A-Za-z .'-]{0,30}?[^\S\n]+(\d{5})(?:-\d{4})?\b(?!,?\d)")
_A1_BLI_PREFIXES = ("demised premises", "leased premises", "premises", "building", "project",
                    "property address", "address of premises", "address of the premises", "premises address")
_PREMISES_HEAD = re.compile(r"^\s*(?:(?:section\s+)?\d+\.\s*)?(?:(?:demised|leased)\s+)?premises\s*[.:](?:\s|$)"
                            # address label lines outside a BLI block: "Building: ...", "Project: ..."
                            r"|^\s*(?:building|project|property)(?:\s*/\s*project)?(?:\s+address)?\s*:", re.I)
_PREMISES_WORD_RE = re.compile(r"\b(?:building|project|premises|space)\b", re.I)
_LOCATOR_RE = re.compile(
    r"\b(?:situated\s+(?:at|in)|located\s+(?:at|in)|known\s+and\s+numbered\s+as|commonly\s+known\s+as|known\s+as"
    r"|with\s+(?:the\s+)?address(?:es)?\s+of|at\s+the\s+address\s+of|at(?=\s+\d))\s+", re.I)
_APPOSITIVE_RE = re.compile(r",\s+(?=\d)")          # "the Premises, 202 Sample Road, ..."
_OTHER_PARTY_RE = re.compile(
    r"\b(?i:cop(?:y|ies)\s+(?:to:?\s+(?:the\s+(?:attention|following)\b|its\b|his\b|her\b|their\b)|at\b))"
    r"|\b(?i:cop(?:y|ies)\s+to:?)\s+[A-Z]|\b(?i:cop(?:y|ies))\s*$"
    r"|\b(?i:counsel|attorney|guarantor|broker|agent|manager|paid|payable)(?:'s)?"
    r"(?:,\s+[^,]{1,40},)?(?:\s+to\s+[\w']+)?(?:\s+is)?\s*$")
_SENTENCE_END_RE = re.compile(r"(?<!\bBldg)(?<!\bNo)(?<!\bMt)(?<!\bSte)(?<!\bFt)(?<!\bApprox)"
                              r"\.\s+(?=[A-Z])")
_PARTY_BLOCK_RE = re.compile(r"\bnotices?\b|\battn\b|\battention\b|\bc/o\b|^\s*By:|\bsignature\b|certificate\s+holder"
                             r"|\blender\b|\bmortgagee\b|\bbroker\b|\bguarantor\b|\bcopy\s+to\b", re.I | re.M)
_OFFICE_SPACE_RE = re.compile(r"\boffice\s*$", re.I)  # "whose office space is located at" -- a party's office


def _premises_address_sources(raw):
    """[(where, zip)] for the premises address only -- see the A1 note above."""
    out = []
    text = raw.replace("\xa0", " ")
    block, _rest = _bli_block(text)
    if block:
        for key, val in _bli_values(block).items():
            if key.startswith(_A1_BLI_PREFIXES) or key == "property":
                m = _ZIP_AFTER_STATE.search(val) or _BARE_ZIP_RE.search(val.split("—")[0])
                if m:
                    out.append((f"Basic Lease Information '{key}'", m.group(1)))
    lines = text.split("\n")
    for i, ln in enumerate(lines):
        if _PREMISES_HEAD.match(ln):
            # a "Building:" / "Project:" label inside a notice, signature or certificate block is a party's address
            if (not re.match(r"\s*(?:(?:section\s+)?\d+\.\s*)?(?:(?:demised|leased)\s+)?premises", ln, re.I)
                    and _PARTY_BLOCK_RE.search("\n".join(lines[max(0, i - 4):i]))):
                continue
            m = _ZIP_AFTER_STATE.search(ln)
            if m:
                out.append(("Sec.1 premises", m.group(1)))
    # Overlapping scan: every premises word starts its own search, so "the
    # Building is at <a>, and the Premises at <b>" yields both addresses.
    for w in _PREMISES_WORD_RE.finditer(text):
        if w.group(0).lower() == "space" and _OFFICE_SPACE_RE.search(text[max(0, w.start() - 12):w.start()]):
            continue
        window = _SENTENCE_END_RE.split(text[w.end():w.end() + 100].split("\n")[0])[0]
        loc = _APPOSITIVE_RE.match(window) or _LOCATOR_RE.search(window)
        # "the Premises or at <another address>" names an alternative, not the premises.
        if not loc or re.search(r"\b(?:or|and)\s*$", window[:loc.start()], re.I):
            continue
        if _OTHER_PARTY_RE.search(window[:loc.start()]):
            continue
        after = text[w.end() + loc.end():w.end() + loc.end() + 140].split("\n")[0]
        m = _ZIP_AFTER_STATE.search(after)
        if m:
            out.append(("building/premises description", m.group(1)))
    return out


# A line that starts something new, so the line above it did not wrap onto it: a label, a rule or a
# bullet always; a numbered or lettered item only after the end of a sentence or clause, because
# "(ii)" can also open a wrapped line.
_NEW_LABEL_RE = re.compile(r"\s*(?:[A-Z][A-Za-z'’ /&-]{2,40}:|By:|[-\u2022_]{2,}|\u2022)")
_NEW_ITEM_RE = re.compile(r"\s*\(?(?:\d{1,2}|[a-z]|[ivx]{1,4})[.)]\s")


def _unwrap(raw):
    """PDF text with each full line joined to the line it wraps onto. Short lines (labels, notice and
    signature blocks), blank lines and page ends stay as they are."""
    out, width, text = [], 0, raw.replace("\r", "").split("\n")
    # a wrapped line ends within a word or so of the right margin; narrow pages have a nearer one
    sizes = sorted(len(ln.rstrip()) for ln in text if ln.strip())
    full = max(45, min(70, sizes[len(sizes) * 9 // 10] - 15)) if sizes else 70
    for ln in text:
        new = _NEW_LABEL_RE.match(ln) or (_NEW_ITEM_RE.match(ln) and out and re.search(r"[.;:]\s*$", out[-1]))
        if out and width >= full and ln.strip() and "\f" not in ln and not new:
            out[-1] = out[-1].rstrip() + " " + ln.strip()
        else:
            out.append(ln)
        width = len(ln.rstrip())
    return "\n".join(out)


def _a1(ctx):
    found = {}
    sources = _premises_address_sources(ctx["raw"])
    if ctx["meta"].get("format") == "pdf":
        # The address wraps, and its ZIP lands on the next line. Read as printed too, because joining
        # can hide a premises heading behind the line above it.
        sources += _premises_address_sources(_unwrap(ctx["raw"]))
    for where, z in sources:
        found.setdefault(z, set()).add(where)
    if len(found) <= 1:
        return None
    return ("premises address carries conflicting ZIP codes: "
            + "; ".join(f"{z} in {', '.join(sorted(w))}" for z, w in sorted(found.items())))


# F21 was anchored to the v2.7 late-signing wording only. A Commencement Date
# that IS a fixed calendar date, "the later of [date] and the Effective Date /
# full execution", or "the Effective Date" is equally sound. The date must be
# the value itself, not a date mentioned somewhere in it ("the date Landlord
# delivers possession, estimated to be June 1" is not sound). Still a defect:
# a blank or placeholder Commencement Date in an execution copy, or a value
# that is none of the above and no late-signing clause. The Basic Lease
# Information value controls when present, unless it only cross-refers to the
# body ("see the Term section"), in which case the body definitions are read.
_LATE_SIGNING_RE = re.compile(r"has not been fully executed and delivered by Landlord and Tenant on or before", re.I)
_MONTHS = (r"(?:January|February|March|April|May|June|July|August|September|October|November|December"
           r"|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept?|Oct|Nov|Dec)\.?")
_ORD = r"\d{1,2}(?:st|nd|rd|th)?"
_WORD_ORD = r"(?:first|second|third|fourth|fifth|tenth|fifteenth|twentieth|last)"
_DATE = (r"(?:" + _MONTHS + r"\s+" + _ORD + r",?\s+\d{4}"
         r"|" + _ORD + r"\s+" + _MONTHS + r",?\s+\d{4}"
         r"|(?:" + _ORD + r"|" + _WORD_ORD + r")\s+day\s+of\s+" + _MONTHS + r",?\s+\d{4}"
         r"|\d{1,2}/\d{1,2}/\d{4}|\d{4}-\d{2}-\d{2})")
_SOUND_VALUE_RE = re.compile(
    r"^\W*(?:the\s+)?(?:" + _DATE + r"\b"
    r"|later\s+of\s+(?:\(\w\)\s*)?(?:the\s+)?(?:Effective\s+Date|date\s+of\s+(?:full|mutual)\s+execution"
    r"|full\s+execution|date\s+(?:on\s+which\s+)?this\s+Lease\s+(?:is|has\s+been)\s+(?:fully\s+)?(?:signed|executed))\b"
    r"[^.;]{0,40}?\band\s+(?:\(\w\)\s*)?" + _DATE
    + r"|later\s+of\s+(?:\(\w\)\s*)?(?:the\s+)?" + _DATE + r"[^.;]{0,120}?(?:Effective\s+Date|full(?:y)?\s+execut|mutual\s+execut|execution|this\s+Lease\s+(?:is|has\s+been)\s+(?:fully\s+)?(?:signed|executed))"
    r"|Effective\s+Date\b|date\s+(?:of\s+)?(?:full|mutual)\s+execution"
    r"|date\s+(?:on\s+which\s+)?this\s+Lease\s+(?:is|has\s+been)\s+(?:fully\s+)?(?:signed|executed))", re.I)
# "January 1, 2027, or such later date as Landlord delivers possession" is not fixed.
_OPEN_ENDED_RE = re.compile(r"\bor\s+(?:such\s+)?(?:later|other)\s+date\b|\bor\s+(?:upon|when)\b"
                            r"|\b(?:unless|but\s+not\s+(?:before|earlier))\b[^.;]{0,80}?"
                            r"\b(?:(?:deliver|tender)\w*\s+(?:of\s+)?(?:the\s+)?(?:Premises|possession)"
                            r"|possession\s+(?:is|has)|delivery\s+(?:is|of|has)"
                            r"|Premises\s+(?:are|is|have|has)\s+(?:not\s+)?(?:been\s+)?(?:delivered|tendered)"
                            r"|Landlord\s+(?:has\s+|shall\s+have\s+)?(?:not\s+)?(?:deliver|tender)|substantial|complet"
                            r"|ready\s+for\s+occupancy)"
                            r"|\bor\s+the\s+date\b[^.;]{0,80}\bwhichever\b", re.I)
_LATER_OF_COND_RE = re.compile(r"\blater\s+of\b[^.;(]{0,120}?\b(?:deliver|possession|complet|substantial)", re.I)


def _open_ended(value):
    v = re.sub(r"\bunless\s+(?:sooner\s+|earlier\s+)?terminated\b", " ", value, flags=re.I)
    # "executed and delivered" / "execution and delivery of this Lease" is about the Lease, not the Premises.
    v = re.sub(r"\bexecut\w*\s+and\s+deliver\w*(?:\s+of\s+this\s+Lease)?", "executed", v, flags=re.I)
    return bool(_OPEN_ENDED_RE.search(v) or _LATER_OF_COND_RE.search(re.sub(r"\([^()]*\)", " ", v)))


_PLACEHOLDER_RE = re.compile(r"\[[^\]]*\]|_{3,}|\bTBD\b|\bTBA\b|\bto be determined\b|^\W*N/?A\W*$", re.I)
_CROSS_REF_RE = re.compile(r"^\W*(?:see|as\s+(?:provided|set\s+forth|defined|stated))\b", re.I)
_COMMENCEMENT_DEF_RE = re.compile(
    # A period followed by a digit is an abbreviation ("Jan. 1, 2027"), not the sentence end.
    r"Commencement Date\W{0,3}\s*(?:shall\s+be|is|means|will\s+be)\s+((?:[^.]|\.(?=\s*\d)){0,250})"
    r"|(?:commenc\w*|begin\w*)\s+on\s+((?:[^.]|\.(?=\s*\d)){0,120}?)\(\s*(?:the\s+)?\W?Commencement Date", re.I)


def _f21(ctx):
    t, raw = ctx["t"], ctx["raw"]
    if "Commencement Date" not in t:
        return None
    block, _rest = _bli_block(raw)
    block = block or []
    tmpl = ctx.get("is_template") or ctx.get("allow_tokens")
    if not tmpl and any(re.match(r"\s*Commencement Date\s*:\s*$", ln) for ln in block):
        return "Commencement Date is blank in the Basic Lease Information"
    bli = _bli_get(_bli_values(block), "commencement date") if block else None
    body = [(m.group(1) or m.group(2) or "") for m in _COMMENCEMENT_DEF_RE.finditer(t)]
    cands = [bli] if bli is not None and not _CROSS_REF_RE.search(bli) else body
    if not tmpl:
        for c in cands:
            if _PLACEHOLDER_RE.search(c.strip()):
                return f'Commencement Date is blank or a placeholder: "{c.strip()[:80]}"'
    if _LATE_SIGNING_RE.search(t):
        return None
    if any(_SOUND_VALUE_RE.search(c) and not _open_ended(c) for c in cands):
        return None
    return ("Commencement Date is neither a fixed date, 'the later of [date] and the Effective Date / "
            "full execution', nor the Effective Date, and the v2.7 late-signing clause is absent")


# (id, severity, label, position, fn(ctx)) -- fn returns None to PASS, True to
# FAIL with the label as the detail. Test bodies are verbatim from the
# pre-retrofit file; bool_check() adapts `lambda t: <bool>` to the shared
# ctx-based calling convention with no change to what is tested.
# position is None throughout: lease-form-qc has no standing-positions
# document to cross-reference the way pma-qc (PM-*) and
# listing-agreement-qc (SP-*) do.
CHECKS = [
    # A1 is ctx-aware and premises-scoped (v2.11.3). See _a1.
    ("A1", "BLOCK", "ZIP/address conflict between Sec.1 premises and Sec.4 building block",
     None, _a1),
    bool_check("A6", "BLOCK", "Operating-cost pass-through has no billing/reconciliation machinery",
               lambda t: not re.search(r'reconcil', t, re.I)),
    bool_check("A7", "BLOCK", "'net base rent' label on a base-year expense stop (NNN vs gross conflict)",
               lambda t: bool(re.search(r'net base rent', t, re.I)) and bool(re.search(r'increase over base year', t, re.I))),
    bool_check("A11", "BLOCK", "Audited CPA financial statements demanded of a small tenant",
               lambda t: bool(re.search(r'audited by a certified public accountant', t, re.I))),
    bool_check("B7", "BLOCK", "Tenant notice address is the Premises only (fails pre-occupancy/post-abandonment)",
               lambda t: not re.search(r'TENANT NOTICE ADDRESS|Tenant.{0,40}notice address', t, re.I)),
    # A2 is ctx-aware: it needs line breaks for its re.M anchor. See _a2.
    ("A2", "HIGH", "Dead cross-reference: 'RIGHTS RESERVED BY LANDLORD' section does not exist",
     None, _a2),
    bool_check("A2b", "HIGH", "Dead cross-reference: 'INSPECTIONS...' missing the leading 'ENTRY FOR'",
               lambda t: bool(re.search(r'entitled[,]?\s*[""]?\s*INSPECTIONS,\s*REPAIRS', t, re.I))
               or bool(re.search(r'REPAIRS AND INSTALLATION[,""]', t))),
    bool_check("A3", "HIGH", "Dead cross-reference: section 'ALL RISK PROPERTY INSURANCE' does not exist",
               lambda t: bool(re.search(r'entitled[,]?\s*[""]?\s*ALL RISK PROPERTY INSURANCE', t, re.I))),
    bool_check("A9", "HIGH", "Prevailing-party carve-out cites DEFAULT OF TENANT; fee rule lives in REMEDIES",
               lambda t: bool(re.search(r'Except as set forth in the section of this Lease entitled\s*[""]?DEFAULT OF TENANT', t, re.I))),
    bool_check("A5a", "HIGH", "'Project' used but never defined",
               lambda t: 'Project' in t and not _defined(t, 'Project')),
    bool_check("A5b", "HIGH", "'Building' used but never defined",
               lambda t: 'Building' in t and not _defined(t, 'Building')),
    bool_check("A5c", "HIGH", "'Business Day' used but never defined",
               lambda t: 'Business Day' in t and not _defined(t, 'Business Days?')),
    bool_check("A4a", "HIGH", "CERCLA miscited as 42 U.S.C. 9061 (correct: 9601)",
               lambda t: '9061' in t),
    bool_check("A4b", "HIGH", "HMTA cited at obsolete 49 U.S.C. 1802 (recodified 1994 at 5101)",
               lambda t: bool(re.search(r'49 U\.?\s?S\.?\s?C\.?\s*(Section|§)?\s*1802', t))),
    bool_check("A8", "HIGH", "Authority clause limited to corporations (tenants are LLCs/individuals)",
               lambda t: bool(re.search(r'If Tenant is or will be a corporation', t, re.I))),
    bool_check("A10", "HIGH", "'Delay in Commencement' circular against a fixed Commencement Date",
               lambda t: bool(re.search(r'Delay in Commencement', t, re.I))),
    bool_check("B2", "HIGH", "Mitigation disclaimer unqualified (Frenchtown v. Lemstone exposure)",
               lambda t: bool(re.search(r'no obligation to relet', t, re.I))
               and not re.search(r'required by applicable law', t, re.I)),
    bool_check("B3", "MED", "Acceleration without credit for reletting proceeds / fair rental value",
               lambda t: bool(re.search(r'accelerate and recover', t, re.I))
               and not re.search(r'net proceeds of any reletting|fair rental value', t, re.I)),
    bool_check("B4", "MED", "Holdover formula ambiguous (200% applied to accrued arrears)",
               lambda t: bool(re.search(r'two hundred percent \(200%\) of the amount of \(a\)', t, re.I))),
    bool_check("B5", "MED", "HVAC replacement responsibility never affirmatively allocated",
               lambda t: not re.search(r'responsible for replacement of the heating', t, re.I)),
    bool_check("B6a", "MED", "CGL general aggregate limit not stated",
               lambda t: not re.search(r'general aggregate', t, re.I)),
    bool_check("B6b", "MED", "Employer's Liability limit not stated",
               lambda t: not re.search(r"Employer.s Liability", t, re.I)),
    bool_check("B6c", "MED", "No annual COI delivery obligation (certificates only pre-possession)",
               lambda t: not re.search(r'renewal certificates|annually during the Lease Term', t, re.I)),
    bool_check("B8", "MED", "Water supplied 'at Tenant's expense' with no billing mechanism",
               lambda t: bool(re.search(r'water sufficient for drinking', t, re.I))
               and not re.search(r'flat rate of \$', t, re.I)),
    bool_check("B11", "MED", "Guarantor/co-tenant mismatch: 'any guarantor' language with no guaranty and no co-tenant conform",
               lambda t: bool(re.search(r'any guarantor of this Lease', t, re.I))
               and not re.search(r'Guaranty of Lease|GUARANTY', t)
               and not re.search(r'any person or entity comprising Tenant', t, re.I)),
    bool_check("C1", "MED", "No no-recording clause",
               lambda t: not re.search(r'shall not record this Lease', t, re.I)),
    bool_check("C2", "MED", "No Landlord default notice-and-cure standard",
               lambda t: not re.search(r'Landlord shall not be in default', t, re.I)),
    bool_check("C3", "MED", "No force majeure clause",
               lambda t: not re.search(r'force majeure', t, re.I)),
    bool_check("C4", "LOW", "No OFAC / sanctions representation",
               lambda t: not re.search(r'Foreign Assets Control|OFAC', t, re.I)),
    bool_check("C5", "MED", "No counterparts / electronic signature clause",
               lambda t: not re.search(r'counterpart', t, re.I)),
    bool_check("C6", "LOW", "No 'time is of the essence' clause",
               lambda t: not re.search(r'[Tt]ime is of the essence', t)),
    bool_check("C7", "LOW", "No personal property tax allocation to Tenant",
               lambda t: not re.search(r'taxes and assessments levied on Tenant', t, re.I)),
    bool_check("C8", "HIGH", "No Exhibit A premises depiction / stipulated square footage",
               lambda t: not re.search(r'Exhibit A', t)),
    bool_check("F1", "LOW", "'his agents' - Landlord is an LLC",
               lambda t: 'his agents, employees and invitees' in t),
    bool_check("F2", "LOW", "'succeeding Lease or succeeding tenant'",
               lambda t: bool(re.search(r'succeeding Lease or succeeding tenant', t, re.I))),
    bool_check("F3", "LOW", "'a comparable publications'",
               lambda t: 'a comparable publications' in t),
    bool_check("F4", "LOW", "'Interior lighting' stray mid-sentence capital",
               lambda t: 'Interior lighting' in t),
    bool_check("F5", "LOW", "'under seal' - Ohio abolished private seals",
               lambda t: bool(re.search(r'under seal', t, re.I))),
    bool_check("F7", "HIGH", "Fragile numeric self-reference ('this Section N') — breaks when sections shift",
               lambda t: bool(re.search(r'this Section \d+', t))),
    bool_check("F8", "LOW", "Default interest lacks usury savings clause (lesser-of max lawful rate)",
               lambda t: bool(re.search(r'eighteen percent \(18%\) per annum', t))
               and not re.search(r'maximum rate permitted by', t, re.I)),
    # F9 is ctx-aware: norm() would have stripped the very character it looks
    # for. See _f9.
    ("F9", "LOW", "Non-breaking-space artifacts in operative text", None, _f9),
    bool_check("F10", "MED", "No venue clause (courts of the county where the Project is located) — v2.5 standard",
               lambda t: 'Venue for any action' not in t),
    bool_check("F11", "HIGH", "Indemnity lacks waiver-of-subrogation carve-out (insurer can bypass the mutual waiver) — v2.5 standard",
               lambda t: 'waived pursuant to the waiver of subrogation' not in t),
    bool_check("F12", "MED", "'Governmental Agency' or 'Building Standard' used but undefined — v2.5 standard",
               lambda t: (('Governmental Agency' in t and not _defined(t, 'Governmental Agency'))
                          or (re.search(r'[Bb]uilding [Ss]tandard', t) and not _defined(t, 'Building Standard')))),
    bool_check("F13", "MED", "Operating Costs lack separate-billing exclusion (flat-fee water double-recovery risk) — v2.5 standard",
               lambda t: 'increase over base year' in t and 'shall not include amounts separately billed' not in t),
    bool_check("F6", "LOW", "Late fee runs on Business Days, cure on calendar days, and 'Business Day' is undefined",
               lambda t: bool(re.search(r'five \(5\) Business Days following the date when due', t, re.I))
               and not _defined(t, 'Business Days?')),
    bool_check("F14", "MED", "Insurance not modernized: 'All Risk' without '(Special Form)' — v2.6 standard",
               lambda t: 'All Risk' in t and '(Special Form)' not in t),
    bool_check("F15", "MED", "Landlord exculpation lacks manager/member/officer/agent enumeration — v2.6 standard",
               lambda t: 'No other person or entity shall be liable' in t
               and 'manager, member, officer, employee or agent of Landlord' not in t),
    bool_check("F16", "MED", "Assignment/sublease lacks excess-rent (profit) capture — v2.6 standard",
               lambda t: bool(re.search(r'assign or otherwise transfer this Lease', t, re.I))
               and 'of such excess' not in t),
    bool_check("F17", "MED", "HVAC servicing without continuous annual preventative-maintenance contract — v2.6 standard",
               lambda t: bool(re.search(r'serviced on a semiannual basis', t, re.I))
               and 'preventative-maintenance contract' not in t),
    # F18 is ctx-aware: it reads meta["footer"], not body text. See _f18.
    ("F18", "LOW", "Footer lacks the ORA Master Lease form-version tag — v2.6 standard",
     None, _f18),
    # v2.7 standards (2026-10-06). B7 passes as soon as ANY Tenant notice-address
    # paragraph exists, so it never saw the NOTICES (B) clause still routing
    # Tenant notices to the Demised Premises only — F19 closes that gap.
    bool_check("F19", "HIGH", "NOTICES (B) sends Tenant notices to the Demised Premises only, overriding the Tenant notice address — v2.7 standard",
               lambda t: bool(re.search(r'if to Tenant,\s+at the Demised Premises\s*[.;]', t, re.I))),
    bool_check("F20", "MED", "Escalating rent with no controlling rent schedule — v2.7 standard (schedule mandatory)",
               lambda t: bool(re.search(r'second Lease Year', t, re.I))
               and (('[OPTIONAL: ATTACH RENT SCHEDULE' in t)
                    or not re.search(r'set forth in the following schedule|RENT SCHEDULE', t, re.I))),
    # F21 is ctx-aware (v2.11.3): late-signing clause OR fixed date OR later-of. See _f21.
    ("F21", "MED", "Commencement Date blank/placeholder, or neither fixed, 'later of [date] and execution', nor covered by the late-signing clause — v2.7 standard",
     None, _f21),
]

# This skill's own token pattern, deliberately NOT the shared module's default
# (which adds '_' to the class and caps the run at 40 chars). Swapping it would
# be an unrequested, unverified change to what counts as an unfilled token, so
# the local regex stays in force. Pinned by
# tests/test_lease_qc.py::test_local_token_regex_is_preserved_not_the_shared_default.
TOKEN_RE = re.compile(r"\[[A-Z][A-Z0-9 /,.'&-]{2,}\]")
# TOKEN_RE stops at a dash, a middle dot, a semicolon, an underscore, a curly apostrophe or a lower-case
# letter, so "[UNIT ADDRESS -- 384 to 420]" and the masters' "[OPTIONAL MODULE ...]" notes got through.
# This one opens with a word in capitals, or is a numbered choice ("[2203 A Road / 2205 B Drive]").
# lease-generation's xref_audit.SQUARE is the same pattern; keep them in step.
LONG_TOKEN_RE = re.compile(r"\[\s*(?:[A-Z][A-Z0-9 /,.'&-]{2,}|[A-Z][A-Z][^\[\]]{0,600}|\d[^\[\]]{0,300}\s/\s[^\[\]]{0,300})\]")
# lease-generation's clause modules mark blanks {PARAM}, and choices {a|b} or {optional words}.
# No finished ORA .docx has braces. A scanned PDF does, because OCR misreads "(x)" as "{x}" and
# "(SEAL)" as "{SEAL}", so there only a plain {PARAMETER_NAME} counts.
PARAM_RE = re.compile(r"\{[^{}]{1,600}\}")
PARAM_PDF_RE = re.compile(r"\{(?!SEAL\})[A-Z][A-Z0-9_]+\}")


# The one bracketed drafting note that is REQUIRED to survive into an execution copy:
# FP8 demands it in the optional TENANT BACKUP POWER AND ENERGY STORAGE module, so T1
# must not read it as an unfilled token (Gabriel, 2026-10-17: exempt this exact note
# from T1). Exact match only -- any other bracketed token still trips T1.
T1_EXEMPT_TOKENS = frozenset({"[COUNSEL REVIEW REQUIRED BEFORE FIRST USE]"})


def _t1(ctx):
    """Unfilled template tokens remain — scanned in the BODY *and* the FOOTER.

    T1 was previously synthesized ad hoc inside the old scan() only when tokens
    were found; it is now registered once and evaluated like every other check,
    so it appears in --json and in the checks_run denominator.

    It is NOT registered via ora_doc_qc.unfilled_token_check(), for one reason:
    that helper scans ctx["raw"] alone, and extract(want_footer=True) routes
    footer text to ctx["meta"]["footer"], a channel the helper never reads. The
    pre-retrofit text_of() covered the footer by splicing it onto the body; the
    splice is gone (it caused its own false BLOCK — see the module docstring),
    so the footer must be scanned explicitly or the coverage silently vanishes.
    That is not hypothetical: ORA's own v2.6 master carries
    '[PREMISES ADDRESS]' and '[TENANT ENTITY]' in word/footer2.xml and
    word/footer3.xml, so a lease drafted from it with the body filled and the
    footer left untouched would clear a body-only T1 and go out for signature
    with both tokens printed on every page — the exact failure this BLOCK
    exists to prevent. Pinned by
    tests/test_lease_qc.py::TestTokenGate::test_unfilled_footer_tokens_block_a_filled_body_lease.

    The two gates ('_TEMPLATE' in the filename, --allow-tokens), the BLOCK
    severity, and the detail-string shape are reproduced from the shared helper
    verbatim; only the scanned text differs.
    """
    if ctx.get("is_template") or ctx.get("allow_tokens"):
        return None
    hay = ctx["raw"] + "\n" + ctx["meta"].get("footer", "")
    braces = PARAM_PDF_RE if ctx["meta"].get("format") == "pdf" else PARAM_RE
    found = set(TOKEN_RE.findall(hay)) | set(LONG_TOKEN_RE.findall(hay)) | set(braces.findall(hay))
    toks = sorted({" ".join(t.split()) for t in found} - T1_EXEMPT_TOKENS)
    toks = [t if len(t) <= 60 else t[:57] + "..." for t in toks]
    if not toks:
        return None
    shown = ", ".join(toks[:6]) + ("..." if len(toks) > 6 else "")
    return f"{len(toks)} unfilled token(s): {shown}"


CHECKS.append(("T1", "BLOCK", "Unfilled template tokens remain", None, _t1))
CHECKS.append(("T2", "BLOCK", "Footer FILENAME/DOCPROPERTY field names a different tenant",
               None, _t2))


# ==========================================================================
# Class 5d -- INTERNAL CONSISTENCY / EXECUTION READINESS (added v2.8)
# ==========================================================================
# T3 / T4 / D1 / D2 read only what extract(want_footer=True) already
# provides (ctx["raw"], ctx["t"], ctx["meta"]["footer"], ctx["name"]);
# tools/ora_doc_qc.py is untouched. (The v2.8 brief called the last two
# "C1"/"C2"; those IDs already exist at v2.6 -- Class 6 no-recording and
# default-cure -- so they ship as D1/D2 and no existing ID changes.)

# ctx carries only the file's BASENAME (ctx["name"]), so T4's embedded-drawing
# test (word/media/ count) cannot open the docx from ctx alone. main() and
# --loi-audit register each scanned path here first; a check that finds no
# entry degrades to its phrase-only behavior (documented in T4).
_SCAN_PATHS = {}


def register_scan_path(path):
    _SCAN_PATHS[os.path.basename(str(path))] = str(path)


def _docx_media_count(ctx):
    path = _SCAN_PATHS.get(ctx.get("name"))
    if not path or ctx["meta"].get("format") != "docx":
        return None
    try:
        with zipfile.ZipFile(path) as z:
            return sum(1 for n in z.namelist()
                       if n.startswith("word/media/") and not n.endswith("/"))
    except Exception:                                               # noqa: BLE001
        return None


_BLANK_RE = re.compile(r"_{5,}")
# Signing-time labels. `Date:`/`Name:` must not be preceded by another word
# ("Commencement Date: ____" is an operative blank, not a signing line).
_SIGN_LABEL_RE = re.compile(
    r"Signature|\bSigned\b|\bBy\s*:|(?<![A-Za-z]\s)Date\s*:|Print\s+Name|"
    r"(?<![A-Za-z]\s)Name\s*:|\bTitle\s*:|\bIts\s*:|\bInitials\b|\bWitness|"
    r"\bNotary\b|commission\s+expires|\bday\s+of\b|,\s*20_|\(SEAL\)",
    re.I)


_DAY_OF_RE = re.compile(r"\bday\s+of\b", re.I)
_OPERATIVE_RE = re.compile(r"\b(?:rent|commenc|expir|term|deposit)", re.I)


def _t3(ctx):
    """Unfilled underscore blanks in an execution copy (body + footer).

    Severity is HIGH, not BLOCK: a blank tenant `ATTN:` line is a notice
    defect a party can cure by hand, not a fabricated-verdict risk like an
    unfilled [TOKEN] (T1, BLOCK). Execution copies legitimately carry blank
    signature/date lines, so a run of underscores is exempt when its line --
    or, for a bare rule line, the line above it -- carries a signing-time
    label (Signature, Signed, By:, Date:, Print Name, Name:, Title:, Its:,
    'day of', ', 20__', (SEAL)). Everything else (ATTN:, Email:, notice
    addresses, a rent/deposit/SF/parcel/commencement blank) fires.
    Gated like T1: silent on `_TEMPLATE` files and under --allow-tokens.
    """
    if ctx.get("is_template") or ctx.get("allow_tokens"):
        return None
    hits = []
    for hay in (ctx["raw"], ctx["meta"].get("footer", "")):
        lines = hay.replace("\xa0", " ").split("\n")
        for i, line in enumerate(lines):
            for m in _BLANK_RE.finditer(line):
                pre = line[:m.start()]
                # Judge THIS blank by the label nearest it: the 40 chars
                # before, plus (for a bare rule line) the line above and the
                # caption after ("_____ Signature"). A label elsewhere on the
                # line does not excuse it ("Email: ____  By: ____").
                scope = pre[-40:]
                if not pre.strip():
                    scope = ((lines[i - 1][-40:] if i > 0 else "") + " "
                             + line[m.end():m.end() + 25] + " "
                             + (lines[i + 1][:30] if i + 1 < len(lines) else ""))
                if _SIGN_LABEL_RE.search(scope):
                    continue
                if (_DAY_OF_RE.search(line)
                        and not _OPERATIVE_RE.search(line)
                        and line[m.end():m.end() + 12].lstrip("_ ,").startswith("20")):
                    continue                     # ', 20__' tail of a date-fill line
                lead = re.sub(r"\s+", " ", _BLANK_RE.sub("", pre))[-30:].strip()
                hits.append(f'"{lead} {m.group(0)[:8]}..."'.replace('" ', '"', 1) if lead
                            else f'"{m.group(0)[:8]}..."')
    if not hits:
        return None
    shown = "; ".join(hits[:6]) + ("..." if len(hits) > 6 else "")
    return f"{len(hits)} unfilled blank(s): {shown}"


_STUB_PHRASE_RE = re.compile(
    r"TO BE ATTACHED|TO BE INSERTED|TO BE PROVIDED|\[ATTACH|PLACEHOLDER", re.I)
_EXHIBIT_HEAD_RE = re.compile(
    r"^\s*((?:EXHIBIT\s+[A-Z]\b|SCHEDULE\s+[A-Z](?:-?\d+)?\b)[^\n]{0,60})$", re.I)


def _t4(ctx):
    """Exhibit / schedule stubs left in an execution copy (BLOCK).

    Fires on a stub phrase (TO BE ATTACHED [PRIOR TO EXECUTION], TO BE
    INSERTED, TO BE PROVIDED, [ATTACH..., PLACEHOLDER) anywhere in body or
    footer, and on an EXHIBIT X / SCHEDULE X[-n] heading whose text (to the
    next such heading or end of document) is under 40 words -- unless the
    docx embeds a drawing (word/media/). The media count needs the file path,
    which ctx does not carry; main()/--loi-audit register it via
    register_scan_path(). Without a registered path (e.g. a caller running
    CHECKS through ora_doc_qc.scan() directly) the heading-stub test is
    skipped and only the phrase test runs. Templates pass by design."""
    if ctx.get("is_template"):
        return None
    hay = (ctx["raw"] + "\n" + ctx["meta"].get("footer", "")).replace("\xa0", " ")
    hay = re.sub(r"[ \t]+", " ", hay)
    m = _STUB_PHRASE_RE.search(re.sub(r"\s+", " ", hay))
    if m:
        letter = ""
        pre = re.sub(r"\s+", " ", hay)[:m.start()]
        heads = re.findall(r"(EXHIBIT\s+[A-Z]\b|SCHEDULE\s+[A-Z](?:-?\d+)?\b)", pre, re.I)
        if heads:
            letter = f"{heads[-1].upper()}: "
        return f'{letter}stub phrase "{m.group(0)}" remains'
    media = _docx_media_count(ctx)
    if media is None or media > 0:
        return None
    lines = ctx["raw"].replace("\xa0", " ").split("\n")
    heads = [(i, hm.group(1).strip()) for i, ln in enumerate(lines)
             if len(ln.split()) <= 10 and (hm := _EXHIBIT_HEAD_RE.match(ln))]
    for n, (i, title) in enumerate(heads):
        end = heads[n + 1][0] if n + 1 < len(heads) else len(lines)
        words = len(" ".join(lines[i + 1:end]).split())
        if words == 0 and n + 1 < len(heads) and not any(lines[i + 1:heads[n + 1][0]]):
            continue                             # exhibit LIST / TOC, not a stub
        if words < 40:
            return f"{title.upper()}: heading with only {words} word(s) of content and no embedded drawing"
    return None


# ---- D1: BASIC LEASE INFORMATION <-> body drift ---------------------------

_UTIL_WORDS = {"electric": "electric", "electricity": "electric", "gas": "gas",
               "water": "water", "sewer": "sewer", "trash": "trash"}


def _bli_block(raw):
    """(bli_lines, rest_text). The block runs from the BASIC LEASE INFORMATION
    heading to the first blank line after >=3 'Label: value' lines, or to a
    'This Basic Lease Information' / 'THIS LEASE' line."""
    text = raw.replace("\xa0", " ")
    lines = text.split("\n")
    start = next((i for i, ln in enumerate(lines)
                  if re.match(r"\s*BASIC LEASE INFORMATION\s*$", ln, re.I)), None)
    if start is None:
        return None, text
    block, end = [], len(lines)
    for j in range(start + 1, len(lines)):
        ln = lines[j]
        if re.match(r"\s*(This Basic Lease Information|THIS LEASE\b)", ln):
            end = j + 1
            break
        if not ln.strip():
            if len(block) >= 3:
                end = j
                break
            continue
        block.append(ln)
    return block, "\n".join(lines[end:])


def _bli_values(block):
    out = {}
    for ln in block:
        m = re.match(r"\s*([A-Za-z][A-Za-z '’/()0-9-]*?)\s*:\s*(.+)$", ln)
        if m:
            out[re.sub(r"\s+", " ", m.group(1)).lower().replace("’", "'")] = m.group(2).strip()
    return out


def _bli_get(vals, *prefixes):
    for k, v in vals.items():
        if any(k.startswith(p) for p in prefixes):
            return v
    return None


def _money(s):
    m = re.search(r"\$\s*([\d,]+(?:\.\d+)?)", s or "")
    return float(m.group(1).replace(",", "")) if m else None


def _pct(s):
    m = re.search(r"(\d+(?:\.\d+)?)\s*%", s or "")
    return float(m.group(1)) if m else None


def _money_matches(text, pattern):
    return [m.group(0) for m in re.finditer(pattern, text, re.I | re.S)]


def _d1(ctx):
    """BASIC LEASE INFORMATION values that disagree with the body (MED).

    Applies only when a BASIC LEASE INFORMATION block exists (v2.5+ paper).
    For each label the BLI states, the body is searched for the matching
    statement; a label drifts only when the body states a value for it and
    none equals the BLI value (an absent body statement or a token-valued BLI
    line is silent -- absence is Class 6's job, tokens are T1's). Dollars are
    compared to the cent via _find_dollar_amount."""
    block, rest = _bli_block(ctx["raw"])
    if not block:
        return None
    vals = _bli_values(block)
    body = re.sub(r"\s+", " ", rest.replace("\xa0", " "))
    drifts = []

    def money_label(label, bli_v, pat):
        amt = _money(bli_v)
        if amt is None or "[" in (bli_v or ""):
            return
        spans = _money_matches(body, pat)
        if not spans or any(_find_dollar_amount(s, amt) for s in spans):
            return
        found = re.search(r"\$\s*[\d,]+(?:\.\d+)?", spans[0]).group(0)
        drifts.append(f"{label}: BLI ${amt:,.2f} vs body {found}")

    def pct_label(label, bli_v, pat):
        want = _pct(bli_v)
        if want is None or "[" in (bli_v or ""):
            return
        got = [float(x) for x in re.findall(pat, body, re.I | re.S)]
        if got and want not in got:
            drifts.append(f"{label}: BLI {want:g}% vs body {got[0]:g}%")

    money_label("Security Deposit", _bli_get(vals, "security deposit"),
                r"security\s+deposit[^.$]{0,120}\$\s*[\d,]+(?:\.\d+)?")
    money_label("Monthly Rent", _bli_get(vals, "monthly rent", "monthly base rent"),
                r"monthly\s+(?:base\s+)?rent[^.$]{0,80}\$\s*[\d,]+(?:\.\d+)?")
    money_label("Annual Base Rent", _bli_get(vals, "annual base rent"),
                r"annual\s+base\s+rent[^.$]{0,80}\$\s*[\d,]+(?:\.\d+)?")
    pct_label("Tenant's Proportionate Share", _bli_get(vals, "tenant's proportionate share"),
              r"proportionate\s+share[^.%]{0,120}?(\d+(?:\.\d+)?)\s*%")
    pct_label("Late Fee", _bli_get(vals, "late fee"),
              r"late\s+(?:fee|charge)[^.%]{0,120}?(\d+(?:\.\d+)?)\s*%")
    pct_label("Default Interest", _bli_get(vals, "default interest"),
              r"(?:default\s+)?interest[^.%]{0,80}?(\d+(?:\.\d+)?)\s*%\s*"
              r"(?:per\s+annum|per\s+year|annually|a\s+year)")
    pct_label("Escalation", _bli_get(vals, "escalation"),
              r"(?:escalat|annual\s+increase)[^.%]{0,100}?(\d+(?:\.\d+)?)\s*%")

    parking = _bli_get(vals, "parking")
    pm = re.search(r"\d+", parking or "")
    if pm and "[" not in parking:
        want = int(pm.group(0))
        got = [int(x) for x in re.findall(
            r"(\d+)\)?\s*(?:overnight\s+)?(?:vehicles?|parking\s+spaces?)", body, re.I)]
        if got and want not in got:
            drifts.append(f"Parking: BLI {want} vs body {got[0]}")

    util = _bli_get(vals, "utilities")
    if util and "[" not in util:
        bli_set = {v for k, v in _UTIL_WORDS.items()
                   if re.search(r"\b" + k + r"\b", util, re.I)}
        sec = re.search(r"^\s*SERVICES AND UTILITIES\.?\s*$(.*?)(?=^\s*[A-Z][A-Z ,&'-]{6,}\.?\s*$|\Z)",
                        _linewise_of(rest.replace("\xa0", " ")), re.M | re.S)
        if bli_set and sec:
            sents = [s for s in re.split(r"(?<=[.;])\s+", sec.group(1))
                     if re.search(r"\b(pay|paid|bill|billed|charge|charged|cost|responsible)\b", s, re.I)]
            body_set = {v for s in sents for k, v in _UTIL_WORDS.items()
                        if re.search(r"\b" + k + r"\b", s, re.I)}
            if body_set and body_set != bli_set:
                drifts.append("Utilities: BLI {" + ", ".join(sorted(bli_set)) +
                              "} vs body {" + ", ".join(sorted(body_set)) + "}")
    if not drifts:
        return None
    return f"{len(drifts)} drifted label(s): " + "; ".join(drifts)


# ---- D2: rent-schedule arithmetic ----------------------------------------

_AMT = r"\$\s*[\d,]+(?:\.\d+)?"
_ROW_RE = re.compile(
    r"((?:Lease\s+)?Years?\s*\d+(?:\s*-\s*\d+)?|Months?\s*\d+\s*-\s*\d+|"
    r"\d{1,2}/\d{1,2}/\d{2,4}\s*-\s*\d{1,2}/\d{1,2}/\d{2,4})\s*[|:]?\s*"
    r"((?:" + _AMT + r")(?:\s*\|?\s*(?:per\s+year\s*)?(?:" + _AMT + r")){1,3})", re.I)


def _cents(x):
    return Decimal(str(x)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _d2(ctx):
    """Rent-schedule arithmetic (HIGH). Skips silently when no schedule table
    is found (legacy paper -- Class 6 flags the missing table).

    Year 1: round(PSF x RSF, 2) must equal the row-1 annual (within the
    half-cent-per-SF a 2-dp PSF can hide) and round(annual/12, 2) the row-1
    monthly. Later rows: every row must reproduce under ONE method to the
    cent -- (i) annual x (1+e), monthly = annual/12; (ii) monthly x (1+e)
    rounded each year, annual = monthly x 12. A row matching neither method,
    or rows that each match a method but not the same one, FAIL (the mixed
    case is excused only by a 'schedule controls' clause). PSF/RSF/e come from
    the BLI or the RENT text; any missing input skips just the test that
    needs it."""
    t = ctx["t"]
    rows, stepped, own = [], [], {}
    found = list(_ROW_RE.finditer(t))
    # Only beside the schedule: every ORA form has "abate" in its casualty clause.
    near = t[max(0, found[0].start() - 300):found[-1].end() + 300] if found else ""
    abated = re.search(r"\babat|\bfree\s+rent\b|\brent[- ]free\b", near, re.I)
    for m in found:
        per = m.group(1)
        rng = re.search(r"(\d+)\s*-\s*(\d+)", per)
        spanned = 1
        if rng and re.match(r"(?:Lease\s+)?Years", per, re.I) and int(rng.group(2)) > int(rng.group(1)):
            spanned = int(rng.group(2)) - int(rng.group(1)) + 1
        # A PSF column may sit beside annual and monthly, in either order:
        # the two LARGEST amounts are annual (max) and monthly (min).
        every = [_cents(a.replace("$", "").replace(",", "").strip()) for a in re.findall(_AMT, m.group(2))]
        amts = sorted(every, reverse=True)[:2]
        derived = len(amts) == 2 and amts[1] * 50 < amts[0]
        if derived:
            amts = [amts[0], _cents(amts[0] / 12)]      # small figure is a PSF, not monthly
        row = (re.sub(r"\s+", " ", per), amts[0], amts[-1])
        if derived:
            every = []                                  # no monthly is stated: nothing to compare
        months = 12 * spanned
        if rng and re.match(r"Months?", per, re.I):
            months = int(rng.group(2)) - int(rng.group(1)) + 1
        own[row] = (every, months)
        if spanned > 1 or stepped:
            # From the first multi-year row on, the year-to-year escalation test has no steps to
            # follow; each row is still checked against itself.
            stepped.append(row + (spanned,))
        else:
            rows.append(row)
    if not rows and not stepped:
        return None

    def mismatch(name, a, m, *_):
        # A row that states annual and monthly must agree under either rounding method (half a cent
        # a month; half a dollar when the monthly is a whole-dollar figure). A multi-year or
        # month-range row may state the total for its period, and extra columns (CAM, PSF) are
        # allowed: one reconciling pair is enough. An abated month makes the year's total differ.
        amounts, months = own[(name, a, m)]
        for hi in amounts:
            for lo in amounts:
                cent = Decimal("0.5") if lo == lo.to_integral_value() else Decimal("0.005")
                if lo < hi and any(abs(hi - lo * n) <= cent * n for n in (12, months) if n > 1):
                    return None
        if abated or len(set(amounts)) < 2:
            return None
        return f"{name} annual ${a:,} != monthly ${m:,} x 12 = ${_cents(m * 12):,}"

    e = None
    for pat in (r"escalat\w*[^.%]{0,100}?(\d+(?:\.\d+)?)\s*%",
                r"(\d+(?:\.\d+)?)\s*%[^.]{0,60}(?:escalat|annual(?:ly)?\s+increase|per\s+lease\s+year)"):
        em = re.search(pat, t, re.I)
        if em:
            e = Decimal(em.group(1)) / 100
            break
    # PSF must sit in a rent sentence: a TI allowance "$5.00 per square foot"
    # elsewhere in the lease is not the rental rate.
    psf = re.search(r"rent[^.$]{0,100}?\$\s*(\d+(?:\.\d+)?)\s*(?:per|/)\s*(?:rentable\s+)?"
                    r"(?:square\s+foot|square\s+feet|RSF|SF)\b", t, re.I)
    rsf = re.search(r"Premises[^.]{0,200}?([\d,]{3,7})\s*(?:rentable\s+)?"
                    r"(?:square\s+feet|RSF|SF)\b", t, re.I)
    problems = [p for p in (mismatch(*r) for r in stepped) if p]
    if not rows:
        return "; ".join(problems) or None
    name1, a1, m1 = rows[0]
    if psf and rsf:
        rsf_n = Decimal(rsf.group(1).replace(",", ""))
        exp = _cents(Decimal(psf.group(1)) * rsf_n)
        tol = Decimal("0.005") * rsf_n
        if abs(exp - a1) > tol:
            problems.append(f"{name1} annual ${a1:,} != PSF ${psf.group(1)} x {rsf_n:,} RSF = ${exp:,}")
    if _cents(a1 / 12) != m1:
        problems.append(f"{name1} monthly ${m1:,} != annual/12 = ${_cents(a1 / 12):,}")

    later = rows[1:]
    if later:
        if e is None or e == 0:
            if e == 0 and any((a, m) != (a1, m1) for _, a, m in later):
                bad = next(r for r in later if (r[1], r[2]) != (a1, m1))
                problems.append(f"flat schedule (0% escalation) but {bad[0]} is "
                                f"${bad[1]:,} / ${bad[2]:,}, not ${a1:,} / ${m1:,}")
            elif e is None and all((a, m) == (a1, m1) for _, a, m in later):
                pass
            elif e is None:
                # Escalation unknown: the steps cannot be verified, each row's own arithmetic can.
                problems += [p for p in (mismatch(*r) for r in later) if p]
        else:
            controls = bool(re.search(r"schedule\s+(?:shall\s+)?control", t, re.I))
            sets, exp_i, exp_ii = [], [], []
            pa, pm_, ca = a1, m1, a1
            for n, (name, a, m) in enumerate(later, start=1):
                pa = _cents(pa * (1 + e))                       # (i) chained annual
                closed = _cents(ca * (1 + e) ** n)              # (i) closed-form
                mi = _cents(pa / 12)
                pm_ = _cents(pm_ * (1 + e))                     # (ii) monthly
                ai_i = _cents(pm_ * 12)
                ok_i = (a, m) == (pa, mi) or (a, m) == (closed, _cents(closed / 12))
                ok_ii = (a, m) == (ai_i, pm_)
                sets.append(({"i"} if ok_i else set()) | ({"ii"} if ok_ii else set()))
                exp_i.append((name, pa, mi))
                exp_ii.append((name, ai_i, pm_))
            bad = next((k for k, s in enumerate(sets) if not s), None)
            if bad is not None:
                name, a, m = later[bad]
                problems.append(
                    f"{name} found ${a:,} / ${m:,}; expected (i annual-compounded) "
                    f"${exp_i[bad][1]:,} / ${exp_i[bad][2]:,}, (ii monthly-rounded) "
                    f"${exp_ii[bad][1]:,} / ${exp_ii[bad][2]:,}")
            elif not (set.intersection(*sets)) and not controls:
                k = next(k for k in range(1, len(sets)) if not (sets[0] & sets[k]))
                name, a, m = later[k]
                problems.append(f"{name} follows a different rounding method than "
                                f"{later[0][0]} (found ${a:,} / ${m:,}; the two methods "
                                f"diverge and the lease has no 'schedule controls' clause)")
    if not problems:
        return None
    return "; ".join(problems)


CHECKS.append(("T3", "HIGH", "Unfilled underscore blanks remain in an execution copy",
               None, _t3))
CHECKS.append(("T4", "BLOCK", "Exhibit/schedule stub or placeholder remains",
               None, _t4))
CHECKS.append(("D1", "MED", "Basic Lease Information value drifts from the body",
               None, _d1))
CHECKS.append(("D2", "HIGH", "Rent schedule arithmetic does not reproduce",
               None, _d2))


# ==========================================================================
# FORM MODES -- v2.7 long-form NNN line vs v3.0 short-form MG line (v3.0)
# ==========================================================================
# CHECKS above is the v2.7 registry and is NOT modified by anything below: a
# document resolved to the v2.7 family with no form conflict is scanned with
# exactly CHECKS (same 60 checks, same IDs, same severities, same output).
#
# The v3.0 master (ORA_MasterLease_ShallowBay_MultiTenantMG_v3.0) is a
# ~6,500-word rewrite, not an edit of v2.7. Measured 2026-10-15: the
# unmodified v2.7 scanner already reported "0 of 60" on the v3.0 master and
# all four v3.0 property templates -- that is the "lease_qc 0/60" in the
# 2026-10-08 v3.0 run memo -- but eleven of those passes were VACUOUS: the
# check's v2.7 trigger phrase does not occur in v3.0 wording, so the check
# never looked at the v3.0 provision at all (A7, B2, B3, B8, F6, F13, F14,
# F15, F16, F17, F20). v3.0 mode re-anchors each of those to v3.0 wording
# (same ID, label suffixed "-- v3.0 anchor"), marks F16 N/A because v3.0
# deliberately removed the provision it requires, and adds v3.0-only form
# checks F0 and F22-F26.

FORM_FAMILIES = ("v2.7", "v3.0")
_FOOTER_VER_RE = re.compile(r"ORA Master Lease v(\d+)\.(\d+)")

# Section headings that exist in one line and not the other (re.M on
# _linewise text). Two or more hits on one side, and fewer than two on the
# other, decides the structural family.
_STRUCT_MARKERS = {
    "v3.0": (r"^\s*ENTRY AND LANDLORD.S RIGHTS\.",
             r"^\s*SUBORDINATION, ATTORNMENT AND ESTOPPEL\.",
             r"^\s*EXHIBIT B\s*\n\s*RULES AND REGULATIONS\s*$",
             r"^\s*Definitions\.\s+In this Lease:"),
    "v2.7": (r"^\s*RIGHTS RESERVED BY LANDLORD\.",
             r"^\s*FINANCIAL STATEMENTS\.",
             r"^\s*ESTOPPEL CERTIFICATES\.",
             r"^\s*ENTRY FOR INSPECTIONS"),
}


def _family_of(ver):
    if ver is None:
        return None
    return {2: "v2.7", 3: "v3.0"}.get(ver[0])


def detect_form(raw, footer):
    """Read the form line from the footer tag and, independently, from the
    document's section structure. Returns a dict; never guesses a family the
    evidence does not support (None = not determinable)."""
    m = _FOOTER_VER_RE.search(footer or "")
    ver = (int(m.group(1)), int(m.group(2))) if m else None
    lw = _linewise_of(raw or "")
    hits = {fam: sum(1 for p in pats if re.search(p, lw, re.M))
            for fam, pats in _STRUCT_MARKERS.items()}
    struct = None
    if hits["v3.0"] >= 2 and hits["v2.7"] < 2:
        struct = "v3.0"
    elif hits["v2.7"] >= 2 and hits["v3.0"] < 2:
        struct = "v2.7"
    return {"version": f"v{ver[0]}.{ver[1]}" if ver else None, "version_tuple": ver,
            "footer_family": _family_of(ver), "structure_family": struct,
            "structure_hits": hits}


def resolve_form(det, declared=None):
    """(family, conflict_detail_or_None, include_F0).

    Explicit --form: the declared family is scanned, and F0 FAILS (BLOCK) if
    the footer tag or the structure contradicts it, or if neither confirms it.
    Auto: footer family, else structure family, else the legacy v2.7 default
    (preserves every pre-v3.0 result, e.g. a non-lease Exhibit B file); F0 is
    registered only if footer and structure disagree with each other."""
    ff, sf = det["footer_family"], det["structure_family"]
    if declared:
        bad = []
        if ff and ff != declared:
            bad.append(f"footer tag says ORA Master Lease {det['version']} ({ff} line)")
        if sf and sf != declared:
            bad.append(f"section structure is the {sf} line")
        if not ff and not sf:
            bad.append("no ORA Master Lease footer tag and no recognizable form structure")
        detail = (f"--form {declared} declared but " + "; ".join(bad) +
                  " -- this document is not a " + declared + " form; rescan with the "
                  "correct --form (or none, to auto-detect).") if bad else None
        return declared, detail, True
    if ff and sf and ff != sf:
        return ff, (f"footer tag says {det['version']} ({ff} line) but the section "
                    f"structure is the {sf} line -- vintage/footer forensics: the footer "
                    f"was carried onto a different form."), True
    return ff or sf or "v2.7", None, False


def _f0_check(detail):
    def fn(ctx):
        return detail
    return ("F0", "BLOCK", "Form/mode mismatch -- the scan mode does not match this document's form line",
            None, fn)


@functools.lru_cache(maxsize=16)
def _sentences(t):
    """Sentence split of the norm()'d text. Memoised (pure function of `t`): the
    power-rights and v3.0 checks call it ~15 times per scan on the same text."""
    return tuple(re.split(r"(?<=[.;])\s+(?=[A-Z(\[])", t))


def _sent_all(t, *pats):
    """True if ONE sentence matches every pattern (case-insensitive)."""
    return any(all(re.search(p, s, re.I) for p in pats) for s in _sentences(t))


# ---- v3.0 re-anchors of v2.7 checks (same ID, v3.0 wording) --------------

_V3_BASE_YEAR = r"exceed those for the Base Year|over (?:those for )?the Base Year|increase over base year"


def _v3_a7(t):
    if not re.search(_V3_BASE_YEAR, t, re.I):
        return True                     # MG form with no base-year stop at all
    return bool(re.search(r"net base rent|triple[- ]net|\bNNN\b", t, re.I))


def _v3_b2(t):
    for s in _sentences(t):
        if re.search(r"no (?:duty|obligation) to relet", s, re.I) and \
                not re.search(r"required by (?:applicable )?law", s, re.I):
            return True
    return False


def _v3_b3(t):
    for clause in re.split(r";", t):
        if re.search(r"Rent for the (?:rest|remainder|balance) of the Lease Term|accelerate and recover",
                     clause, re.I) and \
                not re.search(r"less the (?:net proceeds of any reletting|fair rental value)|"
                              r"net proceeds of any reletting|fair rental value", clause, re.I):
            return True
    return False


def _v3_b8(t):
    if not re.search(r"Landlord (?:provides|shall provide|furnishes) water|water[^.]{0,60}drinking", t, re.I):
        return False
    return not (_sent_all(t, r"reimburse Landlord|pay Landlord", r"invoice|bill")
                and re.search(r"sub-?meter|Proportionate Share of the (?:Building|Project).s charges|"
                              r"equitable allocation|flat rate of \$", t, re.I))


def _v3_f6(t):
    return bool(re.search(r"\(5\) Business Days (?:following the date when due|after it is due|late)", t, re.I)) \
        and not _defined(t, "Business Days?")


def _v3_f13(t):
    return bool(re.search(_V3_BASE_YEAR, t, re.I)) and not re.search(
        r"excluding (?:any )?costs billed directly to (?:any )?tenant|shall not include amounts separately billed|"
        r"excluding (?:any )?amounts? separately billed", t, re.I)


def _v3_f14(t):
    if not re.search(r"all risks? of physical loss|special form|all risk", t, re.I):
        return True                     # no property-insurance standard at all
    return bool(re.search(r"all risk", t, re.I)) and not re.search(r"special form", t, re.I)


def _v3_f15(t):
    return not (re.search(r"(?:only|solely) out of Landlord.s interest in the (?:Project|Building)", t, re.I)
                and "member, manager, officer, employee or agent of Landlord" in t)


def _v3_f17(t):
    return not re.search(r"preventi(?:ve|ative)[- ]maintenance contract[^.]{0,80}(?:HVAC|heating)|"
                         r"HVAC[^.]{0,80}preventi(?:ve|ative)[- ]maintenance contract", t, re.I)


def _v3_f19(t):
    return bool(re.search(r"if to Tenant,\s+at the (?:Demised )?Premises\s*[.;]|"
                          r"to Tenant only at the (?:Demised )?Premises", t, re.I)) \
        or not re.search(r"TENANT NOTICE ADDRESS:", t)


def _v3_f20(t):
    if not re.search(r"Lease Year after the first|second Lease Year|escalation percentage|"
                     r"per Lease Year, compounded", t, re.I):
        return False
    return ("[OPTIONAL: ATTACH RENT SCHEDULE" in t
            or not re.search(r"set (?:out|forth) in the following schedule", t, re.I)
            or not re.search(r"Rent Schedule controls|schedule (?:shall )?control", t, re.I))


V30_REANCHOR = {
    "A7": ("BLOCK", "Base-year MG form lacks its base-year expense stop, or carries a 'net' label — v3.0 anchor", _v3_a7),
    "B2": ("HIGH", "'No duty to relet' not qualified by 'except to the extent required by law' in the same sentence — v3.0 anchor", _v3_b2),
    "B3": ("MED", "Rent-for-the-rest-of-the-Term remedy without credit for reletting proceeds / fair rental value — v3.0 anchor", _v3_b3),
    "B4": ("MED", "Holdover multiplier applied to accrued arrears ('N% of the amount of (a)') — v3.0 anchor", lambda t: bool(re.search(r"percent \(\d+%\) of the amount of \(a\)", t, re.I))),
    "B8": ("MED", "Landlord-provided water with no invoice reimbursement + measurement mechanism — v3.0 anchor", _v3_b8),
    "F6": ("LOW", "Late fee runs on Business Days and 'Business Day' is undefined — v3.0 anchor", _v3_f6),
    "F13": ("MED", "Operating Costs lack the directly-billed-costs exclusion (double-recovery risk) — v3.0 anchor", _v3_f13),
    "F14": ("MED", "Property insurance not on an all-risk (special form) basis — v3.0 anchor", _v3_f14),
    "F15": ("MED", "Landlord exculpation (interest-in-Project cap + manager/member/officer/employee/agent enumeration) missing — v3.0 anchor", _v3_f15),
    "F17": ("MED", "No continuous HVAC preventive-maintenance contract — v3.0 anchor", _v3_f17),
    "F19": ("HIGH", "Tenant notices routed to the Premises only / no TENANT NOTICE ADDRESS — v3.0 anchor", _v3_f19),
    "F20": ("MED", "Escalating rent without a mandatory, controlling Rent Schedule — v3.0 anchor", _v3_f20),
}

# Checks that are deliberately NOT run in v3.0 mode: the provision they require
# was removed from the v3.0 master by ratified firm-wide position (2026-10-08
# run memo, "Firm-wide positions now set by the master"). Reported as N/A,
# never as a pass and never as a failure.
V30_NA = {
    "F16": "v3.0 deliberately has no excess-rent/profit capture: assignment is sole-discretion "
           "consent with cost reimbursement only (no recapture, profit share or transfer fee) "
           "-- ratified v3.0 position, 2026-10-08 run memo.",
}


# ---- v3.0-only form checks (F22-F26) ---------------------------------------

_V3_XREF_RE = re.compile(r"\bthe ((?:[A-Z][A-Za-z']+)(?: (?:and|of|[A-Z][A-Za-z']+))*) section\b")
_HEAD_CAPS_RE = re.compile(r"^\s*([A-Z][A-Z0-9 ;,&'’-]{2,}?)\.(?:\s|$)", re.M)
_HEAD_RUNIN_RE = re.compile(r"^\s*([A-Z][A-Za-z'’]+(?:[ ;,]+[A-Za-z'’]+){0,6})\.\s{1,3}\S", re.M)


def _v3_f22(ctx):
    """Dead 'the <Name> section' cross-reference (v3.0 refers to sections by
    NAME, never by number). Every name must resolve to a caps heading or a
    run-in sub-heading. Catches, among others, a Specialized Equipment module
    deleted without deleting the references to it."""
    lw = _linewise(ctx).replace("’", "'")
    heads = {h.strip().upper().replace("’", "'") for h in _HEAD_CAPS_RE.findall(lw)}
    heads |= {h.strip().upper() for h in _HEAD_RUNIN_RE.findall(lw)}
    parts = set()
    for h in heads:
        parts |= {p.strip() for p in re.split(r";", h)}
    dead = []
    for name in _V3_XREF_RE.findall(ctx["t"]):
        if name.upper() not in heads and name.upper() not in parts:
            dead.append(name)
    if not dead:
        return None
    return "no heading for: " + ", ".join(f"'the {n} section'" for n in sorted(set(dead)))


_RELOCATION_RE = (r"\brelocat\w*\b[^.]{0,160}\b(?:Premises|space|tenant)\b|right to relocate|"
                  r"substitute premises|Relocation Premises")


# F25 (v2.11.3): the Rules and Regulations may sit under any exhibit letter. It
# fails when none is attached, when the attached one is a stub (<150 words, as
# before), or when any in-text reference names a different letter than the one
# attached (a real defect: rules referenced as Exhibit "C", attached as "B").
_Q = "\"“”'‘’"
_EXH_LETTER = r"[" + _Q + r"]?([A-Z])[" + _Q + r"]?(?![A-Za-z])"
# "Rules and Regulations" in any case, "&" or "&amp;" for "and"; "... for Signage" is a different exhibit.
# Generic "laws, rules and regulations" / "applicable rules and regulations" is not the exhibit.
_RR = r"(?i:rules\s+(?:and|&amp;|&)\s+regulations)(?!\s+for\b)"
_RR_FIND_RE = re.compile(_RR)
_GENERIC_RR_BEFORE_RE = re.compile(
    r"\b(?i:laws?|codes?|ordinances?|statutes?|requirements?|orders?|federal|state|local|municipal|"
    r"governmental|applicable|regulatory)[,;]?\s+(?i:(?:and|or)\s+)?$")
_GENERIC_DETERMINER_RE = re.compile(r"\b(?i:all|any|other|such)\s+$")
_NO_CONJ = r"(?:(?!\b(?:and|or)\b)[^.\n])"
_EXH_HEAD_RE = re.compile(r"^\s*EXHIBIT\s*" + _EXH_LETTER + r"\s*$")
_RR_REF_RES = (
    # "Exhibit B (Rules and Regulations)", "Exhibit: A — Rules and Regulations", 'Exhibit "B":  Rules ...'
    # Whitespace runs are bounded and separated by required punctuation, so a long
    # run of spaces or tabs cannot backtrack catastrophically.
    re.compile(r"\bExhibits?(?:[ \t]{0,4}:)?[ \t]{0,4}" + _EXH_LETTER
               + r"(?:[ \t]{0,4}[:—–(,-])*[ \t]{0,4}\(?(?:the[ \t]+)?" + _RR),
    # "Rules and Regulations attached as Exhibit A", '... set forth on Exhibit "C"'.
    # No "and"/"or" in between, so another exhibit's clause is not read.
    re.compile(_RR + _NO_CONJ + r"{0,60}?\b(?i:attached|set\s+forth|contained|annexed|included|described)\b"
               r"(?i:\s+hereto)?(?i:\s+and\s+made\s+a\s+part\s+(?:hereof|of\s+this\s+Lease))?"
               + _NO_CONJ + r"{0,40}?\b(?i:(?:as|on|in|at)\s+Exhibit)\s*" + _EXH_LETTER),
    # "... in Exhibit C", "..., which are Exhibit C": the verb must sit right before "Exhibit".
    re.compile(_RR + _NO_CONJ + r"{0,30}?\b(?i:(?:in|is|are)\s+Exhibit)\s*" + _EXH_LETTER),
    # "Rules and Regulations (Exhibit B)"
    re.compile(_RR + r"[^\S\n]*\(\s*Exhibit\s*" + _EXH_LETTER),
)
# BLI-style list line: "Exhibits: B — Floor Plan; C — Rules and Regulations"
_EXH_LIST_LINE_RE = re.compile(r"^\s*Exhibits?\s*:(.*)$", re.M)
_EXH_LIST_ITEM_RE = re.compile(r"(?:^|[;,]\s*)\s*" + _EXH_LETTER + r"\s*[—–:-]+\s*" + _RR)


def _v3_f25(ctx):
    raw = ctx["raw"].replace("\xa0", " ")
    lines = raw.split("\n")
    attached = []
    for i, ln in enumerate(lines):
        m = _EXH_HEAD_RE.match(ln)
        if m and any(re.match(r"\s*RULES AND REGULATIONS\s*$", x) for x in lines[i + 1:i + 4]):
            attached.append((m.group(1), i))
    if not attached:
        return True
    letters = sorted({a for a, _ in attached})
    if len(letters) > 1:
        return f"Rules and Regulations attached under more than one exhibit letter ({', '.join(letters)})"
    letter, i = attached[0]
    words = len(" ".join(lines[i + 1:]).split())
    if words < 150:
        return f"Exhibit {letter} heading has only {words} word(s) of rules"
    refs = {}
    for pat in _RR_REF_RES:
        for m in pat.finditer(raw):
            rr = _RR_FIND_RE.search(m.group(0))
            lead = raw[max(0, m.start() + rr.start() - 40):m.start() + rr.start()] if rr else ""
            if rr and (_GENERIC_RR_BEFORE_RE.search(lead)
                       or (rr.group(0)[0] == "r" and _GENERIC_DETERMINER_RE.search(lead))):
                continue                      # "codes, ordinances, rules and regulations ..." is not the exhibit
            refs.setdefault(m.group(1), " ".join(m.group(0).split()))
    for lm in _EXH_LIST_LINE_RE.finditer(raw):
        for m in _EXH_LIST_ITEM_RE.finditer(lm.group(1)):
            refs.setdefault(m.group(1), " ".join(lm.group(0).split()))
    wrong = {k: v for k, v in refs.items() if k != letter}
    if wrong:
        return (f"Rules and Regulations attached as Exhibit {letter} but referenced as "
                + "; ".join(f'Exhibit {k} ("{v[:70]}")' for k, v in sorted(wrong.items())))
    return None


def _v3_f26(ctx):
    t = ctx["t"]
    has_head = bool(re.search(r"^\s*SPECIALIZED EQUIPMENT\.", _linewise(ctx), re.M))
    # A drafter may rename the module for one machine ("CNC MACHINE." defining "CNC Machine"). The
    # module is there while its own terms are defined; only a reference to something no longer
    # defined is a leftover (v2.12.9; a signed lease tailored this way failed F26 wrongly). Only a
    # real definition counts: ("Term"), (the "Term") or a short clause and a comma before it
    # such as (together, the "Term"), the formal (hereinafter [referred to as | called] the "Term")
    # or (collectively the "Term") (v2.12.12), or "Term" means. A parenthetical that only mentions the
    # term, (see the section entitled "Term"), is not one (v2.12.11); a sentence that merely quotes the
    # term does not (v2.12.10).
    defined = {term for term in ("Specialized Equipment", "Approved Consumables", "Dedicated Circuit")
               if re.search(r'\((?:[^(),]{0,30},\s*)?(?:(?:hereinafter|collectively)\s+'
                            r'(?:referred\s+to\s+as\s+|called\s+)?)?(?:the\s+)?' + Q + r'\s*' + term + r'\s*' + Q + r'\s*\)', t)
               or _defined(t, term)}
    refs = [r for r in re.findall(r"Specialized Equipment|Approved Consumables|Dedicated Circuit", t)
            if r not in defined and not (r == "Specialized Equipment" and has_head)]
    if refs and (defined or has_head):
        return (f"Specialized Equipment module: {len(refs)} reference(s) to a term it no longer defines "
                f"({', '.join(sorted(set(refs)))}); rename or delete each reference to match the module")
    if refs:
        return (f"Specialized Equipment module deleted but {len(refs)} reference(s) to it remain "
                f"(module deletion note: delete the section, the Approved Consumables reference in "
                f"ENVIRONMENTAL MATTERS and the 'Except as provided in the Specialized Equipment "
                f"section' words in MAINTENANCE AND REPAIRS)")
    # This module's own note only: the backup-power module carries an [OPTIONAL MODULE ...] note
    # too, and F26 used to blame this module for it (v2.12.10).
    if ((has_head or defined) and re.search(
            r"\[OPTIONAL MODULE[^\]]*(?:MACHINERY|DEDICATED CIRCUIT|PROCESS FLUIDS)", t)) and not ctx.get("is_template"):
        return "Specialized Equipment module kept but its [OPTIONAL MODULE ...] drafting instruction remains"
    return None


# v2.12 (2026-12-10). Two checks the Leases project asked for, v3.x short form only
# (the small-tenant MG line).
#
# L1 -- rent collected more than one month in advance. Several ORA loans
# bar it without lender consent, and most commercial loans carry the same covenant.
# One ORA draft collected a full year at signing and was caught only
# in a later audit.
_L1_TRIGGER = re.compile(r"prepa(?:y|id|yment)|in advance|(?:at|upon|on) (?:signing|execution)|"
                         r"(?:simultaneously|concurrently) with (?:the )?(?:execution|signing)", re.I)
_L1_YEAR = re.compile(r"(?:first|entire|full|whole)\s+(?:Lease\s+)?Year(?:'s|s')?\s+(?:(?:Annual\s+)?(?:Base\s+)?Rent|"
                      r"Annual Base Rent)|(?:Annual Base Rent|Base Rent|Rent)\s+for\s+the\s+(?:entire\s+|first\s+)+"
                      r"(?:Lease\s+)?(?:Year|Term)", re.I)
_L1_MONTHS = re.compile(r"(?:first\s+)?(?:[a-z]+\s+)?\((\d+)\)\s+(?:full\s+)?(?:calendar\s+)?months?(?:'|’)?"
                        r"\s*(?:of\s+)?(?:Monthly\s+|Base\s+|Annual\s+)?Rent", re.I)


def _v3_l1(ctx):
    for sent in _sentences(ctx["t"]):
        if not _L1_TRIGGER.search(sent) or not re.search(r"\bRent\b", sent):
            continue
        if _L1_YEAR.search(sent):
            return "a full year (or term) of Rent is collected in advance: " + sent[:160]
        for n in _L1_MONTHS.findall(sent):
            if int(n) > 1:
                return f"{n} months of Rent collected in advance: " + sent[:160]
    return None


# R1 -- readability for small tenants. Thresholds sit well above the v3.1 master
# (about 7,400 words, 27-word average sentence, 5 sentences over 80 words) so the
# clean form passes and a draft that bloats is flagged.
R1_MAX_WORDS, R1_MAX_AVG, R1_MAX_LONG = 9000, 32, 10


def _v3_r1(ctx):
    t = ctx["t"]
    sents = [x for x in re.split(r"(?<=[.;])\s+", t) if len(x.split()) > 3]
    if not sents:
        return None
    words = len(t.split())
    avg = sum(len(x.split()) for x in sents) / len(sents)
    longs = sum(1 for x in sents if len(x.split()) > 80)
    bad = []
    if words > R1_MAX_WORDS:
        bad.append(f"{words} words (limit {R1_MAX_WORDS})")
    if avg > R1_MAX_AVG:
        bad.append(f"average sentence {avg:.1f} words (limit {R1_MAX_AVG})")
    if longs > R1_MAX_LONG:
        bad.append(f"{longs} sentences over 80 words (limit {R1_MAX_LONG})")
    return "; ".join(bad) if bad else None


V30_EXTRA = [
    ("F22", "HIGH", "Dead 'the <Name> section' cross-reference — v3.0 standard", None, _v3_f22),
    bool_check("F23", "HIGH", "Relocation right present (v3.0 firm-wide position: no relocation right) — v3.0 standard",
               lambda t: bool(re.search(_RELOCATION_RE, t, re.I))),
    bool_check("F24", "MED", "Financial-statements demand present (v3.0 firm-wide position: no financial-statements section) — v3.0 standard",
               lambda t: bool(re.search(r"financial statements?", t, re.I))),
    ("F25", "MED", "Rules and Regulations exhibit not embedded, or referenced under a different exhibit letter than the one attached — v3.0 standard",
     None, _v3_f25),
    ("F26", "HIGH", "Optional Specialized Equipment module half-deleted or instruction left in an execution copy — v3.0 standard",
     None, _v3_f26),
    ("L1", "HIGH", "Rent collected more than one month in advance — lender consent needed where the loan bars it — v2.12",
     None, _v3_l1),
    ("R1", "LOW", "Readability: lease too long or sentences too long for a small-tenant short form — v2.12",
     None, _v3_r1),
]


# ==========================================================================
# POWER-RIGHTS STANDARD (FP1-FP8) -- next-build energy provisions
# ==========================================================================
# F-class form standard keyed to the NEXT builds: v2.8 (NNN long-form line)
# and v3.1 (MG short-form line). Off by default: on any form older than
# that it is evaluated and REPORTED AS PENDING (provision present/absent),
# never counted as a failure, so today's v2.7/v3.0 paper is unaffected.
# Enforced (normal failures) when the footer declares >= v2.8 / >= v3.1, or
# when --power-rights forces it on (pre-release drafting of v2.8/v3.1).
# Anchors are keyword co-occurrence (one sentence, or one section window),
# not exact sentences: final wording is not settled.

POWER_MIN = {2: 8, 3: 1}


def power_active(ver):
    if ver is None:
        return False
    major, minor = ver
    return minor >= POWER_MIN[major] if major in POWER_MIN else major > max(POWER_MIN)


def _paras(ctx):
    # a PDF breaks a paragraph into lines; join them, or a provision is cut off at the line end
    pdf = ctx["meta"].get("format") == "pdf"
    return _paras_of(_unwrap(ctx["raw"]) if pdf else ctx["raw"])


@functools.lru_cache(maxsize=16)
def _paras_of(raw):
    """Normalised non-empty paragraphs of `raw` (memoised; pure function)."""
    return tuple(re.sub(r"\s+", " ", norm(p)).strip()
                 for p in raw.replace("\xa0", " ").split("\n") if p.strip())


def _window(ctx, *must, span=4):
    """Text of each paragraph matching all `must` patterns plus the next
    `span`-1 paragraphs (one provision can run over several subsections)."""
    ps = _paras(ctx)
    out = []
    for i, p in enumerate(ps):
        if all(re.search(m, p, re.I) for m in must):
            out.append(" ".join(ps[i:i + span]))
    return out


_ENERGY = r"solar|photovoltaic|energy (?:storage|equipment|system|facilit|generation)|batter(?:y|ies)|Energy Equipment"  # +generation: Phase 1 v2.8/v3.1 wording "energy generation, storage, ..."


def _fp1(ctx):
    wins = _window(ctx, r"reserv", r"roof")
    if not wins:
        return "no Landlord reservation of roof/exterior rights found"
    w = " ".join(wins)
    miss = [label for label, pat in (
        ("solar", r"solar|photovoltaic"),
        ("energy storage", r"storage|batter(?:y|ies)"),
        ("EV charging", r"electric[- ]vehicle|\bEV\b"),   # hyphenated form: Phase 1 v2.8/v3.1 wording
        ("telecom", r"telecom|antenna|wireless|communications"),
        ("exterior", r"exterior"),
        ("revenue belongs to Landlord",
         r"(?:revenue|income|rent|payments?|proceeds|credits|incentives)[^.]{0,160}(?:belong|inure|accrue|payable|retained)[^.]{0,30}(?:solely |exclusively )?to Landlord|"
         r"Landlord[^.]{0,60}(?:entitled to|retain|keep)[^.]{0,60}(?:all )?(?:revenue|income|proceeds)"),
        ("no abatement",
         r"without (?:any )?(?:abatement|reduction) (?:of|in) Rent|no abatement|Rent (?:shall )?(?:does )?not abate|not (?:be an eviction or )?entitle Tenant to (?:any )?abatement|without liability or abatement"),  # +"not be an eviction or entitle": Phase 1 wording
    ) if not re.search(pat, w, re.I)]
    if ctx.get("_form_family") == "v3.0" and re.search(_RELOCATION_RE, ctx["t"], re.I):
        miss.append("NO relocation right (v3.x) -- a relocation right is present")
    return ("roof/exterior/energy reservation lacks: " + ", ".join(miss)) if miss else None


def _fp2(ctx):
    t, miss = ctx["t"], []
    if not _sent_all(t, r"easements?", r"utilit|interconnect"):
        miss.append("utility/interconnection easements")
    if not _sent_all(t, r"shut-?downs?|shut-?offs?|outages?|interruptions?",
                     r"electric|power", r"twenty-four \(24\) hours|\b24 hours"):
        miss.append("planned electrical shutdowns on >= twenty-four (24) hours' notice")
    return ("lacks: " + "; ".join(miss)) if miss else None


def _fp3(ctx):
    t, miss = ctx["t"], []
    if not _sent_all(t, r"Tenant (?:shall|may) not|Tenant shall have no right", r"utility|utilities",
                     r"(?:new|upgraded|additional|increased|upgrade)[^.]{0,40}(?:electric|service|capacity)|interconnect",
                     r"consent|approval"):
        miss.append("no tenant utility application (new/upgraded service or interconnection) without consent")
    if not _sent_all(t, r"capacity|service upgrade|electrical (?:service|infrastructure)",
                     r"part of the (?:Project|Building|Premises)|Landlord.s (?:sole )?property|property of Landlord|belong(?:s)? to Landlord"):
        miss.append("added electrical capacity is part of the Project")
    if not _sent_all(t, r"capacity|electrical (?:service|infrastructure|upgrade)",
                     r"(?:not|never) (?:be )?(?:required|obligated) to remove|need not remove|shall not (?:be required to )?remove|"
                     r"excluded from[^.]{0,40}(?:removal|restoration)|not subject to[^.]{0,40}remov|carve|notwithstanding[^.]{0,80}remov"):
        miss.append("added capacity carved out of Tenant's removal obligations")
    return ("lacks: " + "; ".join(miss)) if miss else None


def _fp4(ctx):
    miss = []
    wins = _window(ctx, r"Operating Costs", _ENERGY, span=2)
    w = " ".join(wins)
    if not (wins and re.search(r"exclu|not include|not be included|not credited|shall not reduce", w, re.I)
            and re.search(r"\bcosts?\b", w, re.I) and re.search(r"revenues?|income", w, re.I)):
        miss.append("Operating Costs exclusion of BOTH costs and revenues of Landlord energy equipment")
    if not _sent_all(ctx["t"], r"roof", r"repair|replace", r"Operating Costs|included|not (?:be )?excluded",
                     r"merely|solely|only because|by reason of|even (?:if|though)|notwithstanding|presence|located on"):
        miss.append("roof repair/replacement not excluded merely because energy equipment is on the roof")
    return ("lacks: " + "; ".join(miss)) if miss else None


def _fp5(ctx):
    ok = _sent_all(ctx["t"], r"(?:utility|energy|consumption|usage|meter|interval|billing)[^.]{0,30}(?:data|information|records)|data[^.]{0,30}(?:utility|energy)",
                   r"authori[sz]", r"ten \(10\) (?:Business )?days|\b10 days")
    return None if ok else "no Tenant utility-data authorization within ten (10) days"


def _fp6(ctx):
    ok = _sent_all(ctx["t"], r"estoppel|acknowledg", r"lessee|licensee",
                   r"energy|solar|Energy Provider|Energy Equipment", r"financ|lender|tax equity|secured part")
    return None if ok else "no estoppel/acknowledgment to energy-provider lessees/licensees and their financing parties"


def _single_tenant_exclusive_parking(t):
    """Single-tenant form: Tenant has EXCLUSIVE parking and the lease defines no
    parking allocation/share at all (OH-SingleTenant-NNN conversion). Both halves
    are required, so a multi-tenant lease never takes FP7's single-tenant branch."""
    return bool(re.search(r"(?<!non-)(?<!non)exclusive right to use the parking areas", t, re.I)) and not re.search(
        r"Tenant.s Allocation|parking allocation|share of the (?:unreserved )?parking spaces|"
        r"non-exclusive right to use the unreserved parking", t, re.I)


def _fp7(ctx):
    t, miss = ctx["t"], []
    if not _sent_all(t, r"Landlord may", r"install|operate|construct", r"electric[- ]vehicle|\bEV\b", r"charg"):  # hyphenated form: Phase 1
        miss.append("Landlord right to install EV charging")
    if _single_tenant_exclusive_parking(t):
        # Single-tenant paper (entire building, exclusive parking, no parking allocation
        # to exclude spaces from): the allocation sentence is dropped by design
        # (Gabriel, 2026-10-15, "Drop allocation sentence"), so only the designation
        # right itself is required here; the reasonable-access proviso below still is.
        if not _sent_all(t, r"charging", r"spaces?", r"designat"):
            miss.append("Landlord right to designate charging spaces (single-tenant form)")
    elif not _sent_all(t, r"charging", r"spaces?", r"designat",
                       r"exclu|not (?:count|be included|form part)|reduc"):
        miss.append("designated charging spaces excluded from Tenant's parking allocation")
    if not _sent_all(t, r"reasonable access", r"Tenant", r"operations|business|loading|Premises"):
        miss.append("Tenant keeps reasonable access for its operations")
    return ("lacks: " + "; ".join(miss)) if miss else None


def _fp8(ctx):
    lw = _linewise(ctx)
    m = re.search(r"^\s*TENANT BACKUP POWER AND ENERGY STORAGE\b.*$", lw, re.M | re.I)
    if not m:
        return None                    # optional module not included: nothing to verify
    rest = lw[m.start():]
    nxt = re.search(r"\n\s*[A-Z][A-Z ;,&'’-]{5,}\.(?:\s|$)", rest[len(m.group(0)):])
    mod = norm(rest[:len(m.group(0)) + (nxt.start() if nxt else len(rest))])
    # The "include only if" instruction is for the drafter: a template or working draft must carry
    # it, a finished lease must not (T1 blocks it there), so it is required only on the former.
    draft = ctx.get("is_template") or ctx.get("allow_tokens")
    miss = [label for label, pat in (
        ("bracketed include-only-if instruction", r"\[[^\]]*INCLUDE ONLY IF"),
        ("counsel-review note", r"counsel[^.\]]{0,80}review|review[^.\]]{0,80}counsel"),
        ("UL 9540", r"UL 9540(?!A)"),
        ("UL 9540A", r"UL 9540A"),
        ("NFPA 855", r"NFPA 855"),
        ("NFPA 37", r"NFPA 37\b"),
        ("NFPA 110", r"NFPA (?:37\s*(?:/|and|,)\s*)?110\b"),
        ("transfer switch", r"transfer switch"),
        ("no back-feed", r"(?:no|not|never|prevent\w*|without|prohibit\w*)[^.]{0,80}back-?feed"),
    ) if not re.search(pat, mod, re.I) and (draft or not label.startswith("bracketed"))]
    if not draft and re.search(r"INCLUDE ONLY IF", mod, re.I):
        # Checked here as well as in T1, which cannot see the note once a bracket is lost.
        return ("TENANT BACKUP POWER AND ENERGY STORAGE module still carries its drafting instruction "
                "(include only if ...)" + ("; lacks: " + ", ".join(miss) if miss else ""))
    return ("TENANT BACKUP POWER AND ENERGY STORAGE module lacks: " + ", ".join(miss)) if miss else None


POWER_CHECKS = [
    ("FP1", "HIGH", "Landlord reserved roof/exterior/energy rights (solar, storage, EV, telecom; revenue to Landlord; no abatement) — power-rights standard", None, _fp1),
    ("FP2", "HIGH", "Utility/interconnection easements and planned electrical shutdowns on 24 hours' notice — power-rights standard", None, _fp2),
    ("FP3", "HIGH", "No tenant utility application without consent; added capacity is Project property, carved out of removal — power-rights standard", None, _fp3),
    ("FP4", "MED", "Operating Costs exclude energy-equipment costs and revenues; roof repair not excluded merely because equipment is on the roof — power-rights standard", None, _fp4),
    ("FP5", "MED", "Tenant utility-data authorization within ten (10) days — power-rights standard", None, _fp5),
    ("FP6", "MED", "Estoppel/acknowledgment to energy-provider lessees/licensees and their financing parties — power-rights standard", None, _fp6),
    ("FP7", "MED", "Landlord EV charging; charging spaces excluded from Tenant's parking allocation; Tenant keeps reasonable access — power-rights standard", None, _fp7),
    ("FP8", "HIGH", "Optional TENANT BACKUP POWER AND ENERGY STORAGE module incomplete (bracket, counsel note, UL 9540/9540A, NFPA 855/37/110, transfer switch, no back-feed) — power-rights standard", None, _fp8),
]


def _with_family(checks, family):
    """Give ctx-aware checks the resolved family (FP1's v3.x relocation rule)
    without touching ora_doc_qc.scan()'s ctx construction."""
    out = []
    for cid, sev, title, pos, fn in checks:
        def wrapped(ctx, _fn=fn):
            ctx["_form_family"] = family
            return _fn(ctx)
        out.append((cid, sev, title, pos, wrapped))
    return out


def build_registry(family, f0_detail=None, include_f0=False, power=False):
    """(checks, na) for one scan. The v2.7 family with no F0 and no power
    checks returns CHECKS itself, unchanged (identity, not a copy)."""
    na = []
    if family == "v3.0":
        checks = []
        for c in CHECKS:
            cid = c[0]
            if cid in V30_NA:
                na.append({"id": cid, "title": c[2], "reason": V30_NA[cid]})
            elif cid in V30_REANCHOR:
                sev, label, test = V30_REANCHOR[cid]
                checks.append(bool_check(cid, sev, label, test))
            else:
                checks.append(c)
        checks += V30_EXTRA
        include_f0 = True
    else:
        checks = CHECKS
    extra = []
    if include_f0:
        extra.append(_f0_check(f0_detail))
    if power:
        extra += _with_family(POWER_CHECKS, family)
    if extra:
        checks = list(checks) + extra
    return checks, na


_PAGE_FOOT_RE = re.compile(r"\bPage\s+\d+\s+of\s+\d+\b|ORA Master Lease v\d|^\s*-?\s*\d{1,3}\s*-?\s*$")


def _split_pages(raw):
    """(body, footers) of a PDF's text. extract() leaves the printed page footers in the body, where
    they cut sentences in half, and gives no footer, so the form version was unknown. Lease text must
    never be lifted with them: a footer starts in the last three lines of a page, and EVERY line of it,
    digits aside, must also stand in another page's. A page that stops mid-sentence, or inside the
    Basic Lease Information, is joined to the next without a paragraph break."""
    pages = [p.split("\n") for p in raw.replace("\r", "").split("\f")]
    shape = lambda ln: re.sub(r"\d+", "#", " ".join(ln.split()))
    tails = [[k for k, ln in enumerate(p) if ln.strip()][-3:] for p in pages]
    common = collections.Counter(s for p, tail in zip(pages, tails) for s in {shape(p[k]) for k in tail})
    out, feet, gap = "", [], False
    for lines, tail in zip(pages, tails):
        cut = next((k for k in tail if _PAGE_FOOT_RE.search(lines[k])
                    and all(common[shape(lines[j])] >= 2 for j in tail if j >= k)), None)
        if cut is not None:
            feet.append(" ".join(" ".join(lines[cut:]).split()))
            lines = lines[:cut]
        page = "\n".join(lines)
        if not page.strip():
            continue
        if out:
            runs_on = not re.search(r"[.;:!?\"”’)\]_]\s*$", out) or _NEW_LABEL_RE.match(page.lstrip("\n"))
            out += "\n" if runs_on or not (gap or page.startswith("\n")) else "\n\n"
        out += page.strip("\n")
        gap = cut is not None or page.endswith("\n\n")
    return out, feet


def _footer_tags(feet):
    """The form tags that at least two pages print, most frequent first."""
    seen = collections.Counter(m.group(0) for m in map(_FOOTER_VER_RE.search, feet) if m)
    return [tag for tag, n in seen.most_common() if n >= 2]


_HYPHEN_WRAP_RE = re.compile(r"(?<=[A-Za-z])-[ \t]*\r?\n[ \t]*(?=[A-Za-z])")


def _rejoin(raw):
    """A PDF breaks lines after a hyphen ("preventive-" / "maintenance"), which splits the phrase a
    check looks for and fails a lease that has it. Join the two halves again."""
    return _HYPHEN_WRAP_RE.sub("-", raw)


def _on_pdf(checks):
    """The same checks, each reading the cleaned text. ora_doc_qc.scan() builds ctx itself. The
    printed footers move to meta["footer"], where T1 reads them."""
    out = []
    for cid, sev, title, pos, fn in checks:
        def wrapped(ctx, _fn=fn):
            if not ctx.get("_pdf_clean"):
                body, feet = _split_pages(ctx["raw"])
                ctx["raw"], ctx["_pdf_clean"] = _rejoin(body), True
                # most checks read "t": keep lifted lines in it, in case real text repeated like a footer
                ctx["t"] = norm("\n".join([ctx["raw"]] + list(dict.fromkeys(feet))))
                if feet and not ctx["meta"].get("footer"):
                    ctx["meta"] = dict(ctx["meta"], footer="\n".join(dict.fromkeys(feet)))
            return _fn(ctx)
        out.append((cid, sev, title, pos, wrapped))
    return out


def plan_scan(path, declared=None, force_power=False, allow_ocr=True):
    """Resolve form + registry for one file before scanning it. Extraction
    errors fall back to the legacy registry so scan() reports them itself."""
    try:
        body, meta = extract(path, allow_ocr=allow_ocr, want_footer=True)
    except Exception:                                               # noqa: BLE001
        body, meta = None, {"footer": ""}
    return plan_from_text(body, meta, declared, force_power)


def plan_from_text(body, meta, declared=None, force_power=False):
    """plan_scan() on already-extracted text: the single place a (body, footer)
    pair is resolved to a form line + registry. The mutation suite
    (tests/test_lease_qc_mutations.py) plans every in-memory mutant through
    this exact function, so a mutant is scanned with the registry the CLI
    would use on the same document."""
    pdf, tags = meta.get("format") == "pdf", []
    footer = meta.get("footer", "")
    if pdf and body:
        body, feet = _split_pages(body)
        body = _rejoin(body)
        tags = [] if footer else _footer_tags(feet)
        footer = footer or " ".join(tags)
    det = detect_form(body or "", footer)
    family, f0_detail, include_f0 = resolve_form(det, declared)
    if pdf and len(tags) > 1:
        f0_detail, include_f0 = (f0_detail or "pages carry different form footers: " + ", ".join(tags)
                                 + " -- pages of two forms were combined."), True
    ver = det["version_tuple"]
    if declared and det["footer_family"] != declared:
        ver = None                      # a contradicted version tag cannot switch power on
    active = force_power or power_active(ver)
    checks, na = build_registry(family, f0_detail, include_f0, power=active)
    if pdf:
        checks = _on_pdf(checks)
    return {"form": {"declared": declared, "resolved": family, "version": det["version"],
                     "footer_family": det["footer_family"],
                     "structure_family": det["structure_family"],
                     "mismatch": f0_detail,
                     "power_rights": ("ENFORCED" + (" (--power-rights)" if force_power and not power_active(ver) else ""))
                     if active else "PENDING"},
            "checks": checks, "na": na, "body": body, "meta": meta,
            "power_active": active, "family": family}


def pending_power(plan, path, allow_tokens=False):
    """Evaluate FP1-FP8 without enforcing them (form older than v2.8/v3.1)."""
    if plan["power_active"] or plan["body"] is None:
        return []
    name = os.path.basename(path)
    ctx = {"t": norm(plan["body"]), "raw": plan["body"], "meta": plan["meta"], "name": name,
           "allow_tokens": allow_tokens, "is_template": "_TEMPLATE" in name.upper()}
    fails = {f["id"]: f["detail"] for f in run_checks(ctx, _with_family(POWER_CHECKS, plan["family"]))}
    has_module = bool(re.search(r"^\s*TENANT BACKUP POWER AND ENERGY STORAGE\b", _linewise(ctx), re.M | re.I))
    return [{"id": cid, "title": title,
             "status": "absent" if cid in fails else ("not included (optional)" if cid == "FP8" and not has_module else "present"),
             "detail": fails.get(cid)} for cid, _sev, title, _pos, _fn in POWER_CHECKS]


WORD_FILE_NOTE = ("This is a PDF. Run the QC on the Word file before the lease is signed: a PDF cannot carry the "
                  "Word fields F18 and T2 read, and its page layout can fail FP1 or FP4 on a sound lease.")


def note_word_file(r):
    """The gate that counts is the Word file (Gabriel, 2026-12-19). Say so on any PDF report."""
    if r.get("format") == "pdf":
        r["note"] = WORD_FILE_NOTE


def print_mode_block(r):
    f = r.get("form") or {}
    if r.get("note"):
        print("NOTE       " + r["note"])
    print(f"FORM       resolved {f.get('resolved')}"
          + (f" (declared --form {f['declared']})" if f.get("declared") else " (auto)")
          + f"; footer tag {f.get('version') or 'none'}; structure {f.get('structure_family') or 'undetermined'}"
          + f"; power-rights {f.get('power_rights')}")
    if f.get("mismatch"):
        print("!" * 78)
        print("FORM MISMATCH - F0 BLOCK: " + f["mismatch"])
        print("!" * 78)
    for x in r.get("na", []):
        print(f"[N/A  ] {x['id']:<5} {x['title']}")
        for line in re.findall(r".{1,70}(?:\s|$)", x["reason"]):
            print(f"           {line.strip()}")
    pend = r.get("pending") or []
    if pend:
        n = sum(1 for p in pend if p["status"] == "present" and p["id"] != "FP8")
        print(f"PENDING    power-rights standard not enforced on this form (needs >= v2.8 NNN / "
              f">= v3.1 MG); {n} of 7 required provisions already present:")
        for p in pend:
            print(f"  [PEND ] {p['id']:<4} {p['status']:<24} {p['title'][:44]}")
    print()


# ==========================================================================
# --loi-conformance mode -- deal-terms register vs. drafted lease
# ==========================================================================
# lease-generation's SKILL.md ("3. Gates", item 4) hands this skill a second
# job: replicate its "LOI conformance matrix" as a scanner-owned, testable
# output instead of the manual judgment call lease-generation currently
# makes by hand. Field categories and the status vocabulary (CONFORMS /
# CONFORMS+ / PARTIAL / MISSING / CONFLICT) come from that SKILL.md section
# and from references/deal-terms-register.schema.json's top-level deal-fact
# groups (16 of them, excluding pure metadata: deal_id, source_documents,
# template, ratified_position_departures, decision_gates, open_items).
#
# Deliberately a SEPARATE code path from CHECKS/run_checks() above: it
# answers "does the drafted lease match THIS DEAL's negotiated terms", not
# "does ORA's paper carry its known systemic defects" -- a different
# question, against a different source of truth (a per-deal JSON register,
# not the fixed defect registry), with a different output shape (a matrix,
# not BLOCK/HIGH/MED/LOW findings). It reuses ora_doc_qc.extract()/norm()
# for text, unchanged, and touches no shared aggregation code.

_MONEY_RE_CACHE = {}


def _find_dollar_amount(text, amount):
    """A dollar figure equal to `amount`, matched to the EXACT CENT, written
    with comma grouping and either no decimal (a whole-dollar amount) or the
    matching '.NN'. Returns None on any other cents (including a bare
    integer prefix of a different figure, e.g. amount=2000 must NOT match
    "$2,000.50" in the text -- register rents are routinely rsf * rate / 12
    and essentially never land on a whole dollar, so truncating to int()
    before matching silently treated a genuinely CONFLICTing cents figure
    as a match; caught in independent review)."""
    if amount is None:
        return None
    cents = round(float(amount) * 100)
    pat = _MONEY_RE_CACHE.get(cents)
    if pat is None:
        whole, frac = divmod(cents, 100)
        num = f'{whole:,}' + (f'.{frac:02d}' if frac else r'(?:\.00)?')
        # (?!\d)(?!\.\d): a following digit, or a decimal point introducing
        # a DIFFERENT cents figure, both fail the match -- \b alone sits
        # right after the whole-dollar digits regardless of what follows,
        # so it would otherwise also match e.g. "$2,000.50" against a
        # whole-dollar 2000 register figure.
        pat = re.compile(r'\$\s*' + num + r'(?!\d)(?!\.\d)')
        _MONEY_RE_CACHE[cents] = pat
    m = pat.search(text)
    return m.group(0) if m else None


def _num_pattern(n):
    """Word-boundary pattern matching `n` written with or without comma
    grouping (e.g. 2400 or 2,400)."""
    n = int(n)
    variants = sorted({str(n), f'{n:,}'}, key=len, reverse=True)
    return r'\b(?:' + '|'.join(re.escape(v) for v in variants) + r')\b'


def _phrase_present(phrase, text, window=200, threshold=1.0):
    """True if `phrase`'s words are found in `text`, at the given
    `threshold` fraction (default 1.0 = every word).

    threshold=1.0 (the enum-value mode -- utilities): every word of
    `phrase` (underscores treated as spaces) must appear in `text` within
    `window` characters of the phrase's first word. Looser than a literal
    substring match, which real lease prose almost never produces verbatim
    from a register enum value, but still specific enough that unrelated
    text does not satisfy it.

    threshold<1.0 (the free-text-description mode -- landlord_work items,
    signage): register text here is a HUMAN-WRITTEN sentence
    ('one exterior sign over entrance + entry door signage,
    Landlord-approved'), not a fixed enum value a drafting engine copies
    verbatim -- requiring literal presence of every word (including a
    stray '+' or a hyphenated 'Landlord-approved') made these rows
    essentially unfailable to CONFORM against ORA's own canonical example
    register, which independent review flagged as a gate that degrades
    into permanent noise. This mode instead requires `threshold` of the
    phrase's SIGNIFICANT words (>=5 chars, surrounding punctuation
    stripped) to appear anywhere in `text` (no window/proximity
    requirement -- a work-item description and its lease implementation
    are not reliably adjacent). The 5-char floor specifically excludes
    short, generic words ('over', 'door', 'sign') that would otherwise
    make an UNRELATED lease register a false hit almost as often as a
    real one.
    """
    raw_words = [w for w in re.split(r'[\s_]+', phrase or "") if w]
    if threshold >= 1.0:
        if not raw_words:
            return False
        for m in re.finditer(re.escape(raw_words[0]), text, re.I):
            seg = text[m.start():m.start() + window]
            if all(re.search(re.escape(w), seg, re.I) for w in raw_words[1:]):
                return True
        return False
    words = [re.sub(r'^\W+|\W+$', '', w) for w in raw_words]
    sig = [w for w in words if len(w) >= 5]
    if not sig:
        return False
    hits = sum(1 for w in sig if re.search(re.escape(w), text, re.I))
    return (hits / len(sig)) >= threshold


def _find_entity_in_text(entity_name, text):
    if not entity_name:
        return None
    return entity_name if re.search(re.escape(entity_name), text, re.I) else None


_SECTION_HINTS = {
    "landlord": "PARTIES / BASIC LEASE INFORMATION",
    "tenant": "PARTIES / BASIC LEASE INFORMATION",
    "co_tenants": "PARTIES (co-tenant joinder, ratified position 2)",
    "premises": "DEMISED PREMISES",
    "use": "USE OF PREMISES",
    "term": "TERM",
    "options": "OPTIONS TO EXTEND",
    "rent": "RENT",
    "expense_structure": "OPERATING COSTS / RENT",
    "utilities": "UTILITIES",
    "security_deposit": "SECURITY DEPOSIT",
    "parking": "PARKING",
    "landlord_work": "LANDLORD WORK",
    "maintenance": "MAINTENANCE AND REPAIRS",
    "insurance": "INSURANCE",
    "broker": "BROKER",
    "signage": "SIGNAGE",
    "open_items": "DEAL-TERMS REGISTER open_items",
}


def _check_landlord(reg, text):
    entity = (reg.get("landlord") or {}).get("entity")
    if not entity:
        return {"status": "MISSING", "detail": "register has no landlord.entity"}
    if _find_entity_in_text(entity, text):
        return {"status": "CONFORMS", "detail": f"landlord entity '{entity}' found in lease text"}
    return {"status": "MISSING", "detail": f"landlord entity '{entity}' not found in lease text"}


def _check_tenant(reg, text):
    entity = (reg.get("tenant") or {}).get("entity")
    if not entity:
        return {"status": "MISSING", "detail": "register has no tenant.entity"}
    if _find_entity_in_text(entity, text):
        return {"status": "CONFORMS", "detail": f"tenant entity '{entity}' found in lease text"}
    return {"status": "MISSING", "detail": f"tenant entity '{entity}' not found in lease text"}


def _check_co_tenants(reg, text):
    co_tenants = (reg.get("tenant") or {}).get("co_tenants") or []
    if not co_tenants:
        return {"status": "CONFORMS", "detail": "register lists no co-tenants"}
    hits = [n for n in co_tenants if _find_entity_in_text(n, text)]
    if len(hits) == len(co_tenants):
        if re.search(r'joint(?:ly)? and several(?:ly)?', text, re.I):
            return {"status": "CONFORMS",
                    "detail": f"co-tenant(s) {', '.join(co_tenants)} found, with "
                              f"joint-and-several language (ratified position 2)"}
        return {"status": "PARTIAL",
                "detail": "co-tenant(s) named but no joint-and-several language found "
                          "(ratified position 2 -- co-tenancy, never a guaranty)"}
    if not hits:
        return {"status": "MISSING",
                "detail": f"none of the register's co-tenant(s) {', '.join(co_tenants)} found"}
    return {"status": "PARTIAL",
            "detail": f"only {len(hits)} of {len(co_tenants)} co-tenant(s) found"}


def _check_premises(reg, text):
    p = reg.get("premises") or {}
    fields = [
        ("address", p.get("address"), lambda v: re.escape(v)),
        # Word-boundary anchored: an un-anchored suite match (e.g. suite
        # "1") matched somewhere inside virtually every lease regardless of
        # whether the real suite was mentioned at all -- caught in
        # independent review.
        ("suite", p.get("suite"), lambda v: r'\b' + re.escape(str(v)) + r'\b'),
        ("rsf", p.get("rsf"), lambda v: _num_pattern(v)),
    ]
    total = [f for f in fields if f[1] not in (None, "")]
    if not total:
        return {"status": "MISSING", "detail": "register has no premises fields"}
    missing = [label for label, val, patfn in total
               if not re.search(patfn(val), text, re.I)]
    if not missing:
        return {"status": "CONFORMS", "detail": "address/suite/RSF all found in lease text"}
    if len(missing) == len(total):
        return {"status": "MISSING", "detail": "none of address/suite/RSF found in lease text"}
    return {"status": "PARTIAL", "detail": f"missing: {', '.join(missing)}"}


def _check_use(reg, text):
    use = (reg.get("use") or {}).get("permitted_use")
    if not use:
        return {"status": "CONFORMS", "detail": "register specifies no restricted permitted use"}
    if re.search(re.escape(use), text, re.I):
        return {"status": "CONFORMS", "detail": f"permitted use '{use}' found"}
    return {"status": "MISSING", "detail": f"permitted use '{use}' not found in lease text"}


def _check_term(reg, text):
    term = reg.get("term") or {}
    months = term.get("months")
    if months is None:
        return {"status": "MISSING", "detail": "register has no term.months"}
    months_found = bool(re.search(_num_pattern(months) + r'\s*\)?\s*months?', text, re.I))
    # CONFORMS+ is grounded in the register's OWN term.early_access field,
    # not a bare text search for "early access" -- a text-only search
    # cannot tell "the register requires this and the lease has it" (plain
    # CONFORMS) from "the lease grants something the register never asked
    # for" (CONFORMS+), and mislabeled the former as the latter; caught in
    # independent review.
    early_access_required = bool(term.get("early_access"))
    early_access_found = bool(re.search(r'early access|early entry', text, re.I))
    if months_found:
        if early_access_required:
            if early_access_found:
                return {"status": "CONFORMS",
                        "detail": f"{months}-month term and the register's required "
                                  f"early access both found"}
            return {"status": "PARTIAL",
                    "detail": f"{months}-month term found, but the register's required "
                              f"early access ('{term['early_access']}') was not"}
        if early_access_found:
            return {"status": "CONFORMS+",
                    "detail": f"{months}-month term found, plus an early-access grant "
                              f"the register does not require"}
        return {"status": "CONFORMS", "detail": f"{months}-month term found"}
    m = re.search(r'[Tt]erm[^.]{0,60}?(\d{1,3})\s*\)?\s*months?', text)
    if m and int(m.group(1)) != int(months):
        return {"status": "CONFLICT",
                "detail": f"lease states {m.group(1)} months vs register's {months}"}
    return {"status": "MISSING", "detail": f"no {months}-month term language found"}


def _check_options(reg, text):
    opts = reg.get("options") or []
    if not opts:
        return {"status": "CONFORMS",
                "detail": "register specifies no options (ORA ratified position 6 default)"}
    hits = 0
    for o in opts:
        m = o.get("months")
        if m is None:
            continue
        pat = _num_pattern(m) + r'\s*\)?\s*months?'
        if (re.search(pat + r'.{0,80}option', text, re.I | re.S)
                or re.search(r'option.{0,80}' + pat, text, re.I | re.S)):
            hits += 1
    if hits == len(opts):
        return {"status": "CONFORMS", "detail": f"{hits} of {len(opts)} option(s) found"}
    if hits == 0:
        return {"status": "MISSING", "detail": "no option-term language found"}
    return {"status": "PARTIAL", "detail": f"only {hits} of {len(opts)} option(s) found"}


_AMOUNT_RE = re.compile(r"\$\s*[\d,]*\d(?:\.\d+)?")
# "Lease Year 3", "Lease Years 2-5", "Year 1 through Year 3", "Months 13-24", "Option Year 1".
_RENT_LABEL_RE = re.compile(
    r"\b(option\s+|extension\s+|renewal\s+)?(lease\s+years?|years?|months?)\s*(\d{1,3})(?!\d)"
    r"(?:\s*(?:-|\u2013|\u2014|to|through)\s*(?:(?:lease\s+)?(?:years?|months?)\s*)?(\d{1,3})(?!\d))?", re.I)
_DATED_ROW_RE = re.compile(
    r"\d{1,2}/\d{1,2}/\d{2,4}\s*(?:-|\u2013|\u2014|to|through)\s*\d{1,2}/\d{1,2}/\d{2,4}[^$.;]{0,40}\$", re.I)
_NOT_RENT = (r"operating|\bCAM\b|common\s+area|expense|\btax|terminat|allowance|\bfees?\b|\bcosts?\b|"
             r"insurance|utilit|\blate\b|interest|default|deposit")
_RENT_WORD = r"(?:(?<!additional )\brent(?:al)?\b|\bmonthly\s+installment)"
_LATER_YEAR = (r"(?:(?:second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth)\s+(?:lease\s+)?year|"
               r"\byears?\s+(?:two|three|four|five|six|seven|eight|nine|ten)\b)")
_LATER_RENT_RE = re.compile(r"\$\s*[\d,]+(?:\.\d\d)?(?:(?!first\s+day)[^.;$]){0,40}?" + _LATER_YEAR + "|"
                            + _LATER_YEAR + r"[^.;$]{0,40}\$\s*\d", re.I)
_OPTION_WORDS = r"option|extension|extended|renewal"


def _rent_rows(text):
    """Labelled rows that state money, as (first_year, last_year, amounts, section); section is
    "primary", "option", "other" (operating costs, a termination fee, ...) or "mixed" (its lead names
    both), plus the row's (start, end). Reads a table, ORA's
    M-04 paragraph lines ("Lease Year 1 (dates): Annual Base Rent $a; Monthly Rent $b") and prose."""
    rows, section, run_end, previous = [], "primary", 0, None
    labels = list(_RENT_LABEL_RE.finditer(text))
    for i, m in enumerate(labels):
        first, last = int(m.group(3)), int(m.group(4) or m.group(3))
        if m.group(2).lower().startswith("month"):
            if not m.group(4):
                continue
            first, last = (first - 1) // 12 + 1, (last - 1) // 12 + 1
        if last < first or first < 1:
            continue
        if previous is None or m.start() - run_end > 160 or first < previous:
            # A new block of rows: the words just before it say what the block is about.
            lead = text[max(run_end, m.start() - 160):m.start()]
            other = [x.end() for x in re.finditer(_NOT_RENT, lead, re.I)]
            rent = [x.end() for x in re.finditer(_RENT_WORD, lead, re.I)]
            if re.search(_OPTION_WORDS, lead, re.I) and not re.search(
                    r"\b(?:primary|initial)\s+term|\bterm,?\s+including", re.split(r"\.\s+", lead)[-1], re.I):
                section = "option"
            elif other and not rent:
                section = "other"
            elif (other and rent[-1] < other[-1]) or (previous is not None and not lead.strip()):
                section = "mixed"
            else:
                section = "primary"
        previous, run_end = first, m.end()
        stop = min(m.end() + 220, labels[i + 1].start() if i + 1 < len(labels) else len(text))
        body = text[m.end():stop]
        body = re.split(r"(?<=[^.\s])\.\s+(?=[A-Z(\"\u201c])|" + _NOT_RENT, body, maxsplit=1, flags=re.I)[0]
        money = list(_AMOUNT_RE.finditer(body))
        amounts = [Decimal(re.sub(r"[$,\s]", "", x.group(0))) for x in money]
        if amounts:
            run_end = m.end() + money[-1].end()        # what follows is the next block's heading
            rows.append((first, last, amounts, "option" if m.group(1) else section, (m.start(), run_end)))
    return rows


def _is_rent(x, row):
    """True when `x` is this register row's monthly or annual rent."""
    month, year = _cents(row["monthly"]), row.get("annual")
    return x == month or abs(x - month * 12) <= Decimal("0.06") or (
        isinstance(year, (int, float)) and x == _cents(year))


def _row_agrees(amounts, row):
    """True: states this rent (any other figure in it is _unexplained_rents' business). False: states
    a different one. "odd": states money that is nowhere near it. None: states none."""
    month = _cents(row["monthly"])
    amounts = [x for x in amounts if x and x * 20 >= month]          # zero (abated) and per-SF figures
    if any(_is_rent(x, row) for x in amounts):
        return True
    if any(abs(x - y) <= y * Decimal("0.6") for x in amounts for y in (month, month * 12)):
        return False
    return "odd" if amounts else None


_RENT_CONTEXT_RE = re.compile(
    _RENT_WORD + r"|lease\s+year|\byears?\s+\w+|\bmonths?\s+\d|\d/\d{1,2}/\d{2}|"
    r"(?:january|february|march|april|may|june|july|august|september|october|november|december)\s+\d", re.I)
_RENT_LABELLED_RE = re.compile(
    r"\b(?:base|monthly|annual|minimum)\s+rent\W{0,4}(?:(?:shall|will|is|be|of|equal|to|in|the|amount|payable)\s+){0,6}$",
    re.I)


def _unexplained_rents(text, schedule, rows):
    """Figures stated as rent that the register does not have. CONFORMS needs this to be empty: it is
    what catches a wrong rent in a layout _rent_rows cannot read."""
    priced = [r for r in schedule if r.get("monthly")]
    monthly = [_cents(r["monthly"]) for r in priced]
    if not monthly:
        return []
    low, high = min(monthly) / 2, max(monthly) * 2
    skip = [r[4] for r in rows if r[3] in ("option", "other")]
    prorated = [month * d / of for month in monthly for of in (28, 29, 30, 31) for d in range(1, of)]
    out, seen, rent_end = [], [], None                   # seen: (position, amount), in order
    for m in _AMOUNT_RE.finditer(text):
        x = Decimal(re.sub(r"[$,\s]", "", m.group(0)))
        seen.append((m.start(), x))
        if any(a <= m.start() < b for a, b in skip):
            continue
        # The next cell or row of a table whose previous figure was rent is rent too.
        carried = rent_end is not None and re.fullmatch(r"[\s|\d/\u2013-]{0,60}", text[rent_end:m.start()])
        if x and any(_is_rent(x, r) for r in priced):
            rent_end = m.end()
        if not x or any(_is_rent(x, r) for r in priced):
            continue
        before, after = text[max(0, m.start() - 90):m.start()], text[m.end():m.end() + 45]
        before = re.split(r"\.\s+(?=[A-Z])", before)[-1]     # this sentence only
        after = re.split(r"\.\s+(?=[A-Z])", after)[0]
        labelled = _RENT_LABELLED_RE.search(before)
        if not labelled:
            if not (low <= x <= high or low * 12 <= x <= high * 12):
                continue
            if not (carried or _RENT_CONTEXT_RE.search(before) or _RENT_CONTEXT_RE.search(after)):
                continue
            other = [k.end() for k in re.finditer(_NOT_RENT + r"|additional\s+rent", before, re.I)]
            rent = [k.end() for k in re.finditer(_RENT_WORD, before, re.I)]
            if other and (not rent or rent[-1] < other[-1]):
                continue
            if not rent and re.match(r"[^.;|$]{0,30}(?:" + _NOT_RENT + ")", after, re.I):
                continue
        # The form's Partial Month Rent line: a register rent for part of a month, to the cent.
        if re.search(r"partial\s+month|pro-?\s?rat|\(\d+\)\s*days?\b", before + after, re.I) and any(
                abs(x - y) <= Decimal("0.05") for y in prorated):
            continue
        # A total column: a register rent plus the row's other charges.
        beside = [y for at, y in seen[-5:-1] if m.start() - at <= 120]
        extras = [y for y in beside if not any(_is_rent(y, r) for r in priced)]
        if extras and any(x in (_cents(r["monthly"]) + sum(extras), _cents(r["monthly"]) + extras[-1],
                                _cents(r["monthly"]) * 12 + sum(extras)) for r in priced):
            continue
        rent_end = m.end()
        out.append(x)
    return sorted(set(out))


_LATE_START_RE = re.compile(
    r"\b(?:commenc|beginn|start)\w*\b(?:(?!lease\s+year|month)[^.;|]){0,60}"
    r"(?:lease\s+year\s+(?:[3-9]\b|\d\d|three|four|five|six)|month\s+(?:1[4-9]|[2-9]\d))|"
    r"\b(?:commenc|beginn|start)\w*\b[^.;|]{0,30}\b(?:third|fourth|fifth|sixth)\s+(?:lease\s+)?year", re.I)
_DOLLAR_STEP_RE = re.compile(
    r"\brent\b[^.$%]{0,120}?(?:increas|escalat|\bstep)[^.$%]{0,60}\$\s*\d", re.I)
_YEARLY_RE = re.compile(
    r"\b(?:per|each|every|of\s+each)\s+(?:lease\s+|calendar\s+)?year\b|\bannually\b|\byearly\b|\bper\s+annum\b|"
    r"\banniversary\b|\bannual\s+(?:rent\s+)?(?:increas|escalat|adjust)|\b(?:each|every)\s+(?:12|twelve)\b", re.I)
_NOT_YEARLY_RE = re.compile(
    r"\bevery\s+(?!lease|calendar|year|12|twelve)\w+|\beach\s+(?!12)\d|\beach\s+(?:other|second|third|fifth|five|six)\b|"
    r"one[\s-]time|\bonce\b|biennial|\bfirst\s+day\s+of\s+lease\s+year\s+"
    r"(?!2\b[^.]{0,30}(?:each|every|thereafter|annually))\d", re.I)


def _rent_escalations(text):
    """(yearly, other): percentages the lease states as rent escalations, and those whose timing is
    not plainly once a year. A cost cap, a late charge, an option rate and a negated step are neither."""
    yearly, irregular = set(), set()
    for m in re.finditer(r"(?<![\d.])(\d+(?:\.\d+)?)\s*(?:%|percent\b)", text, re.I):
        before = re.split(r"[%|;\n]|\.\s", text[max(0, m.start() - 160):m.start()])[-1]
        after = re.split(r"[%|;\n]|\.(?:\s|$)", text[m.end():m.end() + 90])[0]
        # The next Basic Lease Information label ("Base Year: Not applicable") starts another subject.
        after = re.split(r"\b[A-Z][a-z]+(?: [A-Z]?[a-z]+){0,3}:", after)[0]
        both = before + " " + after
        subject = re.search(r"\brent\b|escalat", before, re.I)
        if not re.search(r"escalat|increas|adjust|\bstep", both, re.I):
            continue
        if re.search(_OPTION_WORDS, both, re.I) or re.search(
                r"\bnot\b|\bno\b|\bexceed", before[max(0, subject.start() - 12) if subject else 0:], re.I):
            continue
        other = re.search(_NOT_RENT, before, re.I) or (not subject and re.search(_NOT_RENT, after, re.I))
        if other or not re.search(r"\brent\b|escalat", both, re.I):
            continue
        plain = (_YEARLY_RE.search(both) or re.match(r"\s*(?:\)\s*)?(?:annual|/\s*y)", after, re.I))
        (yearly if plain and not _NOT_YEARLY_RE.search(both) and not _LATE_START_RE.search(both)
         else irregular).add(
            Decimal(m.group(1)).normalize())
    return yearly, irregular


def _follows_escalation(rows, pct):
    """True if the register's own rows are Year 1 escalated by `pct` a year, to the cent under
    either rounding method, so a lease that states only the formula states the same rent."""
    e = Decimal(str(pct)) / 100
    first = min(rows, key=lambda r: r.get("lease_year") or 1)
    base = _cents(first["monthly"])
    rounded, exact, year = base, base * 12, first.get("lease_year") or 1
    by_year = {r.get("lease_year"): _cents(r["monthly"]) for r in rows}
    for y in range(year + 1, max(k for k in by_year if k) + 1):
        rounded, exact = _cents(rounded * (1 + e)), _cents(exact * (1 + e))
        if y in by_year and by_year[y] not in (rounded, _cents(exact / 12)):
            return False
    return True


def _rent_amount_positions(text, amount):
    """Where `amount` is stated, leaving out a security deposit of the same size."""
    out = []
    for m in _AMOUNT_RE.finditer(text):
        if Decimal(re.sub(r"[$,\s]", "", m.group(0))) != _cents(amount):
            continue
        if re.search(r"deposit[^.$]{0,120}$", text[max(0, m.start() - 130):m.start()], re.I):
            continue
        if re.match(r"\)?,?\s*(?:as|for|\()[^.$]{0,20}security\s+deposit", text[m.end():m.end() + 50], re.I):
            continue
        out.append(m.start())
    return out


def _check_rent(reg, text):
    """EVERY row of the register's schedule, then the escalation. Until v2.12.13 only Year 1 was
    compared, so a lease with the right first year and wrong later years read CONFORMS."""
    rent = reg.get("rent") or {}
    schedule = rent.get("schedule") or []
    if not schedule:
        return {"status": "MISSING", "detail": "register has no rent.schedule"}
    # M-04 fills both blanks with digits: "3 percent (3%)" states one figure.
    text = re.sub(r"(\d+(?:\.\d+)?)\s*(?:percent|%)\s*\(\s*\1\s*%\s*\)", r"\1%", text, flags=re.I)
    lease_rows = _rent_rows(text)
    unread = []
    years = [int(r.get("lease_year") or i + 1) for i, r in enumerate(schedule)]
    found, missing, conflicts, both, unpriced, loose, split = [], [], [], [], [], [], []
    for year, row in zip(years, schedule):
        option = bool(re.search(_OPTION_WORDS, str(row.get("period") or ""), re.I))
        label = str(row["period"]) if option else f"Lease Year {year}"
        if row.get("monthly") is None:
            unpriced.append(label)
            continue
        siblings = [r for y, r in zip(years, schedule) if y == year and r.get("monthly") is not None]
        if len({_cents(r["monthly"]) for r in siblings}) > 1 and label not in split:
            split.append(label)                # two rents in one year: which months each covers is not read
        stated_here = [x for x in lease_rows if x[0] <= year <= x[1]
                       and (x[3] in ("primary", "mixed") or (option and x[3] == "option"))
                       and not any(_is_rent(a, r) for a in x[2] for r in siblings if r is not row)]
        verdicts = [(_row_agrees(x[2], row), x[2]) for x in stated_here]
        # A block that also names other charges may not be rent at all: disagreeing is a question.
        verdicts = [("odd" if ok is False and x[3] == "mixed" else ok, v)
                    for (ok, v), x in zip(verdicts, stated_here)]
        wrong = [x for ok, x in verdicts if ok is False]
        odd = [x for ok, x in verdicts if ok == "odd"]
        stated = f"{label} (${row['monthly']:,.2f}/month)"
        if wrong:
            note = (f"{label} states " + ", ".join(f"${x:,}" for x in wrong[0])
                    + f" vs register's ${row['monthly']:,.2f}/month")
            (both if any(ok is True for ok, _ in verdicts) else conflicts).append(note)
        elif any(ok is True for ok, _ in verdicts):
            found.append(label)
        elif odd:
            unread.append(f"{label} states " + ", ".join(f"${x:,}" for x in odd[0]) + f", not {stated}")
        elif _rent_amount_positions(text, row["monthly"]):
            found.append(label)
            loose.append(row["monthly"])       # stated, but on no row that names its year
        else:
            missing.append(stated)
    if conflicts:
        return {"status": "CONFLICT", "detail": "; ".join(conflicts + both + unread)}

    esc = rent.get("escalation") or {}
    esc_type, esc_value = esc.get("type"), esc.get("value")
    fixed = esc_type == "fixed_pct" and esc_value is not None
    in_lease, irregular = _rent_escalations(text)
    esc_ok = Decimal(str(esc_value)).normalize() in in_lease if fixed else None
    if not found and not both and not unread:
        return {"status": "PARTIAL" if esc_ok else "MISSING",
                "detail": ("escalation language found but no" if esc_ok else "no")
                          + " rent figure from the register's schedule was found"
                          + (f"; register also specifies a '{esc_type}' escalation requiring "
                             f"manual verification" if esc_type in ("cpi", "fixed_amount") else "")}
    # Year 1 plus the formula is a complete statement of rent only when the register's rows follow
    # the formula AND the lease prints no later rows of its own (those would have to be compared).
    formula_only = (len(found) == 1 and found[0] == f"Lease Year {years[0]}" and missing and esc_ok
                    and not unpriced and _follows_escalation(schedule, esc_value)
                    and not any(x[3] == "option" or (x[1] > years[0] and (
                        x[3] != "other" or any(_row_agrees([a], r) in (True, False) for a in x[2]
                                               for r in schedule[:1]))) for x in lease_rows)
                    and not _LATER_RENT_RE.search(text)
                    and len(_DATED_ROW_RE.findall(text)) < 2)
    gaps = ["the lease states two different rents: " + x for x in both] + unread
    stray = _unexplained_rents(text, schedule, lease_rows)
    if stray:
        gaps.append("figures stated as rent that the register does not have: "
                    + ", ".join(f"${x:,}" for x in stray[:6]))
    if split:
        gaps.append("the register has two rents in " + ", ".join(split) + "; check which months each covers")
    if esc_type != "fixed_amount" and _DOLLAR_STEP_RE.search(text):
        gaps.append("the lease states a dollar rent increase that the register does not have")
    if missing and not formula_only:
        gaps.append("not found in the lease: " + ", ".join(missing))
    at = -1
    for i, amount in enumerate(loose):
        if i and amount == loose[i - 1]:
            continue
        at = next((x for x in _rent_amount_positions(text, amount) if x > at), None)
        if at is None:
            gaps.append("the rents appear in a different order than the register's years")
            break
    if unpriced:
        gaps.append("register has no monthly figure for " + ", ".join(unpriced))
    extra = sorted(in_lease - ({Decimal(str(esc_value)).normalize()} if fixed else set()))
    if fixed and not esc_ok:
        gaps.append(f"the register's {esc_value:g}% escalation was not found in a rent clause")
    elif esc_type in ("cpi", "fixed_amount"):
        # No single string states these, so they are never reported as verified.
        gaps.append(f"the register's '{esc_type}' escalation requires manual verification "
                    f"(not text-matchable)")
    if irregular:
        gaps.append("rent escalation of " + ", ".join(f"{float(x):g}%" for x in sorted(irregular))
                    + " is not stated as yearly")
    if extra and esc_type not in ("cpi", "fixed_amount"):
        gaps.append("the lease also states a rent escalation of "
                    + ", ".join(f"{float(x):g}%" for x in extra) + " that the register does not have")
    summary = (f"Year-1 rent ${schedule[0]['monthly']:,.2f} found; later years follow from the stated "
               f"{esc_value:g}% escalation" if formula_only
               else f"{len(found)} of {len(schedule)} rent schedule row(s) found")
    if gaps:
        return {"status": "PARTIAL", "detail": summary + "; " + "; ".join(gaps)}
    return {"status": "CONFORMS",
            "detail": summary + (f", with the {esc_value:g}% escalation" if fixed and not formula_only else "")}


_EXPENSE_PHRASES = {
    # Anchored to RENT/expense-structure phrasing, not the bare word
    # "gross" -- every ORA lease's exculpation/indemnity clause contains
    # "gross negligence", which a bare \bgross\b match fires on regardless
    # of expense structure, producing both a false CONFORMS (any lease,
    # any structure) and a false CONFLICT against a genuine NNN lease with
    # no "gross" rent language at all. Caught in independent review.
    "gross": r'(?:full[\s-]service\s+gross|gross\s+(?:basis|rent|lease)|'
             r'rent\s+(?:is|shall\s+be|are)\s+(?:calculated\s+)?(?:on\s+a\s+)?gross)',
    "modified_gross_base_year": r'base\s+year',
    "nnn": r'\btriple\s+net\b|\bNNN\b',
}


def _check_expense_structure(reg, text):
    t = (reg.get("expense_structure") or {}).get("type")
    if not t:
        return {"status": "MISSING", "detail": "register has no expense_structure.type"}
    pat = _EXPENSE_PHRASES.get(t)
    if pat and re.search(pat, text, re.I):
        return {"status": "CONFORMS", "detail": f"expense structure '{t}' language found"}
    for other_t, other_pat in _EXPENSE_PHRASES.items():
        if other_t != t and re.search(other_pat, text, re.I):
            return {"status": "CONFLICT",
                    "detail": f"lease reads as '{other_t}' but register specifies '{t}'"}
    return {"status": "MISSING", "detail": f"no '{t}' expense-structure language found"}


def _check_utilities(reg, text):
    u = reg.get("utilities") or {}
    total, hits, missing = 0, 0, []
    for key in ("electric", "water_sewer"):
        val = u.get(key)
        if not val:
            continue
        total += 1
        # NOT `or _phrase_present(key, text)` -- falling back to the bare
        # field NAME ("electric") made the row effectively unfailable
        # (almost every lease mentions "electric" somewhere) regardless of
        # what the register's actual enum VALUE says (e.g. who pays, or on
        # what basis); caught in independent review.
        if _phrase_present(val, text):
            hits += 1
        else:
            missing.append(key)
    if total == 0:
        return {"status": "CONFORMS", "detail": "register specifies no utilities detail"}
    if hits == total:
        return {"status": "CONFORMS", "detail": "utilities allocation language found"}
    if hits == 0:
        return {"status": "MISSING", "detail": "no utilities allocation language found"}
    return {"status": "PARTIAL", "detail": f"missing: {', '.join(missing)}"}


def _anchored_amount_row(text, amount, what, patterns, clause=None):
    """Compare `amount` with the figure stated FOR `what`; group 1 of each pattern is that figure.
    Two different figures for it, or an equal figure somewhere else in the lease (one month's rent,
    an umbrella limit), is PARTIAL, not a match."""
    figures = {m.start(1): m.group(1) for p in patterns
               for m in re.finditer(p, clause or text, re.I)}
    figures = [figures[k] for k in sorted(figures)]
    right = [f for f in figures if _find_dollar_amount(f, amount)]
    wrong = [f for f in figures if not _find_dollar_amount(f, amount)]
    if right and wrong:
        return {"status": "PARTIAL",
                "detail": f"lease states both {right[0]} and {wrong[0]} {what} vs register's "
                          f"${amount:,.2f}; verify by hand"}
    if right:
        return {"status": "CONFORMS",
                "detail": f"lease states {right[0]} {what}, matching register's ${amount:,.2f}"}
    if wrong:
        return {"status": "CONFLICT",
                "detail": f"lease states {wrong[0]} {what} vs register's ${amount:,.2f}"}
    if _find_dollar_amount(text, amount):
        return {"status": "PARTIAL",
                "detail": f"${amount:,.2f} appears in the lease, but not as the {what}; "
                          f"verify the clause by hand"}
    return {"status": "MISSING", "detail": f"no {what} figure of ${amount:,.2f} found"}


_MONEY = r"(\$\s*[\d,]+(?:\.\d{2})?)(?![\d,]*\d)"


def _check_security_deposit(reg, text):
    amount = (reg.get("security_deposit") or {}).get("amount")
    if amount is None:
        return {"status": "MISSING", "detail": "register has no security_deposit.amount"}
    return _anchored_amount_row(text, amount, "Security Deposit", (
        # "$1,800.00 as a security deposit", '$1,800.00 (the "Security Deposit")'; not a combined
        # payment, "$4,000.00 (the Security Deposit and the first month's rent)".
        _MONEY + r"\)?,?\s*(?:(?:as|for)\s+(?:a|the|its|Tenant's)\s+|\(\s*(?:the\s+)?[\"\u201c]?)"
                 r"security\s+deposit(?!\s+(?:and|plus)\b)",
        r"security\s+deposit(?:(?!\brent\b|installment|\bfee\b)[^.$]){0,120}?" + _MONEY))


def _check_parking(reg, text):
    count = (reg.get("parking") or {}).get("overnight_vehicles")
    if count is None:
        return {"status": "CONFORMS", "detail": "register specifies no overnight-vehicle allowance"}
    pat = _num_pattern(count)
    if (re.search(pat + r'.{0,40}(?:overnight|vehicle)', text, re.I)
            or re.search(r'(?:overnight|vehicle).{0,40}' + pat, text, re.I)):
        return {"status": "CONFORMS", "detail": f"{count} overnight vehicle(s) found"}
    return {"status": "MISSING",
            "detail": f"no overnight-parking allowance of {count} vehicle(s) found"}


def _check_landlord_work(reg, text):
    items = ((reg.get("landlord_work") or {}).get("items")) or []
    if not items:
        return {"status": "CONFORMS", "detail": "register specifies no landlord work items"}
    # threshold=0.5 (majority-of-significant-words, see _phrase_present):
    # these are free-text prose descriptions, not fixed enum values, and
    # requiring every word verbatim made this row essentially unfailable
    # to CONFORM against ORA's own canonical example register -- caught
    # in independent review.
    hits = sum(1 for item in items if _phrase_present(item, text, threshold=0.5))
    if hits == len(items):
        return {"status": "CONFORMS", "detail": f"all {len(items)} landlord-work item(s) referenced"}
    if hits == 0:
        return {"status": "MISSING",
                "detail": f"none of the {len(items)} register landlord-work item(s) found"}
    return {"status": "PARTIAL", "detail": f"only {hits} of {len(items)} landlord-work item(s) found"}


def _check_maintenance(reg, text):
    alloc = (reg.get("maintenance") or {}).get("allocation")
    if not alloc:
        return {"status": "MISSING", "detail": "register has no maintenance.allocation"}
    if alloc == "LOI_landlord_hvac_and_major_mechanicals":
        ok = bool(re.search(r'Landlord.{0,60}(?:responsible|maintain)\w*.{0,60}HVAC', text, re.I | re.S))
        return ({"status": "CONFORMS", "detail": "Landlord-HVAC maintenance allocation found"} if ok else
                {"status": "MISSING", "detail": "no Landlord-HVAC maintenance allocation language found"})
    if alloc == "ORA_form_default_tenant_hvac":
        ok = bool(re.search(r'Tenant.{0,60}(?:responsible|maintain)\w*.{0,60}HVAC', text, re.I | re.S))
        return ({"status": "CONFORMS", "detail": "Tenant-HVAC maintenance allocation (ORA default) found"} if ok else
                {"status": "MISSING", "detail": "no Tenant-HVAC maintenance allocation language found"})
    return {"status": "PARTIAL",
            "detail": f"custom maintenance.allocation ('{alloc}') requires manual verification"}


def _check_insurance(reg, text):
    agg = (reg.get("insurance") or {}).get("cgl_aggregate")
    if agg is None:
        return {"status": "CONFORMS", "detail": "register specifies no insurance limits"}
    general = (_MONEY + r"\)?,?\s*(?:(?:in\s+the|for\s+the|as\s+the|annual)\s+)*general\s+aggregate",
               r"general\s+aggregate(?:(?!umbrella|excess|products)[^.$;]){0,60}?" + _MONEY)
    clause = text
    if not any(re.search(p, text, re.I) for p in general):
        # A bare "aggregate" is the CGL limit only in a sentence about CGL, outside other policies' words.
        clause = " ".join(x for x in re.split(r"(?<=\.)\s+", text)
                          if re.search(r"commercial\s+general|\bCGL\b", x, re.I))
        clause = re.sub(r"(?:umbrella|excess|products|pollution|professional|auto)[^.;]{0,200}", " ",
                        clause, flags=re.I)
        general = (_MONEY + r"\)?,?\s*(?:(?:in\s+the|for\s+the|as\s+the|annual)\s+)*aggregate",
                   r"annual\s+aggregate[^.$;]{0,60}?" + _MONEY)
    return _anchored_amount_row(text, agg, "general aggregate", general, clause)


def _check_broker(reg, text):
    dual = (reg.get("broker") or {}).get("dual_agency")
    if not dual:
        return {"status": "CONFORMS", "detail": "register does not require dual-agency disclosure"}
    if re.search(r'dual\s+agen', text, re.I):
        return {"status": "CONFORMS", "detail": "dual-agency disclosure language found"}
    return {"status": "MISSING",
            "detail": "register flags dual agency but no dual-agency language found in lease"}


def _check_signage(reg, text):
    signage = reg.get("signage")
    if not signage:
        return {"status": "CONFORMS", "detail": "register specifies no signage right"}
    # threshold=0.5, same rationale as _check_landlord_work: signage is a
    # free-text grant description, not an enum value.
    if _phrase_present(signage, text, threshold=0.5):
        return {"status": "CONFORMS", "detail": "signage right language found"}
    if re.search(r'\bsignage\b', text, re.I):
        return {"status": "PARTIAL",
                "detail": "lease addresses signage but not matching the register's grant"}
    return {"status": "MISSING",
            "detail": "register grants a signage right not found in the lease text"}


def _check_open_items(reg, text):
    """Carry-through of the register's open_items. String items (v1.0 shape)
    are unresolved by definition; object items are resolved only when
    `resolution` is non-null AND the `lease_clause` phrase is present in the
    lease (a resolution with no clause to verify stays unresolved -- the
    conservative call for a pre-signature gate). Returns None (row omitted,
    NOT CONFORMS) when the array is empty or absent."""
    items = reg.get("open_items") or []
    if not items:
        return None
    unresolved, resolved = [], 0
    for it in items:
        if isinstance(it, str):
            unresolved.append(it)
            continue
        label = it.get("item") or "(unnamed item)"
        clause = it.get("lease_clause")
        if (it.get("resolution") is not None and clause
                and _phrase_present(clause, text, threshold=0.6)):
            resolved += 1
        else:
            unresolved.append(label)
    if not unresolved:
        return {"status": "CONFORMS",
                "detail": f"all {resolved} open item(s) resolved and carried into the lease"}
    status = "PARTIAL" if resolved else "MISSING"
    return {"status": status,
            "detail": f"{len(unresolved)} unresolved of {len(items)}: " + "; ".join(unresolved)}


_CONFORMANCE_CHECKERS = [
    ("landlord", _check_landlord),
    ("tenant", _check_tenant),
    ("co_tenants", _check_co_tenants),
    ("premises", _check_premises),
    ("use", _check_use),
    ("term", _check_term),
    ("options", _check_options),
    ("rent", _check_rent),
    ("expense_structure", _check_expense_structure),
    ("utilities", _check_utilities),
    ("security_deposit", _check_security_deposit),
    ("parking", _check_parking),
    ("landlord_work", _check_landlord_work),
    ("maintenance", _check_maintenance),
    ("insurance", _check_insurance),
    ("broker", _check_broker),
    ("signage", _check_signage),
    ("open_items", _check_open_items),
]
# Deliberately NOT covered by a row: `special_provisions` (a heterogeneous
# array of ad-hoc title/text/placement clauses with no fixed shape to match
# against -- generic text-presence matching against arbitrary custom clause
# text is unreliable enough to be worse than no row at all) and the
# sub-fields of already-covered categories not independently checked here
# (e.g. utilities.gas/.trash, parking.allocation/.vehicle_class_cap). Flag
# these for manual review in the memo per lease-generation's SKILL.md
# rather than reporting a false CONFORMS for coverage this mode does not
# actually verify.


def build_conformance_matrix(register, text):
    """One row per deal-terms-register field category (see
    _CONFORMANCE_CHECKERS), each a CONFORMS / CONFORMS+ / PARTIAL / MISSING
    / CONFLICT verdict against the drafted lease's extracted text -- the
    SKILL.md 'LOI conformance matrix' gate, as a scanner-owned, testable
    output instead of a manual judgment call."""
    rows = []
    for category, fn in _CONFORMANCE_CHECKERS:
        try:
            result = fn(register, text)
            if result is None:          # row omitted (e.g. open_items empty)
                continue
        except Exception as e:                                      # noqa: BLE001
            # One malformed register field (wrong type, missing nested
            # key) must not crash the whole matrix -- mirrors
            # run_checks()'s "a broken check degrades, it never blinds the
            # report" posture (ora_doc_qc.py). MISSING (a blocking status)
            # rather than silently dropped: an uncheckable field reads as
            # "not verified", the conservative call for a pre-signature
            # gate. Caught in independent review.
            result = {"status": "MISSING", "detail": f"could not evaluate: {e}"}
        rows.append({"category": category,
                     "section": _SECTION_HINTS.get(category, ""),
                     "status": result["status"],
                     "detail": result["detail"]})
    return rows


def _conformance_summary(rows):
    counts = {}
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    return counts


def _print_conformance_report(report):
    print("=" * 78)
    print(f"REGISTER   {report['register']}")
    print(f"LEASE      {report['lease_file']}")
    print("-" * 78)
    for r in report["rows"]:
        print(f"[{r['status']:<9}] {r['category']:<16} {r['section']}")
        print(f"            {r['detail']}")
    print("-" * 78)
    tally = " · ".join(f"{v} {k}" for k, v in sorted(report["summary"].items()))
    print(f"SUMMARY    {tally}")
    blocking = [r for r in report["rows"] if r["status"] in ("PARTIAL", "MISSING", "CONFLICT")]
    if blocking:
        print(f"GATE       {len(blocking)} row(s) not clear to ship without a resolved "
              f"gate (SKILL.md '3. Gates' item 4): " + ", ".join(r["category"] for r in blocking))
    else:
        print("GATE       clean -- every row CONFORMS or CONFORMS+")
    print()


def _run_loi_conformance(argv):
    ap = argparse.ArgumentParser(
        description="ORA LOI-conformance matrix: deal-terms register vs. a drafted lease")
    ap.add_argument("--loi-conformance", metavar="REGISTER_JSON", required=True,
                    help="deal-terms-register.json (see lease-generation/references/"
                         "deal-terms-register.schema.json)")
    ap.add_argument("lease_file", help="the drafted lease DOCX to check against the register")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)

    try:
        with open(a.loi_conformance, encoding="utf-8") as f:
            register = json.load(f)
    except Exception as e:                                          # noqa: BLE001
        print(f"ERROR: could not read register {a.loi_conformance}: {e}", file=sys.stderr)
        return 2
    if not isinstance(register, dict):
        print(f"ERROR: {a.loi_conformance} is not a JSON object -- a deal-terms "
              f"register must be a top-level object.", file=sys.stderr)
        return 2

    # Mirrors ora_doc_qc.scan()'s own guards (missing file, extraction
    # exception) so a bad --loi-conformance invocation gets exit 2 (usage/
    # data error), never exit 1 -- exit 1 means "the matrix was computed
    # and at least one row blocks", and collapsing an operational failure
    # into that code let an automated caller read a crash as a real
    # conformance verdict. Caught in independent review.
    if not os.path.exists(a.lease_file):
        print(f"ERROR: no such file: {a.lease_file}", file=sys.stderr)
        return 2
    try:
        body, meta = extract(a.lease_file, want_footer=True)
    except Exception as e:                                          # noqa: BLE001
        print(f"ERROR: extraction failed on {a.lease_file}: {e}", file=sys.stderr)
        return 2
    if body is None:
        print(f"ERROR: {a.lease_file} is UNREADABLE ({meta['words']} words) -- "
              f"no conformance result.", file=sys.stderr)
        return 2

    rows = build_conformance_matrix(register, norm(body))
    report = {"register": os.path.basename(a.loi_conformance),
              "lease_file": os.path.basename(a.lease_file),
              "rows": rows, "summary": _conformance_summary(rows)}

    if a.json:
        print(json.dumps(report, indent=2))
    else:
        _print_conformance_report(report)

    blocking = any(r["status"] in ("PARTIAL", "MISSING", "CONFLICT") for r in rows)
    return 1 if blocking else 0


# ==========================================================================
# --loi-audit mode -- standard scan + conformance matrix, one call (v2.8)
# ==========================================================================
# Composition only: no new check logic lives here. It runs ora_doc_qc.scan()
# over CHECKS (T3/T4/D1/D2 included) and build_conformance_matrix(), prints
# both, and exits with the max of the two component codes (2 > 1 > 0).

def _run_loi_audit(argv):
    ap = argparse.ArgumentParser(
        description="ORA LOI-Lease Audit: full scan + register-vs-lease conformance matrix")
    ap.add_argument("--loi-audit", metavar="REGISTER_JSON", required=True)
    ap.add_argument("lease_file")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--allow-tokens", action="store_true")
    ap.add_argument("--no-ocr", action="store_true")
    _add_mode_args(ap)
    a = ap.parse_args(argv)

    try:
        with open(a.loi_audit, encoding="utf-8") as f:
            register = json.load(f)
    except Exception as e:                                          # noqa: BLE001
        print(f"ERROR: could not read register {a.loi_audit}: {e}", file=sys.stderr)
        return 2
    if not isinstance(register, dict):
        print(f"ERROR: {a.loi_audit} is not a JSON object -- a deal-terms "
              f"register must be a top-level object.", file=sys.stderr)
        return 2

    register_scan_path(a.lease_file)
    # v3.0: same form resolution as the standard scan (a v2.7 document with no
    # conflict still gets exactly CHECKS).
    plan = plan_scan(a.lease_file, a.form, a.power_rights, allow_ocr=not a.no_ocr)
    scan_report = scan(a.lease_file, plan["checks"], a.allow_tokens, allow_ocr=not a.no_ocr,
                       want_footer=True)
    if scan_report is None:
        return 2                        # scan() already printed the reason
    scan_report["form"], scan_report["na"] = plan["form"], plan["na"]
    note_word_file(scan_report)
    scan_report["pending"] = (pending_power(plan, a.lease_file, a.allow_tokens)
                              if not scan_report["unreadable"] else [])
    if scan_report["unreadable"]:
        if a.json:
            print(json.dumps({"scan": [scan_report], "matrix": None, "exit": 2}, indent=2))
        else:
            print_report(scan_report)
            print("AUDIT: unreadable lease -- no scan or matrix result - exit 2")
        return 2

    body, _meta = extract(a.lease_file, allow_ocr=not a.no_ocr, want_footer=True)
    rows = build_conformance_matrix(register, norm(body))
    matrix = {"register": os.path.basename(a.loi_audit),
              "lease_file": os.path.basename(a.lease_file),
              "rows": rows, "summary": _conformance_summary(rows)}
    failures = scan_report["failures"]
    n_block = sum(1 for f in failures if f["severity"] == "BLOCK")
    bad_rows = [r for r in rows if r["status"] in ("PARTIAL", "MISSING", "CONFLICT")]
    code = max(1 if failures else 0, 1 if bad_rows else 0)

    if a.json:
        print(json.dumps({"scan": [scan_report], "matrix": matrix, "exit": code}, indent=2))
    else:
        print_report(scan_report)
        print_mode_block(scan_report)
        print("=" * 78)
        _print_conformance_report(matrix)
        print(f"AUDIT: {len(failures)} scan failure(s) [{n_block} BLOCK] · "
              f"{len(bad_rows)} matrix row(s) · exit {code}")
    return code


def main():
    argv = sys.argv[1:]
    # Matches both the space form ("--loi-conformance reg.json") and
    # argparse's own "=" form ("--loi-conformance=reg.json") -- a plain
    # `in argv` membership test missed the latter, silently falling through
    # to the standard scan mode's build_cli(), which does not know the flag
    # and dies with a misleading "unrecognized arguments" usage error.
    if any(a == "--loi-audit" or a.startswith("--loi-audit=") for a in argv):
        sys.exit(_run_loi_audit(argv))
    if any(a == "--loi-conformance" or a.startswith("--loi-conformance=") for a in argv):
        sys.exit(_run_loi_conformance(argv))
    sys.exit(_run_scan_cli(argv))


OCR_ABSENCE_NOTE = ("Absence findings (A6, B5, B6a-B6c, B7, C1-C8, "
                    "F10, F11) are PROVISIONAL - OCR text is lossy, "
                    "so confirm against the page images before "
                    "reporting a clause missing.")


def _add_mode_args(ap):
    ap.add_argument("--form", choices=FORM_FAMILIES, default=None,
                    help="scan as this form line (v2.7 long-form NNN, v3.0 short-form MG). "
                         "Default: auto-detect from the footer tag, then structure. A "
                         "declared form the document contradicts FAILS (F0 BLOCK).")
    ap.add_argument("--power-rights", action="store_true",
                    help="enforce the power-rights standard (FP1-FP8) even on a form "
                         "older than v2.8 / v3.1 (pre-release drafting).")
    return ap


def _run_scan_cli(argv):
    """ora_doc_qc.run_cli() equivalent with form resolution per file. Same
    flags, same report block, same exit codes (0 clean, 1 failures, 2
    usage/extraction/unreadable); adds a FORM line, N/A lines and the
    PENDING power-rights block after each report (and the same keys in
    --json)."""
    a = _add_mode_args(build_cli("ORA lease-form QC gate")).parse_args(argv)
    reports, bad = [], 0
    for f in a.files:
        if os.path.exists(f):
            register_scan_path(f)
        plan = plan_scan(f, a.form, a.power_rights, allow_ocr=not a.no_ocr)
        r = scan(f, plan["checks"], a.allow_tokens, allow_ocr=not a.no_ocr, want_footer=True)
        if r is None:
            bad = 2
            continue
        r["form"], r["na"] = plan["form"], plan["na"]
        note_word_file(r)
        r["pending"] = pending_power(plan, f, a.allow_tokens) if not r["unreadable"] else []
        reports.append(r)
        if r["unreadable"]:
            bad = 2
    if a.json:
        print(json.dumps(reports, indent=2))
    else:
        for r in reports:
            print_report(r, ocr_absence_note=OCR_ABSENCE_NOTE)
            if not r["unreadable"]:
                print_mode_block(r)
    if any(r["failures"] for r in reports):
        return 1
    return bad


if __name__ == "__main__":
    main()
