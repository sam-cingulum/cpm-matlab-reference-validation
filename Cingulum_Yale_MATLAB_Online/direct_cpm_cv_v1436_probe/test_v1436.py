"""V1436 kit self-tests: fabricated structures and the generator's own words only (no MATLAB output exists yet)."""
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
FLOWS = ("matlab-r2026b-direct-cpm-cv-v1436-probe-smoke.yml", "matlab-r2026b-direct-cpm-cv-v1436-probe-full.yml")


def packed(shape):
    return dict(shape=shape, words=['0000000000000000'] * math.prod(shape))


def outcome(status='returned'):
    bad = status != 'returned'
    return dict(status=status, error_id='synthetic:error' if bad else '', error_message='synthetic' if bad else '')


class Generator(unittest.TestCase):
    def test_counts_seeds_and_determinism(self):
        for mode, cases, items, first, last in (('probe', 6, 34, 1436001, 1436040), ('smoke', 2, 3, 1436101, 1436105)):
            a, b = make_probe.build(mode), make_probe.build(mode)
            self.assertEqual(a, b)
            self.assertEqual((len(a['cases']), len(a['items'])), (cases, items))
            seeds = [e['data_seed'] for e in a['cases'] + a['items']]
            self.assertEqual(len(seeds), len(set(seeds)))
            self.assertEqual((min(seeds), max(seeds)), (first, last))
            self.assertEqual(pair_gate.SUITES['v1436']['cases'], 40)
            for taken in (1433, 1434, 1435, 1440, 1441, 1442, 1443):
                self.assertFalse(set(range(taken * 1000, taken * 1000 + 1000)) & set(seeds))

    def test_pinned_inputs(self):
        for mode, pin in (('probe', 'input.sha256'), ('smoke', 'smoke.sha256')):
            raw = json.dumps(make_probe.build(mode), sort_keys=True, separators=(',', ':')) + '\n'
            self.assertEqual(hashlib.sha256(raw.encode('ascii')).hexdigest(), (HERE / pin).read_text().strip())

    def test_six_hypotheses_stated_in_the_input(self):
        names = ['compact', 'compact_full_count', 'zero_fill', 'zero_fill_kept_count', 'compact_lanes_from_first',
                 'skip_in_place']
        self.assertEqual(list(make_probe.HYPOTHESES), names)
        for item in make_probe.build('probe')['items']:
            if item['kind'] == 'omitnan':
                self.assertEqual(sorted(item['hypotheses']), sorted(names))
                self.assertEqual(item['hypotheses'], make_probe.hypotheses(item['v']))

    def test_every_pair_of_hypotheses_is_separated(self):
        table = make_probe.separation(make_probe.build('probe')['items'])
        self.assertEqual(len(table), 15)
        for pair, ids in table.items():
            self.assertTrue(ids, pair)

    def test_the_v1435_hypotheses_are_unchanged(self):
        # V1435's five rules on V1435's own Z1/Z2 vectors (public 1d9130b6 make_probe.py), and the rule found after it.
        z1 = make_probe.hypotheses(['8000000000000000', '8000000000000000', '7ff8000000000000'])
        self.assertEqual(z1['compact']['sum_omitnan'], '8000000000000000')
        self.assertEqual(z1['zero_fill']['sum_omitnan'], '0000000000000000')
        self.assertEqual(z1['skip_in_place']['sum_omitnan'], '8000000000000000')
        z2 = make_probe.hypotheses(['8000000000000000'] * 49 + ['7ff8000000000000'])
        self.assertEqual(z2['compact']['sum_omitnan'], '0000000000000000')
        self.assertEqual(z2['compact_lanes_from_first']['sum_omitnan'], '8000000000000000')
        self.assertEqual(z2['skip_in_place']['sum_omitnan'], '8000000000000000')
        empty = make_probe.hypotheses(['7ff8000000000000'] * 48)
        self.assertEqual({h['sum_omitnan'] for h in empty.values()}, {'0000000000000000'})
        self.assertEqual({h['nanmean'] for h in empty.values()}, {'fff8000000000000'})

    def test_skip_in_place_is_its_stated_definition(self):
        nan = float('nan')
        # Below 44: kept values in order from the first kept one.
        self.assertEqual(str(make_probe.h_skip_in_place([nan, -0.0, -0.0])), '-0.0')
        self.assertEqual(str(make_probe.h_skip_in_place([nan, nan])), '0.0')
        # From 44: lanes keep their original positions and start from their first kept value; an empty lane is +0.
        lane_one_nan = [nan if i % 4 == 1 else -0.0 for i in range(48)]
        self.assertEqual(str(make_probe.h_skip_in_place(lane_one_nan)), '0.0')
        self.assertEqual(str(make_probe.h_skip_in_place([-0.0] * 49 + [nan])), '-0.0')

    def test_items_the_ruling_asks_for(self):
        items = {i['id']: i for i in make_probe.build('probe')['items']}
        lengths = {i['length'] for i in items.values() if i['id'].startswith('m-')}
        self.assertEqual(lengths, {43, 44, 45, 88, 89})
        for ident in ('z-3-negzero', 'z-88-negzero',                 # all -0, short and long
                      'z-48-negzero-nan-lane', 'm-88-all-of-lane-1',  # an all-NaN lane
                      'm-44-lane-start-0', 'm-89-lane-end',           # NaN at a lane start / end
                      'z-48-all-nan'):
            self.assertIn(ident, items)
        for ident in ('m-43-lane-start-0', 'm-88-lane-start-3'):
            signs = {w[0] in '89abcdef' for w in items[ident]['v'] if w != make_probe.NAN}
            self.assertEqual(signs, {True, False})                    # mixed signs
        plain = [i for i in items.values() if i['kind'] == 'plain']
        self.assertEqual([i['length'] for i in plain], [3, 43, 44, 50, 88])
        for i in plain:
            self.assertEqual(set(i['v']), {'8000000000000000'})
            want = '8000000000000000' if i['length'] < 44 else '0000000000000000'
            self.assertEqual(i['yale_main'], {'sum': want, 'mean': want})

    def test_y_subjects_are_held_in_fold_one(self):
        cases = {c['id']: c for c in make_probe.build('probe')['cases']}
        for ident, word in (('b-y1-nan-fold-one', make_probe.NAN), ('b-y2-inf-fold-one', make_probe.INF),
                            ('b-y3-neg-inf-fold-one', make_probe.NEG_INF)):
            c = cases[ident]
            k = int(make_probe.value(c['k']))
            perm = make_probe.Twister(c['seed']).randperm(c['n'])
            s = int(c['planted'][0].split(':')[1])
            self.assertIn(s, perm[:c['n'] // k])
            self.assertEqual(c['outcome'][s], word)
            nonfinite = [w for w in c['outcome'] if w in (make_probe.NAN, make_probe.INF, make_probe.NEG_INF)]
            self.assertEqual(nonfinite, [word])

    def test_twister_reproduces_v1435_permutations(self):
        # permutation_zero_based as genuine MATLAB recorded it in V1435 (run 49395322428, all four strata identical).
        for seed, n, perm in ((1435076, 1, [0]),
                              (1435075, 2, [0, 1]),
                              (1435077, 20, [10, 1, 7, 18, 6, 16, 12, 8, 0, 14, 9, 2, 17, 3, 19, 11, 4, 5, 13, 15])):
            self.assertEqual(make_probe.Twister(seed).randperm(n), perm)


class Export(unittest.TestCase):
    def test_round_trip_words_and_shapes(self):
        payload = make_probe.build('probe')
        with tempfile.TemporaryDirectory() as tmp:
            src, out = pathlib.Path(tmp) / 'in.json', pathlib.Path(tmp) / 'out'
            src.write_text(json.dumps(payload))
            export_inputs.export(src, out)
            meta = json.loads((out / 'cases.json').read_text())
            self.assertEqual(meta['schema'], 'v1436-matlab-input-v1')
            by_id = {c['id']: c for c in payload['cases']}
            for c in meta['cases']:
                raw = (out / c['file']).read_bytes()
                self.assertEqual(len(raw), 8 * c['n'] * (c['width'] + 1))
                words = [raw[i:i + 8][::-1].hex() for i in range(0, len(raw), 8)]
                src_case = by_id[c['id']]
                self.assertEqual(words, src_case['outcome'] + [w for row in src_case['edges'] for w in row])
                self.assertEqual(c['k_word'], src_case['k'])
            items = {i['id']: i for i in payload['items']}
            for i in meta['items']:
                raw = (out / i['file']).read_bytes()
                self.assertEqual([raw[j:j + 8][::-1].hex() for j in range(0, len(raw), 8)], items[i['id']]['v'])
                self.assertIn(i['kind'], ('omitnan', 'plain'))

    def test_refusals(self):
        payload = make_probe.build('smoke')
        for mutate in (lambda p: p.update(schema='v1435-direct-cpm-cv-probe-input-v1'),
                       lambda p: p['cases'][0].update(id='Bad_ID'),
                       lambda p: p['cases'][0].update(k='nan'),
                       lambda p: p['cases'][0]['planted'].append('x:99:0'),
                       lambda p: p['items'][0].update(kind='other'),
                       lambda p: p['items'][2].update(length=3)):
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
    return dict(schema='v1436-matlab-input-v1', mode='probe', items=[],
                cases=[dict(id='b-control-ordinary', n=4, width=2, k_word=make_probe.word(2.0), planted=[]),
                       dict(id='b-k3-k-nan', n=3, width=2, k_word='fff8000000000000', planted=['y:1'])])


class Rows(unittest.TestCase):
    def test_complete_capture(self):
        pair_gate.check_v1436_rows([control_row(), nan_k_row()], inputs())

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
                pair_gate.check_v1436_rows(rows, inputs())

    def test_capture_error_is_recorded_but_not_for_the_control(self):
        error = dict(id='b-k3-k-nan', capture_status='capture_error', error_id='x:y', error_message='m')
        pair_gate.check_v1436_rows([control_row(), error], inputs())
        with self.assertRaises(GateError):
            pair_gate.check_v1436_rows([dict(error, id='b-control-ordinary'), nan_k_row()], inputs())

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

    def test_plain_rows(self):
        items = [dict(id='z-plain-44', kind='plain', n=0, width=0, length=44, planted=[])]
        plain = dict(id='z-plain-44', kind='plain', status='returned',
                     **{f: packed([44, 1] if f == 'echo' else [1, 1]) for f in pair_gate.PLAIN_FIELDS})
        pair_gate.check_primitive_rows([plain], dict(items=items))
        error = dict(id='z-plain-44', kind='plain', status='capture_error', error_id='x:y', error_message='m')
        pair_gate.check_primitive_rows([error], dict(items=items))
        for mutate in (lambda row: row['echo'].update(shape=[43, 1]),
                       lambda row: row.pop('mean_plain'),
                       lambda row: row.update(sum_omitnan=packed([1, 1])),
                       lambda row: row.update(kind='omitnan'),
                       lambda row: row.update(status='primitive_error')):
            broken = json.loads(json.dumps(plain))
            mutate(broken)
            with self.assertRaises((GateError, KeyError)):
                pair_gate.check_primitive_rows([broken], dict(items=items))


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
        preflight = (HERE / 'v1436_preflight.m').read_text()
        for name in ('corr', 'robustfit', 'nanmean', 'randperm', 'sum', 'mean', 'cpm_cv', 'cpm_train', 'cpm_test',
                     'probe_primitives'):
            self.assertIn(f"'{name}'", preflight)
        for entry in ('run_v1436.m', 'run_v1436_clean.m'):
            self.assertIn('v1436_preflight(root);', (HERE / entry).read_text())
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
            self.assertNotIn('\\&', text)
            files = ' '.join(sorted(p.name for p in HERE.iterdir() if p.is_file()))
            self.assertIn(f'(cd "$d" && sha256sum {files}) >> "$d/out/original_cpu.txt"', text)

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
