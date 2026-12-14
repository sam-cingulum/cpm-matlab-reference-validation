# V1440 workspace-scale timing smoke — TIMING ONLY

**Synthetic, unregistered, certifies nothing.** No forecast exists for it, no scorer reads it, and its seeds
(1440101–1440106) are not used by any battery. It measures what the workspace-scale CPM batteries V1441 (Kit A,
fold CPM), V1442 (Kit B, ridge) and V1443 (Kit C, primitives) will cost, so their shards and timeouts are sized
from measurements rather than guesses, and the final stamp's budget too.

## What runs

Workflow `matlab-r2026b-v1440-scale-timing-smoke.yml`. Matrix: 8 case groups × ubuntu-22.04/24.04 × 4 draws.
Each job generates only its group's cohorts, then runs the group once in a clean MATLAB process and once in a
probed one (V1433's gate, one repetition per run instead of two), through unchanged upstream source:
YaleMRRC/CPM `b903f83b` (`matlab/func`, `matlab/misc`, `matlab/oop`) and YaleMRRC/CPM_OHBM `708999b8`, fetched at
run time and checked file by file against `upstream.sha256`. No upstream source is redistributed here.

| Group | Calls | Cohorts (regions × subjects) |
|---|---|---|
| 1 | `cpm_main`, 10 folds | 268 and 379 × 1,200 and 2,000 |
| 2 | `cpm_main`, leave-one-out | 268 and 379 × 1,000 |
| 3 | `kfold_cpm_withmatrix`, Pearson 10 folds × 3 iterations; Spearman 10 folds | 268 and 379 × 1,200 and 2,000 |
| 4 | `kfold_cpm_partial_withmatrix`, 3 covariates; one Kendall fold (chunked, capped) | 268 and 379 × 1,200 |
| 5 | `ridgeCPM`, λ 0.1 and automatic | 268 and 379 × 1,200 and 2,000 |
| 6 | `ridgeCPM_PCA`, 6 measures, λ omitted | 268 and 379 × 1,200 |
| 7 | OOP `rcpm` (10 folds), `cross` (cpm), Hotelling `T2Hot2ihe` 1,200 × 6 | 268 and 379 × 1,200 |
| 8 | OOP `cross` (rcpm, lasso CV 10, λ omitted) | 268 and 379 × 1,200 (train 1,000); 379 × 2,000 (train 1,600) |

The Kendall case times the first fold of `kfold_cpm_withmatrix` (OHBM lines 20–56) with its `corr(…,'type',
'Kendall')` split into chunks of 5,000 edges. It stops after 35 minutes per run and the summary extrapolates to a
whole fold; each column's result does not depend on the others.

## Inputs

`scale_inputs.py` (standard library only) writes each cohort as binary64 files: edges subject-major in squareform
order, behaviour column-major. Randomness is SHAKE-256 of a domain string; the only floating-point operations are
`+ − ×` and one `sqrt(3)`, so Python 3.10 and 3.12 write the same bytes. `inputs.sha256` pins every cohort and the
job refuses to start MATLAB if a byte differs. MATLAB rebuilds each subject's matrix the way the V1391/V1394
cohorts were built (lower triangle in column order, then `M + M.'`). Cohort model: 8 networks, two signal blocks
the behaviour depends on (about 2,500 edges pass p < 0.01 at 379 × 1,000), integer test scores 0–40 with heavy
ties, three covariates and six correlated quarter-step measures. No patient data, ever.

## What is recorded

Per cohort load and per call, in each run: wall seconds, MATLAB `cputime`, peak RSS during the piece (VmHWM after
a reset through `/proc/self/clear_refs`) and the RSS after it (`timing_1.tsv`); per job, generation seconds, input
bytes, `free` and `df` (`out_timing/job.tsv`) and a 5-second memory sample (`sampler.tsv`). Every returned output's
SHA-256 goes to `digests_1.tsv`; the clean and probed runs must write the same digests (`pair_gate.py`). Printed
text is not digested (ridgeCPM prints tic/toc times). A run stops starting calls after 125 minutes; its step times
out at 145. A call skipped by that budget in one run and not the other makes the pair gate refuse the job; the
timing is still kept.

## Gate (unchanged from V1433 except as listed)

Copied byte for byte from `direct_cpm_cv_v1433_effective` at `8848110b`: `capture_entry.m`, `clean_entry.m`,
`check_effective_mkl.m`, `effective_warmup.m`, `hash_loaded.py`, `mkl_probe.c`, `run_receipt.m`,
`verify_effective.py`, `wrapper_static.sh`, `wrapper_target.c`, `wrapper_target.py`. The binary pins (mathspec,
`mkl.so`, LAPACK `8924853d…`, BLAS `54ad67e4…`), R2026b Update 1, `-singleCompThread`, the exact-model CPU guard
and the SHA-pinned actions are V1433's. Changes: `pair_gate.py` gains a `v1440` suite (one repetition, results
`digests_1.tsv`, records `timing_1.tsv`); `run_v1440*.m` call `time_cases.m` instead of V1433's capture. From the
graph harness (`graphvar-matlab-reference` PR #2): a draw on an unapproved CPU records the refusal and ends
success, and a `verdict` job judges run health and writes the timing summary (`v1440-timing-only-summary-a1`).
Attempt 1 only; never rerun.
