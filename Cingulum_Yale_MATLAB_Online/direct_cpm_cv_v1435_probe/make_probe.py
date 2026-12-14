"""V1435 disclosed probe inputs (reference only, certifies nothing). Stdlib only; every scalar is a binary64 word.

Part B: direct Yale cpm_cv calls (captured by capture_direct_cv.m, as V1433).
Part A: plain MATLAB primitives (probe_primitives.m): corr, corr + robustfit, sum/nanmean/mean with 'omitnan'.
Each item names the hypotheses it rules in or out (DESIGN-V1434.md section 3.3, private repo cingulum-cpm). For the
omitnan items the predicted words of every hypothesis are written into the input, so the probe's judgement is
mechanical: exactly one hypothesis must equal MATLAB's word on all four OS x CPU strata.
"""
import argparse
import json
import math
import struct
from pathlib import Path

SCHEMA = 'v1435-direct-cpm-cv-probe-input-v1'
P_THRESHOLD = 0.05
MATLAB_DEFAULT_NAN = 'fff8000000000000'
LANES_FROM = 44


def word(value):
    return struct.pack('>d', value).hex()


def value(hexword):
    return struct.unpack('>d', bytes.fromhex(hexword))[0]


class Stream:
    """SplitMix64, independent of MATLAB's RNG used by the source under test (as V1433)."""

    def __init__(self, seed):
        self.state = seed

    def integer(self):
        self.state = (self.state + 0x9e3779b97f4a7c15) & ((1 << 64) - 1)
        z = self.state
        z = ((z ^ (z >> 30)) * 0xbf58476d1ce4e5b9) & ((1 << 64) - 1)
        z = ((z ^ (z >> 27)) * 0x94d049bb133111eb) & ((1 << 64) - 1)
        return z ^ (z >> 31)

    def uniform(self):
        """Full 53-bit mantissa in [0, 1): sums are not exact, so lane order shows in the words."""
        return (self.integer() >> 11) * 2.0 ** -53


# ---------------------------------------------------------------- data

def cohort(seed, n, width, signs=(1, -1, 0, 0), constant_y=False):
    """y (n words) and x (n rows of width words, subject-major as V1433's 'edges')."""
    rng = Stream(seed)
    latent = [rng.uniform() * 2 - 1 for _ in range(n)]
    y = [0.75 if constant_y else v * 3 + (rng.uniform() - 0.5) * 0.4 for v in latent]
    x = [[signs[j % len(signs)] * latent[s] + (rng.uniform() - 0.5) * 0.6 for j in range(width)]
         for s in range(n)]
    return [word(v) for v in y], [[word(v) for v in row] for row in x]


def plant(y, x, spots):
    """spots: list of (where, word); where is ('y', s) or ('x', s, e), zero-based."""
    planted = []
    for where, hexword in spots:
        if where[0] == 'y':
            y[where[1]] = hexword
            planted.append(f'y:{where[1]}')
        else:
            x[where[1]][where[2]] = hexword
            planted.append(f'x:{where[1]}:{where[2]}')
    return planted


NAN = '7ff8000000000000'
NAN_NEG = 'fff8000000000000'
NAN_PAY = '7ff8000000000a5a'
NAN_PAY_NEG = 'fff8000000000a5a'
SNAN = '7ff0000000000a5a'
SNAN_NEG = 'fff0000000000a5a'
INF = '7ff0000000000000'
NEG_INF = 'fff0000000000000'

# ---------------------------------------------------------------- omitnan hypotheses


def matlab_sum(values, count, lanes_from_first=False):
    """The measured R2026b column sum (V1377 and the 679-case sum battery): below 44 values sequential from the first
    value; from 44, four interleaved lanes from +0, reduced ((l0 + l1) + l2) + l3. 'count' picks the branch.
    lanes_from_first: the alternative where each lane starts from its first value, not +0 (differs only in the sign
    of a zero)."""
    if count < LANES_FROM:
        total = None
        for v in values:
            total = v if total is None else total + v
        return 0.0 if total is None else total
    lanes = [None, None, None, None] if lanes_from_first else [0.0, 0.0, 0.0, 0.0]
    for i, v in enumerate(values):
        lanes[i % 4] = v if lanes[i % 4] is None else lanes[i % 4] + v
    lanes = [0.0 if lane is None else lane for lane in lanes]
    return ((lanes[0] + lanes[1]) + lanes[2]) + lanes[3]


def hypotheses(words):
    """Predicted sum(.., 'omitnan') and nanmean words under each hypothesis (section 3.3, L and Z)."""
    vals = [value(w) for w in words]
    kept = [v for v in vals if not math.isnan(v)]
    filled = [0.0 if math.isnan(v) else v for v in vals]
    sums = {
        'compact': matlab_sum(kept, len(kept)),                 # drop NaN, lanes chosen by the kept count
        'compact_full_count': matlab_sum(kept, len(vals)),      # drop NaN, lanes chosen by the full length
        'zero_fill': matlab_sum(filled, len(vals)),             # NaN -> +0 in place, lanes on original positions
        'zero_fill_kept_count': matlab_sum(filled, len(kept)),  # NaN -> +0 in place, branch by the kept count
        'compact_lanes_from_first': matlab_sum(kept, len(kept), lanes_from_first=True),
    }
    out = {}
    for name, total in sums.items():
        mean = MATLAB_DEFAULT_NAN if not kept else word(total / len(kept))
        out[name] = {'sum_omitnan': word(total), 'nanmean': mean}
    if not kept:
        # All NaN: 0/0 gives MATLAB's default NaN under every hypothesis above; the alternative carries the input NaN.
        first = next(w for w in words)
        out['carry_input_nan'] = {'sum_omitnan': word(0.0), 'nanmean': first}
    return out


def distinct(hyp):
    return len({(h['sum_omitnan'], h['nanmean']) for h in hyp.values()}) > 1


def nan_positions(kind, length):
    return {'first': [0], 'second': [1], 'fourth': [3], 'middle': [length // 2], 'last': [length - 1],
            'two': [2, length - 5], 'half': list(range(1, length, 2))}[kind]


def lane_vector(rng, length, positions):
    v = []
    for _ in range(length):
        exponent = int(rng.uniform() * 17) - 8
        v.append(word((rng.uniform() - 0.5) * 2.0 ** exponent))
    for p in positions:
        v[p] = NAN
    return v


LANE_KINDS = ('first', 'second', 'fourth', 'middle', 'two', 'half', 'last')
# Preferred NaN positions per length, so every kind appears; a kind whose hypotheses agree structurally (for example
# 'last' from 45 on: the trailing +0 lands in a lane after every kept value) falls back to the next unused kind.
LANE_PLAN = {44: ('first', 'second', 'last'), 45: ('fourth', 'middle', 'two'), 46: ('first', 'half', 'middle'),
             47: ('second', 'two', 'fourth'), 48: ('first', 'middle', 'half'), 52: ('fourth', 'two', 'last'),
             64: ('second', 'half', 'middle'), 100: ('first', 'two', 'half'), 257: ('middle', 'fourth', 'half'),
             1000: ('second', 'two', 'half')}
LANE_LENGTHS = tuple(LANE_PLAN)


def lane_items(seed_of):
    """30 items: three per length, the first position kinds whose hypotheses can differ, values redrawn until they
    do (at most 64 draws; a kind whose hypotheses agree structurally is skipped)."""
    items = []
    for length in LANE_LENGTHS:
        taken = 0
        for kind in LANE_PLAN[length] + tuple(k for k in LANE_KINDS if k not in LANE_PLAN[length]):
            if taken == 3:
                break
            ident = f'l-{length}-{kind}'
            seed = seed_of(ident)
            rng = Stream(seed)
            for _ in range(64):
                v = lane_vector(rng, length, nan_positions(kind, length))
                hyp = hypotheses(v)
                if hyp['compact'] != hyp['zero_fill']:
                    break
            else:
                continue
            items.append(dict(id=ident, item=f'L{len(items) + 1}', kind='omitnan', data_seed=seed,
                              length=length, v=v, hypotheses=hyp))
            taken += 1
        if taken != 3:
            raise ValueError(f'length {length}: only {taken} discriminating items')
    return items


def zero_items(seed_of):
    z1 = ['8000000000000000', '8000000000000000', NAN]
    z2 = ['8000000000000000'] * 49 + [NAN]
    allnan = [NAN] * 5
    spec = (('z1-negzero-sum-short', 'Z1', z1), ('z2-negzero-sum-long', 'Z2', z2),
            ('z3-negzero-mean-short', 'Z3', z1), ('z4-negzero-mean-long', 'Z4', z2),
            ('z5-all-nan-mean', 'Z5', allnan))
    return [dict(id=i, item=label, kind='omitnan', data_seed=seed_of(i), length=len(v), v=list(v),
                 hypotheses=hypotheses(v)) for i, label, v in spec]


# ---------------------------------------------------------------- part A corr items

def corr_item(ident, label, seed, spots, kind='corr', constant_y=False, width=4, n=12):
    y, x = cohort(seed, n, width, signs=(1, -1, 1, 0), constant_y=constant_y)
    planted = plant(y, x, spots)
    return dict(id=ident, item=label, kind=kind, data_seed=seed, n=n, width=width, y=y, x=x, planted=planted)


def part_a(seed_of):
    items = []
    add = items.append
    for label, ident, hexword in (('N1', 'n1-x-nan-default', NAN_NEG), ('N2', 'n2-x-nan-payload', NAN_PAY),
                                  ('N3', 'n3-x-nan-payload-neg', NAN_PAY_NEG), ('N5', 'n5-x-snan', SNAN),
                                  ('N6', 'n6-x-snan-neg', SNAN_NEG)):
        add(corr_item(ident, label, seed_of(ident), [(('x', 3, 0), hexword)]))
    add(corr_item('n4-x-two-nans', 'N4', seed_of('n4-x-two-nans'),
                  [(('x', 2, 0), NAN), (('x', 5, 0), NAN_PAY_NEG), (('x', 2, 1), NAN_PAY_NEG), (('x', 5, 1), NAN)]))
    for label, ident, spots in (
            ('Y1', 'y1-y-nan', [(('y', 4), NAN)]), ('Y2', 'y2-y-nan-default', [(('y', 4), NAN_NEG)]),
            ('Y3', 'y3-y-nan-payload', [(('y', 4), NAN_PAY)]), ('Y4', 'y4-y-inf', [(('y', 4), INF)]),
            ('Y5', 'y5-y-neg-inf', [(('y', 4), NEG_INF)]), ('Y6', 'y6-y-nan-inf', [(('y', 4), NAN), (('y', 9), INF)])):
        add(corr_item(ident, label, seed_of(ident), spots, kind='corr_robustfit'))
    for label, ident, spots in (
            ('E1', 'e1-nan-then-inf', [(('x', 2, 0), NAN), (('x', 5, 0), INF)]),
            ('E2', 'e2-inf-then-nan', [(('x', 2, 0), INF), (('x', 5, 0), NAN)]),
            ('E3', 'e3-nan-neg-inf', [(('x', 2, 0), NAN), (('x', 5, 0), NEG_INF)]),
            ('E4', 'e4-inf-neg-inf', [(('x', 2, 0), INF), (('x', 5, 0), NEG_INF)])):
        add(corr_item(ident, label, seed_of(ident), spots))
    add(corr_item('c1-nan-constant-y', 'C1', seed_of('c1-nan-constant-y'), [(('x', 3, 0), NAN)], constant_y=True))
    add(corr_item('c2-inf-constant-y', 'C2', seed_of('c2-inf-constant-y'), [(('x', 3, 0), INF)], constant_y=True))
    items += lane_items(seed_of)
    items += zero_items(seed_of)
    return items


# ---------------------------------------------------------------- part B direct cpm_cv cases

def direct(ident, label, seed, n, k, width, spots=(), signs=(1, -1, 0, 0), constant_y=False):
    y, x = cohort(seed, n, width, signs=signs, constant_y=constant_y)
    planted = plant(y, x, list(spots))
    return dict(id=ident, item=label, data_seed=seed, seed=seed, n=n, width=width, k=word(k),
                p_threshold=word(P_THRESHOLD), outcome=y, edges=x, planted=planted)


def part_b(seed_of):
    cases = []
    add = cases.append
    base = dict(n=25, k=5, width=28)
    for label, ident, hexword in (('N1', 'b-n1-x-nan-default', NAN_NEG), ('N2', 'b-n2-x-nan-payload', NAN_PAY),
                                  ('N3', 'b-n3-x-nan-payload-neg', NAN_PAY_NEG), ('N5', 'b-n5-x-snan', SNAN),
                                  ('N6', 'b-n6-x-snan-neg', SNAN_NEG)):
        add(direct(ident, label, seed_of(ident), spots=[(('x', 3, 0), hexword)], **base))
    add(direct('b-n4-x-two-nans', 'N4', seed_of('b-n4-x-two-nans'),
               spots=[(('x', 3, 0), NAN), (('x', 7, 0), NAN_PAY_NEG), (('x', 3, 1), NAN_PAY_NEG), (('x', 7, 1), NAN)],
               **base))
    for label, ident, spots in (
            ('Y1', 'b-y1-y-nan', [(('y', 4), NAN)]), ('Y2', 'b-y2-y-nan-default', [(('y', 4), NAN_NEG)]),
            ('Y3', 'b-y3-y-nan-payload', [(('y', 4), NAN_PAY)]), ('Y4', 'b-y4-y-inf', [(('y', 4), INF)]),
            ('Y5', 'b-y5-y-neg-inf', [(('y', 4), NEG_INF)]),
            ('Y6', 'b-y6-y-nan-inf', [(('y', 4), NAN), (('y', 9), INF)])):
        add(direct(ident, label, seed_of(ident), spots=spots, **base))
    for label, ident, spots in (
            ('E1', 'b-e1-nan-then-inf', [(('x', 3, 0), NAN), (('x', 7, 0), INF)]),
            ('E2', 'b-e2-inf-then-nan', [(('x', 3, 0), INF), (('x', 7, 0), NAN)]),
            ('E3', 'b-e3-nan-neg-inf', [(('x', 3, 0), NAN), (('x', 7, 0), NEG_INF)]),
            ('E4', 'b-e4-inf-neg-inf', [(('x', 3, 0), INF), (('x', 7, 0), NEG_INF)])):
        add(direct(ident, label, seed_of(ident), spots=spots, **base))
    add(direct('b-c1-nan-constant-y', 'C1', seed_of('b-c1-nan-constant-y'), 20, 4, 28,
               spots=[(('x', 3, 0), NAN)], constant_y=True))
    add(direct('b-c2-inf-constant-y', 'C2', seed_of('b-c2-inf-constant-y'), 20, 4, 28,
               spots=[(('x', 3, 0), INF)], constant_y=True))
    add(direct('b-l-positive-lanes', 'LB1', seed_of('b-l-positive-lanes'), 40, 4, 190,
               spots=[(('x', 5, 0), NAN)], signs=(1, 1, -1, 0)))
    add(direct('b-l-negative-lanes', 'LB2', seed_of('b-l-negative-lanes'), 40, 4, 190,
               spots=[(('x', 6, 1), NAN)], signs=(1, -1, -1, 0)))
    add(direct('b-s1-one-subject-train', 'S1', seed_of('b-s1-one-subject-train'), 2, 2, 28))
    add(direct('b-s2-one-subject', 'S2', seed_of('b-s2-one-subject'), 1, 1, 28))
    add(direct('b-s3-one-edge', 'S3', seed_of('b-s3-one-edge'), 20, 4, 1))
    add(direct('b-s4-no-edges', 'S4', seed_of('b-s4-no-edges'), 20, 4, 0))
    add(direct('b-s5-no-subjects', 'S5', seed_of('b-s5-no-subjects'), 0, 2, 28))
    for label, ident, k in (('K1', 'b-k1-k-two-and-a-half', 2.5), ('K2', 'b-k2-k-negative', -2.0),
                            ('K3', 'b-k3-k-nan', math.nan), ('K4', 'b-k4-k-inf', math.inf)):
        add(direct(ident, label, seed_of(ident), 25, k, 28))
    add(direct('b-control-ordinary', 'control', seed_of('b-control-ordinary'), 24, 4, 28))
    return cases


def fix_k_nan(cases):
    """K3 uses MATLAB's own NaN literal (fff8000000000000), the value V1389/V1391 passed as kfolds."""
    for c in cases:
        if c['item'] == 'K3':
            c['k'] = NAN_NEG
    return cases


# ---------------------------------------------------------------- modes

PROBE_BASE = 1435001
SMOKE_BASE = 1435101
SMOKE_ITEMS = ('N2', 'Y1')        # part A + part B each
SMOKE_LANE = 'l-48-first'         # part A only
SMOKE_CASES = 3                   # b-n2, b-y1, the ordinary control
SMOKE_PRIMITIVES = 3              # n2, y1, the L = 48 lane item
PROBE_CASES = 30                  # 29 part-B probe calls + the ordinary control
PROBE_PRIMITIVES = 53             # N 6, Y 6, E 4, C 2, L 30, Z 5


def build(mode):
    names = []

    def seed_of(ident):
        if ident in names:
            raise ValueError(f'duplicate id {ident}')
        names.append(ident)
        return (SMOKE_BASE if mode == 'smoke' else PROBE_BASE) + len(names) - 1

    if mode == 'probe':
        items = part_a(seed_of)
        cases = fix_k_nan(part_b(seed_of))
        if (len(cases), len(items)) != (PROBE_CASES, PROBE_PRIMITIVES):
            raise ValueError('probe counts')
        if len(names) > 99:
            raise ValueError('seed range')
    else:
        items = [corr_item('n2-x-nan-payload', 'N2', seed_of('n2-x-nan-payload'), [(('x', 3, 0), NAN_PAY)]),
                 corr_item('y1-y-nan', 'Y1', seed_of('y1-y-nan'), [(('y', 4), NAN)], kind='corr_robustfit')]
        lane = [i for i in lane_items(lambda ident: 0) if i['id'] == SMOKE_LANE][0]
        rng_seed = seed_of(SMOKE_LANE)
        rng = Stream(rng_seed)
        for _ in range(64):
            v = lane_vector(rng, 48, nan_positions('first', 48))
            hyp = hypotheses(v)
            if hyp['compact'] != hyp['zero_fill']:
                break
        else:
            raise ValueError('smoke lane item')
        items.append(dict(lane, data_seed=rng_seed, v=v, hypotheses=hyp))
        base = dict(n=25, k=5, width=28)
        cases = [direct('b-n2-x-nan-payload', 'N2', seed_of('b-n2-x-nan-payload'), spots=[(('x', 3, 0), NAN_PAY)], **base),
                 direct('b-y1-y-nan', 'Y1', seed_of('b-y1-y-nan'), spots=[(('y', 4), NAN)], **base),
                 direct('b-control-ordinary', 'control', seed_of('b-control-ordinary'), 24, 4, 28)]
        if (len(cases), len(items)) != (SMOKE_CASES, SMOKE_PRIMITIVES):
            raise ValueError('smoke counts')
    return dict(schema=SCHEMA, mode=mode, cases=cases, items=items)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=['smoke', 'probe'])
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    with args.output.open('x', encoding='ascii', newline='\n') as out:
        json.dump(build(args.mode), out, sort_keys=True, separators=(',', ':'))
        out.write('\n')


if __name__ == '__main__':
    main()
