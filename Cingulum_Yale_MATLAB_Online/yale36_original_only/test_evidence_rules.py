#!/usr/bin/env python3
"""Synthetic tests for evidence_rules.py (no MATLAB). No mock here is MATLAB evidence.

Run: python3 -I -B test_evidence_rules.py
The shared rules must accept one complete synthetic artifact in both job profiles and
refuse each of D3's reproductions on a0d37e9b (non-finite or unlisted provenance keys,
a second CPU model line, a runtime string that only contains "Update 1", and float or
integer stand-ins in fold order, RNG state and the warning flag), plus their neighbours.
The provenance key list must be exactly the fields the pinned driver writes, and the
workflow must compile exactly these bytes.
"""
import copy
import hashlib
import json
import pathlib
import re
import types

HERE = pathlib.Path(__file__).resolve().parent
SOURCE = (HERE / "evidence_rules.py").read_bytes()
rules = types.ModuleType("evidence_rules")
exec(compile(SOURCE, str(HERE / "evidence_rules.py"), "exec"), rules.__dict__)
MKL = "Intel(R) oneAPI Math Kernel Library Version 2025.3-Product Build 20251007"


def encoded(value):
    return (json.dumps(value) + "\n").encode()


def provenance(cbwr="COMPATIBLE"):
    text, branch = rules.CBWR[cbwr]
    return {"classification": rules.CLASSIFICATION, "release": "2026b", "runtime_version": rules.RUNTIME,
            "toolbox_version": "26.2", "blas": MKL, "lapack": MKL + " LAPACK 3.12.1",
            "max_computation_threads": 1, "argv_single_comp_thread_count": 1, "argv_batch_count": 1,
            "argv_r_count": 0, "argv_argc": 9, "argv_batch_command": "MATCH",
            "initial_mkl_num_threads": "1", "initial_omp_num_threads": "1", "initial_mkl_cbwr": text,
            "mkl_cbwr": text, "run_id": "123", "public_commit": "a" * 40, "public_ref": "refs/heads/main",
            "run_attempt": "1", "mkl_num_threads": "", "effective_mkl_gate": rules.GATE_RECORD,
            "expected_mkl_cbwr_branch": branch, "omp_num_threads": "1", "rng_algorithm": "twister",
            "fold_policy": "loo_sorted_training_subject_order_output",
            "warning_policy": "all_on_verbose_no_backtrace_toc_filtered",
            "source_yale_cpm": rules.YALE_CPM, "source_yale_ohbm": rules.YALE_OHBM, "seed_per_profile": 665,
            "scenarios": list(rules.SCENARIOS), "profiles": list(rules.PROFILES),
            "expected_case_count": 36, "completed_case_count": 36}


def cpu(cbwr="COMPATIBLE", model="AMD EPYC 7763 64-Core Processor"):
    text = rules.CBWR[cbwr][0]
    lines = ["Linux runner 6.8.0 x86_64 GNU/Linux", "Architecture:                            x86_64",
             "Vendor ID:                               AuthenticAMD",
             f"Model name:                              {model}",
             "GitHub run=123", "Public source commit=" + "a" * 40, "Public ref=refs/heads/main", "Run attempt=1",
             "Job OS=ubuntu-22.04", f"Job CBWR={cbwr}",
             f"Original Yale CPM={rules.YALE_CPM}", f"Original Yale OHBM={rules.YALE_OHBM}",
             *(f"{b} {k}={'' if (b, k) == ('MATLAB current', 'MKL_NUM_THREADS') else v}"
               for b in ("Workflow pre-action", "MATLAB initial", "MATLAB current")
               for k, v in (("MKL_NUM_THREADS", "1"), ("OMP_NUM_THREADS", "1"), ("MKL_CBWR", text))),
             "MATLAB entry maxNumCompThreads=1", "MATLAB entry argv -singleCompThread count=1",
             "MATLAB entry argv -batch count=1", "MATLAB entry argv -r count=0",
             "MATLAB entry argv -batch command=MATCH"]
    return ("\n".join(lines) + "\n").encode()


def cases():
    seed = {"Type": "twister", "Seed": 665, "State": [5] * 625}
    files = {}
    for scenario in rules.SCENARIOS:
        n = 47 if scenario == "47_subjects" else 48
        replayed = {"Type": "twister", "Seed": 665, "State": [n] * 625}
        for profile in rules.PROFILES:
            explicit = profile in rules.EXPLICIT_PROFILES
            shapes = rules.required_fields(profile, n)
            fields = {k: ("0123456789abcdef" if s == [1, 1] else ["3ff0000000000000"] * (s[0] * s[1]))
                      for k, s in shapes.items()}
            after = seed if explicit else replayed
            record = {"scenario": scenario, "profile": profile, "subjects": n, "shapes": shapes, "fields": fields,
                      "word_count": sum(s[0] * s[1] for s in shapes.values()),
                      "rng": {"initial": seed, "expected_after": after, "actual_after": after,
                              "fold_visit_order": list(range(1, n + 1)) if explicit else list(range(n, 0, -1)),
                              "fold_source": "explicit_indices" if explicit else "replay_pinned_randperm"},
                      "warnings": {"last_id": "", "last_text": "", "present": False, "transcript": ""}}
            for kind in ("original", "repeat"):
                files[f"{kind}-{scenario}-{profile}.json"] = encoded(record)
    return files


def accepts(prov_bytes, cpu_bytes, files, cbwr="COMPATIBLE", job_os="ubuntu-22.04"):
    try:
        prov = rules.check_provenance(rules.strict_json(prov_bytes, "provenance.json"), cbwr)
        rules.check_cpu(rules.lf_lines(cpu_bytes, "original_cpu.txt"), prov, cbwr, job_os)
        assert rules.check_cases(lambda name: files[name]) == 2643
    except ValueError as exc:
        return str(exc)
    return True


BASE_CASES = cases()
refused = 0


def refuse(reason, prov=None, cpu_bytes=None, files=None, cbwr="COMPATIBLE", job_os="ubuntu-22.04"):
    global refused
    result = accepts(prov if prov is not None else encoded(provenance(cbwr)),
                     cpu_bytes if cpu_bytes is not None else cpu(cbwr), {**BASE_CASES, **(files or {})}, cbwr, job_os)
    assert result is not True and reason in result, (reason, result)
    refused += 1


def case_change(change, name="original-baseline-main.json"):
    record = json.loads(BASE_CASES[name])
    change(record)
    return {name: encoded(record), name.replace("original-", "repeat-"): encoded(record)}


for cbwr in ("COMPATIBLE", "DEFAULT"):
    for model in rules.APPROVED_CPU_MODELS:
        assert accepts(encoded(provenance(cbwr)), cpu(cbwr, model), BASE_CASES, cbwr) is True
assert accepts(encoded(provenance()), cpu().replace(b"Job OS=ubuntu-22.04", b"Job OS=ubuntu-24.04"), BASE_CASES,
               "COMPATIBLE", "ubuntu-24.04") is True
for value in ("999", "1", "<empty>"):
    assert accepts(encoded({**provenance(), "mkl_num_threads": value}),
                   cpu().replace(b"MATLAB current MKL_NUM_THREADS=\n", f"MATLAB current MKL_NUM_THREADS={value}\n".encode()),
                   BASE_CASES) is True

text = encoded(provenance()).decode()
# D3's reproductions on a0d37e9b.
refuse("Non-finite JSON number", prov=(text[:-2] + ', "unvalidated_numeric":1e999}\n').encode())
refuse("CPU record needs exactly one model line", cpu_bytes=cpu() + b"Model name: Intel Xeon 6975P-C\n")
refuse("Invalid provenance field: runtime_version", prov=encoded({**provenance(), "runtime_version": "bogus Update 1"}))
refuse("Invalid LOO fold order", files=case_change(lambda r: r["rng"]["fold_visit_order"].__setitem__(0, 48.0)))
refuse("Invalid twister state", files=case_change(lambda r: r["rng"]["actual_after"]["State"].__setitem__(0, 48.0)))
refuse("Invalid warning evidence", files=case_change(lambda r: r["warnings"].__setitem__("present", 0)))
# Non-finite and strict JSON neighbours, anywhere in the document.
for token in ("1e999", "-1e999", "1E400", "NaN", "Infinity", "-Infinity"):
    refuse("Non-finite JSON number", prov=text.replace('"seed_per_profile": 665', f'"seed_per_profile": {token}').encode())
    refuse("Non-finite JSON number", files={name: BASE_CASES[name].replace(b'"present": false', f'"present": {token}'.encode())
                                           for name in ("original-clean-pca.json", "repeat-clean-pca.json")})
refuse("Duplicate JSON key", prov=text.replace('"release": "2026b"', '"release": "2026b", "release": "2026b"').encode())
refuse("Malformed generated JSON evidence", prov=text[:-1].encode())
refuse("Malformed generated JSON evidence", prov=text.replace(", ", ",\n", 1).encode())
refuse("Malformed generated JSON evidence", prov=text.replace("\n", "\r\n").encode())
# Exact provenance keys and types.
refuse("Provenance keys differ", prov=(text[:-2] + ', "unvalidated_numeric":1}\n').encode())
for key in sorted(rules.PROVENANCE_KEYS):
    refuse(key if key in ("mkl_num_threads",) else "Provenance keys differ",
           prov=encoded({k: v for k, v in provenance().items() if k != key}))
for key, bad in (("runtime_version", rules.RUNTIME + " "), ("runtime_version", "26.2.0.3433840 (R2026b) Update 2"),
                 ("release", "2026a"), ("max_computation_threads", True), ("max_computation_threads", 1.0),
                 ("argv_argc", 3), ("argv_argc", 9.0), ("argv_r_count", False), ("expected_mkl_cbwr_branch", 3.0),
                 ("expected_mkl_cbwr_branch", 1), ("seed_per_profile", 665.0), ("completed_case_count", 35),
                 ("scenarios", list(rules.SCENARIOS)[::-1]), ("toolbox_version", "26.1"), ("run_id", "0123"),
                 ("run_id", 123), ("public_commit", "A" * 40), ("public_ref", "refs/heads/ma in"),
                 ("blas", "OpenBLAS"), ("lapack", MKL), ("mkl_num_threads", None), ("mkl_num_threads", "1 "),
                 ("mkl_cbwr", ""), ("initial_mkl_cbwr", "AUTO"), ("effective_mkl_gate", "loaded_provider_before_after_v1")):
    refuse(f"Invalid provenance field: {key}", prov=encoded({**provenance(), key: bad}))
# One approved CPU identity record.
base_cpu = cpu()
for bad, reason in ((base_cpu + b"Model name:   AMD EPYC 7763 64-Core Processor\n", "exactly one model line"),
                    (base_cpu + b"  BIOS Model name:  AMD EPYC 7763 64-Core Processor\n", "exactly one model line"),
                    (base_cpu.replace(b"Model name:                              AMD EPYC 7763 64-Core Processor\n", b""), "exactly one model line"),
                    (cpu(model="AMD EPYC 9V74 80-Core Processor"), "Unapproved CPU model"),
                    (cpu(model="AMD EPYC 7763 64-Core Processor (Intel Xeon)"), "Unapproved CPU model"),
                    (cpu(model="Intel(R) Xeon(R) 6975P-C"), "Unapproved CPU model"),
                    (base_cpu.replace(b"Model name:   ", b"Model name:\t", 1), "Unapproved CPU model"),
                    (base_cpu.replace(b"AuthenticAMD", b"GenuineIntel"), "Vendor ID"),
                    (base_cpu + b"Vendor ID: AuthenticAMD\n", "Vendor ID"),
                    (base_cpu.replace(b"x86_64\nVendor", b"aarch64\nVendor"), "Architecture"),
                    (base_cpu + b"Architecture: x86_64\n", "Architecture"),
                    (base_cpu + b"MATLAB current MKL_NUM_THREADS=\n", "MATLAB current MKL_NUM_THREADS="),
                    (base_cpu.replace(b"MATLAB current MKL_NUM_THREADS=\n", b"MATLAB current MKL_NUM_THREADS=999\n"), "MATLAB current MKL_NUM_THREADS="),
                    (base_cpu.replace(b"Workflow pre-action OMP_NUM_THREADS=1", b"Workflow pre-action OMP_NUM_THREADS=2"), "Workflow pre-action OMP_NUM_THREADS="),
                    (base_cpu.replace(b"argv -r count=0", b"argv -r count=1"), "argv -r count="),
                    (base_cpu.replace(b"GitHub run=123", b"GitHub run=124"), "GitHub run="),
                    (base_cpu + b"GitHub run=123\n", "GitHub run="),
                    (base_cpu.replace(b"Job OS=ubuntu-22.04", b"Job OS=ubuntu-24.04"), "Job OS="),
                    (base_cpu.replace(b"Job CBWR=COMPATIBLE", b"Job CBWR=DEFAULT"), "Job CBWR="),
                    (base_cpu[:-1], "Malformed generated evidence lines"),
                    (base_cpu.replace(b"\n", b"\r\n"), "Malformed generated evidence lines"),
                    (base_cpu.replace(b"GitHub run=123", b"GitHub run=123\xc2\x85"), "Malformed generated evidence lines")):
    refuse(reason, cpu_bytes=bad)
refuse("Unknown job matrix entry", job_os="ubuntu-20.04")
refuse("Unknown job profile", prov=encoded(provenance()), cpu_bytes=cpu(), cbwr="AUTO")
# Case records: exact keys and types, words, shapes, RNG, folds, warnings.
for change, reason in (
        (lambda r: r.update(extra=1), "Invalid case record keys"),
        (lambda r: r.update(subjects=48.0), "Invalid case identity"),
        (lambda r: r.update(word_count=50.0), "Incorrect case word count"),
        (lambda r: r.update(word_count=48), "Incorrect case word count"),
        (lambda r: r["shapes"].update(predictions=[1, 48.0]), "Invalid case shapes"),
        (lambda r: r["fields"].update(pearson_r="0123456789ABCDEF"), "Invalid binary64 words"),
        (lambda r: r["fields"].update(pearson_r=["0123456789abcdef"] * 2), "Invalid binary64 words"),
        (lambda r: r["fields"]["predictions"].pop(), "Invalid binary64 words"),
        (lambda r: r["fields"].update(alpha="0123456789abcdef"), "Invalid case fields"),
        (lambda r: r["rng"].update(extra=1), "Invalid RNG evidence fields"),
        (lambda r: r["rng"]["initial"].update(Seed=665.0), "Invalid twister state"),
        (lambda r: r["rng"]["initial"].update(Seed=True), "Invalid twister state"),
        (lambda r: r["rng"]["expected_after"]["State"].__setitem__(3, 2 ** 32), "Invalid twister state"),
        (lambda r: r["rng"]["expected_after"]["State"].__setitem__(3, -1), "Invalid twister state"),
        (lambda r: r["rng"]["actual_after"]["State"].pop(), "Invalid twister state"),
        (lambda r: r["rng"]["actual_after"].update(Type="dsfmt"), "Invalid twister state"),
        (lambda r: r["rng"]["actual_after"]["State"].__setitem__(0, True), "Invalid twister state"),
        (lambda r: r["rng"]["actual_after"]["State"].__setitem__(0, 7), "Unexpected RNG consumption"),
        (lambda r: r["rng"]["fold_visit_order"].__setitem__(0, True), "Invalid LOO fold order"),
        (lambda r: r["rng"]["fold_visit_order"].pop(), "Invalid LOO fold order"),
        (lambda r: r["rng"].update(fold_source="explicit_indices"), "Invalid random fold provenance"),
        (lambda r: r["warnings"].update(present=None), "Invalid warning evidence"),
        (lambda r: r["warnings"].update(present=1), "Invalid warning evidence"),
        (lambda r: r["warnings"].update(present=True), "Inconsistent warning presence"),
        (lambda r: r["warnings"].update(last_id="stats:x"), "Inconsistent warning presence"),
        (lambda r: r["warnings"].update(last_text=0), "Invalid warning evidence"),
        (lambda r: r["warnings"].update(transcript="Elapsed time is 1 seconds."), "Nondeterministic timing"),
        (lambda r: r["warnings"].update(extra=""), "Invalid warning evidence")):
    refuse(reason, files=case_change(change))
refuse("Invalid explicit fold or RNG state",
       files=case_change(lambda r: r["rng"]["fold_visit_order"].reverse(), "original-baseline-pca.json"))
# Cross-case consistency (one seed state; one replayed order and state per subject count).
refuse("Inconsistent seed state",
       files=case_change(lambda r: [r["rng"][k]["State"].__setitem__(0, 6) for k in ("initial",)], "original-clean-pca.json"))
refuse("Inconsistent replayed fold order", files=case_change(
    lambda r: r["rng"].update(fold_visit_order=list(range(1, 49))), "original-reversed-ohbm.json"))
refuse("Inconsistent replayed fold order", files=case_change(
    lambda r: [r["rng"][k]["State"].__setitem__(9, 1) for k in ("expected_after", "actual_after")], "original-clean-main.json"))
refuse("Nonidentical repeat", files={"repeat-clean-main.json": BASE_CASES["repeat-clean-main.json"].replace(b"}\n", b" }\n")})
# Static: PROVENANCE_KEYS are exactly the driver's provenance fields, and the workflow pins these bytes.
driver = (HERE / "run_yale36_original_only.m").read_text()
assert set(re.findall(r"^provenance\.([A-Za-z_]+) = ", driver, re.M)) == rules.PROVENANCE_KEYS
workflow = (HERE.parents[1] / ".github/workflows/matlab-r2026b-yale36-original-only.yml").read_text()
digest = hashlib.sha256(SOURCE).hexdigest()
assert workflow.count(digest) == 2 and f"rules = pinned('evidence_rules.py', '{digest}')" in workflow
print(f"PASS: evidence_rules.py accepts the synthetic artifact (both profiles) and refuses {refused} malformed variants")
