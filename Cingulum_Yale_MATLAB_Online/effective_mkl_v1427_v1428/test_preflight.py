"""No-MATLAB ABI preflight: standalone build of mkl_probe.c, preflight.sh and preflight_check.py.

Mock providers stand in for MATLAB's mkl.so (genuine MATLAB's file is only reachable in the job).
They answer from the environment the way MKL does (MKL_NUM_THREADS, MKL_CBWR), so a wrong ABI,
a constant answer, a crash or a dlopen failure each show up as a refusal. Needs a C compiler,
binutils (objdump, ldd) and TMPDIR on a filesystem where stat and /proc/self/maps agree on the
device (tmpfs, ext4): see test_probe_abi.py.
"""
import hashlib
import os
import pathlib
import re
import shutil
import subprocess
import tempfile
import unittest

import yaml

import preflight_check as pc
import test_probe_abi as tpa
from test_hash_loaded import stage_validator

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[1]

ENV_THREADS = """#include <stdlib.h>
static int nt(void){const char*e=getenv("MKL_NUM_THREADS");return e?atoi(e):4;}
int mkl_serv_get_max_threads(void){return nt();}
int mkl_serv_domain_get_max_threads(int d){return d==1||d==5?nt():9;}
int mkl_serv_get_dynamic(void){return 1;}
"""
# MKL_CBWR_Get reads the option by value; AUTO = 2, COMPATIBLE = 3, unset = BRANCH_OFF = 1.
ENV_CBWR = """#include <stdlib.h>
#include <string.h>
int MKL_CBWR_Get(int o){const char*e=getenv("MKL_CBWR");
  int v=!e?1:!strcmp(e,"AUTO")?2:!strcmp(e,"COMPATIBLE")?3:10; return o==1||o==~0?v:-2;}
"""
GOOD = ENV_THREADS + tpa.VERSION_FN + ENV_CBWR + tpa.BACKEND
# A wrong ABI is a constant answer whatever the environment says.
CONSTANT_THREADS = GOOD.replace("static int nt(void){const char*e=getenv(\"MKL_NUM_THREADS\");return e?atoi(e):4;}",
                                "static int nt(void){return 1;}")
CONSTANT_CBWR = GOOD.replace('int v=!e?1:!strcmp(e,"AUTO")?2:!strcmp(e,"COMPATIBLE")?3:10;', "int v=2;(void)e;")
CRASH = GOOD.replace("int mkl_serv_get_dynamic(void){return 1;}", "int mkl_serv_get_dynamic(void){abort();}")
# BRANCH and ALL answer differently when wrong, so a swap of the two arguments in mkl_probe.c shows
# up in the name of the row that is refused.
BAD_ALL = GOOD.replace("return o==1||o==~0?v:-2;", "return o==1?v:o==~0?7:-2;")
BAD_BRANCH = GOOD.replace("return o==1||o==~0?v:-2;", "return o==~0?v:o==1?8:-2;")
HANG = GOOD.replace("int mkl_serv_get_dynamic(void){return 1;}", "int mkl_serv_get_dynamic(void){for(;;){}}")
BAD_DOMAIN = GOOD.replace("d==1||d==5?nt():9", "d==1?nt():9")


def tools_ready():
    return all(shutil.which(tool) for tool in ("cc", "objdump", "ldd", "timeout", "env", "bash"))


def fake_root(parent):
    root = pathlib.Path(parent) / "opt" / "MATLAB" / "R2026b"
    (root / "bin" / "glnxa64").mkdir(parents=True)
    (root / "sys" / "os" / "glnxa64").mkdir(parents=True)
    return root.resolve()


@unittest.skipUnless(tools_ready(), "cc, objdump and ldd needed")
class PreflightTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="mkl-preflight-")
        self.addCleanup(self.tmp.cleanup)
        self.base = pathlib.Path(self.tmp.name).resolve()
        tpa.require_matching_device_numbers(self.base)
        self.root = fake_root(self.base)
        self.out = self.base / "out"
        self.out.mkdir()

    def provider(self, code, libs=()):
        source = self.base / "mkl.c"
        source.write_text(code)
        target = self.root / "bin" / "glnxa64" / "mkl.so"
        tpa.compile_c(["-shared", "-fPIC", str(source), "-o", str(target), *libs])
        return target

    def script(self):
        """preflight.sh against the staged copy of the suite whose hash_loaded.py pins the mock."""
        suite = self.base / "suite"
        suite.mkdir(exist_ok=True)
        for name in ("mkl_probe.c", "preflight.sh", "preflight_check.py"):
            shutil.copy(HERE / name, suite / name)
        provider = self.root / "bin" / "glnxa64" / "mkl.so"
        staged = stage_validator(self.root, provider)
        shutil.copy(staged, suite / "hash_loaded.py")
        return suite / "preflight.sh"

    def run_script(self, code, **kw):
        self.provider(code, **kw)
        env = dict(os.environ, RUNNER_TEMP=str(self.base))
        return subprocess.run(["bash", str(self.script()), str(self.root), str(self.out)],
                              capture_output=True, text=True, env=env)

    def result(self):
        return (self.out / pc.RESULT).read_text()

    def test_good_provider_passes_and_records_everything(self):
        run = self.run_script(GOOD)
        self.assertEqual(run.returncode, 0, run.stderr + self.result())
        text = self.result()
        self.assertTrue(text.startswith(pc.OK + "\n"), text)
        self.assertIn("run\ta\tMKL_NUM_THREADS=1\tMKL_CBWR=AUTO\tthreads=1\tcbwr=2\tdynamic=1", text)
        self.assertIn("run\tb\tMKL_NUM_THREADS=2\tMKL_CBWR=COMPATIBLE\tthreads=2\tcbwr=3\tdynamic=1", text)
        for name in pc.RAW_FILES:
            self.assertTrue((self.out / name).stat().st_size > 0, name)
        env = (self.out / "preflight-env.txt").read_text()
        self.assertIn("LD_LIBRARY_PATH=" + f"{self.root}/bin/glnxa64:{self.root}/sys/os/glnxa64", env)
        self.assertIn("unset: LD_PRELOAD", env)
        objdump = (self.out / "preflight-objdump.txt").read_text()
        for symbol in ("mkl_serv_get_max_threads", "mkl_serv_domain_get_max_threads", "mkl_serv_get_dynamic",
                       "MKL_Get_Version_String", "MKL_CBWR_Get"):
            self.assertIn("## disassembly " + symbol, objdump)
            self.assertRegex(objdump, r"(?m)^[0-9a-f]+ +g +DF .* " + symbol + "$")
        self.assertIn("dlopen_ok\t" + str(self.root / "bin/glnxa64/mkl.so"), (self.out / "preflight-dlopen.txt").read_text())
        fields = pc.check_result(self.out)
        self.assertEqual(fields["result"], pc.OK)
        self.assertEqual(sorted(fields["files"]), sorted(pc.RAW_FILES))

    def test_a_single_process_never_started_matlab(self):
        text = (HERE / "preflight.sh").read_text()
        code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
        words = set(re.split(r"[\s;|&()`$<>=\"']+", code))
        self.assertFalse({"matlab", "matlab-batch", "mpm", "MATLAB"} & words)
        self.assertNotIn("matlab", code.lower().replace("matlab_root", "").replace("matlab's", ""))

    def refused(self, code, reason, **kw):
        run = self.run_script(code, **kw)
        self.assertNotEqual(run.returncode, 0, "preflight accepted a bad provider")
        self.assertTrue(self.result().startswith(pc.REFUSED), self.result())
        self.assertRegex(self.result() + run.stderr, reason)
        with self.assertRaises(ValueError):
            pc.check_result(self.out)

    def test_constant_thread_answer_is_refused(self):
        self.refused(CONSTANT_THREADS, r"run b .*expected 2")

    def test_constant_cbwr_answer_is_refused(self):
        self.refused(CONSTANT_CBWR, r"run b .*expected 3")

    def test_wrong_domain_is_refused(self):
        self.refused(BAD_DOMAIN, r"=9, expected")

    def test_a_wrong_all_answer_names_the_all_row(self):
        self.refused(BAD_ALL, r"MKL_CBWR_Get:ALL=7, expected 2")

    def test_a_wrong_branch_answer_names_the_branch_row(self):
        self.refused(BAD_BRANCH, r"MKL_CBWR_Get:BRANCH=8, expected 2")

    def test_a_hanging_getter_is_stopped_by_the_timeout(self):
        text = (HERE / "preflight.sh").read_text()
        # The real script bounds each run once, at 120 s; the test only shortens that bound in its staged copy.
        self.assertEqual(text.count("timeout 120 env -i"), 1)
        self.provider(HANG)
        script = self.script()
        script.write_text(text.replace("timeout 120 env -i", "timeout 3 env -i"))
        run = subprocess.run(["bash", str(script), str(self.root), str(self.out)], capture_output=True, text=True,
                             env=dict(os.environ, RUNNER_TEMP=str(self.base)), timeout=90)
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("PREFLIGHT_ABI_REFUSED: run a did not complete", self.result())

    def test_crash_in_a_getter_is_refused(self):
        self.refused(CRASH, r"run a did not complete")

    def test_dlopen_failure_is_refused(self):
        lib = self.base / "libneeded.so"
        (self.base / "needed.c").write_text("int needed(void){return 1;}\n")
        tpa.compile_c(["-shared", "-fPIC", str(self.base / "needed.c"), "-o", str(lib)])
        code = GOOD + "int needs_it(void){extern int needed(void);return needed();}\n"
        self.provider(code, libs=[str(lib)])
        lib.unlink()
        run = subprocess.run(["bash", str(self.script()), str(self.root), str(self.out)], capture_output=True,
                             text=True, env=dict(os.environ, RUNNER_TEMP=str(self.base)))
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("PREFLIGHT_ABI_REFUSED: mkl.so has an unresolved dependency", self.result())
        self.assertIn("libneeded.so => not found", (self.out / "preflight-ldd.txt").read_text())

    def test_sibling_library_is_found_through_the_recorded_loader_path_only(self):
        lib = self.root / "sys" / "os" / "glnxa64" / "libsibling.so"
        (self.base / "sibling.c").write_text("int sibling(void){return 1;}\n")
        tpa.compile_c(["-shared", "-fPIC", str(self.base / "sibling.c"), "-o", str(lib)])
        code = GOOD + "int uses_sibling(void){extern int sibling(void);return sibling();}\n"
        run = self.run_script(code, libs=["-L" + str(lib.parent), "-lsibling"])
        self.assertEqual(run.returncode, 0, run.stderr + self.result())
        self.assertIn("libsibling.so", (self.out / "preflight-ldd.txt").read_text())
        self.assertNotIn("not found", (self.out / "preflight-ldd.txt").read_text())

    def test_an_unrelated_unresolved_symbol_does_not_refuse(self):
        # Plain lazy dlopen, as an application does: a symbol the getters never reach is not a refusal.
        code = GOOD + "extern int nowhere_defined(void);\nint never_called(void){return nowhere_defined();}\n"
        run = self.run_script(code)
        self.assertEqual(run.returncode, 0, run.stderr + self.result())

    def test_the_process_environment_is_exactly_the_recorded_one(self):
        code = GOOD + """#include <string.h>
extern char **environ;
__attribute__((constructor)) static void only_the_recorded_variables(void){
  static const char *ok[]={"PATH=","LC_ALL=","LD_LIBRARY_PATH=","MKL_NUM_THREADS=","OMP_NUM_THREADS=","MKL_CBWR="};
  for (char **e=environ; *e; ++e) { int known=0;
    for (unsigned i=0;i<sizeof ok/sizeof *ok;++i) if (!strncmp(*e,ok[i],strlen(ok[i]))) known=1;
    if (!known) abort(); } }
"""
        run = self.run_script(code)
        self.assertEqual(run.returncode, 0, run.stderr + self.result())

    def test_dynamic_flag_that_changes_is_refused(self):
        code = GOOD.replace("int mkl_serv_get_dynamic(void){return 1;}",
                            "int mkl_serv_get_dynamic(void){static int n;return ++n>1?0:1;}")
        self.refused(code, r"dynamic flag")

    def test_provider_changed_after_the_run_is_refused(self):
        self.assertEqual(self.run_script(GOOD).returncode, 0)
        module = pc.load_validator(self.base / "suite" / "hash_loaded.py")
        pc.judge(self.out, self.root, module)
        with (self.root / "bin/glnxa64/mkl.so").open("ab") as handle:
            handle.write(b"\0")
        with self.assertRaisesRegex(ValueError, "post-run|identity|digest|size"):
            pc.judge(self.out, self.root, module)

    def test_empty_record_files_are_refused(self):
        self.assertEqual(self.run_script(GOOD).returncode, 0)
        module = pc.load_validator(self.base / "suite" / "hash_loaded.py")
        for name in ("preflight-env.txt", "preflight-ldd.txt", "preflight-objdump.txt", "preflight-dlopen.txt"):
            data = (self.out / name).read_bytes()
            (self.out / name).write_bytes(b"")
            with self.subTest(file=name), self.assertRaisesRegex(ValueError, "empty " + name):
                pc.judge(self.out, self.root, module)
            (self.out / name).write_bytes(data)

    def test_the_recorded_file_set_is_fixed(self):
        self.assertEqual(sorted(pc.RAW_FILES), sorted([
            "preflight-a-before.tsv", "preflight-a-after.tsv", "preflight-b-before.tsv", "preflight-b-after.tsv",
            "preflight-env.txt", "preflight-ldd.txt", "preflight-objdump.txt", "preflight-dlopen.txt"]))
        self.assertEqual(pc.RUNS["a"], {"MKL_NUM_THREADS": "1", "MKL_CBWR": "AUTO", "threads": "1", "cbwr": "2"})
        self.assertEqual(pc.RUNS["b"], {"MKL_NUM_THREADS": "2", "MKL_CBWR": "COMPATIBLE", "threads": "2", "cbwr": "3"})

    def test_getter_not_exported_is_refused(self):
        self.refused(GOOD.replace("int mkl_serv_get_dynamic(void){return 1;}", "int mkl_serv_get_dynamic_renamed(void){return 1;}"),
                     r"not all exported|did not complete|missing")

    def test_unpinned_build_is_refused(self):
        self.provider(GOOD)
        suite_script = self.script()
        # the validator pins the staged bytes; a different mkl.so build must fail closed
        (self.base / "mkl.c").write_text(GOOD + "int another_build;\n")
        tpa.compile_c(["-shared", "-fPIC", str(self.base / "mkl.c"), "-o", str(self.root / "bin/glnxa64/mkl.so")])
        run = subprocess.run(["bash", str(suite_script), str(self.root), str(self.out)], capture_output=True,
                             text=True, env=dict(os.environ, RUNNER_TEMP=str(self.base)))
        self.assertNotEqual(run.returncode, 0)
        self.assertRegex(self.result() + run.stderr, r"pin|build|digest|size")

    def test_result_is_bound_to_the_raw_files(self):
        self.assertEqual(self.run_script(GOOD).returncode, 0)
        pc.check_result(self.out)
        for name in pc.RAW_FILES:
            original = (self.out / name).read_bytes()
            with self.subTest(file=name):
                (self.out / name).write_bytes(original + b"x")
                with self.assertRaisesRegex(ValueError, "differs from the preflight result"):
                    pc.check_result(self.out)
                (self.out / name).write_bytes(original)
        original = (self.out / pc.RESULT).read_text()
        lines = original.splitlines()
        for edit in (lambda ls: ls[:-1], lambda ls: [ls[0] + " "] + ls[1:],
                     lambda ls: [ls[0], ls[1], ls[2].replace("threads=1", "threads=2")] + ls[3:],
                     lambda ls: [ls[0], ls[1].replace("provider\t", "provider\trelative/")] + ls[2:],
                     lambda ls: ls[:2] + [ls[3], ls[2]] + ls[4:], lambda ls: ls + ["extra"]):
            (self.out / pc.RESULT).write_text("\n".join(edit(lines)) + "\n")
            with self.assertRaises(ValueError):
                pc.check_result(self.out)
        (self.out / pc.RESULT).write_text(original.replace("\n", "\r\n"))
        with self.assertRaises(ValueError):
            pc.check_result(self.out)
        (self.out / pc.RESULT).write_text(original.replace(pc.OK, pc.REFUSED, 1))
        with self.assertRaises(ValueError):
            pc.check_result(self.out)

    def test_judge_names_each_missing_file(self):
        self.assertEqual(self.run_script(GOOD).returncode, 0)
        for name in pc.RAW_FILES:
            data = (self.out / name).read_bytes()
            (self.out / name).unlink()
            with self.subTest(file=name), self.assertRaisesRegex(ValueError, "missing " + re.escape(name)):
                pc.judge(self.out, self.root, pc.load_validator(self.base / "suite" / "hash_loaded.py"))
            (self.out / name).write_bytes(data)


class WorkflowTest(unittest.TestCase):
    text = (REPO / ".github/workflows/matlab-r2026b-v1427-v1428-effective-mkl.yml").read_text()

    def test_matrix_is_the_ruled_job_set_and_matches_the_scorer(self):
        """15 uninstrumented replicas per OS, 12 per instrumented arm (78 jobs), after run 46266477832."""
        import itertools
        import score_replicas as sr
        matrix = yaml.safe_load(self.text)["jobs"]["startup-only"]["strategy"]["matrix"]
        strategy = yaml.safe_load(self.text)["jobs"]["startup-only"]["strategy"]
        # At most 6 MATLAB installs at once (earlier dispatches never ran more), nothing fails fast.
        self.assertEqual((strategy["max-parallel"], strategy["fail-fast"]), (6, False))
        keys = [k for k in matrix if k != "exclude"]
        self.assertEqual(sorted(keys), ["arm", "os", "replica"])
        jobs = [dict(zip(keys, values)) for values in itertools.product(*(matrix[k] for k in keys))]
        jobs = [j for j in jobs if not any(all(j[k] == v for k, v in ex.items()) for ex in matrix["exclude"])]
        self.assertEqual(len(jobs), sr.JOBS)
        self.assertEqual({(j["os"], j["arm"], j["replica"]) for j in jobs},
                         {(o, a, n) for o in sr.OSES for a in sr.ARMS for n in range(1, sr.REPLICAS[a] + 1)})
        self.assertEqual(len(jobs), 78)

    def test_the_approved_cpu_grep_admits_only_7763_and_9v45(self):
        """The workflow refuses an unapproved hosted CPU before MATLAB is installed; it must agree with the scorer."""
        import compare_arms
        steps = re.split(r"\n      - ", self.text)
        step = next(s for s in steps if s.startswith("name: Bind job identity and enforce approved CPU"))
        patterns = re.findall(r"grep -Eq '([^']+)'", step)
        self.assertEqual(len(patterns), 1)
        # The CPU model names of run 46266477832's 30 hosted runners (custody identity.txt), by count.
        real = {"AMD EPYC 7763 64-Core Processor": True, "AMD EPYC 9V45 96-Core Processor": True,
                "AMD EPYC 9V74 80-Core Processor": False, "Intel(R) Xeon(R) 6973P-C": False,
                "Intel(R) Xeon(R) 6975P-C": False, "INTEL(R) XEON(R) PLATINUM 8573C": False}
        invented = {"AMD EPYC 7763": True, "AMD EPYC 9V45 96-Core Processor extra": True,
                    "AMD EPYC 77630 64-Core Processor": False, "AMD EPYC 7763x": False, "AMD EPYC 9V455": False,
                    "AMD EPYC 7B13 64-Core Processor": False, "AMD EPYC 9V74": False, "AMD EPYC 9R14 96-Core Processor": False,
                    "xAMD EPYC 7763 64-Core Processor": False, "Intel(R) Xeon(R) Platinum 8272CL AMD EPYC 7763": False,
                    "": False}
        for model, approved in {**real, **invented}.items():
            grep = subprocess.run(["bash", "-c", f"printf '%s' \"$1\" | grep -Eq '{patterns[0]}'", "bash", model])
            self.assertEqual(grep.returncode == 0, approved, model)
            # The scorer judges the same strings the same way, so no job is admitted that it then refuses.
            self.assertEqual(compare_arms.APPROVED_CPU.fullmatch(model) is not None, approved, model)

    def test_preflight_step_precedes_every_matlab_step_in_query_jobs(self):
        steps = re.split(r"\n      - ", self.text)
        names = [s.splitlines()[0] for s in steps]
        pre = next(i for i, s in enumerate(steps) if "ABI preflight" in s.splitlines()[0])
        setup = next(i for i, s in enumerate(steps) if "matlab-actions/setup-matlab" in s)
        verify = next(i for i, s in enumerate(steps) if s.startswith("name: Verify original binary"))
        quiet = next(i for i, s in enumerate(steps) if "Identical startup, uninstrumented or read-only query" in s)
        verbose = next(i for i, s in enumerate(steps) if "Identical startup, verbose-only" in s)
        self.assertTrue(setup < verify < pre < quiet < verbose, names)
        self.assertIn("if: matrix.arm == 'query-only'", steps[pre])
        self.assertIn('bash "$d/preflight.sh"', steps[pre])
        self.assertNotIn("uses:", steps[pre])
        self.assertNotRegex(steps[pre], r"(?m)^\s*(matlab|\S*/matlab)\s")
        self.assertIn('"$d/preflight.sh" "$d/preflight_check.py"', self.text)

    def test_exactly_one_preflight_step_and_continue_on_error_only_for_the_static_record(self):
        self.assertEqual(self.text.count("ABI preflight"), 1)
        steps = re.split(r"\n      - ", self.text)
        names = [s.splitlines()[0] for s in steps]
        self.assertEqual(self.text.count("continue-on-error"), 1)
        static = [s for s in steps if "continue-on-error" in s]
        self.assertEqual(len(static), 1)
        self.assertIn("Static record of MATLAB's BLAS/LAPACK wrapper libraries", static[0].splitlines()[0])
        self.assertNotIn("ABI preflight", static[0])

    def test_static_wrapper_record_is_query_only_before_matlab_and_cannot_fail_the_job(self):
        steps = re.split(r"\n      - ", self.text)
        pre = next(i for i, s in enumerate(steps) if "ABI preflight" in s.splitlines()[0])
        rec = next(i for i, s in enumerate(steps) if "Static record of MATLAB's BLAS/LAPACK" in s.splitlines()[0])
        quiet = next(i for i, s in enumerate(steps) if "Identical startup, uninstrumented or read-only query" in s)
        verbose = next(i for i, s in enumerate(steps) if "Identical startup, verbose-only" in s)
        self.assertTrue(pre < rec < quiet < verbose)
        step = steps[rec]
        self.assertIn("if: matrix.arm == 'query-only'", step)
        self.assertIn("continue-on-error: true", step)
        self.assertRegex(step, r"timeout-minutes: [1-9]\b")
        self.assertIn('bash "$d/wrapper_static.sh"', step)
        self.assertNotIn("uses:", step)
        self.assertNotRegex(step, r"(?m)^\s*(matlab|\S*/matlab)\s")
        self.assertIn('"$d/wrapper_static.sh" .github', self.text)    # bound in identity.txt
        # Nothing reads the record: not the receipt, not the scorer.
        for name in ("arm_receipt.py", "score_replicas.py", "compare_arms.py", "hash_loaded.py", "preflight_check.py"):
            self.assertNotIn("wrapper-static", (REPO/"Cingulum_Yale_MATLAB_Online/effective_mkl_v1427_v1428"/name).read_text(), name)


if __name__ == "__main__":
    unittest.main()
