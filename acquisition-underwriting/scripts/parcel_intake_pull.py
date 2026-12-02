#!/usr/bin/env python3
"""parcel_intake_pull.py - acquisition-underwriting Stage -1 Rule 13 (v4.63).

One call per parcel at intake: county parcel geometry + assessor fields, county aerial
clipped to the parcel with the boundary and a correct scale bar, municipal zoning by
area share, and the zoning-ordinance link. Endpoints live in the PRIVATE overlay
county_registry.local.json (one entry per county; add a county by adding an entry, never by
editing code); the public county_registry.json holds only the schema and an example.

Usage:
  parcel_intake_pull.py --county <ST-County> --parcel <PARCEL-ID> --building-sf <ground-floor footprint SF> --out DIR
  parcel_intake_pull.py --county <ST-County> --address "<street fragment>" --out DIR
Outputs in DIR (required; refused inside a git work tree, since they name the owner and parcel):
  parcel_intake.json, aerial_parcel.jpg, intake_block.md
Origin: Pursuit P-41 (Des Moines-area vacant plant, 2026-12-01). The county polygon and aerial
showed over 4 AC of excess land, and the city zoning layer showed a different district than
the stale note carried; both surfaced two weeks after the first underwrite.
Requires: requests, Pillow; shapely optional (zoning area shares; without it, districts only).
"""
import argparse, io, json, math, os, re, sys, datetime as dt

HERE = os.path.dirname(os.path.abspath(__file__))
R_EARTH = 6378137.0
SQFT_PER_M2 = 10.7639104
FT_PER_M = 3.28084


def get(url, params, timeout=60, tries=3):
    import requests
    for i in range(tries):
        try:
            r = requests.get(url, params=params, timeout=timeout)
            r.raise_for_status()
            break
        except requests.exceptions.ConnectionError:
            if i == tries - 1:
                raise
            import time; time.sleep(2 * (i + 1))
    if 'json' in params.get('f', ''):
        d = r.json()
        if 'error' in d:
            raise RuntimeError(f"{url}: {d['error']}")
        return d
    return r.content


def merc(lon, lat):
    return (math.radians(lon) * R_EARTH, math.log(math.tan(math.pi / 4 + math.radians(lat) / 2)) * R_EARTH)


def ring_area_m2(ring):
    """Planar area of a lon/lat ring on a local equirectangular projection (parcel scale, <0.1% error)."""
    lat0 = sum(p[1] for p in ring) / len(ring)
    k = math.cos(math.radians(lat0))
    pts = [(math.radians(x) * R_EARTH * k, math.radians(y) * R_EARTH) for x, y in ring]
    return abs(sum(pts[i][0] * pts[i + 1][1] - pts[i + 1][0] * pts[i][1] for i in range(len(pts) - 1))) / 2


def poly_area_m2(rings):
    # ArcGIS: outer rings clockwise, holes counter-clockwise
    tot = 0.0
    for ring in rings:
        s = sum(ring[i][0] * ring[i + 1][1] - ring[i + 1][0] * ring[i][1] for i in range(len(ring) - 1))
        tot += ring_area_m2(ring) * (1 if s < 0 else -1)
    return abs(tot)


def ring_is_outer(ring):
    """ArcGIS convention: outer rings clockwise (negative shoelace sum), holes counter-clockwise."""
    return sum(ring[i][0] * ring[i + 1][1] - ring[i + 1][0] * ring[i][1] for i in range(len(ring) - 1)) < 0


EXCESS_LAND_COVERAGE = 0.40   # industrial screening norm: land needed = footprint / 0.40 (yard, court, parking)


def site_metrics(building_sf, deeded_ac, gis_ac):
    """(coverage, excess AC at 40% coverage). Site = the smaller of deeded and GIS acres (the GIS polygon
    excludes right-of-way; a deeded figure above it is not usable land); either missing -> the other;
    both missing -> (None, None), never a guess."""
    known = [v for v in (deeded_ac, gis_ac) if v]
    if not known:
        return None, None
    site_sf = min(known) * 43560
    return (round(building_sf / site_sf, 4),
            round(max(0.0, site_sf - building_sf / EXCESS_LAND_COVERAGE) / 43560, 2))


def ground_ft_per_px(bbox_merc, lat0, width_px):
    """Web Mercator metres x cos(latitude) = ground metres; returned in feet per pixel."""
    return (bbox_merc[2] - bbox_merc[0]) * math.cos(math.radians(lat0)) * FT_PER_M / width_px


def scale_bar_ft(ft_per_px, width_px):
    return 200 if ft_per_px * width_px < 3000 else 500


def split_rings(rings):
    """(outers, holes) by ArcGIS orientation; if no ring reads as outer, treat every ring as an outer."""
    outers = [r for r in rings if ring_is_outer(r)]
    holes = [r for r in rings if not ring_is_outer(r)]
    return (outers, holes) if outers else (list(rings), [])


def point_in_ring(pt, ring):
    """Even-odd ray cast; ring is a closed list of [x, y]."""
    x, y = pt
    inside = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
    return inside


def on_ring_boundary(pt, ring, eps=1e-12):
    x, y = pt
    for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
        if min(x1, x2) - eps <= x <= max(x1, x2) + eps and min(y1, y2) - eps <= y <= max(y1, y2) + eps \
                and abs((x2 - x1) * (y - y1) - (y2 - y1) * (x - x1)) <= eps * max(1.0, abs(x2 - x1) + abs(y2 - y1)):
            return True
    return False


def hole_inside(hole, outer):
    """A hole belongs to an outer when every hole vertex off the outer's boundary is strictly inside it and
    at least one is (a hole may touch its outer at a vertex; an island merely touching a hole does not own it)."""
    off = [v for v in hole[:-1] if not on_ring_boundary(v, outer)]
    return bool(off) and all(point_in_ring(v, outer) for v in off)


def assign_holes(rings):
    """[(outer, [holes...])]: each hole goes to the smallest outer that contains it, so an island inside a
    hole (a zoning enclave) stays its own polygon instead of being subtracted away."""
    outers, holes = split_rings(rings)
    groups = [(o, []) for o in outers]
    for h in holes:
        # a hole may touch its outer at a vertex (valid ArcGIS geometry), so test every hole vertex
        owners = [g for g in groups if hole_inside(h, g[0])]
        if not owners:
            raise ValueError('hole ring not inside any outer ring; geometry cannot be trusted')
        min(owners, key=lambda g: ring_area_m2(g[0]))[1].append(h)
    return groups


def rings_to_geom(rings):
    """Shapely geometry from ArcGIS rings: holes stay holes, islands inside holes stay islands."""
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    return unary_union([Polygon(o, hs).buffer(0) for o, hs in assign_holes(rings)]).buffer(0)


def address_matches(situs, fragment):
    """Token-boundary match: '100 MAIN' matches '100 MAIN ST' but not '1100 MAIN ST'."""
    norm = lambda t: ' '.join(re.sub(r'[^A-Z0-9 ]', ' ', (t or '').upper()).split())
    return re.search(r'(^| )' + re.escape(norm(fragment)) + r'( |$)', norm(situs)) is not None


def to_float(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


PRIVATE_OVERLAY = os.path.join(os.path.expanduser('~'), '.ora-private', 'county-registry', 'county_registry.local.json')


def load_registry(public_path, local_path=None):
    """Public registry (schema + example) overlaid with the private county_registry.local.json."""
    reg = {k: v for k, v in json.load(open(public_path, encoding='utf-8-sig')).items() if not k.startswith('_')}
    env = os.environ.get('ORA_COUNTY_REGISTRY_LOCAL', '').strip() or None   # same reading as the packager
    if env and not os.path.isfile(env):
        sys.exit(f'$ORA_COUNTY_REGISTRY_LOCAL points to a missing file: {env}')
    # The private source outranks the copy packaged beside this script, so an endpoint fix there takes
    # effect without a repackage; the packaged copy serves surfaces with no ~/.ora-private (Cowork).
    cands = [local_path, env, PRIVATE_OVERLAY,
             os.path.join(os.path.dirname(os.path.abspath(public_path)), 'county_registry.local.json')]
    used = None
    for cand in cands:
        if cand and os.path.isfile(cand):
            reg.update({k: v for k, v in json.load(open(cand, encoding='utf-8-sig')).items() if not k.startswith('_')})
            used = cand
            break
    if local_path and used != local_path:
        sys.exit(f'--registry-local not found: {local_path}')
    return reg, used


def query_parcel(c, parcel=None, address=None):
    L = c['parcel_layer']
    if parcel:
        where = f"{L['id_field']}='{parcel.replace(chr(39), '')}'"
    else:
        where = f"UPPER({L['address_field']}) LIKE '%{address.upper().replace(chr(39), '')}%'"
    d = get(L['url'] + '/query', dict(where=where, outFields='*', returnGeometry='true', outSR=4326, f='json'))
    feats = d.get('features', [])
    if not feats:
        sys.exit(f'No parcel matched: {where}')
    if not parcel:
        feats = [f for f in feats if address_matches(f['attributes'].get(L['address_field']), address)]
        if not feats:
            sys.exit(f'No parcel situs matched "{address}" on a token boundary; re-run with --parcel')
        ids = {f['attributes'].get(L['id_field']) for f in feats}
        if len(ids) > 1:
            for f in feats:
                print(f['attributes'][L['id_field']], f['attributes'].get(L['address_field']))
            sys.exit('Several parcels matched; re-run with --parcel')
    return merge_features(feats, L)


def bbox(rings):
    xs = [p[0] for r in rings for p in r]
    ys = [p[1] for r in rings for p in r]
    return min(xs), min(ys), max(xs), max(ys)


def bboxes_overlap(a, b):
    """True when two boxes share interior area (touching edges do not count)."""
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def merge_features(feats, L):
    """One parcel id split across several polygon features: drop exact duplicates, keep every other ring,
    and flag parts whose extents overlap (their areas cannot simply be added). Deeded acres are kept only
    when every part reports the same figure, so a partial figure never drives coverage."""
    seen, uniq = set(), []
    for f in feats:
        key = json.dumps(f['geometry']['rings'])
        if key not in seen:
            seen.add(key)
            uniq.append(f)
    dropped = len(feats) - len(uniq)
    if len(uniq) == 1:
        return dict(uniq[0], parts=1, overlap=False,
                    deeded_note=(f'{dropped} duplicate polygon feature(s) dropped' if dropped else None))
    first = uniq[0]
    fld = L.get('deeded_acres_field', '')
    vals = {to_float(f['attributes'].get(fld)) for f in uniq}
    attrs = dict(first['attributes'])
    notes = [f'{dropped} duplicate feature(s) dropped'] if dropped else []
    if vals == {None}:
        attrs[fld] = None
        notes.append('no part reports deeded acres')
    elif len(vals) != 1:
        attrs[fld] = None
        notes.append(f'deeded acres differ across the {len(uniq)} polygon parts '
                     f'({sorted(v for v in vals if v is not None)}); GIS area used')
    boxes = [bbox(f['geometry']['rings']) for f in uniq]
    overlap = any(bboxes_overlap(boxes[i], boxes[j]) for i in range(len(boxes)) for j in range(i + 1, len(boxes)))
    if overlap:
        notes.append('polygon part extents overlap; GIS area is the shapely union or unknown, never the sum')
    note = '; '.join(notes) or None
    print(f'NOTE: parcel {attrs.get(L["id_field"])} returned {len(uniq)} polygon features; rings merged.'
          + (f' {note}.' if note else ''))
    return dict(attributes=attrs, geometry=dict(rings=[r for f in uniq for r in f['geometry']['rings']]),
                parts=len(uniq), overlap=overlap, part_rings=[f['geometry']['rings'] for f in uniq], deeded_note=note)


def parcel_gis_acres(f):
    """GIS acres for a (possibly merged) parcel. Overlapping parts need a true union (shapely); without it
    the figure is unknown (None), never the double-counted sum."""
    rings = f['geometry']['rings']
    if not f.get('overlap'):
        return poly_area_m2(rings) * SQFT_PER_M2 / 43560
    try:
        from shapely.ops import unary_union
    except ImportError:
        return None
    parts = [rings_to_geom(r) for r in f['part_rings']]
    deg_sum = sum(g.area for g in parts)
    planar_sum = sum(poly_area_m2(r) for r in f['part_rings'])
    return planar_sum * (unary_union(parts).area / deg_sum) * SQFT_PER_M2 / 43560 if deg_sum else None


def inside_git_worktree(path):
    p = os.path.realpath(os.path.abspath(path))
    while True:
        if os.path.exists(os.path.join(p, '.git')):
            return True
        parent = os.path.dirname(p)
        if parent == p:
            return False
        p = parent


def zoning_shares(z, rings):
    env = dict(xmin=min(p[0] for r in rings for p in r), ymin=min(p[1] for r in rings for p in r),
               xmax=max(p[0] for r in rings for p in r), ymax=max(p[1] for r in rings for p in r))
    geom = json.dumps(dict(rings=rings, spatialReference=dict(wkid=4326)))
    d = get(z['url'] + '/query', dict(geometry=geom, geometryType='esriGeometryPolygon', inSR=4326,
                                      spatialRel='esriSpatialRelIntersects', outFields='*', returnGeometry='true',
                                      outSR=4326, f='json'))
    out = []
    try:
        P = rings_to_geom(rings)
        for f in d.get('features', []):
            Z = rings_to_geom(f['geometry']['rings'])
            inter = P.intersection(Z)
            share = inter.area / P.area if P.area else 0
            if share > 0.001:
                out.append(dict(code=f['attributes'].get(z['code_field']), name=f['attributes'].get(z.get('name_field', '')),
                                share=round(share, 4), attrs={k: f['attributes'].get(k) for k in z.get('extra_fields', [])}))
    except ImportError:
        raise RuntimeError('shapely not installed: zoning area shares unavailable, and the layer query also returns '
                           'districts that only touch the parcel line')
    total = sum(x['share'] for x in out)
    if total > 1.001:
        raise ValueError(f'zoning shares sum to {total:.1%} (over 100%); layer geometry overlaps or a hole was lost')
    meta = get(z['url'], dict(f='json'))
    edit = (meta.get('editingInfo') or {}).get('lastEditDate')
    return sorted(out, key=lambda x: -(x['share'] or 0)), (dt.datetime.fromtimestamp(edit / 1000, dt.timezone.utc).date().isoformat() if edit else None)


def aerial(c, rings, path, label):
    from PIL import Image, ImageDraw, ImageFont
    A = c['aerial']
    xs, ys = zip(*[merc(*p) for r in rings for p in r])
    lat0 = sum(p[1] for r in rings for p in r) / sum(len(r) for r in rings)
    w, h = max(xs) - min(xs), max(ys) - min(ys)
    pad = 0.15 * max(w, h)
    bx = (min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad)
    W = 1600
    H = int(W * (bx[3] - bx[1]) / (bx[2] - bx[0]))
    img = get(A['url'] + '/exportImage', dict(bbox=','.join(map(str, bx)), bboxSR=3857, imageSR=3857,
                                              size=f'{W},{H}', format='jpg', f='image'))
    im = Image.open(io.BytesIO(img)).convert('RGB')
    d = ImageDraw.Draw(im)
    px = lambda x, y: ((x - bx[0]) / (bx[2] - bx[0]) * W, (bx[3] - y) / (bx[3] - bx[1]) * H)
    for r in rings:
        d.line([px(*merc(*p)) for p in r], fill=(255, 215, 0), width=4)
    # ground scale: Web Mercator metres x cos(lat) = ground metres
    ft_per_px = ground_ft_per_px(bx, lat0, W)
    bar_ft = scale_bar_ft(ft_per_px, W)
    bar_px = bar_ft / ft_per_px
    try:
        font = ImageFont.truetype('DejaVuSans.ttf', 26)
    except OSError:
        font = ImageFont.load_default()
    d.rectangle([20, H - 70, 40 + bar_px + 20, H - 20], fill=(255, 255, 255))
    d.line([(40, H - 40), (40 + bar_px, H - 40)], fill=(0, 0, 0), width=6)
    d.text((40, H - 68), f'{bar_ft} ft', fill=(0, 0, 0), font=font)
    d.rectangle([0, 0, W, 40], fill=(27, 42, 74))
    d.text((12, 6), f"{label} | {A['year']} {A['source']} | parcel outline gold | {ft_per_px:.3f} ft/px", fill=(255, 255, 255), font=font)
    im.save(path, quality=90)
    return round(ft_per_px, 4)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--county', required=True)
    ap.add_argument('--parcel')
    ap.add_argument('--address')
    ap.add_argument('--out', required=True, help='deal folder; refused inside a git work tree')
    ap.add_argument('--building-sf', type=float, help='GROUND-FLOOR footprint SF (not total GBA incl. upper floors or mezzanine), for coverage and excess land')
    ap.add_argument('--registry', default=os.path.join(HERE, 'county_registry.json'))
    ap.add_argument('--registry-local', help='private county overlay (default search: $ORA_COUNTY_REGISTRY_LOCAL, ~/.ora-private/county-registry/, then the copy packaged beside this script)')
    a = ap.parse_args(argv)
    if not (a.parcel or a.address):
        sys.exit('--parcel or --address required')
    reg, local_used = load_registry(a.registry, a.registry_local)
    if a.county not in reg:
        sys.exit(f"County {a.county} not in registry ({', '.join(reg) or 'none'}; private overlay: {local_used or 'not found'}). "
                 "Add an entry to the PRIVATE county_registry.local.json: see the public registry _schema.")
    c = reg[a.county]
    if inside_git_worktree(a.out):
        sys.exit(f'--out {a.out} is inside a git work tree; write intake outputs to the deal folder, never a repo')
    os.makedirs(a.out, exist_ok=True)
    f = query_parcel(c, a.parcel, a.address)
    at, rings = f['attributes'], f['geometry']['rings']
    L = c['parcel_layer']
    gis_ac = parcel_gis_acres(f)
    res = dict(pulled=dt.date.today().isoformat(), county=a.county, parcel=at.get(L['id_field']),
               address=at.get(L['address_field']), owner=at.get(L.get('owner_field', '')),
               property_class=at.get(L.get('class_field', '')),
               deeded_acres=to_float(at.get(L.get('deeded_acres_field', ''))), gis_acres=(round(gis_ac, 3) if gis_ac else None),
               polygon_parts=f.get('parts', 1), deeded_note=f.get('deeded_note'),
               values={k: at.get(v) for k, v in L.get('value_fields', {}).items()},
               tax_year=at.get(L.get('tax_year_field', '')), source=L['url'])
    if a.building_sf:
        cov, exc = site_metrics(a.building_sf, res['deeded_acres'], gis_ac)
        if cov is not None:
            res['coverage'], res['excess_land_ac_at_40pct'] = cov, exc
        else:
            res['coverage_note'] = 'site area unknown (no deeded acres and no usable GIS area): coverage and excess land not computed'
    zres = []
    for z in c.get('zoning', []):
        try:
            sh, edited = zoning_shares(z, rings)
            zres.append(dict(jurisdiction=z['jurisdiction'], layer=z['url'], layer_last_edit=edited, districts=sh,
                             ordinance=z.get('ordinance_url')))
        except Exception as e:
            zres.append(dict(jurisdiction=z['jurisdiction'], layer=z['url'], error=str(e)))
    res['zoning'] = zres
    try:
        res['aerial_ft_per_px'] = aerial(c, rings, os.path.join(a.out, 'aerial_parcel.jpg'), f"{res['address']} ({res['parcel']})")
        res['aerial'] = os.path.join(a.out, 'aerial_parcel.jpg')
    except Exception as e:
        res['aerial_error'] = str(e)
    json.dump(res, open(os.path.join(a.out, 'parcel_intake.json'), 'w'), indent=1, default=str)
    md = [f"### Parcel intake pull ({res['pulled']}, acquisition-underwriting Stage -1 Rule 13)",
          f"- Parcel {res['parcel']} | {res['address']} | owner of record **{res['owner']}** | class {res['property_class']} | tax year {res['tax_year']}",
          f"- Site: deeded {res['deeded_acres']} AC vs GIS polygon {res['gis_acres']} AC"
          + (f" | **{res['polygon_parts']} polygon parts merged**" + (f": {res['deeded_note']}" if res['deeded_note'] else '') if res['polygon_parts'] > 1 else '')
          + (f" | coverage {res['coverage']:.1%} | screening excess land at 40% coverage ~{res['excess_land_ac_at_40pct']} AC (confirm on the aerial)" if 'coverage' in res else '')
          + (f" | **{res['coverage_note']}**" if 'coverage_note' in res else ''),
          f"- Assessed values: {res['values']}"]
    for z in zres:
        if 'error' in z:
            md.append(f"- Zoning ({z['jurisdiction']}): LAYER ERROR {z['error']} -> resolve via ora-flood-zoning-dd")
        else:
            ds = '; '.join(f"{d['code']} {d['name'] or ''} {d['share']:.0%}" if d['share'] is not None else f"{d['code']}" for d in z['districts']) or 'outside layer'
            md.append(f"- Zoning ({z['jurisdiction']}, layer edited {z['layer_last_edit']}): {ds} | ordinance {z.get('ordinance')}")
    if zres and not any('error' not in z and z['districts'] for z in zres):
        md.append('- Zoning: NO registry layer places this parcel in a district -> Rule 8(i) fallback via ora-flood-zoning-dd')
    md.append(f"- Aerial: {res.get('aerial', res.get('aerial_error'))} ({res.get('aerial_ft_per_px')} ft/px)")
    md.append('- Read the aerial for: unbuilt land, yard/IOS area, truck court depth, rail, neighbours, staging. Read the ordinance use table for the district(s) above; list every by-right use that fits the building and site.')
    open(os.path.join(a.out, 'intake_block.md'), 'w').write('\n'.join(md) + '\n')
    print('\n'.join(md))


if __name__ == '__main__':
    main()
