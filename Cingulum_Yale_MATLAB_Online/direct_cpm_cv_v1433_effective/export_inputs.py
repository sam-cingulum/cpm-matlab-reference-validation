"""Transport the raw-word case design to original MATLAB without decimal conversion."""
import argparse
import json
import re
from pathlib import Path


def export(source, out):
    payload = json.loads(source.read_text())
    if payload['schema'] != 'v1433-direct-cpm-cv-input-v1':
        raise ValueError('wrong schema')
    out.mkdir()
    cases = []
    adapter_only = []
    seen = set()
    for case in payload['cases']:
        ident = case['id']
        if not re.fullmatch(r'[a-z0-9-]+', ident) or ident in seen:
            raise ValueError('invalid or duplicate ID')
        seen.add(ident)
        if case['scope'] == 'adapter_only':
            adapter_only.append(ident)
            continue
        if case['scope'] != 'source_and_adapter' or case['mutation'] != 'none':
            raise ValueError('unexpected scope or mutation')
        n, width = len(case['outcome']), len(case['edges'][0])
        if n != len(case['edges']) or any(len(row) != width for row in case['edges']):
            raise ValueError('invalid raw source matrix')
        with (out / f'{ident}.bin').open('xb') as data:
            for word in [*case['outcome'], *(w for row in case['edges'] for w in row)]:
                if not re.fullmatch(r'[0-9a-f]{16}', word):
                    raise ValueError('invalid binary64 word')
                data.write(bytes.fromhex(word)[::-1])
        cases.append(dict(id=ident, n=n, width=width, seed=case['seed'], k=case['k'],
                          p_threshold=case['p_threshold'], file=f'{ident}.bin'))
    metadata = dict(schema='v1433-matlab-input-v1', mode=payload['mode'], cases=cases,
                    adapter_only=adapter_only)
    with (out / 'cases.json').open('x', encoding='ascii') as fp:
        json.dump(metadata, fp, sort_keys=True, separators=(',', ':'))
        fp.write('\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    export(args.source, args.destination)


if __name__ == '__main__':
    main()
