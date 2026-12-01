#!/usr/bin/env python3
"""Apply a change list to a counterparty .docx as tracked changes.
Usage: termsheet_redline.py IN.docx CHANGES.json OUT.docx [--author NAME] [--date ISO]
       [--merge-runs PATH | --no-merge-runs]
CHANGES.json: [{"old": "$11.00", "new": "$12.75", "context": "Option B: $11.00"}, ...]
  old      text to strike ("" = pure insertion)
  new      text to insert ("" = pure deletion)
  context  unique text in the same <w:t> run that contains `old` (defaults to old);
           for an insertion, the inserted text goes right after `context`.
Each change must match exactly one run; the script stops otherwise.
Run the docx skill's merge_runs.py logic first (done here automatically if available).
"""
import sys, re, json, html, zipfile, shutil, tempfile, os, argparse, subprocess, glob
ap = argparse.ArgumentParser()
ap.add_argument('src'); ap.add_argument('changes'); ap.add_argument('out')
ap.add_argument('--author', default='Oxford Realty Advisors')
ap.add_argument('--date', default=None)
ap.add_argument('--merge-runs', default=None, help='path to docx skill scripts/merge_runs.py (auto-located if omitted)')
ap.add_argument('--no-merge-runs', action='store_true', help='skip run merging (single-run source documents)')
a = ap.parse_args()
import datetime
DATE = a.date or datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
tmp = tempfile.mkdtemp()
zipfile.ZipFile(a.src).extractall(tmp)
mr = None if a.no_merge_runs else a.merge_runs or next(iter(glob.glob(os.path.expanduser('~/.claude/skills/**/docx/scripts/merge_runs.py'), recursive=True)), None)
if mr and not os.path.isfile(mr): sys.exit(f'ERROR: merge_runs.py not found at {mr}')
if mr: subprocess.run([sys.executable, mr, tmp], check=True, capture_output=True)
elif not a.no_merge_runs: print('WARN: merge_runs.py not found; split runs may not match', file=sys.stderr)
p = os.path.join(tmp, 'word', 'document.xml'); x = open(p, encoding='utf-8').read()
nid = [max([int(n) for n in re.findall(r'w:id="(\d+)"', x)] + [0]) + 1000]
def nxt(): nid[0] += 1; return nid[0]
E = lambda s: html.escape(s, quote=False)
T = lambda s: '<w:t xml:space="preserve">%s</w:t>' % E(s)
TRE = re.compile(r'<w:t(?: [^>]*)?>([^<]*)</w:t>')
for ch in json.load(open(a.changes, encoding='utf-8')):
    old, new = ch.get('old', ''), ch.get('new', '')
    ctx = ch.get('context') or old
    hits = [m for m in TRE.finditer(x) if E(ctx) in m.group(1)]
    if len(hits) != 1: sys.exit(f'ERROR: context {ctx!r} matched {len(hits)} runs (need exactly 1)')
    m = hits[0]; full = html.unescape(m.group(1))
    rs = max(x.rfind('<w:r>', 0, m.start()), x.rfind('<w:r ', 0, m.start()))
    rp = re.search(r'<w:rPr>.*?</w:rPr>', x[rs:m.start()], re.S); rpr = rp.group(0) if rp else ''
    c0 = full.index(ctx)
    if old:
        k = full.index(old, c0)
    else:
        k = c0 + len(ctx)
    pre, suf = full[:k], full[k + len(old):]
    rep = (T(pre) if pre else '') + '</w:r>'
    if old: rep += f'<w:del w:id="{nxt()}" w:author="{a.author}" w:date="{DATE}"><w:r>{rpr}<w:delText xml:space="preserve">{E(old)}</w:delText></w:r></w:del>'
    if new: rep += f'<w:ins w:id="{nxt()}" w:author="{a.author}" w:date="{DATE}"><w:r>{rpr}{T(new)}</w:r></w:ins>'
    rep += '<w:r>' + rpr + (T(suf) if suf else '')
    x = x[:m.start()] + rep + x[m.end():]
    print(f'OK: {old!r} -> {new!r}')
open(p, 'w', encoding='utf-8').write(x)
if os.path.exists(a.out): os.remove(a.out)
with zipfile.ZipFile(a.out, 'w', zipfile.ZIP_DEFLATED) as z:
    for root, _, files in os.walk(tmp):
        for f in files:
            fp = os.path.join(root, f); z.write(fp, os.path.relpath(fp, tmp))
shutil.rmtree(tmp); print('WROTE', a.out)
