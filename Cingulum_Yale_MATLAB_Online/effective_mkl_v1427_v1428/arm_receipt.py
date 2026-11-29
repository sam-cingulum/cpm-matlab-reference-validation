"""Diagnostic receipt; raw job log is supplied only after API custody verification."""
import argparse
import hashlib
import json
import pathlib
import re
import struct

ARMS = ("uninstrumented", "query-only", "verbose-only")
INPUTS = {"gemm-a": 1024**2, "gemm-b": 1024**2, "dot-u": 32768,
          "dot-v": 32768, "qr": 256*96, "chol": 128**2}
OUTPUTS = {"gemm": 1024**2, "dot": 1, "qr-q": 256*96, "qr-r": 96**2, "chol": 128**2}
KERNELS = ("gemm", "dot", "qr", "chol")
CONTROLS = {"MKL_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "MKL_CBWR": "COMPATIBLE"}
VERSION = "26.2.0.3433840 (R2026b) Update 1"
PROVIDER_FILES = ("mkl_before.tsv", "mkl_after.tsv", "provider_qualification.txt",
                  "provider_qualification_error.txt", "loaded_library_hashes.tsv",
                  "loaded_library_hash_scope.txt", "effective_profile.txt",
                  "backend_ownership.txt")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


# Independent re-derivation of the query arm's provider, profile and backend
# verdicts from the complete raw probe phases (D3, 29 Nov). The summary files
# written by hash_loaded.py must agree with it; otherwise the receipt is invalid.
QUALIFIED, UNQUALIFIED = "SAME_MAPPED_PROVIDER_BEFORE_AFTER", "UNQUALIFIED_PROVIDER_EVIDENCE"
UNQUALIFIED_PROFILE = "EFFECTIVE_PROFILE_MISMATCH: provider evidence unqualified"
UNQUALIFIED_BACKEND = "BACKEND_UNPROVEN: provider evidence unqualified"
HASH_SCOPE = "POST_RUN_FILE_BYTES_ONLY; mapped identity observed in MATLAB"
RAW_COLUMNS = {"header": 3, "constant": 4, "library": 5, "provider_precheck": 2, "provider_postcheck": 2,
               "symbol": 5, "digest": 5, "query": 4, "backend": 5, "native_getenv": 3}
RAW_FATAL = {"query_unavailable", "digest_unavailable", "noload_unavailable"}
RAW_HEADERS = {"mkl_service.h": "02ff230034b626727576886decbdce2a01b76728e59b9d708e884d5bd153e2c7",
               "mkl_types.h": "0039030497854ba329fe20f6a89bef50c9ab3901f44a1aaef39fbc842a1a0cc4"}
RAW_CONSTANTS = {"MKL_DOMAIN_BLAS": ["1", "mkl_types.h:119"], "MKL_DOMAIN_LAPACK": ["5", "mkl_types.h:123"],
                 "MKL_CBWR_BRANCH": ["1", "mkl_types.h:128"], "MKL_CBWR_ALL": ["-1", "mkl_types.h:129"]}
RAW_SYMBOLS = ("MKL_Get_Max_Threads", "MKL_Domain_Get_Max_Threads", "MKL_Get_Dynamic",
               "MKL_Get_Version_String", "MKL_CBWR_Get")
RAW_QUERIES = ("MKL_Get_Max_Threads", "MKL_Domain_Get_Max_Threads:BLAS", "MKL_Domain_Get_Max_Threads:LAPACK",
               "MKL_Get_Dynamic", "MKL_Get_Version_String", "MKL_CBWR_Get:BRANCH", "MKL_CBWR_Get:ALL")
RAW_BACKEND = ("dgemm_", "ddot_", "dgeqrf_", "dpotrf_")
PROFILE_BRANCH = "3"  # job profile MKL_CBWR=COMPATIBLE -> MKL_CBWR_COMPATIBLE (pinned mkl_types.h)
EXEC = re.compile(r"r-x[ps]")


class RawUnproven(Exception):
    """The raw phase cannot qualify a provider (honest UNPROVEN, not a malformed receipt)."""


def raw_phase(path):
    text = path.read_text()
    if not text:
        raise RawUnproven(f"{path.name} empty")
    require(text.endswith("\n") and "\r" not in text, f"{path.name}: malformed record stream")
    rows = [line.split("\t") for line in text[:-1].split("\n")]
    for row in rows:
        if row[0] in RAW_FATAL:
            raise RawUnproven(f"{path.name}: {row[0]}")
        require(RAW_COLUMNS.get(row[0]) == len(row), f"{path.name}: invalid record grammar {row[0]}")
    kinds = [row[0] for row in rows]
    if kinds.count("provider_precheck") != 1 or kinds.count("provider_postcheck") != 1:
        raise RawUnproven(f"{path.name}: provider checks missing or duplicated")
    pre, post = kinds.index("provider_precheck"), kinds.index("provider_postcheck")
    require(rows[pre][1] == rows[post][1] == "same_mapped_provider" and pre < post, f"{path.name}: checks")
    require({r[1]: r[2] for r in rows if r[0] == "header"} == RAW_HEADERS and kinds.count("header") == 2,
            f"{path.name}: header pins")
    require({r[1]: r[2:] for r in rows if r[0] == "constant"} == RAW_CONSTANTS and kinds.count("constant") == 4,
            f"{path.name}: constants")
    require(all(i < pre for i, k in enumerate(kinds) if k in ("header", "constant")), f"{path.name}: pin order")
    queries = [(i, r) for i, r in enumerate(rows) if r[0] == "query"]
    names = [r[1] for _, r in queries]
    require(sorted(names) == sorted(RAW_QUERIES) and all(pre < i < post for i, _ in queries),
            f"{path.name}: query set or placement")
    providers = {r[3] for _, r in queries}
    if len(providers) != 1:
        raise RawUnproven(f"{path.name}: mixed query providers")
    provider = providers.pop()
    first, last = min(i for i, _ in queries), max(i for i, _ in queries)
    symbols = [(i, r) for i, r in enumerate(rows) if r[0] == "symbol"]
    require(sorted((r[1], r[2]) for _, r in symbols)
            == sorted((p, n) for p in ("precheck", "postcheck") for n in RAW_SYMBOLS), f"{path.name}: symbol set")
    require(all((pre < i < first) if r[1] == "precheck" else (last < i < post) for i, r in symbols),
            f"{path.name}: symbol placement")
    if not all(r[3] == provider and EXEC.fullmatch(r[4]) for _, r in symbols):
        raise RawUnproven(f"{path.name}: query symbol outside an executable provider mapping")
    digests = [(i, r) for i, r in enumerate(rows) if r[0] == "digest"]
    require([r[1] for _, r in digests] == ["precheck", "postcheck"]
            and pre < digests[0][0] < first and last < digests[1][0] < post
            and all(re.fullmatch("[0-9a-f]{64}", r[3]) and re.fullmatch("[1-9][0-9]*", r[4]) for _, r in digests),
            f"{path.name}: digest records")
    if not (digests[0][1][2:] == digests[1][1][2:] and digests[0][1][2] == provider):
        raise RawUnproven(f"{path.name}: provider bytes changed or digest of another file")
    ids = {tuple(r[2:]) for r in rows if r[0] == "library" and r[1] == provider}
    require(all(re.fullmatch("[0-9]+", v) for r in rows if r[0] == "library" for v in r[2:]),
            f"{path.name}: library identity integers")
    if len(ids) != 1:
        raise RawUnproven(f"{path.name}: provider identity missing or changed")
    backends = {}
    for i, r in enumerate(rows):
        if r[0] == "backend":
            require(r[1] in ("provider", "global") and r[2] in RAW_BACKEND and (r[1], r[2]) not in backends
                    and i > post, f"{path.name}: backend record")
            backends[r[1], r[2]] = (r[3], r[4])
    require(len(backends) == 8, f"{path.name}: backend set")
    values = {r[1]: r[2] for _, r in queries}
    return {"provider": provider, "identity": ids.pop(), "digest": digests[0][1][3], "size": digests[0][1][4],
            "values": values, "owners": backends}


def recompute(out):
    """Provider, profile and backend verdicts from the raw phases alone."""
    try:
        before, after = raw_phase(out/"mkl_before.tsv"), raw_phase(out/"mkl_after.tsv")
        if any(before[k] != after[k] for k in ("provider", "identity", "digest", "size")):
            raise RawUnproven("provider, identity or bytes changed across phases")
        require((out/"loaded_library_hash_scope.txt").read_text() == HASH_SCOPE + "\n", "library hash scope")
        hashes = [line.split("\t") for line in (out/"loaded_library_hashes.tsv").read_text().splitlines()]
        require(all(len(r) == 2 and re.fullmatch("[0-9a-f]{64}", r[0]) for r in hashes), "library hash grammar")
        if [r[0] for r in hashes if r[1] == before["provider"]] != [before["digest"]]:
            raise RawUnproven("post-run provider digest differs from the in-process digest")
    except RawUnproven as exc:
        return {"provider": UNQUALIFIED, "reason": str(exc)}
    profile = [f"{phase} {name}={p['values'][name]}" for phase, p in (("before", before), ("after", after))
               for name in RAW_QUERIES if (name.startswith("MKL_CBWR_Get") and p["values"][name] != PROFILE_BRANCH)
               or (name.startswith(("MKL_Get_Max", "MKL_Domain")) and p["values"][name] != "1")]
    problems = []
    for phase, p in (("before", before), ("after", after)):
        for name in RAW_BACKEND:
            owner, perms = p["owners"]["provider", name]
            if owner != p["provider"] or not EXEC.fullmatch(perms):
                problems.append(f"{phase} {name}")
            owner, perms = p["owners"]["global", name]
            if not ((owner, perms) == ("unresolved", "-") or (owner == p["provider"] and EXEC.fullmatch(perms))):
                problems.append(f"{phase} global {name}")
    if before["owners"] != after["owners"]:
        problems.append("owners changed")
    summary = "; ".join(f"{s} {n}={after['owners'][s, n][0]}" for s in ("provider", "global") for n in RAW_BACKEND)
    return {"provider": QUALIFIED, "provider_path": before["provider"], "digest": before["digest"],
            "profile_match": not profile, "profile_problems": profile,
            "backend_owned": not problems, "backend_problems": problems, "backend_summary": summary}


def read_words(path, count):
    data = path.read_bytes()
    require(len(data) == count*8, f"wrong word count: {path.name}")
    require(all((word & 0x7ff0000000000000) != 0x7ff0000000000000
                for (word,) in struct.iter_unpack("<Q", data)), f"nonfinite: {path.name}")
    return data


def digest(data):
    return hashlib.sha256(data).hexdigest()


def expected_markers():
    return [f"{action}_KERNEL {kernel} rep={rep}"
            for rep in (1, 2) for kernel in KERNELS for action in ("BEGIN", "END")]


def parse_job_log(path, arm):
    # Keep exact verbose evidence from the authenticated raw log. No inference
    # from maxNumCompThreads, requested environment, or CNR alone.
    markers = expected_markers()
    seen = []
    active = None
    calls = []
    outside_calls = []
    for line in path.read_text(errors="replace").splitlines():
        marker = re.search(r"((?:BEGIN|END)_KERNEL (?:gemm|dot|qr|chol) rep=[12])\s*$", line)
        if marker:
            value = marker.group(1)
            seen.append(value)
            active = value.removeprefix("BEGIN_KERNEL ") if value.startswith("BEGIN") else None
        verbose = re.search(r"\bMKL_VERBOSE\s+([A-Za-z][A-Za-z0-9_]*\(.*)$", line)
        if verbose:
            evidence = verbose.group(1)
            if not active:
                outside_calls.append(evidence)
                continue
            threads = re.search(r"\bNThr:([0-9]+)\b", evidence)
            cbwr = re.search(r"\bCBWR:([A-Za-z0-9_]+)\b", evidence)
            cnr = re.search(r"\bCNR:([A-Za-z0-9_]+)\b", evidence)
            calls.append({"kernel": active, "line": evidence,
                          "operation": evidence.split("(", 1)[0].upper(),
                          "NThr": int(threads.group(1)) if threads else None,
                          "CBWR": cbwr.group(1) if cbwr else None,
                          "CNR": cnr.group(1) if cnr else None})
    require(seen == markers, "job log kernel markers missing, duplicated or out of order")
    if arm != "verbose-only":
        require(not calls and not outside_calls, "unexpected verbose evidence in quiet arm")
        return {"status": "QUIET_LOG_OBSERVED", "calls": []}
    operations = {"gemm": {"DGEMM"}, "dot": {"DDOT"},
                  "qr": {"DGEQRF", "DGEQR2", "DORGQR", "DORMQR"},
                  "chol": {"DPOTRF", "DPOTF2"}}
    covered = {call["kernel"] for call in calls if call["NThr"] is not None
               and call["operation"] in operations[call["kernel"].split()[0]]}
    expected = {f"{kernel} rep={rep}" for rep in (1, 2) for kernel in KERNELS}
    return {"status": "VERBOSE_NTHR_COMPLETE" if covered == expected else "VERBOSE_NTHR_INCOMPLETE",
            "calls": calls, "outside_kernel_calls": outside_calls,
            "missing_NThr": sorted(expected-covered),
            "all_reported_NThr_one": bool(calls) and all(c["NThr"] == 1 for c in calls),
            "explicit_CBWR_complete": bool(calls) and all(c["CBWR"] is not None for c in calls)}


def receipt(out, arm, job_log=None):
    result = {"arm": arm, "status": "INCOMPLETE_OR_INVALID", "strict_startup": "UNQUALIFIED",
              "provider": "UNQUALIFIED", "effective_profile": "UNQUALIFIED",
              "backend_ownership": "UNQUALIFIED", "job_log": {"status": "AWAITING_AUTHENTICATED_JOB_LOG"}}
    try:
        lines = (out/"entry.txt").read_text().splitlines()
        require(lines.count(f"arm={arm}") == 1 and sum(l.startswith("arm=") for l in lines) == 1,
                "wrong or duplicate arm")
        for value in ("MATLAB function entered", f"version={VERSION}",
                      "argv -singleCompThread count=1", "argv -batch count=1",
                      "EFFECTIVE_MKL_DIAGNOSTIC_COMPLETE"):
            require(lines.count(value) == 1, f"missing or duplicate {value}")
        require([l for l in lines if l.startswith(("BEGIN_KERNEL ", "END_KERNEL "))] == expected_markers(),
                "invalid kernel marker sequence")
        stages = ["entry", "after_rep1", "after_rep2", "exit"]
        if arm == "query-only":
            stages = ["entry", "after_mex_compile", "after_query", "after_rep1",
                      "after_rep2", "after_final_query", "exit"]
        require([l[6:] for l in lines if l.startswith("stage=")] == stages, "invalid stage sequence")
        require(lines.count("compiling read-only MEX probe") == int(arm == "query-only"),
                "unexpected MEX activity")
        starts = [i for i,l in enumerate(lines) if l.startswith("stage=")] + [len(lines)]
        result["stages"] = {}
        strict = True
        for stage, lo, hi in zip(stages, starts, starts[1:]):
            section = lines[lo:hi]
            def one(prefix):
                values = [l[len(prefix):] for l in section if l.startswith(prefix)]
                require(len(values) == 1, f"{stage}: missing/duplicate {prefix}")
                return values[0]
            observations = {}
            threads = one("maxNumCompThreads=")
            require(re.fullmatch(r"[1-9][0-9]*", threads) is not None, "invalid thread count")
            strict &= threads == "1"
            for key in (*CONTROLS, "MKL_VERBOSE"):
                count = one(f"initial {key} count=")
                require(count in ("0", "1"), f"{stage}: duplicated initial control")
                initial = [l.split("=",1)[1] for l in section if l.startswith(f"initial {key}=")]
                require(len(initial) == int(count), f"{stage}: initial control count mismatch")
                current = one(f"MATLAB current {key}=")
                observations[key] = {"initial": initial, "current": current}
                if key in CONTROLS:
                    strict &= initial == [CONTROLS[key]] and current == CONTROLS[key]
                else:
                    require(initial == (["1"] if arm == "verbose-only" else []),
                            f"{stage}: incorrect initial verbose control")
                    if arm != "verbose-only":
                        require(current in ("<empty>", "0"), f"{stage}: quiet arm verbose enabled")
            maps = (out/f"maps-{stage}.txt").read_bytes()
            require(bool(maps), f"{stage}: empty MATLAB maps")
            mappings = []
            for line in maps.decode().splitlines():
                fields = line.split(maxsplit=5)
                require(len(fields) == 6 and re.fullmatch(r"[0-9a-f]+-[0-9a-f]+", fields[0])
                        and re.fullmatch(r"[0-9a-f]+:[0-9a-f]+", fields[3])
                        and fields[4].isdigit() and int(fields[4]) > 0
                        and fields[5].startswith("/opt/hostedtoolcache/MATLAB/"),
                        f"{stage}: malformed MATLAB map")
                if re.search(r"mkl|mwblas|lapack|mathspec", pathlib.Path(fields[5]).name, re.I):
                    mappings.append({"path": fields[5], "device": fields[3], "inode": fields[4]})
            result["stages"][stage] = {"threads": int(threads), "controls": observations,
                                       "maps_sha256": digest(maps), "math_mappings": mappings}
        for stage in ("after_rep1", "after_rep2"):
            require(bool(result["stages"][stage]["math_mappings"]),
                    f"{stage}: no observed math library maps")
        result["strict_startup"] = "STRICT_CONTROLS_MATCH" if strict else "STRICT_CONTROLS_FAIL"
        expected_maps = {f"maps-{stage}.txt" for stage in stages}
        require({p.name for p in out.glob("maps-*.txt")} == expected_maps, "unexpected maps snapshot")
        if arm == "query-only":
            require(all((out/f).is_file() for f in PROVIDER_FILES), "missing query provider receipt")
            raw = recompute(out)
            provider = (out/"provider_qualification.txt").read_text()
            error = (out/"provider_qualification_error.txt").read_text()
            profile = (out/"effective_profile.txt").read_text()
            backend = (out/"backend_ownership.txt").read_text()
            # A summary may claim less than the raw phases (hash_loaded also checks post-run
            # file identity), never more.
            require(provider in (QUALIFIED + "\n", UNQUALIFIED + "\n"), "invalid query provider status")
            require(provider == UNQUALIFIED + "\n" or raw["provider"] == QUALIFIED,
                    "provider summary contradicts the raw phases")
            if provider == QUALIFIED + "\n":
                require(error == "", "provider error with qualified raw phases")
                require(profile == "EFFECTIVE_PROFILE_MATCH\n" if raw["profile_match"]
                        else profile.startswith("EFFECTIVE_PROFILE_MISMATCH: "),
                        "effective profile summary contradicts the raw phases")
                verdict = re.fullmatch(r"(BACKEND_PROVIDER_OWNS_ALL|BACKEND_UNPROVEN: [^\n|]+) \| ([^\n]+)\n", backend)
                require(verdict is not None and verdict.group(2) == raw["backend_summary"]
                        and verdict.group(1).startswith("BACKEND_PROVIDER_OWNS_ALL") == raw["backend_owned"],
                        "backend ownership summary contradicts the raw phases")
                result["provider_path"], result["provider_sha256"] = raw["provider_path"], raw["digest"]
            else:
                require(error != "" and profile == UNQUALIFIED_PROFILE + "\n"
                        and backend == UNQUALIFIED_BACKEND + "\n",
                        "summaries claim more than the unqualified raw phases")
                result["provider_reason"] = raw.get("reason", "hash_loaded: " + error.strip())
            result["provider"] = provider.strip()
            result["effective_profile"] = profile.strip()
            result["backend_ownership"] = backend.strip()
        else:
            require(not any((out/f).exists() for f in PROVIDER_FILES), "unexpected provider evidence")
            result["provider"] = "NOT_APPLICABLE_NO_QUERY"
            result["effective_profile"] = "NOT_APPLICABLE_NO_QUERY"
            result["backend_ownership"] = "NOT_APPLICABLE_NO_QUERY"
        result["inputs"] = {name: digest(read_words(out/f"input-{name}.bin", count))
                            for name,count in INPUTS.items()}
        result["outputs"] = {}
        for name,count in OUTPUTS.items():
            first = read_words(out/f"{name}-r1.bin", count)
            second = read_words(out/f"{name}-r2.bin", count)
            result["outputs"][name] = {"words": count, "r1_sha256": digest(first),
                                       "r2_sha256": digest(second), "exact_repeat": first == second}
        if job_log is not None:
            result["job_log"] = parse_job_log(job_log, arm)
        result["status"] = ("EXACT_REPEAT_DIAGNOSTIC" if all(v["exact_repeat"] for v in result["outputs"].values())
                            else "REPEAT_WORD_MISMATCH")
    except (OSError, ValueError) as exc:
        result["error"] = str(exc)
        result["status"] = "INCOMPLETE_OR_INVALID"
        result["strict_startup"] = "UNQUALIFIED"
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=pathlib.Path)
    parser.add_argument("arm", choices=ARMS)
    parser.add_argument("--job-log", type=pathlib.Path)
    parser.add_argument("--write", required=True, type=pathlib.Path)
    args = parser.parse_args()
    args.write.write_text(json.dumps(receipt(args.out,args.arm,args.job_log), indent=2)+"\n")
