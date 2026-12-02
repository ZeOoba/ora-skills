"""Charts as plain SVG (standard library only): walk by strategy, value bridge, bear / binding / bull.

`chart_data(res)` is the single source for every drawn number; each SVG embeds the SHA-256 of its block of that
data (`data-hash`), and the tie-out re-derives the data from the summary workbook and checks both. A strategy
without a governing walk is drawn hatched and labelled as a sensitivity (or not at all when it has no walk); it never
appears in the value bridge.
"""
from __future__ import annotations

import hashlib
import json
import os
from xml.sax.saxutils import escape

from .engine import GOVERNING, NO_WALK

W, ROW_H, LEFT, RIGHT = 760, 26, 230, 120


def chart_data(res: dict) -> dict:
    walk = []
    for s in res["strategies"]:
        walk.append({"tag": s["tag"], "label": s["label"], "status": s["status"],
                     "value": s["governing"] if s["status"] == GOVERNING else None,
                     "sensitivity": s["binding"] if s["status"] != GOVERNING and s["status"] != NO_WALK else None})
    by = {s["tag"]: s for s in res["strategies"]}
    bridge, prev = [], None
    for tag in res["bridge"]:
        v = by[tag]["governing"]
        bridge.append({"tag": tag, "kind": "start" if prev is None else "delta",
                       "value": v if prev is None else v - prev})
        prev = v
    if bridge:
        bridge.append({"tag": res["recommended"], "kind": "end", "value": prev})
    bbb = [{"tag": s["tag"], "bear": s["bear"], "binding": s["binding"], "bull": s["bull"],
            "governing": s["status"] == GOVERNING} for s in res["strategies"] if s["status"] != NO_WALK]
    return {"walk_by_strategy": walk, "value_bridge": bridge, "bear_binding_bull": bbb, "ask": res["ask"]}


def digest(block) -> str:
    return hashlib.sha256(json.dumps(block, sort_keys=True).encode()).hexdigest()


def _svg(title: str, h: int, body: list, block) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{h}" viewBox="0 0 {W} {h}" '
            f'data-hash="{digest(block)}" font-family="Arial" font-size="12">'
            '<defs><pattern id="hatch" width="6" height="6" patternUnits="userSpaceOnUse" '
            'patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="6" stroke="#7f7f7f" stroke-width="2"/>'
            '</pattern></defs>'
            f'<text x="10" y="20" font-weight="bold">{escape(title)}</text>' + "".join(body) + "</svg>")


def _scale(vals) -> float:
    top = max([v for v in vals if v is not None and v > 0] or [1.0])
    return (W - LEFT - RIGHT) / top


def walk_svg(data: dict) -> str:
    rows = data["walk_by_strategy"]
    k = _scale([r["value"] or r["sensitivity"] for r in rows] + [data["ask"]])
    body, y = [], 40
    for r in rows:
        v = r["value"] if r["value"] is not None else r["sensitivity"]
        body.append(f'<text x="10" y="{y + 16}">{escape(r["tag"] + " " + r["label"])}</text>')
        if v is not None:
            fill = "#1f4e79" if r["value"] is not None else "url(#hatch)"
            body.append(f'<rect x="{LEFT}" y="{y + 4}" width="{max(v, 0) * k:.1f}" height="16" fill="{fill}"/>')
            note = "" if r["value"] is not None else " (sensitivity only)"
            body.append(f'<text x="{LEFT + max(v, 0) * k + 6:.1f}" y="{y + 16}">USD {v:,.0f}{note}</text>')
        else:
            body.append(f'<text x="{LEFT}" y="{y + 16}">no walk</text>')
        y += ROW_H
    ax = LEFT + data["ask"] * k
    body.append(f'<line x1="{ax:.1f}" y1="34" x2="{ax:.1f}" y2="{y}" stroke="#c00000" stroke-dasharray="4"/>')
    body.append(f'<text x="{ax + 4:.1f}" y="{y + 14}" fill="#c00000">ask USD {data["ask"]:,.0f}</text>')
    return _svg("Walk by strategy (governing walk; hatched = sensitivity only)", y + 30, body,
                {"walk_by_strategy": rows, "ask": data["ask"]})


def bridge_svg(data: dict) -> str:
    steps = data["value_bridge"]
    if not steps:
        return _svg("Value bridge: no governing doctrine walk", 40, [], steps)
    k = _scale([s["value"] for s in steps if s["kind"] != "delta"])
    body, y, run = [], 40, 0.0
    for s in steps:
        if s["kind"] == "delta":
            x0, x1 = sorted((run, run + s["value"]))
            run += s["value"]
            fill = "#548235" if s["value"] >= 0 else "#c00000"
        else:
            x0, x1, fill = 0.0, s["value"], "#1f4e79"
            run = s["value"]
        label = {"start": "doctrine", "delta": "step", "end": "recommended"}[s["kind"]]
        body.append(f'<text x="10" y="{y + 16}">{escape(s["tag"] + " " + label)}</text>')
        body.append(f'<rect x="{LEFT + x0 * k:.1f}" y="{y + 4}" width="{max(x1 - x0, 0) * k:.1f}" height="16" '
                    f'fill="{fill}"/>')
        body.append(f'<text x="{LEFT + x1 * k + 6:.1f}" y="{y + 16}">USD {s["value"]:,.0f}</text>')
        y += ROW_H
    return _svg("Value bridge (governing walks only)", y + 20, body, steps)


def bbb_svg(data: dict) -> str:
    rows = data["bear_binding_bull"]
    k = _scale([max(r["bear"], r["binding"], r["bull"]) for r in rows])
    body, y = [], 40
    for r in rows:
        lo, hi = min(r["bear"], r["bull"]), max(r["bear"], r["bull"])
        body.append(f'<text x="10" y="{y + 16}">{escape(r["tag"])}{"" if r["governing"] else " (sensitivity)"}</text>')
        body.append(f'<rect x="{LEFT + lo * k:.1f}" y="{y + 6}" width="{(hi - lo) * k:.1f}" height="12" fill="#bdd7ee"/>')
        body.append(f'<line x1="{LEFT + r["binding"] * k:.1f}" y1="{y + 2}" x2="{LEFT + r["binding"] * k:.1f}" '
                    f'y2="{y + 22}" stroke="#1f4e79" stroke-width="3"/>')
        body.append(f'<text x="{LEFT + hi * k + 6:.1f}" y="{y + 16}">bear {r["bear"]:,.0f} / binding '
                    f'{r["binding"]:,.0f} / bull {r["bull"]:,.0f}</text>')
        y += ROW_H
    return _svg("Bear / binding / bull walks (report only)", y + 20, body, rows)


def write(res: dict, out_dir: str) -> dict:
    os.makedirs(out_dir, exist_ok=True)
    data = chart_data(res)
    with open(os.path.join(out_dir, "chart_data.json"), "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1, sort_keys=True)
    for name, fn in (("walk_by_strategy.svg", walk_svg), ("value_bridge.svg", bridge_svg),
                     ("bear_binding_bull.svg", bbb_svg)):
        with open(os.path.join(out_dir, name), "w", encoding="utf-8") as fh:
            fh.write(fn(data))
    return data
