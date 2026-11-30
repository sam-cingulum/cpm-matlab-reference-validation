"""Synthetic end-to-end checks of gate B: hash_loaded.py, then verify_effective.py with its wrapper proof.

Run from anywhere:  python3 -I test_gate_b.py   and   python3 -I -O test_gate_b.py
Mock providers only: this never shows genuine MATLAB or genuine oneMKL behaviour. For each case a temporary
suite directory holds the real verify_effective.py and wrapper_target.py of the gammaln suite, and a copy of
hash_loaded.py rewritten for the temporary root and the mock provider's own pin (as test_hash_loaded.py does),
and the two production CLIs run in a subprocess, in the order of the workflow.
"""
import hashlib
import importlib.util
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True

TOOLS = pathlib.Path(__file__).resolve().parent
ONLINE = TOOLS.parent
SUITE = ONLINE / "gammaln_v1428_effective"
B_DIR = ONLINE / "effective_mkl_v1427_v1428"
FLAGS = ["-singleCompThread", "-batch", "-r", "-nodesktop", "-nosplash", "-noAppIcon",
         "-nojvm", "-nodisplay", "-logfile", "-sd", "-useStartupFolderPref", "-softwareopengl"]
BACKEND = ("dgemm_", "ddot_", "dgeqrf_", "dpotrf_")
WRAPPER_OF = {"dgemm_": "libmwblas.so", "ddot_": "libmwblas.so", "dgeqrf_": "libmwlapack.so", "dpotrf_": "libmwlapack.so"}
WARMUP_BYTES = 8 * 42085
HOP_BYTES = "488b0520000000ff20" + "0" * 14      # mov GOT(<name>vector)(%rip),%rax; jmp *(%rax)
assert len(HOP_BYTES) == 32


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


probe_cases = load("gate_b_probe_cases", B_DIR / "probe_cases.py")


class Fixture:
    """One mock job: a MATLAB root, the probe phases, the wrapper phases and the generated evidence files."""

    def __init__(self, base, optimize):
        self.optimize = optimize
        self.root = base / "matlab"
        self.g = self.root / "bin" / "glnxa64"
        self.g.mkdir(parents=True)
        self.provider = self.g / "mkl.so"
        self.provider.write_bytes(b"synthetic provider")
        self.other = self.g / "libmkl_other.so"
        self.other.write_bytes(b"other synthetic provider")
        for name in ("libmwblas.so", "libmwlapack.so"):
            (self.g / name).write_bytes(name.encode())
        self.out = base / "out"
        self.out.mkdir()
        self.suite = base / "suite"
        self.suite.mkdir()
        for name in ("verify_effective.py", "wrapper_target.py"):
            (self.suite / name).write_bytes((SUITE / name).read_bytes())
        source = (SUITE / "hash_loaded.py").read_text().replace("/opt/hostedtoolcache/MATLAB", str(self.root))
        data = self.provider.read_bytes()
        for pattern, value in ((r'PIN_SHA256 = "[0-9a-f]{64}"', f'PIN_SHA256 = "{hashlib.sha256(data).hexdigest()}"'),
                               (r"PIN_SIZE = [0-9]+", f"PIN_SIZE = {len(data)}")):
            source, count = re.subn(pattern, value, source)
            assert count == 1
        (self.suite / "hash_loaded.py").write_text(source)

    def identity(self, path):
        st = pathlib.Path(path).stat()
        return st.st_dev, st.st_ino, st.st_size

    def digest(self, path):
        data = pathlib.Path(path).read_bytes()
        return hashlib.sha256(data).hexdigest(), len(data)

    def wrapper(self, name):
        return str(self.g / WRAPPER_OF[name])

    def phases(self, glob="wrappers", before=None, after=None):
        """Write both probe phases from the shared good fixture; glob: unresolved or the real wrapper owners."""
        good = probe_cases.build(self.provider, self.other, self.root.parent / "outside", self.root,
                                 self.identity, self.digest)["good"]
        for phase, rows, edit in (("before", good[0], before), ("after", good[1], after)):
            rows = list(rows)
            if glob == "wrappers":
                rows = [f"backend\tglobal\t{r.split(chr(9))[2]}\t{self.wrapper(r.split(chr(9))[2])}\tr-xp"
                        if r.startswith("backend\tglobal\t") else r for r in rows]
            rows = edit(rows) if edit else rows
            (self.out / f"mkl_{phase}.tsv").write_text(probe_cases.text(rows))

    def wrapper_phase(self, phase, mutate=None):
        pid, pino, psize = self.identity(self.provider)
        rows = ["wrapper_target\tv1", f"provider\t-\t{self.provider}\t{pid}\t{pino}\t{psize}"]
        for name in BACKEND:
            lib = self.wrapper(name)
            wid, wino, wsize = self.identity(lib)
            rows += [f"wrapper\t{name}\t{lib}\t{wid}\t{wino}\t{wsize}",
                     f"entry\t{name}\t{lib}\te339\tr-xp",
                     f"hop\t{name}\t0\tmov_rax_jmp_deref\t{lib}\te339\t{HOP_BYTES}",
                     f"slot\t{name}\t0\t{lib}\t20160", f"vector\t{name}\t0\t{lib}\t21648\town",
                     f"target\t{name}\tprovider\t{self.provider}\t100\tr-xp\t{name}",
                     f"export\t{name}\t{self.provider}\t100"]
        rows.append("wrapper_target_end")
        rows = mutate(rows) if mutate else rows
        (self.out / f"wrapper_{phase}.tsv").write_text("".join(r + "\n" for r in rows))

    def census(self, counts=None, batch="MATCH"):
        counts = {f: 0 for f in FLAGS} | {"-singleCompThread": 1, "-batch": 1} | (counts or {})
        other = 2
        rows = ["cmdline\tOK", f"argc\t{sum(counts.values()) + other + 1}"]
        rows += [f"flag\t{f}\t{counts[f]}" for f in FLAGS] + [f"other\t{other}", f"batch_command\t{batch}"]
        (self.out / "argv_census.tsv").write_text("\n".join(rows) + "\n")

    def cpu(self, model="AMD EPYC 7763 64-Core Processor", current_mkl="", drop=None, change=None, extra=()):
        lines = ["Genuine original GitHub run=1", "Workflow pre-action MKL_NUM_THREADS=1",
                 "Workflow pre-action OMP_NUM_THREADS=1", "Workflow pre-action MKL_CBWR=COMPATIBLE"]
        for key, value in (("MKL_NUM_THREADS", "1"), ("OMP_NUM_THREADS", "1"), ("MKL_CBWR", "COMPATIBLE")):
            lines.append(f"MATLAB initial {key}={value}")
            lines.append(f"MATLAB current {key}={current_mkl if key == 'MKL_NUM_THREADS' else value}")
        lines += ["MATLAB entry maxNumCompThreads=1", "MATLAB entry argv -singleCompThread count=1",
                  "MATLAB entry argv -batch count=1", "MATLAB entry argv -r count=0",
                  "MATLAB entry argv -batch command=MATCH", "Architecture:  x86_64",
                  f"Model name:            {model}", "BIOS Model name:  something else", *extra]
        lines = [line for line in lines if line != drop]
        if change:
            lines = [change[1] if line == change[0] else line for line in lines]
        (self.out / "original_cpu.txt").write_text("\n".join(lines) + "\n")

    def warmups(self, before=b"\x01" * WARMUP_BYTES, after=None):
        (self.out / "warmup_before.bin").write_bytes(before)
        (self.out / "warmup_after.bin").write_bytes(before if after is None else after)

    def run(self, cmd, *args):
        flags = ["-I", "-O"] if self.optimize else ["-I"]
        env = dict(os.environ, MKL_CBWR="COMPATIBLE")
        return subprocess.run([sys.executable, *flags, str(self.suite / cmd), str(self.out), *args], env=env,
                              capture_output=True, text=True)

    def derive(self):
        """hash_loaded.py, then wrapper_target.py (the workflow's order); returns their exit codes."""
        first = self.run("hash_loaded.py").returncode
        second = self.run("wrapper_target.py", str(self.root)).returncode if (self.out / "wrapper_before.tsv").exists() else None
        return first, second

    def verify(self, rule):
        return self.run("verify_effective.py", rule, str(self.root))

    def record_side_effects(self):
        """The job's last act (the workflow runs it only after every other check has passed)."""
        flags = ["-I", "-O"] if self.optimize else ["-I"]
        return subprocess.run([sys.executable, *flags, str(self.suite / "verify_effective.py"), "--side-effects",
                               str(self.out)], capture_output=True, text=True)

    def replace(self, name, old, new):
        """Replace the one occurrence of old in a generated file."""
        text = (self.out / name).read_text()
        assert text.count(old) == 1, (name, old, text.count(old))
        (self.out / name).write_text(text.replace(old, new))

    def standard(self, rule="WRAPPER_TO_PROVIDER", **kw):
        glob = "wrappers" if rule == "WRAPPER_TO_PROVIDER" else "unresolved"
        self.phases(glob=glob, **{k: kw.pop(k) for k in ("before", "after") if k in kw})
        self.census()
        self.cpu(**kw.pop("cpu", {}))
        self.warmups(**kw.pop("warmups", {}))
        if rule == "WRAPPER_TO_PROVIDER":
            self.wrapper_phase("before", kw.pop("wrapper_before", None))
            self.wrapper_phase("after", kw.pop("wrapper_after", None))
        self.derive()


class GateBTests(unittest.TestCase):
    optimize = False

    def fixture(self, temporary):
        return Fixture(pathlib.Path(temporary).resolve(), self.optimize)

    def refused(self, message, rule="WRAPPER_TO_PROVIDER", edit=None, **kw):
        with tempfile.TemporaryDirectory() as temporary:
            fx = self.fixture(temporary)
            fx.standard(rule, **kw)
            if edit:
                edit(fx)
            # N3: whatever refuses, the verdict file must not be there, not even one left over from before.
            (fx.out / "side_effects.txt").write_text("NO_OBSERVED_WORD_EFFECT\n")
            result = fx.verify(rule)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertIn("EFFECTIVE_GATE_REFUSED", result.stderr)
            self.assertIn(message, result.stderr)
            self.assertFalse((fx.out / "side_effects.txt").exists(), f"side_effects.txt exists after: {message}")

    def accepted(self, rule="WRAPPER_TO_PROVIDER", edit=None, **kw):
        with tempfile.TemporaryDirectory() as temporary:
            fx = self.fixture(temporary)
            fx.standard(rule, **kw)
            if edit:
                edit(fx)
            result = fx.verify(rule)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_owns_all_passes_and_side_effects_are_written_last(self):
        with tempfile.TemporaryDirectory() as temporary:
            fx = self.fixture(temporary)
            fx.standard("OWNS_ALL")
            result = fx.verify("OWNS_ALL")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("EFFECTIVE_GATE_PASS", result.stdout)
            self.assertIn("cpu=AMD EPYC 7763 64-Core Processor", result.stdout)
            self.assertFalse((fx.out / "side_effects.txt").exists(), "verify must not write the verdict file")
            self.assertFalse((fx.out / "backend_wrappers.tsv").exists())
            result = fx.record_side_effects()
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual((fx.out / "side_effects.txt").read_text(), "NO_OBSERVED_WORD_EFFECT\n")

    def test_wrapper_rule_passes_only_with_the_proven_target(self):
        with tempfile.TemporaryDirectory() as temporary:
            fx = self.fixture(temporary)
            fx.standard()
            self.assertTrue((fx.out / "wrapper_target.txt").read_text().startswith("WRAPPER_TARGETS_PROVIDER | "))
            result = fx.verify("WRAPPER_TO_PROVIDER")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("rule=WRAPPER_TO_PROVIDER", result.stdout)
            recorded = (fx.out / "backend_wrappers.tsv").read_text().splitlines()
            self.assertEqual([line.split("\t")[0] for line in recorded],
                             [str(fx.g / "libmwblas.so"), str(fx.g / "libmwlapack.so")])

    def test_the_9v45_cpu_is_approved_too(self):
        with tempfile.TemporaryDirectory() as temporary:
            fx = self.fixture(temporary)
            fx.standard(cpu={"model": "AMD EPYC 9V45 96-Core Processor"})
            self.assertEqual(fx.verify("WRAPPER_TO_PROVIDER").returncode, 0)

    def test_unapproved_or_ambiguous_cpu_is_refused(self):
        for model in ("AMD EPYC 9V74 80-Core Processor", "Intel(R) Xeon(R) Platinum 8370C CPU @ 2.80GHz",
                      "AMD EPYC 7763x", "AMD EPYC 77630 64-Core Processor", "xAMD EPYC 7763 64-Core Processor"):
            with self.subTest(model=model):
                self.refused("CPU model is not an approved", cpu={"model": model})
        self.refused("CPU model is not an approved", cpu={"extra": ("Model name:   AMD EPYC 7763 64-Core Processor",)})

    def test_current_mkl_num_threads_is_record_only(self):
        for value in ("", "1", "4", "<empty>"):
            with self.subTest(value=value):
                with tempfile.TemporaryDirectory() as temporary:
                    fx = self.fixture(temporary)
                    fx.standard(cpu={"current_mkl": value})
                    self.assertEqual(fx.verify("WRAPPER_TO_PROVIDER").returncode, 0)
        self.refused("current MKL_NUM_THREADS record", cpu={"drop": "MATLAB current MKL_NUM_THREADS="})
        self.refused("current MKL_NUM_THREADS record", cpu={"extra": ("MATLAB current MKL_NUM_THREADS=1",)})

    def test_other_controls_stay_exact(self):
        self.refused("MATLAB initial MKL_NUM_THREADS", cpu={"change": ("MATLAB initial MKL_NUM_THREADS=1",
                                                                      "MATLAB initial MKL_NUM_THREADS=2")})
        self.refused("MATLAB current OMP_NUM_THREADS", cpu={"change": ("MATLAB current OMP_NUM_THREADS=1",
                                                                      "MATLAB current OMP_NUM_THREADS=")})
        self.refused("MATLAB current MKL_CBWR", cpu={"change": ("MATLAB current MKL_CBWR=COMPATIBLE",
                                                               "MATLAB current MKL_CBWR=AUTO")})
        self.refused("Workflow pre-action MKL_CBWR", cpu={"drop": "Workflow pre-action MKL_CBWR=COMPATIBLE"})
        self.refused("MATLAB entry maxNumCompThreads=", cpu={"change": ("MATLAB entry maxNumCompThreads=1",
                                                                       "MATLAB entry maxNumCompThreads=2")})

    def test_wrong_argv_counts_are_refused(self):
        # One -singleCompThread, one -batch and no -r, in the census and again in original_cpu.txt.
        for flag, good, wrong in (("-singleCompThread", 1, 0), ("-singleCompThread", 1, 2), ("-batch", 1, 0),
                                  ("-batch", 1, 2), ("-r", 0, 1), ("-r", 0, 2)):
            with self.subTest(flag=flag, count=wrong):
                self.refused("argv startup route", edit=lambda fx, f=flag, n=wrong: fx.census(counts={f: n}))
                prefix = f"MATLAB entry argv {flag} count="
                self.refused(prefix, cpu={"change": (f"{prefix}{good}", f"{prefix}{wrong}")})

    def test_the_batch_command_form_is_record_only(self):
        # Lead decision (S1): no genuine run has shown MATLAB's own unredacted token after -batch, so no form refuses.
        # The two records are still there exactly once each.
        prefix = "MATLAB entry argv -batch command="
        for form in ("MATCH", "MISMATCH", "ABSENT", "AMBIGUOUS"):
            with self.subTest(form=form):
                self.accepted(edit=lambda fx, f=form: fx.census(batch=f), cpu={"change": (prefix + "MATCH", prefix + form)})
                self.refused("argv startup route", edit=lambda fx, f=form: fx.census(counts={"-r": 1}, batch=f))
                self.refused("argv startup route", edit=lambda fx, f=form: fx.census(counts={"-batch": 2}, batch=f))
        self.refused("argv rows", edit=lambda fx: fx.replace("argv_census.tsv", "batch_command\tMATCH\n", ""))
        self.refused("argv columns", edit=lambda fx: fx.replace("argv_census.tsv", "batch_command\tMATCH\n",
                                                                "batch_command\tMATCH\textra\n"))
        self.refused("-batch command record", cpu={"drop": prefix + "MATCH"})
        self.refused("-batch command record", cpu={"extra": (prefix + "MISMATCH",)})

    def test_the_census_must_be_whole(self):
        for label, message, old, new in (
                ("unreadable command line", "argv cmdline", "cmdline\tOK\n", "cmdline\tMALFORMED\n"),
                ("another flag", "argv flags", "flag\t-nosplash\t0\n", "flag\t-nosplash2\t0\n"),
                ("flags in another order", "argv flags", "flag\t-nodesktop\t0\nflag\t-nosplash\t0\n",
                 "flag\t-nosplash\t0\nflag\t-nodesktop\t0\n"),
                ("one argument too many", "argv arithmetic", "argc\t5\n", "argc\t6\n"),
                ("one argument too few", "argv arithmetic", "argc\t5\n", "argc\t4\n"),
                ("no other argument", "argv arithmetic", "argc\t5\n", "argc\t3\n")):
            with self.subTest(label=label):
                def edit(fx):
                    fx.replace("argv_census.tsv", old, new)
                    if label == "no other argument":
                        fx.replace("argv_census.tsv", "other\t2\n", "other\t0\n")
                self.refused(message, edit=edit)

    def test_entry_points_must_be_executable_code(self):
        for scope, name, message in (("provider", "ddot_", "provider-handle ddot_ owned by"),
                                     ("global", "dgeqrf_", "global dgeqrf_ owned by")):
            for perms in ("rw-p", "r--p", "rwxp"):
                with self.subTest(scope=scope, perms=perms):
                    edit = lambda rows: [r.replace("\tr-xp", "\t" + perms) if r.startswith(f"backend\t{scope}\t{name}\t") else r
                                         for r in rows]
                    self.refused(message, before=edit, after=edit)

    def test_the_proof_must_name_this_provider(self):
        # The reader's own line, changed in one place, as if wrapper_target.py had judged another provider. The file
        # says the same, so only the head check can refuse it.
        def other(position):
            def edit(fx):
                provider, (dev, inode, size) = str(fx.provider), fx.identity(fx.provider)
                old = (f" {provider} ", f" {dev}:", f":{inode} ", f" size={size} ",
                       f" sha256={fx.digest(fx.provider)[0]} ")[position]
                new = (f" {provider}2 ", f" {dev + 1}:", f":{inode + 1} ", f" size={size + 1} ", f" sha256={'0' * 64} ")[position]
                fx.replace("wrapper_target.txt", old, new)
                path = fx.suite / "wrapper_target.py"
                path.write_text(path.read_text().replace("\nif __name__ ==", "\n_compute = compute\n\n\n"
                                "def compute(out, root):\n"
                                f"    return _compute(out, root).replace({old!r}, {new!r}, 1)\n\n\nif __name__ ==", 1))
            return edit
        for position, label in enumerate(("path", "device", "inode", "size", "sha256")):
            with self.subTest(label=label):
                self.refused("WRAPPER_TARGET_UNPROVEN or not this provider", edit=other(position))

    def test_rules(self):
        with tempfile.TemporaryDirectory() as temporary:
            fx = self.fixture(temporary)
            fx.standard()
            self.assertIn("UNDECIDED", fx.verify("UNDECIDED").stderr)
            self.assertIn("unknown backend rule", fx.verify("owns_all").stderr)

    def test_owns_all_refuses_a_global_wrapper(self):
        with tempfile.TemporaryDirectory() as temporary:
            fx = self.fixture(temporary)
            fx.standard("WRAPPER_TO_PROVIDER")
            self.assertEqual(fx.verify("OWNS_ALL").returncode, 1)
            self.assertIn("backend not owned by the provider", fx.verify("OWNS_ALL").stderr)

    def test_profile_and_thread_failures_refuse(self):
        for label, old, new in (
                ("CBWR COMPATIBLE after", "query\tMKL_CBWR_Get:ALL\t2\t", "query\tMKL_CBWR_Get:ALL\t3\t"),
                ("CBWR branch off", "query\tMKL_CBWR_Get:BRANCH\t2\t", "query\tMKL_CBWR_Get:BRANCH\t1\t"),
                ("two LAPACK threads", "query\tmkl_serv_domain_get_max_threads:LAPACK\t1\t",
                 "query\tmkl_serv_domain_get_max_threads:LAPACK\t2\t"),
                ("two global threads", "query\tmkl_serv_get_max_threads\t1\t", "query\tmkl_serv_get_max_threads\t2\t"),
                ("dynamic flag changes", "query\tmkl_serv_get_dynamic\t1\t", "query\tmkl_serv_get_dynamic\t0\t")):
            with self.subTest(label=label):
                mutate = lambda rows, o=old, n=new: [r.replace(o, n, 1) if r.startswith(o) else r for r in rows]
                self.refused("EFFECTIVE_PROFILE_MATCH", after=mutate)
                # the same phases with a forged "match" verdict file: the verifier derives the verdict itself
                self.refused("effective_profile.txt is not what the phases derive", after=mutate,
                             edit=lambda fx: (fx.out / "effective_profile.txt").write_text("EFFECTIVE_PROFILE_MATCH\n"))

    def test_unqualified_provider_is_refused(self):
        with tempfile.TemporaryDirectory() as temporary:
            fx = self.fixture(temporary)
            fx.standard()
            rows = (fx.out / "mkl_after.tsv").read_text().replace("query\tMKL_CBWR_Get:ALL", "query_unavailable\tMKL_CBWR_Get:ALL")
            (fx.out / "mkl_after.tsv").write_text(rows)
            first = fx.run("hash_loaded.py").returncode
            self.assertEqual(first, 1)
            result = fx.verify("WRAPPER_TO_PROVIDER")
            self.assertEqual(result.returncode, 1)
            self.assertIn("provider_qualification.txt", result.stderr)

    def test_side_effects_are_part_of_the_pass(self):
        flipped = b"\x01" * (WARMUP_BYTES - 1) + b"\x02"
        self.refused("WORD_EFFECT_OBSERVED", warmups={"after": flipped})
        self.refused("warmup_before.bin size", warmups={"before": b"\x01" * (WARMUP_BYTES - 8), "after": b"\x01" * (WARMUP_BYTES - 8)})
        self.refused("warmup_before.bin size", warmups={"before": b"", "after": b""})
        with tempfile.TemporaryDirectory() as temporary:
            fx = self.fixture(temporary)
            fx.standard()
            (fx.out / "side_effects.txt").write_text("stale\n")
            self.assertEqual(fx.verify("WRAPPER_TO_PROVIDER").returncode, 0)
            self.assertFalse((fx.out / "side_effects.txt").exists())
            good = (fx.out / "warmup_after.bin").read_bytes()
            (fx.out / "warmup_after.bin").unlink()
            self.assertEqual(fx.verify("WRAPPER_TO_PROVIDER").returncode, 1)
            (fx.out / "warmup_after.bin").write_bytes(good)
            self.assertEqual(fx.record_side_effects().returncode, 0)
            self.assertEqual((fx.out / "side_effects.txt").read_text(), "NO_OBSERVED_WORD_EFFECT\n")

    def test_recording_side_effects_makes_the_same_check_again(self):
        for after in (b"\x01" * (WARMUP_BYTES - 1) + b"\x02", b"\x01" * (WARMUP_BYTES - 8)):
            with self.subTest(size=len(after)), tempfile.TemporaryDirectory() as temporary:
                fx = self.fixture(temporary)
                fx.warmups(after=after)
                result = fx.record_side_effects()
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn("EFFECTIVE_GATE_REFUSED: WORD_EFFECT_OBSERVED", result.stderr)
                self.assertFalse((fx.out / "side_effects.txt").exists())

    def test_wrapper_rule_needs_the_wrapper_proof(self):
        def drop_target(fx):
            (fx.out / "wrapper_target.txt").unlink()
        self.refused("wrapper_target.txt", edit=drop_target)

        def forge(fx):
            (fx.out / "wrapper_target.txt").write_text((fx.out / "wrapper_target.txt").read_text().replace("dgemm_=", "dgemm_=forged"))
        self.refused("wrapper_target.txt is not what wrapper_target.py derives", edit=forge)

        def forge_unproven(fx):
            (fx.out / "wrapper_target.txt").write_text("WRAPPER_TARGET_UNPROVEN: forged\n")
        self.refused("wrapper_target.txt is not what wrapper_target.py derives", edit=forge_unproven)

    def test_unproven_targets_are_refused_with_the_reason(self):
        for status in ("null_vector", "unfilled_vector", "null_slot", "unmapped_vector", "undecoded", "lazy_unbound"):
            with self.subTest(status=status):
                self.refused(f"dgemm_ ends {status}", wrapper_before=lambda rows, s=status: [
                    f"target\tdgemm_\t{s}\t/x\t0" if r.startswith("target\tdgemm_\t") else r for r in rows])

    def test_wrapper_chain_must_not_change_across_phases(self):
        self.refused("dispatch chain changed across phases: dgemm_ (export)", wrapper_after=lambda rows: [
            r.rsplit("\t", 1)[0] + "\t101" if r.startswith("export\tdgemm_") else r for r in rows])
        self.refused("dispatch chain changed across phases: ddot_ (slots)", wrapper_after=lambda rows: [
            r.rsplit("\t", 1)[0] + "\t20168" if r.startswith("slot\tddot_") else r for r in rows])

    def test_a_vector_outside_its_wrapper_is_refused(self):
        moved = lambda rows: [r.replace("libmwblas.so", "libmwlapack.so") if r.startswith("vector\tdgemm_") else r
                              for r in rows]
        self.refused("dgemm_ vector is not in its wrapper", wrapper_before=moved, wrapper_after=moved)

    def test_wrapper_identity_must_match_the_file_on_disk(self):
        self.refused("identity differs from the file on disk", wrapper_before=lambda rows: [
            r.rsplit("\t", 1)[0] + "\t999999" if r.startswith("wrapper\tdgemm_") else r for r in rows],
            wrapper_after=lambda rows: [r.rsplit("\t", 1)[0] + "\t999999" if r.startswith("wrapper\tdgemm_") else r for r in rows])

    def test_global_entry_must_be_the_wrapper(self):
        with tempfile.TemporaryDirectory() as temporary:
            fx = self.fixture(temporary)
            fx.standard()
            fx.phases(glob="unresolved")
            fx.derive()
            result = fx.verify("WRAPPER_TO_PROVIDER")
            self.assertEqual(result.returncode, 1)
            self.assertIn("global dgemm_ owned by unresolved", result.stderr)
        # the wrong wrapper library for dgeqrf_, in both phases
        wrong = lambda rows: [r.replace("libmwlapack.so", "libmwblas.so") if r.startswith("backend\tglobal\tdgeqrf_") else r
                              for r in rows]
        self.refused("global dgeqrf_ owned by", before=wrong, after=wrong)
        # the after phase alone has a different wrapper owner
        swapped = lambda rows: [r.replace("libmwblas.so", "libmwlapack.so") if r.startswith("backend\tglobal\tdgemm_") else r
                                for r in rows]
        self.refused("backend owners changed across phases", after=swapped)
        # a provider-handle entry point outside the qualified provider
        moved = lambda rows: [r.replace("mkl.so", "libmkl_other.so") if r.startswith("backend\tprovider\tddot_") else r
                              for r in rows]
        self.refused("provider-handle ddot_ owned by", before=moved, after=moved)

    def test_derived_files_are_recomputed_not_trusted(self):
        for name, text, message in (
                ("effective_records.txt", "cbwr_raw\tbefore\tMKL_CBWR_Get:ALL\t2\tAUTO\t/x\n", "effective_records.txt is not"),
                ("backend_ownership.txt", "BACKEND_PROVIDER_OWNS_ALL | provider dgemm_=/x\n", "backend_ownership.txt is not"),
                ("loaded_library_hashes.tsv", "0" * 64 + "\t/x\n", "library hash listing"),
                ("loaded_library_hash_scope.txt", "ANYTHING\n", "loaded_library_hash_scope.txt is not"),
                ("effective_profile.txt", "EFFECTIVE_PROFILE_MISMATCH: x\n", "effective_profile.txt is not"),
                ("provider_qualification.txt", "UNQUALIFIED_PROVIDER_EVIDENCE\n", "provider_qualification.txt is not")):
            with self.subTest(name=name):
                self.refused(message, edit=lambda fx, n=name, t=text: (fx.out / n).write_text(t))

    def test_generated_bytes_exact(self):
        # Every file the verifier reads is generated by this suite and is read as its exact bytes. Each edit is
        # made after hash_loaded.py has run, so the verifier's own reading is what is tested.
        names = ("provider_qualification.txt", "provider_qualification_error.txt", "effective_profile.txt",
                 "mkl_before.tsv", "mkl_after.tsv", "argv_census.tsv", "original_cpu.txt", "backend_ownership.txt",
                 "effective_records.txt", "loaded_library_hashes.tsv", "loaded_library_hash_scope.txt",
                 "wrapper_before.tsv", "wrapper_after.tsv", "wrapper_target.txt")

        def variants(raw):
            if not raw:
                return {"LF": b"\n", "CRLF": b"\r\n", "CR": b"\r", "bad UTF-8": b"\xff"}
            out = {"CRLF": raw.replace(b"\n", b"\r\n"), "CR": raw.replace(b"\n", b"\r"),
                   "CR before final LF": raw[:-1] + b"\r\n", "no final LF": raw[:-1], "bad UTF-8": raw + b"\xff\n",
                   "CR inside an unchecked line": raw + b"unchecked\rline\n"}
            if raw.count(b"\n") > 1:
                for kind, sep in (("VT", b"\x0b"), ("NEL", b"\xc2\x85"), ("U+2028", b"\xe2\x80\xa8")):
                    out[kind + " joins lines"] = raw.replace(b"\n", sep, 1)
            return out
        with tempfile.TemporaryDirectory() as temporary:
            fx = self.fixture(temporary)
            fx.standard()
            self.assertEqual(fx.verify("WRAPPER_TO_PROVIDER").returncode, 0)
            for name in names:
                good = (fx.out / name).read_bytes()
                for kind, changed in variants(good).items():
                    with self.subTest(name=name, kind=kind):
                        self.assertNotEqual(changed, good)
                        (fx.out / name).write_bytes(changed)
                        result = fx.verify("WRAPPER_TO_PROVIDER")
                        self.assertEqual(result.returncode, 1, (name, kind, result.stdout))
                        self.assertIn("EFFECTIVE_GATE_REFUSED", result.stderr)
                (fx.out / name).write_bytes(good)


class GateBOptimizedTests(GateBTests):
    optimize = True


class VendoredCopyTests(unittest.TestCase):
    """The pinned bytes: vendored files are byte copies of their sources, and the two suites agree."""
    SUITES = ("gammaln_v1428_effective", "mixed_regress_v1427_effective")

    def test_step_b_files_are_byte_copies_of_main(self):
        for suite in self.SUITES:
            for name in ("hash_loaded.py", "mkl_probe.c", "wrapper_static.sh"):
                self.assertEqual((ONLINE / suite / name).read_bytes(), (B_DIR / name).read_bytes(), (suite, name))

    def test_wrapper_target_files_are_byte_copies_of_the_add_on(self):
        for suite in self.SUITES:
            for name in ("wrapper_target.c", "wrapper_target.py"):
                self.assertEqual((ONLINE / suite / name).read_bytes(), (ONLINE / "wrapper_target_v1" / name).read_bytes(),
                                 (suite, name))

    def test_common_suite_files_are_equal(self):
        for name in ("capture_entry.m", "check_effective_mkl.m", "effective_warmup.m", "verify_effective.py"):
            self.assertEqual((ONLINE / self.SUITES[0] / name).read_bytes(), (ONLINE / self.SUITES[1] / name).read_bytes(), name)

    def test_frozen_inputs_are_unchanged_from_the_registered_suites(self):
        for suite, old in (("gammaln_v1428_effective", "gammaln_v1428"), ("mixed_regress_v1427_effective", "mixed_regress_v1427")):
            for name in ("make_inputs.py", "input_sha256.txt"):
                self.assertEqual((ONLINE / suite / name).read_bytes(), (ONLINE / old / name).read_bytes(), (suite, name))


if __name__ == "__main__":
    unittest.main()
