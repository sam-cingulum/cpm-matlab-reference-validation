"""Diagnostic receipt; raw job log is supplied only after API custody verification."""
import argparse
import hashlib
import importlib.util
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


# The query arm's summaries are re-derived from the raw probe phases with the
# same pure validator hash_loaded.py uses (structural, verdict_texts,
# check_hash_listing), so the two cannot drift (D3 and Watson, 29 Nov). Every
# summary byte must equal what that code yields from the receipt's own bytes.
# Only hash_loaded's post-run filesystem checks (on-disk canonical path, regular
# file, dev/inode/size against stat, unchanged while hashed, non-provider
# library bytes) cannot be repeated offline; a refusal there is a PostRunError.
_spec = importlib.util.spec_from_file_location("cpm_hash_loaded", pathlib.Path(__file__).with_name("hash_loaded.py"))
hl = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(hl)
QUALIFIED, UNQUALIFIED = hl.QUALIFIED, hl.UNQUALIFIED
UNQUALIFIED_PROFILE = hl.PROFILE_MISMATCH + ": provider evidence unqualified"
UNQUALIFIED_BACKEND = hl.BACKEND_UNPROVEN + ": provider evidence unqualified"
HASH_SCOPE = "POST_RUN_FILE_BYTES_ONLY; mapped identity observed in MATLAB"
UNQUALIFIED_FIELDS = {"provider": UNQUALIFIED, "effective_profile": UNQUALIFIED_PROFILE,
                      "backend_ownership": UNQUALIFIED_BACKEND}
POST_RUN_REFUSAL = re.compile(r"PostRunError: [^\r\n]+\n")


def read_exact(path):
    """A summary file's bytes as written: strict UTF-8, no newline translation
    (Path.read_text folds CRLF and CR into LF; D3 29 Nov)."""
    return path.read_bytes().decode("utf-8")


def exact_lines(data, name):
    """LF-terminated lines of MATLAB-written bytes; no CR, no other separators."""
    text = data.decode("utf-8")
    require(text.endswith("\n") and "\r" not in text, f"malformed line stream: {name}")
    return text[:-1].split("\n")


def recompute(out, root=hl.MATLAB_ROOT, profile=CONTROLS["MKL_CBWR"]):
    """What hash_loaded.py writes, from the raw phases alone (post-run checks aside)."""
    try:
        evidence = hl.structural(out, root)
    except ValueError as exc:
        return {"provider": UNQUALIFIED, "error": f"{type(exc).__name__}: {exc}\n"}
    backend, verdict = hl.verdict_texts(evidence, profile)
    return {"provider": QUALIFIED, "evidence": evidence, "backend": backend, "profile": verdict}


def check_query_summaries(out, raw):
    """Bind every summary file's exact bytes to the raw phases; returns the receipt
    fields, built from the validated values (the files are not read again)."""
    text = {f: read_exact(out/f) for f in PROVIDER_FILES[2:]}
    status, error = text["provider_qualification.txt"], text["provider_qualification_error.txt"]
    require(text["loaded_library_hash_scope.txt"] == HASH_SCOPE + "\n", "library hash scope")
    require(status in (QUALIFIED + "\n", UNQUALIFIED + "\n"), "invalid query provider status")
    unqualified = (text["effective_profile.txt"] == UNQUALIFIED_PROFILE + "\n"
                   and text["backend_ownership.txt"] == UNQUALIFIED_BACKEND + "\n"
                   and text["loaded_library_hashes.tsv"] == "")
    if raw["provider"] == UNQUALIFIED:
        require(status == UNQUALIFIED + "\n" and error == raw["error"] and unqualified,
                "summaries contradict the raw phases' rejection")
        return dict(UNQUALIFIED_FIELDS, provider_reason=raw["error"][:-1])
    if status == UNQUALIFIED + "\n":
        require(POST_RUN_REFUSAL.fullmatch(error) is not None and unqualified,
                "summaries claim more than the unqualified raw phases")
        return dict(UNQUALIFIED_FIELDS, provider_reason="hash_loaded post-run: " + error[:-1])
    require(error == "", "provider error with qualified raw phases")
    require(text["effective_profile.txt"] == raw["profile"], "effective profile summary contradicts the raw phases")
    require(text["backend_ownership.txt"] == raw["backend"], "backend ownership summary contradicts the raw phases")
    hl.check_hash_listing(text["loaded_library_hashes.tsv"], raw["evidence"])
    return {"provider": QUALIFIED, "effective_profile": raw["profile"][:-1],
            "backend_ownership": raw["backend"][:-1],
            "provider_path": raw["evidence"]["provider"], "provider_sha256": raw["evidence"]["digest"]}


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
        lines = exact_lines((out/"entry.txt").read_bytes(), "entry.txt")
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
            for line in exact_lines(maps, f"maps-{stage}.txt"):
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
            result.update(check_query_summaries(out, raw))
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
