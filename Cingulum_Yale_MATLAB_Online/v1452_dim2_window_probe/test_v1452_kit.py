"""V1452 dim2 window probe kit tests (stdlib only; nothing is dispatched).

  python3 -I -B test_v1452_kit.py      and      python3 -I -B -O test_v1452_kit.py

Design a-bb6528c5e0f0, lead ruling m1a2782e77c88fc6 (D1-D6 yes, part U included):
  c   the generator seeks each case's offset until at least one output separates the serial sum (S) from the
      1,024-block sum (B1024) (V1450's D2 seek, kept); checked here for every probe and smoke case, with the seek's
      first-j claim and an independent formulation of the two sums. The input bytes are pinned, and the tests run
      on 3.9 and 3.14, so the bytes are the same on both.
  f   the kit is V1450's, copied with a declared token-anchored rename map (RENAME) and nothing else, which
      test_harness_equals_v1450_after_rename enforces file by file. The listed exceptions are the generator (V1450's
      after the rename except its docstring, grid constants and shapes(); test_generator_is_v1450s_after_rename),
      the README, this test, the input pins, the runners' two counts, and pair_gate.py, which only ADDS V1452's
      suite entry, mode and check_provenance branch to V1450's gate (test_pair_gate_only_adds_to_v1450). Every
      suite's provenance branch is listed and tested (test_every_suite_branch); `pair_gate.py finish` runs end to
      end on a fabricated V1452 tree in both modes, and with the V1452 branch dropped it gives V1447 smoke run
      49450187081's exact refusal (test_finish_refuses_without_the_v1452_branch).
Also: the case table is the design's, the smoke reaches every branch the probe uses and carries its largest array,
and the runners' and the gate's counts match the generator.
"""
import ast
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
V1450 = ONLINE / "v1450_dim2_switch_probe"
V1444 = ONLINE / "v1444_sum89k"
WORKFLOWS = REPO / ".github" / "workflows"

GATE_FILES = ("capture_entry.m", "check_effective_mkl.m", "clean_entry.m", "effective_warmup.m", "hash_loaded.py",
              "mkl_probe.c", "run_receipt.m", "verify_effective.py", "wrapper_static.sh", "wrapper_target.c",
              "wrapper_target.py")
SUITE_FILES = GATE_FILES + ("README.md", "capture_v1452.m", "inputs.sha256", "make_dim2window.py", "pair_gate.py",
                            "run_v1452.m", "run_v1452_clean.m", "smoke.sha256", "test_v1452_kit.py")
INPUT_FILES = ("p_fz.bin", "p_an.bin", "p_cx.bin", "p_az.bin", "cases.json")

# D4: the rename map, applied in this order to every copied V1450 file (longest names first, so the bare number
# never splits them).
RENAME = (("v1450_dim2_switch_probe", "v1452_dim2_window_probe"), ("V1450_DIM2_SWITCH", "V1452_DIM2_WINDOW"),
          ("v1450-dim2-switch", "v1452-dim2-window"), ("make_dim2switch.py", "make_dim2window.py"), ("1450", "1452"))
# The copies: V1450 file -> V1452 file, and the declared changes after the rename, as (renamed V1450 text, V1452
# text). Counts and pins are the only other differences, and the workflow test checks those against the files.
COUNTS = ("expected=771; if strcmp(mode,'smoke'); expected=16; end",
          "expected=4033; if strcmp(mode,'smoke'); expected=16; end")
COPIES = {"capture_v1450.m": ("capture_v1452.m", ()),
          "run_v1450.m": ("run_v1452.m", (COUNTS,)),
          "run_v1450_clean.m": ("run_v1452_clean.m", (COUNTS,))}
COPIES.update({name: (name, ()) for name in GATE_FILES})
NOT_COPIES = {"README.md", "make_dim2window.py", "test_v1452_kit.py", "inputs.sha256", "smoke.sha256",
              "pair_gate.py"}
R12 = ", ".join(str(i) for i in range(1, 13))
WF_PAIRS = (
    ("matlab-r2026b-v1450-dim2-switch.yml", "matlab-r2026b-v1452-dim2-window.yml", "probe", (
        ('name: "MATLAB R2026b V1452 dim2 switch probe, sum and mean along dimension 2 and 3 from 1,026 to 2,048 terms, record only, one thread, effective MKL gate B"',
         'name: "MATLAB R2026b V1452 dim2 window probe, sum and mean along dimension 2 and 3 over the open window (N 16+, 1,026 to 1,364 terms), record only, one thread, effective MKL gate B"'),
        ("# Design V1452 (a-8ce2adba075f section 5, lead rulings m1a277f30dab64f6 D5): 40 draws per OS, one shard.",
         "# Design V1452 (a-bb6528c5e0f0 section 7, lead ruling m1a2782e77c88fc6 D5): 40 draws per OS, one shard."),
    )),
    ("matlab-r2026b-v1450-dim2-switch-smoke.yml", "matlab-r2026b-v1452-dim2-window-smoke.yml", "smoke", (
        ('name: "MATLAB R2026b V1452 dim2 switch probe synthetic smoke (smoke seeds, not the probe), one thread, effective MKL gate B"',
         'name: "MATLAB R2026b V1452 dim2 window probe synthetic smoke (smoke seeds, not the probe), one thread, effective MKL gate B"'),
        ("        replica: [1, 2, 3, 4, 5, 6, 7, 8]", "        replica: [%s]" % R12),
    )),
)
PIN = re.compile(r"^ {10}([0-9a-f]{64})  (\S+)$")
COUNT = re.compile(r'^ {10}test "\$\(find "\$d(/input)?" -mindepth 1 \| wc -l\)" -eq (\d+)$')
SUITE_BRANCHES = (("CPM_V1452_MODE", "V1452_DIM2_WINDOW_"), ("CPM_V1450_MODE", "V1450_DIM2_SWITCH_"),
                  ("CPM_V1447_MODE", "V1447_DIM2_PROBE_"), ("CPM_V1444_MODE", "V1444_SUM89K_"),
                  ("CPM_V1443_MODE", "V1443_KIT_C_"), ("CPM_V1433_MODE", "V1433_DIRECT_CPM_CV_"))
V1452_BRANCH = ('    if environment.get("CPM_V1452_MODE"):\n'
                '        expected["classification"] = "V1452_DIM2_WINDOW_" + environment["CPM_V1452_MODE"].upper()\n'
                '    elif environment.get("CPM_V1450_MODE"):\n')
WITHOUT_V1452_BRANCH = '    if environment.get("CPM_V1450_MODE"):\n'


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def renamed(text):
    for a, b in RENAME:
        text = text.replace(a, b)
    return text


gen = load(HERE / "make_dim2window.py", "make_dim2window")
old = load(V1450 / "make_dim2switch.py", "make_dim2switch")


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


def n_and_length(c):
    if c["op"] in ("sum2", "mean2"):
        return c["rows"], c["cols"]
    return c["a"] * c["b"], c["c"]


def top_level_names(path):
    out = []
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.FunctionDef):
            out.append(node.name)
        elif isinstance(node, ast.Assign):
            out += [t.id for t in node.targets if isinstance(t, ast.Name)]
    return out


# The generator's declared differences from V1450's (after RENAME): the grid. Everything else is V1450's.
V1450_GRID_ONLY = {"LADDER_L", "E_HI", "ladder_rows", "shapes"}
V1452_GRID_ONLY = {"W_L", "EVERY16", "EVERY8", "E_BOUNDARY", "D3_AB", "D3_R0", "UPPER_N", "E_LO", "E_HI",
                   "boundary_l", "window_lengths", "e0_lengths", "mt_lengths", "shapes"}


class GeneratorTest(unittest.TestCase):
    def test_generator_is_v1450s_after_rename(self):
        """f: every top-level function and constant of make_dim2switch.py outside its grid is in make_dim2window.py,
        byte for byte after RENAME (so the key becomes CPMV1452 and nothing else moves); the grid is the only
        other code."""
        ours, theirs = top_level_names(HERE / "make_dim2window.py"), top_level_names(V1450 / "make_dim2switch.py")
        self.assertEqual(set(theirs) - V1450_GRID_ONLY, set(ours) - V1452_GRID_ONLY)
        self.assertLessEqual(V1452_GRID_ONLY, set(ours))
        for name in set(theirs) - V1450_GRID_ONLY:
            self.assertEqual(source_of(HERE / "make_dim2window.py", name),
                             renamed(source_of(V1450 / "make_dim2switch.py", name)), name)
        self.assertEqual(source_of(HERE / "make_dim2window.py", "uniforms"),
                         source_of(V1450 / "make_dim2switch.py", "uniforms").replace('"CPMV1450|', '"CPMV1452|'))

    def test_no_older_key(self):
        text = (HERE / "make_dim2window.py").read_text(encoding="utf-8")
        for key in ("CPMDIM2PROBE01", "CPMV1444", "CPMSUM01", "CPMV1450", "CPMV1447"):
            self.assertNotIn(key, text)
        self.assertEqual(gen.MAGIC, b"CPMDIM01")
        self.assertIn('"CPMV1452|%s|%s|%d"', text)

    def test_no_float_reductions(self):
        tree = ast.parse((HERE / "make_dim2window.py").read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Name):
                self.assertNotIn(node.id, ("sum", "fsum"))
            if isinstance(node, ast.Attribute):
                self.assertNotIn(node.attr, ("fsum", "sum", "prod"))

    def test_same_values_as_v1450_from_the_same_stream(self):
        """Fed V1450's uniforms, the constructions give V1450's values; with their own key, other values."""
        saved = gen.uniforms
        try:
            gen.uniforms = old.uniforms
            for dist in ("fz", "an", "cx"):
                self.assertEqual(gen.chunk_values(dist, "k", "m", 3, 50), old.chunk_values(dist, "k", "m", 3, 50))
        finally:
            gen.uniforms = saved
        for dist in ("fz", "an", "cx"):
            self.assertNotEqual(gen.chunk_values(dist, dist, "probe", 0, 50), old.chunk_values(dist, dist, "probe", 0, 50))

    def test_inputs_match_their_pins(self):
        with tempfile.TemporaryDirectory() as d:
            for mode, pins in (("probe", "inputs.sha256"), ("smoke", "smoke.sha256")):
                out = pathlib.Path(d) / mode
                gen.main(["make_dim2window.py", mode, str(out)])
                lines = (HERE / pins).read_text().split("\n")
                self.assertEqual(lines[-1], "")
                want = [ln.split("  ") for ln in lines[:-1]]
                self.assertEqual([n for _, n in want], list(INPUT_FILES))
                self.assertEqual(sorted(p.name for p in out.iterdir()), sorted(INPUT_FILES))
                for digest, name in want:
                    self.assertEqual(sha256(out / name), digest, "%s %s" % (mode, name))


class SeekTest(unittest.TestCase):
    """D2: every case separates S from B1024 on at least one output that is not all -0, at the first seek that
    does."""

    @staticmethod
    def independent(terms):
        """S and B1024 for L <= 2,048, written another way: B1024 is S of the first 1,024 terms plus S of the
        rest, and S is the running sum, both strictly left to right."""
        run, s = [], None
        for v in terms:
            s = v if s is None else s + v
            run.append(s)
        if len(terms) <= 1024:
            return s, s
        rest = None
        for v in terms[1024:]:
            rest = v if rest is None else rest + v
        return s, run[1023] + rest

    def separating_outputs(self, case, values, offset):
        n, length = n_and_length(case)
        m = len(values)
        out = []
        for r in range(n):
            if case["zero_mod"] and r % case["zero_mod"] == case["zero_rem"]:
                continue
            s, b = self.independent([values[(offset + r + n * t) % m] for t in range(length)])
            if case["op"].startswith("mean"):
                s, b = s / float(length), b / float(length)
            if struct.pack("<d", s) != struct.pack("<d", b):
                out.append(r)
                break
        return out

    def test_every_case_separates_at_its_first_seek(self):
        for mode in ("probe", "smoke"):
            m = gen.MASTER[mode]
            values = {d: gen.master_values(d, mode) for d in ("fz", "an")}
            seeks = {}
            for c in gen.cases(mode):
                base = (c["id"] - 1) * gen.OFFSET_STEP
                self.assertEqual(c["offset"], (base + c["seek"] * gen.SEEK_STEP) % m, c["id"])
                self.assertTrue(self.separating_outputs(c, values[c["dist"]], c["offset"]), (mode, c["id"]))
                for j in range(c["seek"]):
                    self.assertFalse(self.separating_outputs(c, values[c["dist"]], (base + j * gen.SEEK_STEP) % m),
                                     (mode, c["id"], j))
                seeks[c["seek"]] = seeks.get(c["seek"], 0) + 1
            self.assertEqual(seeks, {"probe": {0: 4033}, "smoke": {0: 16}}[mode])

    def test_the_two_formulations_agree(self):
        import random
        rng = random.Random(1452)
        for length in (1, 2, 1023, 1024, 1025, 1026, 2047, 2048):
            terms = [rng.uniform(-1, 1) * 2.0 ** rng.randint(-30, 30) for _ in range(length)]
            s, b = gen.s_and_b1024(terms)
            self.assertEqual((struct.pack("<d", s), struct.pack("<d", b)),
                             tuple(struct.pack("<d", x) for x in self.independent(terms)), length)

    def test_a_case_that_never_separates_is_refused(self):
        """Every V1452 case separates at seek 0, so V1450's SEEK_LIMIT = 1 probe cannot bite here: a case that
        separates at no seek (separates() always False) must stop the generator at SEEK_LIMIT, case 1 first."""
        saved = gen.separates, dict(gen._CASES)
        try:
            gen._CASES.clear()
            gen.separates = lambda case, values: False
            for mode in ("probe", "smoke"):
                with self.assertRaisesRegex(ValueError, "^case 1 separates S from B1024 at no seek below 64$"):
                    gen.cases(mode)
        finally:
            gen.separates = saved[0]
            gen._CASES.clear()
            gen._CASES.update(saved[1])


class CasesTest(unittest.TestCase):
    PROBE = {("W", "win", "fz"): (3051, 61020), ("M", "mean", "fz"): (265, 4682), ("T", "d3", "fz"): (530, 9364),
             ("R", "d3r0", "fz"): (24, 654), ("U", "upper", "fz"): (110, 5566), ("F", "ctl15", "fz"): (45, 675),
             ("F", "ctl", "fz"): (8, 140)}

    def tally(self, cases):
        out = {}
        for c in cases:
            k = (c["part"], c["family"], c["dist"])
            n, w = out.get(k, (0, 0))
            out[k] = (n + 1, w + c["words"])
        return out

    def test_probe_table_is_the_design(self):
        cases = gen.cases("probe")
        self.assertEqual(len(cases), 4033)
        self.assertEqual(self.tally(cases), self.PROBE)
        words = elements = 0
        for c in cases:
            n, length = n_and_length(c)
            words, elements = words + c["words"], elements + n * length
        self.assertEqual((words, elements), (82101, 98240861))
        self.assertEqual(len(gen.cases("smoke")), 16)

    def test_grid_is_the_design_written_another_way(self):
        """Design section 3 (D1, D2) and lead review m1a278468d2b137d (M and T also hold every shape with
        19,800 < N*L <= 20,520), restated from the design text, not from the generator's helpers."""
        boundary = {16: (1279, 1280, 1281), 17: (1204, 1205, 1206), 18: (1137, 1138, 1139), 19: (1077, 1078, 1079)}
        every16 = set(range(1026, 1363, 16))
        self.assertEqual(len(every16), 22)
        e0 = {n: {l for l in range(1026, 2048) if 19800 < n * l <= 20520} for n in range(16, 21)}
        self.assertEqual(len([1 for n in e0 for _ in e0[n]]), 167)
        mt = {n: every16 | set(boundary.get(n, ())) | e0[n] for n in range(16, 21)}
        want = {("sum2", n, l) for n in range(16, 25) for l in range(1026, 1365)}                       # W
        want |= {("mean2", n, l) for n in range(16, 21) for l in mt[n]}                                 # M
        for op in ("sum3", "mean3"):                                                                    # T, R
            want |= {(op, n, l) for n in range(16, 21) for l in mt[n]}
            want |= {(op, n, l) for n in (16, 20, 30, 43) for l in (1365, 1638, 2047)}
        want |= {("sum2", n, l) for n in (25, 32, 44, 64, 88) for l in every16}                         # U
        want |= {("sum2", 15, l) for l in set(range(1026, 1363, 8)) | {1365, 2047}}                      # F
        want |= {("sum2", n, l) for n in range(16, 20) for l in (2047, 2048)}
        got = [(c["op"],) + n_and_length(c) for c in gen.cases("probe")]
        self.assertEqual(len(got), len(set(got)))
        self.assertEqual(set(got), want)
        shapes = {(c["op"], c["a"], c["b"]) for c in gen.cases("probe") if c["op"] in ("sum3", "mean3")}
        self.assertEqual({(a, b) for _, a, b in shapes},
                         {(4, 4), (1, 17), (3, 6), (19, 1), (4, 5), (2, 8), (5, 4), (5, 6), (43, 1)})

    def test_every_case(self):
        for mode in ("probe", "smoke"):
            cases = gen.cases(mode)
            self.assertEqual([c["id"] for c in cases], list(range(1, len(cases) + 1)))
            for c in cases:
                n, length = n_and_length(c)
                self.assertEqual(c["class"], "record_only")
                self.assertEqual(c["scope"], "in_scope")
                self.assertEqual(c["words"], n)
                self.assertTrue(0 <= c["offset"] < gen.MASTER[mode])
                self.assertEqual(c["dist"], "fz")
                self.assertIn(c["op"], ("sum2", "mean2", "sum3", "mean3"))
                self.assertEqual((c["zero_mod"], c["zero_rem"]), (0, 0))
                self.assertTrue(1026 <= length <= 1364 or (c["part"] in "RF" and length in (1365, 1638, 2047, 2048)))
                self.assertTrue(15 <= n <= 88)
                self.assertGreaterEqual(gen.MASTER[mode] // math.gcd(n, gen.MASTER[mode]), length, c["id"])

    def test_smoke_reaches_every_branch_the_probe_uses(self):
        def branches(cases):
            """capture_v1452.m's branches: the op, the build path (dimension, -0 assignment or not), the master."""
            return ({c["op"] for c in cases} | {(c["op"][-1], bool(c["zero_mod"])) for c in cases} |
                    {c["dist"] for c in cases} | {c["part"] for c in cases})
        self.assertLessEqual(branches(gen.cases("probe")), branches(gen.cases("smoke")))
        self.assertEqual(len(branches(gen.cases("probe"))), 4 + 2 + 1 + 6)
        probe = gen.cases("probe")
        biggest = max(n_and_length(c)[0] * n_and_length(c)[1] for c in probe)
        self.assertEqual(biggest, 88 * 1362)
        shapes = {n_and_length(c) for c in gen.cases("smoke")}
        self.assertIn((88, 1362), shapes)
        self.assertIn((16, 1026), shapes)
        self.assertIn((24, 1364), shapes)


class CountsTest(unittest.TestCase):
    def test_runner_counts_match_the_generator(self):
        for name in ("run_v1452.m", "run_v1452_clean.m"):
            text = (HERE / name).read_text()
            m = re.findall(r"expected=(\d+); if strcmp\(mode,'smoke'\); expected=(\d+); end", text)
            self.assertEqual(m, [(str(len(gen.cases("probe"))), str(len(gen.cases("smoke"))))], name)

    def test_pair_gate_counts_match_the_generator(self):
        pg = load(HERE / "pair_gate.py", "v1452_pair_gate")
        with tempfile.TemporaryDirectory() as d:
            (pathlib.Path(d) / "run_v1452_clean.m").write_text("")
            saved = os.environ.get("CPM_V1452_MODE")
            try:
                for mode in ("probe", "smoke"):
                    os.environ["CPM_V1452_MODE"] = mode
                    version, config = pg.this_suite(pathlib.Path(d))
                    self.assertEqual((version, config["cases"]), ("v1452", len(gen.cases(mode))))
                    self.assertEqual(config["field_classes"], {"record_only": "record_only"})
            finally:
                if saved is None:
                    os.environ.pop("CPM_V1452_MODE", None)
                else:
                    os.environ["CPM_V1452_MODE"] = saved


class SuiteTest(unittest.TestCase):
    def test_exactly_the_suite_files(self):
        self.assertEqual(sorted(p.name for p in HERE.iterdir() if p.name != "__pycache__"), sorted(SUITE_FILES))

    def test_harness_equals_v1450_after_rename(self):
        """D4: every V1450 suite file is either copied (equal to V1450's after RENAME and the declared changes) or
        a listed exception; the 11 gate files are therefore byte copies (no gate file names V1450)."""
        v1450_suite = sorted(p.name for p in V1450.iterdir() if p.name != "__pycache__")
        mapped = set(COPIES) | {"README.md", "make_dim2switch.py", "test_v1450_kit.py", "inputs.sha256",
                                "smoke.sha256", "pair_gate.py"}
        self.assertEqual(sorted(mapped), v1450_suite)
        self.assertEqual(set(SUITE_FILES), {new for new, _ in COPIES.values()} | NOT_COPIES)
        for name, (new, changes) in COPIES.items():
            text = renamed((V1450 / name).read_text(encoding="utf-8"))
            for a, b in changes:
                self.assertEqual(text.count(a), 1, (name, a))
                text = text.replace(a, b)
            self.assertEqual(text, (HERE / new).read_text(encoding="utf-8"), new)
        for name in GATE_FILES:
            self.assertTrue(filecmp.cmp(HERE / name, V1450 / name, shallow=False), name)
            self.assertTrue(filecmp.cmp(HERE / name, V1444 / name, shallow=False), name)

    def test_the_rename_check_bites(self):
        """A one-character change to a copied file is caught."""
        text = renamed((V1450 / "capture_v1450.m").read_text())
        self.assertNotEqual(text.replace("sum(X,2)", "sum(X ,2)", 1), (HERE / "capture_v1452.m").read_text())
        self.assertEqual(text, (HERE / "capture_v1452.m").read_text())
        self.assertNotIn("1450", (HERE / "capture_v1452.m").read_text())

    def test_pair_gate_only_adds_to_v1450(self):
        """V1450's gate, plus: the v1452 suite entry and mode (inserts), CPM_V1452_MODE beside V1450's in
        ENVIRONMENT, and check_provenance's V1452 branch ahead of V1450's. Compared on the code lines (comment
        lines are free text: the branch table's comment and this kit's comments change with it)."""
        def code(path):
            return [ln for ln in path.read_text().split("\n") if not ln.lstrip().startswith("#")]
        a, b = code(V1450 / "pair_gate.py"), code(HERE / "pair_gate.py")
        import difflib
        ops = [op for op in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes() if op[0] != "equal"]
        self.assertEqual({op[0] for op in ops}, {"insert", "replace"})
        replaced = [(a[i1:i2], b[j1:j2]) for tag, i1, i2, j1, j2 in ops if tag != "insert"]
        self.assertEqual(len(replaced), 2)
        (was,), (now,) = replaced[0]
        self.assertEqual(now, was.replace('"CPM_V1450_MODE", ', '"CPM_V1450_MODE", "CPM_V1452_MODE", '))
        self.assertNotEqual(now, was)
        (was,), now = replaced[1]
        self.assertEqual(was, '    if environment.get("CPM_V1450_MODE"):')
        self.assertEqual(now, V1452_BRANCH.rstrip("\n").split("\n"))
        inserted = [ln for tag, i1, i2, j1, j2 in ops if tag == "insert" for ln in b[j1:j2]]
        self.assertEqual(inserted, [
            '    "v1452": {"cases": 4033, "results": ("words_{}.bin", "fields_{}.csv", "status_{}.tsv"),',
            '              "status": "case\\tstatus\\terror_id_hex\\terror_text_hex\\twarning_id_hex\\twarning_text_hex\\tconsole_hex",',
            '              "field_classes": {"record_only": "record_only"}},',
            '    if found[0] == "v1452":',
            '        mode = os.environ.get("CPM_V1452_MODE")',
            '        require(mode in ("probe", "smoke"), "missing V1452 mode")',
            '        config["cases"] = 16 if mode == "smoke" else 4033'])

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

    def test_pair_gate_accepts_v1452_provenance(self):
        """The classification run_v1452*.m write is accepted, any other suite's is refused."""
        pg = load(HERE / "pair_gate.py", "v1452_pair_gate_provenance")
        for runner in ("run_v1452.m", "run_v1452_clean.m"):
            self.assertIn("prov=struct('classification',['V1452_DIM2_WINDOW_',upper(mode)]", (HERE / runner).read_text())
        for mode in ("smoke", "probe"):
            cases = len(gen.cases(mode))
            self.provenance_case(pg, "CPM_V1452_MODE", mode, cases, "V1452_DIM2_WINDOW_" + mode.upper())
            for _, wrong in SUITE_BRANCHES[1:]:
                with self.assertRaises(pg.ve.GateError):
                    self.provenance_case(pg, "CPM_V1452_MODE", mode, cases, wrong + mode.upper())

    def test_every_suite_branch(self):
        """Every suite that sets a mode has its own check_provenance branch, in SUITE_BRANCHES' order, and each
        suite's job reaches only its own branch: its classification passes and V1452's is refused. A V1452 job
        (only CPM_V1452_MODE set) reaches the first branch."""
        pg = load(HERE / "pair_gate.py", "v1452_pair_gate_branches")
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
            if var != "CPM_V1452_MODE":
                with self.assertRaises(pg.ve.GateError):
                    self.provenance_case(pg, var, "smoke", 5, "V1452_DIM2_WINDOW_SMOKE")
        for name in pg.SUITES:
            self.assertTrue(name in ("v1427", "v1428") or "CPM_%s_MODE" % name.upper() in dict(SUITE_BRANCHES), name)

    def fabricated_run(self, mode, gate_source):
        """The workflow's four gate steps on a fabricated V1452 job (lead m1a277a7b3489c4e, carried from V1450):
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

        env = {"CPM_V1452_MODE": mode, "GITHUB_RUN_ID": "7", "GITHUB_SHA": "c0ffee", "GITHUB_RUN_ATTEMPT": "1"}

        def gate(suite, *args):
            return subprocess.run([sys.executable, *flags, "pair_gate.py", *map(str, args)], cwd=suite,
                                  capture_output=True, text=True, env=dict(os.environ, **env))

        def receipt(pg, role, pid, start):
            census = [["flag", f, "1" if f in ("-singleCompThread", "-batch") else "0"] for f in pg.ve.CENSUS_FLAGS]
            seen = "1" if role == "probed" else "0"
            rows = [["receipt", "v1"], ["role", role],
                    ["stat", f"{pid} (MATLAB) S " + " ".join(["0"] * 18 + [str(start)] + ["0"] * 5)],
                    ["release", pg.RELEASE], ["cmdline", "OK"], ["argc", "9"], *census, ["other", "6"],
                    ["probe_dirs", seen], ["probe_on_path", seen], ["loaded_m", "run_v1452_clean" if role == "clean"
                    else "run_v1452"], ["loaded_m", "capture_v1452"]]
            if role == "probed":
                rows += [["loaded_m", "effective_warmup"], ["loaded_mex", "mkl_probe"], ["mapped_mex", "mkl_probe.mexa64"]]
            return "".join("\t".join(r) + "\n" for r in rows + [["receipt_end"]])

        def provenance(pg, cases, probed):
            value = {key: "synthetic" for key in pg.PROVENANCE}
            value.update(classification="V1452_DIM2_WINDOW_" + mode.upper(), V12="SEALED", release=pg.RELEASE,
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
                    status.append("2\terror\t%s\t%s\t-\t-\t-" % (b"v1452:x".hex(), b"synthetic".hex()))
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
            pg = load(suite / "pair_gate.py", "v1452_pair_gate_run_%s_%d" % (mode, id(gate_source)))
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

    def test_finish_refuses_without_the_v1452_branch(self):
        """Mutation check (lead m1a2782e77c88fc6 f; V1450 D4): the same run, with the V1452 branch dropped from
        check_provenance, ends in V1447 smoke run 49450187081's exact refusal and leaves no verdict."""
        source = (HERE / "pair_gate.py").read_text()
        self.assertEqual(source.count(V1452_BRANCH), 1)
        mutant = source.replace(V1452_BRANCH, WITHOUT_V1452_BRANCH)
        for mode in ("smoke", "probe"):
            done, gate, suite, out, listed = self.fabricated_run(mode, mutant)
            self.assertEqual((done.returncode, done.stdout, done.stderr),
                             (1, "", "PAIR_REFUSED: 'NoneType' object has no attribute 'upper'\n"), mode)
            self.assertFalse((out / "side_effects.txt").exists())

    def test_capture_matches_the_generator(self):
        text = (HERE / "capture_v1452.m").read_text()
        self.assertIn("'%s'" % gen.MAGIC.decode(), text)
        self.assertIn("for d={%s}" % ",".join("'%s'" % d for d in gen.DISTS), text)
        ops = set(re.findall(r"case '(\w+)'; y=", text))
        self.assertEqual(ops, {"sum2", "mean2", "sum3", "mean3"})
        self.assertEqual(re.findall(r"put\(files,n,'(\w+)'", text), ["record_only"])
        families = {c["family"] for c in gen.cases("probe")}
        self.assertEqual(families, {"win", "mean", "d3", "d3r0", "upper", "ctl15", "ctl"})


class WorkflowTest(unittest.TestCase):
    """D4: V1450's pair, renamed, with the declared name and design lines, and only pins and counts besides."""

    def test_twins(self):
        for v1450_name, v1452_name, mode, own in WF_PAIRS:
            text = renamed((WORKFLOWS / v1450_name).read_text())
            for a, b in own:
                self.assertEqual(text.count(a), 1, (v1452_name, a))
                text = text.replace(a, b)
            got = (WORKFLOWS / v1452_name).read_text().split("\n")
            want = [ln for ln in text.split("\n") if not PIN.match(ln)]
            unpinned = [ln for ln in got if not PIN.match(ln)]
            self.assertEqual(len(unpinned), len(want), v1452_name)
            pins, counts = [], []
            for w, g in zip(want, unpinned):
                if w == g:
                    continue
                if COUNT.match(w) and COUNT.match(g) and COUNT.match(w).group(1) == COUNT.match(g).group(1):
                    continue
                self.fail("%s differs outside the rename, the declared lines, pins and counts:\n- %s\n+ %s" % (v1452_name, w, g))
            for line in got:
                m = PIN.match(line)
                if m:
                    pins.append((m.group(2), m.group(1)))
                m = COUNT.match(line)
                if m:
                    counts.append((m.group(1) or "", int(m.group(2))))
            self.assertEqual(sorted(pins), sorted((n, sha256(HERE / n)) for n in SUITE_FILES), v1452_name)
            self.assertEqual(sorted(counts), [("", len(SUITE_FILES)), ("/input", len(INPUT_FILES))], v1452_name)
            self.assertIn("  CPM_V1452_MODE: %s" % mode, got)
            self.assertNotRegex("\n".join(ln for ln in got if not PIN.match(ln)), r"1450|1447|1444|sum89k|dim2probe|dim2-probe|dim2switch|dim2-switch|dim2 switch")

    def test_draws(self):
        for _, v1452_name, mode, _ in WF_PAIRS:
            text = (WORKFLOWS / v1452_name).read_text()
            draws = re.findall(r"replica: \[([\d, ]+)\]", text)
            self.assertEqual(draws, [", ".join(str(i) for i in range(1, (41 if mode == "probe" else 13)))], v1452_name)
            self.assertIn("os: [ubuntu-22.04, ubuntu-24.04]", text)


if __name__ == "__main__":
    unittest.main()
