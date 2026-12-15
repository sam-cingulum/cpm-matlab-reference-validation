"""Yale36 CI-record kit tests (stdlib only; nothing is dispatched).

  python3 -I -B test_y36_kit.py      and      python3 -I -B -O test_y36_kit.py

Design a-a539ed815ecd, lead ruling m1a279085f042ccf (D1-D6 yes): a disclosed-input reference run of the six
original Yale entry points on the six public pack scenarios, on the V1452 kit's template (gate B, R2026bU1, attempt
1, 12 replicas x 2 OS). This file is the declared difference from V1452's kit, and it checks:
  - the suite is exactly its 18 files; the 11 gate files are byte copies of V1452's (and V1444's);
  - each runner is V1452's after RENAME and RUNNER_CHANGES (the clean runner also CLEAN), nothing else, and a
    one-character change is caught;
  - capture_y36.m's capture_profile and original_profile are run_yale36_original_only.m's, byte for byte, and its
    scenarios and profiles are that driver's and pair_gate.py's;
  - inputs.sha256 pins the 18 pack_fixtures/ .mat files as they are on disk; the holdout fixtures/ is never named
    and never opened (not even hashed);
  - pair_gate.py is V1452's plus PG_INSERTS and PG_REPLACES only; every suite's provenance branch is listed and
    tested; `finish` runs end to end on a fabricated Y36 job and refuses a changed word, a forged case and a missing
    file; with the Y36 branch dropped it gives the V1447 smoke run 49450187081 refusal;
  - the workflow is V1452's after WF_RENAME and WF_CHANGES, with the suite's pins and counts, 12 draws per OS, and
    the Yale pins of the yale36 workflow.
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
V1444 = ONLINE / "v1444_sum89k"
YALE36 = ONLINE / "yale36_original_only"
PACK = ONLINE / "pack_fixtures"
WORKFLOWS = REPO / ".github" / "workflows"

GATE_FILES = ("capture_entry.m", "check_effective_mkl.m", "clean_entry.m", "effective_warmup.m", "hash_loaded.py",
              "mkl_probe.c", "run_receipt.m", "verify_effective.py", "wrapper_static.sh", "wrapper_target.c",
              "wrapper_target.py")
SUITE_FILES = GATE_FILES + ("README.md", "capture_y36.m", "inputs.sha256", "pair_gate.py", "run_y36.m",
                            "run_y36_clean.m", "test_y36_kit.py")
SCENARIOS = ("baseline", "clean", "severe_outlier", "rescaled", "reversed", "47_subjects")
PROFILES = ("main", "ohbm", "partial-pearson", "partial-spearman", "ridge-compat", "pca")
INPUT_FILES = tuple(f"{s}-{f}.mat" for s in SCENARIOS for f in ("cohort", "covariates", "pca-targets"))
YALE_PINS = {"YALE_CPM_COMMIT": "b903f83b476b745417b1f062f6777f5ffe118f1a",
             "YALE_OHBM_COMMIT": "708999b8bb27ae69722775c323da9f14ef6732c7"}
SUITE_BRANCHES = (("CPM_Y36_MODE", "YALE36_CI_"), ("CPM_V1452_MODE", "V1452_DIM2_WINDOW_"),
                  ("CPM_V1450_MODE", "V1450_DIM2_SWITCH_"), ("CPM_V1447_MODE", "V1447_DIM2_PROBE_"),
                  ("CPM_V1444_MODE", "V1444_SUM89K_"), ("CPM_V1443_MODE", "V1443_KIT_C_"),
                  ("CPM_V1433_MODE", "V1433_DIRECT_CPM_CV_"))
Y36_BRANCH = ('    if environment.get("CPM_Y36_MODE"):\n'
              '        expected["classification"] = "YALE36_CI_" + environment["CPM_Y36_MODE"].upper()\n'
              '    elif environment.get("CPM_V1452_MODE"):\n')
WITHOUT_Y36_BRANCH = '    if environment.get("CPM_V1452_MODE"):\n'
PIN = re.compile(r"^ {10}([0-9a-f]{64})  (\S+)$")

# ---- The declared differences from V1452's kit (the build used exactly these) ----
RENAME = (("CPM_V1452_MODE", "CPM_Y36_MODE"), ("V1452_DIM2_WINDOW_", "YALE36_CI_"),
          ("v1452_dim2_window_probe", "yale36_ci_record"), ("v1452", "y36"), ("V1452", "Y36"))
PURPOSE = ("% Y36 dim2 probe: only original MATLAB built-ins (sum, mean) are executed here.",
           "% Yale36 disclosed-input reference run: the six original Yale entry points on the public pack inputs.")
YALE = ("% Every MATLAB function Y36 calls,",
        "% The original Yale sources at the commits the workflow checked out (YALE_CPM_COMMIT, YALE_OHBM_COMMIT), each\n"
        "% resolving to its own file, then every MathWorks function they reach, after the Yale folders are on the path\n"
        "% so a Yale file can't shadow one unseen (run_yale36_original_only.m's two checks).\n"
        "upstream=fullfile(fileparts(mfilename('fullpath')),'upstream');\n"
        "addpath(fullfile(upstream,'yale-cpm','matlab','func'));\n"
        "addpath(fullfile(upstream,'yale-cpm','matlab','misc'));\n"
        "addpath(fullfile(upstream,'yale-ohbm'));\n"
        "required={'cpm_main',fullfile(upstream,'yale-cpm','matlab','func','cpm_main.m');\n"
        "    'cpm_cv',fullfile(upstream,'yale-cpm','matlab','func','cpm_cv.m');\n"
        "    'ridgeCPM',fullfile(upstream,'yale-cpm','matlab','misc','ridgeCPM.m');\n"
        "    'ridgeCPM_PCA',fullfile(upstream,'yale-cpm','matlab','misc','ridgeCPM_PCA.m');\n"
        "    'kfold_cpm_withmatrix',fullfile(upstream,'yale-ohbm','kfold_cpm_withmatrix.m');\n"
        "    'kfold_cpm_partial_withmatrix',fullfile(upstream,'yale-ohbm','kfold_cpm_partial_withmatrix.m')};\n"
        "for j=1:size(required,1)\n"
        "    assert(strcmp(which(required{j,1}),required{j,2}),'Unexpected source for %s',required{j,1});\n"
        "end\n"
        "assert(~isempty(ver('stats')),'Statistics and Machine Learning Toolbox required');\n"
        "% Every MATLAB function Y36 calls,")
WHICH = ("for fn={'sum','mean','reshape','mod','typecast','zeros','ind2sub','jsondecode','fileread','fread','evalc','lastwarn'}",
         "for fn={'corr','partialcorr','robustfit','lasso','pca','regress','rng','randperm','num2hex','jsonencode','evalc','lastwarn','load','regexprep'}")
WARNINGS = ("warning('off','backtrace');",
            "% The yale36 driver's warning policy (all on, verbose, no backtrace), so each transcript is its grammar's.\n"
            "warning('on','all');\nwarning('off','backtrace');\nwarning('on','verbose');")
MODE = ("assert(any(strcmp(mode,{'probe','smoke'})));\nexpected=4033; if strcmp(mode,'smoke'); expected=16; end",
        "assert(strcmp(mode,'record'));\nexpected=36;")
RUNNER_CHANGES = (PURPOSE, YALE, WHICH, WARNINGS, MODE)
# The clean runner's header must be literally true: it adds the pinned Yale folders (YALE), never the probe folder.
CLEAN = ("% The clean run (Sam, 30 Nov 2026): run_y36.m of the registered suite, with no warm-up, MEX compile, probe or\n"
         "% addpath. The README lists each difference. Current MKL_NUM_THREADS is recorded only (MATLAB clears it).\n",
         "% The clean run (Sam, 30 Nov 2026): run_y36.m of the registered suite, with no warm-up, MEX compile or probe. It\n"
         "% adds only the pinned Yale source folders to the path, never the probe folder. The README lists each difference.\n"
         "% Current MKL_NUM_THREADS is recorded only (MATLAB clears it).\n")
# run_y36.m and run_y36_clean.m: V1452's runners after RENAME and their declared changes, nothing else.
RUNNERS = {"run_v1452.m": ("run_y36.m", RUNNER_CHANGES),
           "run_v1452_clean.m": ("run_y36_clean.m", RUNNER_CHANGES + (CLEAN,))}


def renamed(text):
    for a, b in RENAME:
        text = text.replace(a, b)
    return text


def apply(text, changes):
    for a, b in changes:
        assert text.count(a) == 1, (a, text.count(a))
        text = text.replace(a, b)
    return text

# pair_gate.py: V1452's, plus these inserts (after the anchor line) and two replaced lines.
PG_INSERTS = (
    ('RELEASE = "26.2.0.3433840 (R2026b) Update 1"\n',
     '# Yale36 disclosed-input reference run (design a-a539ed815ecd, lead ruling m1a279085f042ccf): one evidence file per\n'
     '# case and repetition, in run_yale36_original_only.m\'s grammar, named y36_<rep>_<scenario>_<profile>.json.\n'
     'Y36_SCENARIOS = ("baseline", "clean", "severe_outlier", "rescaled", "reversed", "47_subjects")\n'
     'Y36_PROFILES = ("main", "ohbm", "partial-pearson", "partial-spearman", "ridge-compat", "pca")\n'
     'Y36_KEYS = {"scenario", "profile", "subjects", "shapes", "fields", "word_count", "rng", "warnings"}\n'),
    ('SUITES = {\n',
     '    "y36": {"cases": 36, "results": tuple(f"y36_{{}}_{s}_{p}.json" for s in Y36_SCENARIOS for p in Y36_PROFILES),\n'
     '            "yale36": True},\n'),
    ('    config = dict(SUITES[found[0]])\n',
     '    if found[0] == "y36":\n'
     '        require(os.environ.get("CPM_Y36_MODE") == "record", "missing Y36 mode")\n'),
    ('def check_results(folder, config, label):\n',
     '    if config.get("yale36"):\n'
     '        for rep in (1, 2):\n'
     '            for scenario in Y36_SCENARIOS:\n'
     '                for profile in Y36_PROFILES:\n'
     '                    name = f"y36_{rep}_{scenario}_{profile}.json"\n'
     '                    record = json.loads((folder / name).read_bytes())\n'
     '                    require(isinstance(record, dict) and set(record) == Y36_KEYS and record["scenario"] == scenario\n'
     '                            and record["profile"] == profile\n'
     '                            and record["subjects"] == (47 if scenario == "47_subjects" else 48),\n'
     '                            f"{label} run: {name} is not its case\'s evidence")\n'
     '                    fields = record["fields"]\n'
     '                    require(isinstance(fields, dict) and "predictions" in fields, f"{label} run: {name} fields")\n'
     '                    words = [w for v in fields.values() for w in ([v] if isinstance(v, str) else v)]\n'
     '                    require(all(isinstance(w, str) and re.fullmatch("[0-9a-f]{16}", w) for w in words)\n'
     '                            and record["word_count"] == len(words) > 0, f"{label} run: {name} words")\n'
     '        return\n'),
)
PG_REPLACES = (
    ('"CPM_V1450_MODE", "CPM_V1452_MODE", ', '"CPM_V1450_MODE", "CPM_V1452_MODE", "CPM_Y36_MODE", '),
    ('    if environment.get("CPM_V1452_MODE"):\n',
     '    if environment.get("CPM_Y36_MODE"):\n'
     '        expected["classification"] = "YALE36_CI_" + environment["CPM_Y36_MODE"].upper()\n'
     '    elif environment.get("CPM_V1452_MODE"):\n'),
    ('    #   v1452  CPM_V1452_MODE  -> V1452_DIM2_WINDOW_<MODE>   (this kit; first, so no older branch can take it)\n',
     '    #   y36    CPM_Y36_MODE    -> YALE36_CI_<MODE>           (this kit; first, so no older branch can take it)\n'
     '    #   v1452  CPM_V1452_MODE  -> V1452_DIM2_WINDOW_<MODE>   (pull 37)\n'),
    ('    #   run_*_clean.m, and this folder\'s is run_v1452_clean.m). A V1452 job sets only CPM_V1452_MODE, so it takes\n',
     '    #   run_*_clean.m, and this folder\'s is run_y36_clean.m). A Y36 job sets only CPM_Y36_MODE, so it takes\n'),
)


def pair_gate(v1452_text):
    text = v1452_text
    for anchor, new in PG_INSERTS:
        assert text.count(anchor) == 1, anchor
        text = text.replace(anchor, anchor + new)
    return apply(text, PG_REPLACES)

# The workflow: V1452's after WF_RENAME, with the declared changes below; the suite pins and the two file counts are
# generated from the suite (test_y36_kit.py checks them against the files).
WF_RENAME = (("v1452-dim2-window", "yale36-ci-record"),) + RENAME
R12 = ", ".join(str(i) for i in range(1, 13))
WF_CHANGES = (
    ("      - name: Clean run, two original MATLAB repetitions with no warm-up, MEX compile, probe or addpath\n",
     "      - name: Clean run, two original MATLAB repetitions with no warm-up, MEX compile or probe, and only the pinned Yale folders added to the path\n"),
    ('name: "MATLAB R2026b Y36 dim2 window probe, sum and mean along dimension 2 and 3 over the open window (N 16+, 1,026 to 1,364 terms), record only, one thread, effective MKL gate B"',
     'name: "MATLAB R2026b Yale36 disclosed-input reference run, the six original Yale entry points on the six public pack scenarios, record only, one thread, effective MKL gate B"'),
    ("  CPM_Y36_MODE: probe\n",
     "  CPM_Y36_MODE: record\n"
     "  # The original Yale sources: run_yale36_original_only.m's pins.\n"
     "  YALE_CPM_COMMIT: b903f83b476b745417b1f062f6777f5ffe118f1a\n"
     "  YALE_OHBM_COMMIT: 708999b8bb27ae69722775c323da9f14ef6732c7\n"),
    ("        # Design Y36 (a-bb6528c5e0f0 section 7, lead ruling m1a2782e77c88fc6 D5): 40 draws per OS, one shard.\n"
     "        replica: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40]\n",
     "        # Design a-a539ed815ecd D6 (lead ruling m1a279085f042ccf): 12 draws per OS, one shard.\n"
     "        replica: [%s]\n" % R12),
    ('echo "Backend rule=$CPM_BACKEND_RULE"; lscpu;',
     'echo "Backend rule=$CPM_BACKEND_RULE"; echo "Original Yale CPM=$YALE_CPM_COMMIT"; echo "Original Yale OHBM=$YALE_OHBM_COMMIT"; lscpu;'),
    ("      - name: Regenerate and verify immutable inputs\n"
     "        shell: bash\n"
     "        run: |\n"
     "          set -euo pipefail\n"
     "          d=Cingulum_Yale_MATLAB_Online/yale36_ci_record\n"
     "          test \"$GITHUB_RUN_ATTEMPT\" = 1\n"
     "          mkdir -p \"$d/input\"\n"
     "          python3 -I -B \"$d/make_dim2window.py\" \"$CPM_Y36_MODE\" \"$d/input\"\n"
     "          pins=inputs.sha256; test \"$CPM_Y36_MODE\" = probe || pins=smoke.sha256\n"
     "          (cd \"$d/input\" && sha256sum -c --strict \"../$pins\")\n",
     "      - name: Copy the public pack inputs and verify their pins\n"
     "        shell: bash\n"
     "        run: |\n"
     "          set -euo pipefail\n"
     "          d=Cingulum_Yale_MATLAB_Online/yale36_ci_record\n"
     "          test \"$GITHUB_RUN_ATTEMPT\" = 1\n"
     "          mkdir -p \"$d/input\"\n"
     "          # pack_fixtures/<scenario>/<name>.mat -> input/<scenario>-<name>.mat (pair_gate.py hashes one flat folder).\n"
     "          for s in baseline clean severe_outlier rescaled reversed 47_subjects; do\n"
     "            for f in cohort covariates pca-targets; do\n"
     "              cp \"Cingulum_Yale_MATLAB_Online/pack_fixtures/$s/$f.mat\" \"$d/input/$s-$f.mat\"\n"
     "            done\n"
     "          done\n"
     "          (cd \"$d/input\" && sha256sum -c --strict ../inputs.sha256)\n"),
    ('          (cd "$d/input" && sha256sum p_fz.bin p_an.bin p_cx.bin p_az.bin cases.json) > "$d/out/input_sha256.txt"\n',
     '          (cd "$d/input" && sha256sum -- *.mat) > "$d/out/input_sha256.txt"\n'
     "      - name: Check out the original Yale sources at their pinned commits\n"
     "        shell: bash\n"
     "        run: |\n"
     "          set -euo pipefail\n"
     "          d=Cingulum_Yale_MATLAB_Online/yale36_ci_record\n"
     '          git clone --quiet https://github.com/YaleMRRC/CPM.git "$d/upstream/yale-cpm"\n'
     '          git clone --quiet https://github.com/YaleMRRC/CPM_OHBM.git "$d/upstream/yale-ohbm"\n'
     '          git -C "$d/upstream/yale-cpm" checkout --quiet --detach "$YALE_CPM_COMMIT"\n'
     '          git -C "$d/upstream/yale-ohbm" checkout --quiet --detach "$YALE_OHBM_COMMIT"\n'
     '          test "$(git -C "$d/upstream/yale-cpm" rev-parse HEAD)" = "$YALE_CPM_COMMIT"\n'
     '          test "$(git -C "$d/upstream/yale-ohbm" rev-parse HEAD)" = "$YALE_OHBM_COMMIT"\n'
     '          test -z "$(git -C "$d/upstream/yale-cpm" status --porcelain)"\n'
     '          test -z "$(git -C "$d/upstream/yale-ohbm" status --porcelain)"\n'),
)
WF_FROM, WF_TO = "matlab-r2026b-v1452-dim2-window.yml", "matlab-r2026b-yale36-ci-record.yml"
PIN_BLOCK_START = "          (cd \"$d\" && sha256sum -c --strict - <<'PINS'\n"


def workflow(v1452_text, suite_dir, suite_files, n_inputs):
    import hashlib
    text = v1452_text
    for a, b in WF_RENAME:
        text = text.replace(a, b)
    text = apply(text, WF_CHANGES)
    lines = text.split("\n")
    start = lines.index(PIN_BLOCK_START.rstrip("\n")) + 1
    end = lines.index("          PINS", start)
    pins = ["          %s  %s" % (hashlib.sha256((suite_dir / n).read_bytes()).hexdigest(), n) for n in sorted(suite_files)]
    lines[start:end] = pins
    text = "\n".join(lines)
    text = text.replace('test "$(find "$d" -mindepth 1 | wc -l)" -eq 20', 'test "$(find "$d" -mindepth 1 | wc -l)" -eq %d' % len(suite_files))
    text = text.replace('test "$(find "$d/input" -mindepth 1 | wc -l)" -eq 5', 'test "$(find "$d/input" -mindepth 1 | wc -l)" -eq %d' % n_inputs)
    listing = "(cd \"$d\" && sha256sum %s) >> \"$d/out/original_cpu.txt\"" % " ".join(sorted(suite_files))
    text = re.sub(r'\(cd "\$d" && sha256sum README\.md [^)]*\) >> "\$d/out/original_cpu\.txt"', lambda m: listing, text)
    return text



# ---- Helpers ----
def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def matlab_function(text, header):
    """One MATLAB function, from its header line to the `end` that closes it (the line before the next function)."""
    start = text.index(header)
    following = text.find("\nfunction ", start + 1)
    block = text[start:] if following < 0 else text[start:following + 1]
    return block.rstrip("\n") + "\n"


def code_lines(text):
    return [ln for ln in text.split("\n") if not ln.lstrip().startswith("#")]


# ---- Tests ----
class SuiteTest(unittest.TestCase):
    def test_exactly_the_suite_files(self):
        self.assertEqual(sorted(p.name for p in HERE.iterdir() if p.name != "__pycache__"), sorted(SUITE_FILES))

    def test_gate_files_are_byte_copies(self):
        for name in GATE_FILES:
            self.assertTrue(filecmp.cmp(HERE / name, V1452 / name, shallow=False), name)
            self.assertTrue(filecmp.cmp(HERE / name, V1444 / name, shallow=False), name)

    def test_runners_are_v1452s_after_the_declared_changes(self):
        for old, (new, changes) in RUNNERS.items():
            self.assertEqual(apply(renamed((V1452 / old).read_text(encoding="utf-8")), changes),
                             (HERE / new).read_text(encoding="utf-8"), new)
            self.assertNotRegex((HERE / new).read_text(), r"1452|dim2|DIM2")

    def test_the_runner_check_bites(self):
        want = apply(renamed((V1452 / "run_v1452.m").read_text()), RUNNER_CHANGES)
        self.assertNotEqual(want.replace("expected=36;", "expected=35;", 1), (HERE / "run_y36.m").read_text())
        self.assertNotEqual(want.replace("warning('on','verbose');", "", 1), (HERE / "run_y36.m").read_text())
        # The clean header: V1452's wording ("no ... addpath") is refused, and the clean runner adds no probe folder.
        clean = (HERE / "run_y36_clean.m").read_text()
        self.assertNotEqual(apply(renamed((V1452 / "run_v1452_clean.m").read_text()), RUNNER_CHANGES), clean)
        self.assertNotIn("probe or\n% addpath", clean)
        self.assertEqual(re.findall(r"^addpath\(.*$", clean, re.M),
                         [ln for ln in YALE[1].split("\n") if ln.startswith("addpath(")])

    def test_the_runners_count_the_cases(self):
        for name, _ in RUNNERS.values():
            text = (HERE / name).read_text()
            self.assertEqual(re.findall(r"expected=(\d+);", text), [str(len(SCENARIOS) * len(PROFILES))], name)
            self.assertIn("prov=struct('classification',['YALE36_CI_',upper(mode)]", text)
            self.assertIn("assert(strcmp(mode,'record'));", text)
            self.assertIn("assert(capture_y36(input,out,rep)==expected);", text)

    def test_capture_is_the_yale36_drivers(self):
        driver = (YALE36 / "run_yale36_original_only.m").read_text(encoding="utf-8")
        capture = (HERE / "capture_y36.m").read_text(encoding="utf-8")
        for header in ("function evidence = capture_profile(", "function out = original_profile("):
            self.assertEqual(matlab_function(capture, header), matlab_function(driver, header), header)
        lists = r"scenarios = \{([^}]*)\};\s*profiles = \{([^}]*)\};"
        self.assertEqual(re.search(lists, capture).groups(), re.search(lists, driver).groups())
        scen, prof = re.search(lists, capture).groups()
        self.assertEqual(tuple(re.findall(r"'([^']+)'", scen)), SCENARIOS)
        self.assertEqual(tuple(re.findall(r"'([^']+)'", prof)), PROFILES)
        self.assertIn("sprintf('y36_%d_%s_%s.json',rep,scenario,profile)", capture)
        self.assertNotIn("fixtures", capture.replace("pack_fixtures", ""))
        for f in ("cohort", "covariates", "pca-targets"):
            self.assertIn("[scenario '-%s.mat']" % f, capture)

    def test_inputs_are_the_pack_files_on_disk(self):
        lines = (HERE / "inputs.sha256").read_text().split("\n")
        self.assertEqual(lines[-1], "")
        pins = [ln.split("  ") for ln in lines[:-1]]
        self.assertEqual([p[1] for p in pins], list(INPUT_FILES))
        for digest, name in pins:
            scenario, _, rest = name.partition("-")
            self.assertEqual(digest, sha256(PACK / scenario / rest), name)
        # The holdout fixtures/ is never opened, not even to hash it: every pin is checked against pack_fixtures/.
        self.assertEqual(PACK, ONLINE / "pack_fixtures")
        self.assertFalse(any("fixtures" in name.replace("pack_fixtures", "") for _, name in pins))

    def test_pair_gate_is_v1452s_plus_the_declared_lines(self):
        self.assertEqual(pair_gate((V1452 / "pair_gate.py").read_text()), (HERE / "pair_gate.py").read_text())
        a, b = code_lines((V1452 / "pair_gate.py").read_text()), code_lines((HERE / "pair_gate.py").read_text())
        ops = [op for op in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes() if op[0] != "equal"]
        self.assertEqual({op[0] for op in ops}, {"insert", "replace"})
        replaced = [(a[i1:i2], b[j1:j2]) for tag, i1, i2, j1, j2 in ops if tag == "replace"]
        self.assertEqual(len(replaced), 2)
        (was,), (now,) = replaced[0]
        self.assertEqual(now, was.replace('"CPM_V1452_MODE", ', '"CPM_V1452_MODE", "CPM_Y36_MODE", '))
        (was,), now = replaced[1]
        self.assertEqual(was, '    if environment.get("CPM_V1452_MODE"):')
        self.assertEqual(now, Y36_BRANCH.rstrip("\n").split("\n"))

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

    def test_pair_gate_suite_and_mode(self):
        pg = load(HERE / "pair_gate.py", "y36_pair_gate_suite")
        with tempfile.TemporaryDirectory() as d:
            (pathlib.Path(d) / "run_y36_clean.m").write_text("")
            with mock.patch.dict(os.environ, {"CPM_Y36_MODE": "record"}):
                version, config = pg.this_suite(pathlib.Path(d))
            self.assertEqual((version, config["cases"]), ("y36", 36))
            self.assertEqual(pg.result_names(config)[:2], ["y36_1_baseline_main.json", "y36_2_baseline_main.json"])
            self.assertEqual(len(set(pg.result_names(config))), 72)
            for bad in ("probe", "smoke", ""):
                with mock.patch.dict(os.environ, {"CPM_Y36_MODE": bad}), self.assertRaises(pg.ve.GateError):
                    pg.this_suite(pathlib.Path(d))
        self.assertEqual((pg.Y36_SCENARIOS, pg.Y36_PROFILES), (SCENARIOS, PROFILES))

    def test_pair_gate_accepts_y36_provenance_only(self):
        pg = load(HERE / "pair_gate.py", "y36_pair_gate_provenance")
        self.provenance_case(pg, "CPM_Y36_MODE", "record", 36, "YALE36_CI_RECORD")
        for _, wrong in SUITE_BRANCHES[1:]:
            with self.assertRaises(pg.ve.GateError):
                self.provenance_case(pg, "CPM_Y36_MODE", "record", 36, wrong + "RECORD")

    def test_every_suite_branch(self):
        """Every suite that sets a mode has its own check_provenance branch, in SUITE_BRANCHES' order, and each
        suite's job reaches only its own: its classification passes and Y36's is refused."""
        pg = load(HERE / "pair_gate.py", "y36_pair_gate_branches")
        text = (HERE / "pair_gate.py").read_text()
        func = [n for n in ast.parse(text).body if isinstance(n, ast.FunctionDef) and n.name == "check_provenance"][0]
        node = [n for n in func.body if isinstance(n, ast.If) and "CPM_" in ast.unparse(n.test)]
        self.assertEqual(len(node), 1)
        node, chain = node[0], []
        while True:
            var = re.findall(r"CPM_\w+?_MODE", ast.unparse(node.test))
            self.assertEqual(len(set(var)), 1)
            self.assertEqual(len(node.body), 1)
            chain.append((var[0], re.findall(r"'([A-Z]\w+_)'", ast.unparse(node.body[0].value))[0]))
            if len(node.orelse) == 1 and isinstance(node.orelse[0], ast.If):
                node = node.orelse[0]
                continue
            self.assertEqual(len(node.orelse), 1)
            last = ast.unparse(node.orelse[0])
            chain.append((re.findall(r"CPM_\w+?_MODE", last)[0], re.findall(r"'([A-Z]\w+_)'", last)[0]))
            break
        self.assertEqual(chain, list(SUITE_BRANCHES))
        for var, classification in SUITE_BRANCHES:
            self.assertIn(var, pg.ENVIRONMENT)
            self.provenance_case(pg, var, "smoke", 5, classification + "SMOKE")
            if var != "CPM_Y36_MODE":
                with self.assertRaises(pg.ve.GateError):
                    self.provenance_case(pg, var, "smoke", 5, "YALE36_CI_SMOKE")

    # -- a fabricated job, as the workflow's four gate steps see it --
    def evidence(self, scenario, profile, word):
        n = 47 if scenario == "47_subjects" else 48
        fields = {"pearson_r": [word], "predictions": [word] * n}
        state = {"Type": "twister", "Seed": 665, "State": [1] * 625}
        return {"scenario": scenario, "profile": profile, "subjects": n,
                "shapes": {"pearson_r": [1, 1], "predictions": [1, n]}, "fields": fields, "word_count": n + 1,
                "rng": {"initial": state, "expected_after": state, "actual_after": state,
                        "fold_visit_order": list(range(1, n + 1)), "fold_source": "explicit_indices"},
                "warnings": {"last_id": "", "last_text": "", "present": False, "transcript": ""}}

    def fabricated_run(self, gate_source):
        """begin-clean and begin-probed in process (only `lscpu` is stubbed), then reopen and finish as the workflow
        runs them. The seal is real. Returns (finish result, gate, suite, out)."""
        lscpu = ("Architecture:   x86_64\nCPU(s):   4\nVendor ID:   AuthenticAMD\n"
                 "Model name:   AMD EPYC 7763 64-Core Processor\nCPU MHz:   2445.405\n")
        flags = ["-I", "-B"] + ["-O"] * sys.flags.optimize

        def fake_run(argv, **kw):
            self.assertEqual(argv, ["lscpu"])
            return subprocess.CompletedProcess(argv, 0, stdout=lscpu, stderr="")

        env = {"CPM_Y36_MODE": "record", "GITHUB_RUN_ID": "7", "GITHUB_SHA": "c0ffee", "GITHUB_RUN_ATTEMPT": "1"}

        def gate(suite, *args):
            return subprocess.run([sys.executable, *flags, "pair_gate.py", *map(str, args)], cwd=suite,
                                  capture_output=True, text=True, env=dict(os.environ, **env))

        def receipt(pg, role, pid, start):
            census = [["flag", f, "1" if f in ("-singleCompThread", "-batch") else "0"] for f in pg.ve.CENSUS_FLAGS]
            seen = "1" if role == "probed" else "0"
            rows = [["receipt", "v1"], ["role", role],
                    ["stat", f"{pid} (MATLAB) S " + " ".join(["0"] * 18 + [str(start)] + ["0"] * 5)],
                    ["release", pg.RELEASE], ["cmdline", "OK"], ["argc", "9"], *census, ["other", "6"],
                    ["probe_dirs", seen], ["probe_on_path", seen],
                    ["loaded_m", "run_y36_clean" if role == "clean" else "run_y36"], ["loaded_m", "capture_y36"],
                    ["loaded_m", "ridgeCPM"]]
            if role == "probed":
                rows += [["loaded_m", "effective_warmup"], ["loaded_mex", "mkl_probe"], ["mapped_mex", "mkl_probe.mexa64"]]
            return "".join("\t".join(r) + "\n" for r in rows + [["receipt_end"]])

        def provenance(pg, probed):
            value = {key: "synthetic" for key in pg.PROVENANCE}
            value.update(classification="YALE36_CI_RECORD", V12="SEALED", release=pg.RELEASE, cases=36,
                         initial_threads=1, final_threads=1, run_id="7", public_commit="c0ffee", run_attempt="1",
                         job_os="ubuntu-24.04", lscpu=lscpu.replace("2445.405", "3243.1"))
            if probed:
                value.update({key: "synthetic" for key in pg.PROBED_PROVENANCE})
            return json.dumps(value)

        def results(folder):
            for rep in (1, 2):
                for s in SCENARIOS:
                    for p in PROFILES:
                        (folder / f"y36_{rep}_{s}_{p}.json").write_text(
                            json.dumps(self.evidence(s, p, "3ff0000000000000")) + "\n")

        def ticks(record_path):
            record = json.loads(record_path.read_text())
            return int(float(record["uptime"]) * record["clock_ticks"])

        tmp = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        with mock.patch.dict(os.environ, env):
            suite, root, sealed = tmp / "suite", tmp / "matlab", tmp / "sealed"
            suite.mkdir()
            for name in SUITE_FILES:
                shutil.copyfile(HERE / name, suite / name)
            (suite / "pair_gate.py").write_text(gate_source)
            pg = load(suite / "pair_gate.py", "y36_pair_gate_run_%d" % id(gate_source))
            (suite / "input").mkdir()
            for name in INPUT_FILES:
                (suite / "input" / name).write_bytes(name.encode())
            (suite / "upstream" / "yale-cpm").mkdir(parents=True)
            (root / "bin" / "glnxa64").mkdir(parents=True)
            for name in ("mkl.so", "libmwmathspec.so"):
                (root / "bin" / "glnxa64" / name).write_bytes(name.encode())
            out = suite / "out"
            out.mkdir()
            (out / "original_cpu.txt").write_text("Genuine original GitHub run=7\nJob OS=ubuntu-24.04\n" + lscpu)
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
                (clean / "provenance.json").write_text(provenance(pg, False))
                (clean / "run_receipt.tsv").write_text(receipt(pg, "clean", 101, ticks(suite / "out_pair" / "clean_begin.json")))
                results(clean)
                pg.begin_probed(suite, root, "ubuntu-24.04", "1", sealed)
            self.assertFalse(clean.exists())
            self.assertEqual(os.stat(sealed).st_mode & 0o777, 0)
            with (out / "original_cpu.txt").open("a") as f:
                f.write("MATLAB entry maxNumCompThreads=1\n")
            (out / "provenance.json").write_text(provenance(pg, True))
            (out / "run_receipt.tsv").write_text(receipt(pg, "probed", 202, ticks(suite / "out_pair" / "probed_begin.json")))
            results(out)
            for name in pg.PROBED_FILES:
                if not (out / name).exists():
                    (out / name).write_text("" if name in pg.MAY_BE_EMPTY else "synthetic\n")
            warm = b"".join(i.to_bytes(8, "little") for i in range(pg.ve.WARMUP_WORDS))
            (out / "warmup_before.bin").write_bytes(warm)
            (out / "warmup_after.bin").write_bytes(warm)
            done = gate(suite, "reopen", suite, sealed)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual((suite / "out_pair" / "seal.txt").read_text(), "SEALED\n")
            return gate(suite, "finish", "."), gate, suite, out

    def refused(self, gate, suite, out, message):
        done = gate(suite, "finish", ".")
        self.assertEqual(done.returncode, 1)
        self.assertIn("PAIR_REFUSED: " + message, done.stderr)
        self.assertFalse((out / "side_effects.txt").exists())

    def test_finish_end_to_end_on_a_fabricated_run(self):
        done, gate, suite, out = self.fabricated_run((HERE / "pair_gate.py").read_text())
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "PAIR_MATCH NO_OBSERVED_WORD_EFFECT\n", ""))
        self.assertEqual((out / "side_effects.txt").read_text(), "NO_OBSERVED_WORD_EFFECT\n")
        receipt = json.loads((suite / "out_pair" / "clean_receipt.json").read_text())
        self.assertEqual((receipt["cases"], len(receipt["results_sha256"])), (36, 72))
        # One word changed in both probed repetitions: the clean run differs.
        for rep in (1, 2):
            path = out / f"y36_{rep}_reversed_pca.json"
            path.write_text(path.read_text().replace("3ff0000000000000", "3ff0000000000001", 1))
        self.refused(gate, suite, out, "WORD_EFFECT_OBSERVED: y36_1_reversed_pca.json differs")

    def test_finish_refuses_unequal_repetitions(self):
        done, gate, suite, out = self.fabricated_run((HERE / "pair_gate.py").read_text())
        self.assertEqual(done.returncode, 0, done.stderr)
        path = out / "y36_2_clean_ohbm.json"
        path.write_text(path.read_text().replace("3ff0000000000000", "3ff0000000000001", 1))
        self.refused(gate, suite, out, "y36_1_clean_ohbm.json and y36_2_clean_ohbm.json of the probed run differ")

    def test_finish_refuses_forged_or_missing_evidence(self):
        forgeries = (
            ("scenario", lambda e: dict(e, scenario="clean"), "is not its case's evidence"),
            ("word", lambda e: dict(e, fields=dict(e["fields"], pearson_r=["3FF0000000000000"])), "words"),
            ("count", lambda e: dict(e, word_count=e["word_count"] + 1), "words"),
            ("key", lambda e: dict(e, extra=1), "is not its case's evidence"),
            ("no predictions", lambda e: dict(e, fields={"pearson_r": ["3ff0000000000000"]}), "fields"),
        )
        for label, forge, message in forgeries:
            done, gate, suite, out = self.fabricated_run((HERE / "pair_gate.py").read_text())
            self.assertEqual(done.returncode, 0, done.stderr)
            for folder in (out, suite / "out_clean"):
                for rep in (1, 2):
                    path = folder / f"y36_{rep}_baseline_main.json"
                    path.write_text(json.dumps(forge(json.loads(path.read_text()))) + "\n")
            # finish judges the seal before the evidence, so re-seal the forged clean run's listing.
            pg = load(suite / "pair_gate.py", "y36_pair_gate_forge_%s" % label.replace(" ", "_"))
            (suite / "out_pair" / "seal.tsv").write_text(pg.seal_lines(suite / "out_clean"))
            self.refused(gate, suite, out, "clean run: y36_1_baseline_main.json " + message)
        done, gate, suite, out = self.fabricated_run((HERE / "pair_gate.py").read_text())
        (out / "y36_2_47_subjects_pca.json").unlink()
        self.refused(gate, suite, out, "probed run: missing ['y36_2_47_subjects_pca.json']")

    def test_finish_refuses_without_the_y36_branch(self):
        """Mutation check: the same run with the Y36 branch dropped ends in V1447 smoke run 49450187081's exact
        refusal and leaves no verdict."""
        source = (HERE / "pair_gate.py").read_text()
        self.assertEqual(source.count(Y36_BRANCH), 1)
        done, gate, suite, out = self.fabricated_run(source.replace(Y36_BRANCH, WITHOUT_Y36_BRANCH))
        self.assertEqual((done.returncode, done.stdout, done.stderr),
                         (1, "", "PAIR_REFUSED: 'NoneType' object has no attribute 'upper'\n"))
        self.assertFalse((out / "side_effects.txt").exists())


class WorkflowTest(unittest.TestCase):
    def text(self):
        return (WORKFLOWS / WF_TO).read_text()

    def test_workflow_is_v1452s_after_the_declared_changes(self):
        want = workflow((WORKFLOWS / WF_FROM).read_text(), HERE, SUITE_FILES, len(INPUT_FILES))
        self.assertEqual(self.text(), want)

    def test_pins_and_counts(self):
        got = self.text().split("\n")
        pins = [(m.group(2), m.group(1)) for m in map(PIN.match, got) if m]
        self.assertEqual(sorted(pins), sorted((n, sha256(HERE / n)) for n in SUITE_FILES))
        self.assertIn('          test "$(find "$d" -mindepth 1 | wc -l)" -eq %d' % len(SUITE_FILES), got)
        self.assertIn('          test "$(find "$d/input" -mindepth 1 | wc -l)" -eq %d' % len(INPUT_FILES), got)
        listing = [ln for ln in got if 'sha256sum README.md' in ln]
        self.assertEqual(len(listing), 1)
        self.assertIn(" ".join(sorted(SUITE_FILES)), listing[0])

    def test_draws_guards_and_pins(self):
        text = self.text()
        self.assertEqual(re.findall(r"replica: \[([\d, ]+)\]", text), [", ".join(str(i) for i in range(1, 13))])
        self.assertIn("os: [ubuntu-22.04, ubuntu-24.04]", text)
        self.assertIn("  CPM_Y36_MODE: record\n", text)
        self.assertIn("  workflow_dispatch:\n", text)
        self.assertNotRegex(text, r"\n  (push|pull_request|schedule|workflow_run):")
        self.assertIn('test "$GITHUB_RUN_ATTEMPT" = 1', text)
        self.assertIn("release: R2026bU1", text)
        self.assertIn("persist-credentials: false", text)
        self.assertIn("generate-summary: false", text)
        self.assertIn("CPM_BACKEND_RULE: WRAPPER_TO_PROVIDER", text)
        self.assertNotIn("fixtures/", text.replace("pack_fixtures/", ""))
        for key, value in YALE_PINS.items():
            self.assertIn("  %s: %s\n" % (key, value), text)
            self.assertIn("  %s: %s\n" % (key, value), (WORKFLOWS / "matlab-r2026b-yale36-original-only.yml").read_text())
        unpinned = "\n".join(ln for ln in text.split("\n") if not PIN.match(ln))
        self.assertNotRegex(unpinned, r"1452|1450|1447|1444|dim2|DIM2|make_dim2|smoke")


if __name__ == "__main__":
    unittest.main()
