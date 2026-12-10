"""Tests for the v2 layout map and tie-out translation (ora_model_kit) and the Assumptions tab builder.
The formula mover (consolidate / preflight) is not in the repo in v4.72; its tests return with its redesign.
Run: python acquisition-underwriting/scripts/test_model_kit.py

Every figure and sheet value is INVENTED. Never use a real deal figure in this file: ora-skills is a public repo.
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import openpyxl  # noqa: E402

import assumptions_tab as AT  # noqa: E402
import ora_model_kit as MK  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


def move():
    return {'PF_Base': ('Cash Flow Base', 0), 'PF_Bear': ('Scenarios', 33), 'Returns': ('Returns, Debt & Tax', 0)}


class StandardMoveMap(unittest.TestCase):
    def test_blocks_do_not_overlap(self):
        m = MK.standard_move_map(['PF_A', 'PF_B', 'PF_C'])
        self.assertEqual(m['PF_A'], ('Scenarios', 33)); self.assertEqual(m['PF_B'], ('Scenarios', 165))
        self.assertEqual(m['EV_Rollover'], ('Scenarios', 20))

    def test_the_whole_map(self):                                             # gate round 6 (F-091)
        self.assertEqual(MK.standard_move_map(['PF_A'], extra={'Notes': ('QC & Sources', 90)}), {
            'PF_Base': ('Cash Flow Base', 0), 'Sensitivity': ('Scenarios', 0), 'EV_Rollover': ('Scenarios', 20), 'PF_A': ('Scenarios', 33),
            'Area_Breakdown': ('Property & Leases', 0), 'Rent Roll': ('Property & Leases', 21), 'OpEx & Carrying Cost': ('Property & Leases', 33),
            'Returns': ('Returns, Debt & Tax', 0), 'After_Tax': ('Returns, Debt & Tax', 64), 'QC_Log': ('QC & Sources', 0),
            'Notes': ('QC & Sources', 90)})


class TranslateExpected(unittest.TestCase):
    def test_unescapes_quoted_names(self):
        out = MK.translate_expected({'cells': {"'Bob''s PF'!A1": 1}}, {"Bob's PF": ('Scenarios', 10)})
        self.assertEqual(out['cells'], {'Scenarios!A11': 1})

    def test_absent_source_is_left_alone(self):
        m = move(); m['EV_Rollover'] = ('Scenarios', 20)
        out = MK.translate_expected({'cells': {'EV_Rollover!C3': 1}}, m, sheetnames=['Inputs', 'PF_Base', 'PF_Bear', 'Returns'])
        self.assertEqual(out['cells'], {'EV_Rollover!C3': 1})

    def test_same_move_as_the_workbook(self):
        exp = {'tolerances': {'money': 1.0}, 'cells': {'PF_Bear!C4': 2999, 'Inputs!C5': 1000},
               'rows': {'PF_Base!C3:D3': [1, 2]}, 'ratios': ['PF_Bear!C4'], 'note': 'kept'}
        out = MK.translate_expected(exp, move())
        self.assertEqual(out['cells'], {'Scenarios!C37': 2999, 'Inputs!C5': 1000})
        self.assertEqual(out['rows'], {'Cash Flow Base!C3:D3': [1, 2]})
        self.assertEqual(out['ratios'], ['Scenarios!C37'])
        self.assertEqual(out['tolerances'], {'money': 1.0}); self.assertEqual(out['note'], 'kept')

    def test_whole_column_key_is_refused(self):
        with self.assertRaises(MK.MoveError):
            MK.translate_expected({'cells': {'PF_Bear!C:C': 1}}, move())

    def test_two_checks_on_one_address_are_refused(self):                     # gate round 7 (F-099)
        m = MK.standard_move_map([])
        fits = {'cells': {'Rent Roll!C14': 1, 'OpEx & Carrying Cost!C3': 2}}
        self.assertEqual(MK.translate_expected(fits, m)['cells'], {'Property & Leases!C35': 1, 'Property & Leases!C36': 2})
        for exp in ({'cells': {'Rent Roll!C15': 1, 'OpEx & Carrying Cost!C3': 2}},
                    {'rows': {'Rent Roll!B15:D15': [1, 2, 3]}, 'cells': {'OpEx & Carrying Cost!$C$3': 2}},
                    {'rows': {'Rent Roll!C14:C16': [1, 2, 3], 'OpEx & Carrying Cost!A3:D3': [1, 2, 3, 4]}},
                    {'cells': {'OpEx & Carrying Cost!C3': 2}, 'ratios': ['Rent Roll!C15']},
                    {'cells': {'Rent Roll!C15': 1, 'Property & Leases!C36': 2}}):
            with self.assertRaisesRegex(MK.MoveError, 'both land on Property & Leases!C36'):
                MK.translate_expected(exp, m)
        m = MK.standard_move_map([], extra={'OpEx & Carrying Cost': ('Property & Leases', 60)})
        self.assertEqual(len(MK.translate_expected({'cells': {'Rent Roll!C15': 1, 'OpEx & Carrying Cost!C3': 2}}, m)['cells']), 2)

    def test_one_cell_named_twice_is_not_a_collision(self):
        exp = {'cells': {'PF_Bear!C4': 1.3}, 'rows': {'PF_Bear!B4:C4': [1, 1.3]}, 'ratios': ["'PF_Bear'!C4"]}
        self.assertEqual(MK.translate_expected(exp, move())['rows'], {'Scenarios!B37:C37': [1, 1.3]})


class FinalRef(unittest.TestCase):                                            # gate round 7 (F-108)
    def test_moved_unmoved_and_refused(self):
        for sheet, cell, want in (('PF_Bear', 'C4', "'Scenarios'!C37"), ('PF_Bear', '$C$4', "'Scenarios'!$C$37"),
                                  ('pf_bear', 'C4:D9', "'Scenarios'!C37:D42"), ('Returns', 'B2', "'Returns, Debt & Tax'!B2"),
                                  ('Inputs', 'C5', "'Inputs'!C5"), ("Bob's", 'C5', "'Bob''s'!C5")):
            self.assertEqual(MK.final_ref(sheet, cell, move()), want)
        for bad in ('C:C', '4:4', 'NOI'):
            with self.assertRaises(MK.MoveError):
                MK.final_ref('PF_Bear', bad, move())


class AssumptionsTab(unittest.TestCase):
    with open(os.path.join(HERE, 'assumption_register.json'), encoding='utf-8') as _fh:
        REG = json.load(_fh)
    CONF = {'Signed document', 'Public record', 'ORA decision', 'Market data', 'ORA estimate', 'Data gap'}

    def test_register_shape(self):
        self.assertEqual(self.REG['schema'], 'ora.assumption-register/1')
        self.assertEqual(len(self.REG['items']), 55)
        self.assertIn('fee_pct', self.REG['items'])
        for k, it in self.REG['items'].items():
            for f in ('group', 'unit', 'why', 'source', 'confidence', 'impact'):
                self.assertTrue(it.get(f), f'{k}.{f}')
            self.assertIn(it['group'], self.REG['groups'], k)
            self.assertIn(it['confidence'], self.CONF, k)
            self.assertNotRegex(it['impact'] + it['why'], r'\$\d', f'{k}: a deal-specific dollar figure in the standard register')

    def _wb(self):
        wb = openpyxl.Workbook(); inp = wb.active; inp.title = 'Inputs'
        inp['B5'], inp['C5'] = 'Price', 1000; inp['C5'].number_format = '#,##0'
        inp['B6'], inp['C6'] = 'Buyer broker fee', 0.03; inp['C6'].number_format = '0.0%'
        inp['B7'], inp['C7'] = 'Market rent', 9.5
        return wb

    def test_build_links_live_and_resolves_irr(self):
        ws = AT.build(self._wb(), {'price': 5, 'fee_pct': 6, 'mkt': 7}, scen_irr={'Bear': "'Scenarios'!$F$6"})
        flat = [c.value for r in ws.iter_rows(min_row=5) for c in r if c.value is not None]
        for ref in ("='Inputs'!$C$5", "='Inputs'!$C$6", "='Inputs'!$C$7"):
            self.assertIn(ref, flat)
        self.assertTrue(any(isinstance(v, str) and v.startswith('=') and "TEXT('Scenarios'!$F$6" in v for v in flat))
        fee = next(r for r in ws.iter_rows(min_row=5) if r[3].value == "='Inputs'!$C$6")
        self.assertEqual(fee[3].number_format, '0.0%')

    def test_every_column_of_a_row(self):                                     # gate round 7 (F-110)
        conf = {'Signed document': 'CFE3D6', 'Public record': 'CFE3D6', 'ORA decision': 'DCE3F0', 'Market data': 'DCE3F0',
                'ORA estimate': 'F6E7C1', 'Data gap': 'F2C9C9'}
        for name, colour in conf.items():
            ws = AT.build(self._wb(), {'price': 5}, overrides={'price': dict(why='the why', source='the source', confidence=name, impact='the impact')})
            self.assertEqual([ws.cell(4, c).value for c in range(2, 10)],
                             ['#', 'Assumption', 'Value', 'Unit', 'Why this value (plain English)', 'Source', 'Confidence', 'If it is wrong'])
            self.assertEqual([ws.cell(6, c).value for c in range(2, 10)],
                             [1, 'Price', "='Inputs'!$C$5", self.REG['items']['price']['unit'], 'the why', 'the source', name, 'the impact'])
            self.assertEqual(ws['H6'].fill.fgColor.rgb, '00' + colour, name)

    def test_unresolved_irr_key_reads_see_scenarios(self):
        ws = AT.build(self._wb(), {'mkt': 7})
        self.assertTrue(any(c.value == 'IRR see Scenarios in the bear case' for r in ws.iter_rows() for c in r))

    def test_quotes_in_live_impact_text_are_escaped(self):
        ov = {'mkt': {'impact': 'A "soft" market moves IRR to {IRR:Bear}'}}
        ws = AT.build(self._wb(), {'mkt': 7}, scen_irr={'Bear': "'Scenarios'!$F$6"}, overrides=ov)
        f = next(c.value for r in ws.iter_rows(min_row=5) for c in r if isinstance(c.value, str) and 'TEXT(' in c.value)
        self.assertIn('"A ""soft"" market moves IRR to "&TEXT(', f)

    def test_inputs_sheet_name_is_quoted_when_excel_needs_it(self):
        for name, ref in (('Inputs', "='Inputs'!$C$5"), ('In-puts', "='In-puts'!$C$5"), ("Bob's", "='Bob''s'!$C$5"),
                          ('2024', "='2024'!$C$5"), ('A1', "='A1'!$C$5"), ('In puts', "='In puts'!$C$5"),
                          ('TRUE', "='TRUE'!$C$5"), ('R1C1', "='R1C1'!$C$5"), ('R1C1x', "='R1C1x'!$C$5"), ('C', "='C'!$C$5")):
            wb = self._wb(); wb['Inputs'].title = name
            ws = AT.build(wb, {'price': 5}, inputs=name)
            self.assertIn(ref, [c.value for r in ws.iter_rows(min_row=5) for c in r], name)

    def test_extra_rows_and_text_after_the_last_token_are_kept(self):         # gate round 6 (F-091)
        ov = {'mkt': {'impact': 'IRR falls to {IRR:Bear} in year 3'}}
        extra = [('Special items', 'Roof credit', 5, '$', 'seller pays', 'PSA', 'Signed document', 'none')]
        ws = AT.build(self._wb(), {'mkt': 7}, scen_irr={'Bear': "'Scenarios'!$F$6"}, overrides=ov, extra=extra)
        flat = [c.value for r in ws.iter_rows(min_row=5) for c in r]
        self.assertIn('="IRR falls to "&TEXT(\'Scenarios\'!$F$6,"0.0%")&" in year 3"', flat)
        self.assertIn('Special items', flat); self.assertIn('Roof credit', flat)

    def test_a_rebuild_leaves_nothing_from_the_last_build(self):              # gate round 6 (F-074)
        fresh = AT.build(self._wb(), {'mkt': 7})
        wb = self._wb(); ws = AT.build(wb, {'price': 5, 'fee_pct': 6, 'mkt': 7})
        ws.merge_cells('B20:D21'); ws.row_dimensions[6].height = 99; ws['H30'] = 'old'
        ws = AT.build(wb, {'mkt': 7})
        cells = lambda s: {c.coordinate: (c.value, c.fill.fgColor.rgb) for r in s.iter_rows() for c in r if c.value is not None or c.fill.patternType}
        self.assertEqual(cells(ws), cells(fresh)); self.assertEqual(str(ws.merged_cells), str(fresh.merged_cells))
        self.assertIsNone(ws.row_dimensions[6].height)

    def test_building_over_the_inputs_sheet_is_refused(self):
        wb = self._wb()
        with self.assertRaises(ValueError):
            AT.build(wb, {'price': 5}, sheet='inputs')
        self.assertEqual(wb['Inputs']['C5'].value, 1000)

    def test_unknown_key_without_override_raises(self):
        with self.assertRaises(KeyError):
            AT.build(self._wb(), {'not_a_key': 5})

    def test_the_renewal_input_is_a_probability(self):                        # gate round 8 (F-114)
        ws = AT.build(self._wb(), {'renew': 7})
        self.assertIn('% chance', [c.value for c in ws['E']])


class Formatting(unittest.TestCase):                                          # gate round 8 (F-122)
    def test_status_text_is_white_on_both_colours(self):                       # gate round 9 (F-132)
        ws = openpyxl.Workbook().active; MK.pass_fail_cf(ws, 'B5:B8')
        rules = [r for rng in ws.conditional_formatting for r in rng.rules]
        self.assertEqual([r.dxf.font.color.rgb[-6:] for r in rules], ['FFFFFF', 'FFFFFF'])
        self.assertEqual([(r.dxf.font.name, r.dxf.font.sz, bool(r.dxf.font.b)) for r in rules], [(None, None, False)] * 2)   # gate round 10 (F-135)

    def test_each_helper_does_what_it_says(self):
        ws = openpyxl.Workbook().active
        self.assertEqual(MK.K_FMT, '$#,##0,;($#,##0,);-')                     # one comma after the digits: thousands
        MK.k_format_rows(ws, [3], c1=4, c2=5)
        self.assertEqual([ws.cell(3, c).number_format for c in (3, 4, 5, 6)], ['General', MK.K_FMT, MK.K_FMT, 'General'])
        MK.add_note(ws, 'B2', 'why', w=200, h=50); n = ws['B2'].comment
        self.assertEqual((n.text, n.width, n.height), ('why', 200, 50))
        MK.group_rows(ws, 5, 6); MK.group_rows(ws, 8, 8, level=2, hidden=False); d = ws.row_dimensions
        self.assertEqual([(d[r].outlineLevel, bool(d[r].hidden)) for r in (4, 5, 6, 7, 8)], [(0, False), (1, True), (1, True), (0, False), (2, False)])
        self.assertIs(ws.sheet_properties.outlinePr.summaryBelow, False)
        MK.landscape(ws, header='Header text'); s = ws.page_setup
        self.assertEqual((s.orientation, int(s.paperSize), s.fitToWidth, s.fitToHeight, ws.sheet_properties.pageSetUpPr.fitToPage), ('landscape', 1, 1, 0, True))
        self.assertEqual((ws.oddHeader.left.text, ws.oddFooter.right.text), ('Header text', '&A · page &P of &N'))


if __name__ == '__main__':
    unittest.main()
