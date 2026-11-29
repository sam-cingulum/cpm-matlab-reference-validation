"""Synthetic arm receipts; no MATLAB or original holdout access."""
import atexit
import functools
import pathlib
import re
import shutil
import tempfile
import unittest

import arm_receipt as a
import probe_cases
import compare_arms
import preflight_check

PROVIDER = "/opt/hostedtoolcache/MATLAB/R2026b/bin/glnxa64/mkl.so"
WRAPPER = "/opt/hostedtoolcache/MATLAB/R2026b/bin/glnxa64/libmwblas.so"
DIGEST = "ab" * 32
NAMES = ("mkl_serv_get_max_threads", "mkl_serv_domain_get_max_threads", "mkl_serv_get_dynamic",
         "MKL_Get_Version_String", "MKL_CBWR_Get")
BACKEND = ("dgemm_", "ddot_", "dgeqrf_", "dpotrf_")
VERSION = probe_cases.VERSION


def staged_validator():
    """hash_loaded.py with the mock provider's digest and size as the pinned build."""
    directory = pathlib.Path(tempfile.mkdtemp(prefix="receipt-validator-"))
    atexit.register(shutil.rmtree, directory, True)
    source = pathlib.Path(__file__).with_name("hash_loaded.py").read_text()
    for pattern, value in ((r'PIN_SHA256 = "[0-9a-f]{64}"', f'PIN_SHA256 = "{DIGEST}"'), (r"PIN_SIZE = [0-9]+", "PIN_SIZE = 18")):
        source, count = re.subn(pattern, value, source)
        assert count == 1
    path = directory / "hash_loaded.py"
    path.write_text(source)
    return path


VALIDATOR = staged_validator()
receipt = functools.partial(a.receipt, validator=VALIDATOR)
recompute = functools.partial(a.recompute, validator=VALIDATOR)
compare = functools.partial(compare_arms.compare, validator=VALIDATOR)
ROOT = a.hl.MATLAB_ROOT


def records_for(*phases):
    """effective_records.txt for the given before/after phase texts."""
    return a.hl.records_text(*[None if t is None else t.encode() for t in phases], ROOT)


def raw_phase(values=None, glob=None, extra=()):
    library = f"library\t{PROVIDER}\t2049\t77\t18"
    values = {"mkl_serv_get_max_threads": "1", "mkl_serv_domain_get_max_threads:BLAS": "1",
              "mkl_serv_domain_get_max_threads:LAPACK": "1", "mkl_serv_get_dynamic": "1",
              "MKL_Get_Version_String": VERSION, "MKL_CBWR_Get:BRANCH": "2", "MKL_CBWR_Get:ALL": "2",
              **(values or {})}
    rows = ["header\tmkl_service.h\t02ff230034b626727576886decbdce2a01b76728e59b9d708e884d5bd153e2c7",
            "header\tmkl_types.h\t0039030497854ba329fe20f6a89bef50c9ab3901f44a1aaef39fbc842a1a0cc4",
            "constant\tMKL_DOMAIN_BLAS\t1\tmkl_types.h:119", "constant\tMKL_DOMAIN_LAPACK\t5\tmkl_types.h:123",
            "constant\tMKL_CBWR_BRANCH\t1\tmkl_types.h:128", "constant\tMKL_CBWR_ALL\t-1\tmkl_types.h:129",
            "constant\tMKL_CBWR_BRANCH_OFF\t1\tmkl_types.h:137", "constant\tMKL_CBWR_AUTO\t2\tmkl_types.h:138",
            "constant\tMKL_CBWR_COMPATIBLE\t3\tmkl_types.h:139",
            "native_getenv\tMKL_CBWR\tCOMPATIBLE",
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
                   "backend_ownership.txt": f"BACKEND_PROVIDER_OWNS_ALL | {SUMMARY}\n",
                   "effective_records.txt": records_for(raw_phase(), raw_phase())}


def write_preflight(root, provider=PROVIDER, digest=DIGEST):
    """The preflight files of a query job: raw files (content free, only bound by digest) and a result."""
    import hashlib
    raw = {name: f"{name} raw\n" for name in preflight_check.RAW_FILES}
    for name, text in raw.items():
        (root/name).write_text(text)
    lines = [preflight_check.OK, f"provider\t{provider}\t{digest}",
             "run\ta\tMKL_NUM_THREADS=1\tMKL_CBWR=AUTO\tthreads=1\tcbwr=2\tdynamic=1",
             "run\tb\tMKL_NUM_THREADS=2\tMKL_CBWR=COMPATIBLE\tthreads=2\tcbwr=3\tdynamic=1"]
    lines += [f"file\t{name}\t{hashlib.sha256(text.encode()).hexdigest()}" for name, text in raw.items()]
    (root/preflight_check.RESULT).write_text("\n".join(lines) + "\n")


class ReceiptTest(unittest.TestCase):
    def fixture(self, root, arm):
        lines = [f"arm={arm}", "MATLAB function entered", f"version={a.VERSION}"]
        stages = a.arm_stages(arm)
        if arm == "query-only":
            assert set(QUALIFIED_FILES) == set(a.PROVIDER_FILES)
            for f, text in QUALIFIED_FILES.items():
                (root/f).write_text(text)
            write_preflight(root)
        for stage in stages:
            lines += [f"stage={stage}", "maxNumCompThreads=1"]
            for key,value in a.CONTROLS.items():
                # Genuine MATLAB R2026b clears MKL_NUM_THREADS from its own environment (<empty> in
                # every snapshot of run 46266477832) and leaves the other two controls as launched.
                current = "<empty>" if key == "MKL_NUM_THREADS" else value
                lines += [f"initial {key} count=1", f"initial {key}={value}",
                          f"MATLAB current {key}={current}"]
            verbose = arm == "verbose-only"
            lines += [f"initial MKL_VERBOSE count={int(verbose)}"]
            if verbose:
                lines += ["initial MKL_VERBOSE=1"]
            lines += [f"MATLAB current MKL_VERBOSE={'1' if verbose else '<empty>'}"]
            (root/f"maps-{stage}.txt").write_text(
                "1234-5678 r-xp 00000000 08:01 42 /opt/hostedtoolcache/MATLAB/R2026b/bin/glnxa64/mkl.so\n")
            if stage == "entry":
                lines += ["argv -singleCompThread count=1", "argv -batch count=1"] + a.warmup_markers()
            if stage == "after_warmup" and arm == "query-only":
                lines += ["compiling read-only MEX probe"]
            if stage.startswith("after_rep"):
                rep = int(stage[-1])
                # kernel markers in actual log precede the after_rep snapshot.
                begin = lines.index(f"stage={stage}")
                lines[begin:begin] = a.expected_markers()[(rep-1)*8:rep*8]
        lines += ["EFFECTIVE_MKL_DIAGNOSTIC_COMPLETE"]
        (root/"entry.txt").write_text("\n".join(lines)+"\n")
        for name,count in a.INPUTS.items():
            (root/f"input-{name}.bin").write_bytes(bytes(count*8))
        for name,count in {**a.WARMUP_INPUTS, **a.WARMUP_OUTPUTS}.items():
            (root/f"{name}.bin").write_bytes(bytes(count*8))
        for name,count in a.OUTPUTS.items():
            for rep in (1,2):
                (root/f"{name}-r{rep}.bin").write_bytes(bytes(count*8))
        job = root/"job.log"
        output = []
        if verbose:
            output.append("MKL_VERBOSE oneMKL 2025 Update 3 Product build 20251007 for Intel(R) 64 architecture "
                          "Intel(R) Architecture processors, Lnx 2.45GHz ilp64 intel_thread")
        for marker in a.warmup_markers() + a.expected_markers():
            output.append("2026-11-28T12:00:00Z "+marker)
            if marker.startswith("BEGIN") and verbose:
                operation = ({"gemm": "DGEMM", "dot": "DDOT", "qr": "DGEQRF", "chol": "DPOTRF"}[marker.split()[1]]
                             if "KERNEL" in marker else "DGEMM")
                output.append(f"MKL_VERBOSE {operation}() 1ms CNR:AUTO CBWR:AUTO NThr:1")
        job.write_text("\n".join(output)+"\n")
        return job

    def test_arms(self):
        for arm in a.ARMS:
            with self.subTest(arm=arm), tempfile.TemporaryDirectory() as tmp:
                root = pathlib.Path(tmp)
                job = self.fixture(root,arm)
                r = receipt(root,arm,job)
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
                        bad_r = receipt(root,arm,job)
                        self.assertEqual(bad_r["status"],"INCOMPLETE_OR_INVALID")
                        self.assertIn("effective profile summary contradicts",bad_r["error"])
                    (root/"provider_qualification.txt").write_text("UNQUALIFIED_PROVIDER_EVIDENCE\n")
                    (root/"effective_profile.txt").write_text("EFFECTIVE_PROFILE_MATCH\n")
                    bad_r = receipt(root,arm,job)
                    self.assertEqual(bad_r["status"],"INCOMPLETE_OR_INVALID")
                    self.assertIn("summaries claim more than the unqualified raw phases",bad_r["error"])
                    (root/"provider_qualification.txt").write_text("MAYBE\n")
                    self.assertIn("invalid query provider status", receipt(root,arm,job)["error"])
                    (root/"provider_qualification.txt").write_text("SAME_MAPPED_PROVIDER_BEFORE_AFTER\n")
                    backend = root/"backend_ownership.txt"
                    for bad in ("", "BACKEND_PROVIDER_OWNS_ALL\n", "BACKEND_MAYBE | x\n",
                                "BACKEND_UNPROVEN:  | x\n", f"BACKEND_UNPROVEN: x | {SUMMARY}\n",
                                "BACKEND_PROVIDER_OWNS_ALL | provider dgemm_=/x\n"):
                        backend.write_text(bad)
                        bad_r = receipt(root,arm,job)
                        self.assertEqual(bad_r["status"],"INCOMPLETE_OR_INVALID", bad)
                        self.assertIn("backend ownership summary contradicts",bad_r["error"])
                    backend.write_text(f"BACKEND_PROVIDER_OWNS_ALL | {SUMMARY}\n")
                else:
                    self.assertEqual(r["backend_ownership"], "NOT_APPLICABLE_NO_QUERY")
                self.assertEqual(r["job_log"]["status"],"VERBOSE_NTHR_COMPLETE"
                                 if arm=="verbose-only" else "QUIET_LOG_OBSERVED")
                self.assertEqual(receipt(root,arm)["job_log"]["status"],"AWAITING_AUTHENTICATED_JOB_LOG")

    def test_cross_arm(self):
        with tempfile.TemporaryDirectory() as tmp:
            dirs = [pathlib.Path(tmp)/arm for arm in a.ARMS]
            for root,arm in zip(dirs,a.ARMS):
                root.mkdir()
                self.fixture(root,arm)
                (root/"identity.txt").write_text(
                    f"run=1\nattempt=1\nref=refs/heads/diagnostic\nhead={'a'*40}\n"
                    f"os=ubuntu-22.04\narm={arm}\nreplica=1\nModel name: AMD EPYC 9V45\n")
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
                    f"os=ubuntu-22.04\narm={arm}\nreplica=1\nArchitecture:                         x86_64\n{model}\n"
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
            self.assertEqual(receipt(root,"uninstrumented",job)["strict_startup"],"STRICT_CONTROLS_MATCH")
            output = root/"dot-r2.bin"
            output.write_bytes(bytes.fromhex("0000000000000080")) # signed zero differs
            self.assertEqual(receipt(root,"uninstrumented",job)["status"],"REPEAT_WORD_MISMATCH")
            output.write_bytes(bytes(8))
            output.write_bytes(bytes(7))
            self.assertEqual(receipt(root,"uninstrumented",job)["status"],"INCOMPLETE_OR_INVALID")
            output.write_bytes(bytes(8))
            (root/"mkl_before.tsv").write_text("unexpected")
            self.assertEqual(receipt(root,"uninstrumented",job)["status"],"INCOMPLETE_OR_INVALID")
            (root/"mkl_before.tsv").unlink()
            entry.write_text(text.replace("initial MKL_VERBOSE count=0","initial MKL_VERBOSE count=1"))
            self.assertEqual(receipt(root,"uninstrumented",job)["status"],"INCOMPLETE_OR_INVALID")
            entry.write_text(text)
            job.write_text(job.read_text().replace("BEGIN_KERNEL dot rep=1","BEGIN_KERNEL dot rep=1\nMKL_VERBOSE DDOT() NThr:1"))
            self.assertEqual(receipt(root,"uninstrumented",job)["status"],"INCOMPLETE_OR_INVALID")
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            job = self.fixture(root,"verbose-only")
            job.write_text(job.read_text().replace("NThr:1","NThr:2").replace(" CBWR:AUTO",""))
            r = receipt(root,"verbose-only",job)
            self.assertFalse(r["job_log"]["all_reported_NThr_one"])
            self.assertFalse(r["job_log"]["explicit_CBWR_complete"])
            job.write_text(job.read_text().replace("DDOT()", "DGEMM()"))
            self.assertEqual(receipt(root,"verbose-only",job)["job_log"]["status"],"VERBOSE_NTHR_INCOMPLETE")
            job.write_text(job.read_text().replace("NThr:2","unknown"))
            self.assertEqual(receipt(root,"verbose-only",job)["job_log"]["status"],"VERBOSE_NTHR_INCOMPLETE")
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            job = self.fixture(root,"query-only")
            (root/"mkl_after.tsv").unlink()
            self.assertEqual(receipt(root,"query-only",job)["status"],"INCOMPLETE_OR_INVALID")


    def receipt_with(self, files, absent=()):
        """The query-only receipt over the good fixture with `files` replaced. The records
        summary follows the phases unless the case sets it: most cases are about other files."""
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            job = self.fixture(root, "query-only")
            for f, text in files.items():
                (root/f).write_bytes(text if isinstance(text, bytes) else text.encode())
            for f in absent:
                (root/f).unlink()
            if "effective_records.txt" not in files:
                (root/"effective_records.txt").write_text(records_for(
                    *[(root/f).read_text() if (root/f).is_file() else None for f in a.PROVIDER_FILES[:2]]))
            return receipt(root, "query-only", job)

    def assertInvalid(self, r, name):
        self.assertEqual(r["status"], "INCOMPLETE_OR_INVALID", (name, r.get("error")))
        self.assertEqual(r["provider"], "UNQUALIFIED", name)

    def test_strict_startup_controls_audit(self):
        """Control audit (29 Nov 2026 ruling): the launch environment and the command line are
        judged exactly; MATLAB's own later getenv of MKL_NUM_THREADS is recorded only, because
        genuine MATLAB clears it and the in-process getters carry that role. Every other control
        still fails closed, in any single stage."""
        def edit_stage(text, stage, old, new_text):
            blocks = text.split("stage=")
            hit = [i for i, b in enumerate(blocks) if b.startswith(stage + "\n")]
            self.assertEqual(len(hit), 1)
            self.assertIn(old, blocks[hit[0]])
            blocks[hit[0]] = blocks[hit[0]].replace(old, new_text)
            return "stage=".join(blocks)
        for arm in a.ARMS:
            with tempfile.TemporaryDirectory() as tmp:
                root = pathlib.Path(tmp)
                job = self.fixture(root, arm)
                entry = root/"entry.txt"
                text = entry.read_text()
                def strict(edited):
                    entry.write_text(edited)
                    return receipt(root, arm, job)
                base = receipt(root, arm, job)
                self.assertEqual(base["strict_startup"], "STRICT_CONTROLS_MATCH")
                # What MATLAB really does is recorded, never judged.
                for stage, block in base["stages"].items():
                    self.assertEqual(block["controls"]["MKL_NUM_THREADS"], {"initial": ["1"], "current": "<empty>"})
                for value in ("1", "0", "<unexpected redacted>"):
                    for stage in base["stages"]:
                        r = strict(edit_stage(text, stage, "MATLAB current MKL_NUM_THREADS=<empty>",
                                              f"MATLAB current MKL_NUM_THREADS={value}"))
                        self.assertEqual(r["strict_startup"], "STRICT_CONTROLS_MATCH", (stage, value))
                        self.assertEqual(r["stages"][stage]["controls"]["MKL_NUM_THREADS"]["current"], value)
                # Still fatal, in the first, a middle and the last stage.
                for stage in (base["stages"].__iter__().__next__(), "after_rep1", "exit"):
                    for what, old, new_text in (
                            ("launch MKL_NUM_THREADS", "initial MKL_NUM_THREADS=1", "initial MKL_NUM_THREADS=0"),
                            ("launch MKL_NUM_THREADS absent", "initial MKL_NUM_THREADS count=1\ninitial MKL_NUM_THREADS=1",
                             "initial MKL_NUM_THREADS count=0"),
                            ("launch OMP_NUM_THREADS", "initial OMP_NUM_THREADS=1", "initial OMP_NUM_THREADS=0"),
                            ("current OMP_NUM_THREADS", "MATLAB current OMP_NUM_THREADS=1", "MATLAB current OMP_NUM_THREADS=0"),
                            ("launch MKL_CBWR", "initial MKL_CBWR=COMPATIBLE", "initial MKL_CBWR=0"),
                            ("current MKL_CBWR", "MATLAB current MKL_CBWR=COMPATIBLE", "MATLAB current MKL_CBWR=<empty>"),
                            ("maxNumCompThreads", "maxNumCompThreads=1", "maxNumCompThreads=2")):
                        r = strict(edit_stage(text, stage, old, new_text))
                        self.assertEqual((r["status"] == "EXACT_REPEAT_DIAGNOSTIC", r["strict_startup"]),
                                         (True, "STRICT_CONTROLS_FAIL"), (arm, stage, what))
                entry.write_text(text)

    def test_genuine_matlab_entry_logs_match_the_strict_controls(self):
        """The entry.txt that genuine MATLAB R2026b wrote in run 46266477832 (one per arm, Ubuntu 22.04)
        is judged by the strict controls. The old rule failed all of them on MKL_NUM_THREADS alone."""
        real = pathlib.Path(__file__).with_name("real_run_46266477832")
        for arm in a.ARMS:
            with tempfile.TemporaryDirectory() as tmp:
                root = pathlib.Path(tmp)
                job = self.fixture(root, arm)
                genuine = (real/f"{arm}.entry.txt").read_bytes()
                self.assertIn(b"MATLAB current MKL_NUM_THREADS=<empty>\n", genuine)
                (root/"entry.txt").write_bytes(genuine)
                r = receipt(root, arm, job)
                self.assertEqual((r["status"], r["strict_startup"]),
                                 ("EXACT_REPEAT_DIAGNOSTIC", "STRICT_CONTROLS_MATCH"), arm)
                for block in r["stages"].values():
                    self.assertEqual(block["controls"]["MKL_NUM_THREADS"], {"initial": ["1"], "current": "<empty>"})
                    self.assertEqual(block["controls"]["MKL_CBWR"], {"initial": ["COMPATIBLE"], "current": "COMPATIBLE"})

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
            "raw LAPACK threads 2 behind MATCH": {"mkl_before.tsv": raw_phase({"mkl_serv_domain_get_max_threads:LAPACK": "2"})},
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
            "raw rejection, error rewritten": dict(unq, **{"mkl_after.tsv": raw_phase({"mkl_serv_get_dynamic": "17"}),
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
            "D3 4: MKL_Get_Dynamic 17": lambda t: t.replace("mkl_serv_get_dynamic\t1\t", "mkl_serv_get_dynamic\t17\t"),
            "D3 5: empty version string": lambda t: t.replace(f"MKL_Get_Version_String\t{VERSION}\t", "MKL_Get_Version_String\t\t"),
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
                    error = recompute(root)["error"]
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
        self.assertEqual(len(summaries), 7)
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
                        self.assertEqual(receipt(root, arm, job)["status"], "EXACT_REPEAT_DIAGNOSTIC")
                        data = (root/f).read_bytes()
                        changed = edit(data)
                        self.assertNotEqual(changed, data)
                        (root/f).write_bytes(changed)
                        r = receipt(root, arm, job)
                        self.assertEqual(r["status"], "INCOMPLETE_OR_INVALID", (arm, f, kind, r.get("error")))
        self.assertEqual(a.exact_lines(b"a\x0bb\xc2\x85c\xe2\x80\xa8d\n\ne\n", "x"), ["a\x0bb\x85c\u2028d", "", "e"])
        for bad in (b"", b"a", b"a\r\n", b"a\rb\n", b"\xff\n"):
            with self.assertRaises(ValueError):
                a.exact_lines(bad, "x")

    def test_exact_mismatch_reasons(self):
        reason = "EFFECTIVE_PROFILE_MISMATCH: after MKL_CBWR_Get:ALL=65539 (UNKNOWN) expected AUTO 2\n"
        files = {"mkl_after.tsv": raw_phase({"MKL_CBWR_Get:ALL": "65539"})}
        r = self.receipt_with(dict(files, **{"effective_profile.txt": reason}))
        self.assertEqual((r["status"], r["provider"], r["effective_profile"]),
                         ("EXACT_REPEAT_DIAGNOSTIC", "SAME_MAPPED_PROVIDER_BEFORE_AFTER", reason.strip()), r.get("error"))
        for bad in ("EFFECTIVE_PROFILE_MISMATCH: after MKL_CBWR_Get:ALL=65539\n",
                    "EFFECTIVE_PROFILE_MISMATCH: before MKL_CBWR_Get:ALL=65539 (UNKNOWN) expected AUTO 2\n",
                    "EFFECTIVE_PROFILE_MISMATCH: after MKL_CBWR_Get:ALL=65539 (UNKNOWN) expected 3\n",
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
                        raw = recompute(pathlib.Path(tmp))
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

    # ---- warm-up, records and replica identity (step b) ----

    def edit_entry(self, arm, edit, files=None):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            job = self.fixture(root, arm)
            for f, text in (files or {}).items():
                (root/f).write_bytes(text)
            entry = root/"entry.txt"
            text = entry.read_text()
            changed = edit(text)
            self.assertNotEqual(changed, text)
            entry.write_text(changed)
            return receipt(root, arm, job)

    def test_warmup_is_required_and_ordered(self):
        first, last = a.warmup_markers()[0], a.warmup_markers()[-1]
        for arm in a.ARMS:
            edits = {
                "no warm-up markers": lambda t: "".join(l + "\n" for l in t.splitlines() if "_WARMUP " not in l),
                "tier 64 missing": lambda t: "".join(l + "\n" for l in t.splitlines() if "tier64" not in l),
                "tier order swapped": lambda t: t.replace("tier4", "tierX").replace("tier64", "tier4").replace("tierX", "tier64"),
                "duplicate begin": lambda t: t.replace(first + "\n", first + "\n" + first + "\n"),
                "warm-up after the snapshot": lambda t: t.replace(last + "\n", "").replace(
                    "stage=after_warmup\n", "stage=after_warmup\n" + last + "\n"),
                "warm-up before the entry snapshot": lambda t: first + "\n" + t.replace(first + "\n", "", 1),
                "after_warmup stage missing": lambda t: t.replace("stage=after_warmup\n", "stage=after_warmup_x\n"),
            }
            for name, edit in edits.items():
                with self.subTest(arm=arm, edit=name):
                    r = self.edit_entry(arm, edit)
                    self.assertEqual(r["status"], "INCOMPLETE_OR_INVALID", (name, r.get("error")))
        with self.subTest(arm="query-only", edit="probe compiled before the warm-up"):
            r = self.edit_entry("query-only", lambda t: t.replace("compiling read-only MEX probe\n", "").replace(
                "stage=entry\n", "compiling read-only MEX probe\nstage=entry\n", 1))
            self.assertIn("probe compiled before the warm-up", r["error"])

    def test_warmup_words_are_read_and_bounded(self):
        for name, count in {**a.WARMUP_INPUTS, **a.WARMUP_OUTPUTS}.items():
            for kind, payload in (("short", bytes(count*8 - 8)), ("long", bytes(count*8 + 8)),
                                  ("NaN", bytes.fromhex("000000000000f87f") + bytes(count*8 - 8)),
                                  ("Inf", bytes.fromhex("000000000000f07f") + bytes(count*8 - 8))):
                with self.subTest(file=name, kind=kind), tempfile.TemporaryDirectory() as tmp:
                    root = pathlib.Path(tmp)
                    job = self.fixture(root, "uninstrumented")
                    (root/f"{name}.bin").write_bytes(payload)
                    self.assertEqual(receipt(root, "uninstrumented", job)["status"], "INCOMPLETE_OR_INVALID")
            with self.subTest(file=name, kind="absent"), tempfile.TemporaryDirectory() as tmp:
                root = pathlib.Path(tmp)
                job = self.fixture(root, "uninstrumented")
                (root/f"{name}.bin").unlink()
                self.assertEqual(receipt(root, "uninstrumented", job)["status"], "INCOMPLETE_OR_INVALID")
        self.assertEqual(a.WARMUP_INPUTS["warm4-a"], 16)
        self.assertEqual(a.WARMUP_OUTPUTS["warm64-solve"], 64)
        self.assertEqual(a.WARMUP_OUTPUTS["warm64-chol"], 4096)

    def test_warmup_markers_in_the_job_log(self):
        for arm in a.ARMS:
            with self.subTest(arm=arm), tempfile.TemporaryDirectory() as tmp:
                root = pathlib.Path(tmp)
                job = self.fixture(root, arm)
                text = job.read_text()
                for name, changed in {"markers missing": text.replace("BEGIN_WARMUP tier4", "BEGIN_WARM tier4"),
                                      "markers reordered": text.replace("END_WARMUP tier4", "END_WARMUP tier99")}.items():
                    job.write_text(changed)
                    self.assertEqual(receipt(root, arm, job)["status"], "INCOMPLETE_OR_INVALID", name)
                job.write_text(text)
                self.assertEqual(receipt(root, arm, job)["status"], "EXACT_REPEAT_DIAGNOSTIC")

    def test_verbose_arm_records_warmup_calls_and_cnr(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            job = self.fixture(root, "verbose-only")
            log = receipt(root, "verbose-only", job)["job_log"]
            self.assertEqual(log["status"], "VERBOSE_NTHR_COMPLETE")
            self.assertEqual(log["warmup_call_count"], 2)
            self.assertEqual(log["first_call_CNR"], "AUTO")
            self.assertEqual(log["CNR_values"], ["AUTO"])
            self.assertTrue(log["banner_names_pinned_build"])
            self.assertTrue(log["all_reported_NThr_one"])
            # A warm-up call with two threads counts against "every call reports 1".
            job.write_text(job.read_text().replace("DGEMM() 1ms CNR:AUTO CBWR:AUTO NThr:1", "DGEMM() 1ms CNR:AUTO CBWR:AUTO NThr:2", 1))
            self.assertFalse(receipt(root, "verbose-only", job)["job_log"]["all_reported_NThr_one"])
            # Another build's banner is recorded, not accepted silently.
            job.write_text(job.read_text().replace("2025 Update 3 Product build 20251007", "2026 Update 0 Product build 20260401"))
            self.assertFalse(receipt(root, "verbose-only", job)["job_log"]["banner_names_pinned_build"])
            # Mixed CNR tokens are all kept.
            job.write_text(job.read_text().replace("CNR:AUTO", "CNR:COMPATIBLE", 1))
            self.assertEqual(receipt(root, "verbose-only", job)["job_log"]["CNR_values"], ["AUTO", "COMPATIBLE"])

    def test_hypothesis_records_are_records_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            job = self.fixture(root, "query-only")
            r = receipt(root, "query-only", job)
            h = r["hypothesis_records"]
            self.assertEqual(h["status"], "RECORD_ONLY_NOT_A_VERDICT")
            self.assertEqual(h["requested_MKL_CBWR"], {"initial": ["COMPATIBLE"], "current": "COMPATIBLE"})
            self.assertEqual(h["effective_CBWR_raw"], {"before": {"ALL": 2, "BRANCH": 2}, "after": {"ALL": 2, "BRANCH": 2}})
            self.assertIs(h["effective_CBWR_unchanged_across_run"], True)
            self.assertEqual(h["native_getenv_MKL_CBWR"], "COMPATIBLE")
            self.assertEqual(h["version_string"], VERSION)
            self.assertTrue(h["mkl_so_mapped_after_warmup"])
            self.assertEqual(len(r["effective_records"]), 4)
            self.assertNotIn("verbose", h)
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            job = self.fixture(root, "verbose-only")
            h = receipt(root, "verbose-only", job)["hypothesis_records"]
            self.assertEqual(h["verbose"]["CNR_values"], ["AUTO"])
            self.assertNotIn("effective_CBWR_raw", h)
        # A different effective mode is a record and a profile mismatch, never a status change.
        after = raw_phase({"MKL_CBWR_Get:BRANCH": "3", "MKL_CBWR_Get:ALL": "3"})
        reason = ("EFFECTIVE_PROFILE_MISMATCH: after MKL_CBWR_Get:ALL=3 (COMPATIBLE) expected AUTO 2; "
                  "after MKL_CBWR_Get:BRANCH=3 (COMPATIBLE) expected AUTO 2\n")
        r = self.receipt_with({"mkl_after.tsv": after, "effective_profile.txt": reason})
        self.assertEqual((r["status"], r["effective_profile"]), ("EXACT_REPEAT_DIAGNOSTIC", reason.strip()), r.get("error"))
        self.assertIs(r["hypothesis_records"]["effective_CBWR_unchanged_across_run"], False)
        self.assertEqual(r["hypothesis_records"]["effective_CBWR_raw"]["after"], {"ALL": 3, "BRANCH": 3})

    def test_raw_cbwr_survives_an_unqualified_provider(self):
        """The raw CBWR value is a record even when the provider set failed (ruling 1)."""
        unq = {"provider_qualification.txt": "UNQUALIFIED_PROVIDER_EVIDENCE\n",
               "effective_profile.txt": "EFFECTIVE_PROFILE_MISMATCH: provider evidence unqualified\n",
               "backend_ownership.txt": "BACKEND_UNPROVEN: provider evidence unqualified\n",
               "loaded_library_hashes.tsv": ""}
        rows = (f"provider_precheck\tunqualified\nunqualified_record\tMKL_CBWR_Get:BRANCH\t2\t{PROVIDER}\n"
                f"unqualified_record\tMKL_CBWR_Get:ALL\t2\t{PROVIDER}\n"
                + "".join(f"query_unavailable\t{n}\tprovider_set_unqualified\n" for n in NAMES))
        phase = raw_phase().split("library\t")[0] + rows
        error = "ValueError: mkl_before.tsv: unqualified provider check\n"
        files = dict(unq, **{"mkl_before.tsv": phase, "mkl_after.tsv": phase, "provider_qualification_error.txt": error})
        r = self.receipt_with(files)
        self.assertEqual((r["status"], r["provider"]), ("EXACT_REPEAT_DIAGNOSTIC", "UNQUALIFIED_PROVIDER_EVIDENCE"), r.get("error"))
        self.assertEqual([x["value"] for x in r["effective_records"]], [2, 2, 2, 2])
        self.assertIs(r["hypothesis_records"]["effective_CBWR_unchanged_across_run"], True)
        self.assertNotIn("version_string", r)
        # The records summary may neither drop the raw values nor invent them.
        for bad in (records_for(None, None), records_for(raw_phase({"MKL_CBWR_Get:ALL": "3"}), phase)):
            self.assertInvalid(self.receipt_with(dict(files, **{"effective_records.txt": bad})), bad)

    def test_records_summary_is_bound_to_the_raw_phases(self):
        good = records_for(raw_phase(), raw_phase())
        self.assertEqual(self.receipt_with({"effective_records.txt": good})["status"], "EXACT_REPEAT_DIAGNOSTIC")
        lines = good.splitlines(keepends=True)
        for name, bad in {"empty": "", "one line dropped": "".join(lines[1:]), "value edited": good.replace("\t2\tAUTO", "\t3\tAUTO", 1),
                          "label edited": good.replace("AUTO", "COMPATIBLE", 1), "CRLF": good.replace("\n", "\r\n"),
                          "provider edited": good.replace("mkl.so", "mkl.so.x", 1),
                          "unavailable": good.replace(lines[0], lines[0].split("\t2\t")[0] + "\tunavailable\n"),
                          "extra line": good + good.splitlines(keepends=True)[0]}.items():
            with self.subTest(records=name):
                self.assertInvalid(self.receipt_with({"effective_records.txt": bad}), name)

    def test_replica_identity_and_pair_comparison(self):
        def identity_text(arm, replica, model="AMD EPYC 7763 64-Core Processor", os_name="ubuntu-22.04", run="1"):
            return (f"run={run}\nattempt=1\nref=refs/heads/diagnostic\nhead={'a'*40}\njob=diagnostic\n"
                    f"os={os_name}\narm={arm}\nreplica={replica}\nModel name:    {model}\n")
        with tempfile.TemporaryDirectory() as tmp:
            dirs = {}
            for arm, replica in (("uninstrumented", 2), ("query-only", 1), ("verbose-only", 3)):
                dirs[arm] = pathlib.Path(tmp)/arm
                dirs[arm].mkdir()
                self.fixture(dirs[arm], arm)
                (dirs[arm]/"identity.txt").write_text(identity_text(arm, replica))
            # Replica numbers differ by design; CPU, OS, run and head may not.
            result = compare([dirs[arm] for arm in a.ARMS])
            self.assertTrue(result["all_exact"])
            self.assertEqual(sorted(result["comparisons"]), sorted([*a.WARMUP_OUTPUTS, *a.OUTPUTS]))
            self.assertEqual(compare_arms.identity(dirs["query-only"], "query-only")["replica"], "1")
            for field, wrong in (("replica", "replica=0"), ("replica", "replica=01"), ("replica", "replica= 1"),
                                 ("replica", "replica=x"), ("replica", "")):
                text = identity_text("query-only", 1)
                changed = text.replace("replica=1", wrong) if wrong else text.replace("replica=1\n", "")
                (dirs["query-only"]/"identity.txt").write_text(changed)
                with self.subTest(replica=wrong), self.assertRaises(ValueError):
                    compare_arms.identity(dirs["query-only"], "query-only")
            (dirs["query-only"]/"identity.txt").write_text(identity_text("query-only", 1) + "replica=2\n")
            with self.assertRaises(ValueError):
                compare_arms.identity(dirs["query-only"], "query-only")
            for kind, text in {"CPU": identity_text("query-only", 1, "AMD EPYC 9V45 96-Core Processor"),
                               "OS": identity_text("query-only", 1, os_name="ubuntu-24.04"),
                               "run": identity_text("query-only", 1, run="2")}.items():
                (dirs["query-only"]/"identity.txt").write_text(text)
                with self.subTest(differs=kind), self.assertRaisesRegex(ValueError, "arms differ"):
                    compare([dirs[arm] for arm in a.ARMS])
            (dirs["query-only"]/"identity.txt").write_text(identity_text("query-only", 1))
            # A warm-up word that differs is a word effect, attributed to that instrument.
            word = bytes.fromhex("0000000000000080") + bytes(15*8)
            (dirs["verbose-only"]/"warm4-gemm.bin").write_bytes(word)
            result = compare([dirs[arm] for arm in a.ARMS])
            self.assertEqual(result["instrument_side_effects"],
                             {"query-only": "NO_OBSERVED_WORD_EFFECT", "verbose-only": "WORD_EFFECT_OBSERVED"})
            self.assertEqual(result["comparisons"]["warm4-gemm"]["verbose-only"], 15)
            # A different warm-up INPUT is a refusal, not a side effect.
            (dirs["query-only"]/"warm64-a.bin").write_bytes(word + bytes(4096*8 - 16*8))
            with self.assertRaisesRegex(ValueError, "input mismatch: warm64-a"):
                compare([dirs[arm] for arm in a.ARMS])

    def test_pair_and_unapproved_cpu_directly(self):
        def identity_text(arm, model="AMD EPYC 7763 64-Core Processor", run="1"):
            return (f"run={run}\nattempt=1\nref=refs/heads/diagnostic\nhead={'a'*40}\njob=diagnostic\n"
                    f"os=ubuntu-22.04\narm={arm}\nreplica=1\nModel name:    {model}\n")
        with tempfile.TemporaryDirectory() as tmp:
            dirs = {}
            for arm in a.ARMS:
                dirs[arm] = pathlib.Path(tmp)/arm
                dirs[arm].mkdir()
                self.fixture(dirs[arm], arm)
                (dirs[arm]/"identity.txt").write_text(identity_text(arm))
            compare_arms.compare_pair(dirs["uninstrumented"], dirs["query-only"], "query-only", VALIDATOR)
            # compare_pair is public: it refuses a pair from different runs or CPUs by itself.
            for text in (identity_text("query-only", run="2"), identity_text("query-only", "AMD EPYC 9V45 96-Core Processor")):
                (dirs["query-only"]/"identity.txt").write_text(text)
                with self.assertRaisesRegex(ValueError, "arms differ"):
                    compare_arms.compare_pair(dirs["uninstrumented"], dirs["query-only"], "query-only", VALIDATOR)
            # An unapproved CPU is read (replicas record it) but never accepted for comparison.
            for arm in a.ARMS:
                (dirs[arm]/"identity.txt").write_text(identity_text(arm, "Intel(R) Xeon(R) Platinum 8272CL CPU @ 2.60GHz"))
            self.assertFalse(compare_arms.identity_fields(dirs["query-only"])["cpu_approved"])
            with self.assertRaisesRegex(ValueError, "unapproved"):
                compare_arms.identity(dirs["query-only"], "query-only")
            with self.assertRaisesRegex(ValueError, "unapproved"):
                compare([dirs[arm] for arm in a.ARMS])

    def test_preflight_is_required_and_bound_in_the_query_arm(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            self.fixture(root, "query-only")
            good = receipt(root, "query-only")
            self.assertEqual(good["status"], "EXACT_REPEAT_DIAGNOSTIC", good.get("error"))
            self.assertEqual(good["preflight"]["result"], "PREFLIGHT_ABI_OK")
            self.assertEqual(sorted(good["preflight"]["files"]), sorted(preflight_check.PHASE_FILES + (
                "preflight-env.txt", "preflight-ldd.txt", "preflight-objdump.txt", "preflight-dlopen.txt")))
            original = (root/preflight_check.RESULT).read_text()
            def refused(reason):
                got = receipt(root, "query-only")
                self.assertEqual(got["status"], "INCOMPLETE_OR_INVALID", reason)
                self.assertRegex(got["error"], reason)
            for name in (preflight_check.RESULT, *preflight_check.RAW_FILES):
                data = (root/name).read_bytes()
                (root/name).unlink()
                with self.subTest(missing=name):
                    refused("missing preflight result|missing|differs")
                (root/name).write_bytes(data)
            (root/"preflight-ldd.txt").write_text("changed\n")
            refused("differs from the preflight result")
            (root/"preflight-ldd.txt").write_text("preflight-ldd.txt raw\n")
            (root/preflight_check.RESULT).write_text(original.replace(preflight_check.OK, preflight_check.REFUSED, 1))
            refused("not accepted")
            (root/preflight_check.RESULT).write_text(original.replace(DIGEST, "cd" * 32, 1))
            refused("preflight provider differs")
            (root/preflight_check.RESULT).write_text(original.replace(PROVIDER, PROVIDER.replace("R2026b", "R2026a"), 1))
            refused("preflight provider differs")
            (root/preflight_check.RESULT).write_text(original)
            self.assertEqual(receipt(root, "query-only")["status"], "EXACT_REPEAT_DIAGNOSTIC")

    def test_preflight_is_refused_in_the_other_arms(self):
        for arm in ("uninstrumented", "verbose-only"):
            with tempfile.TemporaryDirectory() as tmp:
                root = pathlib.Path(tmp)
                self.fixture(root, arm)
                good = receipt(root, arm)
                self.assertEqual(good["preflight"], "NOT_APPLICABLE_NO_QUERY")
                write_preflight(root)
                got = receipt(root, arm)
                self.assertEqual(got["status"], "INCOMPLETE_OR_INVALID")
                self.assertIn("unexpected preflight evidence", got["error"])

    def test_every_arm_receipt_carries_the_warmup_words(self):
        for arm in a.ARMS:
            with tempfile.TemporaryDirectory() as tmp:
                root = pathlib.Path(tmp)
                job = self.fixture(root, arm)
                r = receipt(root, arm, job)
                self.assertEqual(sorted(r["warmup"]["inputs"]), sorted(a.WARMUP_INPUTS))
                self.assertEqual(sorted(r["warmup"]["outputs"]), sorted(a.WARMUP_OUTPUTS))
                self.assertEqual(list(r["stages"]), a.arm_stages(arm))
                self.assertTrue(all(r["stages"][s]["mkl_so_mapped"] for s in r["stages"]))


if __name__ == "__main__":
    unittest.main()
