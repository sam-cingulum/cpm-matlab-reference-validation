"""V1436 disclosed lane-rule probe inputs (reference only, certifies nothing). Stdlib only; every scalar is a binary64
word.

V1435 (run 49395322428) rejected every stated hypothesis for MATLAB R2026b's `sum(v, 'omitnan')` / `nanmean(v)` lane
order: zero_fill fitted all 30 L items but MATLAB returned -0 where it predicted +0 (Z1-Z4). A rule found afterwards
(skip_in_place) fitted all 35 items; it is NOT accepted from V1435 (lead ruling, 15 Dec 2026). V1436 states it here,
as executable code, beside the five V1435 hypotheses, BEFORE any run, on fresh seeds, with items chosen so that every
pair of the six hypotheses has at least one separating item (`separation()`; test_v1436.py checks it). A rule is
accepted only by DESIGN-V1434 section 3.4: exact echoes, byte-identical words on all four OS x CPU strata, and exactly
one hypothesis matching every item.

Part A (probe_primitives.m): omitnan items (with every hypothesis's predicted words) and recorded-only plain-sum items
(all -0 columns, no NaN; each carries the word certified yale_main's plain sum predicts, so a difference is a stop).
Part B (capture_direct_cv.m, as V1435): direct Yale cpm_cv calls. Y subjects are forced into fold 1's held set (a NaN,
+Inf and -Inf response), which V1435 did not do; plus two lane cohorts and an ordinary control.
"""
import argparse
import json
import struct
from pathlib import Path

SCHEMA = 'v1436-direct-cpm-cv-probe-input-v1'
P_THRESHOLD = 0.05
MATLAB_DEFAULT_NAN = 'fff8000000000000'
LANES_FROM = 44
NAN = '7ff8000000000000'
INF = '7ff0000000000000'
NEG_INF = 'fff0000000000000'
NEG_ZERO = '8000000000000000'


def word(value):
    return struct.pack('>d', value).hex()


def value(hexword):
    return struct.unpack('>d', bytes.fromhex(hexword))[0]


def is_nan(v):
    return v != v


class Stream:
    """SplitMix64, independent of MATLAB's RNG used by the source under test (as V1433, V1435)."""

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


class Twister:
    """MATLAB's rng(seed, 'twister') and one-argument randperm (MT19937 init_genrand, rand = genrand_res53, randperm =
    the order of n draws). Used only to place a Y subject in fold 1; it reproduced all 30 permutations V1435 recorded
    (test_v1436.py holds three of them)."""

    def __init__(self, seed):
        mt = [0] * 624
        mt[0] = seed if seed else 5489
        for i in range(1, 624):
            prev = mt[i - 1]
            mt[i] = (1812433253 * (prev ^ (prev >> 30)) + i) & 0xffffffff
        self.mt, self.index = mt, 624

    def _word(self):
        mt = self.mt
        if self.index == 624:
            for i in range(624):
                bits = (mt[i] & 0x80000000) | (mt[(i + 1) % 624] & 0x7fffffff)
                mt[i] = mt[(i + 397) % 624] ^ (bits >> 1) ^ (0x9908b0df if bits & 1 else 0)
            self.index = 0
        y = mt[self.index]
        self.index += 1
        y ^= y >> 11
        y ^= (y << 7) & 0x9d2c5680
        y ^= (y << 15) & 0xefc60000
        return y ^ (y >> 18)

    def uniform(self):
        high, low = self._word() >> 5, self._word() >> 6
        return ((high << 26) | low) / float(1 << 53)

    def randperm(self, n):
        keys = [(self.uniform(), i) for i in range(n)]
        return [i for _, i in sorted(keys)]


# ---------------------------------------------------------------- the six hypotheses (executable, stated before the run)

def _sequential(values):
    total = None
    for v in values:
        total = v if total is None else total + v
    return 0.0 if total is None else total


def _lanes(indexed, from_first):
    """Four interleaved lanes by the given positions, reduced ((l0 + l1) + l2) + l3. A lane starts at +0, or (from_first)
    at its first value, and a lane with no value is +0."""
    lanes = [None] * 4 if from_first else [0.0] * 4
    for position, v in indexed:
        lane = position % 4
        lanes[lane] = v if lanes[lane] is None else lanes[lane] + v
    lanes = [0.0 if lane is None else lane for lane in lanes]
    return ((lanes[0] + lanes[1]) + lanes[2]) + lanes[3]


def _matlab_sum(values, count, from_first=False):
    """The measured R2026b column sum (V1377, the 679-case sum battery): below 44 values sequential from the first value;
    from 44, four lanes. 'count' picks the branch."""
    if count < LANES_FROM:
        return _sequential(values)
    return _lanes(enumerate(values), from_first)


def h_compact(vals):
    kept = [v for v in vals if not is_nan(v)]
    return _matlab_sum(kept, len(kept))


def h_compact_full_count(vals):
    kept = [v for v in vals if not is_nan(v)]
    return _matlab_sum(kept, len(vals))


def h_zero_fill(vals):
    return _matlab_sum([0.0 if is_nan(v) else v for v in vals], len(vals))


def h_zero_fill_kept_count(vals):
    kept = sum(1 for v in vals if not is_nan(v))
    return _matlab_sum([0.0 if is_nan(v) else v for v in vals], kept)


def h_compact_lanes_from_first(vals):
    kept = [v for v in vals if not is_nan(v)]
    return _matlab_sum(kept, len(kept), from_first=True)


def h_skip_in_place(vals):
    """Found after V1435 (fitted its 35 items), stated here unchanged: each NaN is skipped where it stands; the branch is
    chosen by the full length; below 44 the kept values are summed in order from the first kept value; from 44 each of
    the four lanes keeps its original positions and starts from its first kept value; a lane, or a column, with nothing
    kept is +0."""
    if len(vals) < LANES_FROM:
        return _sequential(v for v in vals if not is_nan(v))
    return _lanes(((i, v) for i, v in enumerate(vals) if not is_nan(v)), from_first=True)


HYPOTHESES = {
    'compact': h_compact,
    'compact_full_count': h_compact_full_count,
    'zero_fill': h_zero_fill,
    'zero_fill_kept_count': h_zero_fill_kept_count,
    'compact_lanes_from_first': h_compact_lanes_from_first,
    'skip_in_place': h_skip_in_place,
}


def hypotheses(words):
    """Predicted sum(.., 'omitnan') and nanmean words under each hypothesis. nanmean = that sum over the kept count;
    with nothing kept, 0/0 = MATLAB's default NaN (V1435 Z5) under every hypothesis."""
    vals = [value(w) for w in words]
    kept = sum(1 for v in vals if not is_nan(v))
    out = {}
    for name, rule in HYPOTHESES.items():
        total = rule(vals)
        out[name] = {'sum_omitnan': word(total),
                     'nanmean': MATLAB_DEFAULT_NAN if not kept else word(total / kept)}
    return out


def yale_main_plain(words):
    """Certified yale_main's plain sum and mean (cpm-core matlab_binary64::finite_sum): sequential from the first value
    below 44, four lanes from +0 from 44. Recorded beside MATLAB's words; a difference is a stop, never a fix."""
    vals = [value(w) for w in words]
    total = _matlab_sum(vals, len(vals))
    return {'sum': word(total), 'mean': word(total / len(vals))}


def separation(items):
    """For every pair of hypotheses, the ids of the omitnan items where their (sum, nanmean) words differ."""
    names = list(HYPOTHESES)
    table = {}
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            table[f'{a} / {b}'] = [it['id'] for it in items if it['kind'] == 'omitnan'
                                   and it['hypotheses'][a] != it['hypotheses'][b]]
    return table


# ---------------------------------------------------------------- part A items

def mixed(rng, length):
    """Mixed signs over 17 binades with full mantissas, so the order of every addition shows in the words."""
    v = []
    for _ in range(length):
        exponent = int(rng.uniform() * 17) - 8
        v.append(word((rng.uniform() - 0.5) * 2.0 ** exponent))
    return v


NAN_PLACES = {
    'lane-start-0': lambda n: [0],
    'lane-start-1': lambda n: [1],
    'lane-start-3': lambda n: [3],
    'lane-end': lambda n: [n - 1],
    'last-four': lambda n: [n - 4, n - 3, n - 2, n - 1],
    'two-lanes': lambda n: [2, n - 5],
    'all-of-lane-1': lambda n: list(range(1, n, 4)),
}

# (length, NaN places) of the mixed-sign items, around the 44-value branch.
MIXED_PLAN = (
    (43, 'lane-start-0'), (43, 'lane-end'),
    (44, 'lane-start-0'), (44, 'lane-start-3'), (44, 'lane-end'),
    (45, 'lane-start-1'), (45, 'two-lanes'), (45, 'lane-end'),
    (88, 'lane-start-0'), (88, 'lane-start-3'), (88, 'last-four'), (88, 'all-of-lane-1'),
    (89, 'lane-start-1'), (89, 'two-lanes'), (89, 'lane-end'), (89, 'all-of-lane-1'),
)


def omitnan_item(ident, label, seed, v):
    return dict(id=ident, item=label, kind='omitnan', data_seed=seed, length=len(v), v=v, hypotheses=hypotheses(v))


def mixed_items(seed_of):
    items = []
    for length, place in MIXED_PLAN:
        ident = f'm-{length}-{place}'
        seed = seed_of(ident)
        rng = Stream(seed)
        for _ in range(64):
            v = mixed(rng, length)
            for p in NAN_PLACES[place](length):
                v[p] = NAN
            hyp = hypotheses(v)
            # Redraw until the item tells apart every pair its NaN placement can (values that happen to sum the same
            # under two orders would hide a difference the placement allows).
            if len({(h['sum_omitnan'], h['nanmean']) for h in hyp.values()}) == distinct_possible(length, place):
                break
        else:
            raise ValueError(f'{ident}: no draw separated the hypotheses')
        items.append(omitnan_item(ident, f'M{len(items) + 1}', seed, v))
    return items


def distinct_possible(length, place):
    """How many distinct (sum, nanmean) words the six hypotheses can give for this length and NaN placement with nonzero
    mixed values (signed zeros aside): computed structurally on symbolic positions, independent of the values."""
    marks = [0] * length
    for p in NAN_PLACES[place](length):
        marks[p] = 1
    kept = length - sum(marks)
    orders = set()
    full_lanes = length >= LANES_FROM
    kept_lanes = kept >= LANES_FROM
    positions = [i for i in range(length) if not marks[i]]
    # Each hypothesis as its summation structure over kept positions (zero fills and lane starts aside).
    orders.add(('seq',) if not kept_lanes else ('lanes', tuple(i % 4 for i in range(kept))))           # compact
    orders.add(('seq',) if not full_lanes else ('lanes', tuple(i % 4 for i in range(kept))))           # compact_full_count
    orders.add(('seq',) if not full_lanes else ('lanes', tuple(p % 4 for p in positions)))             # zero_fill, skip
    orders.add(('seq',) if not kept_lanes else ('lanes', tuple(p % 4 for p in positions)))             # zero_fill_kept_count
    return len(orders)


def zero_items(seed_of):
    """Signed zeros beside NaN: all -0 lanes, short and long, an all-NaN lane, and an all-NaN column."""
    spec = (
        ('z-3-negzero', 'Z1', [NEG_ZERO, NEG_ZERO, NAN]),
        ('z-43-negzero', 'Z2', [NEG_ZERO] * 42 + [NAN]),
        ('z-44-negzero', 'Z3', [NEG_ZERO] * 43 + [NAN]),
        ('z-44-negzero-first', 'Z4', [NAN] + [NEG_ZERO] * 43),
        ('z-50-negzero', 'Z5', [NEG_ZERO] * 49 + [NAN]),
        ('z-88-negzero', 'Z6', [NAN] + [NEG_ZERO] * 87),
        ('z-89-negzero', 'Z7', [NEG_ZERO] * 88 + [NAN]),
        ('z-48-negzero-nan-lane', 'Z8', [NAN if i % 4 == 1 else NEG_ZERO for i in range(48)]),
        ('z-88-negzero-nan-lane', 'Z9', [NAN if i % 4 == 3 else NEG_ZERO for i in range(88)]),
        ('z-48-all-nan', 'Z10', [NAN] * 48),
        ('z-5-all-nan', 'Z11', [NAN] * 5),
    )
    return [omitnan_item(ident, label, seed_of(ident), list(v)) for ident, label, v in spec]


def lane_mixed_zero_items(seed_of):
    """An all-NaN lane beside lanes that hold mixed values: lane starts and the +0 of an empty lane both show."""
    items = []
    for length, nan_lane in ((48, 2), (89, 0)):
        ident = f'n-{length}-nan-lane-{nan_lane}'
        seed = seed_of(ident)
        v = mixed(Stream(seed), length)
        for i in range(nan_lane, length, 4):
            v[i] = NAN
        items.append(omitnan_item(ident, f'N{len(items) + 1}', seed, v))
    return items


def plain_items(seed_of):
    """Recorded only: all -0 columns with no NaN. yale_main's plain sum gives -0 below 44 and +0 from 44."""
    items = []
    for length in (3, 43, 44, 50, 88):
        ident = f'p-{length}-negzero'
        v = [NEG_ZERO] * length
        items.append(dict(id=ident, item=f'P{len(items) + 1}', kind='plain', data_seed=seed_of(ident), length=length,
                          v=v, yale_main=yale_main_plain(v)))
    return items


# ---------------------------------------------------------------- part B direct cpm_cv cases

def cohort(seed, n, width, signs=(1, -1, 0, 0)):
    """y (n words) and x (n rows of width words, subject-major as V1433's 'edges')."""
    rng = Stream(seed)
    latent = [rng.uniform() * 2 - 1 for _ in range(n)]
    y = [v * 3 + (rng.uniform() - 0.5) * 0.4 for v in latent]
    x = [[signs[j % len(signs)] * latent[s] + (rng.uniform() - 0.5) * 0.6 for j in range(width)] for s in range(n)]
    return [word(v) for v in y], [[word(v) for v in row] for row in x]


def direct(ident, label, seed, n, k, width, spots=(), signs=(1, -1, 0, 0)):
    y, x = cohort(seed, n, width, signs=signs)
    planted = []
    for where, hexword in spots:
        if where[0] == 'y':
            y[where[1]] = hexword
            planted.append(f'y:{where[1]}')
        else:
            x[where[1]][where[2]] = hexword
            planted.append(f'x:{where[1]}:{where[2]}')
    return dict(id=ident, item=label, data_seed=seed, seed=seed, n=n, width=width, k=word(k),
                p_threshold=word(P_THRESHOLD), outcome=y, edges=x, planted=planted)


def fold_one_subject(seed, n):
    """The first subject of fold 1's held set: cpm_cv draws randperm(n) right after rng(seed, 'twister')."""
    return Twister(seed).randperm(n)[0]


def part_b(seed_of, smoke=False):
    cases = []
    base = dict(n=25, k=5, width=28)
    plan = (('Y1', 'b-y1-nan-fold-one', NAN), ('Y2', 'b-y2-inf-fold-one', INF), ('Y3', 'b-y3-neg-inf-fold-one', NEG_INF))
    for label, ident, hexword in plan[:1] if smoke else plan:
        seed = seed_of(ident)
        s = fold_one_subject(seed, base['n'])
        cases.append(direct(ident, label, seed, spots=[(('y', s), hexword)], **base))
    if not smoke:
        cases.append(direct('b-l-positive-lanes', 'LB1', seed_of('b-l-positive-lanes'), 40, 4, 190,
                            spots=[(('x', 5, 0), NAN)], signs=(1, 1, -1, 0)))
        cases.append(direct('b-l-negative-lanes', 'LB2', seed_of('b-l-negative-lanes'), 40, 4, 190,
                            spots=[(('x', 6, 1), NAN)], signs=(1, -1, -1, 0)))
    cases.append(direct('b-control-ordinary', 'control', seed_of('b-control-ordinary'), 24, 4, 28))
    return cases


# ---------------------------------------------------------------- modes

PROBE_BASE = 1436001
SMOKE_BASE = 1436101
PROBE_CASES = 6           # Y1-Y3 forced into fold 1, LB1, LB2, the ordinary control
PROBE_PRIMITIVES = 34     # 16 mixed, 11 signed-zero / all-NaN, 2 NaN-lane mixed, 5 plain recorded-only
SMOKE_CASES = 2           # Y1 forced into fold 1, the ordinary control
SMOKE_PRIMITIVES = 3      # m-88-all-of-lane-1, z-50-negzero, p-88-negzero


def build(mode):
    names = []

    def seed_of(ident):
        if ident in names:
            raise ValueError(f'duplicate id {ident}')
        names.append(ident)
        return (SMOKE_BASE if mode == 'smoke' else PROBE_BASE) + len(names) - 1

    if mode == 'probe':
        items = mixed_items(seed_of) + zero_items(seed_of) + lane_mixed_zero_items(seed_of) + plain_items(seed_of)
        cases = part_b(seed_of)
        if (len(cases), len(items)) != (PROBE_CASES, PROBE_PRIMITIVES):
            raise ValueError('probe counts')
        table = separation(items)
        unseparated = [pair for pair, ids in table.items() if not ids]
        if unseparated:
            raise ValueError(f'pairs with no separating item: {unseparated}')
    else:
        seed = seed_of('m-88-all-of-lane-1')
        v = mixed(Stream(seed), 88)
        for p in NAN_PLACES['all-of-lane-1'](88):
            v[p] = NAN
        items = [omitnan_item('m-88-all-of-lane-1', 'M12', seed, v),
                 omitnan_item('z-50-negzero', 'Z5', seed_of('z-50-negzero'), [NEG_ZERO] * 49 + [NAN])]
        ident = 'p-88-negzero'
        items.append(dict(id=ident, item='P5', kind='plain', data_seed=seed_of(ident), length=88, v=[NEG_ZERO] * 88,
                          yale_main=yale_main_plain([NEG_ZERO] * 88)))
        cases = part_b(seed_of, smoke=True)
        if (len(cases), len(items)) != (SMOKE_CASES, SMOKE_PRIMITIVES):
            raise ValueError('smoke counts')
    if len(names) > 99:
        raise ValueError('seed range')
    return dict(schema=SCHEMA, mode=mode, cases=cases, items=items)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=['smoke', 'probe', 'separation'])
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    if args.mode == 'separation':
        payload = separation(build('probe')['items'])
    else:
        payload = build(args.mode)
    with args.output.open('x', encoding='ascii', newline='\n') as out:
        json.dump(payload, out, sort_keys=True, separators=(',', ':'))
        out.write('\n')


if __name__ == '__main__':
    main()
