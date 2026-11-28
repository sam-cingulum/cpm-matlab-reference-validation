"""Synthetic loader test of mkl_probe.c against mock MKL providers.

Builds the probe with a stub mex.h and dlopens mock shared objects, so it
checks provider selection, the case-sensitive C ABI and the output rows only.
It does not exercise genuine MATLAB or genuine oneMKL. Needs a C compiler.
"""
import pathlib
import subprocess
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

            c = build("libmkl_c", UPPER + LOWER)
            fortran = build("libmkl_fortran", LOWER)
            no_cbwr = build("libmkl_nocbwr", UPPER_THREADS + LOWER)
            other = build("libmkl_second", UPPER)
            cbwr_only = build("libmkl_cbwronly", UPPER_CBWR)
            outside = build("libother_cbwr", UPPER_CBWR)
            cases = [
                ("C with aborting lowercase", [c], True),
                ("Fortran only", [fortran], False),
                ("no provider", [], False),
                ("ambiguous", [c, other], False),
                ("CBWR missing", [no_cbwr], False),
                ("CBWR split to second provider", [no_cbwr, cbwr_only], False),
                ("CBWR only in non-MKL object", [no_cbwr, outside], False),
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
            print(f"PASS: {len(cases)} synthetic provider cases; genuine MATLAB ABI unverified")


if __name__ == "__main__":
    unittest.main()
