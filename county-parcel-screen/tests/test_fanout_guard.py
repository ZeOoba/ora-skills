"""Runs the shipped workflows/parcel-screen-fanout.js under node with stubbed agents.

Covers the pipeline guard (no call list without it), the address matcher, and finalists or counties
whose agent failed. Synthetic names and addresses only. Needs node.
Run: python county-parcel-screen/tests/test_fanout_guard.py
"""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

FANOUT = Path(__file__).resolve().parent.parent / "workflows" / "parcel-screen-fanout.js"

# args: {args, guard, guardThrows, pulls: {county: candidates|null}, failVerify: [owner], throwVerify: [owner]}
HARNESS = r"""
import { readFileSync } from 'node:fs'
const [, , file, specFile] = process.argv
const spec = JSON.parse(readFileSync(specFile, 'utf8'))
const src = readFileSync(file, 'utf8').replace('export const meta', 'const meta')
const AsyncFunction = (async () => {}).constructor
const calls = []
const agent = async (prompt, opts) => {
  calls.push(opts.label)
  if (opts.label === 'pipeline-guard') { if (spec.guardThrows) throw new Error('down'); return spec.guard }
  const [kind, county] = opts.label.split(':')
  if (kind === 'pull') return spec.pulls[county] && { factor: 1, candidates: spec.pulls[county] }
  const c = JSON.parse(prompt.match(/calls \(skill step 8\): (\{.*?\})\.\n/)[1])
  if ((spec.throwVerify || []).includes(c.owner)) throw new Error('down')
  return (spec.failVerify || []).includes(c.owner) ? null : { disqualified: false, preMortem: 'none' }
}
const safe = (f) => f().catch(() => null)
const parallel = (fs) => Promise.all(fs.map((f) => safe(async () => f())))
const pipeline = (items, ...stages) => Promise.all(items.map((it, i) => safe(async () => {
  let v = it
  for (const s of stages) v = await s(v, it, i)
  return v
})))
let out
try {
  const run = new AsyncFunction('args', 'agent', 'parallel', 'pipeline', 'phase', 'log', src)
  out = { result: await run(spec.args, agent, parallel, pipeline, () => {}, () => {}) }
} catch (e) { out = { error: String(e.message) } }
console.log(JSON.stringify({ ...out, calls }))
"""


def cand(owner, address, **kw):
    return {"owner": owner, "siteAddress": address, "score": 80, "callBucket": "long-hold", **kw}


def run(guard=None, pulls=None, args=None, **kw):
    spec = {"args": {"counties": list(pulls or {"Sample": []}), "neverCallNames": ["SAMPLE SELLER"], **(args or {})},
            "guard": guard, "pulls": pulls or {"Sample": [cand("A LLC", "5 Oak Rd, Anytown OH")]}, **kw}
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "h.mjs").write_text(HARNESS, encoding="utf-8")
        (Path(d) / "s.json").write_text(json.dumps(spec), encoding="utf-8")
        p = subprocess.run(["node", str(Path(d) / "h.mjs"), str(FANOUT), str(Path(d) / "s.json")],
                           capture_output=True, text=True, encoding="utf-8")
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


class GuardTests(unittest.TestCase):
    def assert_stops(self, out):
        self.assertIn("STOP", out.get("error", ""), out)
        self.assertFalse([c for c in out["calls"] if c.startswith("pull:")], "no county work before the guard loads")

    def test_no_call_list_when_the_guard_did_not_load(self):
        for guard in (None, {}, {"deals": None}, {"deals": "none"}, {"deals": []}, {"deals": [{"address": ""}]},
                      {"deals": [{"address": "3 buildings, Anytown OH"}]}):
            with self.subTest(guard):
                self.assert_stops(run(guard))
        self.assert_stops(run({"deals": []}, guardThrows=True))

    def test_the_same_rule_applies_to_a_guard_passed_in_args(self):
        for guard in ({}, {"deals": []}):
            self.assert_stops(run(args={"pipelineGuard": guard}))

    def test_an_empty_pipeline_needs_an_explicit_flag(self):
        out = run({"deals": []}, args={"allowEmptyPipeline": True})
        self.assertEqual(len(out["result"]["rankedCallList"]), 1)
        self.assert_stops(run(None, args={"allowEmptyPipeline": True}))

    def test_a_loaded_guard_produces_the_list(self):
        out = run({"deals": [{"address": "900 Elm Ave, Anytown OH"}]})
        self.assertEqual(len(out["result"]["rankedCallList"]), 1)
        self.assertEqual(out["result"]["pipelineDealsLoaded"], 1)

    def test_deals_that_cannot_be_matched_are_listed(self):
        out = run({"deals": [{"address": "900 Elm Ave"}, {"name": "Sample Portfolio", "address": ""}]})
        self.assertEqual(out["result"]["pipelineDealsNotMatchable"], ["Sample Portfolio"])


class MatcherTests(unittest.TestCase):
    CASES = [  # candidate site address, deal address, expected
        ("100 Main St, Anytown OH 45000", "100 Main St", "exact-address"),
        ("100 Main St", "100 Main Street, Anytown, OH 45000", "exact-address"),
        ("100 MAIN ST ANYTOWN OH 45000", "100 Main St, Anytown, OH", "exact-address"),
        ("100 E Main St, Anytown OH", "100 East Main Street, Anytown OH", "exact-address"),
        ("104 Main St, Anytown OH", "100-110 Main St, Anytown OH", "exact-address"),
        ("200 Main St, Anytown OH", "100 & 200 Main St, Anytown OH", "exact-address"),
        ("102 Main St", "100, 102 and 104 Main St, Anytown OH", "exact-address"),
        ("5 Oak Rd", "100 Main St; 5 Oak Road, Anytown OH", "exact-address"),
        ("1200 State Route 132, Anytown OH", "1200 SR 132", "exact-address"),
        ("100 Main St Suite 5, Anytown OH", "100 Main St, Unit B, Anytown OH", "exact-address"),
        ("100 Broadway, Anytown OH", "100 Broadway", "exact-address"),
        ("100 Main St, Anytown OH", "Sample Flex Park - 100 Main St, Anytown OH", "exact-address"),
        ("7 Oak Rd", "7 Oak Rd, Anytown OH", "exact-address"),
        ("100 Main St", "2100 Main St", "road-review"),
        ("2100 Main St, Anytown OH", "100 Main St, Anytown OH", "road-review"),
        ("150 Main St, Anytown OH", "100 & 200 Main St, Anytown OH", "road-review"),
        ("100 Main St, Anytown OH", "100 Main St, Othertown OH", "road-review"),
        ("100 Main St, Anytown OH", "100 W Main St, Anytown OH", "road-review"),
        ("100 Main Ave, Anytown OH", "100 Main St, Anytown OH", "road-review"),
        ("100 Main, Anytown OH", "100 Main St, Anytown OH", "road-review"),
        ("Main St, Anytown OH", "100 Main St, Anytown OH", "road-review"),
        ("50 Main St, Othertown OH", "100 Main St, Anytown OH", None),
        ("100 Remain St, Anytown OH", "100 Main St, Anytown OH", None),
        ("STATE ROUTE 132, Sample County OH", "1200 State Route 28, Anytown OH", None),
        ("100 Oak Rd, Anytown OH", "100 Main St, Anytown OH", None),
        # two addresses in one field, a label before the address, and number ranges in words
        ("200 Oakwood Rd", "100 Main St and 200 Oakwood Rd", "exact-address"),
        ("200 Oak Rd, Othertown OH", "100 Main St & 200 Oak Rd, Othertown OH", "exact-address"),
        ("200 Oak Rd, Anytown OH", "100 Main St / 200 Oak Rd, Anytown OH", "exact-address"),
        ("200 Oak Rd, Anytown OH", "Sample Portfolio: 100 Main St + 200 Oak Rd, Anytown OH", "exact-address"),
        ("100 Main St, Anytown OH", "100 Main St and 200 Oakwood Rd", "exact-address"),
        ("100 Main St, Anytown OH", "Route 4 Flex - 100 Main St, Anytown OH", "exact-address"),
        ("100 Main St, Anytown OH", "2 Buildings - 100 Main St, Anytown OH", "exact-address"),
        ("Bldg 3 100 Main St, Anytown OH", "100 Main St, Anytown OH", "exact-address"),
        ("200 Main St, Anytown OH", "100 to 300 Main St, Anytown OH", "road-review"),
        ("45 Main St", "30-60 Main St", "road-review"),
        # other spellings of the same road
        ("100 Commerce Way", "100 Commerce Way Ct", "road-review"),
        ("100 Avenue A", "100 Ave A", "exact-address"),
        ("100 North Ave W", "100 W North Ave", "exact-address"),
        ("100 North Street", "100 North St", "exact-address"),
        ("100 Fifth Ave", "100 5th Ave", "exact-address"),
        ("100 Saint Clair Ave", "100 St Clair Ave", "exact-address"),
        ("100 Mount Sample Rd", "100 Mt Sample Rd", "exact-address"),
        ("100 N.W. Main St", "100 NW Main St", "exact-address"),
        ("100 Airport Hwy #3, Anytown OH", "100 Airport Hwy, Anytown OH", "exact-address"),
        ("100 W Dixie Hwy #3, Anytown OH", "100 W Dixie Hwy Suite 5, Anytown OH", "exact-address"),
        ("200 North Bend Rd", "200A S North Bend Rd", "road-review"),
        # "Ct" is a street suffix, not Connecticut, unless it follows a city
        ("100 Main Ct, Columbus OH", "100 Main Ct, Columbus IN", "road-review"),
        ("100 MAIN CT ANYTOWN OH", "100 Main Ct, Anytown OH", "exact-address"),
        ("100 Main St, Anytown CT", "100 Main St, Anytown OH", "road-review"),
        ("100 N Circle Hill St, Anytown OH", "100 N Circle Hill Rd, Anytown OH", "road-review"),
        # the same city name in two states
        ("100 Main St, Columbus, IN 47000", "100 Main St, Columbus, OH 45000", "road-review"),
    ]

    def test_addresses(self):
        for site, deal, want in self.CASES:
            with self.subTest(f"{site} | {deal}"):
                r = run({"deals": [{"address": deal}]}, {"Sample": [cand("A LLC", site)]})["result"]
                got = ("exact-address" if r["pipelineExcluded"] else
                       "road-review" if r["pipelineFlaggedForReview"] else None)
                self.assertEqual(got, want)

    def test_a_deal_name_that_is_an_address_also_matches(self):
        r = run({"deals": [{"name": "100 Main St", "address": ""}]}, {"Sample": [cand("A LLC", "100 Main St, Anytown OH")]})
        self.assertEqual(len(r["result"]["pipelineExcluded"]), 1)

    def test_a_named_counterparty_is_dropped(self):
        r = run({"deals": [{"address": "900 Elm Ave"}]}, {"Sample": [cand("Sample Seller Holdings LLC", "5 Oak Rd")]})
        self.assertEqual(r["result"]["pipelineExcluded"][0]["reason"], "counterparty")


class FailedAgentTests(unittest.TestCase):
    GUARD = {"deals": [{"address": "900 Elm Ave"}]}

    def test_a_finalist_whose_check_failed_is_not_callable(self):
        pulls = {"Sample": [cand("Good LLC", "5 Oak Rd"), cand("Null LLC", "6 Oak Rd"), cand("Throw LLC", "7 Oak Rd")]}
        r = run(self.GUARD, pulls, failVerify=["Null LLC"], throwVerify=["Throw LLC"])["result"]
        self.assertEqual([c["owner"] for c in r["rankedCallList"]], ["Good LLC"])
        self.assertEqual([c["owner"] for c in r["verificationFailed"]], ["Null LLC", "Throw LLC"])

    def test_a_county_that_failed_is_named(self):
        r = run(self.GUARD, {"Good": [cand("Good LLC", "5 Oak Rd")], "Empty": [], "Bad": None})["result"]
        self.assertEqual(r["countiesFailed"], ["Bad"])


if __name__ == "__main__":
    unittest.main()
