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

# Both phases must independently establish the same mapped provider. Missing
# or cross-provider evidence is diagnostic-only and explicitly unqualified.
expected = {"MKL_Get_Max_Threads", "MKL_Domain_Get_Max_Threads:BLAS",
            "MKL_Domain_Get_Max_Threads:LAPACK", "MKL_Get_Dynamic",
            "MKL_Get_Version_String"}
providers = []
for phase in ("before", "after"):
    log = out / f"mkl_{phase}.tsv"
    if not log.exists():
        continue
    lines = [line.split("\t") for line in log.read_text().splitlines()]
    queries = [row for row in lines if row[0] == "query"]
    checks = [row for row in lines if row[0] in ("provider_precheck", "provider_postcheck")]
    paths = {row[3] for row in queries if len(row) == 4}
    if (len(queries) == len(expected) and {row[1] for row in queries} == expected
            and checks == [["provider_precheck", "same_mapped_provider"],
                           ["provider_postcheck", "same_mapped_provider"]]
            and len(paths) == 1 and pathlib.Path(next(iter(paths))) in records):
        providers.append(next(iter(paths)))
qualified = len(providers) == 2 and providers[0] == providers[1]
(out / "provider_qualification.txt").write_text(
    "SAME_MAPPED_PROVIDER_BEFORE_AFTER\n" if qualified else "UNQUALIFIED_PROVIDER_EVIDENCE\n")
