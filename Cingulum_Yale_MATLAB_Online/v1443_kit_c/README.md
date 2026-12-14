# V1443 Kit C: MATLAB built-ins at the shapes the CPM modules call (workspace scale)

Synthetic inputs only (no patient data). Original-only firstblind on genuine MathWorks MATLAB R2026b Update 1
(`release: R2026bU1`, `26.2.0.3433840 (R2026b) Update 1`) on an approved AMD EPYC 7763 or 9V45 runner, one
thread, effective-MKL Gate B (clean ×2, probed ×2 in the battery process). V12 stays SEALED. The Rust forecast
is frozen privately before any acquisition; this folder never reads it.

**Installed products:** `Statistics_and_Machine_Learning_Toolbox Bioinformatics_Toolbox` (lead ruling after
V1440 run 1; Kit C itself calls no Bioinformatics function).

**CPU guard:** exact model strings only, `AMD EPYC 7763 64-Core Processor` or `AMD EPYC 9V45 96-Core Processor`,
ending the line. Draws: 1 shard × 2 OS × 40 replicas; no fill rule; attempt 1 only, never rerun.

## Cases (one global numbering, holdout 186 / smoke 69)

| Family | MATLAB call | Input (generator) | Holdout / smoke |
|---|---|---|---|
| rf | `[b, stats] = robustfit(X, y)` | `rf.bin` (`make_rfxb.py`, V1354's CPMRFI01) | 40 / 15 |
| xb | `X \ B` | `xb.bin` (`make_rfxb.py`, V1354's CPMMLI01) | 32 / 12 |
| regress | `b = regress(y, X)`, double | `regress.bin` (`make_regcorr.py`, CPMRGB01) | 28 / 12 |
| corr | `corr(X, y, 'type', t)`, `partialcorr(X, y, Z, 'type', t)` | `corr.bin` (`make_regcorr.py`, CPMCOR01) | 35 / 15 |
| lasso | `lasso(X, y, 'Alpha', a, 'CV', 10)` on V1386's twister data | `lasso_cases.csv` (`make_lasso.py`) | 15 / 3 |
| hotelling | Yale `T2Hot2ihe(X, n1, n2, 0.05)` (b903f83, unchanged) | `hotelling.json` (`make_hotelling.py`, V1374 layout) | 36 / 12 |

Shapes are Kit A's training sizes (899–1,800 rows), OHBM's `[sumpos, sumneg, 1]` designs including empty edge
sets (rank deficient), Yale's one-predictor feature, integer scores (ties), planted outliers, p-value
neighbourhoods of 0.01 and 0.05 at Kit A's degrees of freedom, lasso widths up to 5,300 (T0's per-fold
selections) and Hotelling groups of 1,000–2,000 rows at widths 1–6. Kit C plants no NaN or Inf.

## Files

- Generators: `make_rfxb.py`, `make_regcorr.py`, `make_lasso.py`, `make_hotelling.py` (stdlib, SHAKE-256), each
  byte-identical to the private copy; the job regenerates the inputs and requires `inputs.sha256` (holdout) or
  `smoke.sha256`.
- `capture_v1443.m`: one repetition of every case, V1427's `words/fields/status` layout.
- `run_v1443.m` / `run_v1443_clean.m`: V1433's drivers with Kit C's collect-all preflight (every called function
  printed with where it resolves; one failure listing all that are missing or shadowed).
- Gate files, byte-identical to `direct_cpm_cv_v1433_effective`: `capture_entry.m`, `check_effective_mkl.m`,
  `clean_entry.m`, `effective_warmup.m`, `hash_loaded.py`, `mkl_probe.c`, `run_receipt.m`, `verify_effective.py`,
  `wrapper_static.sh`, `wrapper_target.c`, `wrapper_target.py`. `pair_gate.py` adds only a `v1443` suite entry
  (V1427 layout, 186/69 cases from `CPM_V1443_MODE`) and its classification.
- `upstream.sha256`: Yale's `matlab/oop/HotellingT2/T2Hot2ihe.m` at b903f83, fetched into this folder by the job
  (no `addpath` in the clean run).

## Fix after smoke run 49407566059 (attempt 1, head bd6a4953; never rerun)

That smoke produced no MATLAB data. Three faults in this kit, all fixed together:
1. **ubuntu-22.04 refused its inputs** (`corr.bin: FAILED`, replicas 4, 5 and 7). `make_regcorr.py` used Python's
   `sum()` on floats, which is compensated from Python 3.12 and plain in 3.10, so the two images built different
   `corr.bin` bytes. It now sums left to right in a loop and squares with `x*x`. The generators were checked to give
   identical bytes for all seven inputs, holdout and smoke, on Python 3.9, 3.12 and 3.14. Only `corr.bin` changed
   (new pins in `inputs.sha256` and `smoke.sha256`).
2. **ubuntu-24.04 stopped at `pair_gate.py begin-clean`** (`Is a directory: input/lasso`, replicas 3 and 5): the gate
   hashes `input/` as flat files. The lasso lists are now written straight into `input/`.
3. **`pair_gate.py finish` would have refused every job**: its V1427 check wants one `fields` row per returned case,
   and a Kit C case returns several (robustfit: `b` plus 17 `stats` fields). The `v1443` suite now allows one or
   more contiguous rows per returned case; V1427 keeps its one-row rule.
