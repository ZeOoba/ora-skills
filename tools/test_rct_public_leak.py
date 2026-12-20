"""Public-surface leak test for the RCT replacement-cost table. Run: python tools/test_rct_public_leak.py

ora-skills is PUBLIC. The ratified RCT table (governor-level, Hard Invariant 4) lives only in the gitignored
rct-table.local.json (tools/RCT_TABLE.md). This test keeps its figures out of the tree.

Two layers:
  1. Structural checks that always run (CI included): the real file is gitignored and untracked, no tracked
     file is a non-synthetic RCT table, and the walk solver carries no literal RCT_POINT table.
  2. A value scan that needs the REAL table, which is never committed: $ORA_RCT_TABLE, the repo-root copy, or
     the master copy (same resolution as the packager). Without one it SKIPS and says why (an allowed skip in
     tools/run_suite.sh). It scans every tracked or untracked-but-not-ignored file for any LOW, POINT or HIGH
     figure. It reports file and count only, never a figure. A public fact that collides with a pattern (a
     statute, a published fee) is exempted by its exact phrase in leak-scan-allow.local.json beside the real
     table, never in the repo.

Never commit hashes of individual values: a plain hash confirms a guess.
"""
import json
import math
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import package_skills  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
NAME = package_skills.RCT_TABLE_FILE
SELF = Path(__file__).resolve().relative_to(ROOT).as_posix()


def surface_files():
    out = subprocess.run(['git', '-C', str(ROOT), 'ls-files', '-z', '--cached', '--others', '--exclude-standard'],
                         capture_output=True, check=True).stdout.decode('utf-8')
    return sorted({f for f in out.split('\0') if f and (ROOT / f).is_file()})


def read_text(rel):
    data = (ROOT / rel).read_bytes()
    if b'\0' in data:
        return None  # binary (fonts, images); a figure is not meaningfully "in" them
    return data.decode('utf-8', errors='replace')


def figure_regex(n):
    """123.4 matches '123.4' and '123.40' but not '1123.4', '123.45' or '123.401'."""
    whole, frac = f'{n:.2f}'.split('.')
    frac = frac.rstrip('0')
    frac_part = rf'\.{frac}0*' if frac else r'(?:\.0+)?'
    return re.compile(rf'(?<![\d.]){whole}{frac_part}(?!\d)')


def one_decimal_regex(n):
    """The one-decimal rounding of n as a standalone number: 123.45 -> '123.5', not '1123.5' or '123.51'."""
    whole, frac = f'{round(n, 1):.1f}'.split('.')
    return rf'(?<![\d.]){whole}\.{frac}(?!\d)'


def load_real_table():
    src = package_skills.private_dep_path(NAME, ROOT)
    if src is None:
        return None, f'no real RCT table available (${package_skills.RCT_TABLE_ENV}, {NAME} or the master copy)'
    rct = package_skills._rct_module()
    try:
        table = json.loads(src.read_bytes().decode('utf-8-sig'))
    except ValueError:
        raise AssertionError(f'{src} is not JSON')
    if table.get('_synthetic') is True or table.get('rctVersion') == rct.SYNTHETIC_VERSION:
        return None, f'{src} holds the synthetic fixture, not the real table'
    rct.validate(table)
    return table, str(src)


class Structural(unittest.TestCase):
    def test_real_file_is_gitignored_everywhere_it_could_land(self):
        for name in (NAME, ALLOW_FILE):  # the allow file names a colliding phrase: as private as the table
            for rel in (name, f'acquisition-underwriting/{name}', f'parcel-data-recovery/{name}'):
                r = subprocess.run(['git', '-C', str(ROOT), 'check-ignore', '-q', rel])
                self.assertEqual(r.returncode, 0, f'{rel} must be gitignored')
        tracked = subprocess.run(['git', '-C', str(ROOT), 'ls-files', f'*{NAME}*'], capture_output=True,
                                 text=True, check=True).stdout.split()
        self.assertEqual(tracked, [], f'{NAME} must never be tracked')

    def test_no_tracked_file_is_a_real_rct_table(self):
        offenders = []
        for rel in surface_files():
            if not rel.endswith('.json'):
                continue
            text = read_text(rel)
            if text is None or '"markdownTable"' not in text:
                continue
            try:
                t = json.loads(text)
            except ValueError:
                offenders.append(rel)
                continue
            if not (isinstance(t, dict) and (t.get('_synthetic') is True)):
                offenders.append(rel)
        self.assertEqual(offenders, [], 'only the synthetic fixture may look like an RCT table in the tree')

    def test_solver_has_no_literal_rct_table(self):
        doctrine = (ROOT / 'acquisition-underwriting/scripts/ora_walk/doctrine.py').read_text(encoding='utf-8')
        self.assertNotRegex(doctrine, r'RCT_POINT\s*=\s*\{', 'RCT POINT figures are runtime config, not source')

    def test_no_literal_reference_sf_in_size_premium(self):
        # The size premium is (109200/referenceSf)^b. A literal divisor publishes derivation.referenceSf, a private
        # build parameter (tools/RCT_TABLE.md). Re-review of #278, 2026-11-23: it came back in add-target-market.
        # Runs without the private table, so CI catches it too.
        rx = re.compile(r'109,?200\s*/\s*\d')
        offenders = [rel for rel in surface_files() if rel != SELF and (txt := read_text(rel)) and rx.search(txt)]
        self.assertEqual(offenders, [], 'write the premium as (109200/derivation.referenceSf)^b, never a literal')

    def test_figure_regex(self):
        # Invented figure; never use a real RCT value here (this file is scanned too).
        r = figure_regex(123.4)
        for s in ('123.4', '123.40', '$123.40/SF', '"x": 123.4,'):
            self.assertRegex(s, r)
        for s in ('1123.4', '123.45', '123.401', '23.4'):
            self.assertNotRegex(s, r)
        self.assertRegex('x 200 y', figure_regex(200))
        self.assertRegex('200.00', figure_regex(200))
        self.assertNotRegex('2000', figure_regex(200))
        r1 = re.compile(one_decimal_regex(123.45))  # invented
        for s in ('123.5', '$123.5/SF'):
            self.assertRegex(s, r1)
        for s in ('1123.5', '123.51', '123.4', '12305'):
            self.assertNotRegex(s, r1)


def money_patterns(whole: str) -> list:
    """Whole-dollar roundings written as money, in both house styles: "$N" and, since the dollar-digit rule
    (CLAUDE.md; lint_skill_dollar_args), "USD N"; plus "N/SF" closing a "$A-N" or "USD A-N" range."""
    return [rf'(?:\$|USD)\s?(?:{whole})(?![\d.,KkMmB])', rf'[–-]\s?(?:\$|USD\s?)?(?:{whole})\s?/\s?SF']


# Exact phrases that are public facts (a statute, a published fee) but happen to match a pattern above. They live
# ONLY in this private file beside the real table, never in the repo: naming one here would tell a reader which
# rounding the table holds, the same leak a committed hash is.
ALLOW_FILE = 'leak-scan-allow.local.json'


def load_allowed(table_src) -> dict:
    """{repo-relative path: [exact phrase, ...]} from ALLOW_FILE beside the table; {} when there is none."""
    path = Path(table_src).parent / ALLOW_FILE
    if not path.is_file():
        return {}
    allowed = json.loads(path.read_bytes().decode('utf-8-sig'))
    ok = isinstance(allowed, dict) and all(
        isinstance(v, list) and all(isinstance(x, str) and x.strip() for x in v) for v in allowed.values())
    if not ok:
        raise AssertionError(f'{path} must map each path to a list of non-empty exact phrases')
    return allowed


def phrase_spans(text: str, phrase: str) -> list:
    """(start, end) of every occurrence of the exact phrase in text."""
    spans, i = [], text.find(phrase)
    while i != -1:
        spans.append((i, i + len(phrase)))
        i = text.find(phrase, i + 1)
    return spans


def unexempted_hits(patterns, text: str, phrases) -> tuple:
    """(indexes of patterns with a match NOT wholly inside an allowed phrase, problems with the phrases).
    The ORIGINAL text is scanned, so a phrase can only excuse a match it fully contains: a prefix of a longer
    figure, or a phrase sitting next to one, hides nothing (merge-gate review, 2026-12-01). Each pattern is
    scanned on its own: in one alternation a shorter figure's group, tried first, could be excused at the same
    start and shadow a longer figure's match (review round 2). Every phrase must occur and must itself contain
    a match; otherwise it is stale or overbroad and the scan fails."""
    spans = {p: phrase_spans(text, p) for p in phrases}
    allowed = [s for ss in spans.values() for s in ss]
    hits, used = set(), set()
    for i, pat in enumerate(patterns, 1):
        rx, pos = re.compile(pat) if isinstance(pat, str) else pat, 0
        while pos <= len(text) and (m := rx.search(text, pos)) is not None:
            inside = [s for s in allowed if s[0] <= m.start() and m.end() <= s[1]]
            if not inside:
                hits.add(i)
                break  # this pattern leaks; one hit is enough
            used.update(inside)
            pos = m.start() + 1  # an excused match must not swallow an overlapping one that is not
    problems = [f'allowed phrase #{n} {"not found" if not ss else "covers no match"}'
                for n, (p, ss) in enumerate(spans.items(), 1) if not ss or not used.intersection(ss)]
    return hits, problems


FLOOR_SHARES = (0.24, 0.35, 0.40, 0.70, 0.75)  # price share left after each public floor or cap, in force or retired


PRICE_PER_SF = re.compile(r'(?:\$|USD\s?)(\d{2,3}\.\d{2})\s?/\s?SF')  # money per SF only: bare C&W costs collide


def derived_floor_figures(figures) -> set:
    """Each figure times each share, to the cent, with a cent either way for rounding."""
    return {round(f * s + d, 2) for f in figures for s in FLOOR_SHARES for d in (-0.01, 0, 0.01)}


class DerivedFloors(unittest.TestCase):
    """Runs without the private table: invented figure only."""
    def test_floor_price_is_covered(self):
        derived = derived_floor_figures([777.5])
        for x in (544.25, 544.24, 544.26, 272.12):
            self.assertIn(x, derived)
        self.assertEqual(PRICE_PER_SF.findall('at $544.25/SF or USD 544.25 / SF, not 544.25'), ['544.25'] * 2)


class MoneyPatterns(unittest.TestCase):
    """Runs without the private table: synthetic whole-dollar figures only."""
    def test_both_money_styles_and_ranges_match(self):
        rx = re.compile('|'.join(f'({p})' for p in money_patterns('777|778')))
        for s in ('$777/SF', '$ 778', 'USD 777/SF', 'USD777', 'cost USD 778 per SF', 'USD 600-777/SF',
                  '$600–778 /SF', 'USD 600–USD 777/SF'):
            self.assertRegex(s, rx, s)
        for s in ('USD 7770', 'USD 777.5', 'USD 777K', '$777M', '777 SF', 'USD 776'):
            self.assertNotRegex(s, rx, s)



class AllowedPhrases(unittest.TestCase):
    """Runs without the private table: invented phrases and figures only."""
    RX = [figure_regex(777.5).pattern, *money_patterns('777')]

    def test_phrase_excuses_only_its_own_occurrence(self):
        text = 'fee USD 777 (statute)\nrate USD 777/SF'
        hits, problems = unexempted_hits(self.RX, text, ['fee USD 777'])
        self.assertTrue(hits)  # the second occurrence is still caught
        self.assertEqual(problems, [])
        self.assertEqual(unexempted_hits(self.RX, 'fee USD 777 only', ['fee USD 777']), (set(), []))

    def test_prefix_phrase_hides_no_longer_figure(self):
        # merge-gate review 2026-12-01: blanking a prefix used to hide the longer figure behind it
        self.assertTrue(unexempted_hits(self.RX, 'fee USD 777.5/SF', ['fee USD 777'])[0])
        self.assertTrue(unexempted_hits(self.RX, 'statute fee $777', ['statute fee $'])[0])

    def test_excused_match_does_not_swallow_an_overlapping_one(self):
        hits, _ = unexempted_hits(['USD 777', '777/SF'], 'USD 777/SF', ['USD 777'])
        self.assertEqual(hits, {2})

    def test_shorter_figure_cannot_shadow_a_longer_one_at_the_same_start(self):
        # review round 2 (SH1): figure 777 is tried before 777.5 and matches the "777" of "777.5"
        pats = [figure_regex(777).pattern, figure_regex(777.5).pattern]
        self.assertEqual(unexempted_hits(pats, 'fee 777.5/SF', ['fee 777'])[0], {2})

    def test_zero_width_pattern_terminates(self):
        self.assertIsInstance(unexempted_hits([r'(x?)'], 'abc', ['b']), tuple)

    def test_stale_or_overbroad_phrase_fails(self):
        _, problems = unexempted_hits(self.RX, 'nothing here', ['fee USD 777'])
        self.assertEqual(problems, ['allowed phrase #1 not found'])
        _, problems = unexempted_hits(self.RX, 'pay $ later; rate USD 777/SF', ['$'])
        self.assertEqual(problems, ['allowed phrase #1 covers no match'])

    def test_allow_file_is_read_beside_the_table_and_optional(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            table = Path(d) / 'table.json'
            self.assertEqual(load_allowed(table), {})
            (Path(d) / ALLOW_FILE).write_text('{"a/SKILL.md": ["fee USD 777"]}', encoding='utf-8')
            self.assertEqual(load_allowed(table), {'a/SKILL.md': ['fee USD 777']})
            (Path(d) / ALLOW_FILE).write_text('{"a/SKILL.md": "fee USD 777"}', encoding='utf-8')
            with self.assertRaises(AssertionError):
                load_allowed(table)  # a bare string would be read character by character


class ValueScan(unittest.TestCase):
    def test_real_figures_appear_nowhere_in_the_tree(self):
        table, source = load_real_table()
        if table is None:
            self.skipTest(source)
        figures = sorted({float(m[k]) for m in table['markets'].values() for k in ('low', 'point', 'high')})
        # One alternation, one pass per file; each figure is its own group, so distinct figures are counted.
        # Rounded forms too (adversarial review 2026-11-13): a one-decimal rounding anywhere, and a whole-dollar
        # rounding written as money ("$N" or "USD N", "N/SF" at the end of a "$A-N" or "USD A-N" range).
        ints = sorted({math.floor(f) for f in figures} | {round(f) for f in figures})
        whole = '|'.join(str(i) for i in ints)
        patterns = [figure_regex(f).pattern for f in figures]
        patterns += [one_decimal_regex(f) for f in figures]
        patterns += money_patterns(whole)
        # The escalation parameter (derivation block) as a multiplier and as a percentage. The soft-cost
        # multiplier and reference SF are too common as bare numbers to scan on their own, so they are scanned
        # only in RCT context: the soft-cost multiplier inside a product (x N x) here, and the reference SF as a literal
        # divisor of the C&W small-tier box in the structural test above (re-review of #278, 2026-11-23).
        esc = float(table['derivation']['escalation'])
        pct = f'{(esc - 1) * 100:.2f}'.rstrip('0').rstrip('.')
        patterns += [rf'(?<![\d.]){re.escape(f"{esc:.4f}".rstrip("0"))}(?!\d)', rf'(?<![\d.]){re.escape(pct)}\s?%']
        soft = float(table['derivation']['softCostMultiplier'])
        soft_s = re.escape(f'{soft:.4f}'.rstrip('0').rstrip('.'))
        patterns += [rf'[×x*·]\s?\(?{soft_s}0*\)?(?![\d.]\d)\s?(?:[×x*·]|[.,;)]|$)']
        # The reference SF near the C&W box, the premium or its own key name, in any comma form.
        ref_sf = int(float(table['derivation']['referenceSf']))
        ref_forms = '|'.join({str(ref_sf), f'{ref_sf:,}'})
        patterns += [rf'(?:109,?200|premium|referenceSf)[^\n]{{0,40}}?(?<![\d.,])(?:{ref_forms})(?![\d,])']
        derived = derived_floor_figures(figures)
        compiled = [re.compile(p) for p in patterns]
        combined = re.compile('|'.join(f'({p})' for p in patterns))  # fast pre-filter for files with no phrase
        allowed = load_allowed(source)
        findings = []
        for rel in surface_files():
            if rel == SELF:
                continue
            text = read_text(rel)
            if text is None:
                continue
            phrases = allowed.get(rel, [])
            if phrases:
                hit, problems = unexempted_hits(compiled, text, phrases)
            else:
                hit, problems = {m.lastindex for m in combined.finditer(text)}, []
            findings += [f'{rel}: {p}' for p in problems]
            # A floor price computed from a figure gives the figure away just as well (2026-12-19).
            if any(round(float(x), 2) in derived for x in PRICE_PER_SF.findall(text)):
                findings.append(f'{rel}: a floor price computed from an RCT figure')
            if hit:
                findings.append(f'{rel}: {len(hit)} RCT figure pattern(s)')
        self.maxDiff = None
        self.assertEqual(findings, [], f'RCT figures (from {os.path.basename(source)}) are back in the public '
                                       'tree. Remove them; the table lives only in rct-table.local.json.')


if __name__ == '__main__':
    unittest.main()
