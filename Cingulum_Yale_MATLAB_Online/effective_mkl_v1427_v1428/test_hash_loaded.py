"""Exercise the production CLI in normal and optimized Python."""
import hashlib
import os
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
                    f"query\tMKL_Domain_Get_Max_Threads:LAPACK\t1\t{path}",
                    f"query\tMKL_Get_Dynamic\t0\t{path}",
                    f"query\tMKL_Get_Version_String\tSynthetic C ABI MKL\t{path}",
                    f"query\tMKL_CBWR_Get:BRANCH\t3\t{path}",
                    f"query\tMKL_CBWR_Get:ALL\t3\t{path}",
                    library,
                    "provider_postcheck\tsame_mapped_provider",
                ]

            names = ("MKL_Get_Max_Threads", "MKL_Domain_Get_Max_Threads", "MKL_Get_Dynamic",
                     "MKL_Get_Version_String", "MKL_CBWR_Get")
            backend = ("dgemm_", "ddot_", "dgeqrf_", "dpotrf_")
            pins = ["header\tmkl_service.h\t02ff230034b626727576886decbdce2a01b76728e59b9d708e884d5bd153e2c7",
                    "header\tmkl_types.h\t0039030497854ba329fe20f6a89bef50c9ab3901f44a1aaef39fbc842a1a0cc4",
                    "constant\tMKL_DOMAIN_BLAS\t1\tmkl_types.h:119", "constant\tMKL_DOMAIN_LAPACK\t5\tmkl_types.h:123",
                    "constant\tMKL_CBWR_BRANCH\t1\tmkl_types.h:128", "constant\tMKL_CBWR_ALL\t-1\tmkl_types.h:129"]

            def extras(path, phase):
                data = path.read_bytes()
                return ([f"symbol\t{phase}\t{name}\t{path}\tr-xp" for name in names]
                        + [f"digest\t{phase}\t{path}\t{hashlib.sha256(data).hexdigest()}\t{len(data)}"])

            def wrap(rows, path=provider, owners=None, glob=None):
                if rows is None:
                    return None
                result = pins + list(rows)
                for marker, phase, offset in (("provider_precheck\tsame_mapped_provider", "precheck", 1),
                                              ("provider_postcheck\tsame_mapped_provider", "postcheck", 0)):
                    if marker in result:
                        at = result.index(marker) + offset
                        result[at:at] = extras(path, phase)
                owners = owners or {}
                result += [f"backend\tprovider\t{name}\t{owners.get(name, path)}\tr-xp" for name in backend]
                glob = glob or {}
                result += [f"backend\tglobal\t{name}\t{glob[name][0]}\t{glob[name][1]}" if name in glob
                           else f"backend\tglobal\t{name}\tunresolved\t-" for name in backend]
                return result

            good = fixture(provider)
            default = [row.replace("\t3\t", "\t1\t") if "MKL_CBWR_Get" in row else row
                       for row in good]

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
                "negative LAPACK limit": (replace(5, good[5].replace("\t1\t", "\t-2\t")), False),
                "overflow C int": (replace(3, good[3].replace("\t1\t", "\t2147483648\t")), False),
                "noninteger thread limit": (replace(3, good[3].replace("\t1\t", "\t1.0\t")), False),
                "invalid dynamic flag": (replace(6, good[6].replace("\t0\t", "\t2\t")), False),
                "empty version": (replace(7, good[7].replace("Synthetic C ABI MKL", "")), False),
                "blank version": (replace(7, good[7].replace("Synthetic C ABI MKL", "  ")), False),
                "extra query column": (replace(6, good[6] + "\textra"), False),
                "duplicate query": (replace(6, good[3]), False),
                "missing query": (good[:6] + good[7:], False),
                "unavailable query": (good + ["query_unavailable\tMKL_Get_Dynamic\tmissing"], False),
                "unqualified postcheck": (replace(11, "provider_postcheck\tunqualified"), False),
                "duplicate check": (good + [good[11]], False),
                "query outside checks": (good[:1] + [good[3], good[1], good[2]] + good[4:], False),
                "missing postquery identity": (good[:10] + good[11:], False),
                "missing prequery identity": (good[:2] + good[3:], False),
                "different provider across phases": (fixture(other), False),
                "mixed query provider": (replace(6, good[6].replace(str(provider), str(other))), False),
                "wrong identity": (replace(10, record(provider).rsplit("\t", 1)[0] + "\t0"), False),
                "malformed identity": (replace(10, record(provider).rsplit("\t", 1)[0] + "\tx"), False),
                "missing CBWR branch": (good[:8] + good[9:], False),
                "missing CBWR all": (good[:9] + good[10:], False),
                "duplicate CBWR branch": (replace(9, good[8]), False),
                "noninteger CBWR": (replace(8, good[8].replace("\t3\t", "\tCOMPATIBLE\t")), False),
                "overflow CBWR": (replace(8, good[8].replace("\t3\t", "\t2147483648\t")), False),
                "leading zero CBWR": (replace(8, good[8].replace("\t3\t", "\t03\t")), False),
                "mixed CBWR provider": (replace(9, good[9].replace(str(provider), str(other))), False),
                "unavailable CBWR": (good + ["query_unavailable\tMKL_CBWR_Get\tmissing"], False),
                "CBWR AUTO after": (replace(8, good[8].replace("\t3\t", "\t2\t")), "profile"),
                "CBWR error code after": (replace(8, good[8].replace("\t3\t", "\t-2\t")), "profile"),
                "CBWR strict all bits after": (replace(9, good[9].replace("\t3\t", "\t65539\t")), "profile"),
                "two global threads after": (replace(3, good[3].replace("\t1\t", "\t2\t")), "profile"),
                "two LAPACK threads after": (replace(5, good[5].replace("\t1\t", "\t2\t")), "profile"),
                "noncanonical query provider": (replace(6, good[6].replace(str(provider), str(root) + "/./libmkl.so")), False),
                "unknown external query provider": (replace(6, good[6].replace(str(provider), str(outside))), False),
                "missing phase": (None, False),
                "unset job profile": (good, "unset"),
                "unsupported job profile": (good, "AUTO"),
                "empty job profile": (good, "empty"),
                "default profile branch off": (default, "default-match"),
                "default profile with compatible branch": (good, "unset"),
                "compatible profile with branch off": (default, "profile"),
            }
            cases = {name: (wrap(rows, other if name == "different provider across phases" else provider), expected)
                     for name, (rows, expected) in cases.items()}
            cases["different provider across phases"] = (wrap(fixture(other), other), False)
            wrapped = wrap(good)

            def edit(old, new):
                rows = wrapped.copy()
                rows[rows.index(old)] = new
                return rows

            def without(prefix):
                return [r for r in wrapped if not r.startswith(prefix)]
            symbol = f"symbol\tprecheck\tMKL_CBWR_Get\t{provider}\tr-xp"
            post_digest = [r for r in wrapped if r.startswith("digest\tpostcheck")][0]
            first_query = [r for r in wrapped if r.startswith("query\t")][0]
            cases.update({
                "missing header pin": (without("header\tmkl_types.h"), False),
                "wrong header pin": (edit(pins[0], pins[0][:-1] + "8"), False),
                "wrong domain constant": (edit(pins[3], "constant\tMKL_DOMAIN_LAPACK\t4\tmkl_types.h:123"), False),
                "wrong constant line": (edit(pins[2], "constant\tMKL_DOMAIN_BLAS\t1\tmkl_types.h:120"), False),
                "wrong CBWR ALL constant": (edit(pins[5], "constant\tMKL_CBWR_ALL\t4294967295\tmkl_types.h:129"), False),
                "missing constant": (without("constant\tMKL_CBWR_BRANCH"), False),
                "constant after precheck": ([r for r in wrapped if r != pins[2]][:12] + [pins[2]] + [r for r in wrapped if r != pins[2]][12:], False),
                "missing precheck symbol": ([r for r in wrapped if r != symbol], False),
                "missing postcheck symbols": (without("symbol\tpostcheck"), False),
                "read-only symbol mapping": (edit(symbol, symbol.replace("r-xp", "r--p")), False),
                "writable executable symbol": (edit(symbol, symbol.replace("r-xp", "rwxp")), False),
                "symbol in other provider": (edit(symbol, symbol.replace(str(provider), str(other))), False),
                "symbol after first query": ([r for r in wrapped if r != symbol][:wrapped.index(first_query)]
                                             + [symbol] + [r for r in wrapped if r != symbol][wrapped.index(first_query):], False),
                "provider bytes changed during queries": (edit(post_digest, post_digest.replace(post_digest.split("\t")[3], "0" * 64)), False),
                "in-process digest disagrees with post-run": ([r if not r.startswith("digest\t") else
                    r.replace(r.split("\t")[3], "1" * 64) for r in wrapped], False),
                "digest size wrong": ([r if not r.startswith("digest\t") else r.rsplit("\t", 1)[0] + "\t7" for r in wrapped], False),
                "digest unavailable": (without("digest\tprecheck") + [f"digest_unavailable\tprecheck\t{provider}"], False),
                "noload unavailable for the provider (after)": (wrapped + [f"noload_unavailable\t{provider}"], False),
                "noload unavailable before the queries (after)": ([wrapped[0], f"noload_unavailable\t{provider}"] + wrapped[1:], False),
                "before only: noload unavailable for the provider": (wrapped + [f"noload_unavailable\t{provider}"], False),
                "before only: noload unavailable for another library": ([f"noload_unavailable\t{other}"] + wrapped, False),
                "both phases: noload unavailable (before phase too)":
                    ([f"noload_unavailable\t{other}"] + wrapped, False),
                "missing digest": (without("digest\tpostcheck"), False),
                "missing backend record": (without("backend\tglobal\tdpotrf_"), False),
                "duplicate backend record": (wrapped + [wrapped[-1]], False),
                "backend before postcheck": ([wrapped[-1]] + wrapped[:-1], False),
                "unknown probe record": (wrapped + ["mystery\tvalue"], False),
                "global LAPACK defined by another object": (wrap(good, provider, glob={"dgeqrf_": (other, "r-xp")}), "backend-unproven"),
                "global BLAS not executable-mapped": (wrap(good, provider, glob={"ddot_": (provider, "not_executable_mapped")}), "backend-unproven"),
                "global BLAS owner appears only after the queries": (wrap(good, provider, glob={"dgemm_": (provider, "r-xp")}), "backend-unproven"),
                "BLAS owned by another object": (wrap(good, provider, {"dgemm_": other}), "backend-unproven"),
                "both phases: global LAPACK defined by another object":
                    (wrap(good, provider, glob={"dgeqrf_": (other, "r-xp")}), "backend-unproven"),
                "both phases: global BLAS resolves to the provider":
                    (wrap(good, provider, glob={"dgemm_": (provider, "r-xp")}), True),
                "both phases: in-process digests agree but differ from post-run":
                    ([r if not r.startswith("digest\t") else r.replace(r.split("\t")[3], "1" * 64)
                      for r in wrapped], False),
            })
            for options in ([], ["-O"]):
                for name, (after, expected) in cases.items():
                    with self.subTest(mode=options, case=name):
                        before = default if expected == "default-match" else good
                        before_rows = after if name.startswith("both phases: ") else wrap(before)
                        if name.startswith("before only: "):
                            before_rows, after = after, wrapped
                        (out / "mkl_before.tsv").write_text("\n".join(before_rows) + "\n")
                        env = {k: v for k, v in os.environ.items() if k != "MKL_CBWR"}
                        if expected not in ("unset", "default-match"):
                            env["MKL_CBWR"] = {"AUTO": "AUTO", "empty": ""}.get(expected, "COMPATIBLE")
                        (out / "effective_profile.txt").write_text("EFFECTIVE_PROFILE_MATCH\n")
                        after_file = out / "mkl_after.tsv"
                        if after is None:
                            after_file.unlink(missing_ok=True)
                        else:
                            after_file.write_text("\n".join(after) + "\n")
                        # Seed stale success to verify failure always clears it.
                        (out / "provider_qualification.txt").write_text("SAME_MAPPED_PROVIDER_BEFORE_AFTER\n")
                        (out / "loaded_library_hashes.tsv").write_text("stale\n")
                        run = subprocess.run([sys.executable, *options, str(helper), str(out)],
                                             capture_output=True, text=True, env=env)
                        self.assertEqual(run.returncode, 0 if expected else 1, run.stderr)
                        verdict = (out / "effective_profile.txt").read_text()
                        if expected in (True, "default-match", "backend-unproven"):
                            self.assertEqual(verdict, "EFFECTIVE_PROFILE_MATCH\n")
                        else:
                            self.assertTrue(verdict.startswith("EFFECTIVE_PROFILE_MISMATCH: "), verdict)
                        status = (out / "provider_qualification.txt").read_text().strip()
                        self.assertEqual(status, "SAME_MAPPED_PROVIDER_BEFORE_AFTER" if expected
                                         else "UNQUALIFIED_PROVIDER_EVIDENCE")
                        hashes = (out / "loaded_library_hashes.tsv").read_text()
                        error = (out / "provider_qualification_error.txt").read_text()
                        self.assertIn("POST_RUN_FILE_BYTES_ONLY",
                                      (out / "loaded_library_hash_scope.txt").read_text())
                        ownership = (out / "backend_ownership.txt").read_text()
                        if expected and expected != "backend-unproven":
                            self.assertTrue(ownership.startswith("BACKEND_PROVIDER_OWNS_ALL | provider dgemm_="), ownership)
                        else:
                            self.assertTrue(ownership.startswith("BACKEND_UNPROVEN: "), ownership)
                        if expected:
                            self.assertEqual(hashes, f"{hashlib.sha256(provider.read_bytes()).hexdigest()}\t{provider}\n")
                            self.assertEqual(error, "")
                        else:
                            self.assertEqual(hashes, "")
                            self.assertTrue(error)
            print(f"PASS: {len(cases)} CLI cases under normal Python and python -O")


if __name__ == "__main__":
    unittest.main()
