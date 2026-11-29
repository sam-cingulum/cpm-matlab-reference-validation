"""Exercise the production CLI in normal and optimized Python."""
import hashlib
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

import arm_receipt
import probe_cases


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

            def stat_identity(path):
                st = pathlib.Path(path).stat()
                return st.st_dev, st.st_ino, st.st_size

            def file_digest(path):
                data = pathlib.Path(path).read_bytes()
                return hashlib.sha256(data).hexdigest(), len(data)

            cases = probe_cases.build(provider, other, outside, root, stat_identity, file_digest)
            post_run_only = set()
            for options in ([], ["-O"]):
                for name, (before_rows, after_rows, expected, job_profile) in cases.items():
                    with self.subTest(mode=options, case=name):
                        for phase, rows in (("mkl_before.tsv", before_rows), ("mkl_after.tsv", after_rows)):
                            if rows is None:
                                (out / phase).unlink(missing_ok=True)
                            else:
                                (out / phase).write_text(probe_cases.text(rows))
                        env = {k: v for k, v in os.environ.items() if k != "MKL_CBWR"}
                        if job_profile is not None:
                            env["MKL_CBWR"] = job_profile
                        (out / "effective_profile.txt").write_text("EFFECTIVE_PROFILE_MATCH\n")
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
                        # The receipt's shared offline validator must reproduce every byte
                        # hash_loaded wrote, except a post-run filesystem refusal.
                        if before_rows is None or after_rows is None:
                            with self.assertRaises(FileNotFoundError):
                                arm_receipt.recompute(out, root, job_profile)
                            continue
                        raw = arm_receipt.recompute(out, root, job_profile)
                        if error.startswith("PostRunError: "):
                            post_run_only.add(name)
                            self.assertEqual(error, probe_cases.POST_RUN_ONLY.get(name), name)
                            self.assertEqual(raw["provider"], "SAME_MAPPED_PROVIDER_BEFORE_AFTER")
                        else:
                            self.assertEqual(raw["provider"], status)
                        arm_receipt.check_query_summaries(out, raw)
            # Only a disagreement with the bytes on disk needs the filesystem.
            self.assertEqual(post_run_only, set(probe_cases.POST_RUN_ONLY))
            print(f"PASS: {len(cases)} CLI cases under normal Python and python -O")


if __name__ == "__main__":
    unittest.main()
