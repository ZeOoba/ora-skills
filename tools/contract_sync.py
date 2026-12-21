#!/usr/bin/env python3
"""contract_sync.py - the ORA shared cross-repo contract (v1): build, stamp, check, sync.

WHY (2026-12-17 cross-repo review, item 5): ora-skills, oxford-command-center and ora-pm each
restate the same few facts (target-market clusters, frozen county labels, the ratified governor
constants, the property-crosswalk systems) and nothing fails when one copy moves. This file owns
ONE public-safe contract, stamped by hash, and the checks that compare copies.

OWNER: ora-skills (it owns target-markets.json). Copies live, byte-identical, at
`contracts/` in oxford-command-center and ora-pm; `sync-to` writes them, `check --against` proves it.

WHAT THE CONTRACT HOLDS (public-safe, all of it already public in these repos):
  clusters       market + state + status, DERIVED from target-markets.json (never hand-kept)
  county_labels  the frozen county-sales-monitor labels (renaming one duplicates every Notion row)
  governors      READ-ONLY MIRRORS of the ratified constants, for comparison only. This tool and
                 its checks never write a governor constant (Invariant 4); the oxford-command-center
                 check asserts the mirror equals its RATIFIED_GOVERNORS.
  crosswalk      the entity_xref shape + allowed systems. Real ids never appear here: they live in
                 ~/.ora-private/contract/crosswalk.local.json (never committed). The crosswalk OWNER
                 is oxford-command-center (server/warehouse/entity-xref.ts); this contract only
                 pins the shape so a second crosswalk is never built.

SUBCOMMANDS (all stdlib, exit 0 ok / 1 drift / 2 usage):
  build [--version X.Y.Z]            regenerate the contract from target-markets.json, then restamp
  stamp                              rewrite the .sha256 stamp for the current contract file
  check [--root DIR] [--against DIR ...] [--base REF]
                                     schema + stamp + clusters == target-markets.json (+ version
                                     bump vs --base, + byte-identical to each --against root)
  sync-to DIR ...                    copy contract, schema, stamp and example into each DIR/contracts
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONTRACT_REL = 'contracts/ora-shared.contract.json'
SCHEMA_REL = 'contracts/ora-shared.contract.schema.json'
STAMP_REL = 'contracts/ora-shared.contract.sha256'
EXAMPLE_REL = 'contracts/crosswalk.example.json'
SHARED_FILES = (CONTRACT_REL, SCHEMA_REL, STAMP_REL, EXAMPLE_REL)
TARGET_MARKETS_REL = 'target-markets.json'
SEMVER = re.compile(r'^\d+\.\d+\.\d+$')

# Frozen county-sales-monitor labels (ora-county-sales-monitor src/counties/*.ts, src/index.ts).
# The label is part of that repo's upsert key: NEVER rename. Adding one is a version bump here.
LIVE_COUNTY_LABELS = [
    'Franklin', 'Hamilton', 'Baltimore County', 'Cook', 'Polk',
    'Marion IN', 'Hamilton IN', 'Boone IN', 'Hendricks IN', 'Johnson IN', 'Hancock IN',
]
STATIC_TIER_C_COUNTY_LABELS = ['Warren', 'Johnson', 'Platte', 'Kent']

# MIRRORS of oxford-command-center src/contracts/governor-constants.ts RATIFIED_GOVERNORS.
# Comparison only. Changing a number here never changes a governor: that needs Gabriel's permission
# and happens in the Brain, after which the Brain check fails until this mirror is re-ratified.
GOVERNOR_MIRRORS = {
    'mirror_only': True,
    'dscr_floor': 1.25,
    'aggregate_ltv_ceiling': 0.40,
    'per_property_ltv_ceiling': 0.65,
}

CROSSWALK = {
    'owner_repo': 'oxford-command-center',
    'owner_module': 'server/warehouse/entity-xref.ts',
    'private_path': '~/.ora-private/contract/crosswalk.local.json',
    'entity_types': ['property', 'unit', 'tenant', 'lease'],
    'match_methods': ['exact_id', 'exact_address', 'identity_key', 'manual', 'ambiguous'],
    'systems_active': ['workbook', 'lease_market'],
    'systems_reserved': ['ora_pm', 'notion', 'warehouse', 'yardi', 'appfolio', 'rentmanager', 'quickbooks', 'hubspot'],
    'unmapped_issue_kind': 'contract-crosswalk-unmapped',
}


# ---------------------------------------------------------------------------
# Hashing: LF-normalised so Windows autocrlf checkouts and Linux CI agree.
# ---------------------------------------------------------------------------
def normalized_bytes(raw: bytes) -> bytes:
    return raw.replace(b'\r\n', b'\n')


def contract_hash(raw: bytes) -> str:
    return hashlib.sha256(normalized_bytes(raw)).hexdigest()


def read_stamp(text: str) -> str:
    """First whitespace token of the stamp file."""
    parts = text.split()
    return parts[0] if parts else ''


# ---------------------------------------------------------------------------
# Minimal JSON-Schema subset (stdlib only): type, required, properties, items, enum, const,
# additionalProperties:false, minItems, minLength, pattern, minimum, maximum.
# ---------------------------------------------------------------------------
_TYPES = {'object': dict, 'array': list, 'string': str, 'boolean': bool,
          'number': (int, float), 'integer': (int, float)}

# The same validator is implemented in TypeScript (oxford-command-center) and JavaScript (ora-pm).
# The three MUST agree on every input (2026-12-17 independent review): JS semantics are the reference.
#   - integer accepts 1.0 (Number.isInteger); number rejects NaN/Infinity (not valid JSON anyway)
#   - a pattern's trailing `$` means end-of-string only (Python's `$` also matches before a final \n)
#   - `\d` is ASCII-only (re.ASCII); minLength counts UTF-16 code units
#   - const / enum / uniqueItems compare canonical JSON (1 == 1.0, but True != 1)


def _canon(v) -> str:
    def norm(x):
        if isinstance(x, bool) or x is None or isinstance(x, str):
            return x
        if isinstance(x, float) and x.is_integer():
            return int(x)
        if isinstance(x, list):
            return [norm(i) for i in x]
        if isinstance(x, dict):
            return {k: norm(i) for k, i in x.items()}
        return x
    return json.dumps(norm(v), sort_keys=True, ensure_ascii=True, allow_nan=False)


def _type_ok(value, name: str) -> bool:
    if name in ('number', 'integer'):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return False
        if isinstance(value, float) and not (value == value and abs(value) != float('inf')):
            return False
        return name == 'number' or float(value).is_integer()
    return isinstance(value, _TYPES[name])


def _js_pattern(pattern: str) -> str:
    return pattern[:-1] + r'\Z' if pattern.endswith('$') and not pattern.endswith('\\$') else pattern


def validate(value, schema: dict, path: str = '$') -> list[str]:
    errs: list[str] = []
    t = schema.get('type')
    if t and not _type_ok(value, t):
        return [f'{path}: expected {t}, got {type(value).__name__}']
    if 'const' in schema and _canon(value) != _canon(schema['const']):
        errs.append(f'{path}: must equal {schema["const"]!r}, got {value!r}')
    if 'enum' in schema and not any(_canon(e) == _canon(value) for e in schema['enum']):
        errs.append(f'{path}: {value!r} not in {schema["enum"]!r}')
    if isinstance(value, str):
        if len(value.encode('utf-16-le', 'surrogatepass')) // 2 < schema.get('minLength', 0):
            errs.append(f'{path}: shorter than {schema["minLength"]}')
        if 'pattern' in schema and not re.search(_js_pattern(schema['pattern']), value, re.ASCII):
            errs.append(f'{path}: {value!r} does not match {schema["pattern"]!r}')
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if 'minimum' in schema and value < schema['minimum']:
            errs.append(f'{path}: {value} < minimum {schema["minimum"]}')
        if 'maximum' in schema and value > schema['maximum']:
            errs.append(f'{path}: {value} > maximum {schema["maximum"]}')
    if isinstance(value, dict):
        props = schema.get('properties', {})
        for req in schema.get('required', []):
            if req not in value:
                errs.append(f'{path}: missing required {req!r}')
        if schema.get('additionalProperties') is False:
            for k in value:
                if k not in props:
                    errs.append(f'{path}: unexpected key {k!r}')
        for k, sub in props.items():
            if k in value:
                errs.extend(validate(value[k], sub, f'{path}.{k}'))
    if isinstance(value, list):
        if len(value) < schema.get('minItems', 0):
            errs.append(f'{path}: fewer than {schema["minItems"]} items')
        if schema.get('uniqueItems') and len({_canon(v) for v in value}) != len(value):
            errs.append(f'{path}: items are not unique')
        if 'items' in schema:
            for i, item in enumerate(value):
                errs.extend(validate(item, schema['items'], f'{path}[{i}]'))
    return errs


# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------
def clusters_from_target_markets(tm: dict) -> list[dict]:
    return [{'market': c['market'], 'state': c['state'], 'status': c['status']} for c in tm['clusters']]


def build_contract(tm: dict, version: str, updated: str) -> dict:
    return {
        'contract_version': version,
        'updated': updated,
        'owner_repo': 'ora-skills',
        'target_markets_version': str(tm['version']),
        'clusters': clusters_from_target_markets(tm),
        'county_labels': {
            'frozen': True,
            'live': list(LIVE_COUNTY_LABELS),
            'static_tier_c': list(STATIC_TIER_C_COUNTY_LABELS),
        },
        'governors': dict(GOVERNOR_MIRRORS),
        'crosswalk': dict(CROSSWALK),
    }


def dump_contract(contract: dict) -> str:
    # ASCII-only so a console or editor re-encode can never change the bytes (and the stamp).
    return json.dumps(contract, indent=2, ensure_ascii=True, allow_nan=False) + '\n'


def _reject_constant(name: str):
    raise ValueError(f'non-finite number {name} is not valid JSON')


def _reject_duplicate_keys(pairs):
    seen: set[str] = set()
    for k, _ in pairs:
        if k in seen:
            raise ValueError(f'duplicate object key {k!r}')
        seen.add(k)
    return dict(pairs)


def loads_strict(text: str):
    """json.loads that refuses NaN/Infinity and duplicate object keys (parity with the consumers).

    A duplicate key resolves last-wins in every parser, so the bytes a person reads could differ from the value
    a checker sees; the checkers refuse the file instead of picking one.
    """
    return json.loads(text, parse_constant=_reject_constant, object_pairs_hook=_reject_duplicate_keys)


# ---------------------------------------------------------------------------
# Checks. Each returns a list of error strings (empty = pass).
# ---------------------------------------------------------------------------
def check_self(root: Path) -> list[str]:
    errs: list[str] = []
    paths = {rel: root / rel for rel in (CONTRACT_REL, SCHEMA_REL, STAMP_REL)}
    for rel, p in paths.items():
        if not p.is_file():
            errs.append(f'missing {rel}')
    if errs:
        return errs
    raw = paths[CONTRACT_REL].read_bytes()
    try:
        contract = loads_strict(raw.decode('utf-8'))
        schema = loads_strict(paths[SCHEMA_REL].read_text(encoding='utf-8'))
    except (ValueError, UnicodeDecodeError) as e:
        return [f'contract or schema is not valid JSON: {e}']
    errs.extend(validate(contract, schema))
    want = read_stamp(paths[STAMP_REL].read_text(encoding='utf-8'))
    got = contract_hash(raw)
    if want != got:
        errs.append(f'stamp mismatch: {STAMP_REL} says {want[:12] or "(empty)"}, contract hashes to {got[:12]} '
                    f'-- the contract changed without `contract_sync.py stamp` (and a contract_version bump)')
    return errs


def check_clusters(contract: dict, tm: dict) -> list[str]:
    errs: list[str] = []
    if str(contract.get('target_markets_version')) != str(tm.get('version')):
        errs.append(f'contract target_markets_version {contract.get("target_markets_version")!r} != '
                    f'{TARGET_MARKETS_REL} version {tm.get("version")!r} -- run `contract_sync.py build` '
                    f'(bump contract_version)')
    want = clusters_from_target_markets(tm)
    if contract.get('clusters') != want:
        have_m = [c.get('market') for c in contract.get('clusters', [])]
        want_m = [c['market'] for c in want]
        errs.append(f'contract clusters differ from {TARGET_MARKETS_REL}: '
                    f'missing {sorted(set(want_m) - set(have_m))}, extra {sorted(set(have_m) - set(want_m))} '
                    f'(or a state/status changed)')
    return errs


def _semver_tuple(v: str):
    return tuple(int(x) for x in v.split('.'))


def check_version_bump(base_text: str | None, head_text: str | None) -> str | None:
    """None if OK. A changed contract file must carry a strictly higher contract_version than base."""
    if head_text is None or base_text is None or base_text == head_text:
        return None
    try:
        hv = json.loads(head_text).get('contract_version')
        bv = json.loads(base_text).get('contract_version')
    except (ValueError, AttributeError):
        return None
    if not isinstance(hv, str) or not SEMVER.match(hv):
        return f'{CONTRACT_REL}: contract_version {hv!r} is not X.Y.Z at HEAD'
    if not isinstance(bv, str) or not SEMVER.match(bv):
        return None  # base unparseable; HEAD parses -- a fix
    if _semver_tuple(hv) <= _semver_tuple(bv):
        return (f'{CONTRACT_REL} changed versus base but contract_version is {hv} (base {bv}) -- '
                f'bump it, then `contract_sync.py stamp`')
    return None


def check_parity(root: Path, others: list[Path]) -> list[str]:
    errs: list[str] = []
    for other in others:
        for rel in SHARED_FILES:
            a, b = root / rel, other / rel
            if not b.is_file():
                errs.append(f'{other}: missing {rel}')
            elif not a.is_file():
                errs.append(f'{root}: missing {rel}')
            elif normalized_bytes(a.read_bytes()) != normalized_bytes(b.read_bytes()):
                errs.append(f'{other}: {rel} differs from {root} -- run `contract_sync.py sync-to {other}`')
    return errs


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------
def _git(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(['git', '-C', str(root), *args], capture_output=True, text=True,
                          encoding='utf-8', errors='replace', check=False)


def _load_tm(root: Path) -> dict:
    return json.loads((root / TARGET_MARKETS_REL).read_text(encoding='utf-8'))


def cmd_stamp(root: Path) -> int:
    raw = (root / CONTRACT_REL).read_bytes()
    (root / STAMP_REL).write_text(f'{contract_hash(raw)}  {CONTRACT_REL}\n', encoding='utf-8', newline='\n')
    print(f'stamped {contract_hash(raw)[:12]}')
    return 0


def cmd_build(root: Path, version: str | None, updated: str) -> int:
    p = root / CONTRACT_REL
    if version is None:
        try:
            version = json.loads(p.read_text(encoding='utf-8'))['contract_version']
        except (OSError, ValueError, KeyError):
            version = '1.0.0'
    if not SEMVER.match(version):
        print(f'bad --version {version!r}', file=sys.stderr)
        return 2
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(dump_contract(build_contract(_load_tm(root), version, updated)), encoding='utf-8', newline='\n')
    print(f'built {CONTRACT_REL} contract_version {version}')
    return cmd_stamp(root)


def cmd_check(root: Path, against: list[Path], base: str | None) -> int:
    errs = check_self(root)
    if not errs:
        contract = json.loads((root / CONTRACT_REL).read_text(encoding='utf-8'))
        errs.extend(check_clusters(contract, _load_tm(root)))
    if base:
        if _git(root, 'rev-parse', '--verify', '--quiet', f'{base}^{{commit}}').returncode != 0:
            print(f'shared-contract: base {base!r} is not a commit here (fetch-depth: 0?)', file=sys.stderr)
            return 2
        b = _git(root, 'show', f'{base}:{CONTRACT_REL}')
        h = _git(root, 'show', f'HEAD:{CONTRACT_REL}')
        msg = check_version_bump(b.stdout if b.returncode == 0 else None, h.stdout if h.returncode == 0 else None)
        if msg:
            errs.append(msg)
        # The schema and the example are part of the contract: changing either without changing (and so
        # re-versioning) the contract file would slip past the bump rule and the stamp.
        if b.returncode == 0 and b.stdout == h.stdout:
            for rel in (SCHEMA_REL, EXAMPLE_REL):
                bo = _git(root, 'show', f'{base}:{rel}')
                ho = _git(root, 'show', f'HEAD:{rel}')
                if bo.returncode == 0 and ho.returncode != 0:
                    errs.append(f'{rel} exists at base but is missing at HEAD -- the contract file set may not shrink '
                                f'without a contract_version bump')
                elif bo.returncode == 0 and normalized_bytes(bo.stdout.encode()) != normalized_bytes(ho.stdout.encode()):
                    errs.append(f'{rel} changed versus base but {CONTRACT_REL} (and contract_version) did not -- '
                                f'bump contract_version and restamp')
    errs.extend(check_parity(root, against))
    for e in errs:
        print(f'shared-contract: {e}', file=sys.stderr)
    if errs:
        return 1
    print(f'shared-contract: OK ({len(against)} cop{"y" if len(against) == 1 else "ies"} compared)')
    return 0


def cmd_sync_to(root: Path, targets: list[Path]) -> int:
    errs = check_self(root)
    if errs:
        for e in errs:
            print(f'shared-contract: refusing to sync a bad source: {e}', file=sys.stderr)
        return 1
    for t in targets:
        for rel in SHARED_FILES:
            dst = t / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(normalized_bytes((root / rel).read_bytes()))
        print(f'synced -> {t / "contracts"}')
    return 0


def main(argv: list[str] | None = None, root: Path = ROOT) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] in ('-h', '--help'):
        print(__doc__.strip())
        return 0 if argv else 2
    cmd, rest = argv[0], argv[1:]
    if cmd == 'stamp' and not rest:
        return cmd_stamp(root)
    if cmd == 'build':
        version = None
        if rest[:1] == ['--version'] and len(rest) == 2:
            version = rest[1]
        elif rest:
            print('usage: contract_sync.py build [--version X.Y.Z]', file=sys.stderr)
            return 2
        return cmd_build(root, version, __import__('datetime').date.today().isoformat())
    if cmd == 'check':
        against: list[Path] = []
        base = None
        r = root
        i = 0
        while i < len(rest):
            if rest[i] == '--root' and i + 1 < len(rest):
                r = Path(rest[i + 1]); i += 2
            elif rest[i] == '--against' and i + 1 < len(rest):
                against.append(Path(rest[i + 1])); i += 2
            elif rest[i] == '--base' and i + 1 < len(rest):
                base = rest[i + 1]; i += 2
            else:
                print('usage: contract_sync.py check [--root DIR] [--against DIR ...] [--base REF]', file=sys.stderr)
                return 2
        return cmd_check(r, against, base)
    if cmd == 'sync-to' and rest:
        return cmd_sync_to(root, [Path(x) for x in rest])
    print(f'unknown or malformed subcommand {cmd!r}', file=sys.stderr)
    return 2


if __name__ == '__main__':
    sys.exit(main())
