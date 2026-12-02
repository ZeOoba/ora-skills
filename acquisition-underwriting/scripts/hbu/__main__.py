"""HBU strategy engine CLI. Run from acquisition-underwriting/scripts/:

    python -m hbu check  --deal deal.json            # validate the deal and the demising layouts (exit 1 on any problem)
    python -m hbu run    --deal deal.json --out DIR  # price every strategy; write results, workbook, charts, layouts
    python -m hbu tieout --deal deal.json --out DIR  # workbook / bridge / charts vs a fresh engine run (exit 1 on FAIL)

`run` exits 2 when any walk is withheld for a missing RCT table (no walk is ever produced without the basis leg)
and 1 on a layout breach (nothing is priced). DIR must resolve outside any git work tree: deal outputs carry
private figures. The private RCT table is found as ora_walk finds it (ORA_RCT_TABLE or rct-table.local.json).
"""
from __future__ import annotations

import argparse
import json
import os
import sys

from . import charts, engine, layout, summary, tieout
from .config import HbuConfigError, load


def inside_git(path: str) -> bool:
    p = os.path.realpath(os.path.abspath(path))
    while True:
        if os.path.exists(os.path.join(p, ".git")):
            return True
        parent = os.path.dirname(p)
        if parent == p:
            return False
        p = parent


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m hbu", description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=("check", "run", "tieout"))
    ap.add_argument("--deal", required=True)
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    try:
        deal = load(a.deal)
    except HbuConfigError as e:
        print(e)
        return 1
    bad = layout.breaches(deal)
    for b in bad:
        print("LAYOUT BREACH", b)
    if a.cmd == "check":
        print("OK" if not bad else f"{len(bad)} layout breach(es)")
        return 1 if bad else 0
    if not a.out:
        print("--out DIR is required")
        return 1
    if inside_git(a.out):
        print(f"refused: {a.out} is inside a git work tree (deal outputs carry private figures)")
        return 1
    if a.cmd == "tieout":
        if bad:      # never quote a walk while a layout breach stands
            print("FAIL: layout breaches stand (the engine prices nothing until they are fixed)")
            return 1
        return tieout.main(deal, a.out)
    if bad:
        print("nothing priced: fix the layout breaches first")
        return 1
    res = engine.run(deal)
    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, "results.json"), "w", encoding="utf-8") as fh:
        json.dump(res, fh, indent=1)
    summary.write(res, os.path.join(a.out, "hbu_summary.xlsx"))
    charts.write(res, os.path.join(a.out, "charts"))
    layout.write(deal, os.path.join(a.out, "layouts"))
    for s in res["strategies"]:
        g = f"USD {s['governing']:,.0f}" if s["governing"] is not None else "-"
        print(f"{s['tag']:6} {s['status']:16} governing {g:>16}  {s['reason'] or ''}")
    print(f"recommended: {res['recommended']}  bridge: {' -> '.join(res['bridge'])}")
    if not res["complete"]:
        print("WARNING: walks withheld (RCT TABLE UNAVAILABLE)")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
