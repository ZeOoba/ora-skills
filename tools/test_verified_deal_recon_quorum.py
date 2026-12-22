"""verified-deal-recon references copy: fewer than three surviving verifiers caps PURSUE at NEEDS_MORE.

A verifier that fails or returns nothing used to be filtered out silently, so synthesis could still
return PURSUE as an "adversarially verified" verdict with zero to two verifiers behind it. The script
now caps that in code and names the missing lens. The verifier and synthesis calls also pin their
model instead of inheriting the session's.

The script runs under node with mocked agents, as in test_verified_deal_recon_floor.py. A missing
node fails; it never skips.
"""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / 'verified-deal-recon' / 'references' / 'verified-deal-recon.js'
LENSES = ['comps-basis', 'functional-environmental', 'demand-leaseup']

HARNESS = r"""
import { readFileSync } from 'node:fs';
const [scriptPath, synthJson, deadJson, how] = process.argv.slice(2);
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
const src = readFileSync(scriptPath, 'utf8').replace(/^export\s+/m, '');
const dead = JSON.parse(deadJson);
const calls = [];
const agent = async (prompt, opts = {}) => {
  calls.push({ label: opts.label, model: opts.model === undefined ? null : opts.model });
  if (opts.label === 'recon') return { recommendation: { verdict: 'PURSUE', oneLineWhy: 'w' } };
  if (opts.label === 'synthesis') return JSON.parse(synthJson);
  const lens = String(opts.label).replace(/^verify:/, '');
  if (dead.includes(lens)) {
    if (how === 'throw') throw new Error('verifier died');
    if (how === 'blank') return { lens, claimsChecked: [], flipsRecommendation: true, lensVerdict: ' ' };
    if (how === 'nofield') return { lens, claimsChecked: [], flipsRecommendation: true };
    return null;
  }
  return { lens, claimsChecked: [], flipsRecommendation: false, lensVerdict: 'holds' };
};
const parallel = (thunks) => Promise.all(thunks.map((t) => t().catch(() => null)));
const noop = () => {};
const fn = new AsyncFunction('agent', 'parallel', 'pipeline', 'phase', 'log', 'args', 'budget', 'workflow', src);
const result = await fn(agent, parallel, noop, noop, noop, { property: '1 Test St, Columbus OH', today: '2026-12-22' },
                        { total: null, spent: () => 0, remaining: () => Infinity }, noop);
console.log(JSON.stringify({ result, calls }));
"""


def synthesis(**over):
    base = {'verdict': 'PURSUE', 'oneLineThesis': 't', 'snapshot': 's', 'basisRead': 'b',
            'basisClearsFloor': 'YES', 'killRisks': [], 'preMortem': 'p', 'openItems': ['x'],
            'confidence': 'medium'}
    base.update(over)
    return base


class VerifierQuorum(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.node = shutil.which('node')
        if not cls.node:
            raise AssertionError('node is required for this suite (present on ubuntu-latest and the self-hosted runner)')
        cls.tmp = tempfile.TemporaryDirectory()
        cls.harness = Path(cls.tmp.name) / 'harness.mjs'
        cls.harness.write_text(HARNESS, encoding='utf-8')

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_with(self, synth, dead=(), how='null'):
        out = subprocess.run([self.node, str(self.harness), str(SCRIPT), json.dumps(synth), json.dumps(list(dead)), how],
                             capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout.strip().splitlines()[-1])

    def test_pursue_with_a_missing_verifier_is_capped_and_names_the_lens(self):
        cases = [[lens] for lens in LENSES] + [LENSES[:2], LENSES]
        for dead in cases:
            for how in ('null', 'throw'):
                with self.subTest(dead=dead, how=how):
                    result = self.run_with(synthesis(), dead, how)['result']
                    self.assertEqual(result['brief']['verdict'], 'NEEDS_MORE')
                    self.assertEqual((result['verdictCap']['from'], result['verdictCap']['to']), ('PURSUE', 'NEEDS_MORE'))
                    self.assertEqual(result['verifierCount'], 3 - len(dead))
                    self.assertEqual(result['missingLenses'], dead)
                    self.assertEqual(result['brief']['openItems'][0], 'x')
                    for lens in dead:
                        self.assertIn(lens, result['verdictCap']['reason'])
                        self.assertIn(lens, result['brief']['openItems'][-1])
                    for lens in set(LENSES) - set(dead):
                        self.assertNotIn(lens, result['verdictCap']['reason'])
                    self.assertIn('| NEEDS_MORE |', result['ledgerRowDraft'])

    def test_verifier_without_a_lens_verdict_counts_as_missing_but_keeps_its_findings(self):
        for how in ('blank', 'nofield'):
            with self.subTest(how=how):
                result = self.run_with(synthesis(), LENSES[1:2], how)['result']
                self.assertEqual(result['brief']['verdict'], 'NEEDS_MORE')
                self.assertEqual(result['verifierCount'], 2)
                self.assertEqual(result['missingLenses'], LENSES[1:2])
                self.assertTrue(result['anyFlip'])

    def test_decorated_or_unknown_verdict_cannot_escape_either_cap(self):
        for verdict in ('PURSUE.', '**PURSUE**', 'PURSUE (conditional)', ' pursue ', 'MAYBE', ''):
            for name, over, dead in (('floor', {'basisClearsFloor': 'NO'}, []), ('quorum', {}, LENSES[:1])):
                with self.subTest(verdict=verdict, cap=name):
                    result = self.run_with(synthesis(verdict=verdict, **over), dead)['result']
                    self.assertEqual(result['brief']['verdict'], 'NEEDS_MORE')
                    self.assertEqual(result['verdictCap']['from'], verdict.strip() or 'MISSING')
                    self.assertEqual(result['verdictCap']['to'], 'NEEDS_MORE')

    def test_pass_and_needs_more_match_after_trim_and_case(self):
        for verdict in (' pass ', 'needs_more'):
            result = self.run_with(synthesis(verdict=verdict, basisClearsFloor='NO'), LENSES[:1])['result']
            self.assertEqual(result['brief']['verdict'], verdict)
            self.assertIsNone(result['verdictCap'])

    def test_lowercase_pursue_is_still_capped(self):
        result = self.run_with(synthesis(verdict='pursue'), LENSES[:1])['result']
        self.assertEqual(result['brief']['verdict'], 'NEEDS_MORE')

    def test_floor_miss_and_missing_verifier_report_both_reasons(self):
        result = self.run_with(synthesis(basisClearsFloor='NO'), LENSES[:1])['result']
        self.assertEqual(result['brief']['verdict'], 'NEEDS_MORE')
        self.assertIn('vintage-ramp floor', result['verdictCap']['reason'])
        self.assertIn(LENSES[0], result['verdictCap']['reason'])
        self.assertEqual(len(result['brief']['openItems']), 3)

    def test_pass_and_needs_more_are_not_changed_but_report_the_gap(self):
        for verdict in ('PASS', 'NEEDS_MORE'):
            result = self.run_with(synthesis(verdict=verdict), LENSES[:1])['result']
            self.assertEqual(result['brief']['verdict'], verdict)
            self.assertIsNone(result['verdictCap'])
            self.assertEqual(result['missingLenses'], LENSES[:1])

    def test_pursue_with_all_three_verifiers_stands(self):
        result = self.run_with(synthesis())['result']
        self.assertEqual(result['brief']['verdict'], 'PURSUE')
        self.assertIsNone(result['verdictCap'])
        self.assertEqual(result['missingLenses'], [])

    def test_every_call_pins_its_model(self):
        calls = self.run_with(synthesis())['calls']
        self.assertEqual({c['label']: c['model'] for c in calls},
                         dict.fromkeys(['recon', 'synthesis'] + [f'verify:{lens}' for lens in LENSES], 'opus'))


if __name__ == '__main__':
    unittest.main()
