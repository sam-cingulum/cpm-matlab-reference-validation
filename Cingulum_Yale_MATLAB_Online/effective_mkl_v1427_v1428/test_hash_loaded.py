"""Exercise the production CLI in normal and optimized Python."""
import hashlib
import pathlib
import subprocess
import sys
import tempfile
import unittest


class ProviderEvidenceTests(unittest.TestCase):
    def test_cli_adversarial(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary).resolve()
            provider = root / "libmkl.so"
            provider.write_bytes(b"synthetic provider")
            other = root / "libmkl-other.so"
            other.write_bytes(b"other synthetic provider")
            outside = root.parent / root.name / ".." / "not-matlab"
            out = root / "out"
            out.mkdir()
            source = pathlib.Path(__file__).with_name("hash_loaded.py").read_text()
            helper = root / "hash_loaded.py"
            helper.write_text(source.replace("/opt/hostedtoolcache/MATLAB", str(root)))

            def record(path):
                st = path.stat()
                return f"library\t{path}\t{st.st_dev}\t{st.st_ino}\t{st.st_size}"

            def fixture(path):
                library = record(path)
                return [
                    library,
                    "provider_precheck\tsame_mapped_provider",
                    library,
                    f"query\tMKL_Get_Max_Threads\t1\t{path}",
                    f"query\tMKL_Domain_Get_Max_Threads:BLAS\t1\t{path}",
                    f"query\tMKL_Domain_Get_Max_Threads:LAPACK\t2\t{path}",
                    f"query\tMKL_Get_Dynamic\t0\t{path}",
                    f"query\tMKL_Get_Version_String\tSynthetic C ABI MKL\t{path}",
                    library,
                    "provider_postcheck\tsame_mapped_provider",
                ]

            good = fixture(provider)

            def replace(index, value):
                result = good.copy()
                result[index] = value
                return result

            cases = {
                "good": (good, True),
                "missing provider column": (replace(6, "query\tMKL_Get_Dynamic\t0"), False),
                "all phase identity missing": ([r for r in good if not r.startswith("library\t")], False),
                "invalid global limit": (replace(3, good[3].replace("\t1\t", "\tnonsense\t")), False),
                "zero BLAS limit": (replace(4, good[4].replace("\t1\t", "\t0\t")), False),
                "negative LAPACK limit": (replace(5, good[5].replace("\t2\t", "\t-2\t")), False),
                "overflow C int": (replace(3, good[3].replace("\t1\t", "\t2147483648\t")), False),
                "noninteger thread limit": (replace(3, good[3].replace("\t1\t", "\t1.0\t")), False),
                "invalid dynamic flag": (replace(6, good[6].replace("\t0\t", "\t2\t")), False),
                "empty version": (replace(7, good[7].replace("Synthetic C ABI MKL", "")), False),
                "blank version": (replace(7, good[7].replace("Synthetic C ABI MKL", "  ")), False),
                "extra query column": (replace(6, good[6] + "\textra"), False),
                "duplicate query": (replace(6, good[3]), False),
                "missing query": (good[:6] + good[7:], False),
                "unavailable query": (good + ["query_unavailable\tMKL_Get_Dynamic\tmissing"], False),
                "unqualified postcheck": (replace(9, "provider_postcheck\tunqualified"), False),
                "duplicate check": (good + [good[9]], False),
                "query outside checks": (good[:1] + [good[3], good[1], good[2]] + good[4:], False),
                "missing postquery identity": (good[:8] + good[9:], False),
                "missing prequery identity": (good[:2] + good[3:], False),
                "different provider across phases": (fixture(other), False),
                "mixed query provider": (replace(6, good[6].replace(str(provider), str(other))), False),
                "wrong identity": (replace(8, record(provider).rsplit("\t", 1)[0] + "\t0"), False),
                "malformed identity": (replace(8, record(provider).rsplit("\t", 1)[0] + "\tx"), False),
                "noncanonical query provider": (replace(6, good[6].replace(str(provider), str(root) + "/./libmkl.so")), False),
                "unknown external query provider": (replace(6, good[6].replace(str(provider), str(outside))), False),
                "missing phase": (None, False),
            }
            for options in ([], ["-O"]):
                for name, (after, expected) in cases.items():
                    with self.subTest(mode=options, case=name):
                        (out / "mkl_before.tsv").write_text("\n".join(good) + "\n")
                        after_file = out / "mkl_after.tsv"
                        if after is None:
                            after_file.unlink(missing_ok=True)
                        else:
                            after_file.write_text("\n".join(after) + "\n")
                        # Seed stale success to verify failure always clears it.
                        (out / "provider_qualification.txt").write_text("SAME_MAPPED_PROVIDER_BEFORE_AFTER\n")
                        (out / "loaded_library_hashes.tsv").write_text("stale\n")
                        subprocess.run([sys.executable, *options, str(helper), str(out)],
                                       check=True, capture_output=True, text=True)
                        status = (out / "provider_qualification.txt").read_text().strip()
                        self.assertEqual(status, "SAME_MAPPED_PROVIDER_BEFORE_AFTER" if expected
                                         else "UNQUALIFIED_PROVIDER_EVIDENCE")
                        hashes = (out / "loaded_library_hashes.tsv").read_text()
                        error = (out / "provider_qualification_error.txt").read_text()
                        self.assertIn("POST_RUN_FILE_BYTES_ONLY",
                                      (out / "loaded_library_hash_scope.txt").read_text())
                        if expected:
                            self.assertEqual(hashes, f"{hashlib.sha256(provider.read_bytes()).hexdigest()}\t{provider}\n")
                            self.assertEqual(error, "")
                        else:
                            self.assertEqual(hashes, "")
                            self.assertTrue(error)
            print(f"PASS: {len(cases)} CLI cases under normal Python and python -O")


if __name__ == "__main__":
    unittest.main()
