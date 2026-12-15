# V1452 dim2 window probe: MATLAB `sum`/`mean` along dimension 2 and 3 over the window V1447 + V1450 leave open (one thread, record only)

Synthetic inputs only (no patient data). A **disclosed, record-only** probe on genuine MathWorks MATLAB R2026b
Update 1 (`release: R2026bU1`, `26.2.0.3433840 (R2026b) Update 1`) on an approved AMD EPYC 7763 or 9V45 runner,
one thread, effective-MKL Gate B (clean ×2, probed ×2 in the battery process), exactly as V1447 and V1450. V12
stays SEALED. **Nothing here is scored.** The words are recorded so that the private fitter can (1) find which
registered rule chooses MATLAB's order, for each of the four op forms on its own (sum2 primary), and (2) write the per-(op, N, L) table of the window, which is the
authoritative record whatever the verdict (design a-bb6528c5e0f0, lead ruling m1a2782e77c88fc6, lead review
m1a278468d2b137d).

**Why:** V1447 (run 49455356219) and V1450 (run 49468569964, 28 approved jobs, one words digest) found that every
`sum(X,2)`, `mean(X,2)`, `sum(X,3)` and `mean(X,3)` word they recorded is either the serial order (S) or 1,024-term
blocks (B1024). V1450's registered fit was STOP: no row-count or element-count rule fits. One rule found after the
words were seen fits V1447 417/417, V1450's smoke 16/16 and its probe 771/771: S iff L < 2,048 and (N ≤ 15 or
N·L < E), with E in (19,800, 20,520]. Any rule that agrees with all of that can still differ only in a finite
region: below L 1,026 the two orders give the same words; N ≤ 15 is S at seven lengths; from L 1,365 B starts at
N 16; at L 2,048 B starts at N 2. What is left is N ≥ 16 at L 1,026 to 1,364. V1452 records that region at
**every** (N, L) for `sum(X,2)` with N 16 to 24, plus N 25 to 88 at every 16th length, so the record stands
whether the clause is a product or not. For `mean(X,2)`, `sum(X,3)` and `mean(X,3)` it records every shape where E
can still matter (N 16 to 20 with 19,800 < N·L ≤ 20,520, 167 shapes) as well, so each op's own cases pin E without
leaning on sum2's.

**Fixed before dispatch:** the private rule registry (`tests/parity/v1452_dim2_window/` in the engine repo: the
family H<r0>,<E0> with r0 ∈ {15, 16, 17}, one E0 per class of the grid's products in (19,800, 20,520], every rule
checked mechanically against V1447's and V1450's per-case tables) and its fitter merge before this probe is
dispatched. The lead cites that merge commit in the dispatch log.

**CPU guard, draws and installed products:** as V1450. Exact model strings `AMD EPYC 7763 64-Core Processor` or
`AMD EPYC 9V45 96-Core Processor`. 1 shard × 2 OS × 40 replicas (smoke: 12), no fill rule, attempt 1 only, never
rerun (lead ruling D5). `Statistics_and_Machine_Learning_Toolbox Bioinformatics_Toolbox` (V1452 itself needs none).

## Inputs

`make_dim2window.py probe|smoke input/` writes four masters `p_<dist>.bin` (`CPMDIM01`, u64 M, M binary64 words;
M = 4,194,305 in both modes) and `cases.json`. The generator is V1450's `make_dim2switch.py` after the rename map,
except its docstring, grid constants and `shapes()` (a test checks every other function byte for byte), so the
constructions are V1447's and V1450's (`fz`, `an`, `cx`, `az`) under the new key `CPMV1452|<dist>|<mode>|<chunk>`.
The V1447, V1450, V1444 and holdout keys are never used. Every V1452 case uses `fz`; `an`, `cx` and `az` are
written because `capture_v1452.m` (V1450's capture, renamed) reads every master. Stdlib only, exact operations, no
float `sum`/`fsum`: the bytes are the same on Python 3.9 to 3.14, and the job requires `inputs.sha256` (probe) or
`smoke.sha256`. The inputs are rebuilt in every job and never uploaded.

MATLAB builds each case's array by indexing and `reshape` only, as in V1447: element k (0-based, column-major) of X
is `master(1+mod(offset+k,M))`; then one call. V1452 has no −0 rows.

**Offsets (V1450's seek, kept).** Case k starts at `((k−1)·104,729 + seek·7,919) mod M`, where `seek` is the first
j ≥ 0 at which at least one output has different S and B1024 words (for `mean`, after the one division by L). Every
probe case (4,033) and every smoke case (16) separates at seek 0. The weakest cases are at L = 1,026, where the two
orders differ only in how the last two terms associate: T `sum(X,3)` 1 × 17 × 1,026 has 1 separating output,
W 22 × 1,026 has 2. `test_every_case_separates_at_its_first_seek` checks every case with an independent
formulation of the two sums.

## Cases (one global numbering, probe 4,033 / smoke 16; all `record_only`, all in scope)

| Part | Family | MATLAB | Shapes | Cases (words) |
|---|---|---|---|---|
| W | `win` | `sum(X,2)` | rows 16 to 24 × **every** L from 1,026 to 1,364 | 3,051 (61,020) |
| M | `mean` | `mean(X,2)` | rows 16 to 20 × every 16th L (1,026 to 1,362), plus Lb − 1, Lb, Lb + 1 for rows 16 to 19, where Lb = ⌈20,480 / N⌉ (1,280, 1,205, 1,138, 1,078), plus every L with 19,800 < N·L ≤ 20,520 (167 shapes) | 265 (4,682) |
| T | `d3` | `sum(X,3)`, `mean(X,3)` | a×b ∈ {4×4, 1×17, 3×6, 19×1, 4×5} × M's lengths for N = a·b | 530 (9,364) |
| R | `d3r0` | `sum(X,3)`, `mean(X,3)` | a×b ∈ {2×8, 5×4, 5×6, 43×1} × c ∈ {1,365, 1,638, 2,047}: the row threshold for dim 3 | 24 (654) |
| U | `upper` | `sum(X,2)` | rows {25, 32, 44, 64, 88} × every 16th L (design D2) | 110 (5,566) |
| F | `ctl15`, `ctl` | `sum(X,2)` | rows 15 × every 8th L from 1,026 to 1,362, and at 1,365 and 2,047; rows 16 to 19 at 2,047 and 2,048 | 53 (815) |

All inputs use `fz`. In total: 4,033 cases, 82,101 words and about 98.2 M array elements per repetition (V1450:
771 cases, 23,750 words, 34.2 M). The largest array is 88 × 1,362 (U).

**Expected cost, scaled from V1450's probe jobs by case count (× 5.2):** about 4.5 min per probe job, and at most
about 17 min even if all of V1450's slowest job (199 s) grew × 5.2, inside each MATLAB step's 35 min and the job's
150 min; about 3.0 MB per job artifact (V1450 1.17 MB), at most about 241 MB if all 80 jobs pass the CPU gate.

**Smoke (16 cases, run first):** every part and op, both ends of W (16 × 1,026 and 24 × 1,364), the predicted
boundary pairs 16 × 1,279/1,280 and 19 × 1,077/1,078, and the largest array (88 × 1,362). Its purpose is to check
the harness, the counts and the time. `capture_v1452.m` prints each case's build and call time and MATLAB's peak
resident memory so far (VmHWM) to the job log only, as V1447's and V1450's do.

Every result is written under the field name `record_only`. `pair_gate.py` checks each field name against its
class in `cases.json` and requires clean == probed.

## Files (lead ruling f: V1450's kit, copied with a declared rename map)

The rename map, applied in order: `v1450_dim2_switch_probe` → `v1452_dim2_window_probe`, `V1450_DIM2_SWITCH` →
`V1452_DIM2_WINDOW`, `v1450-dim2-switch` → `v1452-dim2-window`, `make_dim2switch.py` → `make_dim2window.py`,
`1450` → `1452`.

- `capture_v1452.m`: V1450's capture, renamed, nothing else changed.
- `run_v1452.m` / `run_v1452_clean.m`: V1450's drivers, renamed, with the counts 4,033 / 16.
- Gate files, byte-identical to V1450's (and V1444's): `capture_entry.m`, `check_effective_mkl.m`,
  `clean_entry.m`, `effective_warmup.m`, `hash_loaded.py`, `mkl_probe.c`, `run_receipt.m`, `verify_effective.py`,
  `wrapper_static.sh`, `wrapper_target.c`, `wrapper_target.py`.
- `pair_gate.py`: V1450's, plus an additive `v1452` suite (4,033/16 cases from `CPM_V1452_MODE`, every field
  `record_only`) and check_provenance's `V1452_DIM2_WINDOW_<MODE>` branch, placed first. Every suite's branch is
  listed in the file and tested. Without the V1452 branch, `finish` refuses a V1452 job with
  `PAIR_REFUSED: 'NoneType' object has no attribute 'upper'`, the defect of V1447 smoke run 49450187081; a test
  runs that mutant.
- `make_dim2window.py`: the generator (V1450's after the rename map, with a new grid).
- `test_v1452_kit.py` (run `python3 -I -B test_v1452_kit.py`, plus `-O`, on 3.9 and 3.14): the generator is
  V1450's outside its grid and no older key appears; the inputs match the pins on this Python; every case separates
  at its first seek; the case table is the design's, restated independently; the runners' and the gate's counts
  match the generator; **every copied file equals V1450's after the rename map**
  (`test_harness_equals_v1450_after_rename`); `pair_gate.py` only adds to V1450's; `finish` runs end to end on a
  fabricated V1452 job in both modes, and refuses it with the V1452 branch dropped; the two workflows are V1450's
  pair after the rename map, with only the two name lines, the design line, the smoke's draw list, pins and
  counts changed.
- 20 pinned files.
- Workflows: `matlab-r2026b-v1452-dim2-window-smoke.yml` (12 draws per OS, smoke seeds) and
  `matlab-r2026b-v1452-dim2-window.yml` (40 per OS, the probe). Smoke first. The lead dispatches both, never
  alongside V1451 or another 2 × 40 MATLAB run.
