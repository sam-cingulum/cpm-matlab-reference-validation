"""Fresh positive finite binary64 inputs, excluding disclosed training arguments."""
import csv
import struct
import sys
from pathlib import Path

MASK = (1 << 64) - 1
state = 0x1430A68D29B7C551


def random_word():
    global state
    state = (state + 0x9E3779B97F4A7C15) & MASK
    z = state
    z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & MASK
    z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & MASK
    return z ^ (z >> 31)


def word(value):
    return struct.unpack('<Q', struct.pack('<d', value))[0]


def main(out):
    out.mkdir(parents=True, exist_ok=True)
    excluded = {int(w, 16) for w in Path(__file__).with_name('disclosed_exclusions.txt').read_text().splitlines()}
    seen = set()
    cases = []

    def add(bits, family):
        if not 0 < bits < 0x7ff0000000000000 or bits in seen or bits in excluded:
            return False
        seen.add(bits)
        cases.append((len(cases) + 1, family, f'{bits:016x}'))
        return True

    cutoff = word(2.55e305)
    for bits in (cutoff - 1, cutoff, cutoff + 1):
        if not add(bits, 'exact_cutoff'):
            raise ValueError('mandatory cutoff case already disclosed')
    for side in (-1, 1):
        target = len(cases) + 384
        while len(cases) < target:
            add(cutoff + side * (2 + random_word() % 262144), 'cutoff_near')
    for side in (-1, 1):
        target = len(cases) + 128
        while len(cases) < target:
            add(cutoff + side * (262146 + random_word() % (1 << 40)), 'cutoff_far')
    for center in (2.0**-52, .5, .6796875, 1., 1.5, 2., 4., 12., 56.5, 99., 100., 101., 102., 2.25e76):
        for side in (-1, 1):
            target = len(cases) + 24
            while len(cases) < target:
                add(word(center) + side * (1 + random_word() % 65536), 'branch_control')
    target = len(cases) + 256
    while len(cases) < target:
        add(1 + random_word() % ((1 << 52) - 1), 'subnormal')
    target = len(cases) + 256
    while len(cases) < target:
        add(0x7fefffffffffffff - random_word() % (1 << 48), 'largest_finite')
    target = len(cases) + 768
    while len(cases) < target:
        add(((1 + random_word() % 2046) << 52) | (random_word() & ((1 << 52) - 1)), 'wide')
    while len(cases) < 4096:
        add(((1026 + random_word() % 13) << 52) | (random_word() & ((1 << 52) - 1)), 'asymptotic')
    if len(cases) != 4096 or seen & excluded:
        raise ValueError('coverage or exclusion violation')
    with (out / 'cases.csv').open('w', newline='') as f:
        w = csv.writer(f, lineterminator='\n')
        w.writerow(('case', 'family', 'x_hex'))
        w.writerows(cases)
    (out / 'inputs.bin').write_bytes(b''.join(struct.pack('<Q', int(row[2], 16)) for row in cases))


if __name__ == '__main__':
    main(Path(sys.argv[1]))
