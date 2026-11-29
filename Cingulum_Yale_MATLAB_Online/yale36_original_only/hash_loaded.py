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

The probe also prints the pinned header digests and every domain/CBWR constant
it passes (exact values and header lines are required here), each queried
symbol's executable mapping in the provider before and after the queries
(r-x, exact path), and an in-process SHA-256 of the provider file before and
after, which must equal each other and the post-run digest. Which object owns
the measured BLAS/LAPACK entry points (dgemm_, ddot_, dgeqrf_, dpotrf_) is a
separate verdict in backend_ownership.txt: every entry point must resolve, through
the provider handle, to an executable mapping of the provider itself, and the
global scope must either not define it or resolve it to the same provider. Runtime execution by MKL is shown
only by the verbose arm's MKL_VERBOSE records.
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
SYMBOLS = ("MKL_Get_Max_Threads", "MKL_Domain_Get_Max_Threads", "MKL_Get_Dynamic",
           "MKL_Get_Version_String", "MKL_CBWR_Get")
HEADERS = {"mkl_service.h": "02ff230034b626727576886decbdce2a01b76728e59b9d708e884d5bd153e2c7",
           "mkl_types.h": "0039030497854ba329fe20f6a89bef50c9ab3901f44a1aaef39fbc842a1a0cc4"}
CONSTANTS = {"MKL_DOMAIN_BLAS": ("1", "mkl_types.h:119"), "MKL_DOMAIN_LAPACK": ("5", "mkl_types.h:123"),
             "MKL_CBWR_BRANCH": ("1", "mkl_types.h:128"), "MKL_CBWR_ALL": ("-1", "mkl_types.h:129")}
BACKEND = ("dgemm_", "ddot_", "dgeqrf_", "dpotrf_")
EXECUTABLE = re.compile(r"r-x[ps]")
KNOWN = {"library", "query", "provider_precheck", "provider_postcheck", "query_unavailable", "header",
         "constant", "symbol", "digest", "digest_unavailable", "backend", "native_getenv", "noload_unavailable"}
BACKEND_OWNED = "BACKEND_PROVIDER_OWNS_ALL"
BACKEND_UNPROVEN = "BACKEND_UNPROVEN"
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
    headers, constants, symbols, digests, backends = {}, {}, {}, {}, {}
    for index, line in enumerate(log.read_text().splitlines()):
        row = line.split("\t")
        kind = row[0]
        require(kind in KNOWN, "unknown probe record")
        if kind == "header":
            require(len(row) == 3 and row[1] in HEADERS and row[1] not in headers, "invalid header record")
            headers[row[1]] = (index, row[2])
        elif kind == "constant":
            require(len(row) == 4 and row[1] in CONSTANTS and row[1] not in constants, "invalid constant record")
            constants[row[1]] = (index, (row[2], row[3]))
        elif kind == "symbol":
            require(len(row) == 5 and row[1] in ("precheck", "postcheck") and row[2] in SYMBOLS
                    and (row[1], row[2]) not in symbols, "invalid symbol record")
            require(EXECUTABLE.fullmatch(row[4]) is not None, "symbol not in an executable mapping")
            symbols[row[1], row[2]] = (index, pathlib.Path(row[3]))
        elif kind == "digest":
            require(len(row) == 5 and row[1] in ("precheck", "postcheck") and row[1] not in digests
                    and re.fullmatch(r"[0-9a-f]{64}", row[3]) and re.fullmatch(r"[1-9][0-9]*", row[4]),
                    "invalid digest record")
            digests[row[1]] = (index, pathlib.Path(row[2]), row[3], int(row[4]))
        elif kind == "digest_unavailable":
            raise ValueError("in-process provider digest unavailable")
        elif kind == "noload_unavailable":
            # A loaded MATLAB math library that cannot be re-opened without loading
            # was never searched for the query names: the provider set is incomplete.
            raise ValueError("noload_unavailable: loaded library not searched")
        elif kind == "backend":
            require(len(row) == 5 and row[1] in ("provider", "global") and row[2] in BACKEND
                    and (row[1], row[2]) not in backends, "invalid backend record")
            backends[row[1], row[2]] = (index, row[3], row[4])
        elif kind == "library":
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
    require({k: v for k, (_, v) in headers.items()} == HEADERS, "header pins differ")
    require({k: v for k, (_, v) in constants.items()} == CONSTANTS, "domain or CBWR constants differ")
    require(all(index < pre for index, _ in headers.values())
            and all(index < pre for index, _ in constants.values()), "pins printed after the provider check")
    require(set(symbols) == {(phase, name) for phase in ("precheck", "postcheck") for name in SYMBOLS},
            "missing symbol mapping record")
    require(all(path == provider for _, path in symbols.values()), "symbol mapped outside the query provider")
    require(all(pre < symbols["precheck", name][0] < min(positions) for name in SYMBOLS)
            and all(max(positions) < symbols["postcheck", name][0] < post for name in SYMBOLS),
            "symbol mapping records outside their checks")
    require(set(digests) == {"precheck", "postcheck"}, "missing in-process provider digest")
    require(pre < digests["precheck"][0] < min(positions) and max(positions) < digests["postcheck"][0] < post,
            "in-process digests outside their checks")
    require(all(d[1] == provider for d in digests.values()), "digest of a different provider")
    require(digests["precheck"][2:] == digests["postcheck"][2:], "provider bytes changed during the queries")
    require(digests["precheck"][3] == observations[0][1][2], "digest size differs from provider identity")
    require(set(backends) == {(scope, name) for scope in ("provider", "global") for name in BACKEND},
            "missing backend ownership record")
    require(all(index > post for index, _, _ in backends.values()), "backend records before the postcheck")
    require(any(pre < index < min(positions) for index, _ in observations)
            and any(max(positions) < index < post for index, _ in observations),
            "provider identity does not bracket queries")
    owners = {key: (owner, perms) for key, (_, owner, perms) in backends.items()}
    return provider, observations[0][1], {
        path: entries[0][1] for path, entries in libraries.items()
    }, {name: value for name, (_, _, value) in queries.items()}, digests["precheck"][2], owners


def backend_problems(phase, owners, provider):
    problems = []
    for name in BACKEND:
        owner, perms = owners["provider", name]
        if owner != str(provider) or EXECUTABLE.fullmatch(perms) is None:
            problems.append(f"{phase} {name} owned by {owner} ({perms})")
        # A global definition elsewhere would make the BLAS/LAPACK backend
        # ambiguous; global absence (RTLD_LOCAL loading) is acceptable.
        owner, perms = owners["global", name]
        if not ((owner, perms) == ("unresolved", "-")
                or (owner == str(provider) and EXECUTABLE.fullmatch(perms) is not None)):
            problems.append(f"{phase} global {name} owned by {owner} ({perms})")
    return problems


def backend_summary(owners):
    return "; ".join(f"{scope} {name}={owners[scope, name][0]}" for scope in ("provider", "global") for name in BACKEND)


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
    backend = out / "backend_ownership.txt"
    backend.write_text(BACKEND_UNPROVEN + ": provider evidence unqualified\n")
    try:
        before, before_id, before_libs, before_values, before_digest, before_owners = parse_phase(out / "mkl_before.tsv", root)
        after, after_id, after_libs, after_values, after_digest, after_owners = parse_phase(out / "mkl_after.tsv", root)
        require(before == after and before_id == after_id, "provider changed across phases")
        require(before_digest == after_digest, "provider bytes changed across phases")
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
            if path == before:
                require(digest.hexdigest() == before_digest, "post-run provider digest differs from in-process digest")
        hashes.write_text("".join(lines))
    except (OSError, ValueError) as exc:
        error.write_text(f"{type(exc).__name__}: {exc}\n")
        print(f"{UNQUALIFIED}: {exc}", file=sys.stderr)
        return False
    status.write_text(QUALIFIED + "\n")
    ownership = backend_problems("before", before_owners, before) + backend_problems("after", after_owners, after)
    if before_owners != after_owners:
        ownership.append("backend owners changed across phases")
    backend.write_text((BACKEND_OWNED if not ownership else BACKEND_UNPROVEN + ": " + "; ".join(ownership))
                       + " | " + backend_summary(after_owners) + "\n")
    profile = os.environ.get("MKL_CBWR")
    problems = (profile_problems("before", before_values, profile)
                + profile_problems("after", after_values, profile))
    verdict.write_text(PROFILE_MATCH + "\n" if not problems
                       else PROFILE_MISMATCH + ": " + "; ".join(problems) + "\n")
    return True


if __name__ == "__main__":
    sys.exit(0 if qualify(pathlib.Path(sys.argv[1]),
                          pathlib.Path("/opt/hostedtoolcache/MATLAB").resolve()) else 1)
