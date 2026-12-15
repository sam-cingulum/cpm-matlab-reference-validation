"""V1449 dim1 probe kit tests (stdlib only; nothing is dispatched).

  python3 -I -B test_v1449_kit.py      and      python3 -I -B -O test_v1449_kit.py

Design a-aeac609ef078, lead rulings m1a277a1d52c970e and m1a277aeb2dfe64a. The generator draws Kit A's edge
value under a new key (its constants and formula are compared with kit_a_inputs.py) and no Kit A, V1444 or V1447
key appears in it; the inputs match their pins; the case table is the design's (with change 3's n values, change
4's Part F, change 5's sum(X,1) and change 7's smoke); every mask is exact in MATLAB's double arithmetic; the
smoke reaches every branch the probe uses and carries its largest array; the runners' and the gate's counts match
the generator. V1447 lessons (change 6): pair_gate.py's check_provenance has a V1449 branch and every suite's
branch is listed and tested; `pair_gate.py finish` runs end to end on a fabricated V1449 tree in both modes; the
per-case job-log line carries VmHWM and nothing new reaches a record file. The two workflows differ from V1447's
pair only in folder, suite, generator, pins and counts, and the 11 gate files are cmp-identical to V1444's.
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
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
ONLINE = HERE.parent
REPO = ONLINE.parent
V1444 = ONLINE / "v1444_sum89k"
V1447 = ONLINE / "v1447_dim2_probe"
KIT_A = ONLINE / "v1441_kit_a"
WORKFLOWS = REPO / ".github" / "workflows"

GATE_FILES = ("capture_entry.m", "check_effective_mkl.m", "clean_entry.m", "effective_warmup.m", "hash_loaded.py",
              "mkl_probe.c", "run_receipt.m", "verify_effective.py", "wrapper_static.sh", "wrapper_target.c",
              "wrapper_target.py")
SUITE_FILES = GATE_FILES + ("README.md", "capture_v1449.m", "inputs.sha256", "make_dim1probe.py", "pair_gate.py",
                            "run_v1449.m", "run_v1449_clean.m", "smoke.sha256", "test_v1449_kit.py")
INPUT_FILES = ("p_ka.bin", "p_kc.bin", "cases.json")

# Every difference between a V1447 workflow and its V1449 twin, as (category, V1447 text, V1449 text, occurrences
# in the V1447 file), applied in order. After these, the only lines that may still differ are the PINS lines and
# the two file-count lines, and the tests check those against the files themselves.
FOLDER = "Cingulum_Yale_MATLAB_Online/v1447_dim2_probe"
COMMON_SUBST = (
    ("folder", FOLDER, "Cingulum_Yale_MATLAB_Online/v1449_dim1_probe", None),
    ("suite", "CPM_V1447_MODE", "CPM_V1449_MODE", None),
    ("suite", "run_v1447_clean", "run_v1449_clean", None),
    ("suite", "run_v1447", "run_v1449", None),
    ("suite", "capture_v1447.m", "capture_v1449.m", None),
    ("suite", "test_v1447_kit.py", "test_v1449_kit.py", None),
    ("suite", '"V1447 rejected unapproved CPU $model"', '"V1449 rejected unapproved CPU $model"', 1),
    ("generator", "make_dim2probe.py", "make_dim1probe.py", None),
    ("generator", "p_fz.bin p_an.bin p_cx.bin p_az.bin cases.json", "p_ka.bin p_kc.bin cases.json", 1),
)
PAIRS = (
    ("matlab-r2026b-v1447-dim2-probe.yml", "matlab-r2026b-v1449-dim1-probe.yml", "probe", (
        ("suite", 'name: "MATLAB R2026b V1447 dim2 probe, sum and mean along dimension 2 and 3, record only, one thread, effective MKL gate B"',
         'name: "MATLAB R2026b V1449 dim1 probe, dim-1 sums of k x n matrices, gather and nanmean, record only, one thread, effective MKL gate B"', 1),
        ("suite", "# Design V1447 (a-49a0fd4003e7 section 4, lead rulings m1a2775ce476c4f0): 40 draws per OS, one shard.",
         "# Design V1449 (a-aeac609ef078 section 3, lead rulings m1a277aeb2dfe64a): 40 draws per OS, one shard.", 1),
        ("suite", "name: v1447-dim2-probe-effective-", "name: v1449-dim1-probe-effective-", 1),
    )),
    ("matlab-r2026b-v1447-dim2-probe-smoke.yml", "matlab-r2026b-v1449-dim1-probe-smoke.yml", "smoke", (
        ("suite", 'name: "MATLAB R2026b V1447 dim2 probe synthetic smoke (smoke seeds, not the probe), one thread, effective MKL gate B"',
         'name: "MATLAB R2026b V1449 dim1 probe synthetic smoke (smoke seeds, not the probe), one thread, effective MKL gate B"', 1),
        ("suite", "name: v1447-dim2-probe-smoke-effective-", "name: v1449-dim1-probe-smoke-effective-", 1),
    )),
)
PIN = re.compile(r"^ {10}([0-9a-f]{64})  (\S+)$")
COUNT = re.compile(r'^ {10}test "\$\(find "\$d(/input)?" -mindepth 1 \| wc -l\)" -eq (\d+)$')

# The runners: V1447's, with these changes only.
RUNNER_SUBST = (
    ("function run_v1447_clean()", "function run_v1449_clean()"),
    ("function run_v1447()", "function run_v1449()"),
    ("% The clean run (Sam, 30 Nov 2026): run_v1447.m of", "% The clean run (Sam, 30 Nov 2026): run_v1449.m of"),
    ("% V1447 dim2 probe: only original MATLAB built-ins (sum, mean) are executed here.",
     "% V1449 dim1 probe: only original MATLAB built-ins (sum, nanmean) are executed here."),
    ("% Every MATLAB function V1447 calls,", "% Every MATLAB function V1449 calls,"),
    ("for fn={'sum','mean','reshape','mod','typecast','zeros','ind2sub','jsondecode','fileread','fread','evalc','lastwarn'}",
     "for fn={'sum','nanmean','reshape','mod','floor','find','nnz','typecast','zeros','jsondecode','fileread','fread','evalc','lastwarn','regexp'}"),
    ("for fn={'capture_v1447'}", "for fn={'capture_v1449'}"),
    ("mode=getenv('CPM_V1447_MODE');", "mode=getenv('CPM_V1449_MODE');"),
    ("expected=417; if strcmp(mode,'smoke'); expected=29; end", "expected=725; if strcmp(mode,'smoke'); expected=23; end"),
    ("assert(capture_v1447(input,out,rep)==expected);", "assert(capture_v1449(input,out,rep)==expected);"),
    ("prov=struct('classification',['V1447_DIM2_PROBE_',upper(mode)],", "prov=struct('classification',['V1449_DIM1_PROBE_',upper(mode)],"),
    ("probe_dir=fullfile(tempdir,'v1447_effective_mkl_probe');", "probe_dir=fullfile(tempdir,'v1449_effective_mkl_probe');"),
)
# Every suite that sets a mode, with the classification its check_provenance branch expects (change 6).
SUITE_BRANCHES = (("CPM_V1449_MODE", "V1449_DIM1_PROBE_"), ("CPM_V1447_MODE", "V1447_DIM2_PROBE_"),
                  ("CPM_V1444_MODE", "V1444_SUM89K_"), ("CPM_V1443_MODE", "V1443_KIT_C_"),
                  ("CPM_V1433_MODE", "V1433_DIRECT_CPM_CV_"))
SINGLE_OPS = ("sum1", "sum1d", "gsum", "gsuml", "xsum")


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


gen = load(HERE / "make_dim1probe.py", "make_dim1probe")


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


class GeneratorTest(unittest.TestCase):
    def test_kit_a_constants_and_formula(self):
        """Kit A's constants are copied unchanged, and the value is Kit A's write_cohort expression."""
        for name in ("NETWORKS", "SQRT3", "NOISE_K", "NOISE_MID"):
            self.assertEqual(source_of(HERE / "make_dim1probe.py", name), source_of(KIT_A / "kit_a_inputs.py", name), name)
        kit_a = source_of(KIT_A / "kit_a_inputs.py", "write_cohort")
        self.assertIn("vals = [b + l * sv[f] + NOISE_K * (h0 + h1 + h2 + h3 - NOISE_MID)", kit_a)
        self.assertIn("out.append(b + l * s + NOISE_K * (h0 + h1 + h2 + h3 - NOISE_MID))",
                      source_of(HERE / "make_dim1probe.py", "ka_chunk"))
        self.assertIn("return [(u[4 * i] + u[4 * i + 1] + u[4 * i + 2] + u[4 * i + 3] - 2.0) * SQRT3 for i in range(count)]",
                      source_of(KIT_A / "kit_a_inputs.py", "normals"))
        self.assertIn("s = (g[4] + g[5] + g[6] + g[7] - 2.0) * SQRT3", source_of(HERE / "make_dim1probe.py", "ka_chunk"))

    def test_no_other_kits_key(self):
        text = (HERE / "make_dim1probe.py").read_text(encoding="utf-8")
        for key in ("CPMV1444", "CPMSUM01", "CPMDIM2PROBE", "CPMDIM01", "cpm-scale/"):
            self.assertNotIn(key, text)
        self.assertEqual(gen.MAGIC, b"CPMDIM11")
        self.assertIn('"CPMDIM1PROBE01|%s|%s|%d"', text)
        self.assertIn('"CPMDIM1PROBE01|noise|%s|%d"', text)

    def test_no_float_reductions(self):
        tree = ast.parse((HERE / "make_dim1probe.py").read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Name):
                self.assertNotIn(node.id, ("sum", "fsum"))
            if isinstance(node, ast.Attribute):
                self.assertNotIn(node.attr, ("fsum", "sum", "prod"))

    def test_kc_is_ka_less_the_centre(self):
        ka, kc = gen.ka_chunk("smoke", 3, 500), gen.master("kc", "smoke")[3 * gen.CHUNK:3 * gen.CHUNK + 500]
        self.assertEqual(kc, [v - 0.125 for v in ka])
        self.assertEqual(gen.CENTRE, 0.125)
        self.assertNotEqual(gen.ka_chunk("smoke", 0, 50), gen.ka_chunk("probe", 0, 50))

    def test_inputs_match_their_pins(self):
        with tempfile.TemporaryDirectory() as d:
            for mode, pins in (("probe", "inputs.sha256"), ("smoke", "smoke.sha256")):
                out = pathlib.Path(d) / mode
                gen.main(["make_dim1probe.py", mode, str(out)])
                lines = (HERE / pins).read_text().split("\n")
                self.assertEqual(lines[-1], "")
                want = [ln.split("  ") for ln in lines[:-1]]
                self.assertEqual([n for _, n in want], list(INPUT_FILES))
                self.assertEqual(sorted(p.name for p in out.iterdir()), sorted(INPUT_FILES))
                for digest, name in want:
                    self.assertEqual(sha256(out / name), digest, "%s %s" % (mode, name))


class CasesTest(unittest.TestCase):
    # (part, family, op, dist): (cases, words)
    PROBE = {("A", "a1", "sum1", "ka"): (216, 39896), ("A", "a1", "sum1", "kc"): (216, 39896),
             ("B", "b1", "sum1", "ka"): (180, 41049), ("C", "c1", "sum1", "ka"): (48, 7737),
             ("D", "d1z", "sum1", "ka"): (9, 5709), ("E", "eg", "gsum", "ka"): (4, 2000),
             ("E", "eg", "xsum", "ka"): (4, 2000), ("E", "ed", "sum1d", "ka"): (2, 1000),
             ("E", "eg", "gsuml", "ka"): (2, 1000), ("F", "f1", "nanmeanf", "ka"): (20, 80),
             ("F", "f1", "nanmeanf", "kc"): (20, 80), ("F", "fc", "ccpm", "ka"): (2, 2),
             ("F", "fc", "ccpm", "kc"): (2, 2)}

    def tally(self, cases):
        out = {}
        for c in cases:
            k = (c["part"], c["family"], c["op"], c["dist"])
            n, w = out.get(k, (0, 0))
            out[k] = (n + 1, w + c["words"])
        return out

    def test_probe_table_is_the_design(self):
        cases = gen.cases("probe")
        self.assertEqual(len(cases), 725)
        self.assertEqual(self.tally(cases), self.PROBE)
        words = 0
        for c in cases:
            words += c["words"]
        self.assertEqual(words, 140451)

    def test_lead_grid(self):
        """Change 3: part A has the 20 n of the first ruling and 34, 40, 48, 63, 65, 80, 96, at all 8 k; part C
        keeps n = 29 and adds 23. Change 4: part F's nanmean at every k of A, B and C. Change 5: sum(X,1) beside
        sum(X) at two shapes."""
        first = {1, 2, 3, 4, 8, 16, 29, 30, 31, 32, 33, 64, 99, 100, 101, 128, 333, 667, 1080, 1800}
        cases = gen.cases("probe")
        a = {(c["k"], c["n"], c["dist"]) for c in cases if c["part"] == "A"}
        self.assertEqual(a, {(k, n, d) for k in (4071, 4095, 4096, 4097, 4098, 4100, 4138, 4139)
                             for n in first | {34, 40, 48, 63, 65, 80, 96} for d in ("ka", "kc")})
        self.assertEqual({c["n"] for c in cases if c["part"] == "B"}, first)
        self.assertEqual({c["n"] for c in cases if c["part"] == "C"},
                         {1, 2, 3, 4, 8, 16, 23, 29, 30, 32, 33, 64, 100, 101, 333, 1800})
        every_k = {c["k"] for c in cases if c["part"] in "ABC"}
        self.assertEqual(len(every_k), 20)
        for d in ("ka", "kc"):
            self.assertEqual({c["k"] for c in cases if c["op"] == "nanmeanf" and c["dist"] == d}, every_k)
        self.assertEqual({(c["k"], c["n"]) for c in cases if c["op"] == "sum1d"}, {(4097, 100), (9733, 900)})
        self.assertEqual({(c["k"], c["mask_true"]) for c in cases if c["op"] == "ccpm"},
                         {(35778, 11926), (71631, 23877)})

    def test_every_case(self):
        for mode in ("probe", "smoke"):
            cases = gen.cases(mode)
            self.assertEqual([c["id"] for c in cases], list(range(1, len(cases) + 1)))
            for c in cases:
                self.assertEqual(c["class"], "record_only")
                self.assertEqual(c["scope"], "bridge" if c["k"] == 88999 else "in_scope")
                self.assertTrue(0 <= c["offset"] < gen.MASTER[mode])
                self.assertIn(c["dist"], gen.DISTS)
                self.assertTrue(4071 <= c["k"] < gen.MASTER[mode] and 1 <= c["n"] <= 1800)
                if c["op"] in ("sum1", "sum1d"):
                    self.assertEqual((c["parent_rows"], c["mask_true"], c["words"]), (0, 0, c["n"]))
                elif c["op"] == "ccpm":
                    self.assertEqual((c["n"], c["words"], c["parent_rows"]), (1, 1, c["k"]))
                    self.assertTrue(0 < c["mask_true"] < c["k"])
                else:
                    self.assertEqual((c["parent_rows"], c["mask_true"]), (gen.parent_rows(c["k"]), c["k"]))
                    self.assertEqual(c["words"], c["n"])
                if c["zero_mod"]:
                    self.assertTrue(c["op"] == "sum1" and 0 <= c["zero_rem"] < c["zero_mod"])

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

    def test_smoke_reaches_every_branch_the_probe_uses(self):
        def branches(cases):
            """capture_v1449.m's branches: the op, its build path, the -0 assignment, and each distribution."""
            return {c["op"] for c in cases} | {bool(c["zero_mod"]) for c in cases} | {c["dist"] for c in cases}
        self.assertLessEqual(branches(gen.cases("probe")), branches(gen.cases("smoke")))
        self.assertEqual(len(branches(gen.cases("probe"))), 11)

    def test_smoke_is_the_lead_list(self):
        """Change 7: the 18 cases of the design, one Part F nanmean case and one n = 48 case, including the
        largest array; plus one case each for sum(X,1), cCPM's sum(sum(c .* m)) and the logical gather, so the
        smoke reaches every op the probe uses."""
        smoke = gen.cases("smoke")
        self.assertEqual(len(smoke), 23)
        key = [(c["op"], c["dist"], c["k"], c["n"], bool(c["zero_mod"])) for c in smoke]
        design = [("sum1", "ka", k, n, False) for k in (4096, 4097, 12289, 88999) for n in (2, 100, 1800)]
        design += [("sum1", "kc", 4097, n, False) for n in (2, 100, 1800)]
        design += [("sum1", "ka", 4097, 100, True), ("gsum", "ka", 4097, 100, False), ("xsum", "ka", 4097, 100, False)]
        self.assertEqual(key[:18], design)
        self.assertEqual(key[18:20], [("nanmeanf", "ka", 71631, 4, False), ("sum1", "ka", 4097, 48, False)])
        self.assertEqual(key[20:], [("sum1d", "ka", 4097, 100, False), ("ccpm", "kc", 35778, 1, False),
                                    ("gsuml", "ka", 4097, 100, False)])

        def size(c):
            return c["k"] * c["n"] if c["op"] in ("sum1", "sum1d", "xsum") else c["parent_rows"] * c["n"]
        biggest = max(gen.cases("probe"), key=size)
        self.assertEqual((biggest["op"], biggest["k"], biggest["n"]), ("sum1", 88999, 1800))
        self.assertIn(("sum1", "ka", 88999, 1800, False), key)


class CountsTest(unittest.TestCase):
    def test_runner_counts_match_the_generator(self):
        for name in ("run_v1449.m", "run_v1449_clean.m"):
            text = (HERE / name).read_text()
            m = re.findall(r"expected=(\d+); if strcmp\(mode,'smoke'\); expected=(\d+); end", text)
            self.assertEqual(m, [(str(len(gen.cases("probe"))), str(len(gen.cases("smoke"))))], name)

    def test_pair_gate_counts_match_the_generator(self):
        pg = load(HERE / "pair_gate.py", "v1449_pair_gate")
        with tempfile.TemporaryDirectory() as d:
            (pathlib.Path(d) / "run_v1449_clean.m").write_text("")
            saved = os.environ.get("CPM_V1449_MODE")
            try:
                for mode in ("probe", "smoke"):
                    os.environ["CPM_V1449_MODE"] = mode
                    version, config = pg.this_suite(pathlib.Path(d))
                    self.assertEqual((version, config["cases"]), ("v1449", len(gen.cases(mode))))
                    self.assertEqual(config["field_classes"], {"record_only": "record_only"})
            finally:
                if saved is None:
                    os.environ.pop("CPM_V1449_MODE", None)
                else:
                    os.environ["CPM_V1449_MODE"] = saved


class SuiteTest(unittest.TestCase):
    def test_exactly_the_suite_files(self):
        self.assertEqual(sorted(p.name for p in HERE.iterdir() if p.name != "__pycache__"), sorted(SUITE_FILES))

    def test_gate_files_are_cmp_identical_to_v1444(self):
        for name in GATE_FILES:
            self.assertTrue(filecmp.cmp(HERE / name, V1444 / name, shallow=False), name)

    def test_pair_gate_only_adds_to_v1444(self):
        """V1444's gate, plus: the v1449 suite entry and mode (inserts), CPM_V1449_MODE beside V1447's in
        ENVIRONMENT, and check_provenance's branches for V1449 and V1447 (pull 34's fix) ahead of V1444's."""
        a = (V1444 / "pair_gate.py").read_text().split("\n")
        b = (HERE / "pair_gate.py").read_text().split("\n")
        import difflib
        ops = [op for op in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes() if op[0] != "equal"]
        self.assertEqual({op[0] for op in ops}, {"insert", "replace"})
        replaced = [(a[i1:i2], b[j1:j2]) for tag, i1, i2, j1, j2 in ops if tag != "insert"]
        self.assertEqual(len(replaced), 2)
        (was,), (now,) = replaced[0]
        self.assertEqual(now, was.replace('"CPM_V1444_MODE", ', '"CPM_V1444_MODE", "CPM_V1447_MODE", "CPM_V1449_MODE", '))
        self.assertNotEqual(now, was)
        (was,), now = replaced[1]
        self.assertEqual(was, '    if environment.get("CPM_V1444_MODE"):')
        self.assertEqual([ln for ln in now if not ln.lstrip().startswith("#")], [
            '    if environment.get("CPM_V1449_MODE"):',
            '        expected["classification"] = "V1449_DIM1_PROBE_" + environment["CPM_V1449_MODE"].upper()',
            '    elif environment.get("CPM_V1447_MODE"):',
            '        expected["classification"] = "V1447_DIM2_PROBE_" + environment["CPM_V1447_MODE"].upper()',
            '    elif environment.get("CPM_V1444_MODE"):'])
        inserted = [ln for tag, i1, i2, j1, j2 in ops if tag == "insert" for ln in b[j1:j2]]
        self.assertTrue(all("v1449" in ln.lower() or "v1447" in ln.lower() or ln.strip().startswith(("#", '"status"', '"field_classes"', "require(", "config[", "mode ="))
                            or ln.strip() == "" for ln in inserted), inserted)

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

    def test_pair_gate_accepts_v1449_provenance(self):
        """check_provenance on fabricated V1449 provenance: the classification run_v1449*.m write is accepted,
        any other suite's is refused (the V1447 smoke-run-49450187081 defect)."""
        pg = load(HERE / "pair_gate.py", "v1449_pair_gate_provenance")
        for runner in ("run_v1449.m", "run_v1449_clean.m"):
            self.assertIn("prov=struct('classification',['V1449_DIM1_PROBE_',upper(mode)]", (HERE / runner).read_text())
        for mode in ("smoke", "probe"):
            cases = len(gen.cases(mode))
            self.provenance_case(pg, "CPM_V1449_MODE", mode, cases, "V1449_DIM1_PROBE_" + mode.upper())
            for _, wrong in SUITE_BRANCHES[1:]:
                with self.assertRaises(pg.ve.GateError):
                    self.provenance_case(pg, "CPM_V1449_MODE", mode, cases, wrong + mode.upper())

    def test_every_suite_branch(self):
        """Change 6: every suite that sets a mode has its own check_provenance branch, in SUITE_BRANCHES' order,
        and each suite's job reaches only its own branch: its classification passes and V1449's is refused. A
        V1449 job (only CPM_V1449_MODE set) reaches the first branch."""
        pg = load(HERE / "pair_gate.py", "v1449_pair_gate_branches")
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
            if var != "CPM_V1449_MODE":
                with self.assertRaises(pg.ve.GateError):
                    self.provenance_case(pg, var, "smoke", 5, "V1449_DIM1_PROBE_SMOKE")
        for name, config in pg.SUITES.items():
            self.assertTrue(name in ("v1427", "v1428") or "CPM_%s_MODE" % name.upper() in dict(SUITE_BRANCHES), name)

    def test_finish_end_to_end_on_a_fabricated_run(self):
        """Lead m1a277a7b3489c4e: real data must not be the first thing to drive `finish`. The workflow's four gate
        steps, run on a fabricated V1449 job in both modes: begin-clean and begin-probed in process (only `lscpu`
        is stubbed, as the runner's CPU is not this machine's), then reopen and finish as the workflow runs them
        (`python3 -I pair_gate.py ...`). The seal is real: begin-probed seals out_clean/ and reopen restores it.
        The MATLAB outputs are synthetic, one word per returned case, in the formats of smoke run 49450187081.
        finish must print PAIR_MATCH NO_OBSERVED_WORD_EFFECT; after it, a word changed in both probed
        repetitions must be refused as WORD_EFFECT_OBSERVED."""
        import shutil
        import struct
        import subprocess
        from unittest import mock
        lscpu = ("Architecture:   x86_64\nCPU(s):   4\nVendor ID:   AuthenticAMD\n"
                 "Model name:   AMD EPYC 7763 64-Core Processor\nCPU MHz:   2445.405\n")
        flags = ["-I", "-B"] + ["-O"] * sys.flags.optimize

        def fake_run(argv, **kw):
            self.assertEqual(argv, ["lscpu"])
            return subprocess.CompletedProcess(argv, 0, stdout=lscpu, stderr="")

        def gate(suite, *args):
            return subprocess.run([sys.executable, *flags, "pair_gate.py", *map(str, args)], cwd=suite,
                                  capture_output=True, text=True)

        def receipt(role, pid, start):
            census = [["flag", f, "1" if f in ("-singleCompThread", "-batch") else "0"] for f in pg.ve.CENSUS_FLAGS]
            seen = "1" if role == "probed" else "0"
            rows = [["receipt", "v1"], ["role", role],
                    ["stat", f"{pid} (MATLAB) S " + " ".join(["0"] * 18 + [str(start)] + ["0"] * 5)],
                    ["release", pg.RELEASE], ["cmdline", "OK"], ["argc", "9"], *census, ["other", "6"],
                    ["probe_dirs", seen], ["probe_on_path", seen], ["loaded_m", "run_v1449_clean" if role == "clean"
                    else "run_v1449"], ["loaded_m", "capture_v1449"]]
            if role == "probed":
                rows += [["loaded_m", "effective_warmup"], ["loaded_mex", "mkl_probe"], ["mapped_mex", "mkl_probe.mexa64"]]
            return "".join("\t".join(r) + "\n" for r in rows + [["receipt_end"]])

        def provenance(mode, cases, probed):
            value = {key: "synthetic" for key in pg.PROVENANCE}
            value.update(classification="V1449_DIM1_PROBE_" + mode.upper(), V12="SEALED", release=pg.RELEASE,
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
                    status.append("2\terror\t%s\t%s\t-\t-\t-" % (b"v1449:x".hex(), b"synthetic".hex()))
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

        pg = load(HERE / "pair_gate.py", "v1449_pair_gate_finish")
        for mode in ("smoke", "probe"):
            listed = gen.cases(mode)
            env = {"CPM_V1449_MODE": mode, "GITHUB_RUN_ID": "7", "GITHUB_SHA": "c0ffee", "GITHUB_RUN_ATTEMPT": "1"}
            with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, env):
                tmp = pathlib.Path(tmp)
                suite, root, sealed = tmp / "suite", tmp / "matlab", tmp / "sealed"
                suite.mkdir()
                for name in SUITE_FILES:
                    shutil.copyfile(HERE / name, suite / name)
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
                    (clean / "provenance.json").write_text(provenance(mode, len(listed), False))
                    (clean / "run_receipt.tsv").write_text(receipt("clean", 101, ticks(suite / "out_pair" / "clean_begin.json")))
                    results(clean, listed)
                    pg.begin_probed(suite, root, "ubuntu-24.04", "1", sealed)
                self.assertFalse(clean.exists())
                self.assertEqual(os.stat(sealed).st_mode & 0o777, 0)
                with (out / "original_cpu.txt").open("a") as f:
                    f.write("MATLAB entry maxNumCompThreads=1\n")
                (out / "provenance.json").write_text(provenance(mode, len(listed), True))
                (out / "run_receipt.tsv").write_text(receipt("probed", 202, ticks(suite / "out_pair" / "probed_begin.json")))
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
                done = gate(suite, "finish", ".")
                self.assertEqual((done.returncode, done.stdout, done.stderr),
                                 (0, "PAIR_MATCH NO_OBSERVED_WORD_EFFECT\n", ""), mode)
                self.assertEqual((out / "side_effects.txt").read_text(), "NO_OBSERVED_WORD_EFFECT\n")
                receipt_json = json.loads((suite / "out_pair" / "clean_receipt.json").read_text())
                self.assertEqual((receipt_json["cases"], receipt_json["cpu_model"]),
                                 (len(listed), "AMD EPYC 7763 64-Core Processor"))
                # The same tree with one probed word changed in both repetitions: refused, and no verdict left.
                for rep in (1, 2):
                    data = bytearray((out / f"words_{rep}.bin").read_bytes())
                    data[0] ^= 1
                    (out / f"words_{rep}.bin").write_bytes(bytes(data))
                done = gate(suite, "finish", ".")
                self.assertEqual(done.returncode, 1)
                self.assertIn("PAIR_REFUSED: WORD_EFFECT_OBSERVED: words_1.bin differs", done.stderr)
                self.assertFalse((out / "side_effects.txt").exists())

    def test_runners_are_v1447s_with_the_listed_changes(self):
        for v1447, v1449 in (("run_v1447.m", "run_v1449.m"), ("run_v1447_clean.m", "run_v1449_clean.m")):
            text = (V1447 / v1447).read_text()
            for a, b in RUNNER_SUBST:
                text = text.replace(a, b)
            self.assertEqual(text, (HERE / v1449).read_text(), v1449)

    def test_capture_matches_the_generator(self):
        text = (HERE / "capture_v1449.m").read_text()
        self.assertIn("'%s'" % gen.MAGIC.decode(), text)
        self.assertIn("for d={%s}" % ",".join("'%s'" % d for d in gen.DISTS), text)
        ops = set(re.findall(r"case '(\w+)'; y=", text)) | set(re.findall(r"case '(\w+)'\n", text))
        self.assertEqual(ops, {c["op"] for c in gen.cases("probe")})
        self.assertEqual(re.findall(r"put\(files,n,'(\w+)'", text), ["record_only"])
        self.assertIn("typecast(uint64(0x8000000000000000),'double')", text)
        # the mask is the generator's rule, and the calls are the MATLAB expressions the design names
        self.assertIn("mk=(floor((p+1)*t/rows)-floor(p*t/rows))==1;", text)
        for call in ("y=sum(A);", "y=sum(A,1);", "y=sum(A(find(mk),:));", "y=sum(A(mk,:),1);",
                     "y(i)=nanmean(A(mk,i));", "y=sum(sum(A .* mk));"):
            self.assertIn(call, text)

    def test_vmhwm_reaches_the_job_log_only(self):
        """Lead m1a277a7b3489c4e: VmHWM is appended to the per-case job-log line and reaches no record file. Every
        write to a file handle is one of the six of 529cf092 (three opens, two headers, status, words, fields),
        unchanged; vmhwm() opens /proc/self/status read-only and is called only from the stdout fprintf."""
        text = (HERE / "capture_v1449.m").read_text()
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
                         ["fprintf('V1449 rep %d case %d %s %s k=%d n=%d: build %.2f s, total %.2f s, VmHWM %s\\n',"
                          "rep,n,q.op,q.family,q.k,q.n,t1,toc(t0),vmhwm());"])
        body = text.split("function s=vmhwm()\n")[1].split("\nend\n")[0]
        self.assertNotIn("files", body)
        self.assertEqual(re.findall(r"\b(fwrite|fprintf)\b", body), [])

class WorkflowTest(unittest.TestCase):
    """Lead condition (b): V1444's pair, changed only in folder, suite, generator, pins and counts."""

    def test_twins(self):
        for v1444_name, v1449_name, mode, own in PAIRS:
            text = (WORKFLOWS / v1444_name).read_text()
            for category, a, b, times in COMMON_SUBST + own:
                self.assertIn(category, ("folder", "suite", "generator"))
                found = text.count(a)
                self.assertTrue(found >= 1 if times is None else found == times, (v1449_name, a, found))
                text = text.replace(a, b)
            got = (WORKFLOWS / v1449_name).read_text().split("\n")
            want = [ln for ln in text.split("\n") if not PIN.match(ln)]
            unpinned = [ln for ln in got if not PIN.match(ln)]
            self.assertEqual(len(unpinned), len(want), v1449_name)
            pins, counts = [], []
            for w, g in zip(want, unpinned):
                if w == g:
                    continue
                if COUNT.match(w) and COUNT.match(g) and COUNT.match(w).group(1) == COUNT.match(g).group(1):
                    continue
                self.fail("%s differs outside folder/suite/generator/pins/counts:\n- %s\n+ %s" % (v1449_name, w, g))
            for line in got:
                m = PIN.match(line)
                if m:
                    pins.append((m.group(2), m.group(1)))
                m = COUNT.match(line)
                if m:
                    counts.append((m.group(1) or "", int(m.group(2))))
            self.assertEqual(sorted(pins), sorted((n, sha256(HERE / n)) for n in SUITE_FILES), v1449_name)
            self.assertEqual(sorted(counts), [("", len(SUITE_FILES)), ("/input", len(INPUT_FILES))], v1449_name)
            self.assertIn("  CPM_V1449_MODE: %s" % mode, got)
            self.assertNotRegex("\n".join(ln for ln in got if not PIN.match(ln)), r"1444|sum89k")


if __name__ == "__main__":
    unittest.main()
