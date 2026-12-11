#!/usr/bin/env python3
"""docx_page_check.py — page-layout gate for ORA Word deliverables (IC memos, diligence docs).

Renders the .docx to PDF with LibreOffice, then flags:
  BLANK      a page with no body text and no image
  ORPHAN     a page with <= --min-lines body lines and no image (a spilled line or two)
  SUMMARY    page 1 does not carry every --expect-p1 text, or page 2 does not open with --expect-p2-first
             (the memo kit starts "Deal at a glance" on a new page, so anything above it on page 2 is a
             spill of the page-1 summary, however many lines it is)
  OVERRUN    total pages > --max-pages (when given)
  MISSING    a required text (--require, repeatable; --v2-required adds the format v2 set: pre-mortem, edge scan,
             QUESTIONS FOR GABRIEL, Lease-Type Register, Glossary, Bottom line) appears nowhere in the memo
             (case-insensitive; a hyphen and a space match each other)
  --v3-required  format v3 (Gabriel 12/07/2026; references/ic-memo-format-v3.md): page 1 must carry DEAL AT A
             GLANCE, the 'What has to be true' table and the Recommendation (SUMMARY); sections 1, 1A, 1B, 2-12, 12A
             and Appendix A each need a Word heading, the section number first and its key words anywhere, in that
             order (MISSING / ORDER); no page but the first and the last may end short (SHORT: < 10 body lines, no
             image); no version history in the body (HISTORY: a line starting 'What moved from v'); pre-mortem,
             edge scan and Lease-Type Register appear as text.
Header/footer lines are ignored when counting body lines: a line is chrome when it sits in the first or last
two lines of a page and the same line (digits normalized, for page numbers) sits there on at least 60% of
pages (both pages of a two-page document), and never inside a page's body: body lines that merely repeat are never
chrome. The Lease-Type Register and the Glossary count only when a heading of the Word file names them (a paragraph in a
Heading style, any numbering or punctuation), not in a sentence, a table or a glossary entry.

Usage: python docx_page_check.py memo.docx [--min-lines 3] [--expect-p1 "RECOMMENDATION" --expect-p1 "DECISIONS NEEDED"]
       [--expect-p2-first "Deal at a glance"] [--max-pages 12] [--v2-required | --v3-required] [--require TEXT ...]
Exit 0 = PASS; 1 = FAIL (findings listed); 2 = could not read or render (LibreOffice or poppler missing, render failed).
"""
import argparse, collections, os, re, shutil, subprocess, sys, tempfile, zipfile
import xml.etree.ElementTree as ET

EDGE = 2   # lines at the top and bottom of a page that may be header / footer
# format v2 required content (acquisition-underwriting v4.67 memo format; lesson: Pursuit P-07 memo v13, 2026-12-03)
V2_REQUIRED = ['pre-mortem', 'edge scan', 'QUESTIONS FOR GABRIEL', 'Lease-Type Register', 'Glossary', 'Bottom line']
# required items that are sections: they count only in a heading of the Word file (a body paragraph in a Heading style,
# as ora_memo_kit.h1 writes), never in a sentence, a table cell or a glossary entry
HEADINGS = {'Lease-Type Register', 'Glossary'}
# format v3 (Gabriel 12/07/2026, the kit's long form): page-1 items, section headings in order, required words as text
V3_P1 = ['DEAL AT A GLANCE', 'What has to be true', 'Recommendation:']
V3_SECTIONS = ['1. Executive Summary', '1A. What Has to Be True', '1B. Key Findings', '2. Investment Thesis', '3. Property',
               '4. Market', '5. Tenancy', '6. Financial Analysis', '7. Debt', '8. Risk', '9. Value-Add', '10. Replacement Cost',
               '11. Exit', '12. Recommendation', '12A. Questions', 'Appendix A.']
V3_REQUIRED = ['pre-mortem', 'edge scan', 'Lease-Type Register']


def v3_section(heading, sec):
    """True when a Word heading is v3 section sec: it starts with the section number and holds its key words anywhere
    ("12A. Broker Questions and the Seller's Answer" is 12A. Questions); 'Appendix A.' is matched as a prefix."""
    h = _fold(heading)
    if sec.startswith('Appendix'): return h.startswith(_fold(sec))
    num, words = sec.split(' ', 1)
    return h.startswith(_fold(num) + ' ') and _fold(words) in h
V3_SHORT = 10   # body lines below which a page other than the first and the last ends short
W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'


def _fold(s):
    """case- and hyphen-insensitive form for the required-content match (Lease-Type Register == lease type register)."""
    return re.sub(r'[\s\-‐-―]+', ' ', s.lower())


def docx_headings(docx):
    """text of every body paragraph in a Heading style (or a style based on one), read from the .docx itself: rendered
    lines wrap, merge with the table below or repeat in prose, so they cannot tell a heading from other text."""
    with zipfile.ZipFile(docx) as z:
        body = ET.fromstring(z.read('word/document.xml')).find(W + 'body')
        styles = ET.fromstring(z.read('word/styles.xml')) if 'word/styles.xml' in z.namelist() else []
    name, base = {}, {}
    for s in styles:
        if s.tag != W + 'style': continue
        sid, n, b = s.get(W + 'styleId'), s.find(W + 'name'), s.find(W + 'basedOn')
        name[sid] = n.get(W + 'val', '') if n is not None else ''
        base[sid] = b.get(W + 'val') if b is not None else None

    def heading(sid):
        seen = set()
        while sid in name and sid not in seen:
            if re.fullmatch(r'heading [1-9]', name[sid].lower()): return True
            seen.add(sid); sid = base[sid]
        return False
    out = []
    for p in body.findall(W + 'p'):
        st = p.find(f'{W}pPr/{W}pStyle')
        if st is not None and heading(st.get(W + 'val')):
            out.append(''.join(e.text or '' if e.tag == W + 't' else ('-' if e.tag == W + 'noBreakHyphen' else ' ')
                               for e in p.iter() if e.tag in (W + 't', W + 'tab', W + 'br', W + 'noBreakHyphen')).strip())
    return out


def render(docx, outdir):
    exe = shutil.which('soffice') or shutil.which('libreoffice')
    if not exe:
        print('docx_page_check: LibreOffice (soffice) not found'); sys.exit(2)
    subprocess.run([exe, '--headless', '--convert-to', 'pdf', '--outdir', outdir, docx], capture_output=True, timeout=240)
    pdf = os.path.join(outdir, os.path.splitext(os.path.basename(docx))[0] + '.pdf')
    if not os.path.exists(pdf):
        print('render failed'); sys.exit(2)
    return pdf


def _need(tool):
    if not shutil.which(tool):
        print(f'docx_page_check: {tool} (poppler-utils) not found'); sys.exit(2)


def _run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace').stdout


def pages_text(pdf):
    _need('pdfinfo'); _need('pdftotext')
    m = re.search(r'Pages:\s+(\d+)', _run(['pdfinfo', pdf]))
    if not m:
        print('docx_page_check: pdfinfo could not read the page count'); sys.exit(2)
    out = []
    for p in range(1, int(m.group(1)) + 1):
        t = _run(['pdftotext', '-enc', 'UTF-8', '-layout', '-f', str(p), '-l', str(p), pdf, '-'])
        out.append([ln.strip() for ln in t.splitlines() if ln.strip()])
    return out


def images_per_page(pdf):
    _need('pdfimages')
    c = collections.Counter()
    for ln in _run(['pdfimages', '-list', pdf]).splitlines()[2:]:
        parts = ln.split()
        if parts and parts[0].isdigit(): c[int(parts[0])] += 1
    return c


def _norm(s):
    return re.sub(r'\d+', '#', s)


def chrome_lines(pages):
    """normalized lines that sit in a page's top/bottom EDGE lines on >= 60% of pages (all pages when <= 2) and never
    in a page's interior: a line pattern that also runs through the body (Year 1 ... Year 8) is body, not chrome."""
    if len(pages) < 2:
        return set()
    freq, interior = collections.Counter(), set()
    for pg in pages:
        freq.update({_norm(l) for l in pg[:EDGE] + pg[-EDGE:]})
        interior.update(_norm(l) for l in pg[EDGE:len(pg) - EDGE])
    need = len(pages) if len(pages) <= 2 else 0.6 * len(pages)
    return {k for k, v in freq.items() if v >= need and k not in interior}


def body_of(pg, chrome):
    n = len(pg)
    return [l for i, l in enumerate(pg) if not ((i < EDGE or i >= n - EDGE) and _norm(l) in chrome)]


def findings(pages, imgs, expect_p1=(), min_lines=3, max_pages=None, expect_p2_first=None, require=(), headings=(), v3=False):
    """pure check over per-page text lines, a {page: image count} map and the Word headings (testable without LibreOffice).
    v3=True adds the format v3 checks (V3_P1, V3_SECTIONS, SHORT, HISTORY, V3_REQUIRED)."""
    imgs = imgs or {}
    if not pages:
        return ['BLANK    document renders to 0 pages']
    chrome = chrome_lines(pages)
    out = []
    for i, pg in enumerate(pages, 1):
        body = body_of(pg, chrome)
        if not body and not imgs.get(i): out.append(f'BLANK    page {i}')
        elif len(body) <= min_lines and not imgs.get(i): out.append(f'ORPHAN   page {i}: {len(body)} body line(s): {" | ".join(body)[:120]}')
        elif v3 and 1 < i < len(pages) and len(body) < V3_SHORT and not imgs.get(i):
            out.append(f'SHORT    page {i}: ends after {len(body)} body line(s) (only the last page may end short)')
    for want in list(expect_p1) + (V3_P1 if v3 else []):
        if not any(want.lower() in l.lower() for l in pages[0]):
            out.append(f'SUMMARY  page 1 does not contain "{want}" (summary spilled or missing)')
    if expect_p2_first:
        b2 = body_of(pages[1], chrome) if len(pages) > 1 else []
        if not b2 or expect_p2_first.lower() not in b2[0].lower():
            first = b2[0][:60] if b2 else '(no page 2)'
            out.append(f'SUMMARY  page 2 does not open with "{expect_p2_first}" (it opens with "{first}": the summary spilled)')
    if max_pages and len(pages) > max_pages: out.append(f'OVERRUN  {len(pages)} pages > {max_pages}')
    alltext = _fold('\n'.join(l for pg in pages for l in pg))
    if v3:
        pos = -1
        for sec in V3_SECTIONS:
            hit = next((k for k, h in enumerate(headings) if v3_section(h, sec)), None)
            if hit is None: out.append(f'MISSING  no heading starts with v3 section "{sec}" (Heading style)')
            elif hit < pos: out.append(f'ORDER    v3 section "{sec}" comes before the section above it')
            else: pos = hit
        hist = next((l for pg in pages for l in body_of(pg, chrome) if re.match(r'What moved from v\d', l, re.I)), None)
        if hist: out.append(f'HISTORY  version history in the body: "{hist[:60]}" (it belongs in Appendix B)')
        for want in V3_REQUIRED:
            if _fold(want) not in alltext: out.append(f'MISSING  required content "{want}" not found')
    for want in require:
        if want in HEADINGS:
            if not any(_fold(want) in _fold(h) for h in headings):
                out.append(f'MISSING  no heading names the "{want}" (give it its own heading, Heading style)')
        elif _fold(want) not in alltext: out.append(f'MISSING  required content "{want}" not found')
    return out


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('docx'); ap.add_argument('--min-lines', type=int, default=3)
    ap.add_argument('--expect-p1', action='append', default=[], help='text that must appear on page 1 (repeatable)')
    ap.add_argument('--expect-p2-first', default=None, help='text of the first body line on page 2 (the memo kit: "Deal at a glance")')
    ap.add_argument('--max-pages', type=int, default=None)
    ap.add_argument('--require', action='append', default=[], help='text that must appear somewhere in the memo (repeatable)')
    fmt = ap.add_mutually_exclusive_group()
    fmt.add_argument('--v2-required', action='store_true', help='require the format v2 content set (V2_REQUIRED)')
    fmt.add_argument('--v3-required', action='store_true', help='require the format v3 structure (Gabriel 12/07/2026)')
    a = ap.parse_args()
    if hasattr(sys.stdout, 'reconfigure'): sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    try:
        headings = docx_headings(a.docx)
    except (OSError, zipfile.BadZipFile, KeyError, ET.ParseError) as e:
        print(f'docx_page_check: cannot read {a.docx}: {e}'); sys.exit(2)
    tmp = tempfile.mkdtemp()
    try:
        pdf = render(a.docx, tmp); pages = pages_text(pdf); imgs = images_per_page(pdf)
        found = findings(pages, imgs, a.expect_p1, a.min_lines, a.max_pages, a.expect_p2_first,
                         list(a.require) + (V2_REQUIRED if a.v2_required else []), headings, v3=a.v3_required)
        print(f'# Page check: {"PASS" if not found else "FAIL"} — {os.path.basename(a.docx)} — {len(pages)} pages')
        for f in found: print('- ' + f)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    sys.exit(1 if found else 0)


if __name__ == '__main__':
    main()
