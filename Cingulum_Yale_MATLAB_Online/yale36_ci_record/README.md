# Yale36 disclosed-input reference run: the six original Yale entry points on the six public pack scenarios (one thread, record only)

Synthetic inputs only (no patient data). A **disclosed-input reference run**, not a firstblind: the inputs are the
public `pack_fixtures/` files, which have been published since November. It runs once on genuine MathWorks MATLAB
R2026b Update 1 (`release: R2026bU1`, `26.2.0.3433840 (R2026b) Update 1`) on an approved AMD EPYC 7763 or 9V45
runner, with one thread and effective-MKL Gate B (clean ×2, probed ×2), on the V1452 kit's template. V12 stays
SEALED. **Nothing here is scored in this repository.** The words are vaulted, and the private engine replays them
offline in CI with no tolerance (design a-a539ed815ecd, lead ruling m1a279085f042ccf, D1 to D6).

**Why:** the private engine's `yale-parity` CI job ran MATLAB in a repository that has no MATLAB licence, so it
was always red. Under the ruling, MATLAB runs here once, the run's artifacts are vaulted, and the private CI
compares every recorded word (2,643 per replica: 2,619 outputs and 24 input echoes) with the current engine.

**The holdout stays unspent.** `matlab-r2026b-yale36-original-only.yml` and `yale36_original_only/` read the
independent holdout `fixtures/`. They are left untouched: their files are pinned by the private holdout verifiers,
and scoring that holdout is a separate ruling. This kit never reads `fixtures/`.

**A broken run is never re-attempted:** attempt 1 only. After a fix the lead makes a new dispatch. If the words
miss the engine, the private record PR stays a draft until an engine fix makes it green; the recorded words are
never changed to fit (D4).

**Clean run and probed run.** Each job starts MATLAB twice and each run makes two repetitions. The clean run
(`run_y36_clean.m`) has no warm-up, MEX compile or probe. It adds only the three pinned Yale source folders
(`upstream/yale-cpm/matlab/func`, `upstream/yale-cpm/matlab/misc`, `upstream/yale-ohbm`) to the path, never the
probe folder, and writes to `out_clean/` through `clean_entry.m`. The probed run (`run_y36.m`) adds the same Yale
folders, runs `effective_warmup.m`, compiles `mkl_probe.c` and `wrapper_target.c` into a temporary probe folder,
adds that folder to the path, and calls both probes before and after the cases; it writes to `out/` through
`capture_entry.m` and also records the effective MKL provider. `pair_gate.py` requires the two runs' results to
be the same bytes.

**CPU guard, draws and installed products:** as V1452. Exact model strings `AMD EPYC 7763 64-Core Processor` or
`AMD EPYC 9V45 96-Core Processor`. 1 shard × 2 OS × 12 replicas (D6), no fill rule, attempt 1 only, never rerun.
`Statistics_and_Machine_Learning_Toolbox Bioinformatics_Toolbox`.

## Inputs

The 18 `.mat` files of `pack_fixtures/<scenario>/` (`cohort`, `covariates`, `pca-targets` for each scenario),
byte-identical to what the private `prepare_pack.py` builds (all 36 pack files were regenerated and compared before
this kit was written). The job copies them to `input/<scenario>-<name>.mat`, because `pair_gate.py` hashes one flat
folder, and requires `inputs.sha256`. Nothing is generated. The JSON twins and the `rust-*.json` files in
`pack_fixtures/` are not read.

## Cases (36, all record only)

Scenarios `baseline`, `clean`, `severe_outlier`, `rescaled`, `reversed` (48 subjects) and `47_subjects`, each 8 × 8
nodes. Profiles, unchanged from `run_yale36_original_only.m`:

| Profile | Original call |
|---|---|
| `main` | `cpm_main(all_mats,all_behav,'pthresh',0.05,'kfolds',N)` |
| `ohbm` | `kfold_cpm_withmatrix(all_mats,all_behav,N,1,0.05,'Pearson')` |
| `partial-pearson`, `partial-spearman` | `kfold_cpm_partial_withmatrix(all_mats,all_behav,all_covar,N,1,0.05,'Pearson'/'Spearman')` |
| `ridge-compat` | `ridgeCPM(all_mats,all_behav,0.05,1e-9,0.1,(1:N)',665)` |
| `pca` | `ridgeCPM_PCA(all_mats,multi_behav,0.05,1e-6,0.1,(1:N)',665)` |

Sources: Yale CPM `b903f83b476b745417b1f062f6777f5ffe118f1a` and CPM_OHBM
`708999b8bb27ae69722775c323da9f14ef6732c7`, cloned in the job at those commits and checked (`rev-parse`, clean
tree). The runners check that each entry point resolves to its own file and that every MathWorks function it
reaches resolves inside MATLAB, after the Yale folders are on the path.

`capture_y36.m` writes one file per case and repetition, `y36_<rep>_<scenario>_<profile>.json`, in the yale36
driver's evidence grammar (`scenario`, `profile`, `subjects`, `shapes`, `fields` as `num2hex` words, `word_count`,
`rng`, `warnings`). Its `capture_profile` and `original_profile` are that driver's, byte for byte, so the RNG replay
and the warning transcript are the same. The private verifier reads repetition 1 as `original-…` and repetition 2
as `repeat-…`. `pair_gate.py` requires each file to be its case's evidence, repetition 1 == repetition 2, and
clean == probed, byte for byte.

**Expected cost:** the earlier yale36 job (run 46111701154) took 8 to 11 s for two passes of all 36 cases. Each job
here makes four passes, so the job time is mostly MATLAB setup: about 5 min per job, and about 2 runner-hours for
the 24 jobs. Each MATLAB step keeps V1452's 35 min limit, and the job keeps its 150 min.

## Files (V1452's kit with a declared rename and declared changes; `test_y36_kit.py` enforces them)

Rename, applied in order: `CPM_V1452_MODE` → `CPM_Y36_MODE`, `V1452_DIM2_WINDOW_` → `YALE36_CI_`,
`v1452_dim2_window_probe` → `yale36_ci_record`, `v1452` → `y36`, `V1452` → `Y36` (the workflow first maps
`v1452-dim2-window` → `yale36-ci-record`).

- Gate files, byte-identical to V1452's (and V1444's): `capture_entry.m`, `check_effective_mkl.m`, `clean_entry.m`,
  `effective_warmup.m`, `hash_loaded.py`, `mkl_probe.c`, `run_receipt.m`, `verify_effective.py`, `wrapper_static.sh`,
  `wrapper_target.c`, `wrapper_target.py`.
- `run_y36.m` / `run_y36_clean.m`: V1452's runners after the rename, with five declared changes: the purpose line,
  the Yale source checks, the MathWorks function list, the yale36 warning policy (all on, verbose, no backtrace) and
  the count (36, mode `record`). `run_y36_clean.m` has a sixth: its header no longer says the clean run has no
  addpath, because it adds the pinned Yale folders (see "Clean run and probed run").
- `capture_y36.m`: new; its two subfunctions are the yale36 driver's.
- `pair_gate.py`: V1452's, plus the `y36` suite (36 cases, mode `record`), the per-case evidence check,
  `CPM_Y36_MODE` in the recorded environment, and check_provenance's `YALE36_CI_<MODE>` branch, placed first.
- `inputs.sha256`: the 18 input pins.
- `test_y36_kit.py` (run `python3 -I -B test_y36_kit.py`, plus `-O`, on 3.9 and 3.14).
- 18 pinned files.
- Workflow: `matlab-r2026b-yale36-ci-record.yml`, V1452's after the rename, with the name, the Yale pins, 12 draws
  per OS, the Yale commit lines in the job record, the input copy, and the Yale checkout step. The lead dispatches it
  once, in a free MATLAB slot, never alongside another MATLAB run.
