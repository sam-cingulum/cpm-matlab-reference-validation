"""Each mutant of verify_effective.py must fail test_gate_b.py (GateBTests, normal mode).

Run:  python3 -I mutate_gate_b.py      (set TMPDIR to a directory on /dev/shm; it copies the suite files per mutant)
"""
import pathlib
import shutil
import subprocess
import sys
import tempfile

TOOLS = pathlib.Path(__file__).resolve().parent
ONLINE = TOOLS.parent
SUITE = "gammaln_v1428_effective"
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
    ('require(len(models) == 1 and APPROVED_CPU.fullmatch(models[0]) is not None,', 'require(len(models) >= 1,'),
    ('APPROVED_CPU = re.compile(r"AMD EPYC (7763|9V45)( [A-Za-z0-9-]+)*")', 'APPROVED_CPU = re.compile(r"AMD EPYC (7763|9V45|9V74)( [A-Za-z0-9-]+)*")'),
    ('require(len(found) == 1, "current MKL_NUM_THREADS record")', 'require(True, "current MKL_NUM_THREADS record")'),
    ('require(found == [f"{boundary} {key}={value}"], f"{boundary} {key}")', 'require(True, f"{boundary} {key}")'),
    ('require(before == after, "backend owners changed across phases")', 'require(True, "backend owners changed across phases")'),
    ('require(owner == provider and hl.EXECUTABLE.fullmatch(perms), f"provider-handle', 'require(True, f"provider-handle'),
    ('require(owner == wrapper and hl.EXECUTABLE.fullmatch(perms), f"global', 'require(True, f"global'),
    ('require(read_exact(out / "wrapper_target.txt") == expected, ', 'require(True, '),
    ('require(expected.startswith(head), ', 'require(True, '),
    ('require(row[2] in records and tuple(row[3:6]) == records[row[2]],', 'require(True,'),
    ('require(ownership.startswith(hl.BACKEND_OWNED + " | "), ', 'require(True, '),
    ('require((counts["-singleCompThread"], counts["-batch"], counts["-r"]) == (1, 1, 0), "argv startup route")',
     'require(True, "argv startup route")'),
    ('require(body[-1][1] == "MATCH", "argv -batch command form")', 'require(True, "argv -batch command form")'),
]


def main():
    killed = 0
    source = (ONLINE / SUITE / "verify_effective.py").read_text()
    for old, new in MUTANTS:
        assert source.count(old) == 1, old
        with tempfile.TemporaryDirectory(prefix="gate-b-mutant-") as temporary:
            root = pathlib.Path(temporary) / "Cingulum_Yale_MATLAB_Online"
            for name in (SUITE, "effective_mkl_v1427_v1428", "wrapper_target_v1", "effective_gate_b_tools"):
                shutil.copytree(ONLINE / name, root / name, ignore=shutil.ignore_patterns("__pycache__"))
            (root / SUITE / "verify_effective.py").write_text(source.replace(old, new))
            result = subprocess.run([sys.executable, "-I", str(root / "effective_gate_b_tools" / "test_gate_b.py"), "GateBTests"],
                                    capture_output=True, text=True, timeout=900)
        survived = result.returncode == 0
        killed += not survived
        print(("SURVIVED" if survived else "killed  "), old[:90].replace("\n", " "), flush=True)
    print(f"{killed}/{len(MUTANTS)} mutants killed", flush=True)
    return 0 if killed == len(MUTANTS) else 1


if __name__ == "__main__":
    sys.exit(main())
