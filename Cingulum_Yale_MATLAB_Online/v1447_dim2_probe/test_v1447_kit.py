"""V1447 dim2 probe kit tests (stdlib only; nothing is dispatched).

  python3 -I -B test_v1447_kit.py      and      python3 -I -B -O test_v1447_kit.py

Lead rulings m1a2775ce476c4f0: item 1 (the generator is a new file whose four constructions are byte copies of
make_v1444p.py's, and no V1444 key appears in it) and condition (b) (the two V1447 workflows differ from V1444's
pair only in folder, suite, generator, pins and counts, and the 11 gate files are cmp-identical to V1444's). Also:
the inputs match their pins, the case table matches the design, the smoke reaches every branch the probe uses, and
the runners' and the gate's counts match the generator (the lesson of V1444 smoke 1).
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
WORKFLOWS = REPO / ".github" / "workflows"

GATE_FILES = ("capture_entry.m", "check_effective_mkl.m", "clean_entry.m", "effective_warmup.m", "hash_loaded.py",
              "mkl_probe.c", "run_receipt.m", "verify_effective.py", "wrapper_static.sh", "wrapper_target.c",
              "wrapper_target.py")
SUITE_FILES = GATE_FILES + ("README.md", "capture_v1447.m", "inputs.sha256", "make_dim2probe.py", "pair_gate.py",
                            "run_v1447.m", "run_v1447_clean.m", "smoke.sha256", "test_v1447_kit.py")
INPUT_FILES = ("p_fz.bin", "p_an.bin", "p_cx.bin", "p_az.bin", "cases.json")

# Condition (b). Every difference between a V1444 workflow and its V1447 twin, as (category, V1444 text, V1447
# text, occurrences in the V1444 file), applied in order. After these, the only lines that may still differ are
# the PINS lines and the two file-count lines, and the tests check those against the files themselves.
FOLDER = "Cingulum_Yale_MATLAB_Online/v1444_sum89k"
COMMON_SUBST = (
    ("folder", FOLDER, "Cingulum_Yale_MATLAB_Online/v1447_dim2_probe", None),
    ("suite", "CPM_V1444_MODE", "CPM_V1447_MODE", None),
    ("suite", "run_v1444_clean", "run_v1447_clean", None),
    ("suite", "run_v1444", "run_v1447", None),
    ("suite", "capture_v1444.m", "capture_v1447.m", None),
    ("suite", " smoke.sha256 verify_effective.py", " smoke.sha256 test_v1447_kit.py verify_effective.py", 1),
    ("suite", '"V1444 rejected unapproved CPU $model"', '"V1447 rejected unapproved CPU $model"', 1),
    ("suite", 'test "$CPM_V1447_MODE" = holdout || pins=smoke.sha256', 'test "$CPM_V1447_MODE" = probe || pins=smoke.sha256', 1),
    ("generator", "make_v1444p.py", "make_dim2probe.py", None),
    ("generator", "p_fz.bin p_an.bin p_hm.bin p_cx.bin p_nz.bin p_az.bin cases.json",
     "p_fz.bin p_an.bin p_cx.bin p_az.bin cases.json", 1),
)
PAIRS = (
    ("matlab-r2026b-v1444-sum89k-effective-mkl.yml", "matlab-r2026b-v1447-dim2-probe.yml", "probe", (
        ("suite", 'name: "MATLAB R2026b V1444 sum89k, sum and mean of 89,000 or more terms, holdout, one thread, effective MKL gate B"',
         'name: "MATLAB R2026b V1447 dim2 probe, sum and mean along dimension 2 and 3, record only, one thread, effective MKL gate B"', 1),
        ("suite", "  CPM_V1447_MODE: holdout", "  CPM_V1447_MODE: probe", 1),
        ("suite", "# Design V1444 section 2.5 (lead approval m1a276d61f94caea): 40 draws per OS, one shard.",
         "# Design V1447 (a-49a0fd4003e7 section 4, lead rulings m1a2775ce476c4f0): 40 draws per OS, one shard.", 1),
        ("suite", "name: v1444-sum89k-effective-", "name: v1447-dim2-probe-effective-", 1),
    )),
    ("matlab-r2026b-v1444-sum89k-smoke.yml", "matlab-r2026b-v1447-dim2-probe-smoke.yml", "smoke", (
        ("suite", 'name: "MATLAB R2026b V1444 sum89k synthetic smoke (smoke seeds, not the holdout), one thread, effective MKL gate B"',
         'name: "MATLAB R2026b V1447 dim2 probe synthetic smoke (smoke seeds, not the probe), one thread, effective MKL gate B"', 1),
        ("suite", "name: v1444-sum89k-smoke-effective-", "name: v1447-dim2-probe-smoke-effective-", 1),
    )),
)
PIN = re.compile(r"^ {10}([0-9a-f]{64})  (\S+)$")
COUNT = re.compile(r'^ {10}test "\$\(find "\$d(/input)?" -mindepth 1 \| wc -l\)" -eq (\d+)$')

# The runners: V1444's, with these changes only.
RUNNER_SUBST = (
    ("function run_v1444_clean()", "function run_v1447_clean()"),
    ("function run_v1444()", "function run_v1447()"),
    ("% The clean run (Sam, 30 Nov 2026): run_v1444.m of", "% The clean run (Sam, 30 Nov 2026): run_v1447.m of"),
    ("% V1444 sum89k: only original MATLAB built-ins (sum, mean, nanmean) are executed here.",
     "% V1447 dim2 probe: only original MATLAB built-ins (sum, mean) are executed here."),
    ("% Every MATLAB function V1444 calls,", "% Every MATLAB function V1447 calls,"),
    ("for fn={'sum','mean','nanmean','reshape','transpose','jsondecode','fileread','fread','typecast','evalc','lastwarn'}",
     "for fn={'sum','mean','reshape','mod','typecast','zeros','ind2sub','jsondecode','fileread','fread','evalc','lastwarn'}"),
    ("for fn={'capture_v1444'}", "for fn={'capture_v1447'}"),
    ("mode=getenv('CPM_V1444_MODE');", "mode=getenv('CPM_V1447_MODE');"),
    ("assert(any(strcmp(mode,{'holdout','smoke'})));", "assert(any(strcmp(mode,{'probe','smoke'})));"),
    ("expected=417; if strcmp(mode,'smoke'); expected=35; end", "expected=417; if strcmp(mode,'smoke'); expected=29; end"),
    ("assert(capture_v1444(input,out,rep)==expected);", "assert(capture_v1447(input,out,rep)==expected);"),
    ("prov=struct('classification',['V1444_SUM89K_',upper(mode)],", "prov=struct('classification',['V1447_DIM2_PROBE_',upper(mode)],"),
    ("probe_dir=fullfile(tempdir,'v1444_effective_mkl_probe');", "probe_dir=fullfile(tempdir,'v1447_effective_mkl_probe');"),
)


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


gen = load(HERE / "make_dim2probe.py", "make_dim2probe")
old = load(V1444 / "make_v1444p.py", "make_v1444p")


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


class GeneratorTest(unittest.TestCase):
    def test_constructions_are_byte_copies_of_v1444(self):
        for name in ("fisher_z", "chunk_values", "write_master", "NEG_ZERO", "CHUNK"):
            self.assertEqual(source_of(HERE / "make_dim2probe.py", name), source_of(V1444 / "make_v1444p.py", name), name)
        self.assertEqual(source_of(HERE / "make_dim2probe.py", "uniforms"),
                         source_of(V1444 / "make_v1444p.py", "uniforms").replace('"CPMV1444P01|', '"CPMDIM2PROBE01|'))
        nz_block = ('    if dist == "nz":\n        for a, b in negzero_runs(m):\n            for i in range(a - 1, b):\n'
                    '                out[i] = NEG_ZERO\n')
        v1444_master = source_of(V1444 / "make_v1444p.py", "master")
        self.assertEqual(v1444_master.count(nz_block), 1)
        self.assertEqual(source_of(HERE / "make_dim2probe.py", "master"), v1444_master.replace(nz_block, ""))
        self.assertEqual(gen.DISTS, ("fz", "an", "cx", "az"))

    def test_no_v1444_key(self):
        text = (HERE / "make_dim2probe.py").read_text(encoding="utf-8")
        self.assertNotIn("CPMV1444", text)
        self.assertNotIn("CPMSUM01", text)
        self.assertEqual(gen.MAGIC, b"CPMDIM01")
        self.assertIn('"CPMDIM2PROBE01|%s|%s|%d"', text)

    def test_no_float_reductions(self):
        tree = ast.parse((HERE / "make_dim2probe.py").read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Name):
                self.assertNotIn(node.id, ("sum", "fsum"))
            if isinstance(node, ast.Attribute):
                self.assertNotIn(node.attr, ("fsum", "sum", "prod"))

    def test_same_values_as_v1444_from_the_same_stream(self):
        """Fed V1444's uniforms, the new constructions give V1444's values; with their own key, other values."""
        saved = gen.uniforms
        try:
            gen.uniforms = old.uniforms
            for dist in ("fz", "an", "cx"):
                self.assertEqual(gen.chunk_values(dist, "k", "m", 3, 50), old.chunk_values(dist, "k", "m", 3, 50))
        finally:
            gen.uniforms = saved
        for dist in ("fz", "an", "cx"):
            self.assertNotEqual(gen.chunk_values(dist, dist, "smoke", 0, 50), old.chunk_values(dist, dist, "smoke", 0, 50))
        self.assertEqual(gen.master("az", "smoke"), [old.NEG_ZERO] * gen.MASTER["smoke"])

    def test_inputs_match_their_pins(self):
        with tempfile.TemporaryDirectory() as d:
            for mode, pins in (("probe", "inputs.sha256"), ("smoke", "smoke.sha256")):
                out = pathlib.Path(d) / mode
                gen.main(["make_dim2probe.py", mode, str(out)])
                lines = (HERE / pins).read_text().split("\n")
                self.assertEqual(lines[-1], "")
                want = [ln.split("  ") for ln in lines[:-1]]
                self.assertEqual([n for _, n in want], list(INPUT_FILES))
                self.assertEqual(sorted(p.name for p in out.iterdir()), sorted(INPUT_FILES))
                for digest, name in want:
                    self.assertEqual(sha256(out / name), digest, "%s %s" % (mode, name))


class CasesTest(unittest.TestCase):
    PROBE = {("A", "d2s", "fz"): (98, 22960), ("A", "d2s", "an"): (42, 5950), ("A", "d2s", "cx"): (42, 5950),
             ("A", "d2m", "fz"): (28, 5334), ("A", "d2z", "fz"): (84, 10892), ("B", "ccpm", "fz"): (12, 644454),
             ("C", "d3", "fz"): (100, 39180), ("C", "nbr", "fz"): (5, 430937), ("D", "gD", "fz"): (6, 9596)}

    def tally(self, cases):
        out = {}
        for c in cases:
            k = (c["part"], c["family"], c["dist"])
            n, w = out.get(k, (0, 0))
            out[k] = (n + 1, w + c["words"])
        return out

    def test_probe_table_is_the_design(self):
        cases = gen.cases("probe")
        self.assertEqual(len(cases), 417)
        self.assertEqual(self.tally(cases), self.PROBE)
        words = 0
        for c in cases:
            words += c["words"]
        self.assertEqual(words, 1175253)

    def test_every_case(self):
        for mode in ("probe", "smoke"):
            cases = gen.cases(mode)
            self.assertEqual([c["id"] for c in cases], list(range(1, len(cases) + 1)))
            for c in cases:
                n, length = n_and_length(c)
                self.assertEqual(c["class"], "record_only")
                self.assertEqual(c["words"], n)
                self.assertEqual(c["scope"], "out_of_scope" if c["part"] == "D" else "in_scope")
                self.assertTrue(0 <= c["offset"] < gen.MASTER[mode])
                self.assertIn(c["dist"], gen.DISTS)
                self.assertIn(c["op"], ("sum2", "mean2", "sum3", "mean3"))
                self.assertTrue(n >= 2 and length >= 380)
                if c["zero_mod"]:
                    self.assertTrue(0 <= c["zero_rem"] < c["zero_mod"])
                # no row repeats a master position: t -> (offset + r + n*t) mod M has period M / gcd(n, M)
                self.assertGreaterEqual(gen.MASTER[mode] // math.gcd(n, gen.MASTER[mode]), length, c["id"])

    def test_part_d_is_the_only_out_of_scope_part(self):
        cases = gen.cases("probe")
        self.assertEqual({c["id"] for c in cases if c["scope"] == "out_of_scope"},
                         {c["id"] for c in cases if c["part"] == "D"})
        self.assertTrue(all(c["rows"] > 379 for c in cases if c["part"] == "D"))

    def test_smoke_reaches_every_branch_the_probe_uses(self):
        def branches(cases):
            """capture_v1447.m's branches: the op, and the build path (dimension, -0 assignment or not)."""
            return {c["op"] for c in cases} | {(c["op"][-1], bool(c["zero_mod"])) for c in cases}
        self.assertLessEqual(branches(gen.cases("probe")), branches(gen.cases("smoke")))
        self.assertEqual(len(branches(gen.cases("probe"))), 8)
        probe = gen.cases("probe")
        biggest = max(probe, key=lambda c: n_and_length(c)[0] * n_and_length(c)[1])
        big3 = max((c for c in probe if c["op"].endswith("3")), key=lambda c: c["a"] * c["b"] * c["c"])
        shapes = {(c["op"], n_and_length(c)) for c in gen.cases("smoke")}
        self.assertIn((biggest["op"], n_and_length(biggest)), shapes)
        self.assertIn((big3["op"], n_and_length(big3)), shapes)


class CountsTest(unittest.TestCase):
    def test_runner_counts_match_the_generator(self):
        for name in ("run_v1447.m", "run_v1447_clean.m"):
            text = (HERE / name).read_text()
            m = re.findall(r"expected=(\d+); if strcmp\(mode,'smoke'\); expected=(\d+); end", text)
            self.assertEqual(m, [(str(len(gen.cases("probe"))), str(len(gen.cases("smoke"))))], name)

    def test_pair_gate_counts_match_the_generator(self):
        pg = load(HERE / "pair_gate.py", "v1447_pair_gate")
        with tempfile.TemporaryDirectory() as d:
            (pathlib.Path(d) / "run_v1447_clean.m").write_text("")
            saved = os.environ.get("CPM_V1447_MODE")
            try:
                for mode in ("probe", "smoke"):
                    os.environ["CPM_V1447_MODE"] = mode
                    version, config = pg.this_suite(pathlib.Path(d))
                    self.assertEqual((version, config["cases"]), ("v1447", len(gen.cases(mode))))
                    self.assertEqual(config["field_classes"], {"record_only": "record_only"})
            finally:
                if saved is None:
                    os.environ.pop("CPM_V1447_MODE", None)
                else:
                    os.environ["CPM_V1447_MODE"] = saved


class SuiteTest(unittest.TestCase):
    def test_exactly_the_suite_files(self):
        self.assertEqual(sorted(p.name for p in HERE.iterdir() if p.name != "__pycache__"), sorted(SUITE_FILES))

    def test_gate_files_are_cmp_identical_to_v1444(self):
        for name in GATE_FILES:
            self.assertTrue(filecmp.cmp(HERE / name, V1444 / name, shallow=False), name)

    def test_pair_gate_only_adds_to_v1444(self):
        a = (V1444 / "pair_gate.py").read_text().split("\n")
        b = (HERE / "pair_gate.py").read_text().split("\n")
        import difflib
        ops = [op for op in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes() if op[0] != "equal"]
        replaced = [(a[i1:i2], b[j1:j2]) for tag, i1, i2, j1, j2 in ops if tag != "insert"]
        self.assertEqual(len(replaced), 2)
        (was,), (now,) = replaced[0]
        self.assertEqual(now, was.replace('"CPM_V1444_MODE", ', '"CPM_V1444_MODE", "CPM_V1447_MODE", '))
        self.assertNotEqual(now, was)
        # V1447 smoke run 49450187081: check_provenance had no V1447 branch, so every approved job was refused
        # ('NoneType' object has no attribute 'upper'). The one other change puts V1447's branch first.
        (was,), now = replaced[1]
        self.assertEqual(was, '    if environment.get("CPM_V1444_MODE"):')
        self.assertEqual(now, ['    if environment.get("CPM_V1447_MODE"):',
                               '        expected["classification"] = "V1447_DIM2_PROBE_" + environment["CPM_V1447_MODE"].upper()',
                               '    elif environment.get("CPM_V1444_MODE"):'])

    def test_pair_gate_accepts_v1447_provenance(self):
        """check_provenance on fabricated V1447 provenance: the classification run_v1447*.m write is accepted,
        any other suite's is refused (the smoke-run-49450187081 defect)."""
        import tempfile
        pg = load(HERE / "pair_gate.py", "v1447_pair_gate_provenance")
        for runner in ("run_v1447.m", "run_v1447_clean.m"):
            self.assertIn("prov=struct('classification',['V1447_DIM2_PROBE_',upper(mode)]", (HERE / runner).read_text())
        lscpu = "Model name: AMD EPYC 7763 64-Core Processor\nCPU MHz: 2445.4\n"
        for mode, cases in (("smoke", 29), ("probe", 417)):
            env = {key: None for key in pg.ENVIRONMENT}
            env.update(GITHUB_RUN_ID="7", GITHUB_SHA="c0ffee", GITHUB_RUN_ATTEMPT="1", CPM_V1447_MODE=mode)
            record = {"environment": env, "job_os": "ubuntu-24.04", "cpu": pg.stable_cpu(lscpu)}
            clean = {key: "same" for key in pg.PROVENANCE}
            clean.update(release=pg.RELEASE, cases=cases, initial_threads=1, final_threads=1, run_id="7",
                         public_commit="c0ffee", run_attempt="1", job_os="ubuntu-24.04", V12="SEALED", lscpu=lscpu,
                         classification="V1447_DIM2_PROBE_" + mode.upper())
            for wrong in (None, "V1444_SUM89K_" + mode.upper(), "V1433_DIRECT_CPM_CV_" + mode.upper()):
                prov = dict(clean, classification=wrong or clean["classification"])
                with tempfile.TemporaryDirectory() as tmp:
                    suite = pathlib.Path(tmp)
                    for folder, value in (("out_clean", prov), ("out", dict(prov, **{k: 1 for k in pg.PROBED_PROVENANCE}))):
                        (suite / folder).mkdir()
                        (suite / folder / "provenance.json").write_text(json.dumps(value))
                    if wrong is None:
                        pg.check_provenance(suite, {"cases": cases}, record)
                    else:
                        with self.assertRaises(pg.ve.GateError):
                            pg.check_provenance(suite, {"cases": cases}, record)

    def test_finish_end_to_end_on_a_fabricated_run(self):
        """Lead m1a277a7b3489c4e: real data must not be the first thing to drive `finish`. The workflow's four gate
        steps, run on a fabricated V1447 job in both modes: begin-clean and begin-probed in process (only `lscpu`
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
                    ["probe_dirs", seen], ["probe_on_path", seen], ["loaded_m", "run_v1447_clean" if role == "clean"
                    else "run_v1447"], ["loaded_m", "capture_v1447"]]
            if role == "probed":
                rows += [["loaded_m", "effective_warmup"], ["loaded_mex", "mkl_probe"], ["mapped_mex", "mkl_probe.mexa64"]]
            return "".join("\t".join(r) + "\n" for r in rows + [["receipt_end"]])

        def provenance(mode, cases, probed):
            value = {key: "synthetic" for key in pg.PROVENANCE}
            value.update(classification="V1447_DIM2_PROBE_" + mode.upper(), V12="SEALED", release=pg.RELEASE,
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
                    status.append("2\terror\t%s\t%s\t-\t-\t-" % (b"v1447:x".hex(), b"synthetic".hex()))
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

        pg = load(HERE / "pair_gate.py", "v1447_pair_gate_finish")
        for mode in ("smoke", "probe"):
            listed = gen.cases(mode)
            env = {"CPM_V1447_MODE": mode, "GITHUB_RUN_ID": "7", "GITHUB_SHA": "c0ffee", "GITHUB_RUN_ATTEMPT": "1"}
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

    def test_runners_are_v1444s_with_the_listed_changes(self):
        for v1444, v1447 in (("run_v1444.m", "run_v1447.m"), ("run_v1444_clean.m", "run_v1447_clean.m")):
            text = (V1444 / v1444).read_text()
            for a, b in RUNNER_SUBST:
                text = text.replace(a, b)
            self.assertEqual(text, (HERE / v1447).read_text(), v1447)

    def test_capture_matches_the_generator(self):
        text = (HERE / "capture_v1447.m").read_text()
        self.assertIn("'%s'" % gen.MAGIC.decode(), text)
        self.assertIn("for d={%s}" % ",".join("'%s'" % d for d in gen.DISTS), text)
        ops = set(re.findall(r"case '(\w+)'; y=", text))
        self.assertEqual(ops, {"sum2", "mean2", "sum3", "mean3"})
        self.assertEqual(re.findall(r"put\(files,n,'(\w+)'", text), ["record_only"])
        self.assertIn("typecast(uint64(0x8000000000000000),'double')", text)


    def test_vmhwm_reaches_the_job_log_only(self):
        """Lead m1a277a7b3489c4e: VmHWM is appended to the per-case job-log line and reaches no record file. Every
        write to a file handle is one of the six of 529cf092 (three opens, two headers, status, words, fields),
        unchanged; vmhwm() opens /proc/self/status read-only and is called only from the stdout fprintf."""
        text = (HERE / "capture_v1447.m").read_text()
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
                         ["fprintf('V1447 rep %d case %d %s %s: build %.2f s, total %.2f s, VmHWM %s\\n',"
                          "rep,n,q.op,q.family,t1,toc(t0),vmhwm());"])
        body = text.split("function s=vmhwm()\n")[1].split("\nend\n")[0]
        self.assertNotIn("files", body)
        self.assertEqual(re.findall(r"\b(fwrite|fprintf)\b", body), [])

class WorkflowTest(unittest.TestCase):
    """Lead condition (b): V1444's pair, changed only in folder, suite, generator, pins and counts."""

    def test_twins(self):
        for v1444_name, v1447_name, mode, own in PAIRS:
            text = (WORKFLOWS / v1444_name).read_text()
            for category, a, b, times in COMMON_SUBST + own:
                self.assertIn(category, ("folder", "suite", "generator"))
                found = text.count(a)
                self.assertTrue(found >= 1 if times is None else found == times, (v1447_name, a, found))
                text = text.replace(a, b)
            got = (WORKFLOWS / v1447_name).read_text().split("\n")
            want = [ln for ln in text.split("\n") if not PIN.match(ln)]
            unpinned = [ln for ln in got if not PIN.match(ln)]
            self.assertEqual(len(unpinned), len(want), v1447_name)
            pins, counts = [], []
            for w, g in zip(want, unpinned):
                if w == g:
                    continue
                if COUNT.match(w) and COUNT.match(g) and COUNT.match(w).group(1) == COUNT.match(g).group(1):
                    continue
                self.fail("%s differs outside folder/suite/generator/pins/counts:\n- %s\n+ %s" % (v1447_name, w, g))
            for line in got:
                m = PIN.match(line)
                if m:
                    pins.append((m.group(2), m.group(1)))
                m = COUNT.match(line)
                if m:
                    counts.append((m.group(1) or "", int(m.group(2))))
            self.assertEqual(sorted(pins), sorted((n, sha256(HERE / n)) for n in SUITE_FILES), v1447_name)
            self.assertEqual(sorted(counts), [("", len(SUITE_FILES)), ("/input", len(INPUT_FILES))], v1447_name)
            self.assertIn("  CPM_V1447_MODE: %s" % mode, got)
            self.assertNotRegex("\n".join(ln for ln in got if not PIN.match(ln)), r"1444|sum89k")


if __name__ == "__main__":
    unittest.main()
