"""Transport the V1435 raw-word probe design to original MATLAB without decimal conversion (V1433's export, extended:
explicit widths so empty shapes travel, kfolds as a word so NaN/Inf travel, planted coordinates for the echo, and the
part-A primitive items)."""
import argparse
import json
import re
from pathlib import Path

WORD = re.compile(r'[0-9a-f]{16}')
IDENT = re.compile(r'[a-z0-9-]+')
PLANTED = re.compile(r'y:[0-9]+|x:[0-9]+:[0-9]+')


def write_words(path, words):
    with path.open('xb') as data:
        for w in words:
            if not WORD.fullmatch(w):
                raise ValueError('invalid binary64 word')
            data.write(bytes.fromhex(w)[::-1])


def check_matrix(n, width, y, x):
    if len(y) != n or len(x) != n or any(len(row) != width for row in x):
        raise ValueError('invalid raw source matrix')


def check_planted(planted, n, width):
    for p in planted:
        if not PLANTED.fullmatch(p):
            raise ValueError('invalid planted coordinate')
        parts = [int(v) for v in p.split(':')[1:]]
        if parts[0] >= n or (len(parts) == 2 and parts[1] >= width):
            raise ValueError('planted coordinate outside the matrix')


def export(source, out):
    payload = json.loads(source.read_text())
    if payload['schema'] != 'v1435-direct-cpm-cv-probe-input-v1' or payload['mode'] not in ('probe', 'smoke'):
        raise ValueError('wrong schema')
    out.mkdir()
    seen = set()

    def ident_of(entry):
        ident = entry['id']
        if not IDENT.fullmatch(ident) or ident in seen:
            raise ValueError('invalid or duplicate ID')
        seen.add(ident)
        return ident

    cases = []
    for case in payload['cases']:
        ident = ident_of(case)
        n, width = case['n'], case['width']
        check_matrix(n, width, case['outcome'], case['edges'])
        check_planted(case['planted'], n, width)
        if not (WORD.fullmatch(case['k']) and WORD.fullmatch(case['p_threshold'])):
            raise ValueError('invalid scalar word')
        write_words(out / f'{ident}.bin', [*case['outcome'], *(w for row in case['edges'] for w in row)])
        cases.append(dict(id=ident, n=n, width=width, seed=case['seed'], k_word=case['k'],
                          p_threshold=case['p_threshold'], planted=case['planted'], file=f'{ident}.bin'))
    items = []
    for item in payload['items']:
        ident = ident_of(item)
        if item['kind'] == 'omitnan':
            n, width, length = 0, 0, item['length']
            if length != len(item['v']) or length < 1:
                raise ValueError('invalid omitnan vector')
            words = item['v']
            planted = []
        elif item['kind'] in ('corr', 'corr_robustfit'):
            n, width, length = item['n'], item['width'], 0
            check_matrix(n, width, item['y'], item['x'])
            check_planted(item['planted'], n, width)
            if n < 1 or width < 1:
                raise ValueError('part A matrices are never empty')
            words = [*item['y'], *(w for row in item['x'] for w in row)]
            planted = item['planted']
        else:
            raise ValueError('unknown item kind')
        write_words(out / f'{ident}.bin', words)
        items.append(dict(id=ident, kind=item['kind'], n=n, width=width, length=length, planted=planted,
                          file=f'{ident}.bin'))
    metadata = dict(schema='v1435-matlab-input-v1', mode=payload['mode'], cases=cases, items=items)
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
