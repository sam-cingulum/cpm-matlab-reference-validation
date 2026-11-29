"""Synthetic arm receipts; no MATLAB or original holdout access."""
import pathlib
import tempfile
import unittest

import arm_receipt as a
from compare_arms import compare


class ReceiptTest(unittest.TestCase):
    def fixture(self, root, arm):
        lines = [f"arm={arm}", "MATLAB function entered", f"version={a.VERSION}",
                 "argv -singleCompThread count=1", "argv -batch count=1"]
        stages = ["entry", "after_rep1", "after_rep2", "exit"]
        if arm == "query-only":
            lines.append("compiling read-only MEX probe")
            stages = ["entry", "after_mex_compile", "after_query", "after_rep1",
                      "after_rep2", "after_final_query", "exit"]
            for f in a.PROVIDER_FILES:
                (root/f).write_text("SAME_MAPPED_PROVIDER_BEFORE_AFTER\n"
                                    if f == "provider_qualification.txt" else
                                    "EFFECTIVE_PROFILE_MATCH\n"
                                    if f == "effective_profile.txt" else
                                    "BACKEND_PROVIDER_OWNS_ALL | provider dgemm_=/x\n"
                                    if f == "backend_ownership.txt" else "")
        for stage in stages:
            lines += [f"stage={stage}", "maxNumCompThreads=1"]
            for key,value in a.CONTROLS.items():
                lines += [f"initial {key} count=1", f"initial {key}={value}",
                          f"MATLAB current {key}={value}"]
            verbose = arm == "verbose-only"
            lines += [f"initial MKL_VERBOSE count={int(verbose)}"]
            if verbose:
                lines += ["initial MKL_VERBOSE=1"]
            lines += [f"MATLAB current MKL_VERBOSE={'1' if verbose else '<empty>'}"]
            (root/f"maps-{stage}.txt").write_text(
                "1234-5678 r-xp 00000000 08:01 42 /opt/hostedtoolcache/MATLAB/R2026b/libmkl.so\n")
            if stage.startswith("after_rep"):
                rep = int(stage[-1])
                # kernel markers in actual log precede the after_rep snapshot.
                begin = lines.index(f"stage={stage}")
                lines[begin:begin] = a.expected_markers()[(rep-1)*8:rep*8]
        lines += ["EFFECTIVE_MKL_DIAGNOSTIC_COMPLETE"]
        (root/"entry.txt").write_text("\n".join(lines)+"\n")
        for name,count in a.INPUTS.items():
            (root/f"input-{name}.bin").write_bytes(bytes(count*8))
        for name,count in a.OUTPUTS.items():
            for rep in (1,2):
                (root/f"{name}-r{rep}.bin").write_bytes(bytes(count*8))
        job = root/"job.log"
        output = []
        for marker in a.expected_markers():
            output.append("2026-11-28T12:00:00Z "+marker)
            if marker.startswith("BEGIN") and verbose:
                operation = {"gemm": "DGEMM", "dot": "DDOT", "qr": "DGEQRF", "chol": "DPOTRF"}[marker.split()[1]]
                output.append(f"MKL_VERBOSE {operation}() 1ms CNR:COMPATIBLE CBWR:COMPATIBLE NThr:1")
        job.write_text("\n".join(output)+"\n")
        return job

    def test_arms(self):
        for arm in a.ARMS:
            with self.subTest(arm=arm), tempfile.TemporaryDirectory() as tmp:
                root = pathlib.Path(tmp)
                job = self.fixture(root,arm)
                r = a.receipt(root,arm,job)
                self.assertEqual(r["status"],"EXACT_REPEAT_DIAGNOSTIC",r)
                self.assertEqual(r["strict_startup"],"STRICT_CONTROLS_MATCH")
                self.assertEqual(r["provider"],"SAME_MAPPED_PROVIDER_BEFORE_AFTER"
                                 if arm=="query-only" else "NOT_APPLICABLE_NO_QUERY")
                self.assertEqual(r["effective_profile"],"EFFECTIVE_PROFILE_MATCH"
                                 if arm=="query-only" else "NOT_APPLICABLE_NO_QUERY")
                if arm == "query-only":
                    for bad in ("", "EFFECTIVE_PROFILE_MAYBE\n"):
                        (root/"effective_profile.txt").write_text(bad)
                        bad_r = a.receipt(root,arm,job)
                        self.assertEqual(bad_r["status"],"INCOMPLETE_OR_INVALID")
                        self.assertIn("invalid effective profile verdict",bad_r["error"])
                    (root/"provider_qualification.txt").write_text("UNQUALIFIED_PROVIDER_EVIDENCE\n")
                    (root/"effective_profile.txt").write_text("EFFECTIVE_PROFILE_MATCH\n")
                    bad_r = a.receipt(root,arm,job)
                    self.assertEqual(bad_r["status"],"INCOMPLETE_OR_INVALID")
                    self.assertIn("without qualified provider",bad_r["error"])
                    (root/"effective_profile.txt").write_text(
                        "EFFECTIVE_PROFILE_MISMATCH: provider evidence unqualified\n")
                    (root/"backend_ownership.txt").write_text(
                        "BACKEND_UNPROVEN: provider evidence unqualified | unqualified\n")
                    mismatch = a.receipt(root,arm,job)
                    self.assertEqual(mismatch["status"],"EXACT_REPEAT_DIAGNOSTIC",mismatch)
                    self.assertTrue(mismatch["effective_profile"].startswith(
                        "EFFECTIVE_PROFILE_MISMATCH: "))
                    (root/"provider_qualification.txt").write_text("SAME_MAPPED_PROVIDER_BEFORE_AFTER\n")
                    (root/"effective_profile.txt").write_text("EFFECTIVE_PROFILE_MATCH\n")
                    (root/"backend_ownership.txt").write_text("BACKEND_PROVIDER_OWNS_ALL | provider dgemm_=/x\n")
                    self.assertEqual(r["backend_ownership"], "BACKEND_PROVIDER_OWNS_ALL | provider dgemm_=/x")
                    backend = root/"backend_ownership.txt"
                    for bad in ("", "BACKEND_PROVIDER_OWNS_ALL\n", "BACKEND_MAYBE | x\n",
                                "BACKEND_UNPROVEN:  | x\n"):
                        backend.write_text(bad)
                        bad_r = a.receipt(root,arm,job)
                        self.assertEqual(bad_r["status"],"INCOMPLETE_OR_INVALID")
                        self.assertIn("invalid backend ownership verdict",bad_r["error"])
                    backend.write_text("BACKEND_UNPROVEN: before dgemm_ owned by /y (r-xp) | provider dgemm_=/y\n")
                    self.assertEqual(a.receipt(root,arm,job)["status"],"EXACT_REPEAT_DIAGNOSTIC")
                    (root/"provider_qualification.txt").write_text("UNQUALIFIED_PROVIDER_EVIDENCE\n")
                    (root/"effective_profile.txt").write_text("EFFECTIVE_PROFILE_MISMATCH: provider evidence unqualified\n")
                    backend.write_text("BACKEND_PROVIDER_OWNS_ALL | provider dgemm_=/x\n")
                    bad_r = a.receipt(root,arm,job)
                    self.assertIn("backend ownership without qualified provider",bad_r["error"])
                    (root/"provider_qualification.txt").write_text("SAME_MAPPED_PROVIDER_BEFORE_AFTER\n")
                    (root/"effective_profile.txt").write_text("EFFECTIVE_PROFILE_MATCH\n")
                else:
                    self.assertEqual(r["backend_ownership"], "NOT_APPLICABLE_NO_QUERY")
                self.assertEqual(r["job_log"]["status"],"VERBOSE_NTHR_COMPLETE"
                                 if arm=="verbose-only" else "QUIET_LOG_OBSERVED")
                self.assertEqual(a.receipt(root,arm)["job_log"]["status"],"AWAITING_AUTHENTICATED_JOB_LOG")

    def test_cross_arm(self):
        with tempfile.TemporaryDirectory() as tmp:
            dirs = [pathlib.Path(tmp)/arm for arm in a.ARMS]
            for root,arm in zip(dirs,a.ARMS):
                root.mkdir()
                self.fixture(root,arm)
                (root/"identity.txt").write_text(
                    f"run=1\nattempt=1\nref=refs/heads/diagnostic\nhead={'a'*40}\n"
                    f"os=ubuntu-22.04\narm={arm}\nModel name: AMD EPYC 9V45\n")
            clean = compare(dirs)
            self.assertTrue(clean["all_exact"])
            self.assertEqual(clean["instrument_side_effects"],
                             {"query-only": "NO_OBSERVED_WORD_EFFECT", "verbose-only": "NO_OBSERVED_WORD_EFFECT"})
            for rep in (1,2):
                (dirs[1]/f"dot-r{rep}.bin").write_bytes(bytes.fromhex("0000000000000080"))
            result = compare(dirs)
            self.assertFalse(result["all_exact"])
            self.assertEqual(result["instrument_side_effects"],
                             {"query-only": "WORD_EFFECT_OBSERVED", "verbose-only": "NO_OBSERVED_WORD_EFFECT"})
            self.assertEqual(result["comparisons"]["dot"]["query-only"],0)
            identity = dirs[2]/"identity.txt"
            identity.write_text(identity.read_text().replace("AMD EPYC 9V45","AMD EPYC 7763"))
            with self.assertRaisesRegex(ValueError,"arms differ"):
                compare(dirs)

    def test_negatives(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            job = self.fixture(root,"uninstrumented")
            entry = root/"entry.txt"
            text = entry.read_text()
            entry.write_text(text.replace("MATLAB current MKL_NUM_THREADS=1","MATLAB current MKL_NUM_THREADS=<empty>"))
            self.assertEqual(a.receipt(root,"uninstrumented",job)["strict_startup"],"STRICT_CONTROLS_FAIL")
            entry.write_text(text)
            output = root/"dot-r2.bin"
            output.write_bytes(bytes.fromhex("0000000000000080")) # signed zero differs
            self.assertEqual(a.receipt(root,"uninstrumented",job)["status"],"REPEAT_WORD_MISMATCH")
            output.write_bytes(bytes(8))
            output.write_bytes(bytes(7))
            self.assertEqual(a.receipt(root,"uninstrumented",job)["status"],"INCOMPLETE_OR_INVALID")
            output.write_bytes(bytes(8))
            (root/"mkl_before.tsv").write_text("unexpected")
            self.assertEqual(a.receipt(root,"uninstrumented",job)["status"],"INCOMPLETE_OR_INVALID")
            (root/"mkl_before.tsv").unlink()
            entry.write_text(text.replace("initial MKL_VERBOSE count=0","initial MKL_VERBOSE count=1"))
            self.assertEqual(a.receipt(root,"uninstrumented",job)["status"],"INCOMPLETE_OR_INVALID")
            entry.write_text(text)
            job.write_text(job.read_text().replace("BEGIN_KERNEL dot rep=1","BEGIN_KERNEL dot rep=1\nMKL_VERBOSE DDOT() NThr:1"))
            self.assertEqual(a.receipt(root,"uninstrumented",job)["status"],"INCOMPLETE_OR_INVALID")
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            job = self.fixture(root,"verbose-only")
            job.write_text(job.read_text().replace("NThr:1","NThr:2").replace(" CBWR:COMPATIBLE",""))
            r = a.receipt(root,"verbose-only",job)
            self.assertFalse(r["job_log"]["all_reported_NThr_one"])
            self.assertFalse(r["job_log"]["explicit_CBWR_complete"])
            job.write_text(job.read_text().replace("DDOT()", "DGEMM()"))
            self.assertEqual(a.receipt(root,"verbose-only",job)["job_log"]["status"],"VERBOSE_NTHR_INCOMPLETE")
            job.write_text(job.read_text().replace("NThr:2","unknown"))
            self.assertEqual(a.receipt(root,"verbose-only",job)["job_log"]["status"],"VERBOSE_NTHR_INCOMPLETE")
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            job = self.fixture(root,"query-only")
            (root/"mkl_after.tsv").unlink()
            self.assertEqual(a.receipt(root,"query-only",job)["status"],"INCOMPLETE_OR_INVALID")


if __name__ == "__main__":
    unittest.main()
