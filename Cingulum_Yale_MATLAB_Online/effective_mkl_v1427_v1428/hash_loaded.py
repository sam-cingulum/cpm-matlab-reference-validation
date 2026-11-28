"""Bind reported loaded object identities to exact on-disk bytes, fail closed."""
import hashlib
import pathlib
import sys

out = pathlib.Path(sys.argv[1])
root = pathlib.Path('/opt/hostedtoolcache/MATLAB').resolve()
records = {}
for log in sorted(out.glob('mkl_*.tsv')):
    for line in log.read_text().splitlines():
        fields = line.split('\t')
        if fields[0] != 'library':
            continue
        _, name, dev, ino, size = fields
        path = pathlib.Path(name)
        assert path.resolve(strict=True) == path and path.is_relative_to(root)
        st = path.stat()
        assert (st.st_dev, st.st_ino, st.st_size) == tuple(map(int, (dev, ino, size)))
        if path not in records:
            with path.open('rb') as handle:
                digest = hashlib.sha256()
                for block in iter(lambda: handle.read(1024 * 1024), b''):
                    digest.update(block)
                records[path] = digest.hexdigest()
with (out / 'loaded_library_hashes.tsv').open('w') as handle:
    for path, digest in sorted(records.items()):
        handle.write(f'{digest}\t{path}\n')
