"""pair_gate.py on mock jobs: the clean run, then the probed run, then the comparison, through its real CLI.

Mock files only: this never shows genuine MATLAB behaviour. Each job is a copy of a suite directory, with mock run
outputs written where the two MATLAB runs would write them, in the order of the workflow.

Run:  python3 -I test_pair.py   and   python3 -I -O test_pair.py
"""
import hashlib
import importlib.util
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True

TOOLS = pathlib.Path(__file__).resolve().parent
ONLINE = TOOLS.parent
WARMUP_BYTES = 8 * 42085
FLAGS = ["-singleCompThread", "-batch", "-r", "-nodesktop", "-nosplash", "-noAppIcon",
         "-nojvm", "-nodisplay", "-logfile", "-sd", "-useStartupFolderPref", "-softwareopengl"]
LSCPU = ("Architecture:          x86_64\nModel name:            {model}\nCPU(s) scaling MHz:    {mhz}%\n"
         "BogoMIPS:              4890.85\nFlags:                 fpu {flags}\n")
MODEL = "AMD EPYC 7763 64-Core Processor"
PROBED_ONLY = ("argv_census.tsv", "mkl_before.tsv", "mkl_after.tsv", "wrapper_before.tsv", "wrapper_after.tsv",
               "provider_qualification.txt", "loaded_library_hashes.tsv", "loaded_library_hash_scope.txt",
               "effective_records.txt", "effective_profile.txt", "backend_ownership.txt", "wrapper_target.txt",
               "backend_wrappers.tsv")
STATUS = {"v1427": "case\tstatus\terror_id_hex\terror_text_hex\twarning_id_hex\twarning_text_hex\tconsole_hex",
          "v1428": "case\tstatus\tclass\trows\tcolumns\terror_id_hex\terror_text_hex\twarning_id_hex\twarning_text_hex"
                   "\tconsole_hex"}
CASES = {"v1427": 4794, "v1428": 4096}
DIRS = {"v1427": "mixed_regress_v1427_effective", "v1428": "gammaln_v1428_effective"}
RELEASE = "26.2.0.3433840 (R2026b) Update 1"


class Job:
    """One mock job. The methods are the workflow's steps, in order."""

    def __init__(self, base, version, optimize):
        self.base, self.version, self.optimize = base, version, optimize
        self.suite = base / DIRS[version]
        shutil.copytree(ONLINE / DIRS[version], self.suite, ignore=shutil.ignore_patterns("__pycache__"))
        self.out, self.clean, self.pair = (self.suite / n for n in ("out", "out_clean", "out_pair"))
        self.sealed = base / "clean_run_sealed"
        self.root = base / "matlab"
        (self.root / "bin" / "glnxa64").mkdir(parents=True)
        for name in ("mkl.so", "libmwmathspec.so"):
            (self.root / "bin" / "glnxa64" / name).write_text(name)
        (self.suite / "input").mkdir()
        (self.suite / "input" / "inputs.bin").write_bytes(b"inputs")
        self.out.mkdir()
        self.out.joinpath("original_cpu.txt").write_text(
            "Genuine original GitHub run=11\nJob OS=ubuntu-24.04\nReplica=3\n" + LSCPU.format(model=MODEL, mhz=90, flags="avx2")
            + "Workflow pre-action MKL_NUM_THREADS=1\n")
        self.out.joinpath("input_sha256.txt").write_text("digest  inputs.bin\n")
        (base / "bin").mkdir()
        self.lscpu()

    def lscpu(self, model=MODEL, mhz=100, flags="avx2"):
        path = self.base / "bin" / "lscpu"
        path.write_text("#!/bin/bash\ncat <<'X'\n" + LSCPU.format(model=model, mhz=mhz, flags=flags) + "X\n")
        path.chmod(0o755)

    def run(self, command, *args, env=None):
        flags = ["-I", "-O"] if self.optimize else ["-I"]
        base = {"PATH": f"{self.base / 'bin'}:/usr/local/bin:/usr/bin:/bin", "MKL_NUM_THREADS": "1",
                "OMP_NUM_THREADS": "1", "MKL_CBWR": "COMPATIBLE", "GITHUB_SHA": "c" * 40, "GITHUB_RUN_ID": "11",
                "GITHUB_RUN_ATTEMPT": "1", "GITHUB_JOB": "original-only", "GITHUB_REF": "refs/heads/main",
                "CPM_MATRIX_OS": "ubuntu-24.04", "CPM_BACKEND_RULE": "WRAPPER_TO_PROVIDER"}
        return subprocess.run([sys.executable, *flags, str(self.suite / "pair_gate.py"), command, str(self.suite), *args],
                              env=dict(base, **(env or {})), capture_output=True, text=True)

    def begin_clean(self, os_label="ubuntu-24.04", replica="3", env=None):
        return self.run("begin-clean", str(self.root), os_label, replica, env=env)

    def begin_probed(self, os_label="ubuntu-24.04", replica="3", env=None):
        return self.run("begin-probed", str(self.root), os_label, replica, str(self.sealed), env=env)

    def reopen(self):
        return self.run("reopen", str(self.sealed))

    def finish(self):
        return self.run("finish")

    # --- what one MATLAB run writes -------------------------------------------------------------------------------
    def results(self, folder):
        n = CASES[self.version]
        for rep in (1, 2):
            if self.version == "v1428":
                rows = [f"{i}\treturned\tdouble\t1\t1\t-\t-\t-\t-\t-" for i in range(1, n + 1)]
                words = b"".join(i.to_bytes(8, "little") for i in range(n))
            else:
                # the last case ends in an error, so it has no words and no fields row
                rows = [f"{i}\t{'returned' if i < n else 'error'}\t-\t-\t-\t-\t-" for i in range(1, n + 1)]
                words = b"".join(i.to_bytes(4, "little") * 3 for i in range(1, n))
                (folder / f"fields_{rep}.csv").write_text(
                    "case,field,rows,columns,class,word_bytes\n" + "".join(f"{i},b,3,1,single,4\n" for i in range(1, n)))
            (folder / f"words_{rep}.bin").write_bytes(words)
            (folder / f"status_{rep}.tsv").write_text(STATUS[self.version] + "\n" + "".join(r + "\n" for r in rows))

    def receipt(self, folder, role, **change):
        ticks = int(float(pathlib.Path("/proc/uptime").read_text().split()[0]) * os.sysconf("SC_CLK_TCK"))
        self.pid = getattr(self, "pid", 1000) + 1
        tail = " ".join(["S"] + ["0"] * 18 + [str(change.get("ticks", ticks))] + ["0"] * 5)
        counts = {f: 0 for f in FLAGS} | {"-singleCompThread": 1, "-batch": 1} | change.get("counts", {})
        probed = role == "probed"
        rows = [("receipt", "v1"), ("role", change.get("receipt_role", role)), ("stat", f"{change.get('pid', self.pid)} (MAT (LAB)) {tail}"),
                ("release", change.get("release", RELEASE)), ("cmdline", "OK"), ("argc", str(sum(counts.values()) + 3)),
                *(("flag", f, str(counts[f])) for f in FLAGS), ("other", "2"),
                ("probe_dirs", change.get("probe_dirs", str(int(probed)))),
                ("probe_on_path", change.get("on_path", str(int(probed))))]
        rows += [("loaded_m", name) for name in change.get("loaded_m", ["clean_entry", "run_receipt"])]
        rows += [("loaded_mex", name) for name in change.get("loaded_mex", [])]
        rows += [("mapped_mex", name) for name in change.get("mapped_mex", [])]
        rows.append(("receipt_end",))
        (folder / "run_receipt.tsv").write_text("".join("\t".join(r) + "\n" for r in rows))

    def provenance(self, folder, role, **change):
        record = {"classification": "X", "V12": "SEALED", "release": RELEASE, "blas": "b", "lapack": "l",
                  "mkl_cbwr": "COMPATIBLE", "initial_mkl_cbwr": "COMPATIBLE", "initial_threads": 1, "final_threads": 1,
                  "initial_mkl_num_threads": "", "final_mkl_num_threads": "", "initial_omp_num_threads": "1",
                  "final_omp_num_threads": "1", "run_id": "11", "public_commit": "c" * 40, "cases": CASES[self.version],
                  "proc_mkl_num_threads": "1", "proc_omp_num_threads": "1", "proc_mkl_cbwr": "COMPATIBLE",
                  "argv_single_comp_thread_count": 1, "run_attempt": "1", "public_ref": "refs/heads/main",
                  "job_key": "original-only", "job_os": "ubuntu-24.04",
                  "lscpu": LSCPU.format(model=MODEL, mhz=70 if role == "clean" else 80, flags="avx2")}
        if role == "probed":
            record |= {"effective_mkl_gate": "g", "expected_cbwr_effective_mode": 2, "mkl_provider": "/m/mkl.so",
                       "current_entry_mkl_num_threads": "", "argv_batch_count": 1, "argv_r_count": 0, "argv_argc": 5,
                       "argv_batch_command": "MATCH"}
        record |= change
        (folder / "provenance.json").write_text(json.dumps({k: v for k, v in record.items() if v is not None}) + "\n")

    def run_clean(self, **change):
        lines = "".join(f"MATLAB initial {k}={v}\nMATLAB current {k}={'' if k == 'MKL_NUM_THREADS' else v}\n" for k, v in
                        (("MKL_NUM_THREADS", "1"), ("OMP_NUM_THREADS", "1"), ("MKL_CBWR", "COMPATIBLE")))
        with (self.clean / "original_cpu.txt").open("a") as handle:
            handle.write(lines + "MATLAB argv -singleCompThread count=1\nMATLAB entry maxNumCompThreads=1\n")
        self.results(self.clean)
        self.provenance(self.clean, "clean", **change.pop("provenance", {}))
        self.receipt(self.clean, "clean", **change)

    def run_probed(self, **change):
        with (self.out / "original_cpu.txt").open("a") as handle:
            handle.write("MATLAB initial MKL_NUM_THREADS=1\n")
        for phase in ("before", "after"):
            (self.out / f"warmup_{phase}.bin").write_bytes(b"\x01" * WARMUP_BYTES)
        for name in PROBED_ONLY:
            (self.out / name).write_text(name + "\n")
        (self.out / "provider_qualification_error.txt").write_text("")
        self.results(self.out)
        self.provenance(self.out, "probed", **change.pop("provenance", {}))
        self.receipt(self.out, "probed", **change)


def add_byte_flip(path, at=-1):
    data = bytearray(path.read_bytes())
    data[at] ^= 1
    path.write_bytes(bytes(data))


class PairTests(unittest.TestCase):
    optimize = False
    versions = ("v1428", "v1427")

    def ok(self, result):
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def not_ok(self, result, message):
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("PAIR_REFUSED", result.stderr)
        self.assertIn(message, result.stderr)

    def job(self, version="v1428"):
        temporary = tempfile.TemporaryDirectory(prefix="pair-")
        self.addCleanup(temporary.cleanup)
        job = Job(pathlib.Path(temporary.name).resolve(), version, self.optimize)
        self.addCleanup(lambda: job.sealed.exists() and job.sealed.chmod(0o700))
        return job

    def whole(self, version="v1428", clean=None, probed=None):
        """Every step up to finish, which the caller runs."""
        job = self.job(version)
        self.ok(job.begin_clean())
        job.run_clean(**(clean or {}))
        self.ok(job.begin_probed())
        job.run_probed(**(probed or {}))
        self.ok(job.reopen())
        return job

    def refused(self, message, edit=None, version="v1428", **kw):
        job = self.whole(version, **kw)
        if edit:
            edit(job)
        (job.out / "side_effects.txt").write_text("NO_OBSERVED_WORD_EFFECT\n")     # both left over from before
        (job.pair / "clean_receipt.json").write_text("{}\n")
        self.not_ok(job.finish(), message)
        self.assertFalse((job.out / "side_effects.txt").exists(), message)
        self.assertFalse((job.pair / "clean_receipt.json").exists(), message)

    def clean_refused(self, message, **change):
        """A clean run that begin-probed refuses, so there is no probed run."""
        job = self.job()
        self.ok(job.begin_clean())
        job.run_clean(**change)
        self.not_ok(job.begin_probed(), message)
        self.assertTrue(job.clean.is_dir())
        self.assertFalse((job.pair / "probed_begin.json").exists())

    # --- the good job ---------------------------------------------------------------------------------------------
    def test_a_matching_pair_passes_and_the_verdict_is_written(self):
        for version in self.versions:
            with self.subTest(version=version):
                job = self.whole(version)
                self.assertFalse((job.out / "side_effects.txt").exists())
                result = job.finish()
                self.ok(result)
                self.assertIn("PAIR_MATCH", result.stdout)
                self.assertEqual((job.out / "side_effects.txt").read_text(), "NO_OBSERVED_WORD_EFFECT\n")
                receipt = json.loads((job.pair / "clean_receipt.json").read_text())
                self.assertEqual(receipt["effective_mkl_settings"], "NOT_PROVEN_BY_THE_CLEAN_RUN")
                self.assertEqual((receipt["release"], receipt["cases"], receipt["repetitions"]),
                                 (RELEASE, CASES[version], 2))
                self.assertEqual(receipt["cpu_model"], MODEL)
                self.assertEqual(receipt["initial_environment"], {"MKL_NUM_THREADS": "1", "OMP_NUM_THREADS": "1",
                                                                  "MKL_CBWR": "COMPATIBLE"})
                self.assertEqual(receipt["argv_counts"]["-singleCompThread"], 1)
                self.assertEqual(receipt["probe_dirs"], 0)
                self.assertEqual(receipt["probe_on_path"], 0)
                self.assertIn("pair_gate.py", receipt["suite_sha256"])
                digest = hashlib.sha256((job.clean / "words_1.bin").read_bytes()).hexdigest()
                self.assertEqual(receipt["results_sha256"]["words_1.bin"], digest)
                self.assertEqual(receipt["results_sha256"]["words_2.bin"], digest)

    def test_clock_speed_and_record_only_fields_may_differ(self):
        job = self.job()
        self.ok(job.begin_clean())
        job.run_clean(provenance={"initial_mkl_num_threads": "1"})
        job.lscpu(mhz=55)
        self.ok(job.begin_probed())
        job.run_probed(provenance={"final_mkl_num_threads": "4", "argv_batch_command": "MISMATCH"})
        self.ok(job.reopen())
        self.ok(job.finish())

    def test_a_pair_passes_when_either_version_text_differs(self):
        # The BLAS and LAPACK version text is recorded only: the clean run may read it before MKL is loaded.
        for version in self.versions:
            for key in ("blas", "lapack"):
                with self.subTest(version=version, key=key):
                    job = self.whole(version, probed={"provenance": {key: "other"}})
                    self.ok(job.finish())
                    self.assertEqual((job.out / "side_effects.txt").read_text(), "NO_OBSERVED_WORD_EFFECT\n")

    # --- results --------------------------------------------------------------------------------------------------
    def test_one_different_byte_in_any_result_of_either_run_is_refused(self):
        for version in self.versions:
            stems = ("words_{}.bin", "status_{}.tsv") + (("fields_{}.csv",) if version == "v1427" else ())
            for stem in stems:
                for rep in (1, 2):
                    with self.subTest(version=version, stem=stem, rep=rep, run="probed"):
                        self.refused("probed run", lambda job: add_byte_flip(job.out / stem.format(rep), -2), version)
                    with self.subTest(version=version, stem=stem, rep=rep, run="clean"):
                        # after the seal, the seal itself refuses
                        self.refused("sealed clean run", lambda job: add_byte_flip(job.clean / stem.format(rep), -2), version)
                        # before the seal, the comparisons refuse
                        job = self.job(version)
                        self.ok(job.begin_clean())
                        job.run_clean()
                        add_byte_flip(job.clean / stem.format(rep), -2)
                        self.ok(job.begin_probed())
                        job.run_probed()
                        self.ok(job.reopen())
                        self.not_ok(job.finish(), "clean run")
                        self.assertFalse((job.out / "side_effects.txt").exists())

    def change_result(self, path):
        """A change that every check but the comparisons accepts."""
        if path.name.startswith("fields"):
            text = path.read_text()     # the class of one row, which check_results doesn't check
            self.assertEqual(text.count("\n1,b,3,1,single,4\n"), 1)
            path.write_text(text.replace("\n1,b,3,1,single,4\n", "\n1,b,3,1,double,4\n"))
        else:
            add_byte_flip(path, 0 if path.name.startswith("words") else -2)

    def test_results_that_differ_only_between_the_runs_are_refused(self):
        # Both repetitions of the probed run agree with each other, so only the clean-probed comparison can refuse.
        for version in self.versions:
            for stem in ("words_{}.bin", "status_{}.tsv") + (("fields_{}.csv",) if version == "v1427" else ()):
                def edit(job):
                    for rep in (1, 2):
                        self.change_result(job.out / stem.format(rep))
                with self.subTest(version=version, stem=stem):
                    self.refused(f"WORD_EFFECT_OBSERVED: {stem.format(1)} differs between the clean and the probed run",
                                 edit, version)

    def test_results_that_differ_only_between_the_repetitions_are_refused(self):
        # The clean and probed runs agree on every file, so only each run's own repetition check can refuse.
        for version in self.versions:
            names = ("words_2.bin", "status_2.tsv") + (("fields_2.csv",) if version == "v1427" else ())
            for name in names:
                with self.subTest(version=version, name=name):
                    job = self.job(version)
                    self.ok(job.begin_clean())
                    job.run_clean()
                    self.change_result(job.clean / name)
                    self.ok(job.begin_probed())
                    job.run_probed()
                    self.change_result(job.out / name)
                    self.ok(job.reopen())
                    self.not_ok(job.finish(), f"{name.replace('2', '1')} and {name} of the clean run differ")

    def test_a_repetition_difference_is_not_reported_as_a_probe_effect(self):
        for version in self.versions:
            for name in ("words_2.bin", "status_2.tsv"):
                with self.subTest(version=version, name=name):
                    self.refused(name.replace("2", "1") + f" and {name} of the probed run differ",
                                 lambda job: add_byte_flip(job.out / name, -2), version)

    def test_counts_and_sizes_must_agree_with_the_cases(self):
        def both(job, name, change):
            for rep in (1, 2):
                path = job.out / name.format(rep)
                path.write_bytes(change(path.read_bytes()))
        self.refused("status_1.tsv does not have the 4096 cases in order", lambda j: both(j, "status_{}.tsv", lambda d: d[:d[:-1].rindex(b"\n") + 1]))
        self.refused("probed run: words_1.bin size", lambda j: both(j, "words_{}.bin", lambda d: d[:-8]))
        self.refused("probed run: words_1.bin size", lambda j: both(j, "words_{}.bin", lambda d: d[:-4]), "v1427")
        self.refused("status_1.tsv header", lambda j: both(j, "status_{}.tsv", lambda d: d.replace(b"case\tstatus", b"case\tstate", 1)))
        self.refused("status_1.tsv rows", lambda j: both(j, "status_{}.tsv", lambda d: d.replace(b"\treturned\t", b"\tother\t", 1)))
        self.refused("status_1.tsv rows", lambda j: both(j, "status_{}.tsv", lambda d: d.replace(b"\t-\n", b"\n", 1)))
        self.refused("fields_1.csv does not match the returned cases", lambda j: both(j, "fields_{}.csv", lambda d: d.replace(b"\n1,b,", b"\n2,b,", 1)), "v1427")

    # --- files ----------------------------------------------------------------------------------------------------
    def test_missing_extra_empty_or_truncated_files_are_refused(self):
        for message, edit in (
                ("probed run: missing ['status_2.tsv']", lambda j: (j.out / "status_2.tsv").unlink()),
                ("extra ['words_3.bin']", lambda j: (j.out / "words_3.bin").write_text("x")),
                ("words_1.bin is empty", lambda j: (j.out / "words_1.bin").write_text("")),
                ("run_receipt.tsv unterminated", lambda j: (j.out / "run_receipt.tsv").write_bytes(
                    (j.out / "run_receipt.tsv").read_bytes()[:-5])),
                ("not a regular file of its own", lambda j: ((j.out / "words_1.bin").unlink(), (j.out / "words_1.bin").symlink_to("words_2.bin"))),
                ("words_1.bin is not a regular file of its own", lambda j: ((j.out / "words_1.bin").unlink(),
                                         os.link(j.out / "words_2.bin", j.out / "words_1.bin"))),
                ("extra ['more']", lambda j: (j.out / "more").mkdir()),
                ("clean run: missing ['words_1.bin']", lambda j: (j.clean / "words_1.bin").unlink()),
                ("clean run: missing [], extra ['extra']", lambda j: (j.clean / "extra").write_text("x")),
                ("out_pair: missing ['clean_begin.json']", lambda j: (j.pair / "clean_begin.json").unlink()),
                ("out_pair: missing [], extra ['extra']", lambda j: (j.pair / "extra").write_text("x"))):
            with self.subTest(message=message):
                self.refused(message, edit)

    def test_an_optional_static_record_is_allowed(self):
        job = self.whole()
        (job.out / "wrapper-static.txt").write_text("record\n")
        self.ok(job.finish())

    # --- a failed, missing or out-of-order run ------------------------------------------------------------------------
    def test_an_incomplete_clean_run_stops_the_probed_run(self):
        for missing in ("provenance.json", "run_receipt.tsv", "words_2.bin"):
            with self.subTest(missing=missing):
                job = self.job()
                self.ok(job.begin_clean())
                job.run_clean()
                (job.clean / missing).unlink()
                self.not_ok(job.begin_probed(), "clean run")
                self.assertFalse(job.sealed.exists())
                self.assertFalse((job.pair / "probed_begin.json").exists())
        job = self.job()
        self.ok(job.begin_clean())
        self.not_ok(job.begin_probed(), "clean run")

    def test_an_incomplete_probed_run_is_refused(self):
        for missing in ("provenance.json", "run_receipt.tsv", "warmup_after.bin", "mkl_after.tsv"):
            with self.subTest(missing=missing):
                self.refused("probed run", lambda j, m=missing: (j.out / m).unlink())
        job = self.job()
        self.ok(job.begin_clean())
        job.run_clean()
        self.ok(job.begin_probed())
        self.ok(job.reopen())
        self.not_ok(job.finish(), "probed run")

    def test_the_runs_cannot_start_out_of_order_or_over_old_outputs(self):
        job = self.job()
        self.not_ok(job.begin_probed(), "clean run")                   # probed first
        for name in ("out_clean", "out_pair"):
            job = self.job()
            (job.suite / name).mkdir()
            self.not_ok(job.begin_clean(), "already exists")
        for name in ("words_1.bin", "run_receipt.tsv", "mkl_before.tsv", "warmup_before.bin"):
            job = self.job()
            (job.out / name).write_text("old")
            self.not_ok(job.begin_clean(), "already")
            job = self.job()
            self.ok(job.begin_clean())
            job.run_clean()
            (job.out / name).write_text("the clean run must not write here")
            self.not_ok(job.begin_probed(), "already")
        job = self.job()
        self.ok(job.begin_clean())
        job.run_clean()
        job.sealed.mkdir()
        self.not_ok(job.begin_probed(), "already exists")

    def test_a_probe_folder_before_the_probed_run_is_refused(self):
        for when in ("before the clean run", "after the clean run"):
            with self.subTest(when=when):
                job = self.job()
                temporary = job.base / "tmp"
                temporary.mkdir()
                env = {"TMPDIR": str(temporary)}
                if when.startswith("after"):
                    self.ok(job.begin_clean(env=env))
                    job.run_clean()
                (temporary / "v1428_effective_mkl_probe").mkdir()
                self.not_ok((job.begin_probed if when.startswith("after") else job.begin_clean)(env=env), "probe folder")

    def test_the_process_times_must_fit_the_order(self):
        # A start before the run's own record means the process is not the one the workflow started for that run.
        self.refused("did not start inside its own run", clean={"ticks": 1})
        self.refused("did not start inside its own run", probed={"ticks": 1})
        far = 10 ** 12
        self.refused("did not start inside its own run", clean={"ticks": far})

    def test_one_process_cannot_be_both_runs(self):
        # The same process (pid and start time) in both receipts. The start time alone is already out of order.
        job = self.job()
        self.ok(job.begin_clean())
        job.run_clean()
        stat = [l for l in (job.clean / "run_receipt.tsv").read_text().split("\n") if l.startswith("stat\t")][0]
        self.ok(job.begin_probed())
        job.run_probed()
        text = (job.out / "run_receipt.tsv").read_text().split("\n")
        text = [stat if l.startswith("stat\t") else l for l in text]
        (job.out / "run_receipt.tsv").write_text("\n".join(text))
        self.ok(job.reopen())
        self.not_ok(job.finish(), "did not start inside its own run")

    def test_swapped_or_copied_folders_are_refused(self):
        def swap(job):
            for a, b in ((job.out, job.clean),):
                a.rename(job.base / "x")
                b.rename(a)
                (job.base / "x").rename(b)

        def copy(source, target, names=None):
            def edit(job):
                s, t = getattr(job, source), getattr(job, target)
                for path in s.iterdir():
                    if names is None or path.name in names:
                        shutil.copyfile(path, t / path.name)
            return edit
        self.refused("clean run: missing [], extra", swap)
        self.refused("probed run: receipt role is clean", copy("clean", "out"))
        self.refused("clean run: missing [], extra", copy("out", "clean"))
        self.refused("probed run: receipt role is clean", copy("clean", "out", {"run_receipt.tsv"}))
        self.refused("sealed clean run", copy("out", "clean", {"words_1.bin", "words_2.bin"}))

    # --- one run reading the other's outputs ------------------------------------------------------------------------
    def test_the_clean_outputs_are_out_of_reach_while_the_probed_run_works(self):
        job = self.job()
        self.ok(job.begin_clean())
        job.run_clean()
        self.ok(job.begin_probed())
        self.assertFalse(job.clean.exists())
        self.assertEqual(job.sealed.stat().st_mode & 0o777, 0)
        if os.geteuid() != 0:
            with self.assertRaises(PermissionError):
                os.listdir(job.sealed)
        job.run_probed()
        self.ok(job.reopen())
        self.assertFalse(job.sealed.exists())
        self.assertEqual((job.pair / "seal.txt").read_text(), "SEALED\n")
        self.ok(job.finish())

    def test_a_seal_that_was_opened_is_refused(self):
        job = self.job()
        self.ok(job.begin_clean())
        job.run_clean()
        self.ok(job.begin_probed())
        job.sealed.chmod(0o700)
        job.run_probed()
        self.ok(job.reopen())
        self.assertEqual((job.pair / "seal.txt").read_text(), "NOT_SEALED\n")
        self.not_ok(job.finish(), "seal")

    def test_sealed_files_must_be_the_same_files(self):
        # The same bytes written again are not the file that was sealed.
        def rewrite(job):
            data = (job.clean / "words_1.bin").read_bytes()
            (job.clean / "words_1.bin").write_bytes(data)
        self.refused("sealed clean run", rewrite)

    def test_reopen_keeps_evidence_when_nothing_was_sealed_or_both_exist(self):
        job = self.job()
        self.ok(job.reopen())                                             # nothing sealed yet, e.g. a refused CPU
        self.assertFalse(job.pair.exists())
        job = self.job()
        self.ok(job.begin_clean())
        job.run_clean()
        self.ok(job.begin_probed())
        job.clean.mkdir()                                                 # the probed run must not make this
        self.ok(job.reopen())
        self.assertEqual((job.pair / "seal.txt").read_text(), "NOT_SEALED\n")
        self.assertTrue((job.pair / "out_clean_sealed" / "words_1.bin").is_file())
        self.not_ok(job.finish(), "out_pair: missing [], extra ['out_clean_sealed']")

    # --- records --------------------------------------------------------------------------------------------------
    def test_the_recorded_variables_are_exactly_these(self):
        names = ["GITHUB_SHA", "GITHUB_REF", "GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT", "GITHUB_JOB", "GITHUB_REPOSITORY",
                 "RUNNER_OS", "RUNNER_ARCH", "RUNNER_NAME", "ImageOS", "ImageVersion", "CPM_MATRIX_OS",
                 "CPM_BACKEND_RULE", "MKL_NUM_THREADS", "OMP_NUM_THREADS", "MKL_CBWR", "MKL_VERBOSE", "MKL_DYNAMIC",
                 "MKL_DOMAIN_NUM_THREADS", "MKL_DEBUG_CPU_TYPE", "MKL_ENABLE_INSTRUCTIONS", "OMP_DYNAMIC",
                 "KMP_AFFINITY", "BLAS_VERSION", "LAPACK_VERSION", "LD_LIBRARY_PATH", "LD_PRELOAD", "MATLABPATH",
                 "MATLAB_PREFDIR", "PATH", "HOME", "TMPDIR", "LANG", "LC_ALL"]
        self.assertEqual(len(names), 34)
        for version in self.versions:
            with self.subTest(version=version):
                spec = importlib.util.spec_from_file_location("pair_gate", ONLINE / DIRS[version] / "pair_gate.py")
                pair_gate = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(pair_gate)
                self.assertEqual(list(pair_gate.ENVIRONMENT), names)

    def test_the_job_must_be_the_same_for_both_runs(self):
        for label, begin in (
                ("commit", dict(env={"GITHUB_SHA": "d" * 40})), ("run", dict(env={"GITHUB_RUN_ID": "12"})),
                ("environment", dict(env={"MKL_CBWR": "AUTO"})), ("variable", dict(env={"MKL_DYNAMIC": "1"})),
                ("replica", dict(replica="4")), ("os", dict(os_label="ubuntu-22.04"))):
            with self.subTest(label=label):
                job = self.job()
                self.ok(job.begin_clean())
                job.run_clean()
                self.ok(job.begin_probed(**begin))
                job.run_probed()
                self.ok(job.reopen())
                self.not_ok(job.finish(), "the two runs' records differ")

    def test_the_start_records_must_be_one_boot_and_their_own_runs(self):
        def change(key, value):
            def edit(job):
                path = job.pair / "probed_begin.json"
                path.write_text(json.dumps(dict(json.loads(path.read_text()), **{key: value})))
            return edit
        self.refused("the two runs' records differ: boot_id", change("boot_id", "other"))
        self.refused("the two runs' records differ: extra", change("extra", 1))
        self.refused("the start records' roles", change("role", "clean"))

    def test_different_cpu_records_are_refused(self):
        job = self.job()
        self.ok(job.begin_clean())
        job.run_clean()
        job.lscpu(flags="avx512f")
        self.ok(job.begin_probed())
        job.run_probed()
        self.ok(job.reopen())
        self.not_ok(job.finish(), "the two runs' records differ: cpu")
        other = LSCPU.format(model=MODEL, mhz=1, flags="avx512f")
        self.refused("provenance: lscpu", probed={"provenance": {"lscpu": other}})
        other = LSCPU.format(model="AMD EPYC 9V45 96-Core Processor", mhz=1, flags="avx2")
        self.refused("CPU model", clean={"provenance": {"lscpu": other}}, probed={"provenance": {"lscpu": other}})

    def test_the_files_must_not_change_between_the_runs(self):
        for name in ("README.md", "input/inputs.bin"):
            with self.subTest(name=name):
                job = self.job()
                self.ok(job.begin_clean())
                job.run_clean()
                (job.suite / name).write_text("changed")
                self.ok(job.begin_probed())
                job.run_probed()
                self.ok(job.reopen())
                self.not_ok(job.finish(), "the two runs' records differ")
        job = self.job()
        self.ok(job.begin_clean())
        job.run_clean()
        (job.root / "bin" / "glnxa64" / "mkl.so").write_text("changed")
        self.ok(job.begin_probed())
        job.run_probed()
        self.ok(job.reopen())
        self.not_ok(job.finish(), "the two runs' records differ: matlab_sha256")
        self.refused("changed during the runs", lambda j: (j.suite / "README.md").write_text("changed"))
        self.refused("changed during the runs", lambda j: (j.suite / "new.m").write_text("function new\nend\n"))

    def test_the_job_record_must_open_both_cpu_records(self):
        for run in ("clean", "out"):
            with self.subTest(run=run):
                job = self.job()
                self.ok(job.begin_clean())
                job.run_clean()
                if run == "clean":
                    text = (job.clean / "original_cpu.txt").read_text()
                    (job.clean / "original_cpu.txt").write_text(text.replace("Replica=3", "Replica=4"))
                self.ok(job.begin_probed())
                job.run_probed()
                if run == "out":
                    text = (job.out / "original_cpu.txt").read_text()
                    (job.out / "original_cpu.txt").write_text(text.replace("Replica=3", "Replica=4"))
                self.ok(job.reopen())
                self.not_ok(job.finish(), "job record")

    def test_the_clean_entry_record_is_exact(self):
        for old, new in (("MATLAB initial MKL_NUM_THREADS=1", "MATLAB initial MKL_NUM_THREADS=2"),
                         ("MATLAB current OMP_NUM_THREADS=1", "MATLAB current OMP_NUM_THREADS="),
                         ("MATLAB current MKL_CBWR=COMPATIBLE", "MATLAB current MKL_CBWR=AUTO"),
                         ("MATLAB argv -singleCompThread count=1", "MATLAB argv -singleCompThread count=2"),
                         ("MATLAB entry maxNumCompThreads=1", "MATLAB entry maxNumCompThreads=2"),
                         ("MATLAB current MKL_NUM_THREADS=\n", "")):
            with self.subTest(new=new):
                job = self.job()
                self.ok(job.begin_clean())
                job.run_clean()
                text = (job.clean / "original_cpu.txt").read_text()
                self.assertEqual(text.count(old), 1)
                (job.clean / "original_cpu.txt").write_text(text.replace(old, new))
                self.ok(job.begin_probed())
                job.run_probed()
                self.ok(job.reopen())
                self.not_ok(job.finish(), "clean run's MATLAB entry record")

    def test_provenance_must_match_and_name_this_job(self):
        for key, value in (("run_id", "12"), ("public_commit", "d" * 40), ("cases", 1), ("release", "x"),
                           ("final_threads", 2), ("job_os", "ubuntu-22.04"), ("extra", 1),
                           ("lapack", None), ("blas", None)):
            for role in ("clean", "probed"):
                with self.subTest(key=key, role=role):
                    self.refused("provenance", **{role: {"provenance": {key: value}}})
        for key, value in (("run_id", "12"), ("public_commit", "d" * 40), ("cases", 1), ("final_threads", 2),
                           ("release", "x")):
            with self.subTest(key=key, role="both"):
                self.refused("provenance", clean={"provenance": {key: value}}, probed={"provenance": {key: value}})
        self.refused("provenance", probed={"provenance": {"mkl_provider": None}})
        self.refused("provenance", clean={"provenance": {"mkl_provider": "/m/mkl.so"}})

    def test_argv_counts_must_be_right_and_equal(self):
        for flag, count in (("-singleCompThread", 0), ("-singleCompThread", 2), ("-batch", 2), ("-r", 1)):
            with self.subTest(flag=flag):
                self.refused("probed run: argv startup route", probed={"counts": {flag: count}})
                self.clean_refused("clean run: argv startup route", counts={flag: count})
        self.refused("argv counts differ", probed={"counts": {"-nodesktop": 1}})
        self.refused("probed run: release x", probed={"release": "x"})
        self.clean_refused("clean run: release x", release="x")
        self.clean_refused("clean run: receipt role is probed", receipt_role="probed")

    def test_a_malformed_receipt_is_refused(self):
        for old, new, message in (
                ("receipt\tv1\n", "receipt\tv2\n", "receipt role"), ("cmdline\tOK\n", "cmdline\tX\n", "argv cmdline"),
                ("receipt_end\n", "", "receipt rows"), ("other\t2\n", "other\t3\n", "argv arithmetic"),
                ("flag\t-nosplash\t0\n", "flag\t-x\t0\n", "argv flags"), ("other\t2\n", "other\t02\n", "argv numbers"),
                ("other\t2\n", "other\t2\t2\n", "receipt columns"), ("receipt_end\n", "x\ty\nreceipt_end\n", "receipt lists"),
                (" (MAT (LAB)) ", " MATLAB ", "process stat")):
            with self.subTest(new=new):
                def edit(job):
                    text = (job.out / "run_receipt.tsv").read_text()
                    self.assertEqual(text.count(old), 1)
                    (job.out / "run_receipt.tsv").write_text(text.replace(old, new))
                self.refused("probed run: " + message, edit)

    # --- nothing of the probes in the clean run -----------------------------------------------------------------------
    def test_probe_traces_in_the_clean_run_are_refused(self):
        for name in ("effective_warmup", "check_effective_mkl", "mkl_probe", "wrapper_target"):
            with self.subTest(name=name):
                self.refused("probe trace", clean={"loaded_m": ["clean_entry", name]})
                self.refused("probe trace", clean={"loaded_mex": [name]})
        for name in ("mkl_probe.mexa64", "wrapper_target.mexa64"):
            with self.subTest(name=name):
                self.refused("probe trace", clean={"mapped_mex": [name]})
        self.refused("probe folder", clean={"probe_dirs": "1"})
        self.refused("probe folder", clean={"on_path": "1"})
        # MATLAB's own functions and MEX files may be loaded, and the probed run's lists are record only
        job = self.whole(clean={"loaded_m": ["addpath", "mex", "run_receipt"], "mapped_mex": ["matlab_own.mexa64"]},
                         probed={"loaded_m": ["effective_warmup"], "mapped_mex": ["mkl_probe.mexa64"]})
        self.ok(job.finish())

    def test_the_probed_run_must_have_used_its_probe_folder(self):
        self.refused("probe folder", probed={"probe_dirs": "0"})
        self.refused("probe folder", probed={"on_path": "0"})

    # --- the warm-up and the verdict ----------------------------------------------------------------------------------
    def test_the_probed_warm_up_must_match(self):
        self.refused("WORD_EFFECT_OBSERVED: warm-up", lambda j: add_byte_flip(j.out / "warmup_after.bin"))
        self.refused("warmup_before.bin size", lambda j: [
            (j.out / f"warmup_{p}.bin").write_bytes(b"\x01" * (WARMUP_BYTES - 8)) for p in ("before", "after")])

    def test_a_warm_up_file_that_is_a_link_to_the_other_is_refused(self):
        def link(job):
            (job.out / "warmup_after.bin").unlink()
            os.link(job.out / "warmup_before.bin", job.out / "warmup_after.bin")
        self.refused("not a regular file of its own", link)

    def test_usage(self):
        job = self.job()
        self.not_ok(job.run("other"), "usage")
        self.not_ok(job.run("finish", "extra"), "usage")


class PairOptimizedTests(PairTests):
    optimize = True


if __name__ == "__main__":
    unittest.main()
