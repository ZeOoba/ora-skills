#!/usr/bin/env python3
"""Extract revisions from a .docx REGARDLESS of how they are encoded.

Why this exists
---------------
Workflow 2 and legal-intelligence Module 6 both used to assume "DOCX with tracked
changes" — i.e. OOXML <w:ins>/<w:del> elements. That assumption is wrong for a large
share of the paper ORA actually receives. Law firms running Litera Compare (formerly
DeltaView / Change-Pro), Workshare Compare, or Word's own "Compare Documents" ship a
FLATTENED document in which revisions are ordinary runs carrying strikethrough or
underline CHARACTER FORMATTING. Such a file contains ZERO <w:ins>/<w:del> elements.

A session that greps for <w:ins> on one of those files finds nothing and concludes
"seller returned it clean / accepted everything." That is a false negative on the
entire redline.

    Origin: 2026-07-31, Pursuit P-01 (Cincinnati-area). Seller's counsel delivered
    "PSA -- [deal] Seller Redline 07-31-2026.docx" — a Litera Compare
    output with 0 tracked changes and 29 real revisions encoded as red strikethrough
    and blue double-underline. A naive tracked-change parse returned nothing.

Second, subtler payoff: a compare-tool summary block names the BASELINE the other
side compared against. On that deal the block read "Original DMS: … Purchaser Clean
07-22-2026.docx" — which is what proved seller had ACCEPTED the whole 07-22 package
rather than merely declining to comment on it. Always read the base.

What counts as a revision here
------------------------------
  * <w:ins>/<w:del>/<w:moveTo>/<w:moveFrom> anywhere in the document, headers,
    footers, footnotes or endnotes
  * compare-tool character formatting (strikethrough / coloured underline)
  * counsel COMMENTS in word/comments.xml — a "PSA with comments" file carries no
    revisions at all and must not be reported as clean

A document may carry MORE THAN ONE encoding at once (a compare output that counsel
then tracked-edited before sending). All present encodings are reported; none is
allowed to mask another.

Usage
-----
    python extract_revisions.py FILE.docx                 # detect + report
    python extract_revisions.py FILE.docx --json          # machine-readable
    python extract_revisions.py FILE.docx --quiet         # summary only, no bodies
    python extract_revisions.py FILE.docx --text --out FILE.txt
                                                          # whole document as UTF-8 text,
                                                          # revisions marked where they sit
Use --out, not a shell redirect: Windows PowerShell 5.1 re-encodes redirected text and
corrupts section signs, quotes and dashes.

Exit codes
----------
    0  revisions and/or comments found
    1  file genuinely clean
    2  AMBIGUOUS — clean by every detector, but filename/content says it should not
       be. Treat as a hard stop and inspect by eye before reporting "no changes."
    3  usage / read error

Stdlib only (zipfile + ElementTree). No python-docx, no lxml. Python 3.8+.
"""
from __future__ import annotations

import json
import os
import re
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W_STRICT = "http://purl.oclc.org/ooxml/wordprocessingml/main"
W = "{" + W_NS + "}"
M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"

SUMMARY_MARKERS = (
    "summary report", "litera compare", "workshare compare", "deltaview",
    "change-pro", "document comparison done on", "comparison by workshare", "comparison by litera",
)
SUMMARY_FIELD_RE = re.compile(
    r"document comparison done on\b"
    r"|^document comparison (done )?by (workshare|deltaview|litera|change-pro)|^document [12] id\b|^total changes:?$"
    r"|^(original|modified)\s+(dms|file|filename|document|doc)\b[^:]*:")
LINK_STYLES = ("Hyperlink", "FollowedHyperlink", "InternetLink")
EXPECT_REVISIONS_RE = re.compile(
    r"redline|black\s*line|blackline|compare|markup|marked[\s_-]*up|tracked|revis|comment",
    re.IGNORECASE,
)
NEUTRAL_COLORS = {None, "", "auto", "000000", "FFFFFF"}
REVISION_TAGS = (W + "ins", W + "del", W + "moveTo", W + "moveFrom")
KIND_OF = {W + "ins": "INSERT", W + "del": "DELETE",
           W + "moveTo": "MOVE-TO", W + "moveFrom": "MOVE-FROM"}
# Every part that can carry tracked changes, not just the body.
REVISION_PARTS = ("word/document.xml", "word/footnotes.xml", "word/endnotes.xml")
HEADER_FOOTER_RE = re.compile(r"^word/(header|footer)\d*\.xml$")


def _parts(z: zipfile.ZipFile) -> list:
    names = [n for n in REVISION_PARTS if n in z.namelist()]
    names += sorted(n for n in z.namelist() if HEADER_FOOTER_RE.match(n))
    return names


def _read(z: zipfile.ZipFile, name: str) -> ET.Element:
    """Parse one part. Strict-namespace files are read as transitional, and the
    mc:Fallback copy of a text box is dropped so its text is not counted twice (kept when
    the main copy has no text)."""
    root = ET.fromstring(z.read(name).replace(W_STRICT.encode(), W_NS.encode()))
    for alt in root.iter(MC + "AlternateContent"):
        if any(c.find(".//" + W + "p") is not None for c in alt.findall(MC + "Choice")):
            for fb in alt.findall(MC + "Fallback"):
                alt.remove(fb)
    return root


def _on(el) -> bool:
    """A toggle or underline element is on unless its value switches it off."""
    return el is not None and (el.get(W + "val") or "true").lower() not in (
        "0", "false", "off", "none")


def _checkbox(box: ET.Element) -> str:
    state = box.find(W + "checked")
    if state is None:
        state = box.find(W + "default")
    return "[checkbox: {}]".format("checked" if _on(state) else "unchecked")


def _run_text(run: ET.Element) -> str:
    """Text of one run. Anything with no plain-text form leaves a visible placeholder.
    A text box inside the run is skipped: its paragraphs are read on their own."""
    if run.tag == M + "oMath":
        return "[equation: {}]".format("".join(n.text or "" for n in run.iter(M + "t")))
    out = []

    def walk(el):
        for node in el:
            tag = node.tag
            if tag in (W + "t", W + "delText"):
                out.append(node.text or "")
            elif tag in (W + "tab", W + "ptab"):
                out.append("\t")
            elif tag in (W + "br", W + "cr"):
                out.append(" ")
            elif tag == W + "noBreakHyphen":
                out.append("-")
            elif tag == W + "sym":
                out.append("[symbol {}]".format(node.get(W + "char") or "?"))
            elif tag == W + "checkBox":
                out.append(_checkbox(node))
            elif tag == W + "ddList":
                out.append("[drop-down]")
            elif tag in (W + "footnoteReference", W + "endnoteReference"):
                out.append("[{} {}]".format(
                    "footnote" if tag == W + "footnoteReference" else "endnote",
                    node.get(W + "id")))
            elif tag not in (W + "rPr", W + "txbxContent"):
                walk(node)

    walk(run)
    return "".join(out)


def _style_chain(styles: dict, sid):
    seen = set()
    while sid in styles and sid not in seen:
        seen.add(sid)
        yield styles[sid]
        based = styles[sid].find(W + "basedOn")
        sid = based.get(W + "val") if based is not None else None


def _styles(z: zipfile.ZipFile) -> dict:
    if "word/styles.xml" not in z.namelist():
        return {}
    return {s.get(W + "styleId"): s for s in _read(z, "word/styles.xml").iter(W + "style")}


def _run_format(run: ET.Element, styles: dict, para=None) -> dict:
    """Effective strike / underline / colour: the run's own setting, else its character
    style's (some compare tools mark revisions only through a style). A strike can also come
    from the paragraph's style."""
    own = run.find(W + "rPr")
    style = own.find(W + "rStyle") if own is not None else None
    sid = style.get(W + "val") if style is not None else None
    sources = [own] + [s.find(W + "rPr") for s in _style_chain(styles, sid)]
    sources = [s for s in sources if s is not None]

    def first(tag):
        return next((s.find(W + tag) for s in sources if s.find(W + tag) is not None), None)

    u, color = first("u"), first("color")
    strike, dstrike = first("strike"), first("dstrike")
    if strike is None and dstrike is None and para is not None:
        ps = para.find(W + "pPr/" + W + "pStyle")
        chain = _style_chain(styles, ps.get(W + "val") if ps is not None else None)
        strike = next((s.find(W + "rPr/" + W + "strike") for s in chain
                       if s.find(W + "rPr/" + W + "strike") is not None), None)
    return {
        "strike": _on(strike) or _on(dstrike),
        "underline": u.get(W + "val") if _on(u) else None,
        "color": color.get(W + "val") if color is not None else None,
        "style": sid,
    }


def _walk_runs(el: ET.Element, state=None):
    """Yield (run, kind_or_None) in document order, tracking <w:ins>/<w:del> ancestry.
    Text inserted within a deletion or a move-from has left that spot, so the removal wins."""
    for child in el:
        tag = child.tag
        if tag in (W + "r", M + "oMath"):
            yield child, state
        elif tag in REVISION_TAGS:
            kind = KIND_OF[tag]
            gone = state in ("DELETE", "MOVE-FROM")
            yield from _walk_runs(child, state if gone else kind)
        elif tag in (W + "rPr", W + "pPr"):
            continue
        else:
            yield from _walk_runs(child, state)


def _format_kind(f: dict, prefer_double: bool):
    """Revision kind carried by compare-tool character formatting, or None."""
    if f["strike"]:
        return "DELETE"
    if f["style"] in LINK_STYLES and f["underline"] != "double":
        return None  # an ordinary link; a compare tool's double underline still counts
    if (f["underline"] and f["color"] not in NEUTRAL_COLORS
            and (f["underline"] == "double" or not prefer_double)):
        return "INSERT"
    return None


def _mark_revision(props, ins="ins", dele="del") -> str:
    """'INSERTED' / 'DELETED' when a paragraph mark, table row or cell is itself a revision."""
    if props is None:
        return ""
    if props.find(W + dele) is not None or props.find(W + "moveFrom") is not None:
        return "DELETED"
    return "INSERTED" if (props.find(W + ins) is not None
                          or props.find(W + "moveTo") is not None) else ""


TALLY_LABELS = {"add": "Add", "insertions": "Add", "delete": "Delete", "deletions": "Delete",
                "move from": "Move From", "moved from": "Move From", "move to": "Move To",
                "moved to": "Move To", "total changes": "Total Changes"}


def _paragraphs(root: ET.Element) -> list:
    """Every paragraph in document order -> (paragraph, enclosing revision kind, label).

    The kind covers a text box sitting inside a tracked run. The label names the table cell
    or note, and carries a row or cell revision down into nested tables."""
    out, tables = [], [0]

    def visit(el, kind, label, mark, table):
        for child in el:
            tag = child.tag
            k, lab, mk, tb = kind, label, mark, table
            if tag in REVISION_TAGS:
                k = kind if kind in ("DELETE", "MOVE-FROM") else KIND_OF[tag]
            elif tag == W + "p":
                out.append((child, kind, label + mark))
            elif tag == W + "tbl":
                tables[0] += 1
                tb = {"n": tables[0], "row": 0, "col": 0}
            elif tag == W + "tr" and table:
                table["row"] += 1
                table["col"] = 0
                rev = _mark_revision(child.find(W + "trPr"))
                if rev and "DELETED" not in mark:  # a removal outside wins over an insert inside
                    mk = "{{ROW " + rev + "}} "
            elif tag == W + "tc" and table:
                table["col"] += 1
                lab = "[table {n} row {row} col {col}] ".format(**table)
                rev = _mark_revision(child.find(W + "tcPr"), "cellIns", "cellDel")
                if rev and "DELETED" not in mark:
                    mk = "{{CELL " + rev + "}} "
            elif tag in (W + "footnote", W + "endnote"):
                lab = "[{} {}] ".format(tag[len(W):], child.get(W + "id"))
            visit(child, k, lab, mk, tb)

    visit(root, None, "", "", None)
    return out


def parse_summary(paragraphs: list) -> tuple:
    """Locate a compare-tool summary block -> (start_index, fields)."""
    # A contract clause can say "summary report", so a marker counts only when a field of a
    # real compare block follows closely. Start at the marker nearest that field, then take in
    # marker HEADINGS directly above it; a clause that merely mentions one is left alone.
    lows = [t.strip().lower() for t in paragraphs]
    start = marker = None
    for i, low in enumerate(lows):
        if any(m in low for m in SUMMARY_MARKERS):
            marker = i
        if marker is not None and i - marker < 15 and SUMMARY_FIELD_RE.search(low):
            start = marker
            break
    if start is None:
        return None, {}
    above = start - 1
    while above >= 0 and (not lows[above] or lows[above].startswith(SUMMARY_MARKERS)):
        if lows[above]:
            start = above
        above -= 1

    tail = paragraphs[start:]
    fields = {}
    for i, text in enumerate(tail):
        t = text.strip()
        low = t.lower()
        # Tool name first: Litera emits name and "comparison done on" in ONE paragraph,
        # so an elif chain that tests the timestamp first never records the tool.
        if low.startswith(("litera", "workshare", "deltaview", "change-pro")):
            fields.setdefault("compare_tool", t)
        if "comparison done on" in low:
            fields.setdefault("compare_run_at", t)
        if low.startswith("original") and ":" in t:
            fields["compare_base"] = t.split(":", 1)[1].strip()
        elif low.startswith("modified") and ":" in t:
            fields["compare_modified"] = t.split(":", 1)[1].strip()
        elif re.match(r"document [12] id\b", low) and i + 1 < len(tail):  # Workshare
            fields["compare_base" if low[9] == "1" else "compare_modified"] = tail[i + 1].strip()
        for name, label in TALLY_LABELS.items():
            if low.rstrip(":").strip() == name and i + 1 < len(tail):
                nxt = tail[i + 1].strip()
                if nxt.isdigit():
                    fields.setdefault("tool_counts", {})[label] = int(nxt)
    return start, fields


def _comments(z: zipfile.ZipFile) -> list:
    if "word/comments.xml" not in z.namelist():
        return []
    root = _read(z, "word/comments.xml")
    out = []
    for c in root.iter(W + "comment"):
        txt = " / ".join(s for s in (
            "".join(_run_text(r) for r, _ in _walk_runs(p)).strip()
            for p in c.iter(W + "p")) if s)
        out.append({
            "author": c.get(W + "author") or "?",
            "date": c.get(W + "date") or "",
            "text": txt,
        })
    return out


def extract(path: Path) -> dict:
    with zipfile.ZipFile(path) as z:
        if "word/document.xml" not in z.namelist():
            raise KeyError("word/document.xml")
        part_roots = [(n, _read(z, n)) for n in _parts(z)]
        doc = part_roots[0][1]
        styles = _styles(z)
        comments = _comments(z)

    paras = list(doc.iter(W + "p"))
    if not paras and "".join(doc.itertext()).strip():
        raise KeyError("text present but no readable Word paragraphs")
    para_text = ["".join(_run_text(r) for r, _ in _walk_runs(p)) for p in paras]
    summary_start, summary = parse_summary(para_text)
    limit = summary_start if summary_start is not None else len(paras)

    # ---- encoding 1: OOXML tracked changes (all parts) ---------------------
    tracked = []
    authors = {}
    para_mark_revisions = row_revisions = 0
    part_paras = [(n, _paragraphs(root)) for n, root in part_roots]
    for (part_name, root), (_, numbered) in zip(part_roots, part_paras):
        row_revisions += sum(1 for tr in root.iter(W + "tr")
                             if _mark_revision(tr.find(W + "trPr")))
        row_revisions += sum(1 for tc in root.iter(W + "tc")
                             if _mark_revision(tc.find(W + "tcPr"), "cellIns", "cellDel"))
        for idx, (p, outer, _) in enumerate(numbered):
            pPr = p.find(W + "pPr")
            if pPr is not None:
                rPr = pPr.find(W + "rPr")
                if _mark_revision(rPr):
                    para_mark_revisions += 1
            for run, kind in _walk_runs(p, outer):
                if not kind:
                    continue
                txt = _run_text(run)
                if txt:
                    tracked.append({"part": part_name, "para": idx,
                                    "kind": kind, "text": txt})
        for el in root.iter():
            if el.tag in REVISION_TAGS:
                a = el.get(W + "author")
                if a:
                    authors[a] = authors.get(a, 0) + 1

    # ---- encoding 2: compare-tool character formatting ---------------------
    # Deletions are unambiguous (strikethrough). Insertions are the trap: ordinary
    # section HEADINGS and HYPERLINKS are underlined and often coloured, so
    # "underlined and coloured" alone reports a clean document as a redline.
    # Gate on a positive deletion signal instead — a compare output that contains
    # insertions essentially always contains at least one deletion — and prefer
    # double underline when the document uses it.
    plain = []  # (part, para, text, format) of every run that is not a tracked change
    for part_name, numbered in part_paras:
        for idx, (p, outer, _) in enumerate(numbered):
            if part_name == "word/document.xml" and idx >= limit:
                break
            for run, kind in _walk_runs(p, outer):
                txt = _run_text(run)
                if not kind and txt.strip():
                    plain.append((part_name, idx, txt, _run_format(run, styles, p)))
    strikes = [x for x in plain if x[3]["strike"]]
    doubles = [x for x in plain if _format_kind(x[3], True) == "INSERT"]
    compare_mode = bool(strikes) or len(doubles) >= 3
    prefer_double = bool(doubles)
    formatted = []
    if compare_mode:
        for part_name, idx, txt, f in plain:
            kind = _format_kind(f, prefer_double)
            if kind:
                formatted.append({"part": part_name, "para": idx, "kind": kind,
                                  "text": txt, "color": f["color"]})

    # ---- classify ----------------------------------------------------------
    encodings = []
    if tracked or para_mark_revisions or row_revisions:
        encodings.append("ooxml-tracked-changes")
    if formatted:
        encodings.append("compare-tool-formatting")
    if comments:
        encodings.append("comments")
    revisions = tracked + formatted
    if not encodings:
        encodings = ["clean"]

    name_expects = bool(EXPECT_REVISIONS_RE.search(path.name))
    is_clean = encodings == ["clean"]
    marker_seen = any(m in t.lower() for t in para_text for m in SUMMARY_MARKERS)
    embedded = sum(1 for _, root in part_roots for _ in root.iter(W + "altChunk"))
    # Embedded documents are not read, so a file holding one is never simply clean.
    ambiguous = is_clean and (name_expects or marker_seen or bool(embedded))

    def _count(kind):
        return sum(1 for r in revisions if r["kind"] == kind)

    return {
        "file": path.name,
        "encodings": encodings,
        "mixed": len([e for e in encodings if e != "clean"]) > 1,
        "ambiguous": ambiguous,
        "filename_expects_revisions": name_expects,
        "paragraph_count": len(paras),
        "content_paragraphs": limit,
        "revision_count": len(revisions),
        "insert_runs": _count("INSERT"),
        "delete_runs": _count("DELETE"),
        "move_runs": _count("MOVE-TO") + _count("MOVE-FROM"),
        "paragraph_mark_revisions": para_mark_revisions,
        "row_revisions": row_revisions,
        "prefer_double": prefer_double,
        "embedded_documents": embedded,
        "comment_count": len(comments),
        "authors": authors,
        "revision_colors": {
            "deletion": sorted({x[3]["color"] for x in strikes if x[3]["color"]}),
            "insertion": sorted({r["color"] for r in formatted
                                 if r["kind"] == "INSERT" and r.get("color")}),
        },
        "summary_block": summary,
        "comments": comments,
        "revisions": revisions,
        "paragraphs": para_text,
    }


def render(res: dict, quiet: bool = False) -> str:
    L = []
    add = L.append
    add("=" * 78)
    add("REVISION EXTRACTION — {}".format(res["file"]))
    add("=" * 78)
    add("Encoding(s)       : {}".format(", ".join(res["encodings"])))
    add("Paragraphs        : {} ({} before tool chrome)".format(
        res["paragraph_count"], res["content_paragraphs"]))
    add("Revision runs     : {} ({} insert / {} delete{})".format(
        res["revision_count"], res["insert_runs"], res["delete_runs"],
        " / {} move".format(res["move_runs"]) if res["move_runs"] else ""))
    if res["paragraph_mark_revisions"]:
        add("Para-mark revs    : {} (paragraph splits/merges — counted separately "
            "from text runs)".format(res["paragraph_mark_revisions"]))
    if res["row_revisions"]:
        add("Table-row revs    : {} (whole rows or cells inserted or deleted)".format(
            res["row_revisions"]))
    if res["comment_count"]:
        add("Comments          : {}".format(res["comment_count"]))
    if res["authors"]:
        add("Authors           : " + ", ".join(
            "{} ({})".format(k, v) for k, v in sorted(res["authors"].items())))
    if "compare-tool-formatting" in res["encodings"]:
        rc = res["revision_colors"]
        add("Revision palette  : deletion={} insertion={}".format(
            rc["deletion"] or "—", rc["insertion"] or "—"))

    if res["mixed"]:
        add("")
        add("!! MIXED ENCODING — this document carries more than one revision")
        add("!! mechanism at once ({}). Both are reported".format(
            ", ".join(e for e in res["encodings"] if e != "clean")))
        add("!! above; do not analyse one and assume it is the whole redline.")

    s = res.get("summary_block") or {}
    if s:
        add("")
        add("-- COMPARE-TOOL SUMMARY (read this before anything else) " + "-" * 20)
        for key, label in (("compare_tool", "tool    "), ("compare_run_at", "run     "),
                           ("compare_base", "BASE    "),
                           ("compare_modified", "MODIFIED")):
            if s.get(key):
                add("  {} : {}".format(label, s[key]))
        if s.get("tool_counts"):
            add("  tally    : " + ", ".join(
                "{}={}".format(k, v) for k, v in s["tool_counts"].items()))
        add("")
        add("  The BASE is the counterparty's own statement of what it compared")
        add("  against. Every provision NOT marked below was accepted from that")
        add("  base — not merely left uncommented. Confirm BASE is the draft ORA")
        add("  actually sent; if it is not, the counterparty reviewed stale paper.")
        if s.get("tool_counts"):
            add("  Cite the tool's tally externally, not the run counts above —")
            add("  they count differently (formatting runs vs. merged changes).")

    if res["ambiguous"]:
        add("")
        add("!! AMBIGUOUS — no revisions or comments found in ANY supported")
        add("!! encoding, but the filename or content indicates there should be.")
        add("!! Do NOT report this document as 'clean' or 'fully accepted'")
        add("!! without opening it by eye.")

    if not quiet and res["comments"]:
        add("")
        add("-- COMMENTS " + "-" * 65)
        for c in res["comments"]:
            add("   [{}] {}".format(c["author"], c["text"][:220]))

    if not quiet and res["revisions"]:
        add("")
        add("-- REVISIONS BY PARAGRAPH " + "-" * 51)
        by_para = {}
        for r in res["revisions"]:
            by_para.setdefault((r["part"], r["para"]), []).append(r)
        for key in sorted(by_para):
            part, pid = key
            add("")
            add("[{}para {}]".format(
                "" if part == "word/document.xml" else part + " ", pid))
            for r in by_para[key]:
                tag = {"INSERT": "+", "DELETE": "-"}.get(r["kind"], "~")
                add("   {} {!r}".format(tag, r["text"]))
            if part == "word/document.xml" and pid < len(res["paragraphs"]):
                ctx = res["paragraphs"][pid].strip()
                if ctx:
                    add("   ctx: {}{}".format(
                        ctx[:300], "…" if len(ctx) > 300 else ""))
    return "\n".join(L)


KNOWN_FLAGS = {"--json", "--quiet", "--text"}


def marked_text(path: Path, res: dict) -> str:
    """Whole document as text with each revision marked where it sits.

    For a reader that cannot open a .docx (the psa-redline-checker agent). Uses the same
    run, format and paragraph-number rules as extract(), so it matches the revision list.
    """
    compare = "compare-tool-formatting" in res["encodings"]
    out = ["FILE: {}".format(res["file"]),
           "ENCODING: {}".format(", ".join(res["encodings"])),
           "COUNTS: {} revision runs, {} paragraph-break revisions, {} table-row revisions, "
           "{} comments".format(res["revision_count"], res["paragraph_mark_revisions"],
                                res["row_revisions"], res["comment_count"])]
    if res["content_paragraphs"] < res["paragraph_count"]:
        out.append("COMPARE SUMMARY starts at [para {}]: compare-tool marks from there on are not "
                   "read. If contract text follows it, check that text in the original.".format(
                       res["content_paragraphs"]))
    if res["embedded_documents"]:
        out.append("[embedded document not converted] x{}: read it in the original.".format(
            res["embedded_documents"]))
    if res["ambiguous"]:
        out.append("AMBIGUOUS: reads clean but its name or content says it should not be. "
                   "Not reviewable until someone opens the file by eye.")
    out.append("MARKS: {{INSERT: }} {{DELETE: }} {{MOVE-FROM: }} {{MOVE-TO: }}; "
               "{{ROW }} {{CELL }} {{PARAGRAPH BREAK }} mark structure; STRUCK = inserted text that also "
               "carries a strikethrough, so confirm it. Square brackets are the contract's own or a placeholder. (auto-number) = Word generates the "
               "section number, so it is not in this text; cite by [para n].")
    with zipfile.ZipFile(path) as z:
        roots = [(n, _read(z, n)) for n in _parts(z)]
        styles = _styles(z)
    for name, root in roots:
        out.append("\n=== {} ===".format(name))
        for i, (p, outer, label) in enumerate(_paragraphs(root)):
            body = name != "word/document.xml" or i < res["content_paragraphs"]
            pieces = []  # [kind, text], adjacent runs of one kind merged
            for run, kind in _walk_runs(p, outer):
                txt = _run_text(run)
                if not txt:
                    continue
                f = _run_format(run, styles, p)
                if kind is None and compare and body and txt.strip():
                    kind = _format_kind(f, res["prefer_double"])
                elif kind in ("INSERT", "MOVE-TO") and f["strike"]:
                    kind += ", STRUCK"
                if pieces and pieces[-1][0] == kind:
                    pieces[-1][1] += txt
                else:
                    pieces.append([kind, txt])
            line = "".join("{{" + k + ": " + s + "}}" if k else s for k, s in pieces)
            pPr = p.find(W + "pPr")
            mark = _mark_revision(pPr.find(W + "rPr")) if pPr is not None else ""
            if mark:
                line += "{{PARAGRAPH BREAK " + mark + "}}"
            if not line.strip():
                continue
            auto = False
            if pPr is not None:
                ps = pPr.find(W + "pStyle")
                chain = _style_chain(styles, ps.get(W + "val") if ps is not None else None)
                nums = [pPr.find(W + "numPr")] + [s.find(W + "pPr/" + W + "numPr") for s in chain]
                num = next((n for n in nums if n is not None), None)
                nid = num.find(W + "numId") if num is not None else None
                auto = num is not None and (nid is None or nid.get(W + "val") != "0")
            out.append("[para {}] {}{}{}".format(
                i, label, "(auto-number) " if auto else "", line))
    if res["comments"]:
        out.append("\n=== comments ===")
        out += ["{}: {}".format(c["author"], c["text"]) for c in res["comments"]]
    return "\n".join(out) + "\n"


def _write_out(out_path: Path, text: str) -> None:
    """Write through a temporary file. Replaces only a file this script wrote before."""
    if out_path.exists():
        with open(out_path, "rb") as f:
            if f.read(6) != b"FILE: ":
                raise OSError("{} exists and was not made by this script".format(out_path))
    tmp = out_path.with_name(out_path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, out_path)


def main(argv: list) -> int:
    rest, out_path = list(argv[1:]), None
    if "--out" in rest:
        i = rest.index("--out")
        value = rest[i + 1] if i + 1 < len(rest) else ""
        if "--text" not in rest or not value.lower().endswith(".txt"):
            print("error: --out needs --text and a .txt file name", file=sys.stderr)
            return 3
        out_path = Path(value)
        del rest[i:i + 2]
    args = [a for a in rest if not a.startswith("--")]
    flags = {a for a in rest if a.startswith("--")}
    unknown = flags - KNOWN_FLAGS
    if unknown:
        print("error: unknown flag(s): {}".format(", ".join(sorted(unknown))),
              file=sys.stderr)
        return 3
    if not args:
        print(__doc__)
        return 3
    path = Path(args[0])
    try:
        if not path.exists():
            raise FileNotFoundError("no such file: {}".format(path))
        res = extract(path)
        text = marked_text(path, res) if "--text" in flags else ""
    except Exception as exc:  # any failure must exit 3: Python's own exit 1 means "clean" here
        print("error: could not read {} as a .docx: {}".format(path.name, exc),
              file=sys.stderr)
        if out_path is not None and out_path.exists():
            try:  # an earlier draft's text must not be left where the reader expects this one
                _write_out(out_path, "FILE: {}\nCONVERSION FAILED: not reviewable.\n".format(path.name))
            except OSError as exc2:
                print("error: {} still holds older text: {}".format(out_path, exc2), file=sys.stderr)
        return 3

    # Contracts carry characters a cp1252 console cannot encode; without this the report crashes.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if "--text" in flags:
        if out_path is not None:
            try:
                _write_out(out_path, text)
            except OSError as exc:
                print("error: could not write {}: {}".format(out_path, exc), file=sys.stderr)
                return 3
            print("wrote {} ({})".format(out_path, ", ".join(res["encodings"])))
        else:
            print(text)
    elif "--json" in flags:
        res.pop("paragraphs", None)
        print(json.dumps(res, indent=2))
    else:
        print(render(res, quiet="--quiet" in flags))

    if res["ambiguous"]:
        return 2
    return 1 if res["encodings"] == ["clean"] else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
