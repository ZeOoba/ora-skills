export const meta = {
  name: 'parcel-screen-fanout',
  description: 'Dynamic multi-county fan-out of the ORA county-parcel-screen: fetch the live pipeline guard, pull+score each county in parallel, verify finalists per-candidate, merge into one ranked call-list with pipeline-conflict exclusion. v2 (2026-06-09): adds the Notion Acquisition Pipeline guard + normalized address/owner matching.',
  phases: [
    { title: 'Pipeline Guard', detail: 'fetch live ORA Acquisition Pipeline (bcfe4a03) deal addresses + never-call counterparties' },
    { title: 'Pull & Score', detail: 'one agent per county: discover/pull industrial universe, exclude, calibrate auditor-to-market, score 0-100' },
    { title: 'Verify Finalists', detail: 'per-finalist: occupant check, archived-listing check, SOS principal lookup, pre-mortem' },
    { title: 'Merge & Rank', detail: 'pipeline-conflict exclude (exact-address + counterparty hard-drop; same-street flag-for-review), call-order doctrine' },
  ],
}

// -------------------------------------------------------------------------
// INVOCATION
//   Workflow({ scriptPath: ".../workflows/parcel-screen-fanout.js",
//              args: { market: "Maryland",
//                      counties: ["Anne Arundel MD", "Howard MD", "Baltimore Co MD"],
//                      topN: 10 } })
//   args may also be a bare string[] of counties.
//   Optional args.pipelineGuard = { deals:[{name,address}], counterparties:[...] }
//     supplies the exclusion list directly and SKIPS the Phase-0 Notion fetch.
//   Optional args.allowEmptyPipeline = true: only when the pipeline really has no deals. Otherwise an
//     empty or unreadable deal list STOPS the run (2027-01-01); it used to return an unscreened list.
//   args.neverCallNames (string[]) = the counterparty FLOOR — REQUIRED. Load it
//     before invoking from the CANONICAL ABSOLUTE PATH (2026-09-18; this tracked
//     file deliberately carries no deal counterparty names, 2026-06-11):
//       C:\Users\Owner\.claude\skills\county-parcel-screen\data\pipeline-guard.local.json
//     NEVER from a path relative to whichever copy of the skill is executing —
//     the file is untracked and absent from both the ora-skills repo checkout
//     and the AppData plugin bundle. Omitting it now THROWS; it used to degrade.
//
// PIPELINE GUARD (v2): the Notion Acquisition Pipeline Tracker (bcfe4a03) is
//   DEAL-level, not parcel-level — there is no parcel-ID to join on. So the
//   guard matches each finalist's site address / owner against the live deal
//   addresses + known never-call seller counterparties:
//     - exact-address match  -> HARD DROP (it's an asset we're already on)
//     - counterparty name     -> HARD DROP (never cold-call a live seller)
//     - same-street near-match-> KEEP but flag ROAD-REVIEW (the same-road lesson:
//                                a shared road is not proof of the same asset)
//
// OUTPUT: structured ranked call-list (JSON). Workbook delivery (skill step 9,
//   ORA-style xlsx) is intentionally LEFT to a main-context follow-up using the
//   xlsx skill + recalc.py — a subagent must not ship a financial-style
//   deliverable without that QC gate.
// -------------------------------------------------------------------------

const SKILL = 'C:/Users/Owner/.claude/skills/county-parcel-screen/SKILL.md'
const PY = 'C:/Users/Owner/AppData/Local/Programs/Python/Python313/python.exe'
const PIPELINE_DB = '46c8a5c68b374c53a10d0f55c97613e5' // Acquisition Pipeline Tracker (data source bcfe4a03-7e61-4ac1-a0bb-c44174fa138b)

// args may arrive as an object, a JSON string, a bare array, or a comma-list — coerce defensively.
let raw = args
if (typeof raw === 'string') {
  try { raw = JSON.parse(raw) }
  catch (e) { raw = { counties: raw.split(',').map((s) => s.trim()).filter(Boolean) } }
}
const cfg = Array.isArray(raw) ? { counties: raw } : (raw || {})
const counties = cfg.counties || []
const market = cfg.market || 'Cincinnati'
const topN = cfg.topN || 10
log(`parcel-screen-fanout v2 args → market=${market} · counties=[${counties.join(', ')}] · topN=${topN}`)
if (!counties.length) {
  throw new Error('Provide args.counties (string[]) or JSON string. Received args=' + JSON.stringify(args))
}

// ---- never-call floor ----
// Never-call floor is SUPPLIED via args.neverCallNames. The invoking session loads it
// from the CANONICAL ABSOLUTE PATH (counterparty names never live in this tracked file;
// externalized 2026-06-11):
//   C:\Users\Owner\.claude\skills\county-parcel-screen\data\pipeline-guard.local.json
// FAIL-LOUD since 2026-09-18: an omitted floor used to degrade to ORA-self-only with a
// warning. The same degraded-fallback shape in institutional_owners.py is what let the
// 2026-09-18 Jackson MO ring screen ship a call list screened on ORA-self patterns only.
// A degraded floor is no longer an allowed run mode here either — throw instead.
const GUARD_PATH =
  'C:\\Users\\Owner\\.claude\\skills\\county-parcel-screen\\data\\pipeline-guard.local.json'
const STOP_HINT =
  'Load never_call_names from ' + GUARD_PATH + ' (absolute path — NOT relative to ' +
  'whichever copy of this skill is executing; it is absent from the repo checkout and ' +
  'the plugin bundle) and pass it as args.neverCallNames. Record the guard path, UTC ' +
  'mtime and BOTH entry counts (never_call_names and never_call_patterns) in the ' +
  'deliverable. Degraded screening was removed 2026-09-18.'
if (!cfg.neverCallNames || !cfg.neverCallNames.length) {
  throw new Error(
    'STOP: args.neverCallNames not supplied — the never-call counterparty floor is ' +
    'UNAVAILABLE, so no call list may be produced. ' + STOP_HINT)
}
// The floor must come FROM THE GUARD FILE, never from the removed ORA-self pair.
// Mirrors the regression in test-pipeline-match.mjs so the production path is held
// to the same bar as the test harness.
if (cfg.neverCallNames.length <= 2
    && cfg.neverCallNames.every((n) => ['OXFORD', 'GOLDBERG'].includes(String(n).toUpperCase()))) {
  throw new Error(
    'STOP: args.neverCallNames is the degraded ORA-self pair — the removed fallback ' +
    'has returned, so this run would screen no counterparty at all. ' + STOP_HINT)
}
const NEVER_CALL_NAMES = cfg.neverCallNames

// >>> matcher (pure; the tests run this block from this file, so there is no second copy to keep in sync)
function norm(s) {
  return String(s || '').toUpperCase().replace(/[^A-Z0-9 ]/g, ' ').replace(/\s+/g, ' ').trim()
}
const SUFFIX = { STREET: 'ST', ROAD: 'RD', DRIVE: 'DR', AVENUE: 'AVE', AV: 'AVE', PARKWAY: 'PKWY', BOULEVARD: 'BLVD',
  HIGHWAY: 'HWY', COURT: 'CT', LANE: 'LN', CIRCLE: 'CIR', TRAIL: 'TRL', TERRACE: 'TER', PLACE: 'PL', SQUARE: 'SQ' }
const DIRECTION = { NORTH: 'N', SOUTH: 'S', EAST: 'E', WEST: 'W', NORTHEAST: 'NE', NORTHWEST: 'NW', SOUTHEAST: 'SE', SOUTHWEST: 'SW' }
const SPELLING = { SAINT: 'ST', MOUNT: 'MT', FORT: 'FT', FIRST: '1ST', SECOND: '2ND', THIRD: '3RD', FOURTH: '4TH', FIFTH: '5TH',
  SIXTH: '6TH', SEVENTH: '7TH', EIGHTH: '8TH', NINTH: '9TH', TENTH: '10TH' }
const DIRS = new Set(Object.values(DIRECTION))
const SUFFIXES = new Set([...Object.values(SUFFIX), 'PIKE', 'WAY', 'LOOP', 'RUN'])
const STATES = new Set(('AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ' +
  'ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY').split(' '))
const HOUSE = '\\d+[A-Z]?(?![A-Z0-9])'

// One street segment -> { nums, road, base, suffix, city }, or null when it names no road.
// nums are [low, high] pairs; base is the road without direction or suffix.
function parseSegment(seg) {
  let s = String(seg || '').toUpperCase().replace(/[‐-―]/g, '-')
    .replace(/(\d)\s+(?:TO|THROUGH|THRU)\s+(?=\d)/g, '$1-')
    .replace(/#\s*\w+/g, ' ')
    .replace(/\b(?:BLDG|BUILDING|UNIT|SUITE|STE|LOT|PARCEL)\.?\s*#?\s*\w+\s+(?=\d)/g, ' ') // "Bldg 3 100 Main St"
  if (/^\s*\d+\s+(?:BUILDINGS|BLDGS|PROPERTIES|PARCELS|UNITS|LOTS|ACRES|SUITES)\b/.test(s)) return null
  // a deal name can precede the address ("Sample Park - 100 Main St"): start at the first house number
  const at = s.search(new RegExp('(?<![A-Z0-9])' + HOUSE + '[\\s\\-&/]*(?:AND\\s+)?(?:\\d|[A-Z])'))
  const route = s.search(/\b(?:STATE|US|U\.S\.|COUNTY|SR|CR|ROUTE|RT|HWY|HIGHWAY|INTERSTATE)\b/)
  if (at > 0 && !(route >= 0 && route < at)) s = s.slice(at)
  const nums = []
  const lead = s.match(new RegExp('^\\s*(' + HOUSE + '(?:\\s*(?:-|&|/|\\bAND\\b)\\s*' + HOUSE + ')*)\\s*'))
  if (lead) {
    for (const part of lead[1].split(/&|\/|\bAND\b/)) {
      const ends = part.split('-').map((x) => parseInt(x, 10)).filter((n) => !Number.isNaN(n))
      if (!ends.length) continue
      // "100-10" is shorthand for 100-110 in some records; read only an increasing pair as a range
      if (ends.length === 2 && ends[1] > ends[0]) nums.push([ends[0], ends[1]])
      else ends.forEach((n) => nums.push([n, n]))
    }
    s = s.slice(lead[0].length)
  }
  s = norm(s).replace(/^(?:1 2|1 4|3 4) /, '').replace(/\b([NS]) ([EW])\b(?= \w)/g, '$1$2') // "100 1/2 Main St", "N.W. Main St"
  s = s.replace(/\b(?:STATE ROUTE|STATE RTE?|STATE ROAD|STATE HIGHWAY|STATE HWY|ST RTE?|S R) (?=\d)/g, 'SR ')
    .replace(/\b(?:U S|US) (?:ROUTE |RTE? |HIGHWAY |HWY )?(?=\d)/g, 'US ')
    .replace(/\b(?:COUNTY ROAD|COUNTY RD|CO RD|C R) (?=\d)/g, 'CR ')
    .replace(/\b(?:ROUTE|RTE?|HIGHWAY|HWY) (?=\d)/g, 'SR ')
  s = s.replace(/\b[A-Z]{2} \d{5}( \d{4})?\b.*$/, '').replace(/\b\d{5}\b/g, ' ').replace(/\s+/g, ' ').trim()
  let t = s.split(' ').filter(Boolean).map((w) => DIRECTION[w] || SPELLING[w] || w)
  let road, rest
  const num = t.findIndex((w, i) => ['SR', 'US', 'CR', 'INTERSTATE'].includes(w) && /^\d/.test(t[i + 1] || ''))
  // the suffix is the LAST suffix word of an unbroken run ("PARK PLACE DR"), never the first word
  let end = t.findIndex((w, i) => i > 0 && SUFFIXES.has(SUFFIX[w] || w))
  // "N CIRCLE HILL ST": after a lone direction, a suffix word may be part of the name; take the later suffix
  if (end === 1 && DIRS.has(t[0])) {
    const later = t.findIndex((w, i) => i > 1 && i < 5 && SUFFIXES.has(SUFFIX[w] || w))
    if (later > 0) end = later
  }
  while (end > 0 && SUFFIXES.has(SUFFIX[t[end + 1]] || t[end + 1])) end++
  if (num >= 0 && (end < 0 || num < end)) { road = t.slice(num, num + 2); rest = t.slice(num + 2); end = -1 }
  else if (end > 0) { road = t.slice(0, end + 1); rest = t.slice(end + 1) }
  else { road = t; rest = [] }
  if (!road.length || !/[A-Z0-9]/.test(road.join(''))) return null
  const suffix = end > 0 ? SUFFIX[road[road.length - 1]] || road[road.length - 1] : ''
  let core = suffix ? road.slice(0, -1) : road.slice()
  const dirs = []
  if (core.length > 1 && DIRS.has(core[0])) dirs.push(core.shift())
  if (rest.length && DIRS.has(rest[0])) dirs.push(rest.shift())
  return { nums, base: core.map((w) => SUFFIX[w] || w).join(' '), suffix, dir: dirs.join(' '), city: cityOf(rest.join(' ')), state: stateOf(seg) }
}
function stateOf(text) {
  const m = norm(text).match(/(?:^| )([A-Z]{2})(?: \d{5}(?: \d{4})?)?$/)
  if (!m || !STATES.has(m[1])) return ''
  // "100 MAIN CT": Court, unless another street suffix or a zip shows that a city came before it
  if (m[1] === 'CT' && !/\d{5}/.test(m[0]) && /\d/.test(text) &&
      !norm(text).split(' ').slice(1, -1).some((w) => SUFFIXES.has(SUFFIX[w] || w))) return ''
  return m[1]
}
// "100 Main St and 200 Oak Rd" is two addresses; "100 and 102 Main St" is one. A new address starts where a
// connector is followed by a house number and the text before it already names something.
function splitAddresses(text) {
  const parts = []
  for (const piece of String(text || '').split(new RegExp('\\s*(?:&|\\+|/|:|\\band\\b|\\s[-‐-―]\\s)\\s*(?=' + HOUSE + '[\\s&/,-]+\\S)', 'i'))) {
    const prev = parts[parts.length - 1]
    if (prev !== undefined && !/\d\s*[A-Z]{2,}|[A-Z]{3,}/i.test(prev)) parts[parts.length - 1] = prev + ' & ' + piece
    else parts.push(piece)
  }
  return parts
}
function cityOf(text) {
  return norm(text).replace(/\b(?:SUITE|STE|UNIT|BLDG|BUILDING|FLOOR|FL|LOT|APT) \w+/g, ' ')
    .replace(/\b[A-Z]{2}(?: \d{5}(?: \d{4})?)?$/, ' ').replace(/\b\d+\b/g, ' ').replace(/\s+/g, ' ').trim()
}
// Every street address in a field. "100, 102 and 104 Main St; 5 Oak Rd, Anytown OH" -> three numbers on Main, one on Oak.
function parseAddresses(text) {
  const out = []
  for (const block of String(text || '').split(/[;\n|]+/)) {
    let pending = []
    for (const seg of block.split(',').flatMap(splitAddresses)) {
      if (new RegExp('^\\s*(?:AND\\s+)?' + HOUSE + '(?:\\s*-\\s*' + HOUSE + ')?\\s*$', 'i').test(seg) && !/^\s*\d{5}\s*$/.test(seg)) {
        pending.push(seg.replace(/^\s*and\s+/i, '')); continue
      }
      const hasNumber = new RegExp('(?<![A-Z0-9])' + HOUSE + '\\s*[\\s&/-]\\s*\\S', 'i').test(seg)
      const p = parseSegment(seg.replace(/^\s*and\s+/i, ''))
      const isStreet = p && (p.nums.length || p.suffix || /^(?:SR|US|CR|INTERSTATE) \d/.test(p.base))
      if (isStreet && (!out.length || p.nums.length || !out[out.length - 1].block || out[out.length - 1].block !== block)) {
        for (const x of pending) p.nums.push(...(parseSegment(x + ' X ST') || { nums: [] }).nums)
        pending = []
        out.push({ ...p, block })
      } else if (out.length && out[out.length - 1].block === block && !out[out.length - 1].city && !hasNumber) {
        out[out.length - 1].city = cityOf(seg)
      }
      if (out.length && out[out.length - 1].block === block && !out[out.length - 1].state) out[out.length - 1].state = stateOf(seg)
    }
  }
  const last = [...out].reverse().find((p) => p.city)
  const lastState = [...out].reverse().find((p) => p.state)
  return out.map((p) => ({ ...p, city: p.city || (last ? last.city : ''), state: p.state || (lastState ? lastState.state : '') }))
}
function sameNumber(a, b) {
  return a.nums.some(([lo, hi]) => b.nums.some(([l, h]) => lo <= h && l <= hi))
}
// Sure enough to drop: the same number, or one inside a short range on the same side of the street. A number
// inside a long range, or on the other side, may be somebody else's building.
function sureNumber(a, b) {
  return a.nums.some(([lo, hi]) => b.nums.some(([l, h]) => {
    if (lo === l || hi === h) return true
    const [out1, out2, in1] = h - l >= hi - lo ? [l, h, lo] : [lo, hi, l]
    return in1 >= out1 && in1 <= out2 && out2 - out1 <= 40 && in1 % 2 === out1 % 2
  }))
}
// 'exact-address' needs the same house number, road, direction and suffix, and no conflicting city.
// Anything close is 'road-review': it stays on the list, flagged, because a wrong hard drop is invisible.
function compareAddress(a, b) {
  if (!a.base || a.base !== b.base) {
    const [short, long] = a.base.length < b.base.length ? [a, b] : [b, a]
    // a road with no suffix can carry the city with it ("BROADWAY ANYTOWN")
    if (a.suffix && b.suffix || !short.base || !(long.base + ' ').startsWith(short.base + ' ')) return null
    return sameNumber(a, b) ? 'road-review' : null
  }
  const cityConflict = (a.city && b.city && a.city !== b.city) || (a.state && b.state && a.state !== b.state)
  const sameRoad = a.suffix === b.suffix && a.dir === b.dir
  if (sameNumber(a, b)) return sameRoad && !cityConflict && sureNumber(a, b) ? 'exact-address' : 'road-review'
  return a.suffix === b.suffix && !cityConflict ? 'road-review' : null
}
function dealAddresses(d) {
  return [...parseAddresses(d.address), ...parseAddresses(d.name).filter((p) => p.nums.length)]
}
// Backstop for a field the parser misreads: when one address contains the other word for word, or the deal text
// holds the candidate's house number and road name, the candidate is flagged, never called unflagged.
function looksAlike(siteAddress, site, d) {
  const deal = ' ' + norm(d.address) + ' ', own = ' ' + norm(siteAddress) + ' '
  if (deal.trim().length >= 8 && own.trim().length >= 8 && (deal.includes(own) || own.includes(deal))) return true
  const words = new Set(norm((d.address || '') + ' ' + (d.name || '')).split(' ').map((w) => DIRECTION[w] || SPELLING[w] || SUFFIX[w] || w))
  for (const w of [...words]) if (/^\d+[A-Z]$/.test(w)) words.add(w.slice(0, -1))
  return site.some((q) => q.base.length >= 3 && q.nums.some(([lo, hi]) => words.has(String(lo)) || words.has(String(hi))) &&
    q.base.split(' ').every((w) => words.has(w)))
}
// returns 'counterparty' | 'exact-address' | 'road-review' | null
function pipelineMatch(c, guard) {
  const owner = norm(c.owner)
  if ((guard.counterparties || []).some((n) => n && owner.includes(norm(n)) && norm(n).length >= 3)) return 'counterparty'
  const site = parseAddresses(c.siteAddress)
  let found = null
  for (const d of (guard.deals || [])) {
    for (const p of dealAddresses(d)) {
      for (const q of site) {
        const m = compareAddress(q, p)
        if (m === 'exact-address') return m
        found = found || m
      }
    }
    if (!found && looksAlike(c.siteAddress, site, d)) found = 'road-review'
  }
  return found
}
// <<< matcher

// ---- Phase 0: pipeline guard (fetch live, or take it from args) ----
// Awaited before any county work: without the live deal list no call list may be produced, so a failed
// fetch STOPS the run here instead of ranking owners against an empty list.
phase('Pipeline Guard')
const rawGuard = cfg.pipelineGuard
  ? cfg.pipelineGuard
  : await agent(
    `Fetch the ORA Acquisition Pipeline Tracker from Notion (database ${PIPELINE_DB}, data source bcfe4a03-7e61-4ac1-a0bb-c44174fa138b). ` +
    `Use the Notion MCP (search ToolSearch for "notion fetch"/"notion search"). Return EVERY deal row's Deal Name + Address field across ALL stages (sourcing, under contract, dead — all of them), and any seller / counterparty entity or family surnames ORA must never cold-call that appear in the deals or their notes. ` +
    `This list excludes/flags parcels already in ORA's pipeline from an off-market call list — completeness matters more than precision.`,
    {
      label: 'pipeline-guard',
      phase: 'Pipeline Guard',
      schema: {
        type: 'object',
        required: ['deals'],
        properties: {
          deals: {
            type: 'array',
            items: {
              type: 'object',
              required: ['address'],
              properties: { name: { type: 'string' }, address: { type: 'string' } },
            },
          },
          counterparties: { type: 'array', items: { type: 'string' } },
        },
      },
    },
  ).catch((e) => { log(`pipeline guard fetch failed: ${e.message}`); return null })
if (!rawGuard || !Array.isArray(rawGuard.deals)) {
  throw new Error('STOP: the live pipeline deal list did not load, so no call list may be produced. ' +
    'Re-run, or pass args.pipelineGuard = { deals: [{ name, address }], counterparties: [...] }.')
}
const guard = {
  deals: rawGuard.deals.filter(Boolean),
  counterparties: [...new Set([...NEVER_CALL_NAMES, ...(rawGuard.counterparties || [])])],
}
// A deal with no readable street address cannot be matched, so it is reported by name.
const unmatchable = guard.deals.filter((d) => !dealAddresses(d).length)
if (unmatchable.length === guard.deals.length && !(cfg.allowEmptyPipeline === true && !guard.deals.length)) {
  throw new Error(`STOP: the pipeline deal list has no usable address (${guard.deals.length} deals), so no call ` +
    'list may be produced. If the pipeline really is empty, pass args.allowEmptyPipeline = true.')
}
log(`pipeline guard (${cfg.pipelineGuard ? 'from args' : 'phase-0 fetch'}): ${guard.deals.length} deals ` +
  `(${unmatchable.length} without a usable address) · ${guard.counterparties.length} counterparties`)

const CANDIDATE_SCHEMA = {
  type: 'object',
  required: ['factor', 'candidates'],
  properties: {
    factor: { type: 'number', description: 'derived auditor-to-market calibration factor' },
    n: { type: 'number', description: 'sample size behind the calibration factor' },
    caveats: { type: 'string', description: 'data gaps / honest rescale notes (e.g. no public SF → pre-SF 0-75 scale)' },
    candidates: {
      type: 'array',
      items: {
        type: 'object',
        required: ['owner', 'siteAddress', 'score', 'callBucket'],
        properties: {
          parcelId: { type: 'string' },
          owner: { type: 'string' },
          siteAddress: { type: 'string' },
          mailAddress: { type: 'string' },
          buildingSF: { type: 'number' },
          score: { type: 'number' },
          scoreBreakdown: { type: 'string', description: 'product/size/hold/basis/entity/absentee/multiparcel point split' },
          callBucket: { type: 'string', enum: ['estate', 'delinquent-entity', 'seller-in-motion', 'absentee', 'long-hold'] },
          flags: { type: 'string' },
        },
      },
    },
  },
}

const VERDICT_SCHEMA = {
  type: 'object',
  required: ['disqualified', 'preMortem'],
  properties: {
    disqualified: { type: 'boolean', description: 'true if occupant/use check kills it (auto-use, policy-blocked, Class A, non-industrial)' },
    occupantUse: { type: 'string' },
    listingSignal: { type: 'string', description: 'archived/delisted listing = motivated-seller signal' },
    principal: { type: 'string', description: 'entity principal per state SOS, if found' },
    preMortem: { type: 'string', description: 'single most likely reason this fails ORA underwriting' },
    recordedMortgage: { type: 'string', description: 'v1.5: most recent recorded mortgage/deed of trust — recording date, lender, lender type; "not found" or "recorder not browsable" if so' },
    maturityWindow: { type: 'boolean', description: 'v1.5: true if recording date + 5/7/10 yrs [est] ends within 24 months, or a 2016-2021 origination is inside its likely term' },
    saleLeasebackCandidate: { type: 'boolean', description: 'v1.5: true if the building is owner-occupied by an operating business' },
  },
}

phase('Pull & Score')
const perCounty = await pipeline(
  counties,
  // Stage 1 — pull + score one county (heavy; runs in the python sandbox)
  (county) => agent(
    `You are running the ORA county-parcel-screen for ONE county: ${county} (market: ${market}).\n` +
    `Read and follow ${SKILL} EXACTLY, steps 1-7: discover sources (use references/county-endpoints.md if this county is already mapped), pull the industrial universe, exclude (gov/exempt, institutional owners, ORA affiliates, parcels already in Notion pipeline bcfe4a03), calibrate auditor-to-market EMPIRICALLY (never guess), fix the hold score (nominal transfers are not purchases), and score 0-100.\n` +
    `Use the full python path ${PY}. Apply the CORRECTED estate-signal regex from references/market-status.md (canonical: outputs/fx/estate_v2.py) — never bare \\bESTATE\\b or \\bTR\\b. Save raw JSON before processing.\n` +
    `Return the top ${topN} A/B-tier candidates with full score breakdown, the derived auditor-to-market factor + its n, and any data-gap caveats. If the county publishes no commercial SF, rescale honestly and say so.`,
    { label: `pull:${county}`, phase: 'Pull & Score', schema: CANDIDATE_SCHEMA },
  ),
  // Stage 2 — verify this county's finalists, each in its own agent (no barrier vs other counties)
  (scored, county) => {
    if (!scored || !Array.isArray(scored.candidates)) return null // reported in countiesFailed
    if (!scored.candidates.length) return { county, factor: scored.factor, caveats: scored.caveats, finalists: [] }
    return parallel(scored.candidates.map((c) => () =>
      agent(
        `Verify this off-market industrial acquisition candidate before anyone calls (skill step 8): ${JSON.stringify(c)}.\n` +
        `Do an occupant web check (flag auto-use / policy-blocked tenancy), an archived/delisted listing check (motivated-seller signal), and identify the entity principal via the state SOS. Attach a one-line pre-mortem: the single most likely reason this fails ORA underwriting.\n` +
        `Finalist loan-maturity check (skill v1.5 step 8): look up the most recent recorded mortgage on the county recorder's public index for THIS parcel only (honor robots.txt and terms; if the recorder bars scripted access, report "recorder not browsable" — never work around it). Estimate maturity as recording date + 5/7/10 years [est]; set maturityWindow and saleLeasebackCandidate per the schema.`,
        { label: `verify:${county}:${c.parcelId || c.owner}`, phase: 'Verify Finalists', schema: VERDICT_SCHEMA },
      ).catch(() => null).then((v) => ({ ...c, county, verification: v || null })),
    )).then((verified) => ({
      county, factor: scored.factor, caveats: scored.caveats, finalists: verified.filter(Boolean),
    }))
  },
)

phase('Merge & Rank')
// v1.5: MATURITY-WINDOW finalists sit after delinquent entity owners, before sellers-in-motion.
const callOrder = { estate: 0, 'delinquent-entity': 1, 'maturity-window': 2, 'seller-in-motion': 3, absentee: 4, 'long-hold': 5 }
const effectiveBucket = (c) =>
  c.verification && c.verification.maturityWindow && !['estate', 'delinquent-entity'].includes(c.callBucket)
    ? 'maturity-window'
    : c.callBucket
const countiesFailed = counties.filter((c, i) => !perCounty[i])
const all = perCounty.filter(Boolean).flatMap((r) => r.finalists || [])
const tagged = all.map((c) => ({ ...c, pipelineMatch: pipelineMatch(c, guard) }))

const isHardDrop = (c) =>
  c.pipelineMatch === 'exact-address' ||
  c.pipelineMatch === 'counterparty' ||
  (c.verification && c.verification.disqualified)

// Skill step 8: nobody is called before the finalist check, so one whose check failed is listed apart.
const verificationFailed = tagged.filter((c) => !isHardDrop(c) && !c.verification)

const ranked = tagged
  .filter((c) => !isHardDrop(c) && c.verification)
  .map((c) => c.pipelineMatch === 'road-review'
    ? { ...c, pipelineConflict: 'ROAD-REVIEW — same street as a live ORA pipeline deal; confirm it is NOT the same asset/seller before any call' }
    : c)
  .sort((a, b) =>
    ((callOrder[effectiveBucket(a)] ?? 9) - (callOrder[effectiveBucket(b)] ?? 9)) ||
    ((b.score || 0) - (a.score || 0)),
  )

log(`${counties.length} counties → ${all.length} finalists → ${ranked.length} callable ` +
  `(dropped ${tagged.filter(isHardDrop).length}; ${ranked.filter((c) => c.pipelineConflict).length} flagged road-review; ` +
  `${verificationFailed.length} not verified)` +
  (countiesFailed.length ? ` · COUNTIES FAILED: ${countiesFailed.join(', ')}` : ''))

return {
  market,
  counties,
  generated: 'parcel-screen-fanout v2',
  guardSource: cfg.pipelineGuard ? 'args' : 'phase-0 notion fetch',
  pipelineDealsLoaded: guard.deals.length,
  pipelineDealsNotMatchable: unmatchable.map((d) => d.name || d.address || '(blank row)'),
  countiesFailed,
  calibration: perCounty.filter(Boolean).map((r) => ({ county: r.county, factor: r.factor, caveats: r.caveats })),
  rankedCallList: ranked,
  verificationFailed: verificationFailed.map((c) => ({ ...c, note: 'NOT VERIFIED: the finalist check failed; do not call until it is re-run' })),
  pipelineFlaggedForReview: ranked.filter((c) => c.pipelineConflict)
    .map((c) => ({ owner: c.owner, siteAddress: c.siteAddress, note: c.pipelineConflict })),
  pipelineExcluded: tagged.filter((c) => c.pipelineMatch === 'exact-address' || c.pipelineMatch === 'counterparty')
    .map((c) => ({ owner: c.owner, siteAddress: c.siteAddress, reason: c.pipelineMatch })),
  disqualifiedAtVerify: tagged.filter((c) => c.verification && c.verification.disqualified)
    .map((c) => ({ owner: c.owner, reason: c.verification.preMortem })),
}
