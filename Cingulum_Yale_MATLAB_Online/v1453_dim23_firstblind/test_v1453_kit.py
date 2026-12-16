"""V1453 dim23 firstblind kit tests (stdlib only; nothing is dispatched).

  python3 -I -B test_v1453_kit.py      and      python3 -I -B -O test_v1453_kit.py

Design a-43fbd67252b4 section 4, lead rulings m1a27a773fd2cbb1 (D7 yes, part X) and m1a27a7be6347a5c (the plan
with corrections 1 and 2, no trim, part W under terms a-e):
  grid    the parts' case counts and classes are the ruled plan's; every shape of parts A-H, Z and W1 is inside the
          engine's recorded boxes and every X and W2 shape is outside them, by an independent port of cpm-core
          `matlab_binary64::dim23::kernel_for` / `kernel_for_pages` (constants cited below); W2's labels are
          recomputed from the three readings; the kit stays within ~1.5 G elements per repetition on two seeds.
  seek    every case of 1,026 or more terms with values that are not all signed zeros separates S from B1024 on an
          output that is not all -0, at the first seek that does (V1450's D2 seek, kept), checked with a second
          formulation of the two sums; no other case seeks.
  kit     the harness is V1452's, copied with a declared token-anchored rename map (RENAME) and nothing else,
          file by file. The listed exceptions are the generator, the capture (3-D sum(X,2), class-named fields,
          the mz master), the README, this test, SMOKE_SEED, the smoke pins, the runners' declared lines, and
          pair_gate.py, which only ADDS V1453's suite entry, mode and check_provenance branch to V1452's gate.
          `pair_gate.py finish` runs end to end on a fabricated V1453 tree in both modes, and with the V1453 branch
          dropped it gives V1447 smoke run 49450187081's exact refusal.
  flows   both workflows are V1452's twins after the rename, with only the declared lines, pins and counts besides.
          The smoke's draw comment says 12 (V1452's smoke workflow line 25 says 8 while its matrix ran 12; that
          registered file is left as it is). The holdout refuses until its seed and input pins are disclosed after
          the freeze, and they are disclosed together or not at all.
"""
import ast
import difflib
import filecmp
import hashlib
import importlib.util
import json
import os
import pathlib
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
ONLINE = HERE.parent
REPO = ONLINE.parent
V1452 = ONLINE / "v1452_dim2_window_probe"
WORKFLOWS = REPO / ".github" / "workflows"

GATE_FILES = ("capture_entry.m", "check_effective_mkl.m", "clean_entry.m", "effective_warmup.m", "hash_loaded.py",
              "mkl_probe.c", "run_receipt.m", "verify_effective.py", "wrapper_static.sh", "wrapper_target.c",
              "wrapper_target.py")
SUITE_FILES = GATE_FILES + ("README.md", "capture_v1453.m", "make_dim23blind.py", "pair_gate.py", "run_v1453.m",
                            "run_v1453_clean.m", "SMOKE_SEED", "smoke.sha256", "test_v1453_kit.py")
# Added by the lead's disclosure commit after the freeze record is committed (README, "After the freeze").
DISCLOSED = "holdout.sha256"
INPUT_FILES = ("p_fz.bin", "p_an.bin", "p_cx.bin", "p_az.bin", "p_mz.bin", "cases.json")

# The rename map, applied in this order to every copied V1452 file (longest names first, so the bare number never
# splits them).
RENAME = (("v1452_dim2_window_probe", "v1453_dim23_firstblind"), ("V1452_DIM2_WINDOW", "V1453_DIM23_FIRSTBLIND"),
          ("v1452-dim2-window", "v1453-dim23-firstblind"), ("make_dim2window.py", "make_dim23blind.py"),
          ("1452", "1453"))
RUN_LINES = (("expected=4033; if strcmp(mode,'smoke'); expected=16; end",
              "expected=736; if strcmp(mode,'smoke'); expected=736; end"),
             ("assert(any(strcmp(mode,{'probe','smoke'})));", "assert(any(strcmp(mode,{'holdout','smoke'})));"),
             ("'typecast','zeros','ind2sub'", "'typecast','zeros','prod','ind2sub'"),
             ("% V1453 dim2 probe: only original MATLAB built-ins (sum, mean) are executed here.",
              "% V1453 dim23 firstblind: only original MATLAB built-ins (sum, mean) are executed here."))
COPIES = {"run_v1452.m": ("run_v1453.m", RUN_LINES), "run_v1452_clean.m": ("run_v1453_clean.m", RUN_LINES)}
COPIES.update({name: (name, ()) for name in GATE_FILES})
NOT_COPIES = {"README.md", "make_dim23blind.py", "capture_v1453.m", "test_v1453_kit.py", "SMOKE_SEED",
              "smoke.sha256", "pair_gate.py"}
V1452_NOT_COPIED = {"README.md", "make_dim2window.py", "capture_v1452.m", "test_v1452_kit.py", "inputs.sha256",
                    "smoke.sha256", "pair_gate.py"}

REGENERATE_V1452 = (
    '          python3 -I -B "$d/make_dim23blind.py" "$CPM_V1453_MODE" "$d/input"',
    '          pins=inputs.sha256; test "$CPM_V1453_MODE" = probe || pins=smoke.sha256',
    '          (cd "$d/input" && sha256sum -c --strict "../$pins")',
    '          test "$(find "$d/input" -mindepth 1 | wc -l)" -eq 5',
    '          (cd "$d/input" && sha256sum p_fz.bin p_an.bin p_cx.bin p_az.bin cases.json) > "$d/out/input_sha256.txt"')
REGENERATE_V1453 = (
    '          seed="$(cat "$d/SMOKE_SEED")"; pins=smoke.sha256',
    '          if [ "$CPM_V1453_MODE" = holdout ]; then seed="${CPM_V1453_SEED-}"; pins=holdout.sha256; fi',
    '          if [ -z "$seed" ] || [ ! -f "$d/$pins" ]; then echo "V1453 holdout seed not disclosed: the forecast is not frozen" >&2; exit 88; fi',
    '          python3 -I -B "$d/make_dim23blind.py" "$seed" "$d/input"',
    '          (cd "$d/input" && sha256sum -c --strict "../$pins")',
    '          test "$(find "$d/input" -mindepth 1 | wc -l)" -eq 6',
    '          (cd "$d/input" && sha256sum p_fz.bin p_an.bin p_cx.bin p_az.bin p_mz.bin cases.json) > "$d/out/input_sha256.txt"')
SUITE_LIST_V1452 = ("sha256sum README.md capture_entry.m capture_v1453.m check_effective_mkl.m clean_entry.m "
                    "effective_warmup.m hash_loaded.py inputs.sha256 make_dim23blind.py mkl_probe.c pair_gate.py "
                    "run_receipt.m run_v1453.m run_v1453_clean.m smoke.sha256 test_v1453_kit.py verify_effective.py "
                    "wrapper_static.sh wrapper_target.c wrapper_target.py)")
SUITE_LIST_V1453 = ("sha256sum README.md SMOKE_SEED capture_entry.m capture_v1453.m check_effective_mkl.m "
                    "clean_entry.m effective_warmup.m hash_loaded.py make_dim23blind.py mkl_probe.c pair_gate.py "
                    "run_receipt.m run_v1453.m run_v1453_clean.m smoke.sha256 test_v1453_kit.py verify_effective.py "
                    "wrapper_static.sh wrapper_target.c wrapper_target.py)")
# V1452's matrix comment names a fill rule V1453's scorer does not have (lead review m1a27b03d2fd7698 f).
REPLICA_RULE_V1452 = (
    "      # give every OS a chance at an approved CPU; the private scorer takes the lowest-numbered replica per OS\n"
    "      # and CPU model, whatever its outcome (README); rerunning is never done.")
REPLICA_RULE_V1453 = (
    "      # give every OS a chance at an approved CPU. The private scorer audits every approved draw and all must agree;\n"
    "      # one lost before MATLAB is listed, not scored (README, \"Gate, draws and cost\"); rerunning is never done.")
WF_COMMON = (("\n".join(REGENERATE_V1452), "\n".join(REGENERATE_V1453)), (SUITE_LIST_V1452, SUITE_LIST_V1453),
             (REPLICA_RULE_V1452, REPLICA_RULE_V1453))
WF_PAIRS = (
    ("matlab-r2026b-v1452-dim2-window.yml", "matlab-r2026b-v1453-dim23-firstblind.yml", "holdout", WF_COMMON + (
        ('name: "MATLAB R2026b V1453 dim2 window probe, sum and mean along dimension 2 and 3 over the open window (N 16+, 1,026 to 1,364 terms), record only, one thread, effective MKL gate B"',
         'name: "MATLAB R2026b V1453 dim23 firstblind holdout, sum and mean along dimension 2 and 3, scored against a frozen forecast, one thread, effective MKL gate B"'),
        ("        # Design V1453 (a-bb6528c5e0f0 section 7, lead ruling m1a2782e77c88fc6 D5): 40 draws per OS, one shard.",
         "        # Design V1453 (a-43fbd67252b4 section 4, lead rulings m1a27a773fd2cbb1 and m1a27a7be6347a5c): 40 draws per OS, one shard."),
        ("  CPM_V1453_MODE: probe",
         "  CPM_V1453_MODE: holdout\n"
         "  # The holdout seed, disclosed only after the freeze record is committed: the lead's disclosure commit sets it,\n"
         "  # adds holdout.sha256 (the freeze record's inputs.sha256) and pins both here and in the smoke (README).\n"
         '  CPM_V1453_SEED: ""'),
    )),
    ("matlab-r2026b-v1452-dim2-window-smoke.yml", "matlab-r2026b-v1453-dim23-firstblind-smoke.yml", "smoke", WF_COMMON + (
        ('name: "MATLAB R2026b V1453 dim2 window probe synthetic smoke (smoke seeds, not the probe), one thread, effective MKL gate B"',
         'name: "MATLAB R2026b V1453 dim23 firstblind synthetic smoke (the disclosed smoke seed, never the holdout), one thread, effective MKL gate B"'),
        # V1452's smoke workflow says 8 here, while its matrix (and V1452 README line 105) say 12: the registered
        # V1452 file stays as it is, and this kit's copy says what its matrix does (lead m1a27a773fd2cbb1).
        ("        # Synthetic smoke: 8 draws per OS (development evidence only; it certifies nothing).",
         "        # Synthetic smoke: 12 draws per OS (development evidence only; it certifies nothing)."),
    )),
)
PIN = re.compile(r"^ {10}([0-9a-f]{64})  (\S+)$")
COUNT = re.compile(r'^ {10}test "\$\(find "\$d(/input)?" -mindepth 1 \| wc -l\)" -eq (\d+)$')
SUITE_BRANCHES = (("CPM_V1453_MODE", "V1453_DIM23_FIRSTBLIND_"), ("CPM_V1452_MODE", "V1452_DIM2_WINDOW_"),
                  ("CPM_V1450_MODE", "V1450_DIM2_SWITCH_"), ("CPM_V1447_MODE", "V1447_DIM2_PROBE_"),
                  ("CPM_V1444_MODE", "V1444_SUM89K_"), ("CPM_V1443_MODE", "V1443_KIT_C_"),
                  ("CPM_V1433_MODE", "V1433_DIRECT_CPM_CV_"))
V1453_BRANCH = ('    if environment.get("CPM_V1453_MODE"):\n'
                '        expected["classification"] = "V1453_DIM23_FIRSTBLIND_" + environment["CPM_V1453_MODE"].upper()\n'
                '    elif environment.get("CPM_V1452_MODE"):\n')
WITHOUT_V1453_BRANCH = '    if environment.get("CPM_V1452_MODE"):\n'
FIELD_CLASSES = {"scored": "scored", "w1": "w1", "extrapolation": "extrapolation"}

# The engine's recorded boxes, cpm-core crates/cpm-core/src/matlab_binary64/dim23.rs at private main a0af4c88
# (`boxes`: window_n, long_n, long_len per op; H16,20007 in `recorded_rule`), ported here on purpose by hand.
BOXES = {"sum2": (1200, 4096, 143641), "mean2": (71631, 379, 143641), "sum3": (44, 1936, 4096),
         "mean3": (44, 1936, 4096)}
# The ruled plan (lead m1a27a7be6347a5c): cases and class per part.
PLAN = {"A": (24, "scored"), "B": (24, "scored"), "C": (68, "scored"), "D": (16, "scored"), "E": (400, "scored"),
        "F": (48, "scored"), "G": (24, "scored"), "H": (46, "scored"), "X": (18, "extrapolation"),
        "Z": (40, "scored"), "W1": (16, "w1"), "W2": (12, "extrapolation")}
OTHER_SEED = 7


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def renamed(text):
    for a, b in RENAME:
        text = text.replace(a, b)
    return text


gen = load(HERE / "make_dim23blind.py", "make_dim23blind")
old = load(V1452 / "make_dim2window.py", "make_dim2window")
SMOKE = int((HERE / "SMOKE_SEED").read_text())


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
    """(N outputs, L terms): a 3-D sum(X,2) has rows * pages outputs."""
    if c["op"] in ("sum2", "mean2"):
        return c["rows"] * c["pages"], c["cols"]
    return c["a"] * c["b"], c["c"]


def rule(n, length):
    """H16,20007: S iff L < 2,048 and (N < 16 or N*L < 20,007)."""
    return "S" if length < 2048 and (n < 16 or n * length < 20007) else "B"


def kernel_for(op, n, length):
    """dim23.rs `kernel_for`, by hand: the kernel, or None where the engine refuses."""
    if n == 0 or length <= 1:
        return "S"
    if n == 1:
        return "V" if op in ("sum3", "mean3") else None
    if length <= 1025:
        return "S"
    if rule(n, length) == "S":
        return "S"
    window_n, long_n, long_len = BOXES[op]
    inside = n <= window_n if length < 2048 else (n <= long_n and length <= long_len)
    return "B" if inside else None


def kernel_for_pages(op, rows, length, pages):
    """dim23.rs `kernel_for_pages`, by hand."""
    if pages == 1:
        return kernel_for(op, rows, length)
    if rows * pages == 0 or length <= 1:
        return "S"
    if rows >= 2 and length <= 1025:
        return "S"
    return None


def engine(c):
    if c["op"] in ("sum2", "mean2"):
        return kernel_for_pages(c["op"], c["rows"], c["cols"], c["pages"])
    return kernel_for(c["op"], c["a"] * c["b"], c["c"])


def readings(rows, length, pages):
    """The three readings of H16,20007 for a rows x L x pages sum(X,2) (PROBE_3D_DESIGN.md, lead m1a27a7be6347a5c b):
    per_page (each page a 2-D call: N rows, N*L elements), rows (N rows, elements of the whole array) and rows_pages
    (N rows*pages: the single frozen reading, recorded_rule(rows*pages, L))."""
    s = lambda few: "S" if length < 2048 and few else "B"
    return {"per_page": s(rows < 16 or rows * length < 20007),
            "rows": s(rows < 16 or rows * length * pages < 20007),
            "rows_pages": s(rows * pages < 16 or rows * pages * length < 20007)}


def top_level_names(path):
    out = []
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.FunctionDef):
            out.append(node.name)
        elif isinstance(node, ast.Assign):
            out += [t.id for t in node.targets if isinstance(t, ast.Name)]
    return out


class GeneratorTest(unittest.TestCase):
    def test_key_and_magic(self):
        text = (HERE / "make_dim23blind.py").read_text(encoding="utf-8")
        for key in ("CPMDIM2PROBE01", "CPMV1444", "CPMSUM01", "CPMV1450", "CPMV1447", "CPMV1452"):
            self.assertNotIn(key, text)
        self.assertEqual(gen.MAGIC, b"CPMDIM01")
        self.assertIn('"CPMV1453|%d|%s|%d"', text)
        self.assertEqual(gen.DISTS, ("fz", "an", "cx", "az", "mz"))

    def test_no_float_reductions(self):
        tree = ast.parse((HERE / "make_dim23blind.py").read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Name):
                self.assertNotIn(node.id, ("sum", "fsum"))
            if isinstance(node, ast.Attribute):
                self.assertNotIn(node.attr, ("fsum", "sum", "prod"))
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                for alias in node.names:
                    self.assertIn(alias.name, ("hashlib", "json", "math", "os", "re", "struct", "sys"))

    def test_shared_code_is_v1452s(self):
        """The constructions and helpers V1452 has are byte copies (the seek, the sums, the master writer)."""
        for name in ("fisher_z", "write_master", "s_and_b1024", "bits", "OFFSET_STEP", "SEEK_STEP", "SEEK_LIMIT",
                     "BLOCK", "CHUNK", "MAGIC", "NEG_ZERO"):
            self.assertEqual(source_of(HERE / "make_dim23blind.py", name), source_of(V1452 / "make_dim2window.py", name),
                             name)
        self.assertEqual(gen.MASTER, old.MASTER["probe"])

    def test_same_values_as_v1452_from_the_same_stream(self):
        """Fed the same uniforms, fz, an and cx give V1452's values; with the V1453 key, other values."""
        def fixed(*args):
            count = args[-1]
            return [((i * 2654435761) % 1000003) / 1000003.0 for i in range(count)]
        saved = gen.uniforms, old.uniforms
        try:
            gen.uniforms, old.uniforms = fixed, fixed
            for dist in ("fz", "an", "cx"):
                self.assertEqual(gen.chunk_values(dist, 5, 3, 50), old.chunk_values(dist, dist, "probe", 3, 50))
        finally:
            gen.uniforms, old.uniforms = saved
        for dist in ("fz", "an", "cx"):
            self.assertNotEqual(gen.chunk_values(dist, SMOKE, 0, 50), old.chunk_values(dist, dist, "probe", 0, 50))
        zeros = gen.chunk_values("mz", SMOKE, 0, 4096)
        signs = {struct.pack("<d", v) for v in zeros}
        self.assertEqual(signs, {struct.pack("<d", 0.0), struct.pack("<d", gen.NEG_ZERO)})

    def test_seed_form(self):
        for good in ("0", "1453", str((1 << 63) - 1)):
            self.assertEqual(gen.parse_seed(good), int(good))
        for bad in ("", "01", "-1", "1.0", " 7", "7\n", str(1 << 63), "1e3"):
            with self.assertRaises(SystemExit, msg=bad):
                gen.parse_seed(bad)
        self.assertEqual((HERE / "SMOKE_SEED").read_text(), "%d\n" % SMOKE)

    def test_inputs_match_their_pins(self):
        with tempfile.TemporaryDirectory() as d:
            out = pathlib.Path(d) / "smoke"
            gen.main(["make_dim23blind.py", str(SMOKE), str(out)])
            lines = (HERE / "smoke.sha256").read_text().split("\n")
            self.assertEqual(lines[-1], "")
            want = [ln.split("  ") for ln in lines[:-1]]
            self.assertEqual([n for _, n in want], list(INPUT_FILES))
            self.assertEqual(sorted(p.name for p in out.iterdir()), sorted(INPUT_FILES))
            for digest, name in want:
                self.assertEqual(sha256(out / name), digest, name)
            listed = json.loads((out / "cases.json").read_text())
            self.assertEqual(listed, gen.cases(SMOKE))

    def test_the_seed_moves_the_data_and_the_drawn_shapes_only(self):
        a, b = gen.cases(SMOKE), gen.cases(OTHER_SEED)
        self.assertEqual(len(a), len(b))
        fixed = ("A", "B", "C", "D", "H", "X", "W1", "W2")
        strip = lambda c: {k: v for k, v in c.items() if k not in ("offset", "seek")}
        self.assertEqual([strip(c) for c in a if c["part"] in fixed], [strip(c) for c in b if c["part"] in fixed])
        self.assertNotEqual([n_and_length(c) for c in a if c["part"] in "EFGZ"],
                            [n_and_length(c) for c in b if c["part"] in "EFGZ"])
        self.assertNotEqual(gen.chunk_values("fz", SMOKE, 0, 8), gen.chunk_values("fz", OTHER_SEED, 0, 8))


class SeekTest(unittest.TestCase):
    """Every case that can separate S from B1024 does, on an output that is not all -0, at the first seek that does;
    the others do not seek."""

    @staticmethod
    def independent(terms):
        """S as a running sum; B1024 as the list of 1,024-term block sums (each by index from the block's first
        term), then folded from the first; both strictly left to right."""
        s = terms[0]
        for t in range(1, len(terms)):
            s = s + terms[t]
        blocks = []
        for start in range(0, len(terms), 1024):
            p = terms[start]
            for t in range(start + 1, min(start + 1024, len(terms))):
                p = p + terms[t]
            blocks.append(p)
        b = blocks[0]
        for p in blocks[1:]:
            b = b + p
        return s, b

    def separates(self, case, values, offset):
        n, length = n_and_length(case)
        m = len(values)
        for r in range(n):
            if gen.is_zero_output(case, r):
                continue
            s, b = self.independent([values[(offset + gen.term_index(case, r, t)) % m] for t in range(length)])
            if case["op"].startswith("mean"):
                s, b = s / float(length), b / float(length)
            if struct.pack("<d", s) != struct.pack("<d", b):
                return True
        return False

    def test_term_index_is_column_major(self):
        c = {"op": "sum2", "rows": 3, "cols": 4, "pages": 2, "a": 0, "b": 0, "c": 0}
        seen = sorted(gen.term_index(c, r, t) for r in range(6) for t in range(4))
        self.assertEqual(seen, list(range(24)))
        self.assertEqual(gen.term_index(c, 4, 2), 1 + 3 * 2 + 12)       # row 1, term 2, page 1
        d = {"op": "sum3", "rows": 0, "cols": 0, "pages": 0, "a": 2, "b": 3, "c": 5}
        self.assertEqual(gen.term_index(d, 4, 3), 4 + 6 * 3)

    def test_every_case_separates_at_its_first_seek(self):
        values = {d: gen.master_values(d, SMOKE) for d in gen.DISTS}
        seeks = {}
        for c in gen.cases(SMOKE):
            base = (c["id"] - 1) * gen.OFFSET_STEP
            self.assertEqual(c["offset"], (base + c["seek"] * gen.SEEK_STEP) % gen.MASTER, c["id"])
            if not gen.seeks(c):
                self.assertEqual(c["seek"], 0, c["id"])
                continue
            self.assertTrue(self.separates(c, values[c["dist"]], c["offset"]), c["id"])
            for j in range(c["seek"]):
                self.assertFalse(self.separates(c, values[c["dist"]], (base + j * gen.SEEK_STEP) % gen.MASTER),
                                 (c["id"], j))
            seeks[c["seek"]] = seeks.get(c["seek"], 0) + 1
        self.assertEqual(seeks, {0: 658})

    def test_who_seeks(self):
        for c in gen.cases(SMOKE):
            n, length = n_and_length(c)
            self.assertEqual(gen.seeks(c), length >= 1026 and c["dist"] not in ("az", "mz"), c["id"])

    def test_the_two_formulations_agree(self):
        import random
        rng = random.Random(1453)
        for length in (1, 2, 1023, 1024, 1025, 1026, 2047, 2048, 2049, 5000):
            terms = [rng.uniform(-1, 1) * 2.0 ** rng.randint(-30, 30) for _ in range(length)]
            s, b = gen.s_and_b1024(terms)
            self.assertEqual((struct.pack("<d", s), struct.pack("<d", b)),
                             tuple(struct.pack("<d", x) for x in self.independent(terms)), length)

    def test_a_case_that_never_separates_is_refused(self):
        saved = gen.separates, dict(gen._CASES)
        try:
            gen._CASES.clear()
            gen.separates = lambda case, values: False
            with self.assertRaisesRegex(ValueError, "^case 1 separates S from B1024 at no seek below 64$"):
                gen.cases(SMOKE)
        finally:
            gen.separates = saved[0]
            gen._CASES.clear()
            gen._CASES.update(saved[1])


class CasesTest(unittest.TestCase):
    def test_parts_are_the_plan(self):
        for seed in (SMOKE, OTHER_SEED):
            cases = gen.cases(seed)
            self.assertEqual([c["id"] for c in cases], list(range(1, 737)))
            got = {}
            for c in cases:
                n, cls = got.get(c["part"], (0, c["class"]))
                self.assertEqual(cls, c["class"], c["id"])
                got[c["part"]] = (n + 1, cls)
            self.assertEqual(got, PLAN)

    def test_coverage_is_the_engines(self):
        """A-H, Z and W1 are inside the recorded boxes; X and W2 are refused (lead m1a27a7be6347a5c d)."""
        for seed in (SMOKE, OTHER_SEED):
            for c in gen.cases(seed):
                k = engine(c)
                if c["class"] == "extrapolation":
                    self.assertIsNone(k, c)
                else:
                    self.assertIn(k, ("S", "B"), c)

    def test_the_corrections(self):
        """Correction 1: D's dim-3 cases are a*b 20 and 44, and 10 x 20 x 1,026 is in X. Correction 2: a*b 268 and
        379 at c 2,048 and 3,000 are in H, and X's dim-3 normalise shapes are at c 1,100, 1,500, 2,047."""
        cases = gen.cases(SMOKE)
        d3 = {(c["a"] * c["b"], c["c"]) for c in cases if c["part"] == "D" and c["op"] in ("sum3", "mean3")}
        self.assertEqual(d3, {(20, 1025), (20, 1026), (44, 1025), (44, 1026)})
        x = [(c["op"], c["a"], c["b"], c["c"]) for c in cases if c["part"] == "X" and c["op"] != "sum2"]
        self.assertIn(("sum3", 10, 20, 1026), x)
        self.assertEqual({cc for _, a, b, cc in x if (a, b) in ((1, 268), (1, 379))}, {1100, 1500, 2047})
        h = {(c["a"], c["b"], c["c"]) for c in cases if c["part"] == "H" and c["op"] != "sum2"}
        self.assertLessEqual({(1, 268, 2048), (1, 268, 3000), (1, 379, 2048), (1, 379, 3000)}, h)

    def test_w2_labels_are_the_readings(self):
        """Each W2 label names the readings it separates; at least half of W2 separates the frozen reading from
        another; every pair of readings is separated somewhere; the four 1-row cases ask the vector-path
        question."""
        w2 = [c for c in gen.cases(SMOKE) if c["part"] == "W2"]
        separating, pairs = 0, set()
        for c in w2:
            r = readings(c["rows"], c["cols"], c["pages"])
            if c["rows"] == 1:
                self.assertEqual(c["separates"], "vector-path")
                continue
            kinds = {}
            for name, k in r.items():
                kinds.setdefault(k, []).append(name)
            if len(kinds) == 1:
                self.assertEqual(c["separates"], "none")
                continue
            alone = [names for names in kinds.values() if len(names) == 1][0][0]
            rest = sorted(n for names in kinds.values() for n in names if n != alone)
            self.assertEqual(c["separates"], "%s|%s" % (alone, ",".join(rest)), c)
            separating += 1
            pairs |= {tuple(sorted((alone, other))) for other in rest}
        self.assertGreaterEqual(separating * 2, len(w2))
        self.assertEqual(pairs, {("per_page", "rows"), ("per_page", "rows_pages"), ("rows", "rows_pages")})
        self.assertEqual(sum(1 for c in w2 if c["rows"] == 1), 4)

    def test_w1_is_the_ruled_region(self):
        for c in gen.cases(SMOKE):
            if c["part"] == "W1":
                self.assertTrue(c["cols"] <= 1025 and 2 <= c["pages"] <= 6 and c["rows"] >= 2, c)
            if c["part"] == "W2":
                self.assertTrue(1026 <= c["cols"] <= 2047 and 2 <= c["pages"] <= 6, c)
            if c["part"] not in ("W1", "W2") and c["op"] in ("sum2", "mean2"):
                self.assertEqual(c["pages"], 1, c)

    def test_long_dim2_lengths(self):
        for seed in (SMOKE, OTHER_SEED):
            lengths = sorted({c["cols"] for c in gen.cases(seed) if c["part"] == "F"})
            self.assertEqual(len(lengths), 8)
            self.assertFalse(set(lengths) & {2048, 2049, 4096, 35778, 71631, 88999, 89000, 89001, 143641})
            self.assertTrue(all(2050 <= length <= 143640 for length in lengths))
            self.assertEqual(len([x for x in lengths if 88997 <= x <= 88998]), 1)
            self.assertEqual(len([x for x in lengths if 89002 <= x <= 89003]), 1)

    def test_budget(self):
        """Lead m1a27a7be6347a5c c: the whole kit within ~1.5 G elements per repetition."""
        for seed in (SMOKE, OTHER_SEED):
            total = 0
            for c in gen.cases(seed):
                n, length = n_and_length(c)
                total += n * length
            self.assertLessEqual(total, 1500000000, seed)

    def test_every_case(self):
        for c in gen.cases(SMOKE):
            n, length = n_and_length(c)
            self.assertEqual(c["words"], n)
            self.assertTrue(0 <= c["offset"] < gen.MASTER)
            self.assertIn(c["op"], ("sum2", "mean2", "sum3", "mean3"))
            self.assertIn(c["dist"], gen.DISTS)
            self.assertTrue(n >= 1 and length >= 2, c)
            if c["op"] in ("sum2", "mean2"):
                self.assertEqual((c["a"], c["b"], c["c"]), (0, 0, 0))
            else:
                self.assertEqual((c["rows"], c["cols"], c["pages"]), (0, 0, 0))
            self.assertEqual(c["separates"] != "-", c["part"] == "W2")
            if c["zero_mod"]:
                self.assertEqual(c["part"], "Z")
                self.assertLess(c["zero_rem"], c["zero_mod"])

    def test_z_covers_the_signed_zero_rule(self):
        z = [c for c in gen.cases(SMOKE) if c["part"] == "Z"]
        r3 = [c for c in z if c["family"] == "R3-zero-outputs"]
        self.assertEqual(len(r3), 12)
        for c in r3:
            n, length = n_and_length(c)
            self.assertTrue(16 <= n <= 19 and 1026 <= length and n * length <= 20000, c)
        self.assertEqual({c["dist"] for c in z}, {"fz", "az", "mz"})
        self.assertEqual({c["op"] for c in z if c["dist"] == "az"}, {"sum2", "mean2", "sum3", "mean3"})


class CountsTest(unittest.TestCase):
    def test_runner_counts_match_the_generator(self):
        for name in ("run_v1453.m", "run_v1453_clean.m"):
            text = (HERE / name).read_text()
            m = re.findall(r"expected=(\d+); if strcmp\(mode,'smoke'\); expected=(\d+); end", text)
            self.assertEqual(m, [(str(len(gen.cases(SMOKE))), str(len(gen.cases(SMOKE))))], name)

    def test_pair_gate_counts_match_the_generator(self):
        pg = load(HERE / "pair_gate.py", "v1453_pair_gate")
        with tempfile.TemporaryDirectory() as d:
            (pathlib.Path(d) / "run_v1453_clean.m").write_text("")
            with mock.patch.dict(os.environ):
                for mode in ("holdout", "smoke"):
                    os.environ["CPM_V1453_MODE"] = mode
                    version, config = pg.this_suite(pathlib.Path(d))
                    self.assertEqual((version, config["cases"]), ("v1453", len(gen.cases(SMOKE))))
                    self.assertEqual(config["field_classes"], FIELD_CLASSES)
                os.environ["CPM_V1453_MODE"] = "probe"
                with self.assertRaises(pg.ve.GateError):
                    pg.this_suite(pathlib.Path(d))


class SuiteTest(unittest.TestCase):
    def test_exactly_the_suite_files(self):
        names = sorted(p.name for p in HERE.iterdir() if p.name != "__pycache__")
        self.assertIn(names, (sorted(SUITE_FILES), sorted(SUITE_FILES + (DISCLOSED,))))

    def test_harness_equals_v1452_after_rename(self):
        """Every V1452 suite file is either copied (equal to V1452's after RENAME and the declared lines) or a
        listed exception; the 11 gate files are therefore byte copies."""
        v1452_suite = sorted(p.name for p in V1452.iterdir() if p.name != "__pycache__")
        self.assertEqual(sorted(set(COPIES) | V1452_NOT_COPIED), v1452_suite)
        self.assertEqual(set(SUITE_FILES), {new for new, _ in COPIES.values()} | NOT_COPIES)
        for name, (new, changes) in COPIES.items():
            text = renamed((V1452 / name).read_text(encoding="utf-8"))
            for a, b in changes:
                self.assertEqual(text.count(a), 1, (name, a))
                text = text.replace(a, b)
            self.assertEqual(text, (HERE / new).read_text(encoding="utf-8"), new)
        for name in GATE_FILES:
            self.assertTrue(filecmp.cmp(HERE / name, V1452 / name, shallow=False), name)

    def test_the_rename_check_bites(self):
        text = renamed((V1452 / "run_v1452.m").read_text())
        for a, b in RUN_LINES:
            text = text.replace(a, b)
        self.assertEqual(text, (HERE / "run_v1453.m").read_text())
        self.assertNotEqual(text.replace("capture_v1453(input,out,rep)", "capture_v1453(input, out,rep)", 1),
                            (HERE / "run_v1453.m").read_text())
        self.assertNotIn("1452", (HERE / "run_v1453.m").read_text())

    def test_pair_gate_only_adds_to_v1452(self):
        """V1452's gate, plus: the v1453 suite entry and mode (inserts), CPM_V1453_MODE beside V1452's in
        ENVIRONMENT, and check_provenance's V1453 branch ahead of V1452's. Compared on the code lines."""
        def code(path):
            return [ln for ln in path.read_text().split("\n") if not ln.lstrip().startswith("#")]
        a, b = code(V1452 / "pair_gate.py"), code(HERE / "pair_gate.py")
        ops = [op for op in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes() if op[0] != "equal"]
        self.assertEqual({op[0] for op in ops}, {"insert", "replace"})
        replaced = [(a[i1:i2], b[j1:j2]) for tag, i1, i2, j1, j2 in ops if tag != "insert"]
        self.assertEqual(len(replaced), 2)
        (was,), (now,) = replaced[0]
        self.assertEqual(now, was.replace('"CPM_V1452_MODE", ', '"CPM_V1452_MODE", "CPM_V1453_MODE", '))
        self.assertNotEqual(now, was)
        (was,), now = replaced[1]
        self.assertEqual(was, '    if environment.get("CPM_V1452_MODE"):')
        self.assertEqual(now, V1453_BRANCH.rstrip("\n").split("\n"))
        inserted = [ln for tag, i1, i2, j1, j2 in ops if tag == "insert" for ln in b[j1:j2]]
        self.assertEqual(inserted, [
            '    "v1453": {"cases": 736, "results": ("words_{}.bin", "fields_{}.csv", "status_{}.tsv"),',
            '              "status": "case\\tstatus\\terror_id_hex\\terror_text_hex\\twarning_id_hex\\twarning_text_hex\\tconsole_hex",',
            '              "field_classes": {"scored": "scored", "w1": "w1", "extrapolation": "extrapolation"}},',
            '    if found[0] == "v1453":',
            '        mode = os.environ.get("CPM_V1453_MODE")',
            '        require(mode in ("holdout", "smoke"), "missing V1453 mode")',
            '        config["cases"] = 736'])
        self.assertEqual((HERE / "pair_gate.py").read_text().count(V1453_BRANCH), 1)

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

    def test_pair_gate_accepts_v1453_provenance(self):
        pg = load(HERE / "pair_gate.py", "v1453_pair_gate_provenance")
        for runner in ("run_v1453.m", "run_v1453_clean.m"):
            self.assertIn("prov=struct('classification',['V1453_DIM23_FIRSTBLIND_',upper(mode)]",
                          (HERE / runner).read_text())
        for mode in ("smoke", "holdout"):
            self.provenance_case(pg, "CPM_V1453_MODE", mode, 736, "V1453_DIM23_FIRSTBLIND_" + mode.upper())
            for _, wrong in SUITE_BRANCHES[1:]:
                with self.assertRaises(pg.ve.GateError):
                    self.provenance_case(pg, "CPM_V1453_MODE", mode, 736, wrong + mode.upper())

    def test_every_suite_branch(self):
        pg = load(HERE / "pair_gate.py", "v1453_pair_gate_branches")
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
            if var != "CPM_V1453_MODE":
                with self.assertRaises(pg.ve.GateError):
                    self.provenance_case(pg, var, "smoke", 5, "V1453_DIM23_FIRSTBLIND_SMOKE")
        for name in pg.SUITES:
            self.assertTrue(name in ("v1427", "v1428") or "CPM_%s_MODE" % name.upper() in dict(SUITE_BRANCHES), name)

    def fabricated_run(self, mode, gate_source, misfile=None):
        """The workflow's four gate steps on a fabricated V1453 job (V1452's test, carried over): begin-clean and
        begin-probed in process (only `lscpu` is stubbed), then reopen and finish as the workflow runs them. The
        MATLAB outputs are synthetic, one word per returned case, each field named for its case's class."""
        lscpu = ("Architecture:   x86_64\nCPU(s):   4\nVendor ID:   AuthenticAMD\n"
                 "Model name:   AMD EPYC 7763 64-Core Processor\nCPU MHz:   2445.405\n")
        flags = ["-I", "-B"] + ["-O"] * sys.flags.optimize

        def fake_run(argv, **kw):
            self.assertEqual(argv, ["lscpu"])
            return subprocess.CompletedProcess(argv, 0, stdout=lscpu, stderr="")

        env = {"CPM_V1453_MODE": mode, "GITHUB_RUN_ID": "7", "GITHUB_SHA": "c0ffee", "GITHUB_RUN_ATTEMPT": "1"}

        def gate(suite, *args):
            return subprocess.run([sys.executable, *flags, "pair_gate.py", *map(str, args)], cwd=suite,
                                  capture_output=True, text=True, env=dict(os.environ, **env))

        def receipt(pg, role, pid, start):
            census = [["flag", f, "1" if f in ("-singleCompThread", "-batch") else "0"] for f in pg.ve.CENSUS_FLAGS]
            seen = "1" if role == "probed" else "0"
            rows = [["receipt", "v1"], ["role", role],
                    ["stat", f"{pid} (MATLAB) S " + " ".join(["0"] * 18 + [str(start)] + ["0"] * 5)],
                    ["release", pg.RELEASE], ["cmdline", "OK"], ["argc", "9"], *census, ["other", "6"],
                    ["probe_dirs", seen], ["probe_on_path", seen], ["loaded_m", "run_v1453_clean" if role == "clean"
                    else "run_v1453"], ["loaded_m", "capture_v1453"]]
            if role == "probed":
                rows += [["loaded_m", "effective_warmup"], ["loaded_mex", "mkl_probe"], ["mapped_mex", "mkl_probe.mexa64"]]
            return "".join("\t".join(r) + "\n" for r in rows + [["receipt_end"]])

        def provenance(pg, cases, probed):
            value = {key: "synthetic" for key in pg.PROVENANCE}
            value.update(classification="V1453_DIM23_FIRSTBLIND_" + mode.upper(), V12="SEALED", release=pg.RELEASE,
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
                    status.append("2\terror\t%s\t%s\t-\t-\t-" % (b"v1453:x".hex(), b"synthetic".hex()))
                    continue
                status.append("%d\treturned\t-\t-\t-\t-\t-" % c["id"])
                fields.append("%d,%s,1,1,double,8" % (c["id"], "scored" if c["id"] == misfile else c["class"]))
                words += struct.pack("<d", c["id"] / 7)
            for rep in (1, 2):
                (folder / f"status_{rep}.tsv").write_text("\n".join(status) + "\n")
                (folder / f"fields_{rep}.csv").write_text("\n".join(fields) + "\n")
                (folder / f"words_{rep}.bin").write_bytes(words)

        def ticks(record_path):
            record = json.loads(record_path.read_text())
            return int(float(record["uptime"]) * record["clock_ticks"])

        listed = gen.cases(SMOKE)
        tmp = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        with mock.patch.dict(os.environ, env):
            suite, root, sealed = tmp / "suite", tmp / "matlab", tmp / "sealed"
            suite.mkdir()
            for name in SUITE_FILES:
                shutil.copyfile(HERE / name, suite / name)
            (suite / "pair_gate.py").write_text(gate_source)
            pg = load(suite / "pair_gate.py", "v1453_pair_gate_run_%s_%d" % (mode, id(gate_source)))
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
        """finish prints PAIR_MATCH NO_OBSERVED_WORD_EFFECT; then a word changed in both probed repetitions is
        refused as WORD_EFFECT_OBSERVED, and a field filed under another class is refused."""
        for mode in ("smoke", "holdout"):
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

    def test_finish_refuses_a_misfiled_class(self):
        """An extrapolation case's field filed as `scored` (in both runs alike) is refused."""
        first_x = [c["id"] for c in gen.cases(SMOKE) if c["class"] == "extrapolation"][0]
        done, gate, suite, out, listed = self.fabricated_run("smoke", (HERE / "pair_gate.py").read_text(), first_x)
        self.assertEqual(done.returncode, 1)
        self.assertIn("fields_1.csv field classes", done.stderr)
        self.assertFalse((out / "side_effects.txt").exists())

    def test_finish_refuses_without_the_v1453_branch(self):
        """Mutation check: with the V1453 branch dropped from check_provenance, the same run ends in V1447 smoke run
        49450187081's exact refusal and leaves no verdict."""
        source = (HERE / "pair_gate.py").read_text()
        self.assertEqual(source.count(V1453_BRANCH), 1)
        mutant = source.replace(V1453_BRANCH, WITHOUT_V1453_BRANCH)
        for mode in ("smoke", "holdout"):
            done, gate, suite, out, listed = self.fabricated_run(mode, mutant)
            self.assertEqual((done.returncode, done.stdout, done.stderr),
                             (1, "", "PAIR_REFUSED: 'NoneType' object has no attribute 'upper'\n"), mode)
            self.assertFalse((out / "side_effects.txt").exists())

    def test_capture_matches_the_generator(self):
        text = (HERE / "capture_v1453.m").read_text()
        self.assertIn("'%s'" % gen.MAGIC.decode(), text)
        self.assertIn("for d={%s}" % ",".join("'%s'" % d for d in gen.DISTS), text)
        self.assertEqual(set(re.findall(r"case '(\w+)'; y=", text)), {"sum2", "mean2", "sum3", "mean3"})
        self.assertEqual(re.findall(r"\bput\(files,n,(q\.\w+),", text), ["q.class"])
        self.assertIn("assert(any(strcmp(q.class,{%s})));" % ",".join("'%s'" % k for k in FIELD_CLASSES), text)
        self.assertIn("if q.pages>1; dims=[q.rows,q.cols,q.pages]; else; dims=[q.rows,q.cols]; end", text)
        self.assertNotIn("1452", text)
        self.assertEqual({c["class"] for c in gen.cases(SMOKE)}, set(FIELD_CLASSES))

    def test_capture_is_v1452s_where_it_can_be(self):
        """The capture keeps V1452's call, record, put-format and status code; the declared differences are the
        build (pages), the class assertion, the field name, the reshape of a 3-D result and the log line."""
        for name in ("call", "record", "vmhwm", "hextext", "op"):
            ours = re.search(r"\nfunction [^\n]*\b%s\(.*?\nend\n" % name, (HERE / "capture_v1453.m").read_text(), re.S)
            theirs = re.search(r"\nfunction [^\n]*\b%s\(.*?\nend\n" % name, (V1452 / "capture_v1452.m").read_text(), re.S)
            self.assertEqual(ours.group(0), renamed(theirs.group(0)), name)


    def test_capture_checks_the_exact_shape(self):
        """Lead review m1a27b03d2fd7698 (e): before any word is written, a returned result must have the case's exact
        size, else the case records the error v1453:shape and no words; put() then writes rows x pages (sum2, mean2)
        or a x b (sum3, mean3), which the scorer checks field by field."""
        text = (HERE / "capture_v1453.m").read_text()
        check = ("    [state,eid,emsg,wid,wmsg,console,vals]=call(@() op(q.op,X),1);\n"
                 "    if strcmp(state,'returned') && ~isequal(size(vals{1}),expected_size(q))\n"
                 "        state='error'; eid='v1453:shape';\n"
                 "        emsg=sprintf('size [%s], not [%s]',num2str(size(vals{1})),num2str(expected_size(q)));\n"
                 "    end\n"
                 "    record(files,n,state,eid,emsg,wid,wmsg,console);\n"
                 "    if strcmp(state,'returned')\n")
        self.assertEqual(text.count(check), 1)
        self.assertLess(text.index(check), text.index("put(files,n,q.class,vals{1});"))
        body = re.search(r"\nfunction s=expected_size\(q\)\n.*?\nend\n", text, re.S).group(0)
        self.assertIn("        if q.pages>1; s=[q.rows,1,q.pages]; else; s=[q.rows,1]; end\n", body)
        self.assertIn("    case {'sum3','mean3'}; s=[q.a,q.b];\n", body)
        self.assertIn("v=reshape(v,size(v,1),[]);", text)

        def written(c):  # MATLAB's size, then put()'s reshape(v,size(v,1),[])
            if c["op"] in ("sum2", "mean2"):
                size = (c["rows"], 1, c["pages"]) if c["pages"] > 1 else (c["rows"], 1)
            else:
                size = (c["a"], c["b"])
            n = 1
            for d in size:
                n *= d
            return size[0], n // size[0]

        for seed in (SMOKE, 1):
            for c in gen.cases(seed):
                want = (c["rows"], c["pages"]) if c["op"] in ("sum2", "mean2") else (c["a"], c["b"])
                self.assertEqual(written(c), want, c["id"])
                self.assertEqual(want[0] * want[1], c["words"], c["id"])

    def test_no_lowest_numbered_replica_rule(self):
        """Lead review m1a27b03d2fd7698 (f): the matrix comment no longer names V1452's replica rule, and the README
        states the draw states and the per-OS rule the scorer applies."""
        for _, name, _, _ in WF_PAIRS:
            text = (WORKFLOWS / name).read_text()
            self.assertNotIn("lowest-numbered", text, name)
            self.assertEqual(text.count(REPLICA_RULE_V1453), 1, name)
        readme = (HERE / "README.md").read_text()
        gate = readme[readme.index("## Gate, draws and cost"):readme.index("## Kit (")]
        for phrase in ("**LOST:**", "A draw with no artifact is also LOST", "more than 3 draws in all are LOST",
                       "each of ubuntu-22.04 and ubuntu-24.04 needs at least one", "by OS × CPU model",
                       '"Clean run, two original', '"Reject CPUs outside the approved AMD 7763 or 9V45 pool"'):
            self.assertIn(phrase, gate)


class WorkflowTest(unittest.TestCase):
    """V1452's pair, renamed, with the declared lines, and only pins and counts besides."""

    def test_twins(self):
        """After the disclosure commit (README, "After the freeze") the seed line carries the seed and the suite
        lists hold holdout.sha256 after hash_loaded.py; both are read back to the pre-disclosure form here."""
        disclosed = (HERE / DISCLOSED).exists()
        files = SUITE_FILES + ((DISCLOSED,) if disclosed else ())
        for v1452_name, v1453_name, mode, own in WF_PAIRS:
            text = renamed((WORKFLOWS / v1452_name).read_text())
            for a, b in own:
                self.assertEqual(text.count(a), 1, (v1453_name, a))
                text = text.replace(a, b)
            got = []
            for ln in (WORKFLOWS / v1453_name).read_text().split("\n"):
                if disclosed and ln.startswith('  CPM_V1453_SEED: "'):
                    self.assertRegex(ln, r'^  CPM_V1453_SEED: "(0|[1-9][0-9]{0,18})"$')
                    ln = '  CPM_V1453_SEED: ""'
                if disclosed and "sha256sum README.md" in ln:
                    self.assertEqual(ln.count(" hash_loaded.py holdout.sha256 "), 1, v1453_name)
                    ln = ln.replace(" hash_loaded.py holdout.sha256 ", " hash_loaded.py ")
                got.append(ln)
            want = [ln for ln in text.split("\n") if not PIN.match(ln)]
            unpinned = [ln for ln in got if not PIN.match(ln)]
            self.assertEqual(len(unpinned), len(want), v1453_name)
            for w, g in zip(want, unpinned):
                if w == g:
                    continue
                if COUNT.match(w) and COUNT.match(g) and COUNT.match(w).group(1) == COUNT.match(g).group(1):
                    continue
                self.fail("%s differs outside the rename, the declared lines, pins and counts:\n- %s\n+ %s" % (v1453_name, w, g))
            pins, counts = [], []
            for line in got:
                m = PIN.match(line)
                if m:
                    pins.append((m.group(2), m.group(1)))
                m = COUNT.match(line)
                if m:
                    counts.append((m.group(1) or "", int(m.group(2))))
            self.assertEqual(sorted(pins), sorted((n, sha256(HERE / n)) for n in files), v1453_name)
            self.assertEqual(sorted(counts), [("", len(files)), ("/input", len(INPUT_FILES))], v1453_name)
            self.assertIn("  CPM_V1453_MODE: %s" % mode, got)
            self.assertNotRegex("\n".join(ln for ln in got if not PIN.match(ln)),
                                r"1452|1450|1447|1444|sum89k|dim2probe|dim2-probe|dim2switch|dim2-switch|dim2 switch|dim2window|dim2-window")

    def test_draws(self):
        for _, v1453_name, mode, _ in WF_PAIRS:
            text = (WORKFLOWS / v1453_name).read_text()
            draws = re.findall(r"replica: \[([\d, ]+)\]", text)
            self.assertEqual(draws, [", ".join(str(i) for i in range(1, (41 if mode == "holdout" else 13)))], v1453_name)
            self.assertIn("os: [ubuntu-22.04, ubuntu-24.04]", text)
        smoke = (WORKFLOWS / "matlab-r2026b-v1453-dim23-firstblind-smoke.yml").read_text()
        self.assertIn("# Synthetic smoke: 12 draws per OS", smoke)

    def test_the_holdout_waits_for_the_disclosure(self):
        """Before the freeze: no seed and no holdout pins, so a holdout job stops at exit 88 before MATLAB. After:
        both, together (the lead's disclosure commit)."""
        text = (WORKFLOWS / "matlab-r2026b-v1453-dim23-firstblind.yml").read_text()
        seed = re.findall(r'^  CPM_V1453_SEED: "(.*)"$', text, re.M)
        self.assertEqual(len(seed), 1)
        self.assertEqual(seed[0] != "", (HERE / DISCLOSED).exists())
        if seed[0]:
            self.assertNotEqual(int(seed[0]), SMOKE)
        self.assertLess(text.index("exit 88"), text.index("setup-matlab"))


if __name__ == "__main__":
    unittest.main()
