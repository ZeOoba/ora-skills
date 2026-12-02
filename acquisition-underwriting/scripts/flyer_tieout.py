#!/usr/bin/env python3
"""Intake Rule 16 (v4.65): marketing-document fact tie-out against the county record.

Every number and physical fact in every OM, flyer, brochure or listing is compared with the
county record (parcel_intake_pull.py output or a hand-filled record block), with CoStar as a
secondary source, and with the document's own other pages (internal consistency).

Rule 6 pooling: for building_sf, office_sf and land_ac every disclosed figure (record, every
secondary, every document page) is pooled and variance = |max - min| / min is banded with the
field's tolerance. building_sf: <=2% proceed, >2%-5% FLAG, >5% HARD-STOP, also when no record or
secondary figure exists and the documents only disagree with each other. office_sf (10%) and
land_ac (2%) FLAG only. The one ratified exception: a document page that contradicts the same
document's other pages, where ALL the contradicting pages together (every page whose value does not
match the county record, whatever the figures) are NO MORE distinct pages than those matching the
county record (one page against one, or a stray page), is a likely typo; those pages are left out
of the pool and their HARD-STOP is downgraded to FLAG. Pages are counted as distinct normalized
page numbers (the leading integer: "p.2" == 2 == 2.0, "Page 1 of 4" == 1); a fact without a usable
page number never counts on the county-matching side, and a contradicting fact without one voids
the exception, as does a page that carries both the county-matching and a contradicting figure. A
string page label must be a bare page number ("p.2", "Page 2", "2") or the exact "N of M" form
("Page 1 of 4" -> 1); any other label with several numbers ("2026 OM p.1") is an input error. More contradicting pages than matching ones = the disclosed figure, which
pools. The exception needs a county figure for the field. Every row raises the status, whatever its
check (RECORD, SECONDARY, SECONDARY-vs-RECORD, INTERNAL, POOLED, DATA-GAP).

Unknown field names, an empty record, an empty documents list and a document with no facts are input errors. A null value is
a DATA-GAP row (FLAG). A document field with no county or secondary figure is a DATA-GAP row (FLAG)
and is listed in the result's `uncompared`. Zoning needs the county record (the live zoning layer):
with no record zoning every document zoning claim is a DATA-GAP, even when a secondary has zoning.
Secondary zoning is never used: never compared, never a row (a null one is no DATA-GAP), never the cap; a null record zoning
caps the verdict only when a document states zoning. Any zoning row, DATA-GAP included, caps the verdict at
T2 WATCH (result field t2_cap). The "all marketing facts tie" line prints only when every field
was compared and nothing was flagged.

Usage:  python3 flyer_tieout.py deal_facts.json [--md out.md] [--json out.json]
Exit:   0 PASS · 1 FLAG (Conflict Register rows to log) · 2 HARD-STOP (Rule 6 SF >5%), and also 2
        on any input error (unknown field, non-finite number, empty record or documents, malformed
        file, an --md/--json path with a spreadsheet extension or equal to the input file) or a failed
        print / --md / --json write: fail closed, do not proceed. Files are UTF-8,
        stdout/stderr are UTF-8, and --md / --json are all-or-nothing (temporary files, existing
        destinations backed up and restored on failure).
Input schema: see fixtures/synthetic_flyer_facts.json. Stdlib only.
"""
import json, sys, re, argparse, math, os

# field -> (kind, flag tolerance, hard-stop tolerance). kind: pct | abs | exact | zoning | text
TOL = {
    "building_sf": ("pct", 0.02, 0.05),   # Rule 6
    "office_sf":   ("pct", 0.10, None),
    "land_ac":     ("pct", 0.02, None),
    "year_built":  ("abs", 2, None),
    "clear_ft":    ("abs", 0, None),
    "docks":       ("abs", 0, None),      # dock/door count moves -> QUESTIONS (Rule 14)
    "drive_ins":   ("abs", 0, None),
    "drive_in_size": ("text", None, None),
    "zoning":      ("zoning", None, None),
    "parcel":      ("text", None, None),
    "owner":       ("text", None, None),
    "power":       ("text", None, None),
    "parking":     ("abs", 0, None),
}
QUESTION_FIELDS = {"docks", "drive_ins", "zoning", "building_sf", "office_sf", "drive_in_size"}
POOL_FIELDS = ("building_sf", "office_sf", "land_ac")
ZONING_CAP = "caps the verdict at T2 WATCH until a zoning letter resolves it (Rule 13)"
RANK = {"PASS": 0, "FLAG": 1, "HARD-STOP": 2}
EXIT = {"PASS": 0, "FLAG": 1, "HARD-STOP": 2}


def norm_zone(z):
    """Zoning codes are the same district only if letters and digits are identical: any difference
    in letters or digits, ignoring spaces, hyphens and slashes (and underscores, periods, the Unicode
    dashes U+2010-U+2015 and the minus sign U+2212), and case, is a different district.
    M-1 == M1 == M 1 == M\u20131 == M.1; M != M1; M1 != M2; R-7.5 != R-75."""
    z = re.sub(r"(?<=\d)\s*\.\s*(?=\d)", "#", str(z))  # a decimal point between digits is significant (R-7.5 != R-75)
    return re.sub(r"[\s\-_/.\u2010-\u2015\u2212]", "", z).upper()


def pct_var(vals):
    """|max - min| / min over the values. A zero or negative minimum fails closed: infinite
    variance unless every value is zero."""
    lo, hi = min(float(v) for v in vals), max(float(v) for v in vals)
    if lo <= 0:
        return 0.0 if lo == hi == 0 else float("inf")
    return (hi - lo) / lo


def pct_band(field, v):
    """Band a variance. It is rounded to 9 decimals first so a binary-float artefact cannot push an exact
    2% or 5% over the edge (land 2.9 vs 2.958 is exactly 2%: OK)."""
    _, tol, hard = TOL[field]
    if v != float("inf"): v = round(v, 9)
    if hard is not None and v > hard:
        return "HARD-STOP"
    return "FLAG" if v > tol else "OK"


def fmt_pct(v):
    return "n/a (zero value)" if v == float("inf") else f"{v:.1%}"


def compare(field, val, ref):
    if field not in TOL:
        raise ValueError(f"unknown field '{field}'")
    kind, tol, hard = TOL[field]
    if val is None or ref is None:
        return None
    if kind == "pct":
        v = pct_var([val, ref])
        return pct_band(field, v), fmt_pct(v)
    if kind == "abs":
        d = abs(float(val) - float(ref))
        return ("FLAG" if d > tol else "OK"), f"{d:g}"
    if kind == "zoning":
        return ("OK", "same") if norm_zone(val) == norm_zone(ref) else ("FLAG", "different district")
    return ("OK", "same") if str(val).strip().lower() == str(ref).strip().lower() else ("FLAG", "differs")


PAGE_N_OF_M = re.compile(r"^\D*(\d+)\s*of\s*\d+\D*$", re.IGNORECASE)


def check_page_label(v, where):
    """A page is None, an int, an integral float or a string; anything else (a list, a dict, a bool, a
    non-integral or non-finite float) is an input error. A string page label must be a bare page number: one
    digit run ("p.2", "Page 2", "2"), or the exact "N of M" form ("Page 1 of 4" -> 1). Any other label with
    several digit runs ("2026 OM p.1") is an input error."""
    if v is None: return
    if isinstance(v, bool) or not isinstance(v, (int, float, str)) or \
            (isinstance(v, float) and not (math.isfinite(v) and v == int(v))):
        raise ValueError(f"page {v!r} ({where}): page must be a bare page number such as 2, 'p.2' or 'Page 2 of 4'")
    if isinstance(v, str) and len(re.findall(r"\d+", v)) > 1 and not PAGE_N_OF_M.match(v.strip()):
        raise ValueError(f"page {v!r} ({where}): page must be a bare page number such as 2, 'p.2' or 'Page 2 of 4'")


def page_key(f):
    """Normalized page number: the leading integer only. An int is itself, an integral float becomes an int
    (2.0 -> 2), and a string gives its first digit run ("p.2" -> 2, "Page 1 of 4" -> 1; validate() rejects
    any other multi-number label). None (no usable page) for a missing page, a bool, a non-integral float or
    a string with no digits ("cover")."""
    v = f.get("page")
    if v is None or isinstance(v, bool): return None
    if isinstance(v, int): return str(v)
    if isinstance(v, float): return str(int(v)) if math.isfinite(v) and v == int(v) else None
    m = re.search(r"\d+", str(v))
    return str(int(m.group())) if m else None


def validate(d):
    if not isinstance(d, dict) or "record" not in d or "documents" not in d:
        raise ValueError("facts file needs 'record' and 'documents'")
    rec = d["record"]
    if "fields" not in rec or "source" not in rec:
        raise ValueError("record needs 'source' and 'fields'")
    if not any(v is not None for v in rec["fields"].values()):
        raise ValueError("record is empty: pull the county record before the tie-out")
    if not d["documents"]:
        raise ValueError("no marketing documents to tie out")
    empty = [str(doc.get("source", "?")) for doc in d["documents"] if not doc.get("facts")]
    if empty:
        raise ValueError("document(s) with no facts: " + ", ".join(empty))
    bad = []
    for k in rec["fields"]:
        if k not in TOL: bad.append(f"{k} (record)")
    for s in d.get("secondary", []):
        for k in s["fields"]:
            if k not in TOL: bad.append(f"{k} ({s['source']})")
    for doc in d["documents"]:
        for f in doc["facts"]:
            if f.get("field") not in TOL: bad.append(f"{f.get('field')} ({doc['source']})")
            check_page_label(f.get("page"), doc.get("source", "?"))
    if bad:
        raise ValueError("unknown field name(s): " + ", ".join(bad) + "; known fields: " + ", ".join(sorted(TOL)))
    # numeric fields must be finite numbers (NaN / inf, as JSON literals or strings, would compare as a silent OK)
    vals = [(k, v, "record") for k, v in rec["fields"].items()]
    vals += [(k, v, s["source"]) for s in d.get("secondary", []) for k, v in s["fields"].items()]
    vals += [(f["field"], f.get("value"), doc["source"]) for doc in d["documents"] for f in doc["facts"]]
    for k, v, where in vals:
        if v is None or TOL[k][0] not in ("pct", "abs"): continue
        try:
            x = float(v)
        except (TypeError, ValueError):
            raise ValueError(f"{k} ({where}): {v!r} is not a number")
        if isinstance(v, bool) or not math.isfinite(x):
            raise ValueError(f"{k} ({where}): {v!r} is not a finite number")


def run(d):
    validate(d)
    rec, rec_src = d["record"]["fields"], d["record"]["source"]
    secs = d.get("secondary", [])
    rows = []
    gap = "[DATA-GAP] value is null; obtain it from the county record, permit, CAMA card or broker"

    # DATA-GAP rows: every null value
    for k, v in rec.items():
        if v is None:
            rows.append(dict(field=k, document=rec_src, stated=None, reference="n/a", variance="n/a", status="FLAG",
                             check="DATA-GAP", value_used="resolve: permit / CAMA card / site visit", basis=gap))
    for s in secs:
        for k, v in s["fields"].items():
            if v is None and k != "zoning":   # secondary zoning is never used, so a null one is no gap
                rows.append(dict(field=k, document=s["source"], stated=None, reference="n/a", variance="n/a", status="FLAG",
                                 check="DATA-GAP", value_used=rec.get(k) if rec.get(k) is not None else "resolve: permit / CAMA card / site visit", basis=gap))

    typo_pages = set()   # id(fact) of pages excluded under the ratified exception
    uncompared = []      # (document, field) pairs with no county or secondary figure
    for di, doc in enumerate(d["documents"]):
        n0 = len(rows)
        byf = {}
        for f in doc["facts"]:
            if f["value"] is None:
                rows.append(dict(field=f["field"], document=f"{doc['source']} p.{f.get('page','?')}", stated=None, reference="n/a",
                                 variance="n/a", status="FLAG", check="DATA-GAP",
                                 value_used=rec.get(f["field"]) if rec.get(f["field"]) is not None else "resolve with broker", basis=gap))
                continue
            byf.setdefault(f["field"], []).append(f)
        for field, facts in byf.items():
            # numeric fields compare as numbers ("50000" == 50000 == 50000.0); others as their JSON text
            vals = {float(f["value"]) if TOL[field][0] in ("pct", "abs") else json.dumps(f["value"]) for f in facts}
            ref = rec.get(field)
            desc = "; ".join(f"p.{f.get('page','?')}: {f['value']}" for f in facts)
            if ref is None and (field == "zoning" or not any(s["fields"].get(field) is not None for s in secs)):
                # nothing to compare against (zoning: only the county layer verifies it): never a silent PASS
                uncompared.append((doc["source"], field))
                rows.append(dict(field=field, document=doc["source"], stated=desc, reference="n/a", variance="n/a", status="FLAG",
                                 check="DATA-GAP", value_used="resolve: county record / permit / CAMA card / site visit",
                                 basis=("[DATA-GAP] no county zoning in the record; a secondary source does not verify zoning"
                                        if field == "zoning" else
                                        "[DATA-GAP] no county or secondary figure for this field; the document figure is unverified")))
            if len(vals) > 1:   # internal inconsistency inside one document
                rows.append(dict(field=field, document=doc["source"], stated=desc, reference=f"{ref} ({rec_src})" if ref is not None else "n/a",
                                 variance="internal", status="FLAG", check="INTERNAL",
                                 value_used=ref if ref is not None else "resolve with broker", basis="document contradicts itself; county record governs"))
                if ref is not None:
                    # ratified exception (Pursuit P-42: one page against one): the contradicting pages are likely
                    # typos only when ALL of them together sit on NO MORE distinct pages of this document than the
                    # county-matching value. Only facts with a page label count; a fact without one is never
                    # excluded and adds nothing to the county-matching side.
                    ok_facts = [f for f in facts if compare(field, f["value"], ref)[0] == "OK"]
                    bad_facts = [f for f in facts if compare(field, f["value"], ref)[0] != "OK"]
                    ok_keys = {page_key(f) for f in ok_facts} - {None}
                    bad_keys = {page_key(f) for f in bad_facts} - {None}
                    n_ok, n_bad = len(ok_keys), len(bad_keys)
                    # any contradicting fact without a usable page number voids the exception, and the
                    # contradiction must sit on OTHER pages: a page carrying both figures voids it too
                    if n_bad <= n_ok and all(page_key(f) is not None for f in bad_facts) and not (bad_keys & ok_keys):
                        typo_pages.update(id(f) for f in bad_facts)
            for f in facts:
                typo = id(f) in typo_pages
                for refname, refvals, gov in [(rec_src, rec, True)] + [(s["source"], s["fields"], False) for s in secs]:
                    if refvals.get(field) is None: continue
                    if field == "zoning" and not gov: continue   # zoning ties to the county layer only
                    st, var = compare(field, f["value"], refvals[field])
                    if st == "OK": continue
                    if st == "HARD-STOP" and typo:
                        st, var = "FLAG", var + " (likely typo: same document matches the county record elsewhere)"
                    rows.append(dict(field=field, document=f"{doc['source']} p.{f.get('page','?')}", stated=f["value"],
                                     reference=f"{refvals[field]} ({refname})", variance=var, status=st,
                                     check="RECORD" if gov else "SECONDARY",
                                     value_used=rec[field] if rec.get(field) is not None else "resolve: permit / CAMA card / site visit",
                                     basis=("likely typo; county record governs (Rule 4)" if typo else "county record governs (Rule 4)" if gov else "secondary source; county/permit governs, else resolve on site")
                                           + ("; Rule 6 HARD STOP: halt Basis/Yield, cap T2" if st == "HARD-STOP" else "")))
        for r in rows[n0:]: r["_doc"] = di   # rows of this document, by position (source names may repeat)

    # secondary vs record (CoStar vs county)
    for s in secs:
        for field, v in s["fields"].items():
            if rec.get(field) is not None and field != "zoning":   # secondary zoning is never compared
                c = compare(field, v, rec[field])
                if c and c[0] != "OK":
                    rows.append(dict(field=field, document=s["source"], stated=v, reference=f"{rec[field]} ({rec_src})", variance=c[1],
                                     status=c[0], check="SECONDARY-vs-RECORD", value_used=rec[field],
                                     basis="county record governs" + ("; Rule 6 HARD STOP: halt Basis/Yield, cap T2" if c[0] == "HARD-STOP" else "")))

    # Rule 6 pooled spread across record, secondaries and every document page (typo pages excluded)
    for field in POOL_FIELDS:
        pool = []
        if rec.get(field) is not None: pool.append((rec[field], rec_src))
        for s in secs:
            if s["fields"].get(field) is not None: pool.append((s["fields"][field], s["source"]))
        n_ref = len(pool)
        for doc in d["documents"]:
            for f in doc["facts"]:
                if f["field"] == field and f["value"] is not None and id(f) not in typo_pages:
                    pool.append((f["value"], f"{doc['source']} p.{f.get('page','?')}"))
        if len(pool) < 2: continue
        v = pct_var([x for x, _ in pool])
        st = pct_band(field, v)
        if st == "OK": continue
        lo = min(pool, key=lambda x: float(x[0])); hi = max(pool, key=lambda x: float(x[0]))
        basis = "Rule 6: abs(max - min) / min across the county record, secondary sources and every document"
        if n_ref == 0: basis += "; no county or secondary figure, the documents disagree with each other"
        if st == "HARD-STOP": basis += "; Rule 6 HARD STOP: halt Basis/Yield, cap T2"
        rows.append(dict(field=field, document="POOLED: all sources", stated=f"min {lo[0]} ({lo[1]}) / max {hi[0]} ({hi[1]})",
                         reference=f"{rec[field]} ({rec_src})" if rec.get(field) is not None else "n/a", variance=fmt_pct(v), status=st,
                         check="POOLED (Rule 6)", value_used=rec[field] if rec.get(field) is not None else "resolve: permit / CAMA card / site visit",
                         basis=basis))

    # a null record zoning caps the verdict only when a document states zoning
    doc_zoning = any(f["field"] == "zoning" for doc in d["documents"] for f in doc["facts"])
    for r in rows:
        r["_cap"] = r["field"] == "zoning" and r["status"] != "OK" and (doc_zoning or r["document"] != rec_src)
        if r["_cap"]:
            r["basis"] = r["basis"] + "; " + ZONING_CAP

    # dedupe
    seen, out = set(), []
    for r in rows:
        k = (r["field"], r["document"], str(r["stated"]), r["reference"], r["check"], r.get("_doc"))
        if k not in seen: seen.add(k); out.append(r)
    worst = "PASS"
    for r in out:
        s = {"OK": "PASS", "FLAG": "FLAG", "HARD-STOP": "HARD-STOP"}[r["status"]]
        if RANK[s] > RANK[worst]: worst = s
    questions, qk = [], set()
    for r in out:
        k = (r["field"], r["document"].split(" p.")[0])
        if r["status"] != "OK" and r["field"] in QUESTION_FIELDS and k not in qk:
            qk.add(k); questions.append(f"{r['field']}: {r['document']} states {r['stated']} vs {r['reference']} -> using {r['value_used']}")
    t2_cap = any(r.get("_cap") for r in out)
    for r in rows: r.pop("_cap", None); r.pop("_doc", None)
    return dict(status=worst, rows=out, questions=questions, t2_cap=t2_cap, uncompared=[f"{a}: {b}" for a, b in uncompared])


def md_cell(v):
    """A markdown table cell: pipes escaped and line breaks flattened so no value can break the table."""
    return str(v).replace("\\", "\\\\").replace("|", "\\|").replace("\r", " ").replace("\n", " ")


def md(res):
    L = [f"### Rule 16 marketing-fact tie-out: **{res['status']}**", "",
         "| Field | Document | Stated | Reference | Variance | Check | Status | Value used | Basis |", "|---|---|---|---|---|---|---|---|---|"]
    for r in res["rows"]:
        L.append("| " + " | ".join(md_cell(r[k]) for k in ("field", "document", "stated", "reference", "variance", "check", "status", "value_used", "basis")) + " |")
    if not res["rows"] and not res.get("uncompared") and res["status"] == "PASS":
        L.append("| — | all marketing facts tie to the record | | | | | PASS | | |")
    if res.get("t2_cap"):
        L += ["", "Zoning mismatch: " + ZONING_CAP + "."]
    if res["questions"]:
        L += ["", "QUESTIONS FOR GABRIEL (Rule 14/16):"] + [f"- {q}" for q in res["questions"]]
    return "\n".join(L)


SPREADSHEET_EXT = (".xls", ".xlsx", ".xlsm", ".xlsb", ".xlt", ".xltx", ".xltm", ".xla", ".xlam", ".xlw", ".ods", ".ots", ".fods", ".csv")


def guard_outputs(outputs, inputs):
    """Refuse, before anything is written, an --md/--json destination that names an alternate data stream
    (a ':' after the drive), has a spreadsheet extension as typed (trailing dots and spaces ignored, as Windows
    does) or once resolved (an 8.3 short name such as TEMPLA~1.XLT resolves to Template.xltx), or resolves to an
    input file."""
    ins = {os.path.normcase(os.path.realpath(p)) for p in inputs if p}
    for flag, dst in outputs:
        if not dst: continue
        if ":" in os.path.splitdrive(dst)[1]:
            raise ValueError(f"{flag} {dst}: refusing a path with ':' (alternate data stream)")
        real = os.path.realpath(dst)
        if any(os.path.splitext(p.rstrip(". "))[1].lower() in SPREADSHEET_EXT for p in (dst, real)):
            raise ValueError(f"{flag} {dst}: refusing to write a text report over a spreadsheet path")
        if os.path.normcase(os.path.realpath(dst)) in ins:
            raise ValueError(f"{flag} {dst}: refusing to overwrite an input file")


def write_all(outs):
    """All-or-nothing output. outs = [(dst, writer(tmp_path))]. Every output goes to a temporary sibling file;
    then each existing destination is moved to a backup and the new file moved in. On any failure the new
    files and temporaries are removed and every backup is restored; the exception propagates."""
    outs = [(dst, w) for dst, w in outs if dst]
    tag = f".partial-{os.getpid()}"
    tmps, backups, placed = [], [], []
    try:
        for dst, _ in outs:
            if os.path.isdir(dst): raise ValueError(f"output path {dst} is a directory")
            if os.path.exists(dst) and not os.access(dst, os.W_OK): raise ValueError(f"output path {dst} is not writable")
        for dst, writer in outs:
            tmp = dst + tag
            tmps.append(tmp); writer(tmp)
        for dst, _ in outs:
            if os.path.exists(dst):
                bak = dst + tag + ".bak"; os.replace(dst, bak); backups.append((bak, dst))
        for (dst, _), tmp in zip(outs, tmps):
            os.replace(tmp, dst); placed.append(dst)
    except BaseException:
        for dst in placed:
            if os.path.exists(dst): os.remove(dst)
        for bak, dst in backups:
            if os.path.exists(bak): os.replace(bak, dst)
        for tmp in tmps:
            if os.path.exists(tmp): os.remove(tmp)
        raise
    for bak, _ in backups:
        if os.path.exists(bak): os.remove(bak)


def _utf8_stdio():
    for st in (sys.stdout, sys.stderr):
        try: st.reconfigure(encoding="utf-8", errors="replace")
        except Exception: pass


def main(argv=None):
    _utf8_stdio()
    ap = argparse.ArgumentParser(); ap.add_argument("facts"); ap.add_argument("--md"); ap.add_argument("--json")
    a = ap.parse_args(argv)
    try:
        guard_outputs([("--md", a.md), ("--json", a.json)], [a.facts])
        with open(a.facts, encoding="utf-8") as fh:
            res = run(json.load(fh))
    except Exception as e:   # fail closed: an unreadable or invalid facts file halts like a HARD-STOP
        print(f"INPUT ERROR (exit 2, fail closed): {e}", file=sys.stderr)
        return 2
    try:
        text = md(res); print(text)
        def w_md(tmp):
            with open(tmp, "w", encoding="utf-8") as fh: fh.write(text)
        def w_json(tmp):
            with open(tmp, "w", encoding="utf-8") as fh: json.dump(res, fh, indent=1, ensure_ascii=False)
        write_all([(a.md, w_md), (a.json, w_json)])
    except Exception as e:   # an output that was not printed or written must not read as PASS/FLAG
        print(f"OUTPUT ERROR (exit 2, fail closed): {e}", file=sys.stderr)
        return 2
    return EXIT[res["status"]]


if __name__ == "__main__":
    sys.exit(main())
