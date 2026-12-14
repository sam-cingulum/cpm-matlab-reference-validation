"""V1436 copy of V1435's pair_gate.py (direct_cpm_cv_v1435_probe at public 1d9130b6), itself V1433's with the probe
suite added. The only changes from V1435: the suite name (v1436, CPM_V1436_MODE, schema v1436-matlab-input-v1), its
counts (probe 6 + 34, smoke 2 + 3) and the row check of the recorded-only "plain" primitive kind. V1435's note: the
suite has results original_<rep>.json and primitives_<rep>.json, row checks for the capture and the part-A
primitives, and requires the exact approved CPU model strings (lead ruling, 15 Dec 2026).

The clean run and the probed run of one job: start records, the seal, the comparison and the final verdict.

Ruled by Sam, 30 Nov 2026: every job starts MATLAB twice on one machine. The clean run has no warm-up, MEX
compile, probe or probe-folder addpath. The probed run has them all. Their real results must be the same bytes.
The clean run goes first (README). The workflow calls this script outside MATLAB, in this order:

    pair_gate.py begin-clean  <suite-dir> <matlab-root> <os> <replica>               before the clean run
    pair_gate.py begin-probed <suite-dir> <matlab-root> <os> <replica> <sealed-dir>  before the probed run
    pair_gate.py reopen       <suite-dir> <sealed-dir>                               after it, always
    pair_gate.py finish       <suite-dir>                     only if every earlier step of the job passed

  begin-clean   refuses if any run has left an output or a probe folder. It makes out_clean/ (with a copy of the job
                record out/original_cpu.txt, to which the clean run adds its entry lines) and out_pair/, and writes
                out_pair/clean_begin.json.
  begin-probed  refuses unless the clean run is complete and nothing of the probed run is there. It writes
                out_pair/probed_begin.json and out_pair/seal.tsv (each clean file's size, SHA-256, inode and times),
                and moves out_clean/ to <sealed-dir>, outside the suite directory, with mode 000. The probed
                run therefore can't read the clean run's files, and no unreadable folder is in MATLAB's folder.
  reopen        writes out_pair/seal.txt (SEALED only if the folder still had mode 000) and moves it back.
  finish        refuses unless all of this holds: the sealed files are the same files; each folder holds exactly its
                own files; both start records describe one job on one machine with the same files, and nothing in the
                suite directory has changed since; each MATLAB process started inside its own run; the clean run has no
                trace of the probes; the case counts and file sizes agree; each run's repetitions are equal; and
                the clean run's results equal the probed run's. Then it writes out_pair/clean_receipt.json, checks
                the probed run's warm-up bytes, and writes out/side_effects.txt last of all.

The clean run's receipt doesn't prove the effective MKL settings: only the probed run has the probes. No part of this
script computes a result. It fails closed (PAIR_REFUSED, exit 1). side_effects.txt says nothing about the
checks of other steps, so a scorer must never rely on it alone.
"""
import hashlib
import math
import importlib.util
import json
import os
import pathlib
import re
import stat
import struct
import subprocess
import sys

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("cpm_verify_effective", HERE / "verify_effective.py")
ve = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ve)
require, GateError, lf_lines = ve.require, ve.GateError, ve.lf_lines

RELEASE = "26.2.0.3433840 (R2026b) Update 1"
SUITES = {
    "v1433": {"cases": 29, "results": ("original_{}.json",)},
    "v1436": {"cases": 40, "results": ("original_{}.json", "primitives_{}.json")},
    "v1427": {"cases": 4794, "results": ("words_{}.bin", "fields_{}.csv", "status_{}.tsv"),
              "status": "case\tstatus\terror_id_hex\terror_text_hex\twarning_id_hex\twarning_text_hex\tconsole_hex"},
    "v1428": {"cases": 4096, "results": ("words_{}.bin", "status_{}.tsv"),
              "status": "case\tstatus\tclass\trows\tcolumns\terror_id_hex\terror_text_hex\twarning_id_hex"
                        "\twarning_text_hex\tconsole_hex"},
}
FIELDS = "case,field,rows,columns,class,word_bytes"
RUN_FILES = ("original_cpu.txt", "provenance.json", "run_receipt.tsv")
PROBED_FILES = ("input_sha256.txt", "argv_census.tsv", "warmup_before.bin", "warmup_after.bin", "mkl_before.tsv",
                "mkl_after.tsv", "wrapper_before.tsv", "wrapper_after.tsv", "provider_qualification.txt",
                "provider_qualification_error.txt", "loaded_library_hashes.tsv", "loaded_library_hash_scope.txt",
                "effective_records.txt", "effective_profile.txt", "backend_ownership.txt", "wrapper_target.txt",
                "backend_wrappers.tsv")
JOB_FILES = ("original_cpu.txt", "input_sha256.txt", "wrapper-static.txt")      # in out/ before any MATLAB run
MAY_BE_EMPTY = ("provider_qualification_error.txt", "wrapper-static.txt")
PROBES = ("effective_warmup", "check_effective_mkl", "mkl_probe", "wrapper_target")
# Every variable that could change MATLAB, MKL or the loader, and the job's identity. None is a secret.
ENVIRONMENT = ("GITHUB_SHA", "GITHUB_REF", "GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT", "GITHUB_JOB", "GITHUB_REPOSITORY",
               "RUNNER_OS", "RUNNER_ARCH", "RUNNER_NAME", "ImageOS", "ImageVersion", "CPM_MATRIX_OS",
               "CPM_BACKEND_RULE", "CPM_V1433_MODE", "CPM_V1436_MODE", "MKL_NUM_THREADS", "OMP_NUM_THREADS", "MKL_CBWR", "MKL_VERBOSE", "MKL_DYNAMIC",
               "MKL_DOMAIN_NUM_THREADS", "MKL_DEBUG_CPU_TYPE", "MKL_ENABLE_INSTRUCTIONS", "OMP_DYNAMIC",
               "KMP_AFFINITY", "BLAS_VERSION", "LAPACK_VERSION", "LD_LIBRARY_PATH", "LD_PRELOAD", "MATLABPATH",
               "MATLAB_PREFDIR", "PATH", "HOME", "TMPDIR", "LANG", "LC_ALL")
OWN_FIELDS = ("role", "uptime")                 # the only fields of the two start records that may differ
PROVENANCE = {"classification", "V12", "release", "blas", "lapack", "mkl_cbwr", "initial_mkl_cbwr", "initial_threads",
              "final_threads", "initial_mkl_num_threads", "final_mkl_num_threads", "initial_omp_num_threads",
              "final_omp_num_threads", "run_id", "public_commit", "cases", "proc_mkl_num_threads",
              "proc_omp_num_threads", "proc_mkl_cbwr", "argv_single_comp_thread_count", "run_attempt", "public_ref",
              "job_key", "job_os", "lscpu"}
PROBED_PROVENANCE = {"effective_mkl_gate", "expected_cbwr_effective_mode", "mkl_provider",
                     "current_entry_mkl_num_threads", "argv_batch_count", "argv_r_count", "argv_argc",
                     "argv_batch_command"}
# MATLAB clears MKL_NUM_THREADS (Sam, 29 Nov). The BLAS and LAPACK version text may be read before MKL is loaded.
RECORD_ONLY = {"initial_mkl_num_threads", "final_mkl_num_threads", "blas", "lapack"}


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def this_suite(suite):
    found = [p.name[4:-8] for p in suite.glob("run_*_clean.m")]
    require(len(found) == 1 and found[0] in SUITES, f"not one known suite: {found}")
    config = dict(SUITES[found[0]])
    if found[0] == "v1433":
        mode = os.environ.get("CPM_V1433_MODE")
        require(mode in ("holdout", "smoke"), "missing V1433 mode")
        config["cases"] = 4 if mode == "smoke" else 29
    if found[0] == "v1436":
        mode = os.environ.get("CPM_V1436_MODE")
        require(mode in ("probe", "smoke"), "missing V1436 mode")
        config["cases"] = 5 if mode == "smoke" else 40
    return found[0], config


def result_names(config):
    return [name.format(rep) for name in config["results"] for rep in (1, 2)]


def stable_cpu(text):
    """lscpu's fields without clock speeds, which change by the second."""
    fields = {}
    for line in text.split("\n"):
        key, colon, value = line.partition(":")
        if colon and not key.strip().endswith("MHz"):
            fields.setdefault(key.strip(), []).append(value.strip())
    return fields


EXACT_CPU = ("AMD EPYC 7763 64-Core Processor", "AMD EPYC 9V45 96-Core Processor")


def model_of(cpu):
    models = cpu.get("Model name", [])
    require(len(models) == 1 and ve.APPROVED_CPU.fullmatch(models[0]) is not None, f"CPU model is not approved: {models}")
    require(models[0] in EXACT_CPU, f"CPU model is not one of the exact approved strings: {models}")
    return models[0]


def suite_hashes(suite):
    return {p.name: sha256(p) for p in sorted(suite.iterdir()) if not p.is_dir()}


def probe_folders(version):
    """Where MATLAB's tempdir can be: TMPDIR, or /tmp."""
    return [pathlib.Path(base) / f"{version}_effective_mkl_probe" for base in {os.environ.get("TMPDIR") or "/tmp", "/tmp"}]


def require_no_probe_folder(version):
    for folder in probe_folders(version):
        require(not os.path.lexists(folder), f"probe folder {folder} exists before the probed run")


def require_only_job_files(out):
    names = {p.name for p in out.iterdir()}
    require({"original_cpu.txt", "input_sha256.txt"} <= names, "out/ has no job record")
    extra = sorted(names - set(JOB_FILES))
    require(not extra, f"out/ already has run outputs: {extra}")


def require_files(folder, names, optional=()):
    """Exactly these names, each a non-empty regular file that shares its data with no other file."""
    found = {p.name for p in folder.iterdir()}
    missing, extra = sorted(set(names) - found), sorted(found - set(names) - set(optional))
    require(not missing and not extra, f"missing {missing}, extra {extra}")
    for name in sorted(found):
        info = (folder / name).lstat()
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, f"{name} is not a regular file of its own")
        require(info.st_size > 0 or name in MAY_BE_EMPTY, f"{name} is empty")


def named(label, check, *args, **kw):
    try:
        return check(*args, **kw)
    except GateError as exc:
        raise GateError(f"{label}: {exc}") from None


def start_record(role, suite, root, os_label, replica):
    job = (suite / "out" / "original_cpu.txt").read_bytes()
    lscpu = subprocess.run(["lscpu"], capture_output=True, text=True, check=True).stdout
    cpu = stable_cpu(lscpu)
    model_of(cpu)
    return {
        "role": role,
        "uptime": pathlib.Path("/proc/uptime").read_text().split()[0],
        "clock_ticks": os.sysconf("SC_CLK_TCK"),
        "boot_id": pathlib.Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
        "job_os": os_label,
        "replica": replica,
        "environment": {key: os.environ.get(key) for key in ENVIRONMENT},
        "cpu": cpu,
        "suite_sha256": suite_hashes(suite),
        "input_sha256": {p.name: sha256(p) for p in sorted((suite / "input").iterdir())},
        "matlab_sha256": {name: sha256(root / "bin" / "glnxa64" / name) for name in ("mkl.so", "libmwmathspec.so")},
        "job_record_bytes": len(job),
        "job_record_sha256": hashlib.sha256(job).hexdigest(),
    }


def write_json(path, value):
    with path.open("x") as handle:
        handle.write(json.dumps(value, indent=1, sort_keys=True) + "\n")


def begin_clean(suite, root, os_label, replica):
    version, _ = this_suite(suite)
    for name in ("out_clean", "out_pair"):
        require(not os.path.lexists(suite / name), f"{name} already exists")
    require_only_job_files(suite / "out")
    require_no_probe_folder(version)
    record = start_record("clean", suite, root, os_label, replica)
    (suite / "out_clean").mkdir()
    (suite / "out_clean" / "original_cpu.txt").write_bytes((suite / "out" / "original_cpu.txt").read_bytes())
    (suite / "out_pair").mkdir()
    write_json(suite / "out_pair" / "clean_begin.json", record)


def seal_lines(clean):
    lines = []
    for path in sorted(clean.iterdir()):
        info = path.lstat()
        lines.append(f"{path.name}\t{info.st_size}\t{sha256(path)}\t{info.st_ino}\t{info.st_mtime_ns}\t{info.st_ctime_ns}\n")
    return "".join(lines)


def begin_probed(suite, root, os_label, replica, sealed):
    version, config = this_suite(suite)
    clean, pair = suite / "out_clean", suite / "out_pair"
    require((pair / "clean_begin.json").is_file() and clean.is_dir(), "the clean run has not started")
    named("clean run", require_files, clean, [*RUN_FILES, *result_names(config)])
    named("clean run", read_receipt, clean / "run_receipt.tsv", "clean")
    require_only_job_files(suite / "out")
    require_no_probe_folder(version)
    require(not os.path.lexists(sealed), f"{sealed} already exists")
    record = start_record("probed", suite, root, os_label, replica)
    with (pair / "seal.tsv").open("x") as handle:
        handle.write(seal_lines(clean))
    clean.rename(sealed)
    sealed.chmod(0)
    write_json(pair / "probed_begin.json", record)


def reopen(suite, sealed):
    """Evidence first: it never refuses, and finish reads what it wrote."""
    if not sealed.is_dir():
        print("Nothing was sealed")
        return
    closed = stat.S_IMODE(sealed.lstat().st_mode) == 0
    back, pair = suite / "out_clean", suite / "out_pair"
    if os.path.lexists(back):
        closed, back = False, pair / "out_clean_sealed"
    sealed.chmod(0o700)
    sealed.rename(back)
    (pair / "seal.txt").write_text("SEALED\n" if closed else "NOT_SEALED\n")


def read_receipt(path, role):
    rows = [line.split("\t") for line in lf_lines(path)]
    fixed = ["receipt", "role", "stat", "release", "cmdline", "argc", *["flag"] * len(ve.CENSUS_FLAGS), "other",
             "probe_dirs", "probe_on_path"]
    n = len(fixed)
    require([r[0] for r in rows[:n]] == fixed and rows[-1] == ["receipt_end"], "receipt rows")
    require(all(len(r) == (3 if r[0] == "flag" else 2) for r in rows[:n]), "receipt columns")
    body = rows[n:-1]
    require(all(len(r) == 2 and r[0] in ("loaded_m", "loaded_mex", "mapped_mex") for r in body), "receipt lists")
    value = {r[0]: r[1] for r in rows[:n] if r[0] != "flag"}
    require(value["receipt"] == "v1" and value["role"] == role, f"receipt role is {value['role']}, not {role}")
    require(value["release"] == RELEASE, f"release {value['release']}")
    require(value["cmdline"] == "OK", "argv cmdline")
    flags = [r for r in rows[:n] if r[0] == "flag"]
    require([r[1] for r in flags] == ve.CENSUS_FLAGS, "argv flags")
    numbers = [value["argc"], value["other"], *[r[2] for r in flags]]
    require(all(re.fullmatch("0|[1-9][0-9]*", x) for x in numbers), "argv numbers")
    counts = {r[1]: int(r[2]) for r in flags}
    argc, other = int(value["argc"]), int(value["other"])
    require(argc - 1 == sum(counts.values()) + other and other >= 1, "argv arithmetic")
    require((counts["-singleCompThread"], counts["-batch"], counts["-r"]) == (1, 1, 0), "argv startup route")
    match = re.fullmatch(r"([1-9][0-9]*) \(.*\) (.*)", value["stat"])
    after = match[2].split() if match else []
    require(len(after) > 19 and after[19].isdigit(), "process stat")     # field 22 of /proc/<pid>/stat: start time
    return {"process": (int(match[1]), int(after[19])), "argv": dict(counts, argc=argc, other=other),
            "probe_dirs": value["probe_dirs"], "probe_on_path": value["probe_on_path"],
            "lists": {kind: [r[1] for r in body if r[0] == kind] for kind in ("loaded_m", "loaded_mex", "mapped_mex")}}


def check_records(pair):
    names = ("clean_begin.json", "probed_begin.json")
    named("out_pair", require_files, pair, [*names, "seal.tsv", "seal.txt"])
    require((pair / "seal.txt").read_bytes() == b"SEALED\n", "the clean run's seal was opened during the probed run")
    clean, probed = (json.loads((pair / name).read_bytes()) for name in names)
    require((clean["role"], probed["role"]) == ("clean", "probed"), "the start records' roles")
    differ = sorted(k for k in clean.keys() | probed.keys() if k not in OWN_FIELDS and clean.get(k) != probed.get(k))
    require(not differ, f"the two runs' records differ: {', '.join(differ)}")
    model_of(clean["cpu"])
    return clean, probed


def check_order(records, receipts):
    """Each MATLAB process started after its own start record, and the clean one before the probed run's record."""
    hz = records[0]["clock_ticks"]
    begins = [int(float(record["uptime"]) * hz) for record in records]
    (_, clean), (_, probed) = (receipt["process"] for receipt in receipts)
    require(begins[0] <= clean <= begins[1] <= probed, "a MATLAB process did not start inside its own run")
    require(receipts[0]["process"] != receipts[1]["process"], "the two runs are one MATLAB process")


def check_job_records(suite, record):
    size, digest = record["job_record_bytes"], record["job_record_sha256"]
    for label, folder in (("clean", "out_clean"), ("probed", "out")):
        data = (suite / folder / "original_cpu.txt").read_bytes()
        require(hashlib.sha256(data[:size]).hexdigest() == digest,
                f"the {label} run's original_cpu.txt does not start with the job record")
    tail = (suite / "out_clean" / "original_cpu.txt").read_bytes()[size:].decode("utf-8").split("\n")
    expected = [f"MATLAB {when} {key}={value}" for key, value in
                (("MKL_NUM_THREADS", "1"), ("OMP_NUM_THREADS", "1"), ("MKL_CBWR", ve.JOB_LABEL))
                for when in ("initial", "current")]
    expected += ["MATLAB argv -singleCompThread count=1", "MATLAB entry maxNumCompThreads=1", ""]
    # Record only: the current MKL_NUM_THREADS, whatever its value (MATLAB clears it).
    record_only = "MATLAB current MKL_NUM_THREADS="
    tail = [expected[1] if i == 1 and line.startswith(record_only) else line for i, line in enumerate(tail)]
    require(tail == expected, "the clean run's MATLAB entry record")


def check_provenance(suite, config, record):
    clean, probed = (json.loads((suite / folder / "provenance.json").read_bytes()) for folder in ("out_clean", "out"))
    require(set(clean) == PROVENANCE, f"provenance: clean keys {sorted(set(clean) ^ PROVENANCE)}")
    require(set(probed) == PROVENANCE | PROBED_PROVENANCE,
            f"provenance: probed keys {sorted(set(probed) ^ (PROVENANCE | PROBED_PROVENANCE))}")
    differ = sorted(k for k in PROVENANCE - RECORD_ONLY - {"lscpu"} if clean[k] != probed[k])
    require(not differ, f"provenance: the two runs differ: {', '.join(differ)}")
    environment = record["environment"]
    expected = {"release": RELEASE, "cases": config["cases"], "initial_threads": 1, "final_threads": 1,
                "run_id": environment["GITHUB_RUN_ID"], "public_commit": environment["GITHUB_SHA"],
                "run_attempt": environment["GITHUB_RUN_ATTEMPT"], "job_os": record["job_os"]}
    if config["results"] == ("original_{}.json", "primitives_{}.json"):
        expected["classification"] = "V1436_DIRECT_CPM_CV_" + environment["CPM_V1436_MODE"].upper()
    else:
        expected["classification"] = "V1433_DIRECT_CPM_CV_" + environment["CPM_V1433_MODE"].upper()
    expected["V12"] = "SEALED"
    wrong = sorted(k for k, v in expected.items() if clean[k] != v)
    require(not wrong, f"provenance: not this job's values: {', '.join(wrong)}")
    cpus = [stable_cpu(p["lscpu"]) for p in (clean, probed)]
    require(cpus[0] == cpus[1], "provenance: lscpu differs between the two runs")
    require(model_of(cpus[0]) == model_of(record["cpu"]), "CPU model differs between MATLAB and the workflow")


def packed(value):
    require(isinstance(value, dict) and set(value) == {"shape", "words"}, "packed fields")
    shape, words = value["shape"], value["words"]
    require(isinstance(shape, list) and len(shape) >= 2 and
            all(type(d) is int and d >= 0 for d in shape), "packed shape")
    require(isinstance(words, list) and len(words) == math.prod(shape) and
            all(isinstance(w, str) and re.fullmatch("[0-9a-f]{16}", w) for w in words), "packed words")


def inspect_packed(value):
    if isinstance(value, dict):
        if "words" in value:
            packed(value)
        else:
            for child in value.values():
                inspect_packed(child)
    elif isinstance(value, list):
        for child in value:
            inspect_packed(child)


def outcome(value):
    require(isinstance(value, dict) and set(value) == {"status", "error_id", "error_message"}, "outcome fields")
    require(value["status"] in ("returned", "source_error") and
            all(isinstance(value[k], str) for k in ("error_id", "error_message")), "outcome status")
    if value["status"] == "returned":
        require(not value["error_id"] and not value["error_message"], "unexpected returned error")


def sequence(value):
    return value if isinstance(value, list) else [value]


def strings(value, fields):
    require(all(isinstance(value[k], str) for k in fields), "missing console/warning text")


def check_direct_rows(rows, inputs):
    cases = inputs["cases"]
    require(inputs["schema"] == "v1433-matlab-input-v1" and inputs["mode"] in ("holdout", "smoke"), "metadata schema")
    require(isinstance(rows, list) and len(rows) == len(cases), "result count")
    for row, case in zip(rows, cases):
        n, k = case["n"], case["k"]
        require(row["id"] == case["id"], "case identity/order")
        outcome(row["source_outcome"])
        strings(row, ("source_console", "source_warning_id", "source_warning_message"))
        packed(row["source_prediction"])
        packed(row["post_source_rng"])
        require(row["post_source_rng"]["shape"] == [1, 4], "RNG draw shape")
        perm = sequence(row["permutation_zero_based"])
        require(len(perm) == n and all(type(i) is int for i in perm) and sorted(perm) == list(range(n)), "permutation")
        standalone = row["standalone"]
        if 1 <= k <= n:
            require(standalone["status"] == "reconstructed", "missing reconstruction")
            packed(standalone["prediction"])
            require(type(standalone["all_folds_returned"]) is bool and type(standalone["equals_original_words"]) is bool, "reconstruction flags")
            require(sequence(standalone["omitted_zero_based"]) == perm[k*(n//k):], "omitted indices")
            folds = standalone["folds"]
            require(isinstance(folds, list) and len(folds) == k, "fold count")
            returned = []
            for i, fold in enumerate(folds):
                held = perm[i*(n//k):(i+1)*(n//k)]
                require(fold["fold"] == i+1 and sequence(fold["held_zero_based"]) == held and
                        sequence(fold["train_zero_based"]) == sorted(set(perm)-set(held)), "fold indices")
                outcome(fold["outcome"])
                strings(fold, ("console", "warning_id", "warning_message", "screening_console", "screening_warning_id", "screening_warning_message"))
                screening = fold["screening"]
                require(screening["status"] in ("returned", "diagnostic_error"), "screening status")
                if screening["status"] == "returned":
                    for field in ("r", "p", "mask"):
                        packed(screening[field])
                    require(isinstance(screening["train_summary"], list), "screening summaries")
                ok = fold["outcome"]["status"] == "returned"
                returned.append(ok)
                if ok:
                    require(set(fold["trace"]) == {"r", "p", "mask", "beta", "prediction"}, "fold trace")
                    for value in fold["trace"].values():
                        packed(value)
                    strings(fold, ("diagnostic_console", "diagnostic_warning_id", "diagnostic_warning_message"))
                    diagnostic = fold["diagnostic"]
                    require(diagnostic["status"] in ("returned", "diagnostic_error"), "diagnostic status")
                    if diagnostic["status"] == "returned":
                        require(all(isinstance(diagnostic[field], list) for field in ("train_summary", "held_summary")), "diagnostic summaries")
                        fit = diagnostic["standalone_robustfit"]
                        require(fit["status"] in ("returned", "diagnostic_error"), "robustfit status")
                        if fit["status"] == "returned":
                            packed(fit["beta"])
                            require(isinstance(fit["stats"], dict) and bool(fit["stats"]), "robustfit stats")
                inspect_packed(fold)
            require(standalone["all_folds_returned"] == all(returned), "fold return flag")
        else:
            require(standalone == {"status": "not_reconstructed_invalid_fold_shape"}, "unexpected reconstruction")
        if inputs["mode"] == "smoke" and case["id"] != "smoke-constant":
            require(row["source_outcome"]["status"] == "returned" and standalone["all_folds_returned"] and
                    standalone["equals_original_words"], "ordinary smoke source/fold failure")
            for fold in standalone["folds"]:
                require(fold["screening"]["status"] == "returned" and fold["diagnostic"]["status"] == "returned" and
                        fold["diagnostic"]["standalone_robustfit"]["status"] == "returned", "ordinary smoke diagnostic failure")


CONTROL = "b-control-ordinary"


def binary64(hexword):
    require(isinstance(hexword, str) and re.fullmatch("[0-9a-f]{16}", hexword) is not None, "binary64 word")
    return struct.unpack(">d", bytes.fromhex(hexword))[0]


def check_folds(standalone, perm, n, k):
    require(standalone["status"] == "reconstructed", "missing reconstruction")
    packed(standalone["prediction"])
    require(type(standalone["all_folds_returned"]) is bool and type(standalone["equals_original_words"]) is bool, "reconstruction flags")
    require(sequence(standalone["omitted_zero_based"]) == perm[k*(n//k):], "omitted indices")
    folds = standalone["folds"]
    require(isinstance(folds, list) and len(folds) == k, "fold count")
    returned = []
    for i, fold in enumerate(folds):
        held = perm[i*(n//k):(i+1)*(n//k)]
        require(fold["fold"] == i+1 and sequence(fold["held_zero_based"]) == held and
                sequence(fold["train_zero_based"]) == sorted(set(perm)-set(held)), "fold indices")
        outcome(fold["outcome"])
        strings(fold, ("console", "warning_id", "warning_message", "screening_console", "screening_warning_id", "screening_warning_message"))
        screening = fold["screening"]
        require(screening["status"] in ("returned", "diagnostic_error"), "screening status")
        if screening["status"] == "returned":
            for field in ("r", "p", "mask"):
                packed(screening[field])
            require(isinstance(screening["train_summary"], list), "screening summaries")
        ok = fold["outcome"]["status"] == "returned"
        returned.append(ok)
        if ok:
            require(set(fold["trace"]) == {"r", "p", "mask", "beta", "prediction"}, "fold trace")
            for value in fold["trace"].values():
                packed(value)
            strings(fold, ("diagnostic_console", "diagnostic_warning_id", "diagnostic_warning_message"))
            diagnostic = fold["diagnostic"]
            require(diagnostic["status"] in ("returned", "diagnostic_error"), "diagnostic status")
            if diagnostic["status"] == "returned":
                require(all(isinstance(diagnostic[field], list) for field in ("train_summary", "held_summary")), "diagnostic summaries")
                fit = diagnostic["standalone_robustfit"]
                require(fit["status"] in ("returned", "diagnostic_error"), "robustfit status")
                if fit["status"] == "returned":
                    packed(fit["beta"])
                    require(isinstance(fit["stats"], dict) and bool(fit["stats"]), "robustfit stats")
        inspect_packed(fold)
    require(standalone["all_folds_returned"] == all(returned), "fold return flag")


def check_v1436_rows(rows, inputs):
    """Structure only, never a judgement of MATLAB's words: the probe is read openly after the run."""
    cases = inputs["cases"]
    require(isinstance(rows, list) and len(rows) == len(cases), "result count")
    control = 0
    for row, case in zip(rows, cases):
        require(row["id"] == case["id"], "case identity/order")
        if row.get("capture_status") == "capture_error":
            require(set(row) == {"id", "capture_status", "error_id", "error_message"} and case["id"] != CONTROL,
                    "capture error")
            continue
        require(row["capture_status"] == "captured", "capture status")
        n, k = case["n"], binary64(case["k_word"])
        outcome(row["source_outcome"])
        strings(row, ("source_console", "source_warning_id", "source_warning_message"))
        packed(row["source_prediction"])
        packed(row["post_source_rng"])
        require(row["post_source_rng"]["shape"] == [1, 4], "RNG draw shape")
        perm = sequence(row["permutation_zero_based"])
        require(len(perm) == n and all(type(i) is int for i in perm) and sorted(perm) == list(range(n)), "permutation")
        planted = case["planted"] or []
        echo = sequence(row["input_echo"]) if row["input_echo"] != [] else []
        require(len(echo) == len(planted) and all(e["where"] == w and re.fullmatch("[0-9a-f]{16}", e["word"])
                                                  for e, w in zip(echo, planted)), "input echo")
        standalone = row["standalone"]
        if 1 <= k <= n and k == math.floor(k) and n // int(k) > 0:
            check_folds(standalone, perm, n, int(k))
        else:
            require(standalone == {"status": "not_reconstructed_invalid_fold_shape"}, "unexpected reconstruction")
        if case["id"] == CONTROL:
            control += 1
            require(row["source_outcome"]["status"] == "returned" and standalone["all_folds_returned"] and
                    standalone["equals_original_words"], "ordinary control source/fold failure")
            for fold in standalone["folds"]:
                require(fold["screening"]["status"] == "returned" and fold["diagnostic"]["status"] == "returned" and
                        fold["diagnostic"]["standalone_robustfit"]["status"] == "returned", "ordinary control diagnostic failure")
    require(control == 1, "one ordinary control")


OMITNAN_FIELDS = ("echo", "sum_omitnan", "nanmean", "mean_omitnan", "sum_plain", "direct_sum_omitnan", "direct_nanmean",
                  "direct_mean_omitnan", "direct_sum_plain")
PLAIN_FIELDS = ("echo", "sum_plain", "mean_plain", "direct_sum_plain", "direct_mean_plain")


def check_primitive_rows(rows, inputs):
    items = inputs["items"]
    require(isinstance(rows, list) and len(rows) == len(items), "primitive count")
    for row, item in zip(rows, items):
        require(row["id"] == item["id"] and row["kind"] == item["kind"], "item identity/order")
        if row["status"] == "capture_error":
            require(set(row) == {"id", "kind", "status", "error_id", "error_message"}, "primitive capture error")
            continue
        require(row["status"] == "returned", "primitive status")
        if item["kind"] == "omitnan":
            require(set(row) == {"id", "kind", "status", *OMITNAN_FIELDS}, "omitnan fields")
            require(row["echo"]["shape"] == [item["length"], 1], "omitnan echo shape")
        elif item["kind"] == "plain":
            require(set(row) == {"id", "kind", "status", *PLAIN_FIELDS}, "plain fields")
            require(row["echo"]["shape"] == [item["length"], 1], "plain echo shape")
        else:
            fields = {"id", "kind", "status", "echo_y", "echo_x", "corr"}
            if item["kind"] == "corr_robustfit":
                fields.add("robustfit")
            require(set(row) == fields, "corr fields")
            require(row["echo_y"]["shape"] == [item["n"], 1] and row["echo_x"]["shape"] == [item["width"], item["n"]],
                    "corr echo shape")
            for call in ("corr", "robustfit"):
                if call in row:
                    require(row[call]["status"] in ("returned", "primitive_error"), f"{call} status")
                    if row[call]["status"] == "returned":
                        strings(row[call], ("console", "warning_id", "warning_message"))
        inspect_packed(row)


def check_results(folder, config, label):
    if config["results"] == ("original_{}.json", "primitives_{}.json"):
        inputs = json.loads((folder.parent / "input" / "cases.json").read_text())
        mode = os.environ.get("CPM_V1436_MODE")
        require(inputs["schema"] == "v1436-matlab-input-v1" and inputs["mode"] == mode, "metadata schema/mode")
        require(len(inputs["cases"]) + len(inputs["items"]) == config["cases"], "input count")
        for rep in (1, 2):
            named(f"{label} run original_{rep}.json", check_v1436_rows,
                  json.loads((folder / f"original_{rep}.json").read_text()), inputs)
            named(f"{label} run primitives_{rep}.json", check_primitive_rows,
                  json.loads((folder / f"primitives_{rep}.json").read_text()), inputs)
        return
    if config["results"] == ("original_{}.json",):
        inputs = json.loads((folder.parent / "input" / "cases.json").read_text())
        require(len(inputs["cases"]) == config["cases"] and inputs["mode"] == os.environ.get("CPM_V1433_MODE"), "input count/mode")
        for rep in (1, 2):
            rows = json.loads((folder / f"original_{rep}.json").read_text())
            check_direct_rows(rows, inputs)
        return
    for rep in (1, 2):
        rows = [line.split("\t") for line in lf_lines(folder / f"status_{rep}.tsv")]
        require(rows[0] == config["status"].split("\t"), f"{label} run: status_{rep}.tsv header")
        body = rows[1:]
        require([r[0] for r in body] == [str(i) for i in range(1, config["cases"] + 1)],
                f"{label} run: status_{rep}.tsv does not have the {config['cases']} cases in order")
        require(all(len(r) == len(rows[0]) and r[1] in ("returned", "error") for r in body),
                f"{label} run: status_{rep}.tsv rows")
        returned = [r[0] for r in body if r[1] == "returned"]
        if "fields_{}.csv" in config["results"]:
            lines = lf_lines(folder / f"fields_{rep}.csv")
            fields = [line.split(",") for line in lines[1:]]
            require(lines[0] == FIELDS and [f[0] for f in fields] == returned
                    and all(len(f) == 6 and all(re.fullmatch("[0-9]+", f[i]) for i in (2, 3, 5)) for f in fields),
                    f"{label} run: fields_{rep}.csv does not match the returned cases")
            size = sum(int(f[2]) * int(f[3]) * int(f[5]) for f in fields)
        else:
            size = 8 * len(returned)
        require((folder / f"words_{rep}.bin").stat().st_size == size, f"{label} run: words_{rep}.bin size")


def check_same_results(suite, config):
    clean, probed = suite / "out_clean", suite / "out"
    for label, folder in (("clean", clean), ("probed", probed)):
        for name in config["results"]:
            first, second = name.format(1), name.format(2)
            require((folder / first).read_bytes() == (folder / second).read_bytes(),
                    f"{first} and {second} of the {label} run differ")
    for name in result_names(config):
        require((clean / name).read_bytes() == (probed / name).read_bytes(),
                f"WORD_EFFECT_OBSERVED: {name} differs between the clean and the probed run")


def finish(suite):
    out, clean, pair = suite / "out", suite / "out_clean", suite / "out_pair"
    (out / "side_effects.txt").unlink(missing_ok=True)
    (pair / "clean_receipt.json").unlink(missing_ok=True)
    _, config = this_suite(suite)
    records = check_records(pair)
    results = result_names(config)
    named("clean run", require_files, clean, [*RUN_FILES, *results])
    named("probed run", require_files, out, [*RUN_FILES, *results, *PROBED_FILES], ("wrapper-static.txt",))
    require(seal_lines(clean) == (pair / "seal.tsv").read_text(), "the files are not the sealed clean run's files")
    require(suite_hashes(suite) == records[0]["suite_sha256"], "the suite's files changed during the runs")
    require({p.name: sha256(p) for p in sorted((suite / "input").iterdir())} == records[0]["input_sha256"],
            "input bytes changed during the runs")
    receipts = [named(f"{role} run", read_receipt, folder / "run_receipt.tsv", role)
                for role, folder in (("clean", clean), ("probed", out))]
    require(receipts[0]["argv"] == receipts[1]["argv"], "argv counts differ between the two runs")
    check_order(records, receipts)
    lists = receipts[0]["lists"]
    traces = sorted({n for n in lists["loaded_m"] + lists["loaded_mex"] if n in PROBES}
                    | {n for n in lists["mapped_mex"] if n.split(".")[0] in PROBES})
    require(not traces, f"probe trace in the clean run: {traces}")
    for role, receipt, seen in (("clean", receipts[0], "0"), ("probed", receipts[1], "1")):
        require((receipt["probe_dirs"], receipt["probe_on_path"]) == (seen, seen), f"the {role} run's probe folder")
    check_job_records(suite, records[0])
    check_provenance(suite, config, records[0])
    for label, folder in (("clean", clean), ("probed", out)):
        check_results(folder, config, label)
    check_same_results(suite, config)
    ve.side_effects(out)
    write_json(pair / "clean_receipt.json", {
        "effective_mkl_settings": "NOT_PROVEN_BY_THE_CLEAN_RUN",
        "release": RELEASE, "cases": config["cases"], "repetitions": 2, "repetitions_equal": True,
        "cpu_model": model_of(records[0]["cpu"]), "argv_counts": receipts[0]["argv"],
        "initial_environment": {"MKL_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "MKL_CBWR": ve.JOB_LABEL},
        "process": receipts[0]["process"], "probe_dirs": 0, "probe_on_path": 0, "loaded": lists,
        "suite_sha256": records[0]["suite_sha256"], "input_sha256": records[0]["input_sha256"],
        "matlab_sha256": records[0]["matlab_sha256"], "results_sha256": {name: sha256(clean / name) for name in results}})
    # The last act: only a job whose every check above passed, in a step that runs only if every earlier step did.
    (out / "side_effects.txt").write_text("NO_OBSERVED_WORD_EFFECT\n")


COMMANDS = {"begin-clean": (begin_clean, 4), "begin-probed": (begin_probed, 5), "reopen": (reopen, 2), "finish": (finish, 1)}


def main(argv):
    command, count = COMMANDS.get(argv[1] if len(argv) > 1 else "", (None, 0))
    require(command is not None and len(argv) == 2 + count, "usage: pair_gate.py " + "|".join(COMMANDS) + " ...")
    args = list(argv[2:])
    for index in {"begin-clean": (0, 1), "begin-probed": (0, 1, 4), "reopen": (0, 1), "finish": (0,)}[argv[1]]:
        args[index] = pathlib.Path(args[index])
    command(*args)
    print({"finish": "PAIR_MATCH NO_OBSERVED_WORD_EFFECT"}.get(argv[1], f"{argv[1]} done"))


if __name__ == "__main__":
    try:
        main(sys.argv)
    except (GateError, OSError, ValueError, IndexError, KeyError, TypeError, AttributeError,
            subprocess.SubprocessError) as exc:
        print(f"PAIR_REFUSED: {exc}", file=sys.stderr)
        sys.exit(1)
