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
# Warm-up run in every arm before any probe (run_effective_mkl.m): tier 4 is the
# ruled 4x4 A*B, A\b and chol; tier 64 is the same at a size BLAS/LAPACK surely serve.
WARMUP_TIERS = (4, 64)
WARMUP_INPUTS = {f"warm{n}-{k}": c for n in WARMUP_TIERS
                 for k, c in (("a", n*n), ("b", n*n), ("rhs", n), ("spd", n*n))}
WARMUP_OUTPUTS = {f"warm{n}-{k}": c for n in WARMUP_TIERS
                  for k, c in (("gemm", n*n), ("solve", n), ("chol", n*n))}
# The launch environment of every job (/proc/self/environ, read by MATLAB at entry): exactly these
# values, once each (owner ruling 29 Nov 2026 (i)). MKL_CBWR=COMPATIBLE is the job label; the effective
# mode is read in-process (hash_loaded.py), not from this variable.
CONTROLS = {"MKL_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "MKL_CBWR": "COMPATIBLE"}
# MATLAB's own getenv of these, later in the process, is recorded and never judged. Genuine MATLAB
# R2026b clears MKL_NUM_THREADS from its environment (<empty> in all 90 snapshots of the 15 MATLAB jobs
# of run 46266477832, which this check wrongly failed), and the ruling replaces that getenv by the
# in-process MKL thread getters (EFFECTIVE_PROFILE_MATCH). Every other current value is still judged.
CURRENT_RECORD_ONLY = frozenset({"MKL_NUM_THREADS"})
VERSION = "26.2.0.3433840 (R2026b) Update 1"
PROVIDER_FILES = ("mkl_before.tsv", "mkl_after.tsv", "provider_qualification.txt",
                  "provider_qualification_error.txt", "loaded_library_hashes.tsv",
                  "loaded_library_hash_scope.txt", "effective_profile.txt",
                  "backend_ownership.txt", "effective_records.txt")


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
_pf_spec = importlib.util.spec_from_file_location("cpm_preflight_check", pathlib.Path(__file__).with_name("preflight_check.py"))
pf = importlib.util.module_from_spec(_pf_spec)
_pf_spec.loader.exec_module(pf)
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


def load_validator(path):
    """A hash_loaded.py by path (tests stage a copy with a temporary root and pin)."""
    spec = importlib.util.spec_from_file_location("cpm_hash_loaded_staged", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def recompute(out, root=hl.MATLAB_ROOT, profile=CONTROLS["MKL_CBWR"], validator=None):
    """What hash_loaded.py writes, from the raw phases alone (post-run checks aside)."""
    module = load_validator(validator) if validator else hl
    records = module.records_text(*module.read_phases(out), root)
    try:
        evidence = module.structural(out, root)
    except ValueError as exc:
        return {"provider": UNQUALIFIED, "error": f"{type(exc).__name__}: {exc}\n", "records": records,
                "module": module}
    backend, verdict = module.verdict_texts(evidence, profile)
    return {"provider": QUALIFIED, "evidence": evidence, "backend": backend, "profile": verdict,
            "records": records, "module": module}


def check_query_summaries(out, raw):
    """Bind every summary file's exact bytes to the raw phases; returns the receipt
    fields, built from the validated values (the files are not read again)."""
    text = {f: read_exact(out/f) for f in PROVIDER_FILES[2:]}
    status, error = text["provider_qualification.txt"], text["provider_qualification_error.txt"]
    require(text["effective_records.txt"] == raw["records"], "raw CBWR records contradict the raw phases")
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
    raw["module"].check_hash_listing(text["loaded_library_hashes.tsv"], raw["evidence"])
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


def warmup_markers():
    return [f"{action}_WARMUP tier{n}" for n in WARMUP_TIERS for action in ("BEGIN", "END")]


def arm_stages(arm):
    stages = ["entry", "after_warmup", "after_rep1", "after_rep2", "exit"]
    if arm == "query-only":
        stages = ["entry", "after_warmup", "after_mex_compile", "after_query", "after_rep1",
                  "after_rep2", "after_final_query", "exit"]
    return stages


def parse_job_log(path, arm):
    # Keep exact verbose evidence from the authenticated raw log. No inference
    # from maxNumCompThreads, requested environment, or CNR alone.
    markers = warmup_markers() + expected_markers()
    seen = []
    active = None
    calls = []
    outside_calls = []
    banners = []
    for line in path.read_text(errors="replace").splitlines():
        marker = re.search(r"((?:BEGIN|END)_(?:KERNEL (?:gemm|dot|qr|chol) rep=[12]|WARMUP tier(?:4|64)))\s*$", line)
        if marker:
            value = marker.group(1)
            seen.append(value)
            active = value.split(" ", 1)[1] if value.startswith("BEGIN") else None
            if active and value.startswith("BEGIN_WARMUP"):
                active = "warmup " + active
        banner = re.search(r"\bMKL_VERBOSE\s+(oneMKL [^\r\n]*)$", line)
        if banner:
            banners.append(banner.group(1))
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
    require(seen == markers, "job log warm-up or kernel markers missing, duplicated or out of order")
    if arm != "verbose-only":
        require(not calls and not outside_calls and not banners, "unexpected verbose evidence in quiet arm")
        return {"status": "QUIET_LOG_OBSERVED", "calls": []}
    operations = {"gemm": {"DGEMM"}, "dot": {"DDOT"},
                  "qr": {"DGEQRF", "DGEQR2", "DORGQR", "DORMQR"},
                  "chol": {"DPOTRF", "DPOTF2"}}
    covered = {call["kernel"] for call in calls if call["NThr"] is not None
               and call["kernel"].split()[0] in operations
               and call["operation"] in operations[call["kernel"].split()[0]]}
    expected = {f"{kernel} rep={rep}" for rep in (1, 2) for kernel in KERNELS}
    cnr_values = sorted({c["CNR"] for c in calls if c["CNR"] is not None})
    return {"status": "VERBOSE_NTHR_COMPLETE" if covered == expected else "VERBOSE_NTHR_INCOMPLETE",
            "calls": calls, "outside_kernel_calls": outside_calls,
            "missing_NThr": sorted(expected-covered),
            "all_reported_NThr_one": bool(calls) and all(c["NThr"] == 1 for c in calls),
            "explicit_CBWR_complete": bool(calls) and all(c["CBWR"] is not None for c in calls),
            # Records for the CBWR hypotheses; not part of any verdict.
            "warmup_call_count": sum(c["kernel"].startswith("warmup ") for c in calls),
            "first_call_CNR": calls[0]["CNR"] if calls else None,
            "CNR_values": cnr_values, "banners": banners,
            "banner_names_pinned_build": bool(banners) and all(
                "oneMKL 2025 Update 3 Product build 20251007" in b for b in banners)}


def parse_records(text):
    """effective_records.txt (already bound byte for byte to the raw phases) as rows."""
    rows = []
    for line in text[:-1].split("\n"):
        fields = line.split("\t")
        if fields[3:] == ["unavailable"]:
            rows.append({"phase": fields[1], "name": fields[2], "value": None})
        else:
            rows.append({"phase": fields[1], "name": fields[2], "value": int(fields[3]),
                         "label": fields[4], "provider": fields[5]})
    return rows


def native_cbwr(path):
    """MKL_CBWR as the probe's own getenv saw it in the before phase (record only)."""
    try:
        rows = [line.split("\t") for line in read_exact(path).split("\n")]
    except (OSError, ValueError):
        return None
    values = [row[2] for row in rows if row[:2] == ["native_getenv", "MKL_CBWR"] and len(row) == 3]
    return values[0] if len(values) == 1 else None


def hypothesis_records(result):
    """Facts bearing on why MKL reports CNR:AUTO while MKL_CBWR=COMPATIBLE is set, as records.

    H1: MATLAB sets CBWR itself after loading MKL. H2: MATLAB's mkl.so does not honour
    MKL_CBWR. H3: the CNR text is a label and not the effective branch. No field here is
    a verdict or enters a status; the arms are merged and described by score_replicas.py."""
    stage = result["stages"]["after_warmup"]
    record = {"status": "RECORD_ONLY_NOT_A_VERDICT",
              "requested_MKL_CBWR": {"initial": stage["controls"]["MKL_CBWR"]["initial"],
                                     "current": stage["controls"]["MKL_CBWR"]["current"]},
              "mkl_so_mapped_after_warmup": stage["mkl_so_mapped"]}
    if "effective_records" in result:
        by_phase = {phase: {r["name"].split(":")[1]: r["value"] for r in result["effective_records"]
                            if r["phase"] == phase} for phase in ("before", "after")}
        record["effective_CBWR_raw"] = by_phase
        record["effective_CBWR_unchanged_across_run"] = (
            None if None in by_phase["before"].values() or None in by_phase["after"].values()
            else by_phase["before"] == by_phase["after"])
        record["native_getenv_MKL_CBWR"] = result["native_getenv_MKL_CBWR"]
        record["version_string"] = result.get("version_string")
    log = result["job_log"]
    if "CNR_values" in log:
        record["verbose"] = {key: log[key] for key in
                             ("first_call_CNR", "CNR_values", "banners", "warmup_call_count")}
    return record


def receipt(out, arm, job_log=None, validator=None):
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
        require([l for l in lines if l.startswith(("BEGIN_WARMUP ", "END_WARMUP "))] == warmup_markers(),
                "invalid warm-up marker sequence")
        stages = arm_stages(arm)
        require([l[6:] for l in lines if l.startswith("stage=")] == stages, "invalid stage sequence")
        # The warm-up runs after the entry snapshot and before the after_warmup one, so
        # that mkl.so is mapped before any probe in every arm.
        warm = [i for i, l in enumerate(lines) if l.startswith(("BEGIN_WARMUP ", "END_WARMUP "))]
        require(lines.index("stage=entry") < warm[0] and warm[-1] < lines.index("stage=after_warmup"),
                "warm-up outside the entry and after_warmup snapshots")
        if arm == "query-only":
            require(lines.index("stage=after_warmup") < lines.index("compiling read-only MEX probe"),
                    "probe compiled before the warm-up")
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
                    strict &= initial == [CONTROLS[key]]
                    if key not in CURRENT_RECORD_ONLY:
                        strict &= current == CONTROLS[key]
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
                                       "maps_sha256": digest(maps), "math_mappings": mappings,
                                       "mkl_so_mapped": any(pathlib.PurePosixPath(m["path"]).name == "mkl.so"
                                                            for m in mappings)}
        for stage in ("after_rep1", "after_rep2"):
            require(bool(result["stages"][stage]["math_mappings"]),
                    f"{stage}: no observed math library maps")
        result["strict_startup"] = "STRICT_CONTROLS_MATCH" if strict else "STRICT_CONTROLS_FAIL"
        expected_maps = {f"maps-{stage}.txt" for stage in stages}
        require({p.name for p in out.glob("maps-*.txt")} == expected_maps, "unexpected maps snapshot")
        if arm == "query-only":
            require(all((out/f).is_file() for f in PROVIDER_FILES), "missing query provider receipt")
            raw = recompute(out, validator=validator)
            result.update(check_query_summaries(out, raw))
            if raw["provider"] == QUALIFIED:
                result["version_string"] = raw["evidence"]["before"]["values"]["MKL_Get_Version_String"]
            result["effective_records"] = parse_records(raw["records"])
            result["native_getenv_MKL_CBWR"] = native_cbwr(out/"mkl_before.tsv")
            # The no-MATLAB ABI preflight ran before MATLAB, on this very mkl.so.
            result["preflight"] = pf.check_result(out)
            if raw["provider"] == QUALIFIED:
                require((result["preflight"]["provider"], result["preflight"]["provider_sha256"])
                        == (raw["evidence"]["provider"], raw["evidence"]["digest"]),
                        "preflight provider differs from the provider MATLAB used")
        else:
            require(not any((out/f).exists() for f in PROVIDER_FILES), "unexpected provider evidence")
            require(not any((out/f).exists() for f in (pf.RESULT, *pf.RAW_FILES)), "unexpected preflight evidence")
            result["preflight"] = "NOT_APPLICABLE_NO_QUERY"
            result["provider"] = "NOT_APPLICABLE_NO_QUERY"
            result["effective_profile"] = "NOT_APPLICABLE_NO_QUERY"
            result["backend_ownership"] = "NOT_APPLICABLE_NO_QUERY"
        result["warmup"] = {"inputs": {name: digest(read_words(out/f"{name}.bin", count))
                                       for name, count in WARMUP_INPUTS.items()},
                            "outputs": {name: digest(read_words(out/f"{name}.bin", count))
                                        for name, count in WARMUP_OUTPUTS.items()}}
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
        result["hypothesis_records"] = hypothesis_records(result)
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
