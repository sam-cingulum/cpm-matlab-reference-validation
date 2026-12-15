# V1444 sum89k: MATLAB `sum` and `mean` of 89,000 or more terms (one thread)

Synthetic inputs only (no patient data). Original-only firstblind on genuine MathWorks MATLAB R2026b Update 1
(`release: R2026bU1`, `26.2.0.3433840 (R2026b) Update 1`) on an approved AMD EPYC 7763 or 9V45 runner, one
thread, effective-MKL Gate B (clean ×2, probed ×2 in the battery process). V12 stays SEALED. The forecast is
frozen privately before any acquisition; this folder never reads it.

**Scope:** one-thread MATLAB only (`-singleCompThread`), the existing stamp scope. MATLAB's multi-thread `sum`
words differ from 90,000 terms up (run 45827566598, t1 vs t4). That is recorded, never certified, by the separate
thread lane `v1446_sum89k_threads/`.

**Installed products:** `Statistics_and_Machine_Learning_Toolbox Bioinformatics_Toolbox`, Kit C's list verbatim
(lead ruling m1a276d61f94caea). `nanmean` is the Statistics toolbox's; nothing else here needs a toolbox.

**CPU guard:** exact model strings only, `AMD EPYC 7763 64-Core Processor` or `AMD EPYC 9V45 96-Core Processor`,
ending the line. Draws: 1 shard × 2 OS × 40 replicas; no fill rule; attempt 1 only, never rerun.

## Inputs

`make_v1444p.py holdout|smoke input/` writes six master vectors `p_<dist>.bin` (`CPMSUM01`, u64 M, M binary64
words; M = 4,194,305 = 2^22+1 for the holdout, 179,700 for the smoke) and `cases.json`. Stdlib only (SHAKE-256),
`+ - * /`, `floor`, `sqrt` and `abs` in fixed-order loops, never `sum()` or `fsum` on floats: the bytes are the
same on Python 3.9 to 3.14, and the job requires `inputs.sha256` (holdout) or `smoke.sha256`. The inputs are
rebuilt in every job and never uploaded.

| dist | values |
|---|---|
| `fz` | Fisher-z-like, symmetric, heavy-tailed |
| `an` | \|Irwin-Hall(12) − 6\| + 0.05, positive (edge-strength-like) |
| `hm` | 1/(1 + floor(u·2^20)), wide exponent range |
| `cx` | cancelling pairs a, −a(1 + k·2^−40) at 2^30 |
| `nz` | `fz` values with −0 runs that fill, straddle and end 4,096-blocks |
| `az` | every word −0 |

Every case takes a slice of one master by indexing (`first:first+count-1`), optionally plants NaN by index
assignment at the runs listed in `cases.json`, uses it as a column, a row (`x.'`), `reshape(x,rows,cols)` or
`reshape(x,rows,cols).'`, and makes one call.

## Cases (one global numbering, holdout 417 / smoke 35)

Lengths: 88,999, 89,000, 89,001, 93,095, 93,096 and 89,253 as prefixes (each rule boundary isolated), and
100,000, 143,262, 143,641, 179,700, 1,000,000 and 4,194,305 as suffixes.

| Family | MATLAB | Class | Holdout cases (words) | Smoke |
|---|---|---|---|---|
| `vsum` | `sum(x)`, row and column | scored | 144 (144) | 12 |
| `vmean` | `mean(x)`, row and column; fz, an, cx, az | scored | 96 (96) | 8 |
| `msum1` | `sum(reshape(x,R,C),1)`, R ≥ 88,999 rows | scored | 36 (420) | 1 |
| `msum2` | `sum(reshape(x,R,C).',2)`, rows of ≥ 88,999 terms | **record only** | 36 (420) | 1 |
| `msum2s` | `sum(reshape(x,C,R),2)`, strided rows | **record only** | 6 (27) | 2 |
| `osum` | `sum(x,'omitnan')` | **record only** | 66 (66) | 5 |
| `omean` | `mean(x,'omitnan')` | **record only** | 24 (24) | 2 |
| `omean1` | `mean(reshape(x,R,C),1,'omitnan')` | **record only** | 4 (62) | 2 |
| `nanmean` | `nanmean(x)`, vector and matrix | **record only** | 5 (34) | 2 |

Scored: 276 cases, 660 words. **Record only**: 141 cases, 633 words: the 42 `msum2`/`msum2s` cases (447 words)
and, by lead ruling m1a276d61f94caea item 2, 99 omitnan/nanmean cases (186 words), NaN-free and NaN-planted.
`sum(X,2)` is record only since smoke 49427031572 (lead ruling m1a2771710206276): MATLAB's 2 × 89,000 row sums matched neither the serial rule (cpm-graph's PR8c `row_sum`, measured only to 379 columns) nor the 4,096-block rule; of 164 orderings tried, only 1,024-column blocks, serial inside and across, fit all 4 words (a hypothesis). **GAP: `sum(X,2)` with ≥ 2 rows and > 379 columns is unmeasured.**
The planted patterns are `heavy` (singles at 1, 2, 44, 4,096, 4,097, 88,999, 89,000 and
the end; one whole 4,096-block, elements 8,193–12,288; a 200-element run across the boundary of blocks 5 and 6),
`light` (1, 4,097 and the end) and `all`. Record-only results are written under the field name `record_only`
(scored ones under `words`); `pair_gate.py` checks every case's field name against its class in `cases.json` and
requires clean == probed for both classes alike. **The scorer ignores `record_only`; those words are unscored.**

The smoke (21 scored cases, 22 words; 14 record-only, 20 words) exercises every (op, orient, NaN pattern,
class) combination the holdout uses, so the smoke run reaches every MATLAB branch the holdout will; the private
`test_make_v1444p.py` refuses a generator whose smoke misses one.

## Files

- `make_v1444p.py`: the generator, byte-identical to the private copy (the private side `cmp`s the two).
- `capture_v1444.m`: one repetition of every case, V1427's `words/fields/status` layout.
- `run_v1444.m` / `run_v1444_clean.m`: Kit C's drivers with V1444's collect-all preflight (`sum`, `mean`,
  `nanmean`, `reshape`, `transpose`, `jsondecode`, `fileread`, `fread`, `typecast`, `evalc`, `lastwarn`).
- Gate files, byte-identical to `direct_cpm_cv_v1433_effective`: `capture_entry.m`, `check_effective_mkl.m`,
  `clean_entry.m`, `effective_warmup.m`, `hash_loaded.py`, `mkl_probe.c`, `run_receipt.m`, `verify_effective.py`,
  `wrapper_static.sh`, `wrapper_target.c`, `wrapper_target.py`. `pair_gate.py` is Kit C's plus a `v1444` suite
  (417/35 cases from `CPM_V1444_MODE`, one fields row per case, the field-class check).
- No Yale source, so no `upstream.sha256`: 19 pinned files.
- Workflows: `matlab-r2026b-v1444-sum89k-smoke.yml` (8 draws per OS, smoke seeds) and
  `matlab-r2026b-v1444-sum89k-effective-mkl.yml` (40 per OS, holdout). Smoke first.

## What the score means (for the write-up)

The forecast for this battery comes from models, so on its own V1444 certifies cpm-graph's `vector_sum` /
`column_sums` / `row_sum` rules and the independent re-implementation frozen beside them, **not** cpm-core. It
covers the CPM engine only once the `finite_sum` fix PR (if Sam approves it) adds a guard that rebuilds V1444's
`vsum`, `vmean` and `msum1` words from cpm-core's certified `finite_sum` path (and robustfit's `matlab_sum` where it
applies) and matches the frozen V1444 digest. The `msum1` rows and the 1,025-block length are
extrapolations of measured rules; a miss there is a gap on record, reported as a STOP and never re-forecast.
