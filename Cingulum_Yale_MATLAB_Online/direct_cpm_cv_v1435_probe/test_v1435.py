"""V1435 kit self-tests: fabricated structures and the generator's own words only (no MATLAB output exists yet)."""
import hashlib
import json
import math
import pathlib
import re
import struct
import subprocess
import tempfile
import unittest

import export_inputs
import make_probe
import pair_gate
from pair_gate import GateError

HERE = pathlib.Path(__file__).resolve().parent
WORKFLOWS = HERE.parents[1] / ".github" / "workflows"
FLOWS = ("matlab-r2026b-direct-cpm-cv-v1435-probe-smoke.yml", "matlab-r2026b-direct-cpm-cv-v1435-probe-full.yml")


def packed(shape):
    return dict(shape=shape, words=['0000000000000000'] * math.prod(shape))


def outcome(status='returned'):
    bad = status != 'returned'
    return dict(status=status, error_id='synthetic:error' if bad else '', error_message='synthetic' if bad else '')


class Generator(unittest.TestCase):
    def test_counts_seeds_and_determinism(self):
        for mode, cases, items, first, last in (('probe', 30, 53, 1435001, 1435084), ('smoke', 3, 3, 1435101, 1435106)):
            a, b = make_probe.build(mode), make_probe.build(mode)
            self.assertEqual(a, b)
            self.assertEqual((len(a['cases']), len(a['items'])), (cases, items))
            seeds = [e['data_seed'] for e in a['cases'] + a['items']]
            self.assertEqual(len(seeds), len(set(seeds)))
            self.assertEqual((min(seeds), max(seeds)), (first, last))
            self.assertEqual(pair_gate.SUITES['v1435']['cases'], 83)
            self.assertFalse(set(range(1433000, 1434000)) & set(seeds))

    def test_pinned_inputs(self):
        for mode, pin in (('probe', 'input.sha256'), ('smoke', 'smoke.sha256')):
            raw = json.dumps(make_probe.build(mode), sort_keys=True, separators=(',', ':')) + '\n'
            self.assertEqual(hashlib.sha256(raw.encode('ascii')).hexdigest(), (HERE / pin).read_text().strip())

    def test_every_item_of_the_design(self):
        labels = [e['item'] for e in make_probe.build('probe')['cases'] + make_probe.build('probe')['items']]
        for label in ('N1', 'N2', 'N3', 'N4', 'N5', 'N6', 'Y1', 'Y2', 'Y3', 'Y4', 'Y5', 'Y6', 'E1', 'E2', 'E3', 'E4',
                      'C1', 'C2', 'Z1', 'Z2', 'Z3', 'Z4', 'Z5', 'LB1', 'LB2', 'S1', 'S2', 'S3', 'S4', 'S5',
                      'K1', 'K2', 'K3', 'K4', 'control'):
            self.assertIn(label, labels)
        self.assertEqual(sum(1 for i in make_probe.build('probe')['items'] if re.fullmatch(r'L[0-9]+', i['item'])), 30)

    def test_kfolds_words(self):
        k = {c['item']: c['k'] for c in make_probe.build('probe')['cases'] if c['item'].startswith('K')}
        self.assertEqual(k, {'K1': '4004000000000000', 'K2': 'c000000000000000', 'K3': 'fff8000000000000',
                             'K4': '7ff0000000000000'})

    def test_lane_items_discriminate_and_cover_positions(self):
        items = [i for i in make_probe.build('probe')['items'] if i['id'].startswith('l-')]
        kinds = {i['id'].split('-')[2] for i in items}
        self.assertEqual(kinds, set(make_probe.LANE_KINDS))
        for i in items:
            h = i['hypotheses']
            self.assertNotEqual(h['compact'], h['zero_fill'], i['id'])
            self.assertTrue(any(w == make_probe.NAN for w in i['v']))

    def test_lane_model_matches_the_engine_rule(self):
        # Sequential below 44 from the first value (so -0 + -0 = -0); four lanes from +0 at 44 and above.
        self.assertEqual(make_probe.word(make_probe.matlab_sum([-0.0, -0.0], 2)), '8000000000000000')
        self.assertEqual(make_probe.word(make_probe.matlab_sum([-0.0] * 44, 44)), '0000000000000000')

    def test_zero_items(self):
        z = {i['item']: i['hypotheses'] for i in make_probe.build('probe')['items'] if i['item'].startswith('Z')}
        self.assertEqual(z['Z1']['compact']['sum_omitnan'], '8000000000000000')
        self.assertEqual(z['Z1']['zero_fill']['sum_omitnan'], '0000000000000000')
        self.assertEqual(z['Z5']['compact']['nanmean'], 'fff8000000000000')
        self.assertEqual(z['Z5']['carry_input_nan']['nanmean'], '7ff8000000000000')


class Export(unittest.TestCase):
    def test_round_trip_words_and_shapes(self):
        payload = make_probe.build('probe')
        with tempfile.TemporaryDirectory() as tmp:
            src, out = pathlib.Path(tmp) / 'in.json', pathlib.Path(tmp) / 'out'
            src.write_text(json.dumps(payload))
            export_inputs.export(src, out)
            meta = json.loads((out / 'cases.json').read_text())
            self.assertEqual(meta['schema'], 'v1435-matlab-input-v1')
            by_id = {c['id']: c for c in payload['cases']}
            for c in meta['cases']:
                raw = (out / c['file']).read_bytes()
                self.assertEqual(len(raw), 8 * c['n'] * (c['width'] + 1))
                words = [raw[i:i + 8][::-1].hex() for i in range(0, len(raw), 8)]
                src_case = by_id[c['id']]
                self.assertEqual(words, src_case['outcome'] + [w for row in src_case['edges'] for w in row])
                self.assertEqual(c['k_word'], src_case['k'])
            shapes = {c['id']: (c['n'], c['width']) for c in meta['cases']}
            self.assertEqual(shapes['b-s4-no-edges'], (20, 0))
            self.assertEqual(shapes['b-s5-no-subjects'], (0, 28))
            planted = {c['id']: c['planted'] for c in meta['cases']}
            self.assertEqual(planted['b-n4-x-two-nans'], ['x:3:0', 'x:7:0', 'x:3:1', 'x:7:1'])
            snan = (out / 'b-n5-x-snan.bin').read_bytes()
            self.assertIn(bytes.fromhex(make_probe.SNAN)[::-1], snan)

    def test_refusals(self):
        payload = make_probe.build('smoke')
        for mutate in (lambda p: p.update(schema='v1433-direct-cpm-cv-input-v1'),
                       lambda p: p['cases'][0].update(id='Bad_ID'),
                       lambda p: p['cases'][0].update(k='nan'),
                       lambda p: p['cases'][0]['planted'].append('x:99:0'),
                       lambda p: p['items'][0].update(kind='other')):
            bad = json.loads(json.dumps(payload))
            mutate(bad)
            with tempfile.TemporaryDirectory() as tmp:
                src = pathlib.Path(tmp) / 'in.json'
                src.write_text(json.dumps(bad))
                with self.assertRaises((ValueError, KeyError)):
                    export_inputs.export(src, pathlib.Path(tmp) / 'out')


def control_row(case_id='b-control-ordinary', n=4, k=2):
    folds = []
    size = n // k
    perm = list(range(n))
    for i in range(k):
        held = perm[i * size:(i + 1) * size]
        trace = {key: packed([2, 1]) for key in ('r', 'p', 'mask', 'beta', 'prediction')}
        screening = dict(status='returned', r=packed([2, 1]), p=packed([2, 1]), mask=packed([2, 1]), train_summary=[])
        diagnostic = dict(status='returned', train_summary=[], held_summary=[],
                          standalone_robustfit=dict(status='returned', beta=packed([2, 1]), stats={'s': packed([1, 1])}))
        folds.append(dict(fold=i + 1, held_zero_based=held, train_zero_based=sorted(set(perm) - set(held)),
                          outcome=outcome(), trace=trace, screening=screening, diagnostic=diagnostic, console='',
                          warning_id='', warning_message='', screening_console='', screening_warning_id='',
                          screening_warning_message='', diagnostic_console='', diagnostic_warning_id='',
                          diagnostic_warning_message=''))
    return dict(id=case_id, capture_status='captured', source_outcome=outcome(), source_console='',
                source_warning_id='', source_warning_message='', source_prediction=packed([n, 1]),
                permutation_zero_based=perm, post_source_rng=packed([1, 4]), input_echo=[],
                standalone=dict(status='reconstructed', folds=folds, omitted_zero_based=[], all_folds_returned=True,
                                equals_original_words=True, prediction=packed([n, 1])))


def nan_k_row():
    return dict(id='b-k3-k-nan', capture_status='captured', source_outcome=outcome('source_error'),
                source_console='', source_warning_id='', source_warning_message='', source_prediction=packed([0, 0]),
                permutation_zero_based=[1, 0, 2], post_source_rng=packed([1, 4]),
                input_echo=[dict(where='y:1', word='7ff8000000000000')],
                standalone=dict(status='not_reconstructed_invalid_fold_shape'))


def inputs():
    return dict(schema='v1435-matlab-input-v1', mode='probe', items=[],
                cases=[dict(id='b-control-ordinary', n=4, width=2, k_word=make_probe.word(2.0), planted=[]),
                       dict(id='b-k3-k-nan', n=3, width=2, k_word='fff8000000000000', planted=['y:1'])])


class Rows(unittest.TestCase):
    def test_complete_capture(self):
        pair_gate.check_v1435_rows([control_row(), nan_k_row()], inputs())

    def test_refusals(self):
        for mutate in (lambda rows: rows[0].update(source_outcome=outcome('source_error')),
                       lambda rows: rows[1].update(input_echo=[]),
                       lambda rows: rows[1].update(standalone=rows[0]['standalone']),
                       lambda rows: rows[0].update(capture_status='capture_error'),
                       lambda rows: rows.pop(),
                       lambda rows: rows[0]['standalone']['folds'].pop()):
            rows = [control_row(), nan_k_row()]
            mutate(rows)
            with self.assertRaises((GateError, KeyError)):
                pair_gate.check_v1435_rows(rows, inputs())

    def test_capture_error_is_recorded_but_not_for_the_control(self):
        error = dict(id='b-k3-k-nan', capture_status='capture_error', error_id='x:y', error_message='m')
        pair_gate.check_v1435_rows([control_row(), error], inputs())
        with self.assertRaises(GateError):
            pair_gate.check_v1435_rows([dict(error, id='b-control-ordinary'), nan_k_row()], inputs())

    def test_primitives(self):
        items = [dict(id='l-48-first', kind='omitnan', n=0, width=0, length=3, planted=[]),
                 dict(id='y1-y-nan', kind='corr_robustfit', n=2, width=1, length=0, planted=['y:1'])]
        omit = dict(id='l-48-first', kind='omitnan', status='returned',
                    **{f: packed([3, 1] if f == 'echo' else [1, 1]) for f in pair_gate.OMITNAN_FIELDS})
        corr = dict(id='y1-y-nan', kind='corr_robustfit', status='returned', echo_y=packed([2, 1]), echo_x=packed([1, 2]),
                    corr=dict(status='returned', r=packed([1, 1]), p=packed([1, 1]), console='', warning_id='',
                              warning_message=''),
                    robustfit=dict(status='primitive_error', error_id='stats:robustfit:NotEnoughData', error_message='m'))
        pair_gate.check_primitive_rows([omit, corr], dict(items=items))
        broken = json.loads(json.dumps(omit))
        broken['echo']['shape'] = [2, 1]
        with self.assertRaises(GateError):
            pair_gate.check_primitive_rows([broken, corr], dict(items=items))


class Cpu(unittest.TestCase):
    APPROVED = ('AMD EPYC 7763 64-Core Processor', 'AMD EPYC 9V45 96-Core Processor')
    REFUSED = ('AMD EPYC 9V74 80-Core Processor', 'AMD EPYC 7763 64-Core Processor ', 'AMD EPYC 7763',
               'AMD EPYC 7763 64-Core Processor X', 'amd epyc 9v45 96-core processor', '',
               'Intel(R) Xeon(R) Platinum 8370C CPU @ 2.80GHz')

    def test_guard_script(self):
        for model, code in [*((m, 0) for m in self.APPROVED), *((m, 86) for m in self.REFUSED)]:
            run = subprocess.run(['bash', str(HERE / 'cpu_guard.sh'), model], capture_output=True)
            self.assertEqual(run.returncode, code, repr(model))

    def test_pair_gate_model(self):
        for model in self.APPROVED:
            self.assertEqual(pair_gate.model_of({'Model name': [model]}), model)
        for model in ('AMD EPYC 7763 64-Core Processor X', 'AMD EPYC 9V45'):
            with self.assertRaises(GateError):
                pair_gate.model_of({'Model name': [model]})


class Workflow(unittest.TestCase):
    def test_products_draws_guard_and_preflight(self):
        preflight = (HERE / 'v1435_preflight.m').read_text()
        for name in ('corr', 'robustfit', 'nanmean', 'randperm', 'sum', 'cpm_cv', 'cpm_train', 'cpm_test',
                     'probe_primitives'):
            self.assertIn(f"'{name}'", preflight)
        for entry in ('run_v1435.m', 'run_v1435_clean.m'):
            self.assertIn('v1435_preflight(root);', (HERE / entry).read_text())
        for flow, replicas in zip(FLOWS, (8, 32)):
            text = (WORKFLOWS / flow).read_text()
            products = re.findall(r'^ +products: (.+)$', text, re.M)
            self.assertEqual(products, ['Statistics_and_Machine_Learning_Toolbox Bioinformatics_Toolbox'])
            self.assertIn('release: R2026bU1', text)
            replica = re.search(r'replica: \[([0-9, ]+)\]', text).group(1)
            self.assertEqual([int(v) for v in replica.split(',')], list(range(1, replicas + 1)))
            self.assertIn('cpu_guard.sh', text)
            self.assertNotIn('( [A-Za-z0-9-]+)*', text)
            self.assertIn('test "$GITHUB_RUN_ATTEMPT" = 1', text)

    def test_pins_cover_every_file(self):
        for flow in FLOWS:
            text = (WORKFLOWS / flow).read_text()
            pins = dict(reversed(line.split()) for line in
                        text.split("<<'PINS'\n", 1)[1].split('PINS\n', 1)[0].strip().splitlines())
            files = {p.name for p in HERE.iterdir() if p.is_file()}
            self.assertEqual(set(pins), files)
            for name, digest in pins.items():
                self.assertEqual(hashlib.sha256((HERE / name).read_bytes()).hexdigest(), digest, name)
            self.assertIn(f'-eq {len(files)}', text)


if __name__ == '__main__':
    unittest.main(verbosity=2)
