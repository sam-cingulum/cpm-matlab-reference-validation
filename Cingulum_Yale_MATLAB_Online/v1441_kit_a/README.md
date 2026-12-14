# V1441 Kit A: cpm_main, OHBM K-fold and Yale OOP cpm/cross at workspace scale

Synthetic inputs only (no patient data). Original-only firstblind on genuine MathWorks MATLAB R2026b Update 1
(`release: R2026bU1`, `26.2.0.3433840 (R2026b) Update 1`, LAPACK `8924853d…` and BLAS `54ad67e4…` enforced) on
an approved AMD EPYC 7763 or 9V45 runner, one thread, effective-MKL Gate B (clean ×2, probed ×2 in the battery
process). V12 stays SEALED. The Rust forecast is frozen privately (cingulumtechnology/cingulum-cpm,
`tests/parity/v1441_kit_a`) before any acquisition; this folder never reads it.

**Installed products:** `Statistics_and_Machine_Learning_Toolbox Bioinformatics_Toolbox` (lead ruling after V1440
run 1; OHBM and the OOP classes call `crossvalind`/`cvpartition`, `corr`, `partialcorr`, `regress`, `robustfit`,
`lasso`, `polyfit`).

**CPU guard:** exact model strings only, `AMD EPYC 7763 64-Core Processor` or `AMD EPYC 9V45 96-Core Processor`,
ending the line.

**Scope line (lead ruling 5):** Kit A plants no NaN or Inf input. Every edge, outcome and covariate is a finite
double; constant edges (zero parcels, inactive edges) are exactly +0. OHBM's behaviour on nonfinite input is out
of this kit's scope.

## Cases (88; one list for holdout and smoke, which differ only in cohort seeds)

`cases.json` names each case's route, cohort, outcome column, arguments and shard. The Rust forecast passes the
same arguments to the cingulum-cpm CLI route (`yale-run --profile main-robust-mean | ohbm-ols-sums`,
`partial-run`, `yale-class`, `yale-cross`); `capture_v1441.m` passes them to the unchanged Yale function in the
call the route reports as its `matlab_call`. `cross_rcpm` is Yale's `cross` with model `rcpm` at the OOP
classes' exact call (they never read `options.lambda`, so it is `lasso(..., 'Alpha', 1e-6, 'CV', 10)`); the
Rust route still refuses it (#36), so its forecast comes from `run_oop`'s request (lead ruling 4).

| Shard | Cases | What |
|---|---|---|
| A1 | 3 | `cpm_main` leave-one-out at 379 × 1,000 and 268 × 1,000; OHBM Kendall at 379 × 2,000 (k 10, 1 iteration) |
| A2 | 40 | every other 379-region case |
| A3 | 45 | every 268-region case, and cross-rcpm at V1431's five uncovered lasso shapes |

Per atlas (A2 for 379, A3 for 268): `cpm_main` at k 2/5/10 and pthresh .01/.05 on 1,000, 1,200 and 2,000
subjects, a full-precision outcome, an empty selected-edge set (`y_null`, pthresh 1e-8), exactly one selected
edge (`y_one`, 1e-8) and constant edges (two zero parcels: 755 constant edges at 379, 533 at 268); OHBM Pearson
(1 and 3 iterations), the default type, Spearman and Kendall, folds MATLAB leaves uncovered (k 3 at 1,000, k 7 at
1,200), the empty-set and one-edge cases (one selected edge makes `[sumpos', sumneg', ones]` fail with
`MATLAB:catenate:dimensionMismatch`, measured in V1440 g3-05), constant edges; OHBM partial with 1–3 covariates,
Spearman, and a near-collinear pair (`motion`, `motion2 = motion + 2^-40 × noise`); OOP `cpm` with and without a
control; `cross` (cpm) and cross-rcpm on two sites sharing one layout (train 1,000, test 200; at 379 also train
1,600, test 400). V1431's shapes (A3): train 48 × 49 active edges, 52 × 53, 33 × 5, 24 × 6 and 23 × 24, thresh 1,
so the lasso design is exactly train subjects × active edges. Outcomes are integer scores 0–40 (`y_sig`, heavy
ties) unless a case names another column.

## Inputs (lead ruling 1)

`kit_a_inputs.py binary cases.json <holdout|smoke> <shard> input/` writes each cohort the shard needs:
`<cohort>.edges.f64` (subject-major binary64, edges in row-major upper-triangle order), `<cohort>.behav.f64`
(column-major) and `<cohort>.json` (the manifest). The job requires every manifest to equal its committed pin in
`manifests.sha256` (both seed sets, all 24 cohorts; the generator gives the same bytes on Python 3.9/3.10 and
3.12+) and every data file to equal its manifest's SHA-256. `capture_v1441.m` then writes each cohort's edges into
both triangles **by assignment** (the same word, sign of zero kept; diagonal +0; never `M+M.'`) and refuses the
job unless the SHA-256 of the whole nodes × nodes × subjects array equals the manifest's `full_array_sha256`. The
private freeze requires the Rust route's own array (`certified::cohort`) to give the same digest.

## Output

Per repetition, V1443's layout: `words_<rep>.bin`, `fields_<rep>.csv` (`case,field,rows,columns,class,word_bytes`)
and `status_<rep>.tsv` (`case`, `status`, `kit_case`, `error_stage`, error id/text, last warning id/text, the
call's printed text and, for OOP cases, `evaluate`'s, as UTF-8 hex). Field names are the Rust route's JSON keys:
`y_predict`, `performance`; `all_r`, `all_p`, `pred_all`, `pos_mat` (the cell's size), `pos_mat{q}`, `neg_mat`,
`neg_mat{q}`; `Y`, `coef_total`, `coef0_total`, `lambda_total`, `q_s`, `r_pearson`, `r_rank`, `mse`.

## Draws and registered runs (lead ruling m1a27694ac300404)

56 draws per OS per shard, two pre-declared unconditional runs, each attempt 1 only, never rerun, max-parallel 12:
- **run 1:** `matlab-r2026b-v1441-kit-a-run1-effective-mkl.yml`, shards A1 and A2 (224 jobs);
- **run 2:** `matlab-r2026b-v1441-kit-a-run2-effective-mkl.yml`, shard A3 (112 jobs).

Conservative odds (lower 80% Clopper–Pearson bound per stratum from V1440's 128 draws: 22.04 × 7763 .230,
22.04 × 9V45 .116, 24.04 × 7763 .116, 24.04 × 9V45 .075): P(all four OS × CPU strata) = .985 per shard, **.957
for the kit**. Expected approved jobs about 118 (39 per shard). Wall time at max-parallel 12: 32 h on the ruled
shard times (52/46/29 min per repetition on a 7763), about 24 h on this case list's estimate. The synthetic smoke
(`matlab-r2026b-v1441-kit-a-smoke.yml`, smoke seeds) has 6 draws per OS per shard (36 jobs) and certifies nothing.

## Files

- `kit_a_inputs.py`, `cases.json`: byte-identical to the private kit folder. `manifests.sha256`: the committed
  manifests of every cohort of both seed sets.
- `capture_v1441.m`: one repetition of one shard. `run_v1441.m` / `run_v1441_clean.m`: Kit C's drivers (V1433's
  structure) with Kit A's collect-all preflight (every MATLAB function the kit and the Yale/OHBM code call, printed
  with where it resolves; one failure listing all that are missing or shadowed), the shard's case count and the
  classification `V1441_KIT_A_<MODE>_<SHARD>`.
- `upstream.sha256`: V1440's pins of the 36 `.m` files of YaleMRRC/CPM b903f83 (`matlab/func`, `misc`, `oop`) and
  YaleMRRC/CPM_OHBM 708999b, fetched by the job into `upstream/`.
- Gate files, byte-identical to `direct_cpm_cv_v1433_effective`: `capture_entry.m`, `check_effective_mkl.m`,
  `clean_entry.m`, `effective_warmup.m`, `hash_loaded.py`, `mkl_probe.c`, `run_receipt.m`, `verify_effective.py`,
  `wrapper_static.sh`, `wrapper_target.c`, `wrapper_target.py`. `pair_gate.py` is V1443's with a `v1441` suite
  added (cases per shard from `CPM_V1441_SHARD`, the status header above, several fields rows per case) and its
  classification.
