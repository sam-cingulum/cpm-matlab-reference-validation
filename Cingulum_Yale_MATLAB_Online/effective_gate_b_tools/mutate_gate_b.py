"""Each mutant must fail the tests of its kind, in normal mode. The unmutated code must pass them first.

  * verify_effective.py mutants must fail test_gate_b.py (GateBTests).
  * Workflow and MATLAB mutants are made in the template or in both suites, and the workflows are regenerated, as
    an editor would do. They must fail ExpectedTextTests or StepRunTests of test_workflows.py. ReviewedBytesTests
    is left out: its hashes would catch any change at all, so they would not show that the text is checked.

Run:  python3 -I mutate_gate_b.py      (set TMPDIR to a directory on /dev/shm; it copies the files per mutant)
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
    ('    backend(out, rule, root, evidence, hl)\n', '    record_side_effects(out)\n    backend(out, rule, root, evidence, hl)\n'),
    ('    backend(out, rule, root, evidence, hl)\n', '    backend(out, rule, root, evidence, hl)\n    record_side_effects(out)\n'),
    ('    side_effects(out)\n    (out / "side_effects.txt")', '    (out / "side_effects.txt")'),
]
QUALIFY = 'python3 -I "$d/verify_effective.py" "$d/out" "$CPM_BACKEND_RULE" "$root"\n'
RECORD = '          python3 -I ../verify_effective.py --side-effects .\n'
CMP = '            cmp "${stem}_1.${ext}" "${stem}_2.${ext}"\n'
TEXT_MUTANTS = [
    ("make_workflows.py", '          test -z "${MKL_VERBOSE+x}"\n', ''),
    ("make_workflows.py", '  MKL_NUM_THREADS: "1"\n', '  MKL_NUM_THREADS: "4"\n'),
    ("make_workflows.py", '          startup-options: -singleCompThread\n', ''),
    ("make_workflows.py", '            exit 86\n', '            true # exit 86\n'),
    ("make_workflows.py", CMP, '            true\n'),
    ("make_workflows.py", CMP, CMP.replace('\n', ' || true\n')),
    ("make_workflows.py", QUALIFY, QUALIFY.replace('\n', ' || true\n')),
    ("make_workflows.py", '          test "$status" -eq 0\n', ''),
    ("make_workflows.py", 'python3 -I "$d/wrapper_target.py" "$d/out" "$root" || status=$?', 'python3 -I "$d/wrapper_target.py" "$d/out" "$root" || true'),
    ("make_workflows.py", RECORD, ''),
    ("make_workflows.py", RECORD, RECORD.replace('\n', ' || true\n')),
    ("make_workflows.py", '          for suffix in @SUFFIXES@; do\n', RECORD + '          for suffix in @SUFFIXES@; do\n'),
    ("make_workflows.py", '      - name: Compare repetitions and write manifest\n',
     '      - name: Compare repetitions and write manifest\n        if: always()\n'),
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


def text(online):
    subprocess.run([sys.executable, "-I", "-B", str(online / "effective_gate_b_tools" / "make_workflows.py"), "--write"],
                   capture_output=True, check=True)
    return tests(online, "test_workflows.py", "ExpectedTextTests", "StepRunTests")


def main():
    killed = 0
    with tempfile.TemporaryDirectory(prefix="gate-b-baseline-") as temporary:
        online = copy_tree(pathlib.Path(temporary))
        assert gate(online)[0] == 0 and text(online)[0] == 0, "the unmutated code must pass first"
    work = [([SUITE + "/verify_effective.py"], old, new, gate) for old, new in MUTANTS]
    for name, old, new in TEXT_MUTANTS:
        paths = [f"{d}/{name}" for d in ("effective_gate_b_tools", *SUITES) if (ONLINE / d / name).is_file()]
        work.append((paths, old, new, text))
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
