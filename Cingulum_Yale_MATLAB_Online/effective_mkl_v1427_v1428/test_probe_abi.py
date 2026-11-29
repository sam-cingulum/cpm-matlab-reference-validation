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

HERE = pathlib.Path(__file__).resolve().parent

LOWER = """#include <stdlib.h>
int mkl_get_max_threads(void){abort();}
int mkl_domain_get_max_threads(const int *domain){(void)domain;abort();}
int mkl_get_dynamic(void){abort();}
void mkl_get_version_string(char *s, int *n){(void)s;(void)n;abort();}
int mkl_cbwr_get(const int *option){(void)option;abort();}
"""
UPPER_THREADS = """#include <stdio.h>
int MKL_Get_Max_Threads(void){return 1;}
int MKL_Domain_Get_Max_Threads(int d){return d==1?1:d==5?1:9;}
int MKL_Get_Dynamic(void){return 0;}
void MKL_Get_Version_String(char *s,int n){snprintf(s,n,"Synthetic C ABI MKL");}
"""
# MKL_CBWR_BRANCH = 1, MKL_CBWR_ALL = ~0; COMPATIBLE = 3. Any other option is
# reported as MKL_CBWR_ERR_INVALID_INPUT (-2) so a wrong argument is visible.
UPPER_CBWR = "int MKL_CBWR_Get(int o){return o==1?3:o==~0?3:-2;}\n"
UPPER = UPPER_THREADS + UPPER_CBWR
# Fortran BLAS/LAPACK entry points whose owner the probe records.
BACKEND = "void dgemm_(void){}\nvoid ddot_(void){}\nvoid dgeqrf_(void){}\nvoid dpotrf_(void){}\n"
PINS = [["header", "mkl_service.h", "02ff230034b626727576886decbdce2a01b76728e59b9d708e884d5bd153e2c7"],
        ["header", "mkl_types.h", "0039030497854ba329fe20f6a89bef50c9ab3901f44a1aaef39fbc842a1a0cc4"],
        ["constant", "MKL_DOMAIN_BLAS", "1", "mkl_types.h:119"],
        ["constant", "MKL_DOMAIN_LAPACK", "5", "mkl_types.h:123"],
        ["constant", "MKL_CBWR_BRANCH", "1", "mkl_types.h:128"],
        ["constant", "MKL_CBWR_ALL", "-1", "mkl_types.h:129"]]


class ProbeAbiTest(unittest.TestCase):
    def test_mock_providers(self):
        with tempfile.TemporaryDirectory(prefix="mkl-probe-abi-") as tmp:
            d = pathlib.Path(tmp)
            (d / "probe.c").write_bytes((HERE / "mkl_probe.c").read_bytes())
            (d / "mex.h").write_text(
                "typedef char mxArray;\nint mxIsChar(const mxArray *);\n"
                "char *mxArrayToString(const mxArray *);\nvoid mxFree(void *);\n"
                "void mexErrMsgIdAndTxt(const char *, const char *);\n")
            (d / "main.c").write_text(
                '#include "probe.c"\n'
                "int mxIsChar(const mxArray *a){return a!=0;}\n"
                "char *mxArrayToString(const mxArray *a){return strdup(a);}\n"
                "void mxFree(void *p){free(p);}\n"
                "void mexErrMsgIdAndTxt(const char *a,const char *b){(void)a;(void)b;abort();}\n"
                "int main(int argc,char **argv){for(int i=2;i<argc;i++)"
                "if(!dlopen(argv[i],RTLD_NOW|RTLD_LOCAL))return 3;"
                "run_probe(stdout,argv[1]);return 0;}\n")
            subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-I" + tmp, str(d / "main.c"),
                            "-ldl", "-o", str(d / "probe")], check=True)

            def build(name, code):
                source, lib = d / (name + ".c"), d / (name + ".so")
                source.write_text(code)
                subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC",
                                str(source), "-o", str(lib)], check=True)
                return str(lib)

            c = build("libmkl_c", UPPER + LOWER + BACKEND)
            c_no_backend = build("libmkl_nobackend", UPPER + LOWER)
            blas_elsewhere = build("libother_blas", BACKEND)
            fortran = build("libmkl_fortran", LOWER)
            no_cbwr = build("libmkl_nocbwr", UPPER_THREADS + LOWER)
            other = build("libmkl_second", UPPER)
            cbwr_only = build("libmkl_cbwronly", UPPER_CBWR)
            outside = build("libother_cbwr", UPPER_CBWR)
            # The CBWR name exists, but as read-only data, never executable code.
            data_cbwr = build("libmkl_datacbwr", UPPER_THREADS + LOWER
                              + "const unsigned char MKL_CBWR_Get[16] = {0};\n")
            cases = [
                ("C with aborting lowercase", [c], True),
                ("Fortran only", [fortran], False),
                ("no provider", [], False),
                ("ambiguous", [c, other], False),
                ("CBWR missing", [no_cbwr], False),
                ("CBWR split to second provider", [no_cbwr, cbwr_only], False),
                ("CBWR only in non-MKL object", [no_cbwr, outside], False),
                ("CBWR symbol in read-only data", [data_cbwr], False),
            ]
            for name, libs, valid in cases:
                with self.subTest(case=name):
                    out = subprocess.run([str(d / "probe"), tmp, *libs],
                                         capture_output=True, text=True, check=True).stdout
                    self.assertEqual("provider_precheck\tsame_mapped_provider" in out, valid, out)
                    rows = [r.split("\t") for r in out.splitlines() if r.startswith("query\t")]
                    if not valid:
                        self.assertEqual(rows, [], out)
                        self.assertIn("query_unavailable\t", out)
                        continue
                    self.assertIn("provider_postcheck\tsame_mapped_provider", out)
                    self.assertEqual([r[1] for r in rows], [
                        "MKL_Get_Max_Threads", "MKL_Domain_Get_Max_Threads:BLAS",
                        "MKL_Domain_Get_Max_Threads:LAPACK", "MKL_Get_Dynamic",
                        "MKL_Get_Version_String", "MKL_CBWR_Get:BRANCH", "MKL_CBWR_Get:ALL"])
                    values = {r[1]: r[2] for r in rows}
                    self.assertEqual(values["MKL_CBWR_Get:BRANCH"], "3")
                    self.assertEqual(values["MKL_CBWR_Get:ALL"], "3")
                    self.assertEqual({r[3] for r in rows}, {str(pathlib.Path(c).resolve())})
                    self.check_rows(out, pathlib.Path(c).resolve())
            self.end_to_end(d, tmp, [c], "BACKEND_PROVIDER_OWNS_ALL | ")
            self.end_to_end(d, tmp, [c_no_backend], "BACKEND_UNPROVEN: before dgemm_ owned by unresolved")
            self.end_to_end(d, tmp, [c_no_backend, blas_elsewhere], "BACKEND_UNPROVEN: before dgemm_ owned by unresolved")
            print(f"PASS: {len(cases)} synthetic provider cases + 3 probe-to-parser cases; "
                  "genuine MATLAB ABI unverified")

    def check_rows(self, out, provider):
        rows = [r.split("\t") for r in out.splitlines()]
        pre = rows.index(["provider_precheck", "same_mapped_provider"])
        post = rows.index(["provider_postcheck", "same_mapped_provider"])
        self.assertEqual(rows[:6], PINS)
        digest = hashlib.sha256(provider.read_bytes()).hexdigest()
        size = str(provider.stat().st_size)
        for phase, lo, hi in (("precheck", pre, None), ("postcheck", None, post)):
            symbols = [r for r in rows if r[:2] == ["symbol", phase]]
            self.assertEqual([r[2] for r in symbols], ["MKL_Get_Max_Threads", "MKL_Domain_Get_Max_Threads",
                             "MKL_Get_Dynamic", "MKL_Get_Version_String", "MKL_CBWR_Get"])
            self.assertTrue(all(r[3] == str(provider) and r[4] == "r-xp" for r in symbols), symbols)
            self.assertIn(["digest", phase, str(provider), digest, size], rows)
        backends = [r for r in rows if r[0] == "backend"]
        self.assertTrue(all(rows.index(r) > post for r in backends))
        self.assertEqual(len(backends), 8)

    def end_to_end(self, d, tmp, libs, verdict):
        """Feed the probe's own before/after output to hash_loaded.py."""
        out = pathlib.Path(tmp) / ("e2e-" + "-".join(pathlib.Path(x).stem for x in libs))
        out.mkdir()
        for name in ("mkl_before.tsv", "mkl_after.tsv"):
            (out / name).write_text(subprocess.run([str(d / "probe"), tmp, *libs], capture_output=True,
                                                   text=True, check=True).stdout)
        env = dict(os.environ, MKL_CBWR="COMPATIBLE")
        run = subprocess.run([sys.executable, "-I", "-c",
                              "import pathlib,sys; sys.path.insert(0, sys.argv[1]); import hash_loaded as h; "
                              "sys.exit(0 if h.qualify(pathlib.Path(sys.argv[2]), pathlib.Path(sys.argv[3])) else 1)",
                              str(HERE), str(out), str(pathlib.Path(tmp).resolve())],
                             capture_output=True, text=True, env=env)
        with self.subTest(e2e=libs):
            self.assertEqual(run.returncode, 0, run.stderr + (out / "provider_qualification_error.txt").read_text())
            self.assertEqual((out / "provider_qualification.txt").read_text(), "SAME_MAPPED_PROVIDER_BEFORE_AFTER\n")
            self.assertEqual((out / "effective_profile.txt").read_text(), "EFFECTIVE_PROFILE_MATCH\n")
            self.assertTrue((out / "backend_ownership.txt").read_text().startswith(verdict),
                            (out / "backend_ownership.txt").read_text())


if __name__ == "__main__":
    unittest.main()
