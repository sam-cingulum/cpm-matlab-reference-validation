"""Synthetic arm receipts; no MATLAB or original holdout access."""
import pathlib
import tempfile
import unittest

import arm_receipt as a
import probe_cases
from compare_arms import compare


PROVIDER = "/opt/hostedtoolcache/MATLAB/R2026b/bin/glnxa64/mkl.so"
WRAPPER = "/opt/hostedtoolcache/MATLAB/R2026b/bin/glnxa64/libmwblas.so"
DIGEST = "ab" * 32
NAMES = ("MKL_Get_Max_Threads", "MKL_Domain_Get_Max_Threads", "MKL_Get_Dynamic",
         "MKL_Get_Version_String", "MKL_CBWR_Get")
BACKEND = ("dgemm_", "ddot_", "dgeqrf_", "dpotrf_")


def raw_phase(values=None, glob=None, extra=()):
    library = f"library\t{PROVIDER}\t2049\t77\t18"
    values = {"MKL_Get_Max_Threads": "1", "MKL_Domain_Get_Max_Threads:BLAS": "1",
              "MKL_Domain_Get_Max_Threads:LAPACK": "1", "MKL_Get_Dynamic": "0",
              "MKL_Get_Version_String": "Synthetic", "MKL_CBWR_Get:BRANCH": "3", "MKL_CBWR_Get:ALL": "3",
              **(values or {})}
    rows = ["header\tmkl_service.h\t02ff230034b626727576886decbdce2a01b76728e59b9d708e884d5bd153e2c7",
            "header\tmkl_types.h\t0039030497854ba329fe20f6a89bef50c9ab3901f44a1aaef39fbc842a1a0cc4",
            "constant\tMKL_DOMAIN_BLAS\t1\tmkl_types.h:119", "constant\tMKL_DOMAIN_LAPACK\t5\tmkl_types.h:123",
            "constant\tMKL_CBWR_BRANCH\t1\tmkl_types.h:128", "constant\tMKL_CBWR_ALL\t-1\tmkl_types.h:129",
            library, "provider_precheck\tsame_mapped_provider"]
    rows += [f"symbol\tprecheck\t{n}\t{PROVIDER}\tr-xp" for n in NAMES]
    rows += [f"digest\tprecheck\t{PROVIDER}\t{DIGEST}\t18", library]
    rows += [f"query\t{k}\t{v}\t{PROVIDER}" for k, v in values.items()]
    rows += [library] + [f"symbol\tpostcheck\t{n}\t{PROVIDER}\tr-xp" for n in NAMES]
    rows += [f"digest\tpostcheck\t{PROVIDER}\t{DIGEST}\t18", "provider_postcheck\tsame_mapped_provider"]
    rows += [f"backend\tprovider\t{n}\t{PROVIDER}\tr-xp" for n in BACKEND]
    glob = glob or {}
    rows += [f"backend\tglobal\t{n}\t{glob[n]}\tr-xp" if n in glob else f"backend\tglobal\t{n}\tunresolved\t-"
             for n in BACKEND]
    rows += list(extra)
    return "\n".join(rows) + "\n"


SUMMARY = "; ".join(f"{s} {n}={PROVIDER if s == 'provider' else 'unresolved'}"
                    for s in ("provider", "global") for n in BACKEND)
QUALIFIED_FILES = {"mkl_before.tsv": raw_phase(), "mkl_after.tsv": raw_phase(),
                   "provider_qualification.txt": "SAME_MAPPED_PROVIDER_BEFORE_AFTER\n",
                   "provider_qualification_error.txt": "",
                   "loaded_library_hashes.tsv": f"{DIGEST}\t{PROVIDER}\n",
                   "loaded_library_hash_scope.txt": "POST_RUN_FILE_BYTES_ONLY; mapped identity observed in MATLAB\n",
                   "effective_profile.txt": "EFFECTIVE_PROFILE_MATCH\n",
                   "backend_ownership.txt": f"BACKEND_PROVIDER_OWNS_ALL | {SUMMARY}\n"}


class ReceiptTest(unittest.TestCase):
    def fixture(self, root, arm):
        lines = [f"arm={arm}", "MATLAB function entered", f"version={a.VERSION}",
                 "argv -singleCompThread count=1", "argv -batch count=1"]
        stages = ["entry", "after_rep1", "after_rep2", "exit"]
        if arm == "query-only":
            lines.append("compiling read-only MEX probe")
            stages = ["entry", "after_mex_compile", "after_query", "after_rep1",
                      "after_rep2", "after_final_query", "exit"]
            assert set(QUALIFIED_FILES) == set(a.PROVIDER_FILES)
            for f, text in QUALIFIED_FILES.items():
                (root/f).write_text(text)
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
                    self.assertEqual(r["backend_ownership"], f"BACKEND_PROVIDER_OWNS_ALL | {SUMMARY}")
                    self.assertEqual((r["provider_path"], r["provider_sha256"]), (PROVIDER, DIGEST))
                    for bad in ("", "EFFECTIVE_PROFILE_MAYBE\n"):
                        (root/"effective_profile.txt").write_text(bad)
                        bad_r = a.receipt(root,arm,job)
                        self.assertEqual(bad_r["status"],"INCOMPLETE_OR_INVALID")
                        self.assertIn("effective profile summary contradicts",bad_r["error"])
                    (root/"provider_qualification.txt").write_text("UNQUALIFIED_PROVIDER_EVIDENCE\n")
                    (root/"effective_profile.txt").write_text("EFFECTIVE_PROFILE_MATCH\n")
                    bad_r = a.receipt(root,arm,job)
                    self.assertEqual(bad_r["status"],"INCOMPLETE_OR_INVALID")
                    self.assertIn("summaries claim more than the unqualified raw phases",bad_r["error"])
                    (root/"provider_qualification.txt").write_text("MAYBE\n")
                    self.assertIn("invalid query provider status", a.receipt(root,arm,job)["error"])
                    (root/"provider_qualification.txt").write_text("SAME_MAPPED_PROVIDER_BEFORE_AFTER\n")
                    backend = root/"backend_ownership.txt"
                    for bad in ("", "BACKEND_PROVIDER_OWNS_ALL\n", "BACKEND_MAYBE | x\n",
                                "BACKEND_UNPROVEN:  | x\n", f"BACKEND_UNPROVEN: x | {SUMMARY}\n",
                                "BACKEND_PROVIDER_OWNS_ALL | provider dgemm_=/x\n"):
                        backend.write_text(bad)
                        bad_r = a.receipt(root,arm,job)
                        self.assertEqual(bad_r["status"],"INCOMPLETE_OR_INVALID", bad)
                        self.assertIn("backend ownership summary contradicts",bad_r["error"])
                    backend.write_text(f"BACKEND_PROVIDER_OWNS_ALL | {SUMMARY}\n")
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

    def test_identity_exact(self):
        # Lead ruling 29 Nov: identity.txt is read as exact bytes with the same LF
        # grammar; no value the comparison uses may carry surrounding whitespace.
        def identity_text(arm, model="Model name:                           AMD EPYC 7763 64-Core Processor"):
            return (f"run=1\nattempt=1\nref=refs/heads/diagnostic\nhead={'a'*40}\njob=diagnostic\n"
                    f"os=ubuntu-22.04\narm={arm}\nArchitecture:                         x86_64\n{model}\n"
                    "Linux runner 6.8.0 #1 SMP x86_64 GNU/Linux\n")
        with tempfile.TemporaryDirectory() as tmp:
            dirs = [pathlib.Path(tmp)/arm for arm in a.ARMS]
            for root, arm in zip(dirs, a.ARMS):
                root.mkdir()
                self.fixture(root, arm)
                (root/"identity.txt").write_bytes(identity_text(arm).encode())
            self.assertEqual(compare(dirs)["identity"]["cpu_model"], "AMD EPYC 7763 64-Core Processor")
            edits = {"CRLF": lambda t: t.replace(b"\n", b"\r\n"), "CR": lambda t: t.replace(b"\n", b"\r"),
                     "CR before final LF": lambda t: t[:-1] + b"\r\n", "no final LF": lambda t: t[:-1],
                     "bad UTF-8": lambda t: t + b"\xff\n",
                     "ref trailing space": lambda t: t.replace(b"ref=refs/heads/diagnostic\n", b"ref=refs/heads/diagnostic \n"),
                     "ref leading space": lambda t: t.replace(b"ref=refs", b"ref= refs"),
                     "ref trailing tab": lambda t: t.replace(b"ref=refs/heads/diagnostic\n", b"ref=refs/heads/diagnostic\t\n"),
                     "head trailing space": lambda t: t.replace(b"a\njob=", b"a \njob="),
                     "os trailing space": lambda t: t.replace(b"ubuntu-22.04\n", b"ubuntu-22.04 \n"),
                     "run leading space": lambda t: t.replace(b"run=1", b"run= 1"),
                     "model trailing space": lambda t: t.replace(b"Processor\n", b"Processor \n"),
                     "model trailing tab": lambda t: t.replace(b"Processor\n", b"Processor\t\n"),
                     "model tab padding": lambda t: t.replace(b"Model name:      ", b"Model name:\t"),
                     "VT joins lines": lambda t: t.replace(b"\nModel name:", b"\x0bModel name:"),
                     "NEL joins lines": lambda t: t.replace(b"\nModel name:", b"\xc2\x85Model name:"),
                     "U+2028 joins lines": lambda t: t.replace(b"\nModel name:", b"\xe2\x80\xa8Model name:")}
            for kind, edit in edits.items():
                for scope in ("one arm", "every arm"):
                    with self.subTest(kind=kind, scope=scope):
                        targets = dirs[1:2] if scope == "one arm" else dirs
                        for root, arm in zip(dirs, a.ARMS):
                            text = identity_text(arm).encode()
                            changed = edit(text) if root in targets else text
                            if root in targets:
                                self.assertNotEqual(changed, text)
                            (root/"identity.txt").write_bytes(changed)
                        with self.assertRaises(ValueError):
                            compare(dirs)
            for root, arm in zip(dirs, a.ARMS):
                (root/"identity.txt").write_bytes(identity_text(arm).encode())
            self.assertTrue(compare(dirs)["all_exact"])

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


    def receipt_with(self, files, absent=()):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            job = self.fixture(root, "query-only")
            for f, text in files.items():
                (root/f).write_bytes(text if isinstance(text, bytes) else text.encode())
            for f in absent:
                (root/f).unlink()
            return a.receipt(root, "query-only", job)

    def assertInvalid(self, r, name):
        self.assertEqual(r["status"], "INCOMPLETE_OR_INVALID", (name, r.get("error")))
        self.assertEqual(r["provider"], "UNQUALIFIED", name)

    def test_query_summaries_bound_to_raw_phases(self):
        unq = {"provider_qualification.txt": "UNQUALIFIED_PROVIDER_EVIDENCE\n",
               "provider_qualification_error.txt": "PostRunError: ValueError: library changed during post-run hash\n",
               "effective_profile.txt": "EFFECTIVE_PROFILE_MISMATCH: provider evidence unqualified\n",
               "backend_ownership.txt": "BACKEND_UNPROVEN: provider evidence unqualified\n",
               "loaded_library_hashes.tsv": ""}
        invalid = {
            # D3 29 Nov: empty raw phases behind qualified summaries.
            "both raw phases empty": {"mkl_before.tsv": "", "mkl_after.tsv": ""},
            "after raw phase empty": {"mkl_after.tsv": ""},
            # D3 29 Nov: a contradictory global libmwblas owner behind OWNS_ALL.
            "global libmwblas owner": {"mkl_after.tsv": raw_phase(glob={"dgemm_": WRAPPER}),
                                       "mkl_before.tsv": raw_phase(glob={"dgemm_": WRAPPER})},
            "noload_unavailable before": {"mkl_before.tsv": raw_phase(extra=[f"noload_unavailable\t{WRAPPER}"])},
            "noload_unavailable after": {"mkl_after.tsv": raw_phase(extra=[f"noload_unavailable\t{PROVIDER}"])},
            "query_unavailable": {"mkl_after.tsv": raw_phase(extra=["query_unavailable\tMKL_CBWR_Get"])},
            "raw CBWR 1 behind MATCH": {"mkl_after.tsv": raw_phase({"MKL_CBWR_Get:BRANCH": "1"})},
            "raw LAPACK threads 2 behind MATCH": {"mkl_before.tsv": raw_phase({"MKL_Domain_Get_Max_Threads:LAPACK": "2"})},
            "post-run digest differs": {"loaded_library_hashes.tsv": f"{'0' * 64}\t{PROVIDER}\n"},
            "hash listing missing": {"loaded_library_hashes.tsv": ""},
            "hash listing extra library": {"loaded_library_hashes.tsv": f"{DIGEST}\t{PROVIDER}\n{DIGEST}\t{WRAPPER}\n"},
            "hash listing duplicated": {"loaded_library_hashes.tsv": f"{DIGEST}\t{PROVIDER}\n" * 2},
            "backend summary rewritten": {"backend_ownership.txt": "BACKEND_PROVIDER_OWNS_ALL | provider dgemm_=/x\n"},
            "unknown raw record": {"mkl_after.tsv": raw_phase(extra=["mystery\tvalue"])},
            "extra raw column": {"mkl_before.tsv": raw_phase().replace("same_mapped_provider\n", "same_mapped_provider\tx\n", 1)},
            "unqualified summary with qualified profile": dict(unq, **{"effective_profile.txt": "EFFECTIVE_PROFILE_MATCH\n"}),
            "unqualified summary with OWNS_ALL": dict(unq, **{"backend_ownership.txt": f"BACKEND_PROVIDER_OWNS_ALL | {SUMMARY}\n"}),
            "unqualified summary with hash rows": dict(unq, **{"loaded_library_hashes.tsv": f"{DIGEST}\t{PROVIDER}\n"}),
            "unqualified summary, error not a post-run refusal": dict(unq, **{"provider_qualification_error.txt": "ValueError: x\n"}),
            "raw rejection, error rewritten": dict(unq, **{"mkl_after.tsv": raw_phase({"MKL_Get_Dynamic": "17"}),
                                                           "provider_qualification_error.txt": "ValueError: mkl_after.tsv: other\n"}),
            "provider error with qualified summary": {"provider_qualification_error.txt": "late\n"},
            "hash scope rewritten": {"loaded_library_hash_scope.txt": "ALL\n"},
        }
        # D3 29 Nov (m1a224dc505ccc3c): both phases edited, qualified summaries kept.
        library = f"library\t{PROVIDER}\t2049\t77\t18"
        def only_library_before_precheck(text):
            rows = [r for r in text.split("\n") if r != library]
            rows.insert(rows.index("provider_precheck\tsame_mapped_provider"), library)
            return "\n".join(rows)
        d3 = {
            "D3 1: one identity row, before the precheck": only_library_before_precheck,
            "D3 2: identity size 19, digest size 18": lambda t: t.replace(library, library[:-2] + "19"),
            "D3 3: provider dev/inode 0/0": lambda t: t.replace(library, f"library\t{PROVIDER}\t0\t0\t18"),
            "D3 4: MKL_Get_Dynamic 17": lambda t: t.replace("MKL_Get_Dynamic\t0\t", "MKL_Get_Dynamic\t17\t"),
            "D3 5: empty version string": lambda t: t.replace("MKL_Get_Version_String\tSynthetic\t", "MKL_Get_Version_String\t\t"),
        }
        for name, edit in d3.items():
            changed = edit(raw_phase())
            self.assertNotEqual(changed, raw_phase(), name)
            invalid[name] = {"mkl_before.tsv": changed, "mkl_after.tsv": changed}
        for name, files in invalid.items():
            with self.subTest(name=name):
                self.assertInvalid(self.receipt_with(files), name)
        for name, edit in d3.items():
            with self.subTest(honest=name):
                changed = edit(raw_phase())
                with tempfile.TemporaryDirectory() as tmp:
                    root = pathlib.Path(tmp)
                    for f in a.PROVIDER_FILES[:2]:
                        (root/f).write_text(changed)
                    error = a.recompute(root)["error"]
                r = self.receipt_with(dict(unq, **{"mkl_before.tsv": changed, "mkl_after.tsv": changed,
                                                   "provider_qualification_error.txt": error}))
                self.assertEqual((r["status"], r["provider"]), ("EXACT_REPEAT_DIAGNOSTIC", "UNQUALIFIED_PROVIDER_EVIDENCE"), r)
        honest = {
            "empty raw, honest summaries": (dict(unq, **{"mkl_before.tsv": "", "mkl_after.tsv": "",
                "provider_qualification_error.txt": "ValueError: mkl_before.tsv: empty or malformed record stream\n"}),
                "mkl_before.tsv: empty or malformed record stream"),
            "noload raw, honest summaries": (dict(unq, **{"mkl_after.tsv": raw_phase(extra=[f"noload_unavailable\t{WRAPPER}"]),
                "provider_qualification_error.txt": "ValueError: mkl_after.tsv: noload_unavailable: loaded library not searched\n"}),
                "mkl_after.tsv: noload_unavailable"),
            "digest unavailable raw, honest summaries": (dict(unq, **{"mkl_before.tsv": raw_phase().replace(
                    f"digest\tprecheck\t{PROVIDER}\t{DIGEST}\t18", f"digest_unavailable\tprecheck\t{PROVIDER}"),
                "provider_qualification_error.txt": "ValueError: mkl_before.tsv: in-process provider digest unavailable\n"}),
                "mkl_before.tsv: in-process provider digest unavailable"),
            "qualified raw, hash_loaded refused post-run": (dict(unq), "hash_loaded post-run: PostRunError"),
        }
        for name, (files, reason) in honest.items():
            with self.subTest(name=name):
                r = self.receipt_with(files)
                self.assertEqual(r["status"], "EXACT_REPEAT_DIAGNOSTIC", (name, r.get("error")))
                self.assertEqual(r["provider"], "UNQUALIFIED_PROVIDER_EVIDENCE", name)
                self.assertTrue(r["effective_profile"].startswith("EFFECTIVE_PROFILE_MISMATCH"), name)
                self.assertTrue(r["backend_ownership"].startswith("BACKEND_UNPROVEN"), name)
                self.assertIn(reason, r["provider_reason"], name)

    def test_summary_bytes_exact(self):
        # D3 29 Nov: read_text folded CRLF/CR into LF, so CRLF summaries passed.
        # Every summary file must be the exact bytes: LF/CRLF/CR and bad UTF-8 refused.
        unq = {"provider_qualification.txt": "UNQUALIFIED_PROVIDER_EVIDENCE\n",
               "provider_qualification_error.txt": "PostRunError: ValueError: library changed during post-run hash\n",
               "effective_profile.txt": "EFFECTIVE_PROFILE_MISMATCH: provider evidence unqualified\n",
               "backend_ownership.txt": "BACKEND_UNPROVEN: provider evidence unqualified\n",
               "loaded_library_hashes.tsv": ""}
        raw_rejected = dict(unq, **{"mkl_after.tsv": raw_phase(extra=[f"noload_unavailable\t{WRAPPER}"]),
            "provider_qualification_error.txt": "ValueError: mkl_after.tsv: noload_unavailable: loaded library not searched\n"})
        qualified = {f: QUALIFIED_FILES[f] for f in a.PROVIDER_FILES[2:]}
        bases = {"qualified": qualified, "post-run unqualified": unq, "raw unqualified": raw_rejected}
        summaries = a.PROVIDER_FILES[2:]
        self.assertEqual(len(summaries), 6)
        for base_name, base in bases.items():
            r = self.receipt_with(base)
            self.assertEqual(r["status"], "EXACT_REPEAT_DIAGNOSTIC", (base_name, r.get("error")))
            for f in summaries:
                text = base.get(f, QUALIFIED_FILES[f])
                variants = {"CRLF": text.replace("\n", "\r\n"), "CR": text.replace("\n", "\r"),
                            "extra LF": text + "\n", "extra CRLF": text + "\r\n", "extra CR": text + "\r",
                            "CR before LF": text[:-1] + "\r\n" if text else "\r\n",
                            "no final LF": text[:-1] if text else "\n\n",
                            "bad UTF-8": text.encode() + b"\xff"}
                for kind, changed in variants.items():
                    if changed == text:
                        continue
                    with self.subTest(base=base_name, file=f, kind=kind):
                        self.assertInvalid(self.receipt_with(dict(base, **{f: changed})), (base_name, f, kind))

    def test_line_streams_exact(self):
        # entry.txt and the maps snapshots are MATLAB fprintf('%s\\n') output: exact
        # LF lines, no CR, and no other separator splitlines() would honour.
        for arm in a.ARMS:
            for f in ("entry.txt", "maps-entry.txt", "maps-exit.txt"):
                for kind, edit in {"CRLF": lambda d: d.replace(b"\n", b"\r\n"),
                                   "CR": lambda d: d.replace(b"\n", b"\r"),
                                   "CR before final LF": lambda d: d[:-1] + b"\r\n",
                                   "no final LF": lambda d: d[:-1],
                                   "VT separator": lambda d: d.replace(b"\n", b"\x0b", d.count(b"\n") - 1),
                                   "bad UTF-8": lambda d: d + b"\xff\n"}.items():
                    if kind == "VT separator" and f != "entry.txt":
                        continue  # one-line maps; a VT in a maps path is kept, see below
                    with self.subTest(arm=arm, file=f, kind=kind), tempfile.TemporaryDirectory() as tmp:
                        root = pathlib.Path(tmp)
                        job = self.fixture(root, arm)
                        self.assertEqual(a.receipt(root, arm, job)["status"], "EXACT_REPEAT_DIAGNOSTIC")
                        data = (root/f).read_bytes()
                        changed = edit(data)
                        self.assertNotEqual(changed, data)
                        (root/f).write_bytes(changed)
                        r = a.receipt(root, arm, job)
                        self.assertEqual(r["status"], "INCOMPLETE_OR_INVALID", (arm, f, kind, r.get("error")))
        self.assertEqual(a.exact_lines(b"a\x0bb\xc2\x85c\xe2\x80\xa8d\n\ne\n", "x"), ["a\x0bb\x85c\u2028d", "", "e"])
        for bad in (b"", b"a", b"a\r\n", b"a\rb\n", b"\xff\n"):
            with self.assertRaises(ValueError):
                a.exact_lines(bad, "x")

    def test_exact_mismatch_reasons(self):
        reason = "EFFECTIVE_PROFILE_MISMATCH: after MKL_CBWR_Get:ALL=65539 expected 3\n"
        files = {"mkl_after.tsv": raw_phase({"MKL_CBWR_Get:ALL": "65539"})}
        r = self.receipt_with(dict(files, **{"effective_profile.txt": reason}))
        self.assertEqual((r["status"], r["provider"], r["effective_profile"]),
                         ("EXACT_REPEAT_DIAGNOSTIC", "SAME_MAPPED_PROVIDER_BEFORE_AFTER", reason.strip()), r.get("error"))
        for bad in ("EFFECTIVE_PROFILE_MISMATCH: after MKL_CBWR_Get:ALL=65539\n",
                    "EFFECTIVE_PROFILE_MISMATCH: before MKL_CBWR_Get:ALL=65539 expected 3\n",
                    "EFFECTIVE_PROFILE_MISMATCH: x\n", "EFFECTIVE_PROFILE_MATCH\n"):
            self.assertInvalid(self.receipt_with(dict(files, **{"effective_profile.txt": bad})), bad)
        glob = {"dgeqrf_": WRAPPER}
        summary = SUMMARY.replace("global dgeqrf_=unresolved", f"global dgeqrf_={WRAPPER}")
        exact = (f"BACKEND_UNPROVEN: before global dgeqrf_ owned by {WRAPPER} (r-xp); "
                 f"after global dgeqrf_ owned by {WRAPPER} (r-xp) | {summary}\n")
        files = {"mkl_before.tsv": raw_phase(glob=glob), "mkl_after.tsv": raw_phase(glob=glob)}
        r = self.receipt_with(dict(files, **{"backend_ownership.txt": exact}))
        self.assertEqual((r["status"], r["backend_ownership"]), ("EXACT_REPEAT_DIAGNOSTIC", exact.strip()), r.get("error"))
        for bad in (f"BACKEND_UNPROVEN: before global dgeqrf_ owned by x | {summary}\n",
                    f"BACKEND_UNPROVEN: after global dgeqrf_ owned by {WRAPPER} (r-xp) | {summary}\n",
                    f"BACKEND_PROVIDER_OWNS_ALL | {summary}\n"):
            self.assertInvalid(self.receipt_with(dict(files, **{"backend_ownership.txt": bad})), bad)

    def test_every_primary_negative_through_receipt(self):
        """Every hash_loaded case on the receipt: qualified summaries only where the primary qualifies."""
        root = a.hl.MATLAB_ROOT
        other = f"{root}/R2026b/bin/glnxa64/mkl-other.so"
        ids = {PROVIDER: (2049, 77, 18), other: (2049, 78, 24)}
        digests = {PROVIDER: (DIGEST, 18), other: ("cd" * 32, 24)}
        cases = probe_cases.build(PROVIDER, other, f"{root}/../not-matlab", root,
                                  lambda p: ids[str(p)], lambda p: digests[str(p)])
        good = probe_cases.text(cases["good"][1])
        rejected = 0
        for name, (before, after, expected, profile) in cases.items():
            phases = dict(zip(a.PROVIDER_FILES[:2], (probe_cases.text(before), probe_cases.text(after))))
            present = {f: t for f, t in phases.items() if t is not None}
            absent = [f for f, t in phases.items() if t is None]
            with self.subTest(case=name):
                r = self.receipt_with(present, absent)
                # The qualified summaries describe the good phases under the pinned job
                # profile (COMPATIBLE); any other raw phases make them claim too much.
                # A native_getenv record bears on no summary.
                if (phases == {f: good for f in phases} or name == "both phases: native_getenv record"
                        or name == "both phases: identity disagrees with the file on disk"):  # disk-only defect
                    self.assertEqual(r["status"], "EXACT_REPEAT_DIAGNOSTIC", (name, r.get("error")))
                else:
                    self.assertInvalid(r, name)
                    rejected += 1
                if expected is False and not absent:
                    with tempfile.TemporaryDirectory() as tmp:
                        for f, t in present.items():
                            (pathlib.Path(tmp)/f).write_text(t)
                        raw = a.recompute(pathlib.Path(tmp))
                    if name in probe_cases.POST_RUN_ONLY:
                        self.assertEqual(raw["provider"], a.QUALIFIED)  # needs the files on disk
                        continue
                    self.assertEqual(raw["provider"], a.UNQUALIFIED, name)
                    honest = {"provider_qualification.txt": a.UNQUALIFIED + "\n",
                              "provider_qualification_error.txt": raw["error"],
                              "effective_profile.txt": a.UNQUALIFIED_PROFILE + "\n",
                              "backend_ownership.txt": a.UNQUALIFIED_BACKEND + "\n",
                              "loaded_library_hashes.tsv": ""}
                    r = self.receipt_with(dict(present, **honest))
                    self.assertEqual((r["status"], r["provider"]), ("EXACT_REPEAT_DIAGNOSTIC", a.UNQUALIFIED), r.get("error"))
        self.assertGreater(rejected, 70)


if __name__ == "__main__":
    unittest.main()
