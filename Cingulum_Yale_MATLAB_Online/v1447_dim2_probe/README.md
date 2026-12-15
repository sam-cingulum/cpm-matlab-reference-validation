# V1447 dim2 probe: MATLAB `sum`/`mean` along dimension 2 and 3 (one thread, record only)

Synthetic inputs only (no patient data). A **disclosed, record-only** probe on genuine MathWorks MATLAB R2026b
Update 1 (`release: R2026bU1`, `26.2.0.3433840 (R2026b) Update 1`) on an approved AMD EPYC 7763 or 9V45 runner,
one thread, effective-MKL Gate B (clean ×2, probed ×2 in the battery process), exactly as V1444. V12 stays SEALED.
**Nothing here is scored.** The words are recorded so that the private fitter can find MATLAB's order (design
a-49a0fd4003e7, lead rulings m1a2775ce476c4f0). If exactly one registered order fits every word, it is tested
blind by the separate, sealed V1448 (`v1448_dim2_firstblind/`).

**Why:** V1444's smoke showed that MATLAB's `sum(X,2)` on 2 × 89,000 matches neither PR8c's serial row sum
(measured only to 379 columns) nor the 4,096-block rule. Only 1,024-column blocks fit those 6 words. That is
one shape with 2 rows: the block width
could depend on the rows, the columns or the memory layout. `mean(X,2)` above 379 columns, and `sum`/`mean`
along dimension 3 above 1,000 pages, are unmeasured.

**Fixed before dispatch:** the private candidate registry (50 orders in 10 families) and its fitter merge before
this probe is dispatched. The lead cites that merge commit in the dispatch log.

**Scope (lead condition (c)):** part D (n × n with n > 379) is outside graph scope (268/379 nodes). It is
labelled `out_of_scope` in `cases.json` and in the record, and no claim widens from it. No claim widens from any
other V1447 word either, because the probe is record-only.

**CPU guard, draws and installed products:** as V1444. Exact model strings `AMD EPYC 7763 64-Core Processor` or
`AMD EPYC 9V45 96-Core Processor`. 1 shard × 2 OS × 40 replicas, no fill rule, attempt 1 only, never rerun.
`Statistics_and_Machine_Learning_Toolbox Bioinformatics_Toolbox` (Kit C's list; V1447 itself needs none).

## Inputs

`make_dim2probe.py probe|smoke input/` writes four masters `p_<dist>.bin` (`CPMDIM01`, u64 M, M binary64 words;
M = 4,194,305 = 2^22+1 = 5 × 838,861 in both modes) and `cases.json`. The constructions are byte copies of
`make_v1444p.py`'s (`fz`, `an`, `cx`, `az`), under the new key `CPMDIM2PROBE01|<dist>|<mode>|<chunk>`. The V1444
holdout key is never used. Stdlib only, exact operations, no float `sum`/`fsum`: the bytes are the same on Python
3.9 to 3.14, and the job requires `inputs.sha256` (probe) or `smoke.sha256`. The inputs are rebuilt in every job
and never uploaded.

MATLAB builds each case's array by indexing and `reshape` only. Element k (0-based, column-major) of X is
`master(1+mod(offset+k,M))`, filled in chunks of at most 8M elements. Then the rows (dim 2) or positions (dim 3)
r, 0-based, with `mod(r,zero_mod)==zero_rem` are set to −0 by assignment. Then one call. M = 5 × 397 × 2,113;
for every case's output count N, gcd(N, M) is 1 or 5 (a test checks each case), so no row repeats a master
element within 838,861 terms, and every probe row is made of distinct master positions.

## Cases (one global numbering, probe 417 / smoke 29; all `record_only`)

| Part | Family | MATLAB | Shapes | Cases (words) |
|---|---|---|---|---|
| A | `d2s` | `sum(X,2)`, fz | R ∈ {2, 3, 4, 8, 44, 379, 1,200} × 14 C | 98 (22,960) |
| A | `d2s` | `sum(X,2)`, an and cx | R ∈ {2, 44, 379} × 14 C | 84 (11,900) |
| A | `d2m` | `mean(X,2)`, fz | R ∈ {2, 379} × 14 C | 28 (5,334) |
| A | `d2z` | `sum(X,2)` and `mean(X,2)`, fz with rows r ≡ 1 (mod 4) all −0 | R ∈ {2, 8, 379} × 14 C | 84 (10,892) |
| B | `ccpm` | `mean(X,2)`, edges × subjects, rows r ≡ 0 (mod 97) all −0 | R ∈ {35,778, 71,631} × C ∈ {380, 1,000, 1,024, 1,025, 1,200, 2,000} | 12 (644,454) |
| C | `d3` | `sum(X,3)` and `mean(X,3)`, fz and positions ≡ 1 (mod 4) all −0 | a×b ∈ {1×2, 2×1, 2×2, 3×5, 44×44} × c ∈ {1,023, 1,024, 1,025, 2,048, 4,096} | 100 (39,180) |
| C | `nbr` | `sum(X,3)` (and `mean` at 1,025), `normalise_by_random` shapes | 268×268×{1,023, 1,024, 1,025}; 379×379×1,025 | 5 (430,937) |
| D | `gD` | `sum(X,2)`, n × n, **out of graph scope** | n ∈ {380, 1,023, 1,024, 1,025, 2,048, 4,096} | 6 (9,596) |

C (part A) = {380, 1,023, 1,024, 1,025, 2,047, 2,048, 2,049, 4,096, 35,778, 71,631, 88,999, 89,000, 89,001,
143,641}: every candidate block width and threshold is straddled. In total that is 417 cases, 1,175,253 words
(about 9.4 MB) and about 3.19 G array elements per repetition. The largest array is 1,200 × 143,641 (1.38 GB).

**Smoke (29 cases, run first):** R ∈ {2, 379} × C ∈ {1,023, 1,025, 89,000}, fz and the mod-4 −0 rows, `sum` and
`mean` (24 cases); one cCPM case (35,778 × 1,025); two dim-3 cases (44 × 44 × 1,025: `sum`, and `mean` with the
mod-4 −0 positions, so every op and every −0 branch the probe uses is reached). It also carries **the probe's
two largest arrays** (1,200 × 143,641 `sum(X,2)` and 379 × 379 × 1,025 `sum(X,3)`), so it measures peak memory and
the slowest builds. Its purpose is to check the harness, the counts and the time. `capture_v1447.m` prints each
case's build and call time, and MATLAB's peak resident memory so far (VmHWM from /proc/self/status), to the job
log (not to the record; `test_vmhwm_reaches_the_job_log_only`). If one repetition of the probe would exceed 6
minutes, the first to go are the 379 × 379 × 1,025 `sum(X,3)` case (id 411), then the 14 fz 1,200-row `sum(X,2)`
cases (ids 85–98, every part A length). The an and cx rows stop at 379 rows, so none of them is 1,200 rows. Any such
drop is a kit change, reviewed by the lead before the probe is dispatched (lead ruling 3).

Every result is written under the field name `record_only`. `pair_gate.py` checks each field name against its
class in `cases.json` and requires clean == probed.

## Files

- `make_dim2probe.py`: the generator. `capture_v1447.m`: one repetition of every case, V1427's
  `words/fields/status` layout.
- `run_v1447.m` / `run_v1447_clean.m`: V1444's drivers with V1447's names, mode (`CPM_V1447_MODE`: `probe` or
  `smoke`), counts and collect-all preflight (`sum`, `mean`, `reshape`, `mod`, `typecast`, `zeros`, `ind2sub`,
  `jsondecode`, `fileread`, `fread`, `evalc`, `lastwarn`).
- Gate files, byte-identical to `v1444_sum89k/`'s: `capture_entry.m`, `check_effective_mkl.m`, `clean_entry.m`,
  `effective_warmup.m`, `hash_loaded.py`, `mkl_probe.c`, `run_receipt.m`, `verify_effective.py`,
  `wrapper_static.sh`, `wrapper_target.c`, `wrapper_target.py`. `pair_gate.py` is V1444's plus an additive
  `v1447` suite (417/29 cases from `CPM_V1447_MODE`, every field `record_only`).
- `test_v1447_kit.py` (run `python3 -I -B test_v1447_kit.py`, plus `-O`): the constructions are byte copies of
  V1444's and no V1444 key appears; the inputs match the pins on this Python; the case table matches the design;
  the runners' and the gate's counts match the generator; the 11 gate files are `cmp`-identical to V1444's;
  `pair_gate.py` only adds to V1444's; and **the two workflows differ from V1444's pair only in folder, suite,
  generator, pins and counts** (lead condition (b)).
- 20 pinned files.
- Workflows: `matlab-r2026b-v1447-dim2-probe-smoke.yml` (8 draws per OS, smoke seeds) and
  `matlab-r2026b-v1447-dim2-probe.yml` (40 per OS, the probe). Smoke first. The lead dispatches both, after the
  V1444 holdout, and never alongside another 2 × 40 MATLAB run.
