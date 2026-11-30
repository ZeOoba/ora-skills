#!/usr/bin/env python3
"""Tests for verify_installed_cache.inspect()'s stray-quote check.

Stdlib only -- run with `python tools/test_verify_installed_cache.py`. Uses temp files,
never the live runtime cache.

WHY THIS EXISTS (2026-11-30): the 65-skill reimport close exited 1 because
fleet-advisory-remediation's body has a line ending `..."I can't even check this from
here."`: balanced double quotes, but an odd number of apostrophes (can't, can't,
surface's). The old check flagged any line ending in a quote with an odd count of
EITHER kind, so a correct install failed every closing sweep.
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import verify_installed_cache as vic  # noqa: E402


def skill_md(description, body):
    return '---\nname: x\ndescription: %s\n---\n\n%s\n' % (description, body)


class StrayQuoteLine(unittest.TestCase):
    def test_apostrophes_with_balanced_double_quotes_are_not_stray(self):
        line = ('surface\'s app -- never confuse "I can\'t write this from here" '
                'with "I can\'t even check this from here."')
        self.assertFalse(vic.is_stray_quote_line(line))

    def test_orphaned_double_quote_is_stray(self):
        self.assertTrue(vic.is_stray_quote_line('spilled description tail."'))

    def test_orphaned_single_quote_is_stray(self):
        self.assertTrue(vic.is_stray_quote_line("spilled description tail.'"))

    def test_orphaned_single_quote_after_contractions_is_stray(self):
        self.assertTrue(vic.is_stray_quote_line("it can't and won't parse.'"))

    def test_balanced_single_quotes_with_contraction_are_not_stray(self):
        self.assertFalse(vic.is_stray_quote_line("the rule reads 'don't'"))

    def test_line_not_ending_in_quote_is_never_stray(self):
        self.assertFalse(vic.is_stray_quote_line('an odd " quote in the middle.'))

    def test_trailing_whitespace_is_ignored(self):
        self.assertTrue(vic.is_stray_quote_line('tail."   '))


class InspectFile(unittest.TestCase):
    def _inspect(self, text):
        fd, path = tempfile.mkstemp(suffix='.md')
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                f.write(text)
            return vic.inspect(path)
        finally:
            os.remove(path)

    def test_fleet_advisory_shape_passes(self):
        body = ('- Live state: it reads both fleets regardless of which surface\'s app is '
                'running -- never confuse "I can\'t write this from here" with '
                '"I can\'t even check this from here."')
        balanced, stray, _ = self._inspect(skill_md('Use when the user says "x".', body))
        self.assertTrue(balanced)
        self.assertEqual(stray, 0)

    def test_spilled_description_is_still_caught(self):
        text = '---\nname: x\ndescription: "Use when\n---\nthe scalar spilled here."\n'
        balanced, stray, _ = self._inspect(text)
        self.assertFalse(balanced)
        self.assertEqual(stray, 1)


if __name__ == '__main__':
    unittest.main()
