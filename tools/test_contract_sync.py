#!/usr/bin/env python3
"""Tests for tools/contract_sync.py (shared cross-repo contract v1, 2026-12-17).

Stdlib only -- run with `python tools/test_contract_sync.py` (no pytest).
"""
import copy
import json
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import contract_sync as cs  # noqa: E402

REPO = cs.ROOT


def _run(argv, root):
    out, err = StringIO(), StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        rc = cs.main(argv, root=root)
    return rc, out.getvalue(), err.getvalue()


class _Tmp(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.root = self.tmp / 'a'
        self.root.mkdir()
        shutil.copy(REPO / cs.TARGET_MARKETS_REL, self.root / cs.TARGET_MARKETS_REL)
        (self.root / 'contracts').mkdir()
        for rel in cs.SHARED_FILES:
            shutil.copy(REPO / rel, self.root / rel)


class RealRepoTests(unittest.TestCase):
    def test_committed_contract_passes_every_check(self):
        rc, out, err = _run(['check'], REPO)
        self.assertEqual(rc, 0, err)
        self.assertIn('OK', out)

    def test_county_labels_are_frozen_and_complete(self):
        c = json.loads((REPO / cs.CONTRACT_REL).read_text(encoding='utf-8'))
        self.assertEqual(c['county_labels']['live'], cs.LIVE_COUNTY_LABELS)
        self.assertTrue(c['county_labels']['frozen'])
        self.assertEqual(len(cs.LIVE_COUNTY_LABELS), 11)

    def test_governor_mirrors_are_the_ratified_numbers(self):
        g = json.loads((REPO / cs.CONTRACT_REL).read_text(encoding='utf-8'))['governors']
        self.assertEqual((g['dscr_floor'], g['aggregate_ltv_ceiling'], g['per_property_ltv_ceiling']),
                         (1.25, 0.40, 0.65))
        self.assertIs(g['mirror_only'], True)

    def test_no_real_id_shaped_data_in_committed_example(self):
        text = (REPO / cs.EXAMPLE_REL).read_text(encoding='utf-8')
        self.assertIn('"_example": true', text)
        self.assertNotRegex(text, r'\d+\s+[A-Z][a-z]+ (St|Rd|Ave|Dr|Way|Blvd)\b')


class SelfCheckTests(_Tmp):
    def test_passes_on_pristine_copy(self):
        self.assertEqual(cs.check_self(self.root), [])

    def test_fails_when_contract_edited_without_restamp(self):
        p = self.root / cs.CONTRACT_REL
        c = json.loads(p.read_text(encoding='utf-8'))
        c['contract_version'] = '9.9.9'
        p.write_text(json.dumps(c, indent=2) + '\n', encoding='utf-8')
        errs = cs.check_self(self.root)
        self.assertTrue(any('stamp mismatch' in e for e in errs), errs)

    def test_passes_again_after_restamp(self):
        p = self.root / cs.CONTRACT_REL
        c = json.loads(p.read_text(encoding='utf-8'))
        c['contract_version'] = '1.0.1'
        p.write_text(cs.dump_contract(c), encoding='utf-8')
        rc, _, _ = _run(['stamp'], self.root)
        self.assertEqual(rc, 0)
        self.assertEqual(cs.check_self(self.root), [])

    def test_crlf_checkout_still_matches_stamp(self):
        p = self.root / cs.CONTRACT_REL
        p.write_bytes(p.read_bytes().replace(b'\r\n', b'\n').replace(b'\n', b'\r\n'))
        self.assertEqual(cs.check_self(self.root), [])

    def test_schema_rejects_bad_governor_and_unknown_key(self):
        p = self.root / cs.CONTRACT_REL
        c = json.loads(p.read_text(encoding='utf-8'))
        c['governors']['mirror_only'] = False
        c['surprise'] = 1
        p.write_text(cs.dump_contract(c), encoding='utf-8')
        rc, _, _ = _run(['stamp'], self.root)
        errs = cs.check_self(self.root)
        self.assertTrue(any('mirror_only' in e for e in errs), errs)
        self.assertTrue(any("unexpected key 'surprise'" in e for e in errs), errs)

    def test_missing_files_reported(self):
        (self.root / cs.STAMP_REL).unlink()
        self.assertTrue(any('missing' in e for e in cs.check_self(self.root)))


class ClusterTests(_Tmp):
    def _tm(self):
        return json.loads((self.root / cs.TARGET_MARKETS_REL).read_text(encoding='utf-8'))

    def _contract(self):
        return json.loads((self.root / cs.CONTRACT_REL).read_text(encoding='utf-8'))

    def test_in_sync(self):
        self.assertEqual(cs.check_clusters(self._contract(), self._tm()), [])

    def test_new_cluster_in_target_markets_fails_until_rebuilt(self):
        tm = self._tm()
        tm['clusters'].append({'market': 'Test City ZZ', 'state': 'OH', 'status': 'entry_phase'})
        errs = cs.check_clusters(self._contract(), tm)
        self.assertTrue(any('Test City ZZ' in e for e in errs), errs)

    def test_version_move_in_target_markets_fails(self):
        tm = self._tm()
        tm['version'] = '99.0'
        errs = cs.check_clusters(self._contract(), tm)
        self.assertTrue(any('target_markets_version' in e for e in errs), errs)

    def test_status_change_is_drift(self):
        tm = self._tm()
        tm['clusters'][0]['status'] = 'entry_phase'
        self.assertTrue(cs.check_clusters(self._contract(), tm))

    def test_build_after_target_markets_change_restores_green(self):
        tm = self._tm()
        tm['version'] = '99.0'
        (self.root / cs.TARGET_MARKETS_REL).write_text(json.dumps(tm), encoding='utf-8')
        rc, _, err = _run(['check'], self.root)
        self.assertEqual(rc, 1)
        rc, _, _ = _run(['build', '--version', '1.1.0'], self.root)
        self.assertEqual(rc, 0)
        rc, _, err = _run(['check'], self.root)
        self.assertEqual(rc, 0, err)


class VersionBumpTests(unittest.TestCase):
    def _t(self, v, extra=0):
        return json.dumps({'contract_version': v, 'x': extra})

    def test_unchanged_ok(self):
        self.assertIsNone(cs.check_version_bump(self._t('1.0.0'), self._t('1.0.0')))

    def test_changed_without_bump_fails(self):
        self.assertIn('bump', cs.check_version_bump(self._t('1.0.0', 0), self._t('1.0.0', 1)))

    def test_changed_with_lower_version_fails(self):
        self.assertIsNotNone(cs.check_version_bump(self._t('1.2.0', 0), self._t('1.1.9', 1)))

    def test_changed_with_bump_ok(self):
        self.assertIsNone(cs.check_version_bump(self._t('1.0.0', 0), self._t('1.0.1', 1)))

    def test_numeric_not_lexical_compare(self):
        self.assertIsNone(cs.check_version_bump(self._t('1.9.0', 0), self._t('1.10.0', 1)))

    def test_new_file_ok(self):
        self.assertIsNone(cs.check_version_bump(None, self._t('1.0.0')))

    def test_bad_head_version_fails(self):
        self.assertIsNotNone(cs.check_version_bump(self._t('1.0.0', 0), self._t('one', 1)))


class ParityAndSyncTests(_Tmp):
    def test_sync_then_parity_ok(self):
        other = self.tmp / 'b'
        rc, _, err = _run(['sync-to', str(other)], self.root)
        self.assertEqual(rc, 0, err)
        rc, _, err = _run(['check', '--against', str(other)], self.root)
        self.assertEqual(rc, 0, err)

    def test_drifted_copy_fails_parity(self):
        other = self.tmp / 'b'
        _run(['sync-to', str(other)], self.root)
        p = other / cs.CONTRACT_REL
        p.write_text(p.read_text(encoding='utf-8').replace('"contract_version": "', '"contract_version": "9.'), encoding='utf-8')
        rc, _, err = _run(['check', '--against', str(other)], self.root)
        self.assertEqual(rc, 1)
        self.assertIn('differs', err)

    def test_missing_copy_fails_parity(self):
        rc, _, err = _run(['check', '--against', str(self.tmp / 'nope')], self.root)
        self.assertEqual(rc, 1)
        self.assertIn('missing', err)

    def test_sync_refuses_a_bad_source(self):
        p = self.root / cs.CONTRACT_REL
        p.write_text(p.read_text(encoding='utf-8').replace('"contract_version": "', '"contract_version": "9.'), encoding='utf-8')
        rc, _, err = _run(['sync-to', str(self.tmp / 'b')], self.root)
        self.assertEqual(rc, 1)
        self.assertIn('refusing', err)
        self.assertFalse((self.tmp / 'b').exists())

    def test_synced_files_are_lf(self):
        other = self.tmp / 'b'
        p = self.root / cs.CONTRACT_REL
        p.write_bytes(p.read_bytes().replace(b'\r\n', b'\n').replace(b'\n', b'\r\n'))
        _run(['sync-to', str(other)], self.root)
        self.assertNotIn(b'\r\n', (other / cs.CONTRACT_REL).read_bytes())


class ValidatorTests(unittest.TestCase):
    def test_subset_features(self):
        s = {'type': 'object', 'required': ['a'], 'additionalProperties': False,
             'properties': {'a': {'type': 'integer', 'minimum': 1}, 'b': {'type': 'array', 'uniqueItems': True,
                                                                           'items': {'enum': ['x', 'y']}}}}
        self.assertEqual(cs.validate({'a': 2, 'b': ['x']}, s), [])
        self.assertTrue(cs.validate({'a': 0}, s))
        self.assertTrue(cs.validate({'a': True}, s))
        self.assertTrue(cs.validate({}, s))
        self.assertTrue(cs.validate({'a': 1, 'c': 1}, s))
        self.assertTrue(cs.validate({'a': 1, 'b': ['x', 'x']}, s))
        self.assertTrue(cs.validate({'a': 1, 'b': ['z']}, s))


# The SAME table is embedded in oxford-command-center (tests/unit/check-shared-contract.test.ts) and ora-pm
# (tests/scripts/check-shared-contract.test.ts). The three validators must agree on every row.
PARITY_CASES = [
    # name, schema (JSON text), value (JSON text), expected_valid
    ('semver ok', '{"type":"string","pattern":"^\\\\d+\\\\.\\\\d+\\\\.\\\\d+$"}', '"1.0.0"', True),
    ('semver trailing newline', '{"type":"string","pattern":"^\\\\d+\\\\.\\\\d+\\\\.\\\\d+$"}', '"1.0.1\\n"', False),
    ('semver non-ascii digits', '{"type":"string","pattern":"^\\\\d+\\\\.\\\\d+\\\\.\\\\d+$"}', '"\\u0661.\\u0660.\\u0660"', False),
    ('state ok', '{"type":"string","pattern":"^[A-Z]{2}$"}', '"OH"', True),
    ('state trailing newline', '{"type":"string","pattern":"^[A-Z]{2}$"}', '"OH\\n"', False),
    ('inherited-name extra key', '{"type":"object","additionalProperties":false,"properties":{"a":{"type":"integer"}}}', '{"constructor":1}', False),
    ('inherited-name required', '{"type":"object","required":["toString"]}', '{}', False),
    ('integer 1.0', '{"type":"integer"}', '1.0', True),
    ('integer 1.5', '{"type":"integer"}', '1.5', False),
    ('integer bool', '{"type":"integer"}', 'true', False),
    ('unique 1 vs 1.0', '{"type":"array","uniqueItems":true}', '[1,1.0]', False),
    ('unique key order', '{"type":"array","uniqueItems":true}', '[{"a":1,"b":2},{"b":2,"a":1}]', False),
    ('enum true vs 1', '{"enum":[1]}', 'true', False),
    ('enum match', '{"enum":["x","y"]}', '"y"', True),
    ('const bool', '{"const":true}', 'true', True),
    ('minLength emoji (UTF-16 units)', '{"type":"string","minLength":2}', '"\\ud83d\\ude00"', True),
    ('minimum', '{"type":"number","minimum":1}', '0.5', False),
    ('maximum', '{"type":"number","maximum":3}', '3', True),
]


class ValidatorParityTests(unittest.TestCase):
    def test_every_row_matches_the_shared_expectation(self):
        for name, schema, value, expected in PARITY_CASES:
            with self.subTest(name):
                errs = cs.validate(cs.loads_strict(value), cs.loads_strict(schema))
                self.assertEqual(errs == [], expected, errs)

    def test_duplicate_object_keys_are_rejected(self):
        with self.assertRaises(ValueError):
            cs.loads_strict('{"dscr_floor": 9.0, "dscr_floor": 1.25}')
        self.assertEqual(cs.loads_strict('{"a": {"k": 1}, "b": {"k": 2}}'), {'a': {'k': 1}, 'b': {'k': 2}})

    def test_bom_prefixed_contract_fails(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        (tmp / 'contracts').mkdir()
        for rel in cs.SHARED_FILES:
            shutil.copy(REPO / rel, tmp / rel)
        raw = b'\xef\xbb\xbf' + (tmp / cs.CONTRACT_REL).read_bytes()
        (tmp / cs.CONTRACT_REL).write_bytes(raw)
        (tmp / cs.STAMP_REL).write_text(f'{cs.contract_hash(raw)}  {cs.CONTRACT_REL}\n', encoding='utf-8')
        self.assertTrue(cs.check_self(tmp))

    def test_lone_surrogate_does_not_crash_minlength(self):
        self.assertEqual(cs.validate('\ud83d', {'type': 'string', 'minLength': 1}), [])

    def test_committed_schema_patterns_use_only_the_cross_engine_safe_subset(self):
        schema = json.loads((REPO / cs.SCHEMA_REL).read_text(encoding='utf-8'))
        patterns = []

        def walk(node):
            if isinstance(node, dict):
                if 'pattern' in node:
                    patterns.append(node['pattern'])
                for v in node.values():
                    walk(v)
            elif isinstance(node, list):
                for v in node:
                    walk(v)
        walk(schema)
        self.assertTrue(patterns)
        for p in patterns:
            with self.subTest(p):
                # no \s \w \b, no inline flags, no unescaped '.' (Python and JS differ on all of them)
                self.assertNotRegex(p, r'\\[sSwWbB]|\(\?|(?<!\\)\.')
                self.assertEqual(p.count('$'), 1 if p.endswith('$') else 0)

    def test_non_finite_numbers_are_rejected_at_parse(self):
        for text in ('NaN', 'Infinity', '-Infinity'):
            with self.assertRaises(ValueError):
                cs.loads_strict(text)

    def test_dump_refuses_non_finite(self):
        with self.assertRaises(ValueError):
            cs.dump_contract({'x': float('nan')})


class SharedBumpTests(_Tmp):
    """Changing the schema or example without a contract_version bump must fail the base comparison."""

    def _git_repo(self):
        import subprocess
        r = self.tmp / 'g'
        shutil.copytree(self.root, r)
        env = ['-c', 'user.email=t@example.invalid', '-c', 'user.name=t', '-c', 'commit.gpgsign=false']
        def git(*a):
            subprocess.run(['git', '-C', str(r), *env, *a], check=True, capture_output=True)
        git('init', '-q'); git('add', '-A'); git('commit', '-qm', 'base')
        return r, git

    def test_schema_change_without_bump_fails(self):
        r, git = self._git_repo()
        p = r / cs.SCHEMA_REL
        p.write_text(p.read_text(encoding='utf-8').replace('"type": "object"', '"type": "object", "x-note": 1', 1), encoding='utf-8')
        git('add', '-A'); git('commit', '-qm', 'schema only')
        rc, _, err = _run(['check', '--base', 'HEAD~1'], r)
        self.assertEqual(rc, 1)
        self.assertIn('schema.json changed versus base', err)

    def test_example_deletion_without_bump_fails(self):
        r, git = self._git_repo()
        (r / cs.EXAMPLE_REL).unlink()
        git('add', '-A'); git('commit', '-qm', 'delete example')
        rc, _, err = _run(['check', '--base', 'HEAD~1'], r)
        self.assertEqual(rc, 1)
        self.assertIn('missing at HEAD', err)

    def test_no_change_passes(self):
        r, git = self._git_repo()
        (r / 'note.txt').write_text('x', encoding='utf-8')
        git('add', '-A'); git('commit', '-qm', 'unrelated')
        rc, _, err = _run(['check', '--base', 'HEAD~1'], r)
        self.assertEqual(rc, 0, err)


class CliTests(unittest.TestCase):
    def test_usage_errors(self):
        self.assertEqual(_run([], REPO)[0], 2)
        self.assertEqual(_run(['bogus'], REPO)[0], 2)
        self.assertEqual(_run(['check', '--wat'], REPO)[0], 2)
        self.assertEqual(_run(['sync-to'], REPO)[0], 2)


if __name__ == '__main__':
    unittest.main()
