"""Shared source-only structural rules for the Yale36 original-only evidence.

One set of pure checks, used by the workflow's verify step and by the private
verifier, so the two cannot drift. The workflow compiles exactly these bytes
(checked against a pinned SHA-256), and the private verifier runs a pinned
byte-identical copy of them as well as its own private comparisons. There is
no MATLAB, MKL, file system or network access here: every function takes the
evidence bytes or parsed values and raises ValueError on the first refusal.

Covered here (D3 holds on #8, 29 Nov):
  strict_json    one jsonencode line plus LF; no CR; unique keys; NaN, Infinity
                 and every number that parses to a non-finite float (1e999) are
                 refused anywhere in the document.
  lf_lines       generated line evidence: non-empty, LF-terminated, tab or
                 printable characters only.
  check_provenance  exactly the keys the pinned driver writes (no extensions),
                 each with its exact JSON type and, where fixed, exact value.
  check_cpu      the machine record: one approved CPU model line, one AMD vendor
                 line, one x86_64 architecture line, and each launch, argv and
                 run-identity line exactly once and bound to the provenance.
  check_case     one case record: exact keys and types, word grammar, shapes,
                 word count, RNG states, fold order and warnings.
  Consistency    across cases: one seed state for every case and, per subject
                 count, one replayed fold order and final state.
"""
import json
import math
import re

CLASSIFICATION = "YALE36_ORIGINAL_ONLY_MATHWORKS_R2026B_BINARY64"
RUNTIME = "26.2.0.3433840 (R2026b) Update 1"
MKL_VERSION = "Intel(R) oneAPI Math Kernel Library Version 2025.3-Product Build 20251007"
YALE_CPM = "b903f83b476b745417b1f062f6777f5ffe118f1a"
YALE_OHBM = "708999b8bb27ae69722775c323da9f14ef6732c7"
GATE_RECORD = "shared_validator_precall_postcall_v2"
SCENARIOS = ("baseline", "clean", "severe_outlier", "rescaled", "reversed", "47_subjects")
PROFILES = ("main", "ohbm", "partial-pearson", "partial-spearman", "ridge-compat", "pca")
CASE_COUNT = len(SCENARIOS) * len(PROFILES)
TOTAL_WORDS = 2643
CBWR = {"COMPATIBLE": ("COMPATIBLE", 3), "DEFAULT": ("", 1)}
JOB_OS = ("ubuntu-22.04", "ubuntu-24.04")
# Owner-approved pool (AMD EPYC 7763 / 9V45): the exact lscpu model names those
# runners report, one record each. Any other or additional model line refuses.
APPROVED_CPU_MODELS = ("AMD EPYC 7763 64-Core Processor", "AMD EPYC 9V45 96-Core Processor")
CPU_VENDOR = "AuthenticAMD"
CPU_ARCHITECTURE = "x86_64"
# Exactly the provenance fields run_yale36_original_only.m writes; there are no
# documented extensions, so any other key refuses.
PROVENANCE_KEYS = frozenset({
    "classification", "release", "runtime_version", "toolbox_version", "blas", "lapack",
    "max_computation_threads", "argv_single_comp_thread_count", "argv_batch_count",
    "argv_r_count", "argv_argc", "argv_batch_command", "initial_mkl_num_threads",
    "initial_omp_num_threads", "initial_mkl_cbwr", "mkl_cbwr", "run_id", "public_commit",
    "public_ref", "run_attempt", "mkl_num_threads", "effective_mkl_gate",
    "expected_mkl_cbwr_branch", "omp_num_threads", "rng_algorithm", "fold_policy",
    "warning_policy", "source_yale_cpm", "source_yale_ohbm", "seed_per_profile",
    "scenarios", "profiles", "expected_case_count", "completed_case_count"})
CASE_KEYS = frozenset({"scenario", "profile", "subjects", "shapes", "fields", "word_count", "rng", "warnings"})
RNG_KEYS = frozenset({"initial", "expected_after", "actual_after", "fold_visit_order", "fold_source"})
STATE_KEYS = frozenset({"Type", "Seed", "State"})
WARNING_KEYS = frozenset({"last_id", "last_text", "present", "transcript"})
SEED = 665
EXPLICIT_PROFILES = ("ridge-compat", "pca")
WORD = re.compile(r"[0-9a-f]{16}")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def same(value, expected):
    """Type-exact JSON equality: true is not 1, 1.0 is not 1, "1" is not 1."""
    if type(value) is not type(expected):
        return False
    if type(value) is list:
        return len(value) == len(expected) and all(same(a, b) for a, b in zip(value, expected))
    if type(value) is dict:
        return value.keys() == expected.keys() and all(same(value[k], expected[k]) for k in value)
    return value == expected


def is_int(value):
    return type(value) is int


def lf_grammar(text):
    return text.endswith("\n") and all(c in "\n\t" or c.isprintable() for c in text)


def lf_lines(payload, name):
    """Generated line evidence: UTF-8, non-empty, LF-terminated, tab or printable only."""
    text = payload.decode("utf-8")
    require(lf_grammar(text), f"Malformed generated evidence lines: {name}")
    return text[:-1].split("\n")


def strict_json(payload, name):
    """MATLAB write_json: one jsonencode line plus LF, unique keys, finite numbers only."""
    text = payload.decode("utf-8")
    require(text.endswith("\n") and "\n" not in text[:-1] and "\r" not in text,
            f"Malformed generated JSON evidence: {name}")

    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, f"Duplicate JSON key: {name}/{key}")
            result[key] = value
        return result

    def constant(value):
        raise ValueError(f"Non-finite JSON number: {name}/{value}")

    def finite(token):
        value = float(token)
        require(math.isfinite(value), f"Non-finite JSON number: {name}/{token}")
        return value

    return json.loads(text, object_pairs_hook=unique, parse_constant=constant, parse_float=finite)


def check_provenance(prov, cbwr):
    """Exact provenance keys, types and fixed values for the effective-MKL schema."""
    require(cbwr in CBWR, f"Unknown job profile: {cbwr}")
    require(type(prov) is dict and set(prov) == PROVENANCE_KEYS,
            "Provenance keys differ from the driver's fields: "
            f"extra {sorted(set(prov) - PROVENANCE_KEYS)} missing {sorted(PROVENANCE_KEYS - set(prov))}"
            if type(prov) is dict else "Provenance is not an object")
    cbwr_text, branch = CBWR[cbwr]
    fixed = {
        "classification": CLASSIFICATION, "release": "2026b", "runtime_version": RUNTIME,
        "max_computation_threads": 1, "omp_num_threads": "1",
        "initial_mkl_num_threads": "1", "initial_omp_num_threads": "1",
        "initial_mkl_cbwr": cbwr_text, "mkl_cbwr": cbwr_text,
        "effective_mkl_gate": GATE_RECORD, "expected_mkl_cbwr_branch": branch,
        "argv_single_comp_thread_count": 1, "argv_batch_count": 1, "argv_r_count": 0,
        "argv_batch_command": "MATCH",
        "source_yale_cpm": YALE_CPM, "source_yale_ohbm": YALE_OHBM, "seed_per_profile": SEED,
        "rng_algorithm": "twister", "fold_policy": "loo_sorted_training_subject_order_output",
        "warning_policy": "all_on_verbose_no_backtrace_toc_filtered",
        "scenarios": list(SCENARIOS), "profiles": list(PROFILES),
        "expected_case_count": CASE_COUNT, "completed_case_count": CASE_COUNT,
    }
    for key, value in fixed.items():
        require(same(prov[key], value), f"Invalid provenance field: {key}")
    grammar = {
        "toolbox_version": r"26\.2(?:\.[0-9]+)*",
        "run_id": r"[1-9][0-9]*", "run_attempt": r"[1-9][0-9]*",
        "public_commit": r"[0-9a-f]{40}", "public_ref": r"refs/heads/[!-~]+",
    }
    for key, pattern in grammar.items():
        require(type(prov[key]) is str and re.fullmatch(pattern, prov[key]) is not None,
                f"Invalid provenance field: {key}")
    # Owner-approved gate (29 Nov): current getenv MKL_NUM_THREADS is recorded only, any
    # printable string, bound to the machine record by check_cpu.
    require(type(prov["mkl_num_threads"]) is str and lf_grammar(prov["mkl_num_threads"] + "\n"),
            "Invalid provenance field: mkl_num_threads")
    require(is_int(prov["argv_argc"]) and prov["argv_argc"] >= 4, "Invalid provenance field: argv_argc")
    require(type(prov["blas"]) is str and prov["blas"].startswith(MKL_VERSION),
            "Invalid provenance field: blas")
    require(type(prov["lapack"]) is str and prov["lapack"].startswith(MKL_VERSION)
            and "LAPACK 3.12.1" in prov["lapack"], "Invalid provenance field: lapack")
    return prov


def single(lines, prefix, expected, message):
    found = [line for line in lines if line.startswith(prefix)]
    require(found == [prefix + expected], f"{message}: {prefix}")


def check_cpu(lines, prov, cbwr, job_os):
    """The machine record: approved CPU, launch environment, argv and run identity."""
    require(cbwr in CBWR and job_os in JOB_OS, "Unknown job matrix entry")
    model = [line for line in lines if "Model name" in line]
    require(len(model) == 1, f"CPU record needs exactly one model line, found {len(model)}")
    match = re.fullmatch(r"Model name: +(.+)", model[0])
    require(match is not None and match[1] in APPROVED_CPU_MODELS, f"Unapproved CPU model record: {model[0]}")
    for label, value in (("Vendor ID", CPU_VENDOR), ("Architecture", CPU_ARCHITECTURE)):
        found = [line for line in lines if label + ":" in line]
        require(len(found) == 1 and re.fullmatch(label + r": +" + re.escape(value), found[0]) is not None,
                f"CPU record needs exactly one {label} {value} line")
    cbwr_text = CBWR[cbwr][0]
    for boundary in ("Workflow pre-action", "MATLAB initial", "MATLAB current"):
        for key, value in (("MKL_NUM_THREADS", "1"), ("OMP_NUM_THREADS", "1"), ("MKL_CBWR", cbwr_text)):
            if (boundary, key) == ("MATLAB current", "MKL_NUM_THREADS"):
                value = prov["mkl_num_threads"]  # record-only, bound to provenance
            single(lines, f"{boundary} {key}=", value, "Missing or inconsistent launch evidence")
    single(lines, "MATLAB entry maxNumCompThreads=", "1", "Invalid MATLAB entry thread count")
    for flag, key in (("-singleCompThread", "argv_single_comp_thread_count"),
                      ("-batch", "argv_batch_count"), ("-r", "argv_r_count")):
        single(lines, f"MATLAB entry argv {flag} count=", str(prov[key]), "Missing or inconsistent MATLAB argv evidence")
    single(lines, "MATLAB entry argv -batch command=", "MATCH", "Missing or inconsistent MATLAB argv evidence")
    for prefix, value in (("GitHub run=", prov["run_id"]), ("Public source commit=", prov["public_commit"]),
                          ("Public ref=", prov["public_ref"]), ("Run attempt=", prov["run_attempt"]),
                          ("Job OS=", job_os), ("Job CBWR=", cbwr),
                          ("Original Yale CPM=", YALE_CPM), ("Original Yale OHBM=", YALE_OHBM)):
        single(lines, prefix, value, "Missing or inconsistent machine provenance")


def required_fields(profile, n):
    shapes = {"predictions": [1, n], "pearson_r": [1, 1]}
    if profile in EXPLICIT_PROFILES:
        shapes.update(alpha=[1, 1], **{"lambda": [1, 1]})
    if profile == "pca":
        shapes.update(observed_fold_components=[1, n], pca_loadings=[n, 2])
    return shapes


def check_state(state):
    require(type(state) is dict and set(state) == STATE_KEYS and same(state["Type"], "twister")
            and same(state["Seed"], SEED) and type(state["State"]) is list and len(state["State"]) == 625
            and all(is_int(x) and 0 <= x < 2 ** 32 for x in state["State"]), "Invalid twister state")


def check_case(record, scenario, profile, consistency):
    """One case record. consistency is a dict shared by all 36 calls of one artifact."""
    n = 47 if scenario == "47_subjects" else 48
    require(type(record) is dict and set(record) == CASE_KEYS, f"Invalid case record keys: {scenario}/{profile}")
    require(same(record["scenario"], scenario) and same(record["profile"], profile)
            and same(record["subjects"], n), f"Invalid case identity: {scenario}/{profile}")
    shapes = required_fields(profile, n)
    require(same(record["shapes"], shapes), f"Invalid case shapes: {scenario}/{profile}")
    fields = record["fields"]
    require(type(fields) is dict and set(fields) == set(shapes), f"Invalid case fields: {scenario}/{profile}")
    count = 0
    for name, shape in shapes.items():
        words = fields[name]
        words = [words] if type(words) is str and shape == [1, 1] else words
        require(type(words) is list and len(words) == shape[0] * shape[1]
                and all(type(w) is str and WORD.fullmatch(w) is not None for w in words),
                f"Invalid binary64 words: {scenario}/{profile}/{name}")
        count += len(words)
    require(same(record["word_count"], count), f"Incorrect case word count: {scenario}/{profile}")
    rng = record["rng"]
    require(type(rng) is dict and set(rng) == RNG_KEYS, "Invalid RNG evidence fields")
    for key in ("initial", "expected_after", "actual_after"):
        check_state(rng[key])
    require(same(rng["actual_after"], rng["expected_after"]), "Unexpected RNG consumption")
    seed = consistency.setdefault("seed_state", rng["initial"])
    require(same(rng["initial"], seed), "Inconsistent seed state across cases")
    visit = rng["fold_visit_order"]
    require(type(visit) is list and all(is_int(v) for v in visit)
            and sorted(visit) == list(range(1, n + 1)), "Invalid LOO fold order")
    if profile in EXPLICIT_PROFILES:
        require(same(rng["fold_source"], "explicit_indices") and visit == list(range(1, n + 1))
                and same(rng["initial"], rng["actual_after"]), "Invalid explicit fold or RNG state")
    else:
        require(same(rng["fold_source"], "replay_pinned_randperm")
                and not same(rng["initial"], rng["actual_after"]), "Invalid random fold provenance")
        pair = consistency.setdefault(("random", n), (visit, rng["actual_after"]))
        require(same(visit, pair[0]) and same(rng["actual_after"], pair[1]),
                "Inconsistent replayed fold order or state across cases")
    warnings = record["warnings"]
    require(type(warnings) is dict and set(warnings) == WARNING_KEYS
            and all(type(warnings[k]) is str for k in ("last_id", "last_text", "transcript"))
            and type(warnings["present"]) is bool, "Invalid warning evidence")
    require("Elapsed time is " not in warnings["transcript"], "Nondeterministic timing in evidence")
    require(warnings["present"] == bool(warnings["last_text"] or "Warning:" in warnings["transcript"])
            and (not warnings["last_id"] or bool(warnings["last_text"])), "Inconsistent warning presence")
    return count


def check_cases(read):
    """All 36 cases: read(name) returns the bytes of one evidence file."""
    consistency, words = {}, 0
    for scenario in SCENARIOS:
        for profile in PROFILES:
            name = f"original-{scenario}-{profile}.json"
            payload = read(name)
            require(payload == read(f"repeat-{scenario}-{profile}.json"), f"Nonidentical repeat: {name}")
            words += check_case(strict_json(payload, name), scenario, profile, consistency)
    require(words == TOTAL_WORDS, f"Unexpected total words {words}")
    return words
