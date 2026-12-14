"""V1440 self-tests (fabricated and tiny synthetic inputs only; no MATLAB, no reference values).

Run as  python3 -I -B test_v1440.py  from anywhere: the suite's modules are loaded by path, nothing is written to
the suite directory. The pinned digest of the tiny cohort is the cross-version check: Python 3.10 (ubuntu-22.04)
and 3.12 (ubuntu-24.04) must write the same bytes as the machine that pinned it.
"""
import hashlib
import importlib.util
import json
import os
import pathlib
import re
import struct
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent


def load(name):
    spec = importlib.util.spec_from_file_location(f"v1440_{name}", HERE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


si = load("scale_inputs")
pg = load("pair_gate")
summary = load("v1440_summary")

TINY = {"name": "tiny", "kit": "v1440-selftest", "regions": 7, "subjects": 5, "seed": 1440999, "zero_parcels": 2}
TINY_EDGES_SHA256 = "c9be6ef8472778f21c7d523452da41b6d0ac81ac74c175a811abbb1e03d04508"
TINY_BEHAV_SHA256 = "89f368f9ce149b968ec0c580c1aa4e363df814b1f49de6633bc779ef927c1931"


def scratch():
    base = os.environ.get("RUNNER_TEMP") or os.environ.get("TMPDIR")
    if not base:
        raise unittest.SkipTest("set RUNNER_TEMP or TMPDIR to a folder on disk")
    return tempfile.TemporaryDirectory(dir=base)


class Generator(unittest.TestCase):
    def test_tiny_cohort_bytes_and_shape(self):
        with scratch() as d:
            out = pathlib.Path(d)
            m = si.write_cohort(si.Cohort(TINY), out)
            edges = (out / "tiny.edges.f64").read_bytes()
            behav = (out / "tiny.behav.f64").read_bytes()
            self.assertEqual(len(edges), 8 * 5 * 21)
            self.assertEqual(len(behav), 8 * 5 * len(si.BEHAVIOUR))
            self.assertEqual(hashlib.sha256(edges).hexdigest(), m["files"]["edges"]["sha256"])
            self.assertEqual(m["files"]["edges"]["sha256"], TINY_EDGES_SHA256)
            self.assertEqual(m["files"]["behav"]["sha256"], TINY_BEHAV_SHA256)
            # two zero parcels of seven: 2 * 7 - 3 constant edges, exactly +0.0 for every subject
            self.assertEqual(m["constant_edges"], 11)
            values = struct.unpack("<%dd" % (5 * 21), edges)
            zero = {e for e, (i, j) in enumerate((i, j) for i in range(7) for j in range(i + 1, 7))
                    if i in m["zero_parcels"] or j in m["zero_parcels"]}
            for s in range(5):
                for e in range(21):
                    v = values[s * 21 + e]
                    if e in zero:
                        self.assertEqual(struct.pack("<d", v), b"\0" * 8)
                    else:
                        self.assertTrue(v == v and abs(v) < 10)
            cols = struct.unpack("<%dd" % (5 * len(si.BEHAVIOUR)), behav)
            y_sig = cols[5:10]
            self.assertTrue(all(v == int(v) and 0 <= v <= 40 for v in y_sig))

    def test_same_seed_same_bytes_new_seed_new_bytes(self):
        with scratch() as d:
            a, b, c = (pathlib.Path(d) / x for x in "abc")
            for p in (a, b, c):
                p.mkdir()
            si.write_cohort(si.Cohort(TINY), a)
            si.write_cohort(si.Cohort(TINY), b)
            si.write_cohort(si.Cohort(dict(TINY, seed=1440998)), c)
            self.assertEqual((a / "tiny.edges.f64").read_bytes(), (b / "tiny.edges.f64").read_bytes())
            self.assertNotEqual((a / "tiny.edges.f64").read_bytes(), (c / "tiny.edges.f64").read_bytes())

    def test_refuses_bad_cohorts(self):
        for bad in (dict(TINY, subjects=2001), dict(TINY, regions=300), dict(TINY, zero_parcels=3), dict(TINY, extra=1)):
            with self.assertRaises(si.InputError):
                si.Cohort(bad)

    def test_cases_file(self):
        cases = json.loads((HERE / "cases.json").read_text())
        self.assertEqual(cases["schema"], "cpm-scale-v1440-cases-v1")
        self.assertIn("TIMING ONLY", cases["label"])
        names = {c["name"] for c in cases["cohorts"]}
        ids = [c["id"] for c in cases["cases"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(all(c["cohort"] in names for c in cases["cases"]))
        self.assertEqual(sorted({c["group"] for c in cases["cases"]}), list(range(1, 9)))
        for cohort in cases["cohorts"]:
            si.Cohort(cohort)
            self.assertTrue(1440101 <= cohort["seed"] <= 1440199)
        pinned = (HERE / "inputs.sha256").read_text().splitlines()
        self.assertEqual(sorted(line.split()[1] for line in pinned),
                         sorted(f"{n}.{k}.f64" for n in names for k in ("edges", "behav")))


class Gate(unittest.TestCase):
    def setUp(self):
        self.config = {"case_ids": ["g9-01-a", "g9-02-b"], "cases": 2}

    def folder(self, d, digests, timing):
        folder = pathlib.Path(d)
        (folder / "digests_1.tsv").write_text(pg.V1440_DIGEST_HEADER + "\n" + "".join(r + "\n" for r in digests))
        (folder / "timing_1.tsv").write_text(pg.V1440_TIMING_HEADER + "\n" + "".join(r + "\n" for r in timing))
        return folder

    def test_good_digests(self):
        h = "0" * 64
        with scratch() as d:
            folder = self.folder(d, [f"g9-01-a\ty\t3\t1\tdouble\t{h}", "g9-01-a\tpos_mat\t1\t1\tcell\t-",
                                     f"g9-01-a\tpos_mat{{1}}\t3\t3\tdouble\t{h}", "g9-02-b\tskipped\t0\t0\t-\t-"],
                                 ["g9-01-a\tload\t1\t1\t1\t1\tx", "g9-01-a\tcall\t1\t1\t1\t1\tx",
                                  "g9-02-b\tskipped\t0\t0\t0\t0\tx"])
            pg.check_v1440(folder, self.config, "clean")

    def test_bad_digests(self):
        h = "0" * 64
        for digests in ([f"g9-02-b\ty\t3\t1\tdouble\t{h}", f"g9-01-a\ty\t3\t1\tdouble\t{h}"],
                        [f"g9-01-a\ty\t3\t1\tdouble\t{h}"],
                        [f"g9-01-a\ty\t3\t1\tdouble\tnothex", f"g9-02-b\ty\t3\t1\tdouble\t{h}"],
                        [f"g9-01-a\ty\tx\t1\tdouble\t{h}", f"g9-02-b\ty\t3\t1\tdouble\t{h}"]):
            with scratch() as d:
                folder = self.folder(d, digests, ["g9-01-a\tcall\t1\t1\t1\t1\tx", "g9-02-b\tcall\t1\t1\t1\t1\tx"])
                with self.assertRaises(pg.GateError):
                    pg.check_v1440(folder, self.config, "clean")

    def test_one_repetition_names(self):
        config = dict(pg.SUITES["v1440"])
        self.assertEqual(pg.result_names(config), ["digests_1.tsv"])
        self.assertEqual(pg.record_names(config), ["timing_1.tsv"])
        self.assertEqual(pg.result_names(pg.SUITES["v1433"]), ["original_1.json", "original_2.json"])

    def test_suite_case_ids(self):
        ids = pg.v1440_case_ids(HERE, 4)
        self.assertEqual(len(ids), 4)
        self.assertTrue(all(i.startswith("g4-") for i in ids))


class Workflow(unittest.TestCase):
    def test_products_cover_preflight(self):
        wf = pathlib.Path(__file__).resolve().parents[2] / ".github/workflows/matlab-r2026b-v1440-scale-timing-smoke.yml"
        products = re.findall(r"^ +products: (.+)$", wf.read_text(), re.M)
        self.assertEqual(len(products), 1)
        self.assertEqual(set(products[0].split()), {"Statistics_and_Machine_Learning_Toolbox", "Bioinformatics_Toolbox"})
        for f in ("run_v1440.m", "run_v1440_clean.m"):
            self.assertIn("'crossvalind'", (pathlib.Path(__file__).parent / f).read_text())


class Summary(unittest.TestCase):
    def test_job_names(self):
        self.assertEqual(summary.parse_job("original-only (3, ubuntu-24.04, 2)"), (3, "ubuntu-24.04", 2))
        self.assertIsNone(summary.parse_job("verdict"))

    def test_kendall_extrapolation(self):
        self.assertEqual(summary.extrapolate("train_rows=1080 edges_done=10000 of 71631 capped=1", 100.0), 716.31)
        self.assertIsNone(summary.extrapolate("type=Pearson", 100.0))


if __name__ == "__main__":
    unittest.main(verbosity=2)
