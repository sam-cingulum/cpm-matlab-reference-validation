#!/usr/bin/env python3
"""Tests for inventory_receipt.py, the inventory workflow and inventory.sh.

Run: python3 -B test_inventory_receipt.py   (also with -O)

fixtures/ holds real tool output captured in ubuntu:22.04 (strace 5.16,
binutils 2.38) and ubuntu:24.04 (strace 6.8, binutils 2.42) containers
running inventory.sh on a stand-in install: the two execve traces whole, and
the first 40 .dynsym rows (header count set to 40) and first nm lines of the
stand-in libiomp5.so. Other library views are synthetic, in the same
column layout.
"""
import importlib.util
import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("inventory_receipt", HERE / "inventory_receipt.py")
m = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(m)
WORKFLOW = HERE.parent.parent / ".github/workflows/matlab-r2026b-mkl-export-inventory.yml"
ROOT = "/opt/hostedtoolcache/MATLAB/2026.2.999/x64"
FLAVOURS = ("ubuntu-22.04", "ubuntu-24.04")


def dynsym(rows):
    """readelf -W --dyn-syms layout: (name, type, bind, vis, ndx, size)."""
    out = ["", f"Symbol table '.dynsym' contains {len(rows) + 1} entries:",
           "   Num:    Value          Size Type    Bind   Vis      Ndx Name",
           "     0: 0000000000000000     0 NOTYPE  LOCAL  DEFAULT  UND "]
    for i, (name, kind, bind, vis, ndx, size) in enumerate(rows, 1):
        value = 0 if ndx == "UND" else 0x1000 * i
        out.append(f"{i:6d}: {value:016x} {size:>5} {kind:<7} {bind:<6} {vis:<8} {ndx:>3} {name}")
    return "\n".join(out) + "\n"


MKL_DYNSYM = dynsym([
    ("getenv@GLIBC_2.2.5 (2)", "FUNC", "GLOBAL", "DEFAULT", "UND", 0),
    ("MKL_Get_Version_String", "FUNC", "GLOBAL", "DEFAULT", "12", 48),
    ("MKL_CBWR_Get", "FUNC", "GLOBAL", "DEFAULT", "12", 32),
    ("mkl_get_max_threads", "FUNC", "GLOBAL", "DEFAULT", "12", 16),
    ("MKL_Domain_Get_Max_Threads", "FUNC", "GLOBAL", "DEFAULT", "UND", 0),
    ("MKL_Get_Dynamic", "OBJECT", "GLOBAL", "DEFAULT", "20", 4),
    ("dgemm_", "FUNC", "GLOBAL", "DEFAULT", "12", "0x1e8480"),
    ("mkl_cbwr_get_", "IFUNC", "WEAK", "PROTECTED", "12", 16),
])
MKL_NM_DEFINED = (
    "0000000000002000 T MKL_Get_Version_String\n"
    "0000000000003000 T MKL_CBWR_Get\n"
    "0000000000004000 T mkl_get_max_threads\n"
    "0000000000006000 D MKL_Get_Dynamic\n"
    "0000000000007000 T dgemm_\n"
    "0000000000008000 i mkl_cbwr_get_\n"
)
MKL_NM_UNDEFINED = "                 U MKL_Domain_Get_Max_Threads\n                 U getenv@GLIBC_2.2.5\n"
SMALL_DYNSYM = dynsym([
    ("dgemm_", "FUNC", "GLOBAL", "DEFAULT", "UND", 0),
    ("mkl_cbwr_set", "FUNC", "GLOBAL", "DEFAULT", "UND", 0),
    # GNU_UNIQUE (STB_LOOS 10) objects: libmwblas, libmwlapack and libmwmathspec of R2026b each have 8.
    ("_ZN7example6detail6staticE", "OBJECT", "<OS specific>: 10", "DEFAULT", "27", 16),
    ("_ZGVN7example6detail6staticE", "OBJECT", "<OS specific>: 10", "DEFAULT", "27", 8),
])
SMALL_NM_UNDEFINED = "                 U dgemm_\n                 U mkl_cbwr_set\n"
DYNAMIC = (
    "ELF Header:\n  Type:                              DYN (Shared object file)\n\n"
    "Dynamic section at offset 0x1000 contains 3 entries:\n"
    "  Tag        Type                         Name/Value\n"
    " 0x0000000000000001 (NEEDED)             Shared library: [libiomp5.so]\n"
    " 0x000000000000000e (SONAME)             Library soname: [{soname}]\n"
    " 0x000000000000001d (RUNPATH)            Library runpath: [$ORIGIN]\n"
)
STRINGS = "MKL_CBWR\nMKL_CBWR_BRANCH\nCNR branch auto\nMKL_NUM_THREADS=%d\nKMP_AFFINITY\nGLIBC_2.2.5\n"
PROCS = (
    "1\tsystemd\t/usr/lib/systemd/systemd\n2\tkthreadd\t-\n"
    "900\tRunner.Worker\t/home/runner/actions-runner/bin/Runner.Worker\n"
    "950\tnode\t/home/runner/actions-runner/externals/node20/bin/node\n"
)
NO_MATLAB = (
    "home_matlab_before_setup\tabsent\n"
    f"path_removed\t{ROOT}/bin\n"
    "path_removed\t/opt/hostedtoolcache/matlab-batch/v1/x64\n"
    "path_command_matlab\tabsent\npath_command_matlab-batch\tabsent\npath_command_mpm\tabsent\n"
    "traced_exit\t0\nhome_matlab_after_inventory\tabsent\n"
)
DIGEST = "ab" * 32


def write(path, text, binary=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    if binary:
        path.write_bytes(text)
    else:
        path.write_bytes(text.encode("utf-8"))


def fixture(tmp, flavour="ubuntu-24.04"):
    out = Path(tmp) / "out"
    fx = HERE / "fixtures"
    identity = (
        "run=46300000000\nattempt=1\nref=refs/heads/main\n"
        f"head={'c' * 40}\njob=inventory\nos={flavour}\nArchitecture:                         x86_64\n"
        "Model name:                           AMD EPYC 9V74 80-Core Processor\n"
        "Linux fv-az1 6.8.0-1017-azure #20-Ubuntu SMP x86_64 GNU/Linux\n"
        f"{'d' * 64}  {ROOT}/bin/glnxa64/libmwmathspec.so\nroot={ROOT}\n"
    )
    write(out / "identity.txt", identity)
    write(out / "no_matlab.txt", NO_MATLAB)
    for phase in m.PHASES:
        write(out / f"procs-{phase}.tsv", PROCS)
    write(out / "execve.trace", (fx / f"execve-{flavour}.trace").read_text())
    write(out / "inventory_root.txt", ROOT + "\n")
    write(out / "tools.txt", "GNU readelf (GNU Binutils) 2.42\n")
    write(out / "targets.tsv", "".join(f"present\t{rel}\n" for rel in m.TARGETS))
    files = sorted(m.TARGETS + ("bin/glnxa64/blas.spec",), key=lambda s: s.encode())
    write(out / "files.tsv", "".join(
        f"{rel}\t{1000 + i}\t{m.MATHSPEC_SHA256 if rel.endswith('libmwmathspec.so') else DIGEST}\n"
        for i, rel in enumerate(files)))
    for rel in m.TARGETS:
        base = rel.rsplit("/", 1)[-1]
        lib = out / "lib"
        if base == "mkl.so":
            views = (MKL_DYNSYM, MKL_NM_DEFINED, MKL_NM_UNDEFINED, STRINGS)
        elif base == "libiomp5.so":
            views = ((fx / f"dynsym-{flavour}.txt").read_text(), (fx / f"nm-defined-{flavour}.txt").read_text(),
                     (fx / f"nm-undefined-{flavour}.txt").read_text(), "omp_get_max_threads\n")
        else:
            views = (SMALL_DYNSYM, "", SMALL_NM_UNDEFINED, "mkl.so\n")
        write(lib / f"{base}.dynsym.txt", views[0])
        write(lib / f"{base}.nm-defined.txt", views[1])
        write(lib / f"{base}.nm-undefined.txt", views[2])
        write(lib / f"{base}.strings.txt", views[3])
        write(lib / f"{base}.dynamic.txt", DYNAMIC.replace("{soname}", base))
        write(lib / f"{base}.versions.txt", "\nVersion symbols section '.gnu.version' contains 3 entries:\n")
    scanned = [f"elf\t{rel}" for rel in m.TARGETS] + ["not_elf\tbin/glnxa64/notes.so", "elf\tbin/glnxa64/libmwfoo.so"]
    write(out / "scanned.tsv", "\n".join(scanned) + "\n")
    write(out / "symbols.tsv", (
        "bin/glnxa64/libmwblas.so\t                 U mkl_cbwr_set\n"
        "bin/glnxa64/libmwfoo.so\t                 U MKL_Set_Num_Threads\n"
        "bin/glnxa64/libmwfoo.so\t                 w omp_get_max_threads@VERS_1.0\n"
        "bin/glnxa64/mkl.so\t0000000000003000 T MKL_CBWR_Get\n"
        "bin/glnxa64/mkl.so\t0000000000004000 T mkl_get_max_threads\n"
        "sys/os/glnxa64/libiomp5.so\t0000000000005000 T omp_get_max_threads@@VERSION\n"
    ))
    write(out / "text/references.txt", f"{ROOT}/bin/matlab:12:export KMP_STACKSIZE=1M\n")
    write(out / "text/references.status", "grep_exit\t0\n")
    return out


def run(out):
    return m.receipt(out)


def main_quiet(argv):
    with contextlib.redirect_stdout(io.StringIO()):
        return m.main(argv)


class ValidFixture(unittest.TestCase):
    def test_both_flavours_pass_and_report_facts(self):
        for flavour in FLAVOURS:
            with self.subTest(flavour=flavour), tempfile.TemporaryDirectory() as tmp:
                result = run(fixture(tmp, flavour))
                self.assertEqual(result["no_matlab"], "MATLAB_EXECUTION_EXCLUDED", result["no_matlab_reasons"])
                self.assertEqual(result["inventory"], "INVENTORY_COMPLETE", result["inventory_reasons"])
                self.assertEqual(result["identity"]["cpu_model"], "AMD EPYC 9V74 80-Core Processor")
                self.assertEqual(result["identity"]["os"], flavour)
                mkl = result["report"]["targets"]["bin/glnxa64/mkl.so"]
                probe = mkl["probe_names"]
                self.assertTrue(probe["MKL_Get_Version_String"]["exported_function"])
                self.assertTrue(probe["MKL_CBWR_Get"]["exported_function"])
                self.assertEqual(probe["MKL_Get_Max_Threads"]["readelf"], "absent")
                self.assertFalse(probe["MKL_Get_Max_Threads"]["exported_function"])
                self.assertEqual(probe["MKL_Domain_Get_Max_Threads"]["readelf"], "FUNC/GLOBAL/DEFAULT/UND")
                self.assertEqual(probe["MKL_Domain_Get_Max_Threads"]["nm_undefined"], "U")
                self.assertFalse(probe["MKL_Domain_Get_Max_Threads"]["exported_function"])
                self.assertEqual(mkl["interest_imports"], ["MKL_Domain_Get_Max_Threads"])
                self.assertEqual(mkl["interest_exports"], ["MKL_CBWR_Get", "MKL_Get_Version_String",
                                                           "mkl_cbwr_get_", "mkl_get_max_threads"])
                self.assertFalse(probe["MKL_Get_Dynamic"]["exported_function"])
                self.assertEqual(probe["MKL_Get_Dynamic"]["readelf"], "OBJECT/GLOBAL/DEFAULT/defined")
                self.assertEqual(probe["MKL_Get_Dynamic"]["nm_defined"], "D")
                self.assertEqual(mkl["probe_name_variants"], ["mkl_cbwr_get_", "mkl_get_max_threads"])
                self.assertEqual(mkl["needed"], ["libiomp5.so"])
                self.assertEqual(mkl["soname"], "mkl.so")
                self.assertEqual(mkl["runpath"], ["$ORIGIN"])
                self.assertEqual(result["report"]["importers"]["mkl_cbwr_set"], ["bin/glnxa64/libmwblas.so"])
                self.assertEqual(result["report"]["importers"]["omp_get_max_threads"], ["bin/glnxa64/libmwfoo.so"])
                self.assertEqual(result["report"]["definers"]["omp_get_max_threads"], ["sys/os/glnxa64/libiomp5.so"])
                self.assertEqual(result["report"]["probe_name_definers"],
                                 {"MKL_CBWR_Get": ["bin/glnxa64/mkl.so"], "mkl_get_max_threads": ["bin/glnxa64/mkl.so"]})
                self.assertIn("CNR branch auto", result["report"]["mkl_strings"]["cbwr_cnr_lines"])
                self.assertIn("MKL_CBWR_BRANCH", result["report"]["mkl_strings"]["env_like_names"])
                self.assertEqual(result["report"]["elf_files_scanned"], 7)
                self.assertEqual(main_quiet([str(Path(tmp) / "out"), "--write", str(Path(tmp) / "r.json")]), 0)
                self.assertEqual(json.loads((Path(tmp) / "r.json").read_text())["no_matlab"], "MATLAB_EXECUTION_EXCLUDED")


def edit(path, fn):
    path.write_bytes(fn(path.read_bytes()))


def text_edit(fn):
    return lambda data: fn(data.decode("utf-8")).encode("utf-8")


ENV_LINE = '1   execve("/usr/bin/env", ["env"], 0x1 /* 3 vars */) = 0\n'


def exec_line(path, result="0", pid="777"):
    return f'{pid}   execve("{path}", ["x"], 0x1 /* 6 vars */) = {result}\n'


NO_MATLAB_CASES = [
    ("matlab exec", "execve.trace", text_edit(lambda t: t + exec_line(f"{ROOT}/bin/glnxa64/MATLAB")), "MATLAB exec attempt"),
    ("matlab-batch exec", "execve.trace", text_edit(lambda t: t + exec_line("/opt/hostedtoolcache/matlab-batch/v1/x64/matlab-batch")), "MATLAB exec attempt"),
    ("failed matlab attempt", "execve.trace", text_edit(lambda t: t + exec_line("/usr/bin/matlab", "-1 ENOENT (No such file or directory)")), "MATLAB exec attempt"),
    ("service host", "execve.trace", text_edit(lambda t: t + exec_line("/usr/bin/MathWorksServiceHost")), "MATLAB exec attempt"),
    ("mpm", "execve.trace", text_edit(lambda t: t + exec_line("/usr/bin/mpm")), "MATLAB exec attempt"),
    ("failed attempt in cache", "execve.trace", text_edit(lambda t: t + exec_line(f"{ROOT}/bin/glnxa64/helper", "-1 ENOENT (No such file or directory)")), "MATLAB exec attempt"),
    ("unlisted tool", "execve.trace", text_edit(lambda t: t + exec_line("/usr/bin/python3")), "outside the allowlist"),
    ("tool outside bin", "execve.trace", text_edit(lambda t: t + exec_line("/usr/local/bin/nm")), "outside the allowlist"),
    ("tool in tmp", "execve.trace", text_edit(lambda t: t + exec_line("/tmp/readelf")), "outside the allowlist"),
    ("nested tool path", "execve.trace", text_edit(lambda t: t + exec_line("/usr/bin/x/nm")), "outside the allowlist"),
    ("unfinished never resumed", "execve.trace", text_edit(lambda t: t + '888   execve("/usr/bin/nm", ["nm"], 0x1 /* 6 vars */ <unfinished ...>\n'), "never finished"),
    ("resumed matlab", "execve.trace", text_edit(lambda t: t + f'888   execve("{ROOT}/bin/matlab", ["m"], 0x1 <unfinished ...>\n888   <... execve resumed>) = 0\n'), "MATLAB exec attempt"),
    ("double unfinished", "execve.trace", text_edit(lambda t: t + '888   execve("/usr/bin/nm", ["nm"] <unfinished ...>\n888   execve("/usr/bin/nm", ["nm"] <unfinished ...>\n888   <... execve resumed>) = 0\n'), "second unfinished"),
    ("resumed without start", "execve.trace", text_edit(lambda t: t + "889   <... execve resumed>) = 0\n"), "no start"),
    ("bad result", "execve.trace", text_edit(lambda t: t + '890   execve("/usr/bin/nm", ["nm"]) = ?\n'), "unparsed execve result"),
    ("bad resumed result", "execve.trace", text_edit(lambda t: t + '891   execve("/usr/bin/nm", ["nm"] <unfinished ...>\n891   <... execve resumed>) = ?\n'), "unparsed execve result"),
    ("escaped path", "execve.trace", text_edit(lambda t: t + '892   execve("/usr/bin/n\\x6d", ["nm"]) = 0\n'), "unparsed execve record"),
    ("execveat of matlab", "execve.trace", text_edit(lambda t: t + f'893   execveat(AT_FDCWD, "{ROOT}/bin/matlab", ["m"], 0x1 /* 3 vars */, 0) = 0\n'), "MATLAB exec attempt"),
    ("failed execveat of matlab", "execve.trace", text_edit(lambda t: t + f'893   execveat(AT_FDCWD, "{ROOT}/bin/matlab", ["m"], 0x1 /* 3 vars */, 0) = -1 ENOENT (No such file or directory)\n'), "MATLAB exec attempt"),
    ("execveat relative to a descriptor", "execve.trace", text_edit(lambda t: t + '893   execveat(3</tmp/x>, "matlab", ["m"], 0x1 /* 3 vars */, 0) = 0\n'), "not named by an absolute path"),
    ("fexecve", "execve.trace", text_edit(lambda t: t + '893   execveat(5, "", ["m"], 0x1 /* 3 vars */, AT_EMPTY_PATH) = 0\n'), "not named by an absolute path"),
    ("execveat unlisted tool", "execve.trace", text_edit(lambda t: t + '893   execveat(AT_FDCWD, "/usr/bin/python3", ["p"], 0x1 /* 3 vars */, 0) = 0\n'), "outside the allowlist"),
    ("execveat resumed matlab", "execve.trace", text_edit(lambda t: t + f'894   execveat(AT_FDCWD, "{ROOT}/bin/matlab", ["m"], 0x1 <unfinished ...>\n894   <... execveat resumed>) = 0\n'), "MATLAB exec attempt"),
    ("execveat unfinished", "execve.trace", text_edit(lambda t: t + '894   execveat(AT_FDCWD, "/usr/bin/nm", ["nm"], 0x1 <unfinished ...>\n'), "never finished"),
    ("failed attempt, double slash", "execve.trace", text_edit(lambda t: t + exec_line("/opt/hostedtoolcache//MATLAB/2026.2.999/x64/bin/glnxa64/helper", "-1 ENOENT (No such file or directory)")), "MATLAB exec attempt"),
    ("failed attempt, dot-dot", "execve.trace", text_edit(lambda t: t + exec_line("/usr/bin/../../opt/hostedtoolcache/MATLAB/2026.2.999/x64/bin/helper", "-1 ENOENT (No such file or directory)")), "MATLAB exec attempt"),
    ("failed attempt, dot", "execve.trace", text_edit(lambda t: t + exec_line("/opt/hostedtoolcache/./matlab-batch/v1/x64/matlab-batch", "-1 ENOENT (No such file or directory)")), "MATLAB exec attempt"),
    ("failed attempt, leading double slash", "execve.trace", text_edit(lambda t: t + exec_line("//opt/hostedtoolcache/MATLAB/2026.2.999/x64/bin/helper", "-1 ENOENT (No such file or directory)")), "MATLAB exec attempt"),
    ("snapshot exe, double slash", "procs-after_setup.tsv", text_edit(lambda t: t + "4007\tx\t/opt/hostedtoolcache//MATLAB/2026.2.999/x64/bin/glnxa64/helper\n"), "MATLAB process"),
    ("first exec not env", "execve.trace", text_edit(lambda t: exec_line("/usr/bin/bash", pid="5") + t), "not env"),
    ("no readelf", "execve.trace", text_edit(lambda t: "".join(line for line in t.splitlines(True) if "/usr/bin/readelf" not in line)), "readelf never ran"),
    ("no strings", "execve.trace", text_edit(lambda t: "".join(line for line in t.splitlines(True) if "/usr/bin/strings" not in line)), "strings never ran"),
    ("no nm", "execve.trace", text_edit(lambda t: "".join(line for line in t.splitlines(True) if '"/usr/bin/nm"' not in line)), "nm never ran"),
    ("empty trace", "execve.trace", lambda d: b"", "no exec records"),
    ("crlf trace", "execve.trace", lambda d: d.replace(b"\n", b"\r\n"), "CR byte"),
    ("bad utf8 trace", "execve.trace", lambda d: d + b"\xff\n", "not strict UTF-8"),
    ("trace no final LF", "execve.trace", lambda d: d[:-1], "no final LF"),
    ("matlab comm before", "procs-before_setup.tsv", text_edit(lambda t: t + "4000\tMATLAB\t-\n"), "MATLAB process"),
    ("matlab exe after setup", "procs-after_setup.tsv", text_edit(lambda t: t + f"4001\tx\t{ROOT}/bin/glnxa64/MATLAB\n"), "MATLAB process"),
    ("service host after", "procs-after_inventory.tsv", text_edit(lambda t: t + "4002\tMathWorksServic\t/usr/bin/MathWorksServiceHost\n"), "MATLAB process"),
    ("batch exe", "procs-after_setup.tsv", text_edit(lambda t: t + "4003\tm\t/opt/hostedtoolcache/matlab-batch/v1/x64/matlab-batch\n"), "MATLAB process"),
    ("matlab basename exe", "procs-after_setup.tsv", text_edit(lambda t: t + "4004\tx\t/tmp/matlab_helper\n"), "MATLAB process"),
    ("cache exe plain name", "procs-after_setup.tsv", text_edit(lambda t: t + f"4006\tx\t{ROOT}/bin/glnxa64/helper\n"), "MATLAB process"),
    ("bad proc row", "procs-after_setup.tsv", text_edit(lambda t: t + "x\ty\n"), "expected pid, comm, exe"),
    ("empty exe", "procs-after_setup.tsv", text_edit(lambda t: t + "4005\tx\t\n"), "expected pid, comm, exe"),
    ("duplicate pid", "procs-after_setup.tsv", text_edit(lambda t: t + "1\tother\t-\n"), "duplicate pid"),
    ("empty snapshot", "procs-after_inventory.tsv", lambda d: b"", "empty"),
    ("crlf snapshot", "procs-before_setup.tsv", lambda d: d.replace(b"\n", b"\r\n"), "CR byte"),
    ("prefdir before", "no_matlab.txt", text_edit(lambda t: t.replace("home_matlab_before_setup\tabsent", "home_matlab_before_setup\tpresent")), "home_matlab_before_setup is present"),
    ("prefdir after", "no_matlab.txt", text_edit(lambda t: t.replace("home_matlab_after_inventory\tabsent", "home_matlab_after_inventory\tpresent")), "home_matlab_after_inventory is present"),
    ("traced exit", "no_matlab.txt", text_edit(lambda t: t.replace("traced_exit\t0", "traced_exit\t1")), "traced_exit is 1"),
    ("matlab on path", "no_matlab.txt", text_edit(lambda t: t.replace("path_command_matlab\tabsent", "path_command_matlab\tpresent")), "path_command_matlab is present"),
    ("missing record", "no_matlab.txt", text_edit(lambda t: t.replace("path_command_mpm\tabsent\n", "")), "path_command_mpm is missing"),
    ("missing after record", "no_matlab.txt", text_edit(lambda t: t.replace("home_matlab_after_inventory\tabsent\n", "")), "out of order"),
    ("reordered", "no_matlab.txt", text_edit(lambda t: t.replace("path_command_matlab\tabsent\npath_command_matlab-batch\tabsent\n", "path_command_matlab-batch\tabsent\npath_command_matlab\tabsent\n")), "out of order"),
    ("repeated", "no_matlab.txt", text_edit(lambda t: t + "traced_exit\t0\n"), "out of order"),
    ("removed late", "no_matlab.txt", text_edit(lambda t: t + f"path_removed\t{ROOT}/bin\n"), "out of order"),
    ("removed non-matlab", "no_matlab.txt", text_edit(lambda t: t.replace(f"path_removed\t{ROOT}/bin", "path_removed\t/usr/bin")), "not a MATLAB tool cache"),
    ("removed prefix lookalike", "no_matlab.txt", text_edit(lambda t: t.replace(f"path_removed\t{ROOT}/bin", "path_removed\t/opt/hostedtoolcache/MATLABX")), "not a MATLAB tool cache"),
    ("crlf record", "no_matlab.txt", lambda d: d.replace(b"\n", b"\r\n"), "CR byte"),
    ("three fields", "no_matlab.txt", text_edit(lambda t: t.replace("traced_exit\t0", "traced_exit\t0\tx")), "expected 2 non-empty fields"),
]


INVENTORY_CASES = [
    ("dynsym count", "lib/mkl.so.dynsym.txt", text_edit(lambda t: t.replace("contains 9 entries", "contains 10 entries")), "header says 10"),
    ("dynsym row", "lib/mkl.so.dynsym.txt", text_edit(lambda t: t.replace("FUNC    GLOBAL DEFAULT   12 MKL_CBWR_Get", "FUNC GLOBAL MKL_CBWR_Get")), "unparsed row"),
    ("dynsym numbering", "lib/mkl.so.dynsym.txt", text_edit(lambda t: t.replace("     3: ", "     4: ", 1)), "numbered 4"),
    ("dynsym two tables", "lib/mkl.so.dynsym.txt", text_edit(lambda t: t + t), "expected one .dynsym table"),
    ("dynsym preamble", "lib/mkl.so.dynsym.txt", text_edit(lambda t: "junk\n" + t), "text before the table"),
    ("dynsym no columns", "lib/mkl.so.dynsym.txt", text_edit(lambda t: t.replace("   Num:", "   Nom:")), "no column header"),
    ("dynsym final LF", "lib/mkl.so.dynsym.txt", lambda d: d[:-1], "no final LF"),
    ("dynsym utf8", "lib/libmwblas.so.dynsym.txt", lambda d: d + b"\xff", "not strict UTF-8"),
    ("nm line", "lib/mkl.so.nm-defined.txt", text_edit(lambda t: t + "garbage\n"), "unparsed nm line"),
    ("nm final LF", "lib/mkl.so.nm-undefined.txt", lambda d: d[:-1], "no final LF"),
    ("view missing", "lib/libmwlapack.so.strings.txt", None, "libmwlapack.so.strings.txt: missing"),
    ("versions missing", "lib/libiomp5.so.versions.txt", None, "missing"),
    ("target missing", "targets.tsv", text_edit(lambda t: t.replace("present\tbin/glnxa64/mkl.so", "missing\tbin/glnxa64/mkl.so")), "mkl.so missing from the install"),
    ("targets order", "targets.tsv", text_edit(lambda t: "".join(sorted(t.splitlines(True)))), "out of order"),
    ("target state", "targets.tsv", text_edit(lambda t: t.replace("present\tbin/glnxa64/mkl.so", "here\tbin/glnxa64/mkl.so")), "bad state"),
    ("targets crlf", "targets.tsv", lambda d: d.replace(b"\n", b"\r\n"), "CR byte"),
    ("files unsorted", "files.tsv", text_edit(lambda t: "".join(reversed(t.splitlines(True)))), "not sorted unique"),
    ("files duplicate", "files.tsv", text_edit(lambda t: t + t.splitlines(True)[-1]), "not sorted unique"),
    ("files digest", "files.tsv", text_edit(lambda t: t.replace(DIGEST, "AB" * 32, 1)), "bad size or digest"),
    ("files size", "files.tsv", text_edit(lambda t: t.replace("\t1000\t", "\t-1\t")), "bad size or digest"),
    ("mathspec digest", "files.tsv", text_edit(lambda t: t.replace(m.MATHSPEC_SHA256, "ee" * 32)), "not the pinned install"),
    ("target not in files", "files.tsv", text_edit(lambda t: "".join(line for line in t.splitlines(True) if "mkl.so" not in line)), "target bin/glnxa64/mkl.so not listed"),
    ("scanned state", "scanned.tsv", text_edit(lambda t: t.replace("not_elf\t", "maybe\t")), "bad state"),
    ("scanned repeat", "scanned.tsv", text_edit(lambda t: t + "not_elf\tbin/glnxa64/libmwfoo.so\n"), "repeated file"),
    ("target not scanned", "scanned.tsv", text_edit(lambda t: t.replace("elf\tbin/glnxa64/libmwlapack.so\n", "")), "scanned.tsv: target bin/glnxa64/libmwlapack.so not scanned as ELF"),
    ("symbol file unscanned", "symbols.tsv", text_edit(lambda t: t + "bin/glnxa64/other.so\t                 U mkl_x\n"), "file not scanned as ELF"),
    ("symbol not elf", "symbols.tsv", text_edit(lambda t: t + "bin/glnxa64/notes.so\t                 U mkl_x\n"), "file not scanned as ELF"),
    ("symbol outside filter", "symbols.tsv", text_edit(lambda t: t + "bin/glnxa64/mkl.so\t0000000000009000 T dgemm_\n"), "outside the filter"),
    ("symbol unparsed", "symbols.tsv", text_edit(lambda t: t + "bin/glnxa64/mkl.so\tmkl_x\n"), "unparsed nm line"),
    ("root differs", "inventory_root.txt", text_edit(lambda t: t.replace("2026.2.999", "2026.2.998")), "differs from identity"),
    ("root outside cache", "inventory_root.txt", lambda d: b"/tmp/x\n", "expected one MATLAB tool-cache root"),
    ("root two lines", "inventory_root.txt", lambda d: d + d, "expected one MATLAB tool-cache root"),
    ("grep status", "text/references.status", lambda d: b"grep_exit\t3\n", "references.status: bad"),
    ("references missing", "text/references.txt", None, "references.txt"),
    ("identity model", "identity.txt", text_edit(lambda t: re.sub(r"Model name:[^\n]*\n", "", t)), "no lscpu Model name"),
    ("identity blank model", "identity.txt", text_edit(lambda t: re.sub(r"Model name:[^\n]*\n", "Model name:   \n", t)), "no lscpu Model name"),
    ("identity key", "identity.txt", text_edit(lambda t: t.replace("job=inventory", "jobs=inventory")), "expected job= line"),
    ("identity value", "identity.txt", text_edit(lambda t: t.replace("attempt=1", "attempt=1 ")), "bad attempt value"),
    ("identity crlf", "identity.txt", lambda d: d.replace(b"\n", b"\r\n"), "CR byte"),
    ("identity short", "identity.txt", lambda d: b"run=1\n", "too short"),
    ("identity run", "identity.txt", text_edit(lambda t: t.replace("run=46300000000", "run=abc")), "bad run value"),
    ("identity zero attempt", "identity.txt", text_edit(lambda t: t.replace("attempt=1", "attempt=0")), "bad attempt value"),
    ("identity ref", "identity.txt", text_edit(lambda t: t.replace("ref=refs/heads/main", "ref=main branch")), "bad ref value"),
    ("identity head", "identity.txt", text_edit(lambda t: t.replace("c" * 40, "c" * 39)), "bad head value"),
    ("identity head upper", "identity.txt", text_edit(lambda t: t.replace("c" * 40, "C" * 40)), "bad head value"),
    ("identity job", "identity.txt", text_edit(lambda t: t.replace("job=inventory", "job=in ventory")), "bad job value"),
    ("identity os", "identity.txt", text_edit(lambda t: t.replace("os=ubuntu-24.04", "os=ubuntu-20.04")), "bad os value"),
    ("identity os suffix", "identity.txt", text_edit(lambda t: t.replace("os=ubuntu-24.04", "os=ubuntu-24.04x")), "bad os value"),
    ("elf whose nm failed", "scanned.tsv", text_edit(lambda t: t + "elf_nm_failed\tbin/glnxa64/broken.so\n"), "nm -D failed on ELF files: bin/glnxa64/broken.so"),
    ("elf target whose nm failed", "scanned.tsv", text_edit(lambda t: t.replace("elf\tbin/glnxa64/libmwlapack.so", "elf_nm_failed\tbin/glnxa64/libmwlapack.so")), "nm -D failed on ELF files: bin/glnxa64/libmwlapack.so"),
    ("dynsym unknown bind form", "lib/mkl.so.dynsym.txt", text_edit(lambda t: t.replace("FUNC    GLOBAL DEFAULT   12 MKL_CBWR_Get", "FUNC    <bogus>: 10 DEFAULT   12 MKL_CBWR_Get")), "unparsed row"),
]


class Adversaries(unittest.TestCase):
    def check(self, cases, failing, passing, expected):
        for name, rel, fn, reason in cases:
            with self.subTest(case=name), tempfile.TemporaryDirectory() as tmp:
                out = fixture(tmp)
                if fn is None:
                    (out / rel).unlink()
                else:
                    edit(out / rel, fn)
                result = run(out)
                self.assertNotEqual(result[failing], expected[failing], name)
                self.assertTrue(any(reason in r for r in result[failing + "_reasons"]),
                                f"{name}: {result[failing + '_reasons']}")
                self.assertEqual(result[passing], expected[passing], f"{name}: {result[passing + '_reasons']}")
                self.assertEqual(main_quiet([str(out)]), 1, name)

    EXPECTED = {"no_matlab": "MATLAB_EXECUTION_EXCLUDED", "inventory": "INVENTORY_COMPLETE"}

    def test_no_matlab_adversaries(self):
        self.check(NO_MATLAB_CASES, "no_matlab", "inventory", self.EXPECTED)

    def test_inventory_adversaries(self):
        self.check(INVENTORY_CASES, "inventory", "no_matlab", self.EXPECTED)

    def test_missing_files_never_crash(self):
        names = ["no_matlab.txt", "execve.trace", "identity.txt", "targets.tsv", "files.tsv", "scanned.tsv",
                 "symbols.tsv", "inventory_root.txt", "text/references.status"] + [f"procs-{p}.tsv" for p in m.PHASES]
        for name in names:
            with self.subTest(missing=name), tempfile.TemporaryDirectory() as tmp:
                out = fixture(tmp)
                (out / name).unlink()
                result = run(out)
                bad = [k for k in ("no_matlab", "inventory") if result[k] != self.EXPECTED[k]]
                self.assertTrue(bad, name)
                self.assertTrue(any(name.rsplit("/", 1)[-1] + ": missing" in r
                                    for k in bad for r in result[k + "_reasons"]), (name, result))

    def test_empty_out_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = run(Path(tmp))
            self.assertEqual(result["no_matlab"], "MATLAB_EXECUTION_NOT_EXCLUDED")
            self.assertEqual(result["inventory"], "INVENTORY_INCOMPLETE")


class Workflow(unittest.TestCase):
    def setUp(self):
        self.text = WORKFLOW.read_bytes().decode("utf-8")

    def test_exact_bytes(self):
        self.assertNotIn("\r", self.text)
        self.assertTrue(self.text.endswith("\n"))

    def test_actions_pinned_and_no_matlab_command_step(self):
        uses = re.findall(r"^\s*-? *uses: (\S+)$", self.text, re.M)
        self.assertEqual(uses, [
            "actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683",
            "matlab-actions/setup-matlab@f9e43010f1ae678f7cfa0542fe2a4f60f7d1ad8d",
            "actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02",
        ])
        self.assertNotIn("run-command", self.text)
        self.assertEqual(len(re.findall(r"uses:", self.text)), 3)

    def run_lines(self):
        lines, block = [], None
        for line in self.text.split("\n"):
            indent = len(line) - len(line.lstrip(" "))
            if block is not None and (line.strip() == "" or indent > block):
                lines.append(line.strip())
                continue
            block = indent if line.strip() == "run: |" else None
        return [line for line in lines if line]

    def test_no_step_invokes_matlab(self):
        run = self.run_lines()
        self.assertGreater(len(run), 40)
        hits = []
        for line in run:
            bare = re.sub(r"'[^']*'|\"(?:[^\"\\]|\\.)*\"", " ", line)
            words = [w for w in re.split(r"[\s;|&()`$<>=]+", bare) if w and "/" not in w]
            if {"matlab", "matlab-batch", "mpm", "MATLAB"} & set(words):
                hits.append(line)
        # The only bare occurrence is the command -v probe that refuses them on PATH.
        self.assertEqual(hits, ["for c in matlab matlab-batch mpm; do"])

    def test_trace_and_identity(self):
        self.assertIn("strace -f -qq -s 256 -e trace=execve,execveat -e signal=none -o \"$d/out/execve.trace\"", self.text)
        self.assertIn("env -i PATH=/usr/bin:/bin HOME=\"$HOME\" LC_ALL=C bash \"$d/inventory.sh\"", self.text)
        self.assertIn('sha256sum "$d/inventory.sh" "$d/snapshot.sh" "$d/inventory_receipt.py" '
                      ".github/workflows/matlab-r2026b-mkl-export-inventory.yml", self.text)
        self.assertIn("lscpu", self.text)
        self.assertEqual(self.text.count('sudo bash "$d/snapshot.sh"'), 3)
        for phase in m.PHASES:
            self.assertIn(f"procs-{phase}.tsv", self.text)
        self.assertIn(m.MATHSPEC_SHA256, self.text)
        self.assertIn("workflow_dispatch:", self.text)
        self.assertNotIn("schedule", self.text)
        self.assertNotIn("push:", self.text)

    def test_script_allowlist_matches_tools_used(self):
        script = (HERE / "inventory.sh").read_text()
        body = "\n".join(line for line in script.splitlines() if not line.lstrip().startswith("#"))
        words = set(re.findall(r"(?:^|[\s;|&(]|\$\()([a-z][a-z0-9_-]*)(?=[\s)])", body, re.M))
        builtins = {"set", "export", "test", "printf", "for", "do", "done", "if", "then", "else", "fi",
                    "while", "read", "in", "local", "true"}
        external = {w for w in words if shutil.which(w) and w not in builtins}
        self.assertLessEqual(external, set(m.ALLOWED_TOOLS) - {"env", "bash"}, external - set(m.ALLOWED_TOOLS))


class UnderMatlab(unittest.TestCase):
    def test_lexical_normalisation_and_the_cache_directory_itself(self):
        for path in ("/opt/hostedtoolcache/MATLAB", "/opt/hostedtoolcache/MATLAB/", "/opt/hostedtoolcache/MATLAB/x/bin/matlab",
                     "/opt/hostedtoolcache//MATLAB/x", "/opt/hostedtoolcache/./MATLAB/x",
                     "/usr/bin/../../opt/hostedtoolcache/MATLAB/x", "//opt/hostedtoolcache/MATLAB/x",
                     "/opt/hostedtoolcache/matlab-batch", "/opt/hostedtoolcache/matlab-batch/v1/x64/mb"):
            with self.subTest(path=path):
                self.assertTrue(m.under_matlab(path))
        for path in ("/opt/hostedtoolcache/MATLABx/y", "/opt/hostedtoolcache/other/MATLAB", "/usr/bin/nm",
                     "/opt/hostedtoolcache/MATLAB/../python/x"):
            with self.subTest(path=path):
                self.assertFalse(m.under_matlab(path))


def e2e_ready():
    return all(shutil.which(tool) for tool in ("strace", "readelf", "nm", "strings", "env", "bash"))


@unittest.skipUnless(e2e_ready(), "strace and binutils needed")
class EndToEnd(unittest.TestCase):
    """inventory.sh itself, under strace, on a stand-in install made of host libraries."""

    def test_script_under_trace(self):
        libdir = next(p for p in ("/usr/lib/x86_64-linux-gnu", "/usr/lib64", "/usr/lib") if Path(p, "libm.so.6").exists())
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            root = tmp / "opt/hostedtoolcache/MATLAB/2026.2.999/x64"
            for rel in m.TARGETS:
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(Path(libdir, "libm.so.6"), root / rel)
            write(root / "bin/matlab", "#!/bin/sh\nexport MKL_CBWR=AUTO\n")
            write(root / "bin/glnxa64/notes.so", "not elf\n")
            # An ELF header that nm cannot read is a gap in the scan, never "not ELF".
            (root / "bin/glnxa64/broken.so").write_bytes(Path(libdir, "libm.so.6").read_bytes()[:64])
            out = tmp / "out"
            out.mkdir()
            proc = subprocess.run(
                ["strace", "-f", "-qq", "-s", "256", "-e", "trace=execve,execveat", "-e", "signal=none", "-o",
                 str(out / "execve.trace"), "env", "-i", "PATH=/usr/bin:/bin", f"HOME={tmp}", "LC_ALL=C",
                 "bash", str(HERE / "inventory.sh"), str(root), str(out)],
                capture_output=True, text=True)
            if proc.returncode != 0 and "ptrace" in proc.stderr:
                self.skipTest("ptrace not permitted here")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            fx = fixture(tmp / "fx")
            for name in ["identity.txt", "no_matlab.txt"] + [f"procs-{p}.tsv" for p in m.PHASES]:
                text = (fx / name).read_text().replace(ROOT, str(root))
                write(out / name, text)
            saved = m.MATLAB_PREFIXES, m.MATHSPEC_SHA256
            try:
                m.MATLAB_PREFIXES = (f"{tmp}/opt/hostedtoolcache/MATLAB/", f"{tmp}/opt/hostedtoolcache/matlab-batch/")
                m.MATHSPEC_SHA256 = __import__("hashlib").sha256((root / m.TARGETS[-1]).read_bytes()).hexdigest()
                no_path = [line for line in (out / "no_matlab.txt").read_text().splitlines(True)
                           if not line.startswith("path_removed\t/opt")]
                write(out / "no_matlab.txt", "".join(no_path))
                result = run(out)
                scanned = (out / "scanned.tsv").read_text()
                self.assertIn("elf_nm_failed\tbin/glnxa64/broken.so\n", scanned)
                self.assertNotIn("not_elf\tbin/glnxa64/broken.so", scanned)
                self.assertNotEqual(result["inventory"], "INVENTORY_COMPLETE")
                self.assertTrue(any("nm -D failed on ELF files: bin/glnxa64/broken.so" in r for r in result["inventory_reasons"]),
                                result["inventory_reasons"])
                write(out / "scanned.tsv", scanned.replace("elf_nm_failed\tbin/glnxa64/broken.so\n", ""))
                result = run(out)
            finally:
                m.MATLAB_PREFIXES, m.MATHSPEC_SHA256 = saved
            self.assertEqual(result["no_matlab"], "MATLAB_EXECUTION_EXCLUDED", result["no_matlab_reasons"])
            self.assertEqual(result["inventory"], "INVENTORY_COMPLETE", result["inventory_reasons"])
            targets = result["report"]["targets"]
            self.assertTrue(all(t["dynsym_entries"] > 100 for t in targets.values()))
            self.assertIn("bin/glnxa64/notes.so", (out / "scanned.tsv").read_text())
            self.assertEqual(result["report"]["text_reference_grep_exit"], 0)


if __name__ == "__main__":
    unittest.main()
