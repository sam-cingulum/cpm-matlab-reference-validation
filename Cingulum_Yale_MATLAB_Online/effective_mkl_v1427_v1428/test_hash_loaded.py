"""Exercise the production CLI in normal and optimized Python."""
import hashlib
import importlib.util
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest

import arm_receipt
import probe_cases

# Only the digest of the post-run flip: same size, different bytes.
FLIPPED = "both phases: in-process digests agree but differ from post-run"
MATCH_EXPECTED = (True, "unset", "backend-unproven")
LABELS = {"0": "OFF", "1": "BRANCH_OFF", "2": "AUTO", "3": "COMPATIBLE", "4": "SSE2", "8": "SSE4_2",
          "10": "AVX2", "12": "AVX512", "14": "AVX512_E1", "15": "AVX10"}


def oracle_records(rows, provider_root):
    """Independent derivation of effective_records.txt lines for one phase's rows."""
    if rows is None:
        return None
    found = {}
    for row in rows:
        fields = row.split("\t")
        if fields[0] in ("query", "unqualified_record") and fields[1:2] and fields[1].startswith("MKL_CBWR_Get:"):
            if (len(fields) != 4 or fields[1] in found or not re.fullmatch(r"-?(0|[1-9][0-9]{0,9})", fields[2])
                    or not -2**31 <= int(fields[2]) < 2**31
                    or not fields[3].startswith(provider_root + "/") or "/./" in fields[3] or "/../" in fields[3]
                    or "//" in fields[3]):
                return None
            found[fields[1]] = fields
    return found


def expected_records(before_rows, after_rows, root):
    lines = []
    for phase, rows in (("before", before_rows), ("after", after_rows)):
        found = oracle_records(rows, str(root))
        for name in ("MKL_CBWR_Get:ALL", "MKL_CBWR_Get:BRANCH"):
            if found is not None and name in found:
                value, provider = found[name][2], found[name][3]
                lines.append(f"cbwr_raw\t{phase}\t{name}\t{value}\t{LABELS.get(value, 'UNKNOWN')}\t{provider}\n")
            else:
                lines.append(f"cbwr_raw\t{phase}\t{name}\tunavailable\n")
    return "".join(lines)


def stage_validator(root, provider):
    """hash_loaded.py rewritten for the temporary root and the mock provider's own pin."""
    data = provider.read_bytes()
    source = pathlib.Path(__file__).with_name("hash_loaded.py").read_text()
    source = source.replace("/opt/hostedtoolcache/MATLAB", str(root))
    for pattern, value in ((r'PIN_SHA256 = "[0-9a-f]{64}"', f'PIN_SHA256 = "{hashlib.sha256(data).hexdigest()}"'),
                           (r"PIN_SIZE = [0-9]+", f"PIN_SIZE = {len(data)}")):
        source, count = re.subn(pattern, value, source)
        assert count == 1, pattern
    helper = root / "hash_loaded.py"
    helper.write_text(source)
    return helper


class ProviderEvidenceTests(unittest.TestCase):
    def test_cli_adversarial(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary).resolve()
            (root / "bin" / "glnxa64").mkdir(parents=True)
            provider = root / "bin" / "glnxa64" / "mkl.so"
            provider.write_bytes(b"synthetic provider")
            other = root / "bin" / "glnxa64" / "libmkl-other.so"
            other.write_bytes(b"other synthetic provider")
            outside = root.parent / root.name / ".." / "not-matlab"
            out = root / "out"
            out.mkdir()
            helper = stage_validator(root, provider)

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
                        (out / "effective_records.txt").write_text("stale\n")
                        original = provider.read_bytes()
                        if name == FLIPPED:
                            provider.write_bytes(bytes([original[0] ^ 1]) + original[1:])
                        try:
                            run = subprocess.run([sys.executable, *options, str(helper), str(out)],
                                                 capture_output=True, text=True, env=env)
                        finally:
                            provider.write_bytes(original)
                        self.assertEqual(run.returncode, 0 if expected else 1, run.stderr)
                        verdict = (out / "effective_profile.txt").read_text()
                        if expected in MATCH_EXPECTED:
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
                        # Raw CBWR values are recorded whatever the verdict, never stale.
                        self.assertEqual((out / "effective_records.txt").read_text(),
                                         expected_records(before_rows, after_rows, root))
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
                                arm_receipt.recompute(out, root, job_profile, helper)
                            continue
                        raw = arm_receipt.recompute(out, root, job_profile, helper)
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


class PinnedBuildTests(unittest.TestCase):
    """The pinned-build rule, called directly with deliberately wrong pins."""

    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("cpm_hash_loaded_pins", pathlib.Path(__file__).with_name("hash_loaded.py"))
        cls.hl = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.hl)

    def test_pins_are_the_inventory_values(self):
        # mkl.so of MATLAB R2026b Update 1, identical on ubuntu-22.04 and 24.04
        # (mkl-export-inventory run 46253901459, files.tsv).
        self.assertEqual(self.hl.PIN_SHA256, "afbb1eb0bf3423ab2b049f10047f1d89de097848ded1dd25db060baf81427d04")
        self.assertEqual(self.hl.PIN_SIZE, 59532072)
        self.assertEqual(self.hl.PIN_VERSION, "Version 2025.3-Product Build 20251007")
        self.assertEqual(self.hl.PIN_PROVIDER, "bin/glnxa64/mkl.so")
        self.assertEqual(self.hl.CBWR_AUTO, 2)

    def test_header_constants_match_the_installed_oneapi_header_when_present(self):
        header = pathlib.Path("/opt/intel/oneapi/mkl/2026.0/include/mkl_types.h")
        if not header.is_file():
            self.skipTest("oneMKL 2026.0 headers not installed")
        if hashlib.sha256(header.read_bytes()).hexdigest() != self.hl.HEADERS["mkl_types.h"]:
            self.skipTest("installed mkl_types.h is not the pinned file")
        lines = header.read_text().splitlines()
        for name, (value, where) in self.hl.CONSTANTS.items():
            number = int(where.split(":")[1])
            declared = lines[number - 1].split()
            self.assertEqual(declared[1], name, where)
            self.assertEqual(declared[2].replace("~0", "-1"), value, where)
        defined = {}
        for line in lines:
            fields = line.split()
            if len(fields) >= 3 and fields[0] == "#define" and fields[1].startswith("MKL_CBWR_"):
                defined[fields[1]] = fields[2]
        for value, label in self.hl.CBWR_LABELS.items():
            name = "MKL_CBWR_OFF" if label == "OFF" else "MKL_CBWR_" + label
            self.assertEqual(defined[name], str(value), name)

    def test_job_label_is_only_a_label(self):
        good = {name: "1" for name in self.hl.THREAD_QUERIES}
        good.update({name: str(self.hl.CBWR_AUTO) for name in self.hl.CBWR_QUERIES})
        for label in ("COMPATIBLE", None):
            self.assertEqual(self.hl.profile_problems("before", good, label), [], label)
        for label in ("AVX2", "AUTO", "DEFAULT", "BRANCH", "", "compatible"):
            self.assertEqual(self.hl.profile_problems("before", good, label), ["unsupported job MKL_CBWR profile"], label)
        # The verdict is the effective mode, whatever the label: COMPATIBLE (3) effective fails.
        bad = dict(good)
        for name in self.hl.CBWR_QUERIES:
            bad[name] = "3"
        self.assertEqual(len(self.hl.profile_problems("after", bad, "COMPATIBLE")), 2)
        self.assertEqual(len(self.hl.profile_problems("after", bad, None)), 2)

    def test_each_pin_is_enforced_on_its_own(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary).resolve()
            (root / "bin" / "glnxa64").mkdir(parents=True)
            provider = root / "bin" / "glnxa64" / "mkl.so"
            provider.write_bytes(b"synthetic provider")
            other = root / "bin" / "glnxa64" / "libother.so"
            other.write_bytes(b"x")
            cases = probe_cases.build(
                provider, other, root, root, lambda path: (lambda st: (st.st_dev, st.st_ino, st.st_size))(pathlib.Path(path).stat()),
                lambda path: (hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest(), pathlib.Path(path).stat().st_size))
            data = probe_cases.text(cases["good"][1]).encode()
            pin = {"provider": "bin/glnxa64/mkl.so", "sha256": hashlib.sha256(b"synthetic provider").hexdigest(),
                   "size": 18, "version": "Version 2025.3-Product Build 20251007"}
            evidence = self.hl.parse_phase(data, root, pin)
            self.assertEqual(evidence["provider"], str(provider))
            for field, wrong in (("provider", "bin/glnxa64/libmkl.so"), ("sha256", "0" * 64), ("size", 19),
                                 ("version", "Version 2025.3-Product Build 20251008")):
                with self.subTest(field=field):
                    with self.assertRaises(ValueError):
                        self.hl.parse_phase(data, root, dict(pin, **{field: wrong}))
            # The default pin is the genuine build, which a mock provider can never meet.
            with self.assertRaises(ValueError):
                self.hl.parse_phase(data, root)


if __name__ == "__main__":
    unittest.main()
