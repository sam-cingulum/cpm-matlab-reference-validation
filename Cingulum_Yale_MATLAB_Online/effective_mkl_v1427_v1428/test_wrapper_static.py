"""wrapper_static.sh: a record-only, never-failing static look at MATLAB's wrapper libraries (mock roots)."""
import hashlib
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
SCRIPT = HERE/"wrapper_static.sh"
MKL = "void mkl_dgemm(void){} void mkl_ddot(void){} void mkl_dgeqrf(void){} void mkl_dpotrf(void){}"
BLAS = "extern void mkl_dgemm(void); extern void mkl_ddot(void); void dgemm_(void){ mkl_dgemm(); } void ddot_(void){ mkl_ddot(); }"
LAPACK = "extern void mkl_dgeqrf(void); extern void mkl_dpotrf(void); void dgeqrf_(void){ mkl_dgeqrf(); } void dpotrf_(void){ mkl_dpotrf(); }"


def cc(directory, name, source, *flags):
    (directory/f"{name}.c").write_text(source)
    subprocess.run(["cc", "-O2", "-fPIC", "-shared", *flags, "-o", str(directory/f"{name}.so"), str(directory/f"{name}.c")],
                   check=True, capture_output=True)


def mock_root(tmp, blas=True, lapack=True):
    root = pathlib.Path(tmp)/"matlab"
    lib = root/"bin"/"glnxa64"
    lib.mkdir(parents=True)
    cc(lib, "mkl", MKL)
    if blas:
        cc(lib, "libmwblas", BLAS, "-L", str(lib), "-l:mkl.so", "-Wl,-rpath,$ORIGIN")
    if lapack:
        cc(lib, "libmwlapack", LAPACK, "-L", str(lib), "-l:mkl.so", "-Wl,-rpath,$ORIGIN")
    return root


GITHUB_FILES = ("GITHUB_ENV", "GITHUB_PATH", "GITHUB_OUTPUT", "GITHUB_STATE", "GITHUB_STEP_SUMMARY")


def run(root, out, env=None, args=None, cwd=None):
    # A script that hangs fails the suite instead of stalling it.
    return subprocess.run(["bash", str(SCRIPT), *(args if args is not None else [str(root), str(out)])],
                          capture_output=True, text=True, env=env, cwd=cwd, timeout=120)


def snapshot(tree, skip=()):
    """Every entry under tree: mode, size, mtime_ns, ctime_ns (any chmod or touch) and the sha256 of each file (links by target)."""
    rows = {}
    for path in sorted([tree, *tree.rglob("*")]):
        if path in skip:
            continue
        info = path.lstat()
        digest = None
        if path.is_symlink():
            digest = os.readlink(path)
        elif path.is_file():
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
        rows[str(path.relative_to(tree))] = (info.st_mode, info.st_size, info.st_mtime_ns, info.st_ctime_ns, digest)
    return rows


class WrapperStaticTest(unittest.TestCase):
    def test_records_imports_relocations_and_entry_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, out = mock_root(tmp), pathlib.Path(tmp)/"out"
            out.mkdir()
            work = pathlib.Path(tmp)/"cwd"
            work.mkdir()
            github = {}
            for name in GITHUB_FILES:
                github[name] = pathlib.Path(tmp)/name.lower()
                github[name].write_bytes(b"")
            env = {**os.environ, **{name: str(path) for name, path in github.items()}}
            before_root, before_cwd = snapshot(root), snapshot(work)
            before_tmp = snapshot(pathlib.Path(tmp), skip={out, out/"wrapper-static.txt"})
            result = run(root, out, env=env, cwd=work)
            self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))
            # Record only: the MATLAB tree is byte-, size- and mtime-identical, nothing was created in it,
            # the Actions environment files (a later step's environment, PATH, outputs) stay empty, and
            # nothing else appeared beside the one output file.
            self.assertEqual(snapshot(root), before_root)
            self.assertEqual(snapshot(work), before_cwd)
            self.assertEqual(snapshot(pathlib.Path(tmp), skip={out, out/"wrapper-static.txt"}), before_tmp)
            for name, path in github.items():
                self.assertEqual(path.read_bytes(), b"", name)
            text = (out/"wrapper-static.txt").read_text()
            self.assertEqual(sorted(p.name for p in out.iterdir()), ["wrapper-static.txt"])
            self.assertTrue(text.startswith("wrapper_static v1 (record only; no verdict reads this file)\n"))
            self.assertTrue(text.endswith("wrapper_static_end\n"))
            for lib in ("libmwblas.so", "libmwlapack.so"):
                self.assertIn(f"## library {lib}\n", text)
                self.assertIn(f"## dynamic section {lib} ", text)
            self.assertIn("(NEEDED)", text)
            self.assertIn("mkl.so", text)
            for entry in ("dgemm_", "ddot_", "dgeqrf_", "dpotrf_"):
                self.assertRegex(text, rf"## disassembly lib\S+ {entry}\n")
                self.assertRegex(text, rf"\n[0-9a-f]+ <{entry}>:")
            # The wrapper's code jumps into mkl.so through the PLT; the relocation names the target.
            self.assertRegex(text, r"jmp\s+[0-9a-f]+ <mkl_dgemm@plt>|jmp\s+\*0x[0-9a-f]+\(%rip\)")
            self.assertRegex(text, r"mkl_dgemm")
            # Nothing was loaded or run: the libraries were only read.
            self.assertEqual(len(list((root/"bin"/"glnxa64").glob("*.so"))), 3)

    def test_never_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = pathlib.Path(tmp)/"out"
            out.mkdir()
            # No such libraries.
            empty = pathlib.Path(tmp)/"empty"
            empty.mkdir()
            result = run(empty, out)
            self.assertEqual(result.returncode, 0)
            text = (out/"wrapper-static.txt").read_text()
            self.assertEqual(text.count("unavailable: no file at "), 2)
            self.assertTrue(text.endswith("wrapper_static_end\n"))
            # One library only, and a corrupt library.
            root = mock_root(tmp, lapack=False)
            self.assertEqual(run(root, out).returncode, 0)
            self.assertIn("unavailable: no file at", (out/"wrapper-static.txt").read_text())
            (root/"bin"/"glnxa64"/"libmwblas.so").write_bytes(b"not an elf")
            self.assertEqual(run(root, out).returncode, 0)
            self.assertTrue((out/"wrapper-static.txt").read_text().endswith("wrapper_static_end\n"))
            # The tools themselves are missing.
            fake_bin = pathlib.Path(tmp)/"bin"
            fake_bin.mkdir()
            for tool in ("bash", "head", "timeout", "stat", "printf", "grep", "sha256sum"):
                found = shutil.which(tool)
                if found:
                    (fake_bin/tool).symlink_to(found)
            env = {"PATH": str(fake_bin), "LC_ALL": "C"}
            self.assertEqual(run(mock_root(tempfile.mkdtemp(dir=tmp)), out, env=env).returncode, 0)
            text = (out/"wrapper-static.txt").read_text()
            self.assertTrue(text.endswith("wrapper_static_end\n"))
            # Bad arguments never fail either, and write nothing.
            self.assertEqual(run(None, None, args=[]).returncode, 0)
            self.assertEqual(run(None, None, args=[str(empty), str(pathlib.Path(tmp)/"no-such-dir")]).returncode, 0)

    def test_is_record_only(self):
        code = "\n".join(line for line in SCRIPT.read_text().splitlines() if not line.lstrip().startswith("#"))
        for forbidden in ("LD_PRELOAD", "dlopen", "matlab ", "-batch", "exit 1", "set -e", "ldd", "mex ", "rm ", " > /"):
            self.assertNotIn(forbidden, code, forbidden)
        self.assertEqual(code.rstrip().splitlines()[-1], "exit 0")


if __name__ == "__main__":
    unittest.main()
