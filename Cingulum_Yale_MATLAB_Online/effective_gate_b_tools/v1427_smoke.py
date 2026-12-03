"""Four invented cases for the V1427 smoke only; never run the registered input generator."""
import csv
import hashlib
import json
from pathlib import Path
import shutil
import struct
import sys

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / 'mixed_regress_v1427_effective'
DEST = HERE.parent / 'mixed_regress_v1427_smoke'
RUNNERS = ('run_v1427.m', 'run_v1427_clean.m')
OLD = b"assert(height(cases)==4794 && isequal(cases{:,'case'},(1:4794)'));"
NEW = OLD.replace(b'4794', b'4')
PAIR_OLD = b'"v1427": {"cases": 4794,'
PAIR_NEW = PAIR_OLD.replace(b'4794', b'4')


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def substitute(raw, old, new):
    require(raw.count(old) == 1 and new not in raw, 'unexpected source count')
    result = raw.replace(old, new)
    require(result.count(new) == 1 and result.replace(new, old) == raw, 'non-count source change')
    return result


def prepare(source, dest):
    shutil.copytree(source, dest)
    for name in RUNNERS:
        path = dest / name
        path.write_bytes(substitute((source / name).read_bytes(), OLD, NEW))
    pair = dest / 'pair_gate.py'
    pair.write_bytes(substitute((source / pair.name).read_bytes(), PAIR_OLD, PAIR_NEW))
    # No registered input generator or registered input manifest in the smoke copy.
    for name in ('make_inputs.py', 'input_sha256.txt'):
        (dest / name).unlink()
    inputs = dest / 'input'
    inputs.mkdir()
    a = (1., 1., 1., 1., 1., 1.)
    b = (-2., -1., 0., 1., 2., 3.)
    z = (1., -1., 0., 0., -1., 1.)
    y = (2., -1., 3., 0., 4., -2.)
    cases = [
        ('well_conditioned', (a, b)),
        ('duplicate', (a, b, b)),
        ('near_rank_threshold', (a, b, tuple(x + 2**-23 * d for x, d in zip(b, z)))),
        ('imbalanced_scale', (a, tuple(2**-20 * x for x in b))),
    ]
    with (inputs / 'cases.csv').open('w', newline='') as cf, (inputs / 'inputs.bin').open('wb') as bf:
        writer = csv.writer(cf, lineterminator='\n')
        writer.writerow(('case', 'n', 'p', 'family'))
        for i, (family, cols) in enumerate(cases, 1):
            writer.writerow((i, len(y), len(cols), family))
            for col in cols:
                bf.write(struct.pack('<6d', *col))
            bf.write(struct.pack('<6f', *y))
    (dest / 'out').mkdir()
    (dest / 'out' / 'input_sha256.txt').write_text(''.join(f'{sha((inputs / name).read_bytes())}  {name}\n' for name in ('cases.csv', 'inputs.bin')))
    check_sources(source, dest)


def check_sources(source, dest):
    for path in source.iterdir():
        require(path.is_file(), f'unexpected source entry {path.name}')
        if path.name in ('make_inputs.py', 'input_sha256.txt'):
            require(not (dest / path.name).exists(), 'registered input material in smoke copy')
            continue
        raw = path.read_bytes()
        expected = substitute(raw, OLD, NEW) if path.name in RUNNERS else (substitute(raw, PAIR_OLD, PAIR_NEW) if path.name == 'pair_gate.py' else raw)
        require((dest / path.name).read_bytes() == expected, f'unexpected smoke change: {path.name}')


def finish(source, dest):
    check_sources(source, dest)
    for folder in ('out', 'out_clean'):
        for rep in (1, 2):
            rows = (dest / folder / f'status_{rep}.tsv').read_text().splitlines()[1:]
            require(len(rows) == 4 and all(row.split('\t')[1] == 'returned' for row in rows), 'smoke regress did not return all four results')
    require((dest / 'out' / 'side_effects.txt').read_text() == 'NO_OBSERVED_WORD_EFFECT\n', 'pair check not complete')
    receipt = {'classification': 'V1427_SYNTHETIC_SMOKE_ONLY', 'certification': False, 'cases': 4,
               'runner_sha256': {name: {'registered': sha((source / name).read_bytes()), 'smoke_count_only': sha((dest / name).read_bytes())} for name in RUNNERS}}
    (dest / 'SMOKE_ONLY.json').write_text(json.dumps(receipt, indent=2) + '\n')


def score_jobs(jobs):
    expected = {(os, replica) for os in ('ubuntu-22.04', 'ubuntu-24.04') for replica in range(1, 9)}
    passed = set()
    seen = set()
    for job in jobs:
        for os, replica in expected:
            if job['name'] != f'original-only ({os}, {replica})':
                continue
            key = (os, replica)
            require(key not in seen and job['status'] == 'completed', f'invalid matrix job {key}')
            seen.add(key)
            steps = {step['name']: step['conclusion'] for step in job['steps']}
            if job['conclusion'] == 'success' and steps.get('Smoke evidence complete') == 'success':
                passed.add(key)
    require(seen == expected, f'missing matrix jobs {expected - seen}')
    for os in ('ubuntu-22.04', 'ubuntu-24.04'):
        replicas = sorted(replica for platform, replica in passed if platform == os)
        print(f'{os}: successful smoke replicas {replicas}')
        require(replicas, f'no qualified completed smoke on {os}')


if __name__ == '__main__':
    command = sys.argv[1]
    if command == 'prepare':
        prepare(SOURCE, DEST)
    elif command == 'finish':
        finish(SOURCE, DEST)
    elif command == 'score':
        score_jobs(json.load(sys.stdin)['jobs'])
    else:
        raise ValueError(command)
