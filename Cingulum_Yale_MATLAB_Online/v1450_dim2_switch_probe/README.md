# V1450 dim2 switch probe: when MATLAB `sum`/`mean` along dimension 2 and 3 switch from serial to 1,024-blocks (one thread, record only)

Synthetic inputs only (no patient data). A **disclosed, record-only** probe on genuine MathWorks MATLAB R2026b
Update 1 (`release: R2026bU1`, `26.2.0.3433840 (R2026b) Update 1`) on an approved AMD EPYC 7763 or 9V45 runner,
one thread, effective-MKL Gate B (clean ×2, probed ×2 in the battery process), exactly as V1447. V12 stays SEALED.
**Nothing here is scored.** The words are recorded so that the private fitter can find which registered rule
chooses MATLAB's order (design a-8ce2adba075f, lead rulings m1a277f30dab64f6). If exactly one rule fits every
word, it becomes V1448's, tested blind on fresh shapes and seeds.

**Why:** V1447 (run 49455356219, 31 approved jobs, one words digest) found that every `sum(X,2)`, `mean(X,2)`,
`sum(X,3)` and `mean(X,3)` word it recorded is either the serial order (S, PR8c's rule) or 1,024-term blocks
(B1024), but neither one fits all 417 cases (fit verdict STOP). B1024 misses exactly 10 cases, all at 2,047
columns with 8 rows or fewer, where S fits. From 44 rows, and at every length from 2,048, B1024 fits. Below 1,026
terms the two orders give the same words. So the open question is the rule that picks S or B1024 for N outputs of
length L with 1,026 ≤ L ≤ 2,047, and V1447 has no case with 9 to 43 rows there, nor any dim-3 case.

**Fixed before dispatch:** the private rule registry (`tests/parity/v1450_dim2_switch/` in the engine repo:
row-count thresholds RT<r0>, element-count thresholds ET<E0>, each with an optional lower length bound @Llo, and
every rule checked mechanically against V1447's per-case table) and its fitter merge before this probe is
dispatched. The lead cites that merge commit in the dispatch log.

**CPU guard, draws and installed products:** as V1447. Exact model strings `AMD EPYC 7763 64-Core Processor` or
`AMD EPYC 9V45 96-Core Processor`. 1 shard × 2 OS × 40 replicas (smoke: 8), no fill rule, attempt 1 only, never
rerun (lead ruling D5). `Statistics_and_Machine_Learning_Toolbox Bioinformatics_Toolbox` (V1450 itself needs none).

## Inputs

`make_dim2switch.py probe|smoke input/` writes four masters `p_<dist>.bin` (`CPMDIM01`, u64 M, M binary64 words;
M = 4,194,305 in both modes) and `cases.json`. The constructions are byte copies of V1447's `make_dim2probe.py`
(`fz`, `an`, `cx`, `az`), under the new key `CPMV1450|<dist>|<mode>|<chunk>`. The V1447, V1444 and holdout keys are
never used. `cx` and `az` are written because `capture_v1450.m` (V1447's capture, renamed) reads every master, but
no V1450 case uses them. Stdlib only, exact operations, no float `sum`/`fsum`: the bytes are the same on Python
3.9 to 3.14, and the job requires `inputs.sha256` (probe) or `smoke.sha256`. The inputs are rebuilt in every job
and never uploaded.

MATLAB builds each case's array by indexing and `reshape` only, as in V1447: element k (0-based, column-major) of X
is `master(1+mod(offset+k,M))`; then the −0 rows; then one call.

**Offsets (lead ruling D2).** Near 1,026 terms S and B1024 differ only in how the last terms associate, so a fixed
offset can give a case on which both orders return the same words, and that case says nothing about the rule.
Case k starts at `((k−1)·104,729 + seek·7,919) mod M`, where `seek` is the first j ≥ 0 at which at least one output
that is not all −0 has different S and B1024 words (for `mean`, after the one division by L). The generator forms
both sums in pure Python, strictly left to right. In the probe, 765 cases separate at seek 0, and 6 need a later
one (ids 1, 2, 6, 565, 732, 753: seeks 1, 2, 1, 1, 9, 2, all at 1,026 terms). In the smoke, 15 separate at 0 and
1 at seek 1. `test_every_case_separates_at_its_first_seek` checks every case, the F controls included, with an
independent formulation of the two sums.

## Cases (one global numbering, probe 771 / smoke 16; all `record_only`, all in scope)

| Part | Family | MATLAB | Shapes | Cases (words) |
|---|---|---|---|---|
| A | `lad` | `sum(X,2)`, fz | ladders: rows 2 to ⌊90,068/L⌋+1 at L ∈ {1,026, 1,100, 1,365, 1,500, 1,638, 1,821, 2,000, 2,046, 2,047} | 529 (17,378) |
| B | `mean` | `mean(X,2)`, fz | rows 9 to 43 at 2,047; rows 2 and 3 at every ladder L | 53 (955) |
| C | `an` | `sum(X,2)`, an (positive terms, no cancellation) | ladders at L ∈ {1,100, 2,047} | 125 (4,436) |
| D | `zero` | `sum(X,2)` and `mean(X,2)`, fz, rows r ≡ 1 (mod 4) all −0 | rows {8, 9, 16, 44} × L ∈ {1,100, 1,638, 2,047} | 24 (462) |
| E | `d3` | `sum(X,3)` and `mean(X,3)`, fz | a×b ∈ {1×2, 2×1, 2×2, 3×3, 3×5, 4×11} × c ∈ {1,026, 1,500, 2,047} | 36 (456) |
| F | `ctl` | `sum(X,2)`, fz, controls | rows {2, 8, 9, 44} at 2,048 (B1024 under every rule) | 4 (63) |

The ladders cover rows 9 to 43 at 2,047 (unobserved in V1447), 2 and 3 rows at every length, and N·L ladders
that straddle every element-count threshold V1447 leaves open, (16,376, 90,068]; 10 × 1,638 = 16,380 and
9 × 1,821 = 16,389 straddle 2^14 most closely. In total: 771 cases, 23,750 words and about 34.2 M array
elements per repetition (V1447: 1.18 M words, 3.19 G elements). The largest array is 45 × 2,047.

**Smoke (16 cases, run first):** every op, both masters used, the dim-2 −0 assignment, dim 3, both controls,
the largest array (45 × 2,047) and the most rows (88 × 1,026). Its purpose is to check the harness, the counts and
the time. `capture_v1450.m` prints each case's build and call time and MATLAB's peak resident memory so far
(VmHWM) to the job log only, as V1447's does.

Every result is written under the field name `record_only`. `pair_gate.py` checks each field name against its
class in `cases.json` and requires clean == probed.

## Files (lead ruling D4: V1447's kit, copied with a declared rename map)

The rename map, applied in order: `v1447_dim2_probe` → `v1450_dim2_switch_probe`, `V1447_DIM2_PROBE` →
`V1450_DIM2_SWITCH`, `v1447-dim2-probe` → `v1450-dim2-switch`, `make_dim2probe.py` → `make_dim2switch.py`,
`1447` → `1450`.

- `capture_v1450.m`: V1447's capture, renamed, nothing else changed.
- `run_v1450.m` / `run_v1450_clean.m`: V1447's drivers, renamed, with the counts 771 / 16.
- Gate files, byte-identical to V1447's (and V1444's): `capture_entry.m`, `check_effective_mkl.m`,
  `clean_entry.m`, `effective_warmup.m`, `hash_loaded.py`, `mkl_probe.c`, `run_receipt.m`, `verify_effective.py`,
  `wrapper_static.sh`, `wrapper_target.c`, `wrapper_target.py`.
- `pair_gate.py`: V1447's, plus an additive `v1450` suite (771/16 cases from `CPM_V1450_MODE`, every field
  `record_only`) and check_provenance's `V1450_DIM2_SWITCH_<MODE>` branch, placed first. Every suite's branch is
  listed in the file and tested. Without the V1450 branch, `finish` refuses a V1450 job with
  `PAIR_REFUSED: 'NoneType' object has no attribute 'upper'`, the defect of V1447 smoke run 49450187081; a test
  runs that mutant.
- `make_dim2switch.py`: the generator (a new file; its constructions are byte copies of V1447's).
- `test_v1450_kit.py` (run `python3 -I -B test_v1450_kit.py`, plus `-O`, on 3.9 and 3.14): the constructions are
  byte copies and no older key appears; the inputs match the pins on this Python; every case separates at its
  first seek; the case table is the design's; the runners' and the gate's counts match the generator; **every
  copied file equals V1447's after the rename map** (`test_harness_equals_v1447_after_rename`); `pair_gate.py`
  only adds to V1447's; `finish` runs end to end on a fabricated V1450 job in both modes, and refuses it with the
  V1450 branch dropped; the two workflows are V1447's pair after the rename map, with only the two name lines,
  the design line, pins and counts changed.
- 20 pinned files.
- Workflows: `matlab-r2026b-v1450-dim2-switch-smoke.yml` (8 draws per OS, smoke seeds) and
  `matlab-r2026b-v1450-dim2-switch.yml` (40 per OS, the probe). Smoke first. The lead dispatches both, after
  V1449's probe, and never alongside another 2 × 40 MATLAB run.
