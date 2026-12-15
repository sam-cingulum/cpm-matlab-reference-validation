"""V1451 dim1 n0-pin probe kit tests (stdlib only; nothing is dispatched).

  python3 -I -B test_v1451_kit.py      and      python3 -I -B -O test_v1451_kit.py

Design a-66f997101c42, lead rulings m1a2782270621ac0 and m1a27829752eb5de:
  D2  the generator seeks each case's offset until at least one output that is not all -0 separates four lanes
      (VSUM) from 4,096-term blocks, in the case's own arithmetic (binary32 for gsums, mean1 divided once);
      checked here for every probe and smoke case with an independent formulation of both kernels, and the
      kernels themselves against it on lengths across every edge. The case table is the design's (every N from
      16 to 25 in every family), the input bytes are pinned, and the tests run on 3.9 and 3.14.
  D4  the kit is V1449's, copied with a declared rename map (renamed) and nothing else, which
      test_harness_equals_v1449_after_rename enforces file by file. The listed exceptions are the generator (a
      new file whose constructions are byte copies of make_dim1probe.py's under a new key), the README, this
      test, the input pins, the runners' header, built-in list and counts, the capture's two new ops (mean1 and
      gsums, pinned line by line in test_capture_adds_only_the_declared_lines), and pair_gate.py, which only ADDS
      V1451's suite entry, mode and check_provenance branch to V1449's gate (test_pair_gate_only_adds_to_v1449).
      Every suite's provenance branch is listed and tested (test_every_suite_branch); `pair_gate.py finish` runs
      end to end on a fabricated V1451 tree in both modes, and with the V1451 branch dropped it gives V1447
      smoke 1's exact refusal (test_finish_refuses_without_the_v1451_branch).
Also: every mask is exact in MATLAB's double arithmetic, the smoke reaches every branch the probe uses and carries
its largest array, VmHWM reaches the job log only, and the runners' and the gate's counts match the generator.
"""
import array
import ast
import difflib
import filecmp
import hashlib
import importlib.util
import json
import math
import os
import pathlib
import re
import struct
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
ONLINE = HERE.parent
REPO = ONLINE.parent
V1449 = ONLINE / "v1449_dim1_probe"
V1444 = ONLINE / "v1444_sum89k"
WORKFLOWS = REPO / ".github" / "workflows"

GATE_FILES = ("capture_entry.m", "check_effective_mkl.m", "clean_entry.m", "effective_warmup.m", "hash_loaded.py",
              "mkl_probe.c", "run_receipt.m", "verify_effective.py", "wrapper_static.sh", "wrapper_target.c",
              "wrapper_target.py")
SUITE_FILES = GATE_FILES + ("README.md", "capture_v1451.m", "inputs.sha256", "make_dim1pin.py", "pair_gate.py",
                            "run_v1451.m", "run_v1451_clean.m", "smoke.sha256", "test_v1451_kit.py")
INPUT_FILES = ("p_ka.bin", "p_kc.bin", "cases.json")
N_PIN = tuple(range(16, 26))

# D4: the rename map (design section 7), applied in this order to every copied V1449 file; then the bare suite
# number, token-anchored so the hash e1449814... and longer numbers are never touched.
RENAME = (("v1449_dim1_probe", "v1451_dim1_n0_pin"), ("v1449-dim1-probe", "v1451-dim1-n0-pin"),
          ("make_dim1probe", "make_dim1pin"), ("V1449_DIM1_PROBE_", "V1451_DIM1_N0_PIN_"),
          ("CPMDIM1PROBE01", "CPMDIM1PIN01"))
WORD = (("V1449", "V1451"), ("v1449", "v1451"))

# The declared changes after the rename, as (renamed V1449 text, V1451 text).
RUNNER_CHANGES = (
    ("only original MATLAB built-ins (sum, nanmean) are executed here.",
     "only original MATLAB built-ins (sum, mean, nanmean) are executed here."),
    ("for fn={'sum','nanmean','reshape',", "for fn={'sum','mean','nanmean','single','double','reshape',"),
    ("expected=725; if strcmp(mode,'smoke'); expected=23; end", "expected=200; if strcmp(mode,'smoke'); expected=11; end"),
)
CAPTURE_HEADER = ("genuine MATLAB built-ins only (sum, nanmean). Each case",
                  "genuine MATLAB built-ins only (sum, mean, nanmean). Each case")
# The capture's declared exception (design section 7): exactly these lines are added, nothing else changes.
CAPTURE_ADDED = (
    "%   mean1     mean(X,1)                X filled k x n (V1451; lasso's centring, computeLambdaMax.m:46)",
    "%   gsums     double(sum(S(idx,:)))    S = single(P), P and idx as gsum (V1451; OHBM single connectome)",
    "    case 'mean1'",
    "        A=fill(v,q.offset,q.k,q.n);",
    "    case 'gsums'",
    "        A=fill(v,q.offset,q.parent_rows,q.n);",
    "        mk=rowmask(q.parent_rows,q.mask_true);",
    "        assert(nnz(mk)==q.k);",
    "        A=single(A);",
    "    case 'mean1'; y=mean(A,1);",
    "    case 'gsums'; y=double(sum(A(find(mk),:))); %#ok<FNDSB> sum of a single is single; widened losslessly",
)
CAPTURE_ANCHORS = (
    ("%   ccpm      sum(sum(c .* m))         c filled parent_rows x 1, m the logical mask   (cCPM.m:131,145)\n", 0, 2),
    ("    case 'xsum'\n        idx=find(", 2, 9),
    ("    otherwise; error('v1451:op','unknown op %s',q.op);\n", 9, 11),
)
COPIES = {"capture_v1449.m": ("capture_v1451.m", None),
          "run_v1449.m": ("run_v1451.m", RUNNER_CHANGES),
          "run_v1449_clean.m": ("run_v1451_clean.m", RUNNER_CHANGES)}
COPIES.update({name: (name, ()) for name in GATE_FILES})
NOT_COPIES = {"README.md", "make_dim1pin.py", "test_v1451_kit.py", "inputs.sha256", "smoke.sha256", "pair_gate.py"}
WF_PAIRS = (
    ("matlab-r2026b-v1449-dim1-probe.yml", "matlab-r2026b-v1451-dim1-n0-pin.yml", "probe", (
        ('name: "MATLAB R2026b V1451 dim1 probe, dim-1 sums of k x n matrices, gather and nanmean, record only, one thread, effective MKL gate B"',
         'name: "MATLAB R2026b V1451 dim1 n0-pin probe, dim-1 sums and means of k x n matrices with n 16 to 25, record only, one thread, effective MKL gate B"'),
        ("# Design V1451 (a-aeac609ef078 section 3, lead rulings m1a277aeb2dfe64a): 40 draws per OS, one shard.",
         "# Design V1451 (a-66f997101c42 section 7, lead rulings m1a2782270621ac0 D5): 40 draws per OS, one shard."),
    )),
    ("matlab-r2026b-v1449-dim1-probe-smoke.yml", "matlab-r2026b-v1451-dim1-n0-pin-smoke.yml", "smoke", (
        ('name: "MATLAB R2026b V1451 dim1 probe synthetic smoke (smoke seeds, not the probe), one thread, effective MKL gate B"',
         'name: "MATLAB R2026b V1451 dim1 n0-pin probe synthetic smoke (smoke seeds, not the probe), one thread, effective MKL gate B"'),
    )),
)
PIN = re.compile(r"^ {10}([0-9a-f]{64})  (\S+)$")
COUNT = re.compile(r'^ {10}test "\$\(find "\$d(/input)?" -mindepth 1 \| wc -l\)" -eq (\d+)$')
SUITE_BRANCHES = (("CPM_V1451_MODE", "V1451_DIM1_N0_PIN_"), ("CPM_V1449_MODE", "V1449_DIM1_PROBE_"),
                  ("CPM_V1447_MODE", "V1447_DIM2_PROBE_"), ("CPM_V1444_MODE", "V1444_SUM89K_"),
                  ("CPM_V1443_MODE", "V1443_KIT_C_"), ("CPM_V1433_MODE", "V1433_DIRECT_CPM_CV_"))
V1451_BRANCH = ('    if environment.get("CPM_V1451_MODE"):\n'
                '        expected["classification"] = "V1451_DIM1_N0_PIN_" + environment["CPM_V1451_MODE"].upper()\n'
                '    elif environment.get("CPM_V1449_MODE"):\n')
WITHOUT_V1451_BRANCH = '    if environment.get("CPM_V1449_MODE"):\n'


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def renamed(text):
    for a, b in RENAME:
        text = text.replace(a, b)
    for a, b in WORD:
        text = re.sub(r"(?<![0-9A-Za-z])%s(?![0-9])" % a, b, text)
    return text


gen = load(HERE / "make_dim1pin.py", "make_dim1pin")
old = load(V1449 / "make_dim1probe.py", "make_dim1probe")


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_of(path, name):
    text = path.read_text(encoding="utf-8")
    for node in ast.parse(text).body:
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return ast.get_source_segment(text, node)
        if isinstance(node, ast.Assign) and [t.id for t in node.targets if isinstance(t, ast.Name)] == [name]:
            return ast.get_source_segment(text, node)
    raise KeyError(name)


def capture_with_declared_changes(text):
    """Renamed V1449 capture text, with the declared header change and CAPTURE_ADDED at their anchors."""
    a, b = CAPTURE_HEADER
    assert text.count(a) == 1, a
    text = text.replace(a, b)
    for anchor, i, j in CAPTURE_ANCHORS:
        assert text.count(anchor) == 1, anchor
        added = "".join(ln + "\n" for ln in CAPTURE_ADDED[i:j])
        text = text.replace(anchor, anchor + added) if i == 0 else text.replace(anchor, added + anchor)
    return text


class GeneratorTest(unittest.TestCase):
    def test_constructions_are_byte_copies_of_v1449(self):
        for name in ("NETWORKS", "SQRT3", "NOISE_K", "NOISE_MID", "CHUNK", "MAGIC", "MASTER", "DISTS", "CENTRE",
                     "OFFSET_STEP", "ka_chunk", "master", "write_master", "parent_rows", "mask"):
            self.assertEqual(source_of(HERE / "make_dim1pin.py", name), source_of(V1449 / "make_dim1probe.py", name), name)
        for name in ("uniforms", "noise_words"):
            self.assertEqual(source_of(HERE / "make_dim1pin.py", name),
                             source_of(V1449 / "make_dim1probe.py", name).replace('"CPMDIM1PROBE01|', '"CPMDIM1PIN01|'))

    def test_no_older_key(self):
        text = (HERE / "make_dim1pin.py").read_text(encoding="utf-8")
        for key in ("CPMDIM1PROBE01", "CPMDIM2PROBE", "CPMV1450", "CPMV1444", "CPMSUM01", "cpm-scale/"):
            self.assertNotIn(key, text)
        self.assertEqual(gen.MAGIC, b"CPMDIM11")
        self.assertIn('"CPMDIM1PIN01|%s|%s|%d"', text)
        self.assertIn('"CPMDIM1PIN01|noise|%s|%d"', text)

    def test_no_float_reductions(self):
        tree = ast.parse((HERE / "make_dim1pin.py").read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Name):
                self.assertNotIn(node.id, ("sum", "fsum"))
            if isinstance(node, ast.Attribute):
                self.assertNotIn(node.attr, ("fsum", "sum", "prod"))

    def test_same_values_as_v1449_from_the_same_stream(self):
        """Fed V1449's streams, the constructions give V1449's values; with their own key, other values."""
        saved = gen.uniforms, gen.noise_words
        try:
            gen.uniforms, gen.noise_words = old.uniforms, old.noise_words
            self.assertEqual(gen.ka_chunk("probe", 3, 50), old.ka_chunk("probe", 3, 50))
        finally:
            gen.uniforms, gen.noise_words = saved
        self.assertNotEqual(gen.ka_chunk("probe", 0, 50), old.ka_chunk("probe", 0, 50))
        self.assertNotEqual(gen.ka_chunk("smoke", 0, 50), gen.ka_chunk("probe", 0, 50))

    def test_kc_is_ka_less_the_centre(self):
        ka, kc = gen.ka_chunk("smoke", 3, 500), gen.master("kc", "smoke")[3 * gen.CHUNK:3 * gen.CHUNK + 500]
        self.assertEqual(kc, [v - 0.125 for v in ka])
        self.assertEqual(gen.CENTRE, 0.125)

    def test_inputs_match_their_pins(self):
        with tempfile.TemporaryDirectory() as d:
            for mode, pins in (("probe", "inputs.sha256"), ("smoke", "smoke.sha256")):
                out = pathlib.Path(d) / mode
                gen.main(["make_dim1pin.py", mode, str(out)])
                lines = (HERE / pins).read_text().split("\n")
                self.assertEqual(lines[-1], "")
                want = [ln.split("  ") for ln in lines[:-1]]
                self.assertEqual([n for _, n in want], list(INPUT_FILES))
                self.assertEqual(sorted(p.name for p in out.iterdir()), sorted(INPUT_FILES))
                for digest, name in want:
                    self.assertEqual(sha256(out / name), digest, "%s %s" % (mode, name))


def single(x):
    """IEEE single rounding by another route than the generator's struct: array('f')."""
    return array.array("f", [x])[0]


def independent(terms, rnd):
    """VSUM-type and 4,096-term blocks/first, written another way: lane j is the running sum of terms j, j+4,
    j+8, ... (serial below 44 terms), the lanes folded left to right; blocks are 4,096-term slices from term 0,
    each by that lane rule, their partials folded left to right. rnd rounds after every add (identity or
    single)."""
    def lanes(xs):
        if len(xs) < 44:
            acc = xs[0]
            for v in xs[1:]:
                acc = rnd(acc + v)
            return acc
        partial = []
        for j in range(4):
            acc = xs[j]
            for v in xs[j + 4::4]:
                acc = rnd(acc + v)
            partial.append(acc)
        return rnd(rnd(rnd(partial[0] + partial[1]) + partial[2]) + partial[3])
    blocks = [lanes(terms[a:a + 4096]) for a in range(0, len(terms), 4096)]
    total = blocks[0]
    for p in blocks[1:]:
        total = rnd(total + p)
    return lanes(terms), total


class SeekTest(unittest.TestCase):
    """D2: every case separates VSUM from blocks/first on at least one output that is not all -0, at the first
    seek that does, in the case's own arithmetic."""

    def separating(self, case, values, offset):
        m, n, k = len(values), case["n"], case["k"]
        rows = gen.mask(case["parent_rows"], case["mask_true"]) if case["parent_rows"] else None
        for r in range(n):
            if case["zero_mod"] and r % case["zero_mod"] == case["zero_rem"]:
                continue
            if rows is None:
                terms = [values[(offset + t + k * r) % m] for t in range(k)]
            else:
                terms = [values[(offset + p + case["parent_rows"] * r) % m] for p in rows]
            if case["op"] == "gsums":
                a, b = independent([single(v) for v in terms], single)
            else:
                a, b = independent(terms, lambda x: x)
            if case["op"] == "mean1":
                a, b = a / float(k), b / float(k)
            if struct.pack("<d", a) != struct.pack("<d", b):
                return True
        return False

    def test_the_two_formulations_agree(self):
        import random
        rng = random.Random(1451)
        for length in (1, 2, 43, 44, 45, 4095, 4096, 4097, 4100, 4139, 8192, 8193, 12289):
            terms = [rng.uniform(-1, 1) * 2.0 ** rng.randint(-30, 30) for _ in range(length)]
            self.assertEqual((gen.lanes4(terms), gen.blocked(terms)), independent(terms, lambda x: x), length)
            s = [single(v) for v in terms]
            got = (gen.lanes4_f32(s), gen.blocked_f32(s))
            self.assertEqual(got, independent(s, single), length)
            self.assertEqual(got, tuple(single(x) for x in got), length)

    def test_every_case_separates_at_its_first_seek(self):
        for mode in ("probe", "smoke"):
            m = gen.MASTER[mode]
            values = {d: gen.master_values(d, mode) for d in gen.DISTS}
            seeks = {}
            for c in gen.cases(mode):
                base = (c["id"] - 1) * gen.OFFSET_STEP
                self.assertEqual(c["offset"], (base + c["seek"] * gen.SEEK_STEP) % m, c["id"])
                self.assertTrue(self.separating(c, values[c["dist"]], c["offset"]), (mode, c["id"]))
                for j in range(c["seek"]):
                    self.assertFalse(self.separating(c, values[c["dist"]], (base + j * gen.SEEK_STEP) % m),
                                     (mode, c["id"], j))
                seeks[c["seek"]] = seeks.get(c["seek"], 0) + 1
            self.assertEqual(seeks, {"probe": {0: 200}, "smoke": {0: 11}}[mode])

    def test_a_case_that_never_separates_is_refused(self):
        saved = gen.separating_columns, dict(gen._CASES)
        try:
            gen._CASES.clear()
            gen.separating_columns = lambda case, values, first_only=True: []
            with self.assertRaisesRegex(ValueError, "case 1 separates at no seek below %d" % gen.SEEK_LIMIT):
                gen.cases("smoke")
        finally:
            gen.separating_columns = saved[0]
            gen._CASES.clear()
            gen._CASES.update(saved[1])

    def test_mean1_separates_on_the_mean_not_the_sum(self):
        """mean1's word is sum/k. Two sums one ulp apart whose quotients by k = 4,097 round alike (a pair found by
        search) must not separate a mean1 column; the same pair separates a sum1 column. No real case has such a
        column, so without this the seek could drop the division unnoticed."""
        from unittest import mock
        k = 4097
        a, b = float.fromhex("0x1.80000000007e8p+0"), float.fromhex("0x1.80000000007e9p+0")
        self.assertNotEqual(struct.pack("<d", a), struct.pack("<d", b))
        self.assertEqual(struct.pack("<d", a / k), struct.pack("<d", b / k))
        case = {"op": "mean1", "k": k, "n": 1, "parent_rows": 0, "mask_true": 0, "zero_mod": 0, "zero_rem": 0,
                "offset": 0}
        with mock.patch.object(gen, "lanes4", lambda x: a), mock.patch.object(gen, "blocked", lambda x: b):
            self.assertEqual(gen.separating_columns(case, [0.0] * k), [])
            self.assertEqual(gen.separating_columns(dict(case, op="sum1"), [0.0] * k), [0])


class CasesTest(unittest.TestCase):
    # (part, family, op, dist): (cases, words)
    PROBE = {("A", "a1", "sum1", "ka"): (20, 410), ("A", "a1", "sum1", "kc"): (20, 410),
             ("B", "b1", "sum1", "ka"): (20, 410), ("C", "c1", "sum1", "ka"): (30, 615),
             ("C", "c1", "sum1", "kc"): (10, 205), ("D", "d1z", "sum1", "ka"): (20, 410),
             ("E", "eg", "gsum", "ka"): (20, 410), ("E", "eg", "gsuml", "ka"): (20, 410),
             ("F", "fm", "mean1", "ka"): (20, 410), ("G", "gs", "gsums", "ka"): (20, 410)}

    def tally(self, cases):
        out = {}
        for c in cases:
            k = (c["part"], c["family"], c["op"], c["dist"])
            n, w = out.get(k, (0, 0))
            out[k] = (n + 1, w + c["words"])
        return out

    def test_probe_table_is_the_design(self):
        cases = gen.cases("probe")
        self.assertEqual(len(cases), 200)
        self.assertEqual(self.tally(cases), self.PROBE)
        words = 0
        for c in cases:
            words += c["words"]
        self.assertEqual(words, 4100)

    def test_every_group_has_every_n(self):
        """Design section 3 and ruling 2: every (op, dist, L, -0) group holds every N from 16 to 25 once, so each N
        has 20 cases."""
        groups = {}
        for c in gen.cases("probe"):
            groups.setdefault((c["part"], c["op"], c["dist"], c["k"], c["zero_mod"]), []).append(c["n"])
        self.assertEqual(len(groups), 20)
        for key, ns in groups.items():
            self.assertEqual(ns, list(N_PIN), key)
        self.assertEqual({(p, op, d, k) for p, op, d, k, _ in groups}, {
            ("A", "sum1", d, k) for d in ("ka", "kc") for k in (4097, 4100)} | {
            ("B", "sum1", "ka", k) for k in (8193, 16385)} | {
            ("C", "sum1", "ka", k) for k in (35778, 71631, 88999)} | {("C", "sum1", "kc", 88999)} | {
            ("D", "sum1", "ka", k) for k in (4097, 88999)} | {
            ("E", op, "ka", k) for op in ("gsum", "gsuml") for k in (4097, 35778)} | {
            ("F", "mean1", "ka", k) for k in (4097, 35778)} | {("G", "gsums", "ka", k) for k in (4097, 35778)})

    def test_every_case(self):
        for mode in ("probe", "smoke"):
            cases = gen.cases(mode)
            self.assertEqual([c["id"] for c in cases], list(range(1, len(cases) + 1)))
            for c in cases:
                self.assertEqual(c["class"], "record_only")
                self.assertEqual(c["scope"], "bridge" if c["k"] == 88999 else "in_scope")
                self.assertTrue(0 <= c["offset"] < gen.MASTER[mode])
                self.assertIn(c["dist"], gen.DISTS)
                self.assertIn(c["op"], ("sum1", "gsum", "gsuml", "mean1", "gsums"))
                self.assertTrue(4097 <= c["k"] < 89000 and c["n"] in N_PIN)
                self.assertEqual(c["words"], c["n"])
                if c["op"] in ("sum1", "mean1"):
                    self.assertEqual((c["parent_rows"], c["mask_true"]), (0, 0))
                else:
                    self.assertEqual((c["parent_rows"], c["mask_true"]), (gen.parent_rows(c["k"]), c["k"]))
                if c["zero_mod"]:
                    self.assertEqual((c["op"], c["zero_mod"], c["zero_rem"]), ("sum1", 4, 1))

    def test_masks_are_exact_in_double(self):
        """MATLAB computes floor((p+1)*t/R) - floor(p*t/R) in doubles. Every product is an integer below 2^53 and
        the quotient of two exact doubles is correctly rounded, as Python's int / int is, so the floor of the
        float quotient must equal integer division at every p of every case, and exactly t rows are selected."""
        seen = set()
        for mode in ("probe", "smoke"):
            for c in gen.cases(mode):
                if not c["parent_rows"] or (c["parent_rows"], c["mask_true"]) in seen:
                    continue
                rows, t = c["parent_rows"], c["mask_true"]
                seen.add((rows, t))
                self.assertLess(rows * t, 2 ** 53)
                for p in range(rows + 1):
                    self.assertEqual(math.floor((p * t) / rows), (p * t) // rows, (rows, t, p))
                self.assertEqual(len(gen.mask(rows, t)), t)
        self.assertEqual(seen, {(gen.parent_rows(k), k) for k in (4097, 35778)})

    def test_smoke_reaches_every_branch_the_probe_uses(self):
        def branches(cases):
            """capture_v1451.m's branches: the op (its build and call), the -0 assignment, and each master."""
            return {c["op"] for c in cases} | {bool(c["zero_mod"]) for c in cases} | {c["dist"] for c in cases}
        self.assertLessEqual(branches(gen.cases("probe")), branches(gen.cases("smoke")))
        self.assertEqual(len(branches(gen.cases("probe"))), 5 + 2 + 2)

    def test_smoke_is_the_design(self):
        """Design section 3: N 16, 17 and 19 to 25, ka and kc, -0, both gathers, mean1, the single gather and the
        largest array (88,999 x 25); case 11 (gsuml) is appended so the smoke reaches both gathers."""
        smoke = gen.cases("smoke")
        key = [(c["op"], c["dist"], c["k"], c["n"], bool(c["zero_mod"])) for c in smoke]
        self.assertEqual(key, [("sum1", "ka", 4097, 16, False), ("sum1", "ka", 4097, 17, False),
                               ("sum1", "ka", 4100, 24, False), ("sum1", "ka", 16385, 20, False),
                               ("sum1", "ka", 88999, 25, False), ("sum1", "kc", 4097, 22, False),
                               ("sum1", "ka", 88999, 23, True), ("gsum", "ka", 35778, 21, False),
                               ("mean1", "ka", 4097, 19, False), ("gsums", "ka", 35778, 20, False),
                               ("gsuml", "ka", 4097, 21, False)])
        self.assertEqual({c["n"] for c in smoke}, set(N_PIN) - {18})

        def size(c):
            return c["parent_rows"] * c["n"] if c["parent_rows"] else c["k"] * c["n"]
        biggest = max(gen.cases("probe"), key=size)
        self.assertEqual((biggest["op"], biggest["k"], biggest["n"]), ("sum1", 88999, 25))
        self.assertIn(("sum1", "ka", 88999, 25, False), key)


class CountsTest(unittest.TestCase):
    def test_runner_counts_match_the_generator(self):
        for name in ("run_v1451.m", "run_v1451_clean.m"):
            text = (HERE / name).read_text()
            m = re.findall(r"expected=(\d+); if strcmp\(mode,'smoke'\); expected=(\d+); end", text)
            self.assertEqual(m, [(str(len(gen.cases("probe"))), str(len(gen.cases("smoke"))))], name)

    def test_pair_gate_counts_match_the_generator(self):
        pg = load(HERE / "pair_gate.py", "v1451_pair_gate")
        with tempfile.TemporaryDirectory() as d:
            (pathlib.Path(d) / "run_v1451_clean.m").write_text("")
            saved = os.environ.get("CPM_V1451_MODE")
            try:
                for mode in ("probe", "smoke"):
                    os.environ["CPM_V1451_MODE"] = mode
                    version, config = pg.this_suite(pathlib.Path(d))
                    self.assertEqual((version, config["cases"]), ("v1451", len(gen.cases(mode))))
                    self.assertEqual(config["field_classes"], {"record_only": "record_only"})
            finally:
                if saved is None:
                    os.environ.pop("CPM_V1451_MODE", None)
                else:
                    os.environ["CPM_V1451_MODE"] = saved


class SuiteTest(unittest.TestCase):
    def test_exactly_the_suite_files(self):
        self.assertEqual(sorted(p.name for p in HERE.iterdir() if p.name != "__pycache__"), sorted(SUITE_FILES))

    def test_harness_equals_v1449_after_rename(self):
        """D4: every V1449 suite file is either copied (equal to V1449's after the rename and the declared
        changes) or a listed exception; the 11 gate files are therefore byte copies (no gate file names V1449)."""
        v1449_suite = sorted(p.name for p in V1449.iterdir() if p.name != "__pycache__")
        mapped = set(COPIES) | {"README.md", "make_dim1probe.py", "test_v1449_kit.py", "inputs.sha256",
                                "smoke.sha256", "pair_gate.py"}
        self.assertEqual(sorted(mapped), v1449_suite)
        self.assertEqual(set(SUITE_FILES), {new for new, _ in COPIES.values()} | NOT_COPIES)
        for name, (new, changes) in COPIES.items():
            text = renamed((V1449 / name).read_text(encoding="utf-8"))
            if changes is None:
                text = capture_with_declared_changes(text)
            else:
                for a, b in changes:
                    self.assertEqual(text.count(a), 1, (name, a))
                    text = text.replace(a, b)
            self.assertEqual(text, (HERE / new).read_text(encoding="utf-8"), new)
        for name in GATE_FILES:
            self.assertTrue(filecmp.cmp(HERE / name, V1449 / name, shallow=False), name)
            self.assertTrue(filecmp.cmp(HERE / name, V1444 / name, shallow=False), name)

    def test_capture_adds_only_the_declared_lines(self):
        """Design section 7: the capture is V1449's after the rename, plus the mean1 and gsums lines (and its
        header naming mean); line for line, nothing else."""
        a = renamed((V1449 / "capture_v1449.m").read_text()).split("\n")
        b = (HERE / "capture_v1451.m").read_text().split("\n")
        ops = [op for op in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes() if op[0] != "equal"]
        inserted = [ln for tag, i1, i2, j1, j2 in ops if tag == "insert" for ln in b[j1:j2]]
        replaced = [(a[i1:i2], b[j1:j2]) for tag, i1, i2, j1, j2 in ops if tag != "insert"]
        self.assertEqual(inserted, list(CAPTURE_ADDED))
        self.assertEqual(len(replaced), 1)
        (was,), (now,) = replaced[0]
        self.assertEqual(now, was.replace(*CAPTURE_HEADER))
        self.assertNotEqual(now, was)

    def test_the_rename_check_bites(self):
        """A one-character change to a copied file is caught, and the rename leaves no V1449 name behind."""
        text = capture_with_declared_changes(renamed((V1449 / "capture_v1449.m").read_text()))
        self.assertNotEqual(text.replace("y=sum(A,1);", "y=sum(A ,1);", 1), (HERE / "capture_v1451.m").read_text())
        self.assertEqual(text, (HERE / "capture_v1451.m").read_text())
        for name in ("capture_v1451.m", "run_v1451.m", "run_v1451_clean.m"):
            self.assertNotRegex((HERE / name).read_text(), r"1449|dim1probe|DIM1_PROBE")
        self.assertEqual(renamed("e1449814 V14490 v1449_dim1_probe V1449"), "e1449814 V14490 v1451_dim1_n0_pin V1451")

    def test_pair_gate_only_adds_to_v1449(self):
        """V1449's gate, plus: the v1451 suite entry and mode (inserts), CPM_V1451_MODE beside V1449's in
        ENVIRONMENT, and check_provenance's V1451 branch ahead of V1449's. Comments aside, nothing else."""
        def code(path):
            return [ln for ln in path.read_text().split("\n") if not ln.lstrip().startswith("#")]
        a, b = code(V1449 / "pair_gate.py"), code(HERE / "pair_gate.py")
        ops = [op for op in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes() if op[0] != "equal"]
        self.assertEqual({op[0] for op in ops}, {"insert", "replace"})
        replaced = [(a[i1:i2], b[j1:j2]) for tag, i1, i2, j1, j2 in ops if tag != "insert"]
        self.assertEqual(len(replaced), 2)
        (was,), (now,) = replaced[0]
        self.assertEqual(now, was.replace('"CPM_V1449_MODE", ', '"CPM_V1449_MODE", "CPM_V1451_MODE", '))
        self.assertNotEqual(now, was)
        (was,), now = replaced[1]
        self.assertEqual(was, '    if environment.get("CPM_V1449_MODE"):')
        self.assertEqual(now, V1451_BRANCH.rstrip("\n").split("\n"))
        inserted = [ln for tag, i1, i2, j1, j2 in ops if tag == "insert" for ln in b[j1:j2]]
        self.assertEqual(inserted, [
            '    "v1451": {"cases": 200, "results": ("words_{}.bin", "fields_{}.csv", "status_{}.tsv"),',
            '              "status": "case\\tstatus\\terror_id_hex\\terror_text_hex\\twarning_id_hex\\twarning_text_hex\\tconsole_hex",',
            '              "field_classes": {"record_only": "record_only"}},',
            '    if found[0] == "v1451":',
            '        mode = os.environ.get("CPM_V1451_MODE")',
            '        require(mode in ("probe", "smoke"), "missing V1451 mode")',
            '        config["cases"] = 11 if mode == "smoke" else 200'])

    def provenance_case(self, pg, mode_var, mode, cases, classification):
        lscpu = "Model name: AMD EPYC 7763 64-Core Processor\nCPU MHz: 2445.4\n"
        env = {key: None for key in pg.ENVIRONMENT}
        env.update(GITHUB_RUN_ID="7", GITHUB_SHA="c0ffee", GITHUB_RUN_ATTEMPT="1", **{mode_var: mode})
        record = {"environment": env, "job_os": "ubuntu-24.04", "cpu": pg.stable_cpu(lscpu)}
        prov = {key: "same" for key in pg.PROVENANCE}
        prov.update(release=pg.RELEASE, cases=cases, initial_threads=1, final_threads=1, run_id="7",
                    public_commit="c0ffee", run_attempt="1", job_os="ubuntu-24.04", V12="SEALED", lscpu=lscpu,
                    classification=classification)
        with tempfile.TemporaryDirectory() as tmp:
            suite = pathlib.Path(tmp)
            for folder, value in (("out_clean", prov), ("out", dict(prov, **{k: 1 for k in pg.PROBED_PROVENANCE}))):
                (suite / folder).mkdir()
                (suite / folder / "provenance.json").write_text(json.dumps(value))
            pg.check_provenance(suite, {"cases": cases}, record)

    def test_pair_gate_accepts_v1451_provenance(self):
        """The classification run_v1451*.m write is accepted, any other suite's is refused."""
        pg = load(HERE / "pair_gate.py", "v1451_pair_gate_provenance")
        for runner in ("run_v1451.m", "run_v1451_clean.m"):
            self.assertIn("prov=struct('classification',['V1451_DIM1_N0_PIN_',upper(mode)]", (HERE / runner).read_text())
        for mode in ("smoke", "probe"):
            cases = len(gen.cases(mode))
            self.provenance_case(pg, "CPM_V1451_MODE", mode, cases, "V1451_DIM1_N0_PIN_" + mode.upper())
            for _, wrong in SUITE_BRANCHES[1:]:
                with self.assertRaises(pg.ve.GateError):
                    self.provenance_case(pg, "CPM_V1451_MODE", mode, cases, wrong + mode.upper())

    def test_every_suite_branch(self):
        """Every suite that sets a mode has its own check_provenance branch, in SUITE_BRANCHES' order, and each
        suite's job reaches only its own branch: its classification passes and V1451's is refused. A V1451 job
        (only CPM_V1451_MODE set) reaches the first branch."""
        pg = load(HERE / "pair_gate.py", "v1451_pair_gate_branches")
        func = ast.parse(source_of(HERE / "pair_gate.py", "check_provenance")).body[0]
        node = [n for n in func.body if isinstance(n, ast.If) and "CPM_V" in ast.unparse(n.test)]
        self.assertEqual(len(node), 1)
        node, chain = node[0], []
        while True:
            var = re.findall(r"CPM_V\d+_MODE", ast.unparse(node.test))
            self.assertEqual(len(set(var)), 1)
            self.assertEqual(len(node.body), 1)
            chain.append((var[0], re.findall(r"'(V\w+_)'", ast.unparse(node.body[0].value))[0]))
            if len(node.orelse) == 1 and isinstance(node.orelse[0], ast.If):
                node = node.orelse[0]
                continue
            self.assertEqual(len(node.orelse), 1)
            last = ast.unparse(node.orelse[0])
            chain.append((re.findall(r"CPM_V\d+_MODE", last)[0], re.findall(r"'(V\w+_)'", last)[0]))
            break
        self.assertEqual(chain, list(SUITE_BRANCHES))
        for var in (v for v, _ in SUITE_BRANCHES):
            self.assertIn(var, pg.ENVIRONMENT)
        for var, classification in SUITE_BRANCHES:
            self.provenance_case(pg, var, "smoke", 5, classification + "SMOKE")
            if var != "CPM_V1451_MODE":
                with self.assertRaises(pg.ve.GateError):
                    self.provenance_case(pg, var, "smoke", 5, "V1451_DIM1_N0_PIN_SMOKE")
        for name in pg.SUITES:
            self.assertTrue(name in ("v1427", "v1428") or "CPM_%s_MODE" % name.upper() in dict(SUITE_BRANCHES), name)

    def fabricated_run(self, mode, gate_source):
        """The workflow's four gate steps on a fabricated V1451 job (lead m1a277a7b3489c4e, carried from V1447):
        begin-clean and begin-probed in process (only `lscpu` is stubbed, as the runner's CPU is not this
        machine's), then reopen and finish as the workflow runs them (`python3 -I pair_gate.py ...`). The seal is
        real: begin-probed seals out_clean/ and reopen restores it. The MATLAB outputs are synthetic, one word per
        returned case, in the formats of V1447 smoke run 49450187081. gate_source is the pair_gate.py the suite
        carries from the start (the registered one, or a mutant). Returns (finish result, gate, suite, out, cases)."""
        import shutil
        import subprocess
        from unittest import mock
        lscpu = ("Architecture:   x86_64\nCPU(s):   4\nVendor ID:   AuthenticAMD\n"
                 "Model name:   AMD EPYC 7763 64-Core Processor\nCPU MHz:   2445.405\n")
        flags = ["-I", "-B"] + ["-O"] * sys.flags.optimize

        def fake_run(argv, **kw):
            self.assertEqual(argv, ["lscpu"])
            return subprocess.CompletedProcess(argv, 0, stdout=lscpu, stderr="")

        env = {"CPM_V1451_MODE": mode, "GITHUB_RUN_ID": "7", "GITHUB_SHA": "c0ffee", "GITHUB_RUN_ATTEMPT": "1"}

        def gate(suite, *args):
            return subprocess.run([sys.executable, *flags, "pair_gate.py", *map(str, args)], cwd=suite,
                                  capture_output=True, text=True, env=dict(os.environ, **env))

        def receipt(pg, role, pid, start):
            census = [["flag", f, "1" if f in ("-singleCompThread", "-batch") else "0"] for f in pg.ve.CENSUS_FLAGS]
            seen = "1" if role == "probed" else "0"
            rows = [["receipt", "v1"], ["role", role],
                    ["stat", f"{pid} (MATLAB) S " + " ".join(["0"] * 18 + [str(start)] + ["0"] * 5)],
                    ["release", pg.RELEASE], ["cmdline", "OK"], ["argc", "9"], *census, ["other", "6"],
                    ["probe_dirs", seen], ["probe_on_path", seen], ["loaded_m", "run_v1451_clean" if role == "clean"
                    else "run_v1451"], ["loaded_m", "capture_v1451"]]
            if role == "probed":
                rows += [["loaded_m", "effective_warmup"], ["loaded_mex", "mkl_probe"], ["mapped_mex", "mkl_probe.mexa64"]]
            return "".join("\t".join(r) + "\n" for r in rows + [["receipt_end"]])

        def provenance(pg, cases, probed):
            value = {key: "synthetic" for key in pg.PROVENANCE}
            value.update(classification="V1451_DIM1_N0_PIN_" + mode.upper(), V12="SEALED", release=pg.RELEASE,
                         cases=cases, initial_threads=1, final_threads=1, run_id="7", public_commit="c0ffee",
                         run_attempt="1", job_os="ubuntu-24.04", lscpu=lscpu.replace("2445.405", "3243.1"))
            if probed:
                value.update({key: "synthetic" for key in pg.PROBED_PROVENANCE})
            return json.dumps(value)

        def results(folder, listed):
            status = ["case\tstatus\terror_id_hex\terror_text_hex\twarning_id_hex\twarning_text_hex\tconsole_hex"]
            fields, words = ["case,field,rows,columns,class,word_bytes"], b""
            for c in listed:
                if c["id"] == 2:       # one error row, as a failed call would leave it: no field, no word
                    status.append("2\terror\t%s\t%s\t-\t-\t-" % (b"v1451:x".hex(), b"synthetic".hex()))
                    continue
                status.append("%d\treturned\t-\t-\t-\t-\t-" % c["id"])
                fields.append("%d,record_only,1,1,double,8" % c["id"])
                words += struct.pack("<d", c["id"] / 7)
            for rep in (1, 2):
                (folder / f"status_{rep}.tsv").write_text("\n".join(status) + "\n")
                (folder / f"fields_{rep}.csv").write_text("\n".join(fields) + "\n")
                (folder / f"words_{rep}.bin").write_bytes(words)

        def ticks(record_path):
            record = json.loads(record_path.read_text())
            return int(float(record["uptime"]) * record["clock_ticks"])

        listed = gen.cases(mode)
        tmp = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        with mock.patch.dict(os.environ, env):
            suite, root, sealed = tmp / "suite", tmp / "matlab", tmp / "sealed"
            suite.mkdir()
            for name in SUITE_FILES:
                shutil.copyfile(HERE / name, suite / name)
            (suite / "pair_gate.py").write_text(gate_source)
            pg = load(suite / "pair_gate.py", "v1451_pair_gate_run_%s_%d" % (mode, id(gate_source)))
            (suite / "input").mkdir()
            (suite / "input" / "cases.json").write_text(json.dumps(listed))
            (root / "bin" / "glnxa64").mkdir(parents=True)
            for name in ("mkl.so", "libmwmathspec.so"):
                (root / "bin" / "glnxa64" / name).write_bytes(name.encode())
            out = suite / "out"
            out.mkdir()
            job = "Genuine original GitHub run=7\nJob OS=ubuntu-24.04\n" + lscpu
            (out / "original_cpu.txt").write_text(job)
            (out / "input_sha256.txt").write_text("synthetic\n")
            (out / "wrapper-static.txt").write_text("")
            with mock.patch.object(pg.subprocess, "run", fake_run):
                pg.begin_clean(suite, root, "ubuntu-24.04", "1")
                clean = suite / "out_clean"
                with (clean / "original_cpu.txt").open("a") as f:
                    f.write("MATLAB initial MKL_NUM_THREADS=1\nMATLAB current MKL_NUM_THREADS=\n"
                            "MATLAB initial OMP_NUM_THREADS=1\nMATLAB current OMP_NUM_THREADS=1\n"
                            "MATLAB initial MKL_CBWR=COMPATIBLE\nMATLAB current MKL_CBWR=COMPATIBLE\n"
                            "MATLAB argv -singleCompThread count=1\nMATLAB entry maxNumCompThreads=1\n")
                (clean / "provenance.json").write_text(provenance(pg, len(listed), False))
                (clean / "run_receipt.tsv").write_text(receipt(pg, "clean", 101, ticks(suite / "out_pair" / "clean_begin.json")))
                results(clean, listed)
                pg.begin_probed(suite, root, "ubuntu-24.04", "1", sealed)
            self.assertFalse(clean.exists())
            self.assertEqual(os.stat(sealed).st_mode & 0o777, 0)
            with (out / "original_cpu.txt").open("a") as f:
                f.write("MATLAB entry maxNumCompThreads=1\n")
            (out / "provenance.json").write_text(provenance(pg, len(listed), True))
            (out / "run_receipt.tsv").write_text(receipt(pg, "probed", 202, ticks(suite / "out_pair" / "probed_begin.json")))
            results(out, listed)
            for name in pg.PROBED_FILES:
                if not (out / name).exists():
                    (out / name).write_text("" if name in pg.MAY_BE_EMPTY else "synthetic\n")
            warm = struct.pack("<%dd" % pg.ve.WARMUP_WORDS, *range(pg.ve.WARMUP_WORDS))
            (out / "warmup_before.bin").write_bytes(warm)
            (out / "warmup_after.bin").write_bytes(warm)
            done = gate(suite, "reopen", suite, sealed)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual((suite / "out_pair" / "seal.txt").read_text(), "SEALED\n")
            return gate(suite, "finish", "."), gate, suite, out, listed

    def test_finish_end_to_end_on_a_fabricated_run(self):
        """finish must print PAIR_MATCH NO_OBSERVED_WORD_EFFECT; after it, a word changed in both probed
        repetitions must be refused as WORD_EFFECT_OBSERVED."""
        for mode in ("smoke", "probe"):
            done, gate, suite, out, listed = self.fabricated_run(mode, (HERE / "pair_gate.py").read_text())
            self.assertEqual((done.returncode, done.stdout, done.stderr),
                             (0, "PAIR_MATCH NO_OBSERVED_WORD_EFFECT\n", ""), mode)
            self.assertEqual((out / "side_effects.txt").read_text(), "NO_OBSERVED_WORD_EFFECT\n")
            receipt_json = json.loads((suite / "out_pair" / "clean_receipt.json").read_text())
            self.assertEqual((receipt_json["cases"], receipt_json["cpu_model"]),
                             (len(listed), "AMD EPYC 7763 64-Core Processor"))
            for rep in (1, 2):
                data = bytearray((out / f"words_{rep}.bin").read_bytes())
                data[0] ^= 1
                (out / f"words_{rep}.bin").write_bytes(bytes(data))
            done = gate(suite, "finish", ".")
            self.assertEqual(done.returncode, 1)
            self.assertIn("PAIR_REFUSED: WORD_EFFECT_OBSERVED: words_1.bin differs", done.stderr)
            self.assertFalse((out / "side_effects.txt").exists())

    def test_finish_refuses_without_the_v1451_branch(self):
        """Mutation check (design section 7): the same run, with the V1451 branch dropped from check_provenance,
        ends in V1447 smoke run 49450187081's exact refusal and leaves no verdict."""
        source = (HERE / "pair_gate.py").read_text()
        self.assertEqual(source.count(V1451_BRANCH), 1)
        mutant = source.replace(V1451_BRANCH, WITHOUT_V1451_BRANCH)
        for mode in ("smoke", "probe"):
            done, gate, suite, out, listed = self.fabricated_run(mode, mutant)
            self.assertEqual((done.returncode, done.stdout, done.stderr),
                             (1, "", "PAIR_REFUSED: 'NoneType' object has no attribute 'upper'\n"), mode)
            self.assertFalse((out / "side_effects.txt").exists())

    def test_capture_matches_the_generator(self):
        text = (HERE / "capture_v1451.m").read_text()
        self.assertIn("'%s'" % gen.MAGIC.decode(), text)
        self.assertIn("for d={%s}" % ",".join("'%s'" % d for d in gen.DISTS), text)
        calls = set(re.findall(r"case '(\w+)'; y=", text))
        self.assertLessEqual({c["op"] for c in gen.cases("probe")}, calls)
        self.assertEqual(re.findall(r"put\(files,n,'(\w+)'", text), ["record_only"])
        self.assertIn("mk=(floor((p+1)*t/rows)-floor(p*t/rows))==1;", text)
        for call in ("y=sum(A);", "y=sum(A(find(mk),:));", "y=sum(A(mk,:),1);", "y=mean(A,1);",
                     "y=double(sum(A(find(mk),:)));", "A=single(A);"):
            self.assertIn(call, text)

    def test_vmhwm_reaches_the_job_log_only(self):
        """Lead m1a277a7b3489c4e (V1449): VmHWM is appended to the per-case job-log line and reaches no record
        file. Every write to a file handle is one of the six of 529cf092 (three opens, two headers, status, words,
        fields), unchanged; vmhwm() opens /proc/self/status read-only and is called only from the stdout fprintf."""
        text = (HERE / "capture_v1451.m").read_text()
        code = [ln for ln in text.split("\n") if not ln.lstrip().startswith("%")]
        writes = [ln.strip() for ln in code if re.search(r"\b(fwrite|fprintf\(files|fopen\(fullfile\(out)", ln)]
        self.assertEqual(writes, [
            "files=[fopen(fullfile(out,sprintf('words_%d.bin',rep)),'w','ieee-le'), ...",
            "fopen(fullfile(out,sprintf('fields_%d.csv',rep)),'w'), ...",
            "fopen(fullfile(out,sprintf('status_%d.tsv',rep)),'w')];",
            "fprintf(files(2),'case,field,rows,columns,class,word_bytes\\n');",
            "fprintf(files(3),'case\\tstatus\\terror_id_hex\\terror_text_hex\\twarning_id_hex\\twarning_text_hex\\tconsole_hex\\n');",
            "fprintf(files(3),'%d\\t%s\\t%s\\t%s\\t%s\\t%s\\t%s\\n',n,state,hextext(eid),hextext(emsg),hextext(wid),hextext(wmsg),hextext(console));",
            "fwrite(files(1),typecast(v(:),'uint64'),'uint64');",
            "fprintf(files(2),'%d,%s,%d,%d,double,8\\n',n,name,size(v,1),size(v,2));"])
        others = [m.group(0) for ln in code if "fopen(fullfile(out" not in ln for m in [re.search(r"fopen\(.*?\);", ln)] if m]
        self.assertEqual(others, ["fopen(fullfile(input,['p_',d{1},'.bin']),'r','ieee-le');", "fopen('/proc/self/status','r');"])
        self.assertEqual([ln.strip() for ln in code if "vmhwm()" in ln and not ln.startswith("function")],
                         ["fprintf('V1451 rep %d case %d %s %s k=%d n=%d: build %.2f s, total %.2f s, VmHWM %s\\n',"
                          "rep,n,q.op,q.family,q.k,q.n,t1,toc(t0),vmhwm());"])
        body = text.split("function s=vmhwm()\n")[1].split("\nend\n")[0]
        self.assertNotIn("files", body)
        self.assertEqual(re.findall(r"\b(fwrite|fprintf)\b", body), [])


class WorkflowTest(unittest.TestCase):
    """D4: V1449's pair, renamed, with the declared name and design lines, and only pins and counts besides."""

    def test_twins(self):
        for v1449_name, v1451_name, mode, own in WF_PAIRS:
            text = renamed((WORKFLOWS / v1449_name).read_text())
            for a, b in own:
                self.assertEqual(text.count(a), 1, (v1451_name, a))
                text = text.replace(a, b)
            got = (WORKFLOWS / v1451_name).read_text().split("\n")
            want = [ln for ln in text.split("\n") if not PIN.match(ln)]
            unpinned = [ln for ln in got if not PIN.match(ln)]
            self.assertEqual(len(unpinned), len(want), v1451_name)
            pins, counts = [], []
            for w, g in zip(want, unpinned):
                if w == g:
                    continue
                if COUNT.match(w) and COUNT.match(g) and COUNT.match(w).group(1) == COUNT.match(g).group(1):
                    continue
                self.fail("%s differs outside the rename, the declared lines, pins and counts:\n- %s\n+ %s" % (v1451_name, w, g))
            for line in got:
                m = PIN.match(line)
                if m:
                    pins.append((m.group(2), m.group(1)))
                m = COUNT.match(line)
                if m:
                    counts.append((m.group(1) or "", int(m.group(2))))
            self.assertEqual(sorted(pins), sorted((n, sha256(HERE / n)) for n in SUITE_FILES), v1451_name)
            self.assertEqual(sorted(counts), [("", len(SUITE_FILES)), ("/input", len(INPUT_FILES))], v1451_name)
            self.assertIn("  CPM_V1451_MODE: %s" % mode, got)
            self.assertNotRegex("\n".join(ln for ln in got if not PIN.match(ln)), r"1449|1447|1444|sum89k|dim1probe|dim1-probe")

    def test_draws(self):
        for _, v1451_name, mode, _ in WF_PAIRS:
            text = (WORKFLOWS / v1451_name).read_text()
            draws = re.findall(r"replica: \[([\d, ]+)\]", text)
            self.assertEqual(draws, [", ".join(str(i) for i in range(1, (41 if mode == "probe" else 9)))], v1451_name)
            self.assertIn("os: [ubuntu-22.04, ubuntu-24.04]", text)


if __name__ == "__main__":
    unittest.main()
