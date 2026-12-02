"""Offline tests for parcel_intake_pull.py (Stage -1 Rule 13, v4.63): geometry and registry only, no network."""
import json
import math
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import parcel_intake_pull as PIP  # noqa: E402


def square(lon0, lat0, side_m):
    """Clockwise lon/lat square of side_m metres (ArcGIS outer-ring orientation)."""
    dlat = math.degrees(side_m / PIP.R_EARTH)
    dlon = math.degrees(side_m / (PIP.R_EARTH * math.cos(math.radians(lat0))))
    return [[lon0, lat0], [lon0, lat0 + dlat], [lon0 + dlon, lat0 + dlat], [lon0 + dlon, lat0], [lon0, lat0]]


class Geometry(unittest.TestCase):
    def test_square_area(self):
        ring = square(10.0, 45.0, 100.0)
        self.assertAlmostEqual(PIP.poly_area_m2([ring]), 10000.0, delta=10.0)

    def test_hole_subtracted(self):
        outer = square(10.0, 45.0, 100.0)
        hole = list(reversed(square(10.0001, 45.0001, 20.0)))  # counter-clockwise = hole
        self.assertAlmostEqual(PIP.poly_area_m2([outer, hole]), 10000.0 - 400.0, delta=10.0)

    def test_one_acre(self):
        side = math.sqrt(43560 / PIP.SQFT_PER_M2)
        ac = PIP.poly_area_m2([square(10.0, 45.0, side)]) * PIP.SQFT_PER_M2 / 43560
        self.assertAlmostEqual(ac, 1.0, places=3)

    def test_merc_origin(self):
        x, y = PIP.merc(0.0, 0.0)
        self.assertAlmostEqual(x, 0.0, places=6)
        self.assertAlmostEqual(y, 0.0, places=6)


class ZoningHoles(unittest.TestCase):
    """Refute M2: hole rings must stay holes when computing zoning area shares (shapely-free checks)."""

    def test_split_keeps_hole_separate(self):
        outer = square(10.0, 45.0, 100.0)
        hole = list(reversed(square(10.0001, 45.0001, 20.0)))
        outers, holes = PIP.split_rings([outer, hole])
        self.assertEqual((outers, holes), ([outer], [hole]))
        net = sum(PIP.ring_area_m2(r) for r in outers) - sum(PIP.ring_area_m2(r) for r in holes)
        self.assertAlmostEqual(net, PIP.poly_area_m2([outer, hole]), delta=1.0)

    def test_split_fallback_when_no_outer(self):
        ccw = list(reversed(square(10.0, 45.0, 10.0)))
        self.assertEqual(PIP.split_rings([ccw]), ([ccw], []))

    def test_orientation(self):
        self.assertTrue(PIP.ring_is_outer(square(10.0, 45.0, 10.0)))
        self.assertFalse(PIP.ring_is_outer(list(reversed(square(10.0, 45.0, 10.0)))))


class AddressAndFields(unittest.TestCase):
    def test_token_boundary(self):
        self.assertTrue(PIP.address_matches('100 MAIN ST', '100 main'))
        self.assertFalse(PIP.address_matches('1100 MAIN ST', '100 MAIN'))
        self.assertTrue(PIP.address_matches('100 N. MAIN ST', '100 N MAIN'))
        self.assertFalse(PIP.address_matches(None, '100 MAIN'))

    def test_to_float(self):
        self.assertEqual(PIP.to_float('12.29'), 12.29)
        self.assertIsNone(PIP.to_float(None))
        self.assertIsNone(PIP.to_float('n/a'))


LAYER = dict(url='https://example.invalid/parcels/0', id_field='PID', address_field='SITUS', deeded_acres_field='ACRES')
COUNTY = dict(parcel_layer=LAYER)


def feat(pid, situs, acres, ring):
    return dict(attributes=dict(PID=pid, SITUS=situs, ACRES=acres), geometry=dict(rings=[ring]))


class Patched(unittest.TestCase):
    """Wiring tests with the network call mocked (refute T1): query_parcel and zoning_shares as called."""

    def setUp(self):
        self._get = PIP.get
        self.addCleanup(setattr, PIP, 'get', self._get)

    def serve(self, features, meta=None):
        PIP.get = lambda url, params, **k: meta if params.get('f') == 'json' and 'where' not in params and 'geometry' not in params else dict(features=features)

    def test_address_rejects_prefix_collision(self):
        self.serve([feat('A', '1100 MAIN ST', 1.0, square(10.0, 45.0, 50.0))])
        with self.assertRaises(SystemExit):
            PIP.query_parcel(COUNTY, address='100 MAIN')

    def test_address_token_match_picks_right_parcel(self):
        self.serve([feat('A', '1100 MAIN ST', 1.0, square(10.0, 45.0, 50.0)),
                    feat('B', '100 MAIN ST', 2.0, square(10.0, 45.0, 60.0))])
        self.assertEqual(PIP.query_parcel(COUNTY, address='100 MAIN')['attributes']['PID'], 'B')

    def test_split_parcel_same_acres_merged(self):
        r1, r2 = square(10.0, 45.0, 50.0), square(10.001, 45.0, 50.0)
        self.serve([feat('X', 's', 5.0, r1), feat('X', 's', 5.0, r2)])
        f = PIP.query_parcel(COUNTY, parcel='X')
        self.assertEqual(f['parts'], 2)
        self.assertEqual(f['geometry']['rings'], [r1, r2])
        self.assertEqual(f['attributes']['ACRES'], 5.0)
        self.assertIsNone(f['deeded_note'])

    def test_split_parcel_conflicting_acres_nulled(self):
        self.serve([feat('X', 's', 1.0, square(10.0, 45.0, 50.0)), feat('X', 's', 5.0, square(10.001, 45.0, 50.0))])
        f = PIP.query_parcel(COUNTY, parcel='X')
        self.assertIsNone(f['attributes']['ACRES'])
        self.assertIn('differ', f['deeded_note'])

    def test_zoning_shares_uses_hole_aware_builder(self):
        calls = []

        class G:
            def __init__(self, a): self.area = a
            def intersection(self, other): return G(min(self.area, other.area))

        real = PIP.rings_to_geom
        self.addCleanup(setattr, PIP, 'rings_to_geom', real)
        PIP.rings_to_geom = lambda rings: (calls.append(rings), G(100.0 if len(calls) == 1 else 40.0))[1]
        outer, hole = square(10.0, 45.0, 50.0), list(reversed(square(10.0001, 45.0001, 5.0)))
        zf = dict(attributes=dict(Z='M-X', N='n'), geometry=dict(rings=[square(9.99, 44.99, 5000.0)]))
        self.serve([zf], meta=dict(editingInfo=None))
        shares, _ = PIP.zoning_shares(dict(url='https://example.invalid/z/0', code_field='Z', name_field='N'), [outer, hole])
        self.assertEqual(calls[0], [outer, hole])
        self.assertEqual(shares[0]['share'], 0.4)


class OutGuard(unittest.TestCase):
    def test_repo_path_refused(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, '.git'))
            self.assertTrue(PIP.inside_git_worktree(os.path.join(d, 'deal', 'out')))

    def test_temp_path_allowed(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            self.assertFalse(PIP.inside_git_worktree(d))


class Enclaves(unittest.TestCase):
    """Refute r3 #5: an island inside a hole must survive, and rings_to_geom must use assign_holes."""

    def rings(self):
        a = square(10.0, 45.0, 100.0)                                   # outer (clockwise)
        h = list(reversed(square(10.0002, 45.0002, 60.0)))              # hole in A
        i = square(10.0004, 45.0004, 10.0)                              # island inside the hole
        return a, h, i

    def test_assign_holes_keeps_island(self):
        a, h, i = self.rings()
        self.assertEqual(PIP.assign_holes([a, h, i]), [(a, [h]), (i, [])])

    def test_rings_to_geom_builds_polygon_per_outer_with_its_holes(self):
        import types
        made = []

        class Poly:
            def __init__(self, shell, holes=None):
                made.append((shell, holes))
            def buffer(self, _):
                return self

        fake_geom = types.ModuleType('shapely.geometry'); fake_geom.Polygon = Poly
        fake_ops = types.ModuleType('shapely.ops')
        fake_ops.unary_union = lambda geoms: Poly('UNION', list(geoms))
        fake = types.ModuleType('shapely'); fake.geometry, fake.ops = fake_geom, fake_ops
        saved = {k: sys.modules.get(k, Ellipsis) for k in ('shapely', 'shapely.geometry', 'shapely.ops')}
        sys.modules.update({'shapely': fake, 'shapely.geometry': fake_geom, 'shapely.ops': fake_ops})
        try:
            a, h, i = self.rings()
            PIP.rings_to_geom([a, h, i])
        finally:
            for k, v in saved.items():
                if v is Ellipsis:                        # absent before: remove; a None (blocked) entry is restored as None
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = v
        self.assertIn((a, [h]), made)
        self.assertIn((i, []), made)


class MainEndToEnd(unittest.TestCase):
    """Refute r3 #9/#10: main() refuses repo output dirs and prints a split-parcel note in intake_block.md."""

    def setUp(self):
        import tempfile
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.reg = os.path.join(self.tmp.name, 'reg.json')
        json.dump({'_schema': {}}, open(self.reg, 'w'))
        self.loc = os.path.join(self.tmp.name, 'reg.local.json')
        json.dump({'XX-Test': dict(verified='x', parcel_layer=LAYER, aerial=dict(url='u/ImageServer', year=1, source='s'))},
                  open(self.loc, 'w'))
        saved_get, saved_aerial = PIP.get, PIP.aerial
        self.addCleanup(setattr, PIP, 'get', saved_get)
        self.addCleanup(setattr, PIP, 'aerial', saved_aerial)
        PIP.get = lambda url, params, **k: dict(features=[feat('X', '1 A ST', 1.0, square(10.0, 45.0, 50.0)),
                                                          feat('X', '1 A ST', 5.0, square(10.001, 45.0, 50.0))])

        def no_aerial(*a, **k):
            raise RuntimeError('offline')
        PIP.aerial = no_aerial

    def args(self, out):
        return ['--county', 'XX-Test', '--parcel', 'X', '--building-sf', '1000', '--out', out,
                '--registry', self.reg, '--registry-local', self.loc]

    def test_out_required(self):
        """Run from a non-git cwd so only a missing --out can stop it (a '.' default would write here)."""
        cwd = os.getcwd()
        work = os.path.join(self.tmp.name, 'cwd')
        os.makedirs(work)
        os.chdir(work)
        self.addCleanup(os.chdir, cwd)
        args = [x for x in self.args('UNUSED') if x not in ('--out', 'UNUSED')]
        with self.assertRaises(SystemExit):
            PIP.main(args)
        self.assertFalse(os.path.exists(os.path.join(work, 'parcel_intake.json')))

    def test_out_inside_git_tree_refused(self):
        os.makedirs(os.path.join(self.tmp.name, 'repo', '.git'))
        out = os.path.join(self.tmp.name, 'repo', 'deal')
        with self.assertRaises(SystemExit):
            PIP.main(self.args(out))
        self.assertFalse(os.path.exists(out))

    def test_split_parcel_noted_in_block(self):
        out = os.path.join(self.tmp.name, 'deal')
        PIP.main(self.args(out))
        block = open(os.path.join(out, 'intake_block.md'), encoding='utf-8').read()
        self.assertIn('2 polygon parts merged', block)
        self.assertIn('deeded acres differ', block)
        res = json.load(open(os.path.join(out, 'parcel_intake.json')))
        self.assertIsNone(res['deeded_acres'])


class IntakeMath(unittest.TestCase):
    """Refute r4 #10: coverage basis, excess-land norm, scale bar, nested holes, trailing token boundary."""

    def test_site_uses_smaller_of_deeded_and_gis(self):
        cov, excess = PIP.site_metrics(43560 * 2, deeded_ac=12.0, gis_ac=10.0)   # 2 AC footprint, 10 AC usable
        self.assertEqual(cov, 0.2)
        self.assertEqual(excess, 5.0)                                         # 10 - 2/0.40

    def test_deeded_missing_falls_back_to_gis(self):
        self.assertEqual(PIP.site_metrics(43560, None, 4.0), (0.25, 1.5))

    def test_no_negative_excess(self):
        self.assertEqual(PIP.site_metrics(43560 * 3, 5.0, 5.0)[1], 0.0)

    def test_norm_is_forty_percent(self):
        self.assertEqual(PIP.EXCESS_LAND_COVERAGE, 0.40)

    def test_scale_bar_cos_latitude(self):
        bbox = (0.0, 0.0, 1000.0, 1000.0)                                   # 1,000 Mercator metres wide
        self.assertAlmostEqual(PIP.ground_ft_per_px(bbox, 60.0, 1000), 0.5 * PIP.FT_PER_M, places=9)
        self.assertAlmostEqual(PIP.ground_ft_per_px(bbox, 0.0, 1000), PIP.FT_PER_M, places=9)

    def test_hole_goes_to_smallest_containing_outer(self):
        big = square(10.0, 45.0, 1000.0)
        mid = square(10.001, 45.001, 300.0)                                  # an outer nested inside big's footprint
        hole = list(reversed(square(10.0015, 45.0015, 20.0)))               # inside both; belongs to mid
        groups = dict((id(o), hs) for o, hs in PIP.assign_holes([big, mid, hole]))
        self.assertEqual(groups[id(mid)], [hole])
        self.assertEqual(groups[id(big)], [])

    def test_trailing_token_boundary(self):
        self.assertFalse(PIP.address_matches('100 MAINLAND AVE', '100 MAIN'))
        self.assertTrue(PIP.address_matches('100 MAIN', '100 MAIN'))


def block_modules(test, *names):
    """Make `import <name>` raise ImportError for the duration of a test (sys.modules[name] = None)."""
    saved = {n: sys.modules.get(n, Ellipsis) for n in names}

    def restore():
        for n, v in saved.items():
            if v is Ellipsis:
                sys.modules.pop(n, None)
            else:
                sys.modules[n] = v
    test.addCleanup(restore)
    for n in names:
        sys.modules[n] = None


class FinalPass(unittest.TestCase):
    """Final scoped refute (F1-F8, F12): each test fails if its fix is reverted."""

    def setUp(self):
        saved = PIP.get
        self.addCleanup(setattr, PIP, 'get', saved)

    # F1 duplicate / overlapping split-parcel features
    def test_identical_duplicate_features_dropped(self):
        r = square(10.0, 45.0, 50.0)
        f = PIP.merge_features([feat('X', 's', None, r), feat('X', 's', None, r)], LAYER)
        self.assertEqual(f['parts'], 1)
        self.assertAlmostEqual(PIP.parcel_gis_acres(f), PIP.poly_area_m2([r]) * PIP.SQFT_PER_M2 / 43560, places=9)
        self.assertIn('duplicate', f['deeded_note'])

    def test_overlapping_parts_flagged_and_never_summed(self):
        a, b = square(10.0, 45.0, 50.0), square(10.0002, 45.0, 50.0)    # overlap, not identical
        f = PIP.merge_features([feat('X', 's', None, a), feat('X', 's', None, b)], LAYER)
        self.assertTrue(f['overlap'])
        self.assertIn('no part reports deeded acres', f['deeded_note'])
        block_modules(self, 'shapely', 'shapely.ops', 'shapely.geometry')
        self.assertIsNone(PIP.parcel_gis_acres(f))                      # unknown, never the double-counted sum

    def test_overlapping_parts_use_union_ratio(self):
        import types
        a, b = square(10.0, 45.0, 50.0), square(10.0002, 45.0, 50.0)
        f = PIP.merge_features([feat('X', 's', None, a), feat('X', 's', None, b)], LAYER)

        class G:
            def __init__(self, area): self.area = area
        real = PIP.rings_to_geom
        self.addCleanup(setattr, PIP, 'rings_to_geom', real)
        PIP.rings_to_geom = lambda rings: G(1.0)                       # each part: 1 unit
        ops = types.ModuleType('shapely.ops')
        ops.unary_union = lambda parts: G(1.5)                         # union: 1.5 of 2.0 units
        shp = types.ModuleType('shapely'); shp.ops = ops
        saved = {n: sys.modules.get(n, Ellipsis) for n in ('shapely', 'shapely.ops')}
        self.addCleanup(lambda: [sys.modules.pop(n, None) if v is Ellipsis else sys.modules.__setitem__(n, v) for n, v in saved.items()])
        sys.modules.update({'shapely': shp, 'shapely.ops': ops})
        planar = (PIP.poly_area_m2([a]) + PIP.poly_area_m2([b])) * PIP.SQFT_PER_M2 / 43560
        self.assertAlmostEqual(PIP.parcel_gis_acres(f), planar * 0.75, places=9)

    def test_island_touching_hole_does_not_own_it(self):
        outer = square(10.0, 45.0, 100.0)
        hx, hy = 10.0002, 45.0002
        hole = list(reversed(square(hx, hy, 40.0)))
        island = square(hx, hy, 10.0)                                  # shares the hole's SW vertex
        groups = PIP.assign_holes([outer, hole, island])
        self.assertEqual(groups, [(outer, [hole]), (island, [])])

    def test_disjoint_parts_are_summed(self):
        a, b = square(10.0, 45.0, 50.0), square(10.01, 45.0, 50.0)
        f = PIP.merge_features([feat('X', 's', 2.0, a), feat('X', 's', 2.0, b)], LAYER)
        self.assertFalse(f['overlap'])
        self.assertAlmostEqual(PIP.parcel_gis_acres(f), PIP.poly_area_m2([a, b]) * PIP.SQFT_PER_M2 / 43560, places=9)

    def test_site_metrics_unknown_site(self):
        self.assertEqual(PIP.site_metrics(1000, None, None), (None, None))
        self.assertEqual(PIP.site_metrics(43560, 4.0, None), (0.25, 1.5))

    # F2 hole touching its outer at a vertex; orphan hole fails closed
    def test_hole_touching_outer_corner_is_kept(self):
        outer = square(10.0, 45.0, 100.0)
        x1, y1 = outer[2]                                                # NE corner of the outer
        dx = dy = (x1 - 10.0) / 4
        hole = [[x1, y1], [x1 - dx, y1], [x1 - dx, y1 - dy], [x1, y1 - dy], [x1, y1]]   # starts ON the NE corner, CCW
        self.assertFalse(PIP.ring_is_outer(hole))
        self.assertEqual(PIP.assign_holes([outer, hole]), [(outer, [hole])])

    def test_hole_with_every_vertex_on_outer_boundary_raises(self):
        """L1: a 'hole' lying entirely on its outer's boundary is invalid geometry; fail closed."""
        outer = square(10.0, 45.0, 100.0)
        (x0, y0), (_, y1), (x1, _) = outer[0], outer[1], outer[2]
        mx = (x0 + x1) / 2
        strip = [[x0, y0], [mx, y0], [mx, y0], [x0, y0]]                  # degenerate, all on the bottom edge
        with self.assertRaises(ValueError):
            PIP.assign_holes([outer, list(reversed(strip)) if PIP.ring_is_outer(strip) else strip])

    def test_orphan_hole_raises(self):
        outer = square(10.0, 45.0, 10.0)
        far_hole = list(reversed(square(11.0, 46.0, 5.0)))
        with self.assertRaises(ValueError):
            PIP.assign_holes([outer, far_hole])

    # F3 no shapely -> layer error; shares over 100% -> error
    def test_zoning_without_shapely_is_a_layer_error(self):
        self.serve_zoning()
        block_modules(self, 'shapely', 'shapely.ops', 'shapely.geometry')
        with self.assertRaises(RuntimeError):
            PIP.zoning_shares(self.ZONE, [square(10.0, 45.0, 50.0)])

    def test_shares_over_100_percent_raise(self):
        self.serve_zoning(n=2)

        class G:
            def __init__(self, a): self.area = a
            def intersection(self, other): return G(min(self.area, other.area))
        real = PIP.rings_to_geom
        self.addCleanup(setattr, PIP, 'rings_to_geom', real)
        PIP.rings_to_geom = lambda rings: G(100.0)                     # both districts cover the whole parcel
        with self.assertRaises(ValueError):
            PIP.zoning_shares(self.ZONE, [square(10.0, 45.0, 50.0)])

    ZONE = dict(url='https://example.invalid/z/0', code_field='Z', name_field='N')

    def serve_zoning(self, n=1):
        feats = [dict(attributes=dict(Z=f'Z{i}', N='n'), geometry=dict(rings=[square(9.99, 44.99, 5000.0)])) for i in range(n)]
        PIP.get = lambda url, params, **k: dict(editingInfo=None) if 'geometry' not in params else dict(features=feats)

    # F4 scale bar wiring
    def test_scale_bar_choice(self):
        self.assertEqual(PIP.scale_bar_ft(1.0, 1600), 200)
        self.assertEqual(PIP.scale_bar_ft(2.0, 1600), 500)

    def test_aerial_uses_parcel_latitude_and_bar(self):
        import types
        texts = []

        class Img:
            def convert(self, _): return self
            def save(self, *a, **k): pass

        lines = []

        class Draw:
            def __init__(self, im): pass
            def line(self, pts, **k): lines.append((pts, k.get('fill')))
            def rectangle(self, *a, **k): pass
            def text(self, xy, t, **k): texts.append(t)

        def truetype(*a, **k):
            raise OSError
        pil = types.ModuleType('PIL')
        pil.Image = types.SimpleNamespace(open=lambda b: Img())
        pil.ImageDraw = types.SimpleNamespace(Draw=Draw)
        pil.ImageFont = types.SimpleNamespace(truetype=truetype, load_default=lambda: None)
        saved = sys.modules.get('PIL', Ellipsis)
        self.addCleanup(lambda: sys.modules.pop('PIL', None) if saved is Ellipsis else sys.modules.__setitem__('PIL', saved))
        sys.modules['PIL'] = pil
        PIP.get = lambda url, params, **k: b'jpg'
        seen = {}
        real = PIP.ground_ft_per_px
        self.addCleanup(setattr, PIP, 'ground_ft_per_px', real)

        def spy(bx, lat0, w):
            seen['lat0'] = lat0
            return real(bx, lat0, w)
        PIP.ground_ft_per_px = spy
        for side, want in ((100.0, 200), (2000.0, 500)):          # small parcel -> 200 ft bar, large -> 500 ft
            texts.clear(); lines.clear()
            ring = square(10.0, 60.0, side)
            got = PIP.aerial(dict(aerial=dict(url='u/ImageServer', year=1, source='s')), [ring], 'x.jpg', 'label')
            lat0 = sum(p[1] for p in ring) / len(ring)
            self.assertAlmostEqual(seen['lat0'], lat0, places=12)
            self.assertGreater(lat0, 59.9)
            self.assertIn(f'{want} ft', texts)
            bar = [pts for pts, fill in lines if fill == (0, 0, 0)][0]   # the black scale-bar line
            bar_px = bar[1][0] - bar[0][0]
            self.assertAlmostEqual(bar_px * got, want, delta=want * 0.002)   # pixels x ft/px = labelled feet

    # F5 two different parcels matching one address
    def test_two_parcels_same_situs_refused(self):
        PIP.get = lambda url, params, **k: dict(features=[feat('A', '100 MAIN ST', 1.0, square(10.0, 45.0, 50.0)),
                                                          feat('B', '100 MAIN ST', 1.0, square(10.1, 45.0, 50.0))])
        with self.assertRaises(SystemExit):
            PIP.query_parcel(COUNTY, address='100 MAIN')

    # F6 quote stripping in both query paths
    def test_quotes_stripped_from_where(self):
        seen = []

        def get(url, params, **k):
            seen.append(params['where'])
            return dict(features=[feat('A1', "100 O'NEIL ST", 1.0, square(10.0, 45.0, 50.0))])
        PIP.get = get
        PIP.query_parcel(COUNTY, parcel="A1' OR '1'='1")
        PIP.query_parcel(COUNTY, address="100 O'NEIL")
        for w in seen:
            literal = w.split("'", 1)[1].rsplit("'", 1)[0]
            self.assertNotIn("'", literal, w)

    # F7 ArcGIS error JSON surfaces as an error, and as LAYER ERROR in the block
    def test_get_raises_on_arcgis_error_body(self):
        import types
        req = types.ModuleType('requests')

        class R:
            def raise_for_status(self): pass
            def json(self): return {'error': {'code': 400, 'message': 'bad'}}
        req.get = lambda *a, **k: R()
        req.exceptions = types.SimpleNamespace(ConnectionError=ConnectionError)
        saved = sys.modules.get('requests', Ellipsis)
        self.addCleanup(lambda: sys.modules.pop('requests', None) if saved is Ellipsis else sys.modules.__setitem__('requests', saved))
        sys.modules['requests'] = req
        with self.assertRaises(RuntimeError):
            self._get('https://example.invalid/x', dict(f='json'))

    def _get(self, url, params):
        return PIP.__dict__['get'] if False else type(self).real_get(url, params)


FinalPass.real_get = staticmethod(PIP.get)


class FinalPassMain(MainEndToEnd):
    """F7/F12 through main(): a zoning layer error prints LAYER ERROR and the Rule 8(i) fallback line."""

    def test_layer_error_in_block(self):
        loc = json.load(open(self.loc))
        loc['XX-Test']['zoning'] = [dict(jurisdiction='City of Example', url='https://example.invalid/z/0', code_field='Z')]
        json.dump(loc, open(self.loc, 'w'))
        parcel_get = PIP.get

        def get(url, params, **k):
            if url.startswith('https://example.invalid/z/0'):
                raise RuntimeError('https://example.invalid/z/0: {"code": 400}')
            return parcel_get(url, params, **k)
        PIP.get = get
        out = os.path.join(self.tmp.name, 'deal2')
        PIP.main(self.args(out))
        block = open(os.path.join(out, 'intake_block.md'), encoding='utf-8').read()
        self.assertIn('LAYER ERROR', block)
        self.assertIn('Rule 8(i) fallback', block)


class OverlayOrder(unittest.TestCase):
    """F8: explicit flag beats env var beats the copy beside the script; a missing env-var file exits."""

    def test_order_and_missing_env(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            pub = os.path.join(d, 'county_registry.json')
            json.dump({'_schema': {}}, open(pub, 'w'))
            beside = os.path.join(d, 'county_registry.local.json')
            json.dump({'XX-A': {'v': 'beside'}}, open(beside, 'w'))
            envf = os.path.join(d, 'env.json')
            json.dump({'XX-A': {'v': 'env'}}, open(envf, 'w'))
            flag = os.path.join(d, 'flag.json')
            json.dump({'XX-A': {'v': 'flag'}}, open(flag, 'w'))
            home = os.path.join(d, 'home.json')
            json.dump({'XX-A': {'v': 'home'}}, open(home, 'w'))
            saved_home = PIP.PRIVATE_OVERLAY
            self.addCleanup(setattr, PIP, 'PRIVATE_OVERLAY', saved_home)
            PIP.PRIVATE_OVERLAY = os.path.join(d, 'no-home.json')
            old = os.environ.get('ORA_COUNTY_REGISTRY_LOCAL')
            self.addCleanup(lambda: os.environ.pop('ORA_COUNTY_REGISTRY_LOCAL', None) if old is None
                            else os.environ.__setitem__('ORA_COUNTY_REGISTRY_LOCAL', old))
            os.environ.pop('ORA_COUNTY_REGISTRY_LOCAL', None)
            self.assertEqual(PIP.load_registry(pub)[0]['XX-A']['v'], 'beside')   # no private source: packaged copy
            PIP.PRIVATE_OVERLAY = home
            self.assertEqual(PIP.load_registry(pub)[0]['XX-A']['v'], 'home')     # private source outranks it
            os.environ['ORA_COUNTY_REGISTRY_LOCAL'] = '  '
            self.assertEqual(PIP.load_registry(pub)[0]['XX-A']['v'], 'home')     # blank env reads as unset, as the packager does
            os.environ['ORA_COUNTY_REGISTRY_LOCAL'] = envf
            self.assertEqual(PIP.load_registry(pub)[0]['XX-A']['v'], 'env')
            self.assertEqual(PIP.load_registry(pub, flag)[0]['XX-A']['v'], 'flag')
            os.environ['ORA_COUNTY_REGISTRY_LOCAL'] = os.path.join(d, 'missing.json')
            with self.assertRaises(SystemExit):
                PIP.load_registry(pub)


class OverlayBom(unittest.TestCase):
    def test_bom_overlay_is_read(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            pub = os.path.join(d, 'county_registry.json')
            json.dump({'_schema': {}}, open(pub, 'w'))
            loc = os.path.join(d, 'o.json')
            with open(loc, 'wb') as f:
                f.write(b'\xef\xbb\xbf' + json.dumps({'XX-B': {'v': 1}}).encode())
            self.assertEqual(PIP.load_registry(pub, loc)[0], {'XX-B': {'v': 1}})


class Registry(unittest.TestCase):
    PUBLIC = os.path.join(HERE, 'county_registry.json')

    def test_public_file_has_no_real_county(self):
        reg = json.load(open(self.PUBLIC, encoding='utf-8'))
        self.assertEqual(sorted(reg), ['_example', '_schema'], 'real county entries belong in the private overlay')
        self.assertIn('privacy', reg['_schema'])

    def test_example_shape(self):
        c = json.load(open(self.PUBLIC, encoding='utf-8'))['_example']
        for f in ('url', 'id_field', 'address_field'):
            self.assertIn(f, c['parcel_layer'])
        self.assertTrue(c['aerial']['url'].endswith('/ImageServer'))
        for z in c['zoning']:
            for f in ('jurisdiction', 'url', 'code_field'):
                self.assertIn(f, z)

    def test_overlay_wins_and_underscore_keys_ignored(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            pub = os.path.join(d, 'county_registry.json')
            loc = os.path.join(d, 'other.local.json')
            json.dump({'_schema': {}, 'XX-Pub': {'v': 1}}, open(pub, 'w'))
            json.dump({'_note': {}, 'XX-Pub': {'v': 2}, 'YY-Priv': {'v': 3}}, open(loc, 'w'))
            reg, used = PIP.load_registry(pub, loc)
            self.assertEqual(used, loc)
            self.assertEqual(reg, {'XX-Pub': {'v': 2}, 'YY-Priv': {'v': 3}})

    def test_missing_explicit_overlay_exits(self):
        with self.assertRaises(SystemExit):
            PIP.load_registry(self.PUBLIC, os.path.join(HERE, 'does-not-exist.local.json'))


if __name__ == '__main__':
    unittest.main()
