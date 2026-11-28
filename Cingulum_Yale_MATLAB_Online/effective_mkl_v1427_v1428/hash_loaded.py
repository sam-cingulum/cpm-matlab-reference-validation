"""Validate per-phase mapped-provider evidence and hash library bytes post-run.

The native probe measures mapped identity during MATLAB execution. File
digests here are post-run observations, not before/after content measurements.
Provider qualification alone does not qualify numerical or thread behavior.
The effective profile verdict is separate: every thread limit read from the
qualified provider must be 1, and MKL_CBWR_Get(MKL_CBWR_BRANCH) and
MKL_CBWR_Get(MKL_CBWR_ALL) must both equal the job's MKL_CBWR profile
(COMPATIBLE = 3; DEFAULT, i.e. MKL_CBWR unset, = MKL_CBWR_BRANCH_OFF 1; no
STRICT bit or AUTO, per the pinned mkl_types.h), in both phases. The script
exits 1 unless the provider evidence is qualified.
"""
import hashlib
import os
import pathlib
import re
import stat
import sys

THREAD_QUERIES = {
    "MKL_Get_Max_Threads",
    "MKL_Domain_Get_Max_Threads:BLAS",
    "MKL_Domain_Get_Max_Threads:LAPACK",
}
CBWR_QUERIES = {"MKL_CBWR_Get:BRANCH", "MKL_CBWR_Get:ALL"}
EXPECTED = THREAD_QUERIES | CBWR_QUERIES | {"MKL_Get_Dynamic", "MKL_Get_Version_String"}
# mkl_types.h (SHA256 0039030497854ba329fe20f6a89bef50c9ab3901f44a1aaef39fbc842a1a0cc4)
# Job profile -> MKL_CBWR_COMPATIBLE 3; DEFAULT (MKL_CBWR unset) -> MKL_CBWR_BRANCH_OFF 1.
CBWR_PROFILES = {"COMPATIBLE": 3, None: 1}
PROFILE_MATCH = "EFFECTIVE_PROFILE_MATCH"
PROFILE_MISMATCH = "EFFECTIVE_PROFILE_MISMATCH"
QUALIFIED = "SAME_MAPPED_PROVIDER_BEFORE_AFTER"
UNQUALIFIED = "UNQUALIFIED_PROVIDER_EVIDENCE"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def identity(st):
    return st.st_dev, st.st_ino, st.st_size


def parse_phase(log, root):
    libraries = {}
    queries = {}
    checks = []
    for index, line in enumerate(log.read_text().splitlines()):
        row = line.split("\t")
        kind = row[0]
        if kind == "library":
            require(len(row) == 5, "invalid library identity columns")
            _, name, *fields = row
            require(all(re.fullmatch(r"[0-9]+", value) for value in fields),
                    "invalid library identity integers")
            path = pathlib.Path(name)
            require(str(path) == name and path.is_absolute() and path.resolve(strict=True) == path
                    and path != root and path.is_relative_to(root),
                    "library outside canonical MATLAB root")
            st = path.stat()
            reported = tuple(map(int, fields))
            require(stat.S_ISREG(st.st_mode) and reported == identity(st),
                    "library identity differs from post-run stat")
            libraries.setdefault(path, []).append((index, reported))
        elif kind == "query":
            require(len(row) == 4, "invalid query columns")
            _, name, value, provider = row
            require(name in EXPECTED and name not in queries, "unknown or duplicate query")
            if name in THREAD_QUERIES:
                require(re.fullmatch(r"[1-9][0-9]{0,9}", value) is not None
                        and int(value) <= 2147483647, "invalid positive C int thread limit")
            elif name in CBWR_QUERIES:
                require(re.fullmatch(r"-?(0|[1-9][0-9]{0,9})", value) is not None
                        and -2147483648 <= int(value) <= 2147483647, "invalid C int CBWR value")
            elif name == "MKL_Get_Dynamic":
                require(value in ("0", "1"), "invalid dynamic flag")
            else:
                require(bool(value.strip()), "empty version")
            path = pathlib.Path(provider)
            require(path.is_absolute() and str(path) == provider, "noncanonical query provider")
            queries[name] = (index, path, value)
        elif kind in ("provider_precheck", "provider_postcheck"):
            require(row == [kind, "same_mapped_provider"], "unqualified provider check")
            checks.append((kind, index))
        elif kind == "query_unavailable":
            raise ValueError("unavailable query")
    require(set(queries) == EXPECTED, "missing query")
    require([kind for kind, _ in checks] == ["provider_precheck", "provider_postcheck"],
            "missing, duplicate or unordered provider checks")
    pre, post = (index for _, index in checks)
    positions = [index for index, _, _ in queries.values()]
    require(pre < min(positions) <= max(positions) < post, "queries outside provider checks")
    paths = {path for _, path, _ in queries.values()}
    require(len(paths) == 1, "mixed query providers")
    provider = next(iter(paths))
    require(provider in libraries, "provider has no identity in this phase")
    observations = libraries[provider]
    require(any(pre < index < min(positions) for index, _ in observations)
            and any(max(positions) < index < post for index, _ in observations),
            "provider identity does not bracket queries")
    return provider, observations[0][1], {
        path: entries[0][1] for path, entries in libraries.items()
    }, {name: value for name, (_, _, value) in queries.items()}


def profile_problems(phase, values, profile):
    problems = [f"{phase} {name}={values[name]}" for name in sorted(THREAD_QUERIES)
                if values[name] != "1"]
    expected = CBWR_PROFILES.get(profile, 0)
    if not expected:
        problems.append("unsupported job MKL_CBWR profile")
    else:
        problems += [f"{phase} {name}={values[name]} expected {expected}"
                     for name in sorted(CBWR_QUERIES) if values[name] != str(expected)]
    return problems


def qualify(out, root):
    status = out / "provider_qualification.txt"
    status.write_text(UNQUALIFIED + "\n")
    hashes = out / "loaded_library_hashes.tsv"
    hashes.write_text("")
    scope = out / "loaded_library_hash_scope.txt"
    scope.write_text("POST_RUN_FILE_BYTES_ONLY; mapped identity observed in MATLAB\n")
    error = out / "provider_qualification_error.txt"
    error.write_text("")
    verdict = out / "effective_profile.txt"
    verdict.write_text(PROFILE_MISMATCH + ": provider evidence unqualified\n")
    try:
        before, before_id, before_libs, before_values = parse_phase(out / "mkl_before.tsv", root)
        after, after_id, after_libs, after_values = parse_phase(out / "mkl_after.tsv", root)
        require(before == after and before_id == after_id, "provider changed across phases")
        for path in before_libs.keys() & after_libs.keys():
            require(before_libs[path] == after_libs[path], "library changed across phases")
        records = before_libs | after_libs
        lines = []
        for path, expected in sorted(records.items()):
            with path.open("rb") as handle:
                require(identity(os.fstat(handle.fileno())) == expected,
                        "library changed before post-run hash")
                digest = hashlib.sha256()
                for block in iter(lambda: handle.read(1024 * 1024), b""):
                    digest.update(block)
                require(identity(os.fstat(handle.fileno())) == expected
                        and identity(path.stat()) == expected,
                        "library changed during post-run hash")
            lines.append(f"{digest.hexdigest()}\t{path}\n")
        hashes.write_text("".join(lines))
    except (OSError, ValueError) as exc:
        error.write_text(f"{type(exc).__name__}: {exc}\n")
        print(f"{UNQUALIFIED}: {exc}", file=sys.stderr)
        return False
    status.write_text(QUALIFIED + "\n")
    profile = os.environ.get("MKL_CBWR")
    problems = (profile_problems("before", before_values, profile)
                + profile_problems("after", after_values, profile))
    verdict.write_text(PROFILE_MATCH + "\n" if not problems
                       else PROFILE_MISMATCH + ": " + "; ".join(problems) + "\n")
    return True


if __name__ == "__main__":
    sys.exit(0 if qualify(pathlib.Path(sys.argv[1]),
                          pathlib.Path("/opt/hostedtoolcache/MATLAB").resolve()) else 1)
