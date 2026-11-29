"""Synthetic loader test of mkl_probe.c against mock MKL providers.

Builds the probe with a stub mex.h and dlopens mock shared objects, so it
checks provider selection, the case-sensitive C ABI and the output rows only.
It does not exercise genuine MATLAB or genuine oneMKL. Needs a C compiler.
"""
import hashlib
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

from test_hash_loaded import stage_validator

HERE = pathlib.Path(__file__).resolve().parent

# Public and Fortran-style spellings that genuine MATLAB's mkl.so does not export
# as getters the probe may use: present here as decoys that abort if called.
LOWER = """#include <stdlib.h>
int MKL_Get_Max_Threads(void){abort();}
int MKL_Domain_Get_Max_Threads(int d){(void)d;abort();}
int MKL_Get_Dynamic(void){abort();}
int mkl_get_max_threads(void){abort();}
int mkl_domain_get_max_threads(const int *domain){(void)domain;abort();}
int mkl_get_dynamic(void){abort();}
void mkl_get_version_string(char *s, int *n){(void)s;(void)n;abort();}
int mkl_cbwr_get(const int *option){(void)option;abort();}
"""
# The internal by-value C ABI of the inventory: the domain is an int, so a wrong
# argument (a pointer, or another domain) is visible as 9.
SERV_THREADS = """int mkl_serv_get_max_threads(void){return 1;}
int mkl_serv_domain_get_max_threads(int d){return d==1?1:d==5?1:9;}
int mkl_serv_get_dynamic(void){return 1;}
"""
VERSION = ("Intel(R) oneAPI Math Kernel Library Version 2025.3-Product Build 20251007 "
           "for Intel(R) 64 architecture applications")
VERSION_FN = """#include <stdio.h>
void MKL_Get_Version_String(char *s,int n){snprintf(s,n,"%s","__VERSION__");}
""".replace("__VERSION__", VERSION)
UPPER_THREADS = SERV_THREADS + VERSION_FN
# MKL_CBWR_BRANCH = 1, MKL_CBWR_ALL = ~0; AUTO = 2. Any other option is
# reported as MKL_CBWR_ERR_INVALID_INPUT (-2) so a wrong argument is visible.
UPPER_CBWR = "int MKL_CBWR_Get(int o){return o==1?2:o==~0?2:-2;}\n"
UPPER = UPPER_THREADS + UPPER_CBWR
# Public spellings with real bodies: the probe must not resolve or call them.
PUBLIC_ONLY = """#include <stdio.h>
int MKL_Get_Max_Threads(void){return 1;}
int MKL_Domain_Get_Max_Threads(int d){return d==1?1:d==5?1:9;}
int MKL_Get_Dynamic(void){return 1;}
void MKL_Get_Version_String(char *s,int n){snprintf(s,n,"%s","__VERSION__");}
""".replace("__VERSION__", VERSION) + UPPER_CBWR
# Takes the provider's file away between the precheck and the postcheck.
CHMOD_ON_QUERY = """#include <stdlib.h>
#include <sys/stat.h>
int mkl_serv_get_max_threads(void){chmod(getenv("MOCK_CHMOD"),0);return 1;}
int mkl_serv_domain_get_max_threads(int d){return d==1?1:d==5?1:9;}
int mkl_serv_get_dynamic(void){return 1;}
""" + VERSION_FN + UPPER_CBWR
# Fortran BLAS/LAPACK entry points whose owner the probe records.
BACKEND = "void dgemm_(void){}\nvoid ddot_(void){}\nvoid dgeqrf_(void){}\nvoid dpotrf_(void){}\n"
PINS = [["header", "mkl_service.h", "02ff230034b626727576886decbdce2a01b76728e59b9d708e884d5bd153e2c7"],
        ["header", "mkl_types.h", "0039030497854ba329fe20f6a89bef50c9ab3901f44a1aaef39fbc842a1a0cc4"],
        ["constant", "MKL_DOMAIN_BLAS", "1", "mkl_types.h:119"],
        ["constant", "MKL_DOMAIN_LAPACK", "5", "mkl_types.h:123"],
        ["constant", "MKL_CBWR_BRANCH", "1", "mkl_types.h:128"],
        ["constant", "MKL_CBWR_ALL", "-1", "mkl_types.h:129"],
        ["constant", "MKL_CBWR_BRANCH_OFF", "1", "mkl_types.h:137"],
        ["constant", "MKL_CBWR_AUTO", "2", "mkl_types.h:138"],
        ["constant", "MKL_CBWR_COMPATIBLE", "3", "mkl_types.h:139"]]
QUERY_NAMES = ["mkl_serv_get_max_threads", "mkl_serv_domain_get_max_threads:BLAS",
               "mkl_serv_domain_get_max_threads:LAPACK", "mkl_serv_get_dynamic",
               "MKL_Get_Version_String", "MKL_CBWR_Get:BRANCH", "MKL_CBWR_Get:ALL"]


def require_matching_device_numbers(directory):
    """mapped_identity() compares stat st_dev with the device in /proc/self/maps.
    Some filesystems (btrfs) report different numbers for the same file, so the
    probe could never qualify anything there. Fail with the reason, not 'missing'."""
    import mmap
    path = pathlib.Path(directory) / "device-check"
    path.write_bytes(b"x" * 4096)
    with path.open("rb") as handle:
        view = mmap.mmap(handle.fileno(), 0, prot=mmap.PROT_READ)
        st = os.stat(path)
        with open("/proc/self/maps") as handle_maps:
            maps = [line.split() for line in handle_maps if line.rstrip().endswith(str(path))]
        view.close()
    path.unlink()
    expected = "%02x:%02x" % (os.major(st.st_dev), os.minor(st.st_dev))
    if not maps or maps[0][3] != expected:
        raise AssertionError(
            f"{directory}: stat reports device {expected} but /proc/self/maps {maps[0][3] if maps else 'nothing'}; "
            "run with TMPDIR on a filesystem where they agree (tmpfs, ext4)")


def compile_c(args):
    run = subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", *args], capture_output=True, text=True)
    if run.returncode:
        raise AssertionError("cc failed: " + run.stderr)


class ProbeAbiTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="mkl-probe-abi-")
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name).resolve()
        require_matching_device_numbers(self.dir)
        d = self.dir
        (d / "bin" / "glnxa64").mkdir(parents=True)
        (d / "probe.c").write_bytes((HERE / "mkl_probe.c").read_bytes())
        (d / "mex.h").write_text(
            "typedef char mxArray;\nint mxIsChar(const mxArray *);\n"
            "char *mxArrayToString(const mxArray *);\nvoid mxFree(void *);\n"
            "void mexErrMsgIdAndTxt(const char *, const char *);\n")
        # Test-only hooks: take the first library's read permission away after
        # loading it (PROBE_TEST_CHMOD), and make the no-load reopen of one
        # library fail (PROBE_TEST_NOLOAD_FAIL=<substring of its path>).
        (d / "main.c").write_text(
            '#define _GNU_SOURCE\n#include <dlfcn.h>\n#include <stdlib.h>\n#include <string.h>\n#include <sys/stat.h>\n'
            "static void *test_dlopen(const char *name, int flags);\n"
            "#define dlopen test_dlopen\n"
            '#include "probe.c"\n'
            "#undef dlopen\n"
            "static void *test_dlopen(const char *name, int flags){\n"
            "    const char *fail=getenv(\"PROBE_TEST_NOLOAD_FAIL\");\n"
            "    if ((flags & RTLD_NOLOAD) && fail && name && strstr(name,fail)) return NULL;\n"
            "    return dlopen(name,flags);}\n"
            "int mxIsChar(const mxArray *a){return a!=0;}\n"
            "char *mxArrayToString(const mxArray *a){return strdup(a);}\n"
            "void mxFree(void *p){free(p);}\n"
            "void mexErrMsgIdAndTxt(const char *a,const char *b){(void)a;(void)b;abort();}\n"
            "int main(int argc,char **argv){for(int i=2;i<argc;i++)"
            "if(!dlopen(argv[i],RTLD_NOW|RTLD_LOCAL))return 3;\n"
            "if(getenv(\"PROBE_TEST_CHMOD\")&&argc>2) chmod(argv[2],0);\n"
            "run_probe(stdout,argv[1]);return 0;}\n")
        compile_c(["-I" + str(d), str(d / "main.c"), "-ldl", "-o", str(d / "probe")])

    def build(self, name, code, subdir=None):
        directory = self.dir / subdir if subdir else self.dir
        source, lib = self.dir / (name + ".c"), directory / (name + ".so")
        source.write_text(code)
        compile_c(["-shared", "-fPIC", str(source), "-o", str(lib)])
        return str(lib)

    def probe(self, libs, **env):
        return subprocess.run([str(self.dir / "probe"), str(self.dir), *libs], capture_output=True,
                              text=True, check=True, env=dict(os.environ, **env)).stdout

    def test_mock_providers(self):
        d, tmp = self.dir, str(self.dir)
        # The pinned provider path is bin/glnxa64/mkl.so under the MATLAB root.
        c = self.build("mkl", UPPER + LOWER + BACKEND, "bin/glnxa64")
        (d / "alt" / "bin" / "glnxa64").mkdir(parents=True)
        c_no_backend = self.build("mkl", UPPER + LOWER, "alt/bin/glnxa64")
        blas_elsewhere = self.build("libother_blas", BACKEND)
        fortran = self.build("libmkl_fortran", LOWER)
        public_only = self.build("libmkl_public", PUBLIC_ONLY)
        no_cbwr = self.build("libmkl_nocbwr", UPPER_THREADS + LOWER)
        other = self.build("libmkl_second", UPPER)
        cbwr_only = self.build("libmkl_cbwronly", UPPER_CBWR)
        outside = self.build("libother_cbwr", UPPER_CBWR)
        # The CBWR name exists, but as read-only data, never executable code.
        data_cbwr = self.build("libmkl_datacbwr", UPPER_THREADS + LOWER
                               + "const unsigned char MKL_CBWR_Get[16] = {0};\n")
        cases = [
            ("C with aborting public and lowercase decoys", [c], True),
            ("Fortran only", [fortran], False),
            ("public spellings only, never resolved", [public_only], False),
            ("no provider", [], False),
            ("ambiguous", [c, other], False),
            ("CBWR missing", [no_cbwr], False),
            ("CBWR split to second provider", [no_cbwr, cbwr_only], False),
            ("CBWR only in non-MKL object", [no_cbwr, outside], False),
            ("CBWR symbol in read-only data", [data_cbwr], False),
        ]
        for name, libs, valid in cases:
            with self.subTest(case=name):
                out = self.probe(libs)
                self.assertEqual("provider_precheck\tsame_mapped_provider" in out, valid, out)
                rows = [r.split("\t") for r in out.splitlines() if r.startswith("query\t")]
                if not valid:
                    self.assertEqual(rows, [], out)
                    self.assertIn("query_unavailable\t", out)
                    continue
                self.assertIn("provider_postcheck\tsame_mapped_provider", out)
                self.assertEqual([r[1] for r in rows], QUERY_NAMES)
                values = {r[1]: r[2] for r in rows}
                self.assertEqual(values["MKL_CBWR_Get:BRANCH"], "2")
                self.assertEqual(values["MKL_CBWR_Get:ALL"], "2")
                self.assertEqual(values["mkl_serv_domain_get_max_threads:BLAS"], "1")
                self.assertEqual(values["mkl_serv_domain_get_max_threads:LAPACK"], "1")
                self.assertEqual(values["mkl_serv_get_dynamic"], "1")
                self.assertEqual(values["MKL_Get_Version_String"], VERSION)
                self.assertEqual({r[3] for r in rows}, {str(pathlib.Path(c).resolve())})
                self.assertNotIn("unqualified_record", out)
                self.check_rows(out, pathlib.Path(c).resolve())
        self.check_raw_cbwr_when_unqualified(c, no_cbwr, cbwr_only, outside, data_cbwr, public_only, fortran)
        self.check_digest_and_noload(c, other, no_cbwr, cbwr_only)
        self.end_to_end([c], "BACKEND_PROVIDER_OWNS_ALL | ")
        self.end_to_end([c_no_backend], "BACKEND_UNPROVEN: before dgemm_ owned by unresolved")
        self.end_to_end([c_no_backend, blas_elsewhere], "BACKEND_UNPROVEN: before dgemm_ owned by unresolved")
        print(f"PASS: {len(cases)} synthetic provider cases + raw-record, digest and no-load cases + "
              "probe-to-parser cases; genuine MATLAB ABI unverified")

    def check_rows(self, out, provider):
        rows = [r.split("\t") for r in out.splitlines()]
        pre = rows.index(["provider_precheck", "same_mapped_provider"])
        post = rows.index(["provider_postcheck", "same_mapped_provider"])
        self.assertEqual(rows[:len(PINS)], PINS)
        digest = hashlib.sha256(provider.read_bytes()).hexdigest()
        size = str(provider.stat().st_size)
        for phase, lo, hi in (("precheck", pre, None), ("postcheck", None, post)):
            symbols = [r for r in rows if r[:2] == ["symbol", phase]]
            self.assertEqual([r[2] for r in symbols], ["mkl_serv_get_max_threads", "mkl_serv_domain_get_max_threads",
                             "mkl_serv_get_dynamic", "MKL_Get_Version_String", "MKL_CBWR_Get"])
            self.assertTrue(all(r[3] == str(provider) and r[4] == "r-xp" for r in symbols), symbols)
            self.assertIn(["digest", phase, str(provider), digest, size], rows)
        backends = [r for r in rows if r[0] == "backend"]
        self.assertTrue(all(rows.index(r) > post for r in backends))
        self.assertEqual(len(backends), 8)

    def check_raw_cbwr_when_unqualified(self, c, no_cbwr, cbwr_only, outside, data_cbwr, public_only, fortran):
        """MKL_CBWR_Get is read raw whenever it resolves uniquely, as a record only."""
        def records(libs, **env):
            out = self.probe(libs, **env)
            self.assertIn("provider_precheck\tunqualified", out)
            self.assertNotIn("query\t", out)
            return [r.split("\t") for r in out.splitlines() if r.startswith("unqualified_record\t")]
        provider = str(pathlib.Path(cbwr_only).resolve())
        with self.subTest(raw="split provider"):
            self.assertEqual(records([no_cbwr, cbwr_only]), [
                ["unqualified_record", "MKL_CBWR_Get:BRANCH", "2", provider],
                ["unqualified_record", "MKL_CBWR_Get:ALL", "2", provider]])
        with self.subTest(raw="public spellings only"):
            self.assertEqual([r[1:3] for r in records([public_only])],
                             [["MKL_CBWR_Get:BRANCH", "2"], ["MKL_CBWR_Get:ALL", "2"]])
        for name, libs in (("non-MKL object", [no_cbwr, outside]), ("read-only data", [data_cbwr]),
                           ("Fortran only", [fortran]), ("no provider", [])):
            with self.subTest(raw="none for " + name):
                self.assertEqual(records(libs), [])
        with self.subTest(raw="two providers of the getter: ambiguous, not read"):
            second = self.build("libmkl_cbwr_two", UPPER_CBWR)
            self.assertEqual(records([cbwr_only, second]), [])

    def check_digest_and_noload(self, c, other, no_cbwr, cbwr_only):
        provider = pathlib.Path(c).resolve()
        with self.subTest(failure="precheck digest unavailable: no getter is called"):
            gone = self.build("libmkl_unreadable", UPPER + LOWER + BACKEND)
            out = self.probe([gone], PROBE_TEST_CHMOD="1")
            os.chmod(gone, 0o755)
            self.assertIn("digest_unavailable\tprecheck\t", out)
            self.assertNotIn("query\t", out)
            self.assertNotIn("provider_postcheck", out)
            self.assertNotIn("backend\t", out)
            # The raw CBWR read is still a record: the symbol is mapped and unambiguous.
            self.assertIn("unqualified_record\tMKL_CBWR_Get:BRANCH\t2\t", out)
        with self.subTest(failure="postcheck digest unavailable: the postcheck is unqualified"):
            flipping = self.build("libmkl_chmod", CHMOD_ON_QUERY + LOWER + BACKEND)
            out = self.probe([flipping], MOCK_CHMOD=flipping)
            os.chmod(flipping, 0o755)
            self.assertIn("provider_precheck\tsame_mapped_provider", out)
            self.assertIn("digest\tprecheck\t", out)
            self.assertIn("digest_unavailable\tpostcheck\t", out)
            self.assertIn("provider_postcheck\tunqualified", out)
            self.assertNotIn("provider_postcheck\tsame_mapped_provider", out)
        with self.subTest(failure="no-load reopen fails: no getter is called, nothing else is read"):
            second = self.build("libmkl_noload", UPPER_CBWR)
            out = self.probe([c, second], PROBE_TEST_NOLOAD_FAIL="libmkl_noload")
            self.assertIn(f"noload_unavailable\t{pathlib.Path(second).resolve()}", out)
            self.assertIn("provider_precheck\tunqualified", out)
            self.assertNotIn("query\t", out)
            self.assertNotIn("unqualified_record", out)
            self.assertNotIn("backend\t", out)
            self.assertIn("query_unavailable\tmkl_serv_get_max_threads\tnoload_unavailable", out)
        with self.subTest(failure="no-load reopen fails for the only provider"):
            out = self.probe([c], PROBE_TEST_NOLOAD_FAIL="mkl.so")
            self.assertIn("noload_unavailable\t", out)
            self.assertNotIn("query\t", out)
            self.assertNotIn("provider_precheck\tsame_mapped_provider", out)
        del provider, other, no_cbwr, cbwr_only

    def end_to_end(self, libs, verdict):
        """Feed the probe's own before/after output to the staged hash_loaded.py."""
        tmp = str(self.dir)
        provider = pathlib.Path(libs[0])
        out = pathlib.Path(tempfile.mkdtemp(prefix="e2e-", dir=self.dir))
        helper = stage_validator(self.dir, provider)
        for name in ("mkl_before.tsv", "mkl_after.tsv"):
            (out / name).write_text(self.probe(libs))
        env = dict(os.environ, MKL_CBWR="COMPATIBLE")
        run = subprocess.run([sys.executable, "-I", str(helper), str(out)], capture_output=True, text=True, env=env)
        with self.subTest(e2e=libs):
            error = (out / "provider_qualification_error.txt").read_text()
            self.assertEqual(run.returncode, 0, run.stderr + error)
            self.assertEqual((out / "provider_qualification.txt").read_text(), "SAME_MAPPED_PROVIDER_BEFORE_AFTER\n")
            # The job asked for COMPATIBLE; the effective mode the mock reports is AUTO, which
            # is what the gate requires.
            self.assertEqual((out / "effective_profile.txt").read_text(), "EFFECTIVE_PROFILE_MATCH\n")
            self.assertTrue((out / "backend_ownership.txt").read_text().startswith(verdict),
                            (out / "backend_ownership.txt").read_text())
            records = (out / "effective_records.txt").read_text().splitlines()
            self.assertEqual(len(records), 4)
            self.assertTrue(all(r.split("\t")[3:5] == ["2", "AUTO"] for r in records), records)
        del tmp


if __name__ == "__main__":
    unittest.main()
