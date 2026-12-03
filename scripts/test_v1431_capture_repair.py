"""Static source-preservation and synthetic smoke gate regression checks."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
SUITE = ROOT / "Cingulum_Yale_MATLAB_Online/cross_cv_v1431_effective"
WORKFLOWS = ROOT / ".github/workflows"
ORIGINAL = "5f9ce41685759549eb0bd737a826de8c715cb1499648825cfb08977b35aaa78d"


def digest(data):
    return hashlib.sha256(data).hexdigest()


class CaptureRepair(unittest.TestCase):
    def test_only_binding_and_rename_changed(self):
        source = (SUITE / "cross_cv_capture.m").read_bytes()
        binding = b"    b2=[]; explicit_fit=struct(); % Bind evalc outputs in the function workspace before use.\n"
        self.assertEqual(source.count(binding), 1)
        self.assertEqual(source.count(b"[b2,explicit_fit]=lasso"), 1)
        self.assertEqual(source.count(b"summary(b2,explicit_fit)"), 1)
        restored = source.replace(binding, b"").replace(
            b"[b2,explicit_fit]=lasso", b"[b2,info]=lasso"
        ).replace(b"summary(b2,explicit_fit)", b"summary(b2,info)")
        self.assertEqual(digest(restored), ORIGINAL)

    def test_both_workflows_pin_all_suite_files(self):
        pins = []
        for suffix in ("effective-mkl", "smoke"):
            source = (WORKFLOWS / f"matlab-r2026b-cross-cv-v1431-{suffix}.yml").read_text()
            block = source.split("<<'PINS'\n", 1)[1].split("          PINS\n", 1)[0]
            entries = re.findall(r"^\s+([a-f0-9]{64})  (\S+)$", block, re.M)
            self.assertEqual(len(entries), 20)
            self.assertEqual({name for _, name in entries}, {p.name for p in SUITE.iterdir()})
            for expected, name in entries:
                self.assertEqual(digest((SUITE / name).read_bytes()), expected, name)
            pins.append(entries)
        self.assertEqual(pins[0], pins[1])

    def test_inputs_preserved_and_disjoint(self):
        ids = []
        for domain, count, args in (("holdout", 16, []), ("smoke", 2, ["--smoke"])):
            data = subprocess.check_output([sys.executable, "-I", str(SUITE / "make_inputs.py"), *args])
            receipt = SUITE / ("input.sha256" if domain == "holdout" else "smoke.sha256")
            self.assertEqual(digest(data), receipt.read_text().split()[0])
            cases = json.loads(data)
            self.assertEqual(len(cases), count)
            keys = {case["id"] for case in cases}
            self.assertEqual(len(keys), count)
            self.assertTrue(all(key.startswith(domain + "-") for key in keys))
            ids.append(keys)
        self.assertFalse(ids[0] & ids[1])

    def test_smoke_verdict_requires_both_os_and_pair_evidence(self):
        jobs = []
        for os in ("ubuntu-22.04", "ubuntu-24.04"):
            for replica in range(1, 9):
                jobs.append(dict(name=f"original-only ({os}, {replica})",
                                 status="completed", conclusion="failure", steps=[]))
        for index in (0, 8):
            jobs[index]["conclusion"] = "success"
            jobs[index]["steps"] = [
                dict(name="Compare the clean and probed runs and write the manifest", conclusion="success"),
                dict(name="Bind uploaded artifact identity to the successful matrix job", conclusion="success"),
            ]

        def verdict():
            return subprocess.run([sys.executable, "-I", str(SUITE / "smoke_verdict.py")],
                                  input=json.dumps({"jobs": jobs}), text=True, capture_output=True)

        self.assertEqual(verdict().returncode, 0)
        jobs[8]["conclusion"] = "failure"
        self.assertNotEqual(verdict().returncode, 0)
        jobs[8]["conclusion"] = "success"
        jobs[8]["steps"].pop()
        self.assertNotEqual(verdict().returncode, 0)


if __name__ == "__main__":
    unittest.main()
