"""Each mutant must fail the tests of its kind, in normal mode. The unmutated code must pass them first.

  * verify_effective.py mutants must fail test_gate_b.py (GateBTests).
  * pair_gate.py mutants must fail test_pair.py (PairTests). There is none for the check that the two processes
    differ: check_order already refuses one process for both runs unless it started in the same clock tick as the
    probed run's record, so without that check nothing a test can make changes.
  * Workflow and MATLAB mutants are made in the template or in both suites, and the workflows are regenerated, as
    an editor would do. They must fail ExpectedTextTests or StepRunTests of test_workflows.py. ReviewedBytesTests
    is left out: its hashes would catch any change at all, so they would not show that the text is checked.

Run:  python3 -I mutate_gate_b.py [gate|pair|text]      (one kind only, or all; set TMPDIR to a directory on /dev/shm; it copies the files per mutant)
"""
import pathlib
import shutil
import subprocess
import sys
import tempfile

TOOLS = pathlib.Path(__file__).resolve().parent
ONLINE = TOOLS.parent
REPO = ONLINE.parent
SUITE = "gammaln_v1428_effective"
SUITES = (SUITE, "mixed_regress_v1427_effective")
COPIED = (*SUITES, "gammaln_v1428", "mixed_regress_v1427", "effective_mkl_v1427_v1428", "wrapper_target_v1",
          "effective_gate_b_tools")
MUTANTS = [
    ('require(rule in RULES, ', 'require(True, '),
    ('require(rule != "UNDECIDED", ', 'require(True, '),
    ('    exact_text(out / "provider_qualification.txt", hl.QUALIFIED + "\\n")\n', '    pass\n'),
    ('require((out / "provider_qualification_error.txt").read_bytes() == b"", ', 'require(True, '),
    ('    exact_text(out / "loaded_library_hash_scope.txt", SCOPE)\n', '    pass\n'),
    ('        hl.check_hash_listing(read_exact(out / "loaded_library_hashes.tsv"), evidence)\n', '        pass\n'),
    ('require(read_exact(out / "effective_records.txt") == hl.records_text(*hl.read_phases(out), base),', 'require(True,'),
    ('require(read_exact(out / "backend_ownership.txt") == backend_text, ', 'require(True, '),
    ('require(read_exact(out / "effective_profile.txt") == profile_text, ', 'require(True, '),
    ('    exact_text(out / "effective_profile.txt", hl.PROFILE_MATCH + "\\n")\n', '    pass\n'),
    ('    census(out)\n    model = controls(out)', '    model = controls(out)'),
    ('    side_effects(out)\n    backend(', '    backend('),
    ('require(before == after, "WORD_EFFECT_OBSERVED', 'require(True, "WORD_EFFECT_OBSERVED'),
    ('require(len(before) == 8 * WARMUP_WORDS, ', 'require(True, '),
    ('(out / "warmup_before.bin").read_bytes(), (out / "warmup_after.bin")',
     '(out / "warmup_before.bin").read_bytes(), (out / "warmup_before.bin")'),
    ('require(len(models) == 1 and APPROVED_CPU.fullmatch(models[0]) is not None,', 'require(len(models) >= 1,'),
    ('require(len(models) == 1 and APPROVED_CPU', 'require(APPROVED_CPU'),
    ('APPROVED_CPU.fullmatch(models[0])', 'APPROVED_CPU.match(models[0])'),
    ('APPROVED_CPU = re.compile(r"AMD EPYC (7763|9V45)( [A-Za-z0-9-]+)*")', 'APPROVED_CPU = re.compile(r"AMD EPYC (7763|9V45|9V74)( [A-Za-z0-9-]+)*")'),
    ('for boundary in ("Workflow pre-action", "MATLAB initial", "MATLAB current"):', 'for boundary in ("Workflow pre-action", "MATLAB current"):'),
    ('for boundary in ("Workflow pre-action", "MATLAB initial", "MATLAB current"):', 'for boundary in ("MATLAB initial", "MATLAB current"):'),
    ('if (boundary, key) == ("MATLAB current", "MKL_NUM_THREADS"):', 'if boundary == "MATLAB current":'),
    ('require(len(found) == 1, "current MKL_NUM_THREADS record")', 'require(True, "current MKL_NUM_THREADS record")'),
    ('require(found == [f"{boundary} {key}={value}"], f"{boundary} {key}")', 'require(True, f"{boundary} {key}")'),
    ('require(before == after, "backend owners changed across phases")', 'require(True, "backend owners changed across phases")'),
    ('require(owner == provider and hl.EXECUTABLE.fullmatch(perms), f"provider-handle', 'require(True, f"provider-handle'),
    ('require(owner == provider and hl.EXECUTABLE.fullmatch(perms), f"provider-handle', 'require(owner == provider, f"provider-handle'),
    ('require(owner == wrapper and hl.EXECUTABLE.fullmatch(perms), f"global', 'require(True, f"global'),
    ('require(owner == wrapper and hl.EXECUTABLE.fullmatch(perms), f"global', 'require(owner == wrapper, f"global'),
    ('require(read_exact(out / "wrapper_target.txt") == expected, ', 'require(True, '),
    ('require(expected.startswith(head), ', 'require(True, '),
    ('head = f"{wt.PROVEN} | {provider} {dev}:', 'head = f"{wt.PROVEN} | " if True else f"{dev}:'),
    (' sha256={evidence[\'digest\']} | "', ' sha256="'),
    (' size={size} sha256=', ' size="  #'),
    ('require(row[2] in records and tuple(row[3:6]) == records[row[2]],', 'require(True,'),
    ('for phase in ("before", "after"):\n        for row in rows(out / f"wrapper', 'for phase in ("after",):\n        for row in rows(out / f"wrapper'),
    ('require(ownership.startswith(hl.BACKEND_OWNED + " | "), ', 'require(True, '),
    # argv census and its copy in original_cpu.txt (S1 and the census checks)
    ('require((counts["-singleCompThread"], counts["-batch"], counts["-r"]) == (1, 1, 0), "argv startup route")',
     'require(True, "argv startup route")'),
    ('(counts["-singleCompThread"], counts["-batch"], counts["-r"]) == (1, 1, 0)', '(counts["-batch"], counts["-r"]) == (1, 0)'),
    ('(counts["-singleCompThread"], counts["-batch"], counts["-r"]) == (1, 1, 0)', '(counts["-singleCompThread"], counts["-r"]) == (1, 0)'),
    ('(counts["-singleCompThread"], counts["-batch"], counts["-r"]) == (1, 1, 0)', '(counts["-singleCompThread"], counts["-batch"]) == (1, 1)'),
    ('("MATLAB entry argv -singleCompThread count=", "1"),', ''),
    ('("MATLAB entry argv -batch count=", "1"), ', ''),
    (', ("MATLAB entry argv -r count=", "0"))', ',)'),
    ('    # The batch_command row (the last one) is record only', '    require(body[-1][1] == "MATCH", "argv -batch command form")\n    # The'),
    ('require(sum(line.startswith("MATLAB entry argv -batch command=") for line in lines) == 1, ', 'require(True, '),
    ('require(sum(line.startswith("MATLAB entry argv -batch command=") for line in lines) == 1, ',
     'require(lines.count("MATLAB entry argv -batch command=MATCH") == 1, '),
    ('require(records[0] == ["cmdline", "OK"], "argv cmdline")', 'pass'),
    ('require([r[1] for r in body[1:-2]] == CENSUS_FLAGS, "argv flags")', 'pass'),
    ('require(argc - 1 == sum(counts.values()) + other and other >= 1, "argv arithmetic")', 'pass'),
    ('argc - 1 == sum(counts.values()) + other and other >= 1', 'other >= 1'),
    ('argc - 1 == sum(counts.values()) + other and other >= 1', 'argc - 1 == sum(counts.values()) + other'),
    # side_effects.txt is written last, and only by --side-effects (N3)
    ('    (out / "side_effects.txt").unlink(missing_ok=True)', '    pass'),
    ('    backend(out, rule, root, evidence, hl)\n', '    (out / "side_effects.txt").write_text("NO_OBSERVED_WORD_EFFECT\\n")\n    backend(out, rule, root, evidence, hl)\n'),
    ('    backend(out, rule, root, evidence, hl)\n', '    backend(out, rule, root, evidence, hl)\n    (out / "side_effects.txt").write_text("NO_OBSERVED_WORD_EFFECT\\n")\n'),
]
VERDICT = '    (out / "side_effects.txt").write_text("NO_OBSERVED_WORD_EFFECT\\n")\n'
PAIR_MUTANTS = [
    # files: missing, extra, empty, links
    ('require(not missing and not extra, ', 'require(not extra, '),
    ('require(not missing and not extra, ', 'require(not missing, '),
    ('require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, ', 'require(info.st_nlink == 1, '),
    ('require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, ', 'require(stat.S_ISREG(info.st_mode), '),
    ('require(info.st_size > 0 or name in MAY_BE_EMPTY, ', 'require(True, '),
    ('    named("clean run", require_files, clean, [*RUN_FILES, *results])\n', ''),
    ('    named("probed run", require_files, out, [*RUN_FILES, *results, *PROBED_FILES], ("wrapper-static.txt",))\n', ''),
    ('    named("out_pair", require_files, pair, [*names, "seal.tsv", "seal.txt"])\n', ''),
    # the order of the runs, old outputs and a failed clean run
    ('require(not os.path.lexists(suite / name), ', 'require(True, '),
    ('require(not extra, f"out/ already', 'require(True, f"out/ already'),
    ('    require_only_job_files(suite / "out")\n    require_no_probe_folder(version)\n    record = start',
     '    require_no_probe_folder(version)\n    record = start'),
    ('    require_only_job_files(suite / "out")\n    require_no_probe_folder(version)\n    record = start',
     '    require_only_job_files(suite / "out")\n    record = start'),
    ('    require_only_job_files(suite / "out")\n    require_no_probe_folder(version)\n    require(not',
     '    require_no_probe_folder(version)\n    require(not'),
    ('    require_only_job_files(suite / "out")\n    require_no_probe_folder(version)\n    require(not',
     '    require_only_job_files(suite / "out")\n    require(not'),
    ('require(not os.path.lexists(sealed), ', 'require(True, '),
    ('    require((pair / "clean_begin.json").is_file() and clean.is_dir(), "the clean run has not started")\n', ''),
    ('    named("clean run", require_files, clean, [*RUN_FILES, *result_names(config)])\n', ''),
    ('    named("clean run", read_receipt, clean / "run_receipt.tsv", "clean")\n', ''),
    ('begins[0] <= clean <= begins[1] <= probed', 'clean <= begins[1] <= probed'),
    ('begins[0] <= clean <= begins[1] <= probed', 'begins[0] <= clean and begins[1] <= probed'),
    ('begins[0] <= clean <= begins[1] <= probed', 'begins[0] <= clean <= begins[1]'),
    ('    check_order(records, receipts)\n', ''),
    # one run reading the other's outputs
    ('    sealed.chmod(0)\n', ''),
    ('    clean.rename(sealed)\n    sealed.chmod(0)\n', '    clean.chmod(0)\n'),
    ('closed = stat.S_IMODE(sealed.lstat().st_mode) == 0', 'closed = True'),
    ('closed, back = False, pair', 'back = pair'),
    ('require((pair / "seal.txt").read_bytes() == b"SEALED\\n", ', 'require(True, '),
    ('require(seal_lines(clean) == (pair / "seal.tsv").read_text(), ', 'require(True, '),
    ('{info.st_ino}\\t{info.st_mtime_ns}\\t{info.st_ctime_ns}', ''),
    # swapped or copied folders, and the receipts
    ('require(value["receipt"] == "v1" and value["role"] == role, ', 'require(value["receipt"] == "v1", '),
    ('require(value["receipt"] == "v1" and value["role"] == role, ', 'require(value["role"] == role, '),
    ('require(value["release"] == RELEASE, ', 'require(True, '),
    ('require(value["cmdline"] == "OK", ', 'require(True, '),
    ('require([r[1] for r in flags] == ve.CENSUS_FLAGS, ', 'require(True, '),
    ('require(all(re.fullmatch("0|[1-9][0-9]*", x) for x in numbers), ', 'require(True, '),
    ('require(argc - 1 == sum(counts.values()) + other and other >= 1, ', 'require(True, '),
    ('require((counts["-singleCompThread"], counts["-batch"], counts["-r"]) == (1, 1, 0), ', 'require(True, '),
    (' and rows[-1] == ["receipt_end"], ', ', '),
    ('require(all(len(r) == (3 if r[0] == "flag" else 2) for r in rows[:n]), ', 'require(True, '),
    ('require(all(len(r) == 2 and r[0] in ("loaded_m", "loaded_mex", "mapped_mex") for r in body), ', 'require(True, '),
    ('require(len(after) > 19 and after[19].isdigit(), ', 'require(True, '),
    ('require(receipts[0]["argv"] == receipts[1]["argv"], ', 'require(True, '),
    # the start records: job, environment, CPU, files
    ('require((clean["role"], probed["role"]) == ("clean", "probed"), ', 'require(True, '),
    ("require(not differ, f\"the two runs' records differ", "require(True, f\"the two runs' records differ"),
    *(('OWN_FIELDS = ("role", "uptime")', f'OWN_FIELDS = ("role", "uptime", "{key}")') for key in
      ("boot_id", "job_os", "replica", "environment", "cpu", "suite_sha256", "input_sha256", "matlab_sha256")),
    ('not key.strip().endswith("MHz")', 'True'),
    ('"MKL_DYNAMIC",\n', '\n'),
    ('require(suite_hashes(suite) == records[0]["suite_sha256"], ', 'require(True, '),
    ('require(hashlib.sha256(data[:size]).hexdigest() == digest,', 'require(True,'),
    ('(("clean", "out_clean"), ("probed", "out")):\n        data', '(("clean", "out_clean"),):\n        data'),
    ('(("clean", "out_clean"), ("probed", "out")):\n        data', '(("probed", "out"),):\n        data'),
    ('require(tail == expected, ', 'require(True, '),
    ('tail = [expected[1] if i == 1 and line.startswith(record_only) else line',
     'tail = [expected[i] if line.startswith("MATLAB current ") else line'),
    ('tail = [expected[1] if i == 1 and line.startswith(record_only) else line', 'tail = [line'),
    # provenance
    ('require(set(clean) == PROVENANCE, ', 'require(True, '),
    ('require(set(probed) == PROVENANCE | PROBED_PROVENANCE,', 'require(True,'),
    ('require(not differ, f"provenance', 'require(True, f"provenance'),
    ('require(not wrong, ', 'require(True, '),
    ('PROVENANCE - RECORD_ONLY - {"lscpu"}', 'PROVENANCE - {"lscpu"}'),
    ('"final_mkl_num_threads", "blas", "lapack"}', '"final_mkl_num_threads", "lapack"}'),
    ('"final_mkl_num_threads", "blas", "lapack"}', '"final_mkl_num_threads", "blas"}'),
    ('require(cpus[0] == cpus[1], ', 'require(True, '),
    ('require(model_of(cpus[0]) == model_of(record["cpu"]), ', 'require(True, '),
    # results: case counts, sizes and every comparison
    ('require(rows[0] == config["status"].split("\\t"), ', 'require(True, '),
    ('require([r[0] for r in body] == [str(i) for i in range(1, config["cases"] + 1)],', 'require(True,'),
    ('require(all(len(r) == len(rows[0]) and r[1] in ("returned", "error") for r in body),', 'require(True,'),
    ('require(lines[0] == FIELDS and [f[0] for f in fields] == returned', 'require(lines[0] == FIELDS'),
    ('require((folder / f"words_{rep}.bin").stat().st_size == size, ', 'require(True, '),
    ('require((folder / first).read_bytes() == (folder / second).read_bytes(),', 'require(True,'),
    ('    for label, folder in (("clean", clean), ("probed", probed)):\n        for name', '    for label, folder in (("probed", probed),):\n        for name'),
    ('    for label, folder in (("clean", clean), ("probed", probed)):\n        for name', '    for label, folder in (("clean", clean),):\n        for name'),
    ('require((folder / first).read_bytes() == (folder / second).read_bytes(),',
     'require("fields" in first or (folder / first).read_bytes() == (folder / second).read_bytes(),'),
    ('require((clean / name).read_bytes() == (probed / name).read_bytes(),', 'require(True,'),
    *(('require((clean / name).read_bytes() == (probed / name).read_bytes(),',
       f'require("{kind}" in name or (clean / name).read_bytes() == (probed / name).read_bytes(),')
      for kind in ("status", "fields")),
    ('    check_same_results(suite, config)\n    ve', '    ve'),
    # traces of the probes in the clean run
    ('require(not traces, ', 'require(True, '),
    ('lists["loaded_m"] + lists["loaded_mex"]', 'lists["loaded_mex"]'),
    ('lists["loaded_m"] + lists["loaded_mex"]', 'lists["loaded_m"]'),
    ('if n.split(".")[0] in PROBES}', 'if n in PROBES}'),
    ('(("clean", receipts[0], "0"), ("probed", receipts[1], "1"))', '(("probed", receipts[1], "1"),)'),
    ('(("clean", receipts[0], "0"), ("probed", receipts[1], "1"))', '(("clean", receipts[0], "0"),)'),
    # the warm-up and the verdict: too early, after a refusal, or left over
    ('    ve.side_effects(out)\n', ''),
    ('    ve.side_effects(out)\n', VERDICT + '    ve.side_effects(out)\n'),
    ('    check_same_results(suite, config)\n    ve', VERDICT + '    check_same_results(suite, config)\n    ve'),
    ('    (out / "side_effects.txt").unlink(missing_ok=True)\n', ''),
    ('    (pair / "clean_receipt.json").unlink(missing_ok=True)\n', ''),
]
QUALIFY = 'python3 -I "$d/verify_effective.py" "$d/out" "$CPM_BACKEND_RULE" "$root"\n'
FINISH = '          python3 -I pair_gate.py finish .\n'
BEGIN_CLEAN = 'begin-clean "$d" "$root" "${{ matrix.os }}" "${{ matrix.replica }}"\n'
BEGIN_PROBED = '"$RUNNER_TEMP/clean_run_sealed"\n      - name: Probed run'
COMPARE = '      - name: Compare the clean and probed runs and write the manifest\n'
CLEAN_NAME = '      - name: Clean run, two original MATLAB repetitions with no warm-up, MEX compile, probe or addpath\n'
PROBED_NAME = '      - name: Probed run, two original MATLAB repetitions with the warm-up and probes\n'
LOOP = "for rep=1:2\n"
START = "          startup-options: -singleCompThread\n"
OPTIONS = "          generate-summary: false\n          command: cd('Cingulum_Yale_MATLAB_Online/@DIR@'); @RUN@"
TEXT_MUTANTS = [
    ("make_workflows.py", '          test -z "${MKL_VERBOSE+x}"\n', ''),
    ("make_workflows.py", '  MKL_NUM_THREADS: "1"\n', '  MKL_NUM_THREADS: "4"\n'),
    *(("make_workflows.py", START + OPTIONS + end, OPTIONS + end) for end in ("_clean\n", "\n      - name: Reopen")),
    ("make_workflows.py", '            exit 86\n', '            true # exit 86\n'),
    # the pair: a skipped or ignored step, a run that may fail, the wrong order, a seal in the wrong place
    ("make_workflows.py", FINISH, ''),
    ("make_workflows.py", FINISH, FINISH.replace('\n', ' || true\n')),
    ("make_workflows.py", COMPARE, COMPARE + '        continue-on-error: true\n'),
    ("make_workflows.py", COMPARE, COMPARE + '        if: always()\n'),
    ("make_workflows.py", COMPARE, COMPARE + '        if: false\n'),
    ("make_workflows.py", BEGIN_CLEAN, BEGIN_CLEAN.replace('\n', ' || true\n')),
    ("make_workflows.py", BEGIN_PROBED, BEGIN_PROBED.replace('sealed"\n', 'sealed" || true\n')),
    ("make_workflows.py", BEGIN_PROBED, BEGIN_PROBED.replace('$RUNNER_TEMP', '$d')),
    ("make_workflows.py", CLEAN_NAME, CLEAN_NAME + '        continue-on-error: true\n'),
    ("make_workflows.py", PROBED_NAME, PROBED_NAME + '        continue-on-error: true\n'),
    ("make_workflows.py", PROBED_NAME, PROBED_NAME + '        if: always()\n'),
    ("make_workflows.py", "; @RUN@_clean\n", "; @RUN@\n"),
    ("make_workflows.py", "; @RUN@\n      - name: Reopen", "; @RUN@_clean\n      - name: Reopen"),
    ("make_workflows.py", "; @RUN@_clean\n", "; @RUN@_clean; @RUN@\n"),
    ("make_workflows.py", "            Cingulum_Yale_MATLAB_Online/@DIR@/out_clean\n", ""),
    ("make_workflows.py", "    timeout-minutes: 45\n", "    timeout-minutes: 30\n"),
    # a warm-up, MEX compile, probe or addpath in the clean run, or the other run's folder
    ("run_v1428_clean.m", LOOP, "effective_warmup(fullfile(out,'warmup_before.bin'));\n" + LOOP),
    ("run_v1427_clean.m", LOOP, "effective_warmup(fullfile(out,'warmup_before.bin'));\n" + LOOP),
    ("run_v1428_clean.m", LOOP, "mex('-outdir',tempdir,fullfile(root,'mkl_probe.c'));\n" + LOOP),
    ("run_v1427_clean.m", LOOP, "mkl_probe(matlabroot,fullfile(out,'mkl_before.tsv'));\n" + LOOP),
    ("run_v1428_clean.m", LOOP, "wrapper_target(matlabroot,'',fullfile(out,'wrapper_before.tsv'));\n" + LOOP),
    ("run_v1427_clean.m", LOOP, "addpath(fullfile(tempdir,'v1427_effective_mkl_probe'));\n" + LOOP),
    ("run_v1428_clean.m", "out=fullfile(root,'out_clean');", "out=fullfile(root,'out');"),
    ("run_v1427_clean.m", "y=fread(raw,[n,1],'single=>single');", "y=fread(raw,[n,1],'single=>single')+0;"),
    ("run_v1428_clean.m", "run_receipt(out,'clean');\n", ""),
    ("run_v1428.m", "run_receipt(out,'probed');", "run_receipt(out,'clean');"),
    ("run_v1427.m", "run_receipt(out,'probed');", "copyfile(fullfile(root,'out_clean','words_1.bin'),out);\nrun_receipt(out,'probed');"),
    ("clean_entry.m", "isequal(initial,expected)&&", ""),
    ("clean_entry.m", "fullfile(root,'out_clean','original_cpu.txt')", "fullfile(root,'out','original_cpu.txt')"),
    ("run_receipt.m", "numel(folders),contains(", "0,contains("),
    ("run_receipt.m", "[loaded_m,loaded_mex]=inmem;", "loaded_m={}; loaded_mex={};"),
    ("make_workflows.py", QUALIFY, QUALIFY.replace('\n', ' || true\n')),
    ("make_workflows.py", '          test "$status" -eq 0\n', ''),
    ("make_workflows.py", 'python3 -I "$d/wrapper_target.py" "$d/out" "$root" || status=$?', 'python3 -I "$d/wrapper_target.py" "$d/out" "$root" || true'),
    ("make_workflows.py", 'REPLICAS = 14\n', 'REPLICAS = 13\n'),
    ("make_workflows.py", 'MAX_PARALLEL = 6\n', 'MAX_PARALLEL = 20\n'),
    ("effective_warmup.m", "words{end+1}=reshape(dot(u,v),[],1);\n", "words{end+1}=0;\n"),
    ("run_v1428.m", "effective_warmup(fullfile(out,'warmup_after.bin'));",
     "copyfile(fullfile(out,'warmup_before.bin'),fullfile(out,'warmup_after.bin'));"),
    ("run_v1427.m", "effective_warmup(fullfile(out,'warmup_after.bin'));",
     "copyfile(fullfile(out,'warmup_before.bin'),fullfile(out,'warmup_after.bin'));"),
    ("run_v1428.m", "y=gammaln(x(i));", "y=gammaln(x(i))+0;"),
    ("run_v1427.m", "b=regress(y,X);", "b=regress(y,X)+0;"),
    ("capture_entry.m", "assert(batch_count==1,", "assert(batch_count>=1,"),
    ("capture_entry.m", "assert(single_count==1,", "assert(single_count>=1,"),
    ("capture_entry.m", "assert(r_count==0,'The -r startup route is not allowed');\n", ""),
    ("capture_entry.m", "assert(r_count==0,", "assert(strcmp(batch_command,'MATCH'));\nassert(r_count==0,"),
    ("check_effective_mkl.m", "error('Effective MKL evidence unavailable: %s',row{1});", "continue;"),
]


def copy_tree(destination):
    online = destination / ONLINE.name
    for name in COPIED:
        shutil.copytree(ONLINE / name, online / name, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(REPO / ".github", destination / ".github")
    return online


def tests(online, name, *classes):
    result = subprocess.run([sys.executable, "-I", "-B", str(online / "effective_gate_b_tools" / name), "-f", *classes],
                            capture_output=True, text=True, timeout=900)
    failed = [line.split(" (")[0] for line in result.stderr.split("\n") if line.startswith(("FAIL:", "ERROR:"))]
    return result.returncode, failed[0] if failed else ""


def gate(online):
    return tests(online, "test_gate_b.py", "GateBTests")


def pair(online):
    return tests(online, "test_pair.py", "PairTests")


def text(online):
    subprocess.run([sys.executable, "-I", "-B", str(online / "effective_gate_b_tools" / "make_workflows.py"), "--write"],
                   capture_output=True, check=True)
    return tests(online, "test_workflows.py", "ExpectedTextTests", "StepRunTests")


def main():
    killed = 0
    with tempfile.TemporaryDirectory(prefix="gate-b-baseline-") as temporary:
        online = copy_tree(pathlib.Path(temporary))
        assert gate(online)[0] == 0 and pair(online)[0] == 0 and text(online)[0] == 0, "the unmutated code must pass first"
    work = [([SUITE + "/verify_effective.py"], old, new, gate) for old, new in MUTANTS]
    work += [([f"{d}/pair_gate.py" for d in SUITES], old, new, pair) for old, new in PAIR_MUTANTS]
    for name, old, new in TEXT_MUTANTS:
        paths = [f"{d}/{name}" for d in ("effective_gate_b_tools", *SUITES) if (ONLINE / d / name).is_file()]
        work.append((paths, old, new, text))
    if len(sys.argv) > 1:
        work = [item for item in work if item[3].__name__ == sys.argv[1]]
    for paths, old, new, run in work:
        with tempfile.TemporaryDirectory(prefix="gate-b-mutant-") as temporary:
            online = copy_tree(pathlib.Path(temporary))
            for path in paths:
                source = (online / path).read_text()
                assert source.count(old) == 1, (path, old)
                (online / path).write_text(source.replace(old, new))
            status, why = run(online)
        killed += status != 0
        print("killed  " if status else "SURVIVED", paths[0].split("/")[-1], repr(old[:70]), "->", repr(new[:60]), "|",
              why, flush=True)
    print(f"{killed}/{len(work)} mutants killed", flush=True)
    return 0 if killed == len(work) else 1


if __name__ == "__main__":
    sys.exit(main())
