#!/usr/bin/env python3
"""Tests for termsheet-redline/scripts/termsheet_redline.py (stdlib unittest + python-docx)."""
import os, subprocess, sys, tempfile, unittest, zipfile, json
SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts', 'termsheet_redline.py')

def make_docx(path, paras):
    import docx
    d = docx.Document()
    for t in paras:
        d.add_paragraph(t)
    d.save(path)

def doc_xml(path):
    return zipfile.ZipFile(path).read('word/document.xml').decode('utf-8')

class TermsheetRedlineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.src = os.path.join(self.tmp, 'in.docx')
        make_docx(self.src, ['Option A: USD 12.00 PSF NNN with 3.00% annual escalations',
                             'Option B: USD 11.00 PSF NNN with 3.00% annual escalations',
                             'Renewal option with nine (9) months notice to landlord.'])
        self.out = os.path.join(self.tmp, 'out.docx')

    def run_changes(self, changes):
        cj = os.path.join(self.tmp, 'c.json')
        json.dump(changes, open(cj, 'w', encoding='utf-8'))
        return subprocess.run([sys.executable, SCRIPT, self.src, cj, self.out, '--no-merge-runs'],
                              capture_output=True, text=True)

    def test_replace_and_insert_are_tracked(self):
        r = self.run_changes([
            {'old': '11.00', 'new': '13.00', 'context': 'Option B: USD 11.00'},
            {'old': '', 'new': ' Three-broker process applies.', 'context': 'notice to landlord.'}])
        self.assertEqual(r.returncode, 0, r.stderr)
        x = doc_xml(self.out)
        self.assertIn('<w:delText xml:space="preserve">11.00</w:delText>', x)
        self.assertIn('<w:t xml:space="preserve">13.00</w:t>', x)
        self.assertIn('Three-broker process applies.', x)
        self.assertEqual(x.count('w:author="Oxford Realty Advisors"'), 3)
        self.assertIn('USD 12.00', x)  # untouched

    def test_ambiguous_context_stops(self):
        r = self.run_changes([{'old': '3.00%', 'new': '3.50%'}])
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('matched 2 runs', r.stderr)
        self.assertFalse(os.path.exists(self.out))

    def test_missing_context_stops(self):
        r = self.run_changes([{'old': 'not in document', 'new': 'x'}])
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('matched 0 runs', r.stderr)

if __name__ == '__main__':
    unittest.main()
