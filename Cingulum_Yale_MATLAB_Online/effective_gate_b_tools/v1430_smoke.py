"""Four invented cases for the V1430 smoke only; never run the registered input generator."""
import csv
import hashlib
import json
from pathlib import Path
import shutil
import struct
import sys

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / 'gammaln_v1430_effective'
DEST = HERE.parent / 'gammaln_v1430_smoke'
RUNNERS = ('run_v1430.m', 'run_v1430_clean.m')
PAIR_OLD = b'"v1430": {"cases": 4096,'
PAIR_NEW = PAIR_OLD.replace(b'4096', b'4')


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


def count_only(raw):
    old = (b"fread(raw,4096,'uint64=>uint64')", b'numel(bits)==4096 &&', b'numel(unique(bits))==4096);')
    for item in old:
        raw = substitute(raw, item, item.replace(b'4096', b'4'))
    return raw


def prepare(source, dest):
    shutil.copytree(source, dest)
    for name in RUNNERS:
        path = dest / name
        path.write_bytes(count_only((source / name).read_bytes()))
    pair = dest / 'pair_gate.py'
    pair.write_bytes(substitute((source / pair.name).read_bytes(), PAIR_OLD, PAIR_NEW))
    # No registered input generator or registered input manifest in the smoke copy.
    for name in ('make_inputs.py', 'input_sha256.txt', 'disclosed_exclusions.txt'):
        (dest / name).unlink()
    inputs = dest / 'input'
    inputs.mkdir()
    values = (0.3125, 3.125, 37.25, 1024.125)
    with (inputs / 'cases.csv').open('w', newline='') as cf, (inputs / 'inputs.bin').open('wb') as bf:
        writer = csv.writer(cf, lineterminator='\n')
        writer.writerow(('case', 'family', 'x_hex'))
        for i, x in enumerate(values, 1):
            data = struct.pack('<d', x)
            writer.writerow((i, 'synthetic_smoke', f'{struct.unpack("<Q", data)[0]:016x}'))
            bf.write(data)
    (dest / 'out').mkdir()
    (dest / 'out' / 'input_sha256.txt').write_text(''.join(f'{sha((inputs / name).read_bytes())}  {name}\n' for name in ('cases.csv', 'inputs.bin')))
    check_sources(source, dest)


def check_sources(source, dest):
    for path in source.iterdir():
        require(path.is_file(), f'unexpected source entry {path.name}')
        if path.name in ('make_inputs.py', 'input_sha256.txt', 'disclosed_exclusions.txt'):
            require(not (dest / path.name).exists(), 'registered input material in smoke copy')
            continue
        raw = path.read_bytes()
        expected = count_only(raw) if path.name in RUNNERS else (substitute(raw, PAIR_OLD, PAIR_NEW) if path.name == 'pair_gate.py' else raw)
        require((dest / path.name).read_bytes() == expected, f'unexpected smoke change: {path.name}')


def finish(source, dest):
    check_sources(source, dest)
    for folder in ('out', 'out_clean'):
        for rep in (1, 2):
            rows = (dest / folder / f'status_{rep}.tsv').read_text().splitlines()[1:]
            require(len(rows) == 4 and all(row.split('\t')[1] == 'returned' for row in rows), 'smoke gammaln did not return all four results')
    require((dest / 'out' / 'side_effects.txt').read_text() == 'NO_OBSERVED_WORD_EFFECT\n', 'pair check not complete')
    receipt = {'classification': 'V1430_SYNTHETIC_SMOKE_ONLY', 'certification': False, 'cases': 4,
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
