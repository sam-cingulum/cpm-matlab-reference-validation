"""Synthetic loader tests for wrapper_target.c + wrapper_target.py. Mock objects only.

Builds wrapper_target.c with a stub mex.h and a test main, plus mock MATLAB
wrappers (libmwblas.so, libmwlapack.so) and a mock provider (mkl.so) under a
fake MATLAB root, in several dispatch shapes. Each case runs the real C
add-on twice (before and after phases), writes the probe-shaped provider
records the reader cross-checks, and asserts the reader's verdict. Needs cc.
This never shows genuine MATLAB or genuine oneMKL behaviour.
"""
import hashlib
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
CC = ["cc", "-Wall", "-Wextra", "-Werror"]

PROVIDER = """int dgemm_(void){return 11;} int ddot_(void){return 12;}
int dgeqrf_(void){return 13;} int dpotrf_(void){return 14;}
int mkl_impl_dgemm(void){return 21;} int mkl_impl_ddot(void){return 22;}
int mkl_impl_dgeqrf(void){return 23;} int mkl_impl_dpotrf(void){return 24;}
"""
IMPL_ONLY = PROVIDER.split("\n", 2)[2]  # provider exporting only its internal mkl_impl_* names
OTHER = PROVIDER.replace("return 1", "return 3").replace("return 2", "return 4")


def table_wrapper(names, library, symbols=None):
    symbols = symbols or names
    loads = "".join(f't[{i}]=(fn)dlsym(h,"{s}");' for i, s in enumerate(symbols))
    funcs = "".join(f"int {n}(void){{return t[{i}]();}}\n" for i, n in enumerate(names))
    return ("#include <dlfcn.h>\n#include <stdlib.h>\ntypedef int (*fn)(void);\n"
            f"static fn t[{len(names)}];\n"
            "__attribute__((constructor)) static void init(void){"
            f'void *h=dlopen("{library}",RTLD_NOW|RTLD_LOCAL); if(!h) abort(); {loads}}}\n' + funcs)


def plt_wrapper(names):
    decl = "".join(f"int mkl_impl_{n[:-1]}(void);\n" for n in names)
    return decl + "".join(f"int {n}(void){{return mkl_impl_{n[:-1]}();}}\n" for n in names)


def complex_wrapper(names, library):
    # -O0 body with a frame and a call: not a recognised forwarder.
    return table_wrapper(names, library).replace("{return t[", "{int r=0; r+=t[").replace("]();}", "](); return r;}")


def asm_wrapper(names, library, bnd=False):
    """Hand-written forwarders: mov slot(%rip),%rax/%r11 + jmp, or endbr64 + bnd jmp *slot(%rip)."""
    loads = "".join(f't[{i}]=(fn)dlsym(h,"{n}");' for i, n in enumerate(names))
    if bnd:
        bodies = ["endbr64\\n .byte 0xf2\\n jmp *t(%rip)", "endbr64\\n .byte 0xf2\\n jmp *t+8(%rip)"]
    else:
        bodies = ["mov t(%rip),%rax\\n jmp *%rax", "mov t+8(%rip),%r11\\n jmp *%r11"]
    asm = "".join(f".globl {n}\\n.type {n},@function\\n{n}:\\n {b}\\n" for n, b in zip(names, bodies))
    return ("#include <dlfcn.h>\n#include <stdlib.h>\ntypedef int (*fn)(void);\n"
            "__attribute__((visibility(\"hidden\"))) fn t[2];\n"
            "__attribute__((constructor)) static void init(void){"
            f'void *h=dlopen("{library}",RTLD_NOW|RTLD_LOCAL); if(!h) abort(); {loads}}}\n'
            f'__asm__("{asm}");\n')


def deref_wrapper(names, fill, library=None, symbols=None, endbr=False, slot=None):
    """MATLAB's real shape (run 46316546091): mov GOT(<name>vector)(%rip),%rax; jmp *(%rax).

    Each entry has a global data variable <name>vector. fill: provider (the constructor stores dlsym of
    library), null (never filled), stub (a function inside this wrapper, as an unfilled resolver would be).
    slot: instead of the GOT, a private variable holding this raw address (a NULL or unmapped slot)."""
    symbols = symbols or names
    decl = "".join(f"fn {n}vector;\n" for n in names)
    if fill == "function":
        # the "variable" is code: the GOT slot then points into an executable mapping, which is not a data vector
        decl = "".join(f"int {n}vector(void){{return 7;}}\n" for n in names)
    if fill == "provider":
        body = (f'void *h=dlopen("{library}",RTLD_NOW|RTLD_LOCAL); if(!h) abort();'
                + "".join(f'{n}vector=(fn)dlsym(h,"{s}");' for n, s in zip(names, symbols)))
    elif fill == "stub":
        body = "".join(f"{n}vector=stub;" for n in names)
    else:
        body = ""
    asm = ""
    for i, n in enumerate(names):
        load = f"mov {n}vector@GOTPCREL(%rip),%rax" if slot is None else f"mov rawslot{i}(%rip),%rax"
        asm += f".globl {n}\\n.type {n},@function\\n{n}:\\n {'endbr64\\n ' if endbr else ''}{load}\\n jmp *(%rax)\\n"
    raw = "" if slot is None else "".join(
        f'__attribute__((visibility("hidden"))) void *rawslot{i}=(void*){slot};\n' for i in range(len(names)))
    return ("#include <dlfcn.h>\n#include <stdlib.h>\ntypedef int (*fn)(void);\n"
            + decl + raw + "__attribute__((unused)) static int stub(void){return 1;}\n"
            "__attribute__((constructor)) static void init(void){" + body + "}\n"
            f'__asm__("{asm}");\n')


def interposer(names, library):
    """A library loaded RTLD_GLOBAL before the wrappers that defines the same <name>vector variables."""
    decl = "".join(f"fn {n}vector;\n" for n in names)
    fill = "".join(f'{n}vector=(fn)dlsym(h,"{n}");' for n in names)
    return ("#include <dlfcn.h>\n#include <stdlib.h>\ntypedef int (*fn)(void);\n" + decl
            + f'__attribute__((constructor)) static void init(void){{void *h=dlopen("{library}",RTLD_NOW|RTLD_LOCAL); '
            f"if(!h) abort(); {fill}}}\n")


MAIN = r'''#include "wrapper_target.c"
int mxIsChar(const mxArray *a){return a!=0;}
char *mxArrayToString(const mxArray *a){return strdup(a);}
void mxFree(void *p){free(p);}
void mexErrMsgIdAndTxt(const char *a,const char *b){(void)a;(void)b;abort();}
typedef int (*fn)(void);
int main(int argc,char **argv){
  /* argv: root provider call(0/1) lib... (wrappers loaded RTLD_LAZY|RTLD_GLOBAL, like startup-linked MATLAB libraries) */
  for(int i=4;i<argc;i++) if(!dlopen(argv[i],RTLD_LAZY|RTLD_GLOBAL)) {fprintf(stderr,"%s\n",dlerror());return 3;}
  if(atoi(argv[3])){const char *n[4]={"dgemm_","ddot_","dgeqrf_","dpotrf_"};
    for(int i=0;i<4;i++){fn f=(fn)dlsym(RTLD_DEFAULT,n[i]); if(f) f();}}
  run_wrapper_target(stdout,argv[1],argv[2]); return 0;}
'''


class Build:
    def __init__(self, base, source_dir=HERE, cflags=()):
        self.base = base
        (base / "wrapper_target.c").write_bytes((source_dir / "wrapper_target.c").read_bytes())
        (base / "mex.h").write_text("typedef char mxArray;\nint mxIsChar(const mxArray *);\n"
                                    "char *mxArrayToString(const mxArray *);\nvoid mxFree(void *);\n"
                                    "void mexErrMsgIdAndTxt(const char *, const char *);\n")
        (base / "main.c").write_text(MAIN)
        subprocess.run([*CC, *cflags, "-I" + str(base), str(base / "main.c"), "-ldl", "-o", str(base / "probe")],
                       check=True)

    def lib(self, path, code, opt="-O2", link=()):
        src = path.with_suffix(".c")
        path.parent.mkdir(parents=True, exist_ok=True)
        src.write_text(code)
        subprocess.run([*CC, opt, "-shared", "-fPIC", str(src), "-ldl", *link, "-o", str(path)], check=True)
        return path


def probe_records(provider):
    st = provider.stat()
    data = provider.read_bytes()
    return "\n".join([f"library\t{provider}\t{st.st_dev}\t{st.st_ino}\t{st.st_size}",
                      f"digest\tprecheck\t{provider}\t{hashlib.sha256(data).hexdigest()}\t{len(data)}",
                      f"query\tMKL_Get_Max_Threads\t1\t{provider}"]) + "\n"


class WrapperTargetTests(unittest.TestCase):
    optimize = False

    DEREF = {"deref": ("provider", {}), "deref_endbr": ("provider", {"endbr": True}), "deref_null": ("null", {}),
             "deref_stub": ("stub", {}), "deref_exec_vector": ("function", {}), "deref_null_slot": ("null", {"slot": 0}),
             "deref_bad_slot": ("null", {"slot": 16}), "deref_decoy": ("decoy", {}),
             "deref_outside": ("outside", {}), "deref_interposed": ("provider", {})}

    def scenario(self, shape, call_after=True, call_before=False, source_dir=HERE, cflags=()):
        with tempfile.TemporaryDirectory(prefix="wrapper-target-") as tmp:
            base = pathlib.Path(tmp).resolve()
            build = Build(base, source_dir, cflags)
            root = base / "matlab"
            g = root / "bin" / "glnxa64"
            provider = build.lib(g / "mkl.so", PROVIDER, "-O0")
            other = build.lib(g / "libother_blas.so", OTHER, "-O0")
            blas_names, lapack_names = ["dgemm_", "ddot_"], ["dgeqrf_", "dpotrf_"]
            preload = []
            if shape in ("table", "table_ibt"):
                ibt = ("-fcf-protection=full",) if shape == "table_ibt" else ()
                blas = build.lib(g / "libmwblas.so", table_wrapper(blas_names, provider), "-O2", link=ibt)
                lapack = build.lib(g / "libmwlapack.so", table_wrapper(lapack_names, provider), "-O2", link=ibt)
            elif shape == "asm_mov":
                blas = build.lib(g / "libmwblas.so", asm_wrapper(blas_names, provider))
                lapack = build.lib(g / "libmwlapack.so", asm_wrapper(lapack_names, provider, bnd=True))
            elif shape == "table_unused":
                blas = build.lib(g / "libmwblas.so", table_wrapper(blas_names, provider))
                lapack = build.lib(g / "libmwlapack.so", table_wrapper(lapack_names, provider))
            elif shape in ("plt_now", "plt_lazy"):
                # A provider linked as a dependency joins the global scope, so here it exports only
                # its internal names; otherwise the global dgeqrf_ would be the provider, not the wrapper.
                provider = build.lib(g / "mkl.so", IMPL_ONLY, "-O0")
                link = [str(provider), "-Wl,-rpath," + str(g), "-Wl,-z," + ("lazy" if shape == "plt_lazy" else "now")]
                blas = build.lib(g / "libmwblas.so", plt_wrapper(blas_names), link=link)
                lapack = build.lib(g / "libmwlapack.so", plt_wrapper(lapack_names), link=link)
            elif shape in self.DEREF:
                fill, extra = self.DEREF[shape]
                target, symbols = provider, None
                if fill == "decoy":
                    fill, target = "provider", other
                if fill == "outside":
                    fill, target, symbols = "provider", build.lib(base / "outside" / "libmwglue.so", table_wrapper(
                        ["glue_dgemm", "glue_ddot", "glue_dgeqrf", "glue_dpotrf"], provider,
                        ["dgemm_", "ddot_", "dgeqrf_", "dpotrf_"]), "-O2"), ["glue_dgemm", "glue_ddot"]
                if shape == "deref_interposed":
                    preload.append(str(build.lib(g / "libmwinterpose.so", interposer(blas_names + lapack_names, provider))))
                blas = build.lib(g / "libmwblas.so", deref_wrapper(blas_names, fill, target, symbols, **extra))
                lapack_symbols = None if symbols is None else ["glue_dgeqrf", "glue_dpotrf"]
                lapack = build.lib(g / "libmwlapack.so", deref_wrapper(lapack_names, fill, target, lapack_symbols, **extra))
            elif shape == "decoy":
                blas = build.lib(g / "libmwblas.so", table_wrapper(blas_names, other))
                lapack = build.lib(g / "libmwlapack.so", table_wrapper(lapack_names, provider))
            elif shape in ("chain", "chain_outside"):
                glue_dir = g if shape == "chain" else base / "outside"
                glue = build.lib(glue_dir / "libmwglue.so", table_wrapper(["glue_dgemm", "glue_ddot"], provider,
                                                                          ["dgemm_", "ddot_"]))
                blas = build.lib(g / "libmwblas.so", table_wrapper(blas_names, glue, ["glue_dgemm", "glue_ddot"]))
                lapack = build.lib(g / "libmwlapack.so", table_wrapper(lapack_names, provider))
            elif shape == "complex":
                blas = build.lib(g / "libmwblas.so", complex_wrapper(blas_names, provider), "-O0")
                lapack = build.lib(g / "libmwlapack.so", table_wrapper(lapack_names, provider))
            elif shape in ("missing_lapack", "unloaded_lapack"):
                blas = build.lib(g / "libmwblas.so", table_wrapper(blas_names, provider))
                lapack = None
                if shape == "unloaded_lapack":
                    build.lib(g / "libmwlapack.so", table_wrapper(lapack_names, provider))
            else:
                raise AssertionError(shape)
            out = base / "out"
            out.mkdir()
            libs = preload + [str(blas)] + ([str(lapack)] if lapack else [])
            for phase, call in (("before", call_before), ("after", call_after)):
                r = subprocess.run([str(base / "probe"), str(root), str(provider), "1" if call else "0", *libs],
                                   capture_output=True, text=True, check=True)
                (out / f"wrapper_{phase}.tsv").write_text(r.stdout)
                (out / f"mkl_{phase}.tsv").write_text(probe_records(provider))
            flags = ["-I", "-O"] if self.optimize else ["-I"]
            r = subprocess.run([sys.executable, *flags, str(source_dir / "wrapper_target.py"), str(out), str(root)],
                               capture_output=True, text=True)
            return r.returncode, (out / "wrapper_target.txt").read_text() if (out / "wrapper_target.txt").exists() else "", \
                (out / "wrapper_after.tsv").read_text()

    def proven(self, shape, **kw):
        code, verdict, raw = self.scenario(shape, **kw)
        self.assertEqual(code, 0, verdict + raw)
        self.assertTrue(verdict.startswith("WRAPPER_TARGETS_PROVIDER | "), verdict + raw)
        return verdict, raw

    def unproven(self, shape, reason, **kw):
        code, verdict, raw = self.scenario(shape, **kw)
        self.assertEqual(code, 0, verdict + raw)
        self.assertTrue(verdict.startswith("WRAPPER_TARGET_UNPROVEN: "), verdict + raw)
        self.assertIn(reason, verdict, raw)

    def test_pointer_table_wrapper_reaches_provider_export(self):
        verdict, raw = self.proven("table")
        self.assertIn("dgemm_=dgemm_ (export", verdict)
        self.assertIn("\tprovider\t", raw)

    def test_bound_plt_wrapper_reaches_provider_internal_symbol(self):
        verdict, _ = self.proven("plt_now")
        self.assertIn("dgemm_=mkl_impl_dgemm (internal", verdict)

    def test_lazy_plt_unbound_before_first_call_fails_closed(self):
        self.unproven("plt_lazy", "ends lazy_unbound", call_before=False)
        self.proven("plt_lazy", call_before=True)

    def test_decoy_library_fails(self):
        self.unproven("decoy", "dgemm_ ends undecoded in")

    def test_chain_through_matlab_object(self):
        verdict, _ = self.proven("chain")
        self.assertIn("2 hops", verdict)

    def test_chain_outside_matlab_root_fails(self):
        self.unproven("chain_outside", "hop outside MATLAB root")

    def test_undecodable_wrapper_fails(self):
        self.unproven("complex", "dgemm_ ends undecoded")

    def test_missing_wrapper_fails(self):
        self.unproven("missing_lapack", "wrapper_unavailable dgeqrf_")
        self.unproven("unloaded_lapack", "wrapper_unloaded dgeqrf_")

    def test_double_indirection_through_the_wrapper_vector_reaches_provider(self):
        # mov GOT(dgemm_vector)(%rip),%rax; jmp *(%rax), the pattern of run 46316546091.
        verdict, raw = self.proven("deref")
        self.assertIn("\tmov_rax_jmp_deref\t", raw)
        self.assertIn("\t48 8b 05".replace(" ", ""), raw)
        self.assertEqual(raw.count("\nvector\t"), 4)
        self.assertEqual(raw.count("\town\n"), 4)
        self.assertIn("dgemm_=dgemm_ (export, 1 hops)", verdict)

    def test_double_indirection_with_endbr64(self):
        verdict, raw = self.proven("deref_endbr")
        self.assertIn("\tf30f1efa488b05", raw)

    def test_double_indirection_is_unproven_until_the_vector_is_filled(self):
        # Before any BLAS call a lazily filled vector holds nothing useful: NULL, or a stub inside the wrapper.
        self.unproven("deref_null", "dgemm_ ends null_vector in", call_after=False)
        self.unproven("deref_null", "(the vector variable is NULL (not filled))", call_after=False)
        self.unproven("deref_stub", "dgemm_ ends unfilled_vector in", call_after=False)
        self.unproven("deref_stub", "still points into the wrapper itself", call_after=False)

    def test_double_indirection_null_or_unmapped_slot(self):
        self.unproven("deref_null_slot", "dgemm_ ends null_slot in", call_after=False)
        self.unproven("deref_bad_slot", "dgemm_ ends unmapped_vector in", call_after=False)
        # a "vector" that lies in an executable mapping is code, not the wrapper's data variable
        self.unproven("deref_exec_vector", "dgemm_ ends unmapped_vector in", call_after=False)

    def test_double_indirection_decoy_and_outside_root(self):
        self.unproven("deref_decoy", "dgemm_ ends undecoded in")
        self.unproven("deref_outside", "hop outside MATLAB root")

    def test_double_indirection_through_a_foreign_vector_variable_fails(self):
        # An earlier global library defines dgemm_vector too: the GOT binds there, so the pointer read is not the
        # wrapper's own, even though it is filled with the provider's function.
        self.unproven("deref_interposed", "vector is not the wrapper's own", call_after=False)

    def test_endbr64_forwarder(self):
        verdict, raw = self.proven("table_ibt")
        self.assertIn("\tf30f1efa", raw)

    def test_mov_register_jump_forwarders(self):
        verdict, raw = self.proven("asm_mov")
        self.assertIn("\tmov_rax_jmp\t", raw)
        self.assertIn("\tmov_r11_jmp\t", raw)
        self.assertIn("\tbnd_jmp_slot\t", raw)
        self.assertIn("\tf30f1efaf2ff25", raw)


    def tamper(self, phase, old, new, reason, verdict_prefix="WRAPPER_TARGET_UNPROVEN: ", exit_code=0, deref=False):
        with tempfile.TemporaryDirectory(prefix="wrapper-target-tamper-") as tmp:
            base = pathlib.Path(tmp).resolve()
            build = Build(base)
            root = base / "matlab"; g = root / "bin" / "glnxa64"
            provider = build.lib(g / "mkl.so", PROVIDER, "-O0")
            if deref:
                blas = build.lib(g / "libmwblas.so", deref_wrapper(["dgemm_", "ddot_"], "provider", provider))
                lapack = build.lib(g / "libmwlapack.so", deref_wrapper(["dgeqrf_", "dpotrf_"], "provider", provider))
            else:
                blas = build.lib(g / "libmwblas.so", table_wrapper(["dgemm_", "ddot_"], provider))
                lapack = build.lib(g / "libmwlapack.so", table_wrapper(["dgeqrf_", "dpotrf_"], provider))
            out = base / "out"; out.mkdir()
            for ph in ("before", "after"):
                r = subprocess.run([str(base / "probe"), str(root), str(provider), "0", str(blas), str(lapack)],
                                   capture_output=True, text=True, check=True)
                text = r.stdout
                if ph == phase:
                    text = old(text, provider, root) if callable(old) else text.replace(old, new.format(p=provider, g=g), 1)
                (out / f"wrapper_{ph}.tsv").write_text(text)
                (out / f"mkl_{ph}.tsv").write_text(probe_records(provider))
            flags = ["-I", "-O"] if self.optimize else ["-I"]
            r = subprocess.run([sys.executable, *flags, str(HERE / "wrapper_target.py"), str(out), str(root)],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, exit_code, r.stdout + r.stderr)
            if exit_code == 0:
                verdict = (out / "wrapper_target.txt").read_text()
                self.assertTrue(verdict.startswith(verdict_prefix), verdict)
                self.assertIn(reason, verdict)
            else:
                self.assertIn(reason, r.stderr)

    def test_reader_rejects_tampered_records(self):
        def edit(pattern, replace):
            def f(text, provider, root):
                lines = text.split("\n")
                hit = next(i for i, line in enumerate(lines) if line.startswith(pattern))
                new = replace(lines[hit], provider, root)
                if new is None:
                    del lines[hit]
                else:
                    lines[hit] = new
                return "\n".join(lines)
            return f
        cases = [
            ("after", edit("wrapper\tdgemm_", lambda l, p, r: l.replace("libmwblas.so", "libmwblas2.so")), "wrapper path"),
            ("before", edit("provider\t", lambda l, p, r: l.rsplit("\t", 2)[0] + "\t1\t2"), "provider record"),
            ("after", edit("target\tddot_", lambda l, p, r: l.replace(str(p), str(r / "bin/glnxa64/libmwblas.so"))), "ddot_ provider target record"),
            ("after", edit("hop\tdgemm_", lambda l, p, r: l.replace("\t0\t", "\t1\t", 1)), "dgemm_ hop"),
            ("after", edit("slot\tdgeqrf_", lambda l, p, r: l.replace(str(r), "/elsewhere")), "slot outside MATLAB root"),
            ("before", edit("hop\tdpotrf_", lambda l, p, r: l.replace("jmp_slot", "jmp_rel32")), "dpotrf_ slot\n"),
            ("after", edit("entry\tdgemm_", lambda l, p, r: l.replace("r-xp", "rw-p")), "entry not executable"),
            ("after", edit("export\tddot_", lambda l, p, r: l.rsplit("\t", 1)[0] + "\t1"), "dispatch chain changed"),
            ("before", edit("wrapper\tdpotrf_", lambda l, p, r: l.rsplit("\t", 1)[0] + "\t1"), "wrapper identity changed"),
        ]
        deref_cases = [
            ("after", edit("vector\tdgemm_", lambda l, p, r: l.replace("\town", "\tforeign")), "vector is not the wrapper's own"),
            ("after", edit("vector\tddot_", lambda l, p, r: l.replace(str(r), "/elsewhere")), "vector outside MATLAB root"),
            ("after", edit("vector\tdgeqrf_", lambda l, p, r: l.replace("\t0\t", "\t1\t", 1)), "dgeqrf_ vector"),
            ("before", edit("vector\tdgemm_", lambda l, p, r: l.rsplit("\t", 1)[0] + "\tsomething"), "dgemm_ vector"),
            # a vector row after a hop that is not a double indirection
            ("after", edit("hop\tdgemm_", lambda l, p, r: l.replace("mov_rax_jmp_deref", "jmp_slot")), "dgemm_ vector\n"),
            # a second vector row for one hop
            ("after", edit("vector\tddot_", lambda l, p, r: l + "\n" + l), "ddot_ vector\n"),
            # a double indirection whose vector row is missing
            ("before", edit("vector\tdgeqrf_", lambda l, p, r: None), "dgeqrf_ vector count"),
        ]
        for phase, change, reason in cases:
            with self.subTest(reason=reason):
                self.tamper(phase, change, None, reason)
        for phase, change, reason in deref_cases:
            with self.subTest(reason=reason, shape="deref"):
                self.tamper(phase, change, None, reason, deref=True)
        for phase, change, reason in [
            ("before", edit("vector\tdpotrf_", lambda l, p, r: l + "\textra"), "vector record"),
        ]:
            with self.subTest(reason=reason, shape="deref"):
                self.tamper(phase, change, None, reason, exit_code=1, deref=True)
        for phase, change, reason in [
            ("after", edit("target\tdgemm_", lambda l, p, r: "bogus\t" + l), "unknown record"),
            ("before", edit("wrapper_target_end", lambda l, p, r: ""), "framing"),
        ]:
            with self.subTest(reason=reason):
                if reason == "framing":
                    self.tamper(phase, change, None, reason)
                else:
                    self.tamper(phase, change, None, reason, exit_code=1)


class WrapperTargetOptimizedTests(WrapperTargetTests):
    optimize = True


if __name__ == "__main__":
    unittest.main()
