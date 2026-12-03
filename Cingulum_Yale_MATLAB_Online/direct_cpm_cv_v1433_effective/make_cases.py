"""Independent synthetic input design. All scalars serialized as binary64 words."""
import argparse
import json
import struct
from pathlib import Path

# (name, subjects, folds, parcels, mode, MATLAB seed override)
HOLDOUT = (
    ('divisible', 24, 4, 8, 'mixed', None),
    ('remainder', 29, 4, 9, 'mixed', None),
    ('loo', 17, 17, 9, 'mixed', None),
    ('outliers', 39, 5, 10, 'outliers', None),
    ('scaled', 40, 8, 10, 'scaled', None),
    ('correlated', 63, 6, 11, 'correlated', None),
    ('seed-zero', 36, 3, 8, 'mixed', 0),
    ('seed-one', 35, 7, 8, 'mixed', 1),
    ('wide-300', 25, 4, 25, 'mixed', None),
    ('wide-528', 37, 6, 33, 'mixed', None),
    ('wide-990', 48, 5, 45, 'mixed', None),
    ('wide-1081', 53, 7, 47, 'mixed', None),
    ('wide-2080', 65, 8, 65, 'mixed', None),
    ('wide-4095', 43, 6, 91, 'mixed', None),
    ('near-rank', 31, 5, 55, 'near-rank', None),
    ('near-threshold', 47, 7, 79, 'near-threshold', None),
    ('empty-positive', 21, 3, 8, 'negative-only', None),
    ('empty-negative', 22, 4, 8, 'positive-only', None),
    ('constant-y', 20, 4, 8, 'constant-y', None),
    ('constant-edges', 20, 4, 8, 'constant-edges', None),
    ('nonfinite', 25, 5, 8, 'nonfinite', None),
    ('small-train', 8, 2, 8, 'mixed', None),
    ('invalid-arguments', 20, 4, 8, 'invalid-arguments', None),
    ('adapter-contract', 20, 4, 8, 'adapter-contract', None),
)
SMOKE = (
    ('smoke-divisible', 20, 4, 8, 'mixed', None),
    ('smoke-remainder', 19, 4, 9, 'mixed', None),
    ('smoke-wide', 25, 5, 25, 'mixed', None),
    ('smoke-constant', 18, 3, 8, 'constant-y', None),
)


def word(value):
    return struct.pack('>d', value).hex()


class Stream:
    """SplitMix64, independent of MATLAB's RNG used by the source under test."""
    def __init__(self, seed):
        self.state = seed

    def integer(self):
        self.state = (self.state + 0x9e3779b97f4a7c15) & ((1 << 64) - 1)
        z = self.state
        z = ((z ^ (z >> 30)) * 0xbf58476d1ce4e5b9) & ((1 << 64) - 1)
        z = ((z ^ (z >> 27)) * 0x94d049bb133111eb) & ((1 << 64) - 1)
        return (z ^ (z >> 31))

    def noise(self):
        return (self.integer() % 257) - 128


def generate(spec, seed):
    name, n, k, parcels, mode, override = spec
    width = parcels * (parcels - 1) // 2
    rng = Stream(seed)
    latent = [rng.noise() for _ in range(n)]
    y = [value * 8 + rng.noise() for value in latent]
    if mode == 'outliers':
        y[0] += 4096
        y[-1] -= 2048
    if mode == 'constant-y':
        y = [64] * n
    rows = []
    for i, value in enumerate(latent):
        row = []
        for j in range(width):
            sign = (1, -1, 0, 0)[j % 4]
            if mode == 'positive-only':
                sign = 1
            elif mode == 'negative-only':
                sign = -1
            noise = rng.noise()
            signal = sign * value * 16 + noise
            if mode == 'constant-edges':
                signal = j % 17
            elif mode == 'correlated':
                signal = sign * value * 16 + (i % 5) * (j % 3) + noise // 8
            elif mode == 'near-rank':
                signal = sign * value * 4096 + noise
            elif mode == 'near-threshold' and j % 4 >= 2:
                signal = noise * 4 + (j % 11 - 5) * value // 8
            scale = 2 ** ((j % 9) - 4) if mode == 'scaled' else 1
            row.append(word(signal * scale / 1024))
        rows.append(row)
    case = dict(id=name, data_seed=seed, seed=seed if override is None else override,
                k=k, parcels=parcels, p_threshold=word(0.05),
                outcome=[word(v / 1024) for v in y], edges=rows,
                scope='source_and_adapter', mutation='none')
    if mode == 'nonfinite':
        case['edges'][0][0] = '7ff8000000000000'
        case['edges'][1][1] = '7ff0000000000000'
    return case


def cases(smoke):
    result = []
    for index, spec in enumerate(SMOKE if smoke else HOLDOUT, 1):
        base = generate(spec, (1433100 if smoke else 1433000) + index)
        mode = spec[4]
        if mode == 'invalid-arguments':
            for label, k, threshold in [('k-zero', 0, 0.05), ('k-one', 1, 0.05),
                                        ('k-too-large', 21, 0.05), ('p-zero', 4, 0.0),
                                        ('p-one', 4, 1.0), ('p-negative', 4, -0.05)]:
                result.append(dict(base, id=label, k=k, p_threshold=word(threshold)))
        elif mode == 'adapter-contract':
            result.append(dict(base, id='nontriangular', edges=[row[:-1] for row in base['edges']], parcels=0))
            result.append(dict(base, id='missing-edge', scope='adapter_only', mutation='missing-edge'))
            result.append(dict(base, id='duplicate-permutation', scope='adapter_only', mutation='duplicate-permutation'))
        else:
            result.append(base)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=['smoke', 'holdout'])
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    payload = dict(schema='v1433-direct-cpm-cv-input-v1', mode=args.mode,
                   cases=cases(args.mode == 'smoke'))
    with args.output.open('x', encoding='ascii', newline='\n') as out:
        json.dump(payload, out, sort_keys=True, separators=(',', ':'))
        out.write('\n')


if __name__ == '__main__':
    main()
