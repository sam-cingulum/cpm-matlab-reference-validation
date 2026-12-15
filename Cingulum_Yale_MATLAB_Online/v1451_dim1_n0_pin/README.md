# V1451 dim1 n0-pin probe: the column count at which MATLAB's dim-1 `sum` and `mean` switch to 4,096-term blocks (one thread, record only)

Synthetic inputs only (no patient data). This is a **disclosed, record-only** probe on genuine MathWorks MATLAB R2026b
Update 1 (`release: R2026bU1`, `26.2.0.3433840 (R2026b) Update 1`). It runs on an approved AMD EPYC 7763 or 9V45
runner, on one thread, with effective-MKL Gate B (clean ×2, then probed ×2 in the battery process), exactly as
V1449. V12 stays SEALED. **Nothing here is scored.** The words are recorded so that the private fitter
(cingulum-cpm `tests/parity/v1451_dim1_n0_pin/`) can find which registered rule chooses MATLAB's order. The design
is a-66f997101c42, with lead rulings m1a2782270621ac0 and m1a27829752eb5de. That fitter's registry is merged before
this probe is dispatched.

**Why:** V1449 (probe 49463758724; 140,451 of 140,451 words, one words digest across every approved job) fitted
exactly one rule, **NS23@4097/first**. MATLAB's dim-1 sum of a k × n matrix uses four lanes over the column when
n < n0 or k < 4,097. Otherwise it uses 4,096-term blocks from term 0, each summed by four lanes, with the partials
added serially. But V1449 had no n in 17..22, so n0 is only bracketed: 16 < n0 ≤ 23. CPM sums the selected edges
of training sets of 17 to 22 subjects, so n0 must be pinned. This probe records every n from 16 to 25 at
k ≥ 4,097. It covers the double `sum(X)`, the two training gathers, `mean(X,1)` (lasso's per-predictor centring)
and the gather of a single matrix. The form census is in the private PR. If exactly one registered rule fits
every word of a form, that form's n0 is pinned. Otherwise the form stops.

**CPU guard, draws and installed products:** as V1449. The exact model strings are `AMD EPYC 7763 64-Core Processor`
and `AMD EPYC 9V45 96-Core Processor`. The probe runs 1 shard × 2 OS × 40 replicas (smoke: 8), with no fill rule,
attempt 1 only, and never a rerun (lead ruling D5). Products: `Statistics_and_Machine_Learning_Toolbox
Bioinformatics_Toolbox`.

## Inputs

`make_dim1pin.py probe|smoke input/` writes two masters, `p_ka.bin` and `p_kc.bin`, and `cases.json`. Each master
is `CPMDIM11` (V1449's magic, which the capture asserts), then a u64 M, then M binary64 words, with
M = 4,194,305 in both modes. The `ka` and `kc` constructions are byte copies of V1449's `make_dim1probe.py`
(`ka` is Kit A's edge value, and `kc` is ka − 0.125), under the new key `CPMDIM1PIN01|…`. No V1449, V1447,
V1444 or Kit A key is used. The generator is stdlib only, uses exact operations and no float `sum`/`fsum`, so
the bytes are the same on Python 3.9 to 3.14. The job requires `inputs.sha256` (probe) or `smoke.sha256`. The
inputs are rebuilt in every job and never uploaded.

Arrays, masks and gathers are built exactly as in V1449. A filled R × C array holds, at 0-based (p, r),
`master(1+mod(offset+p+R*r, M))`. A gather parent has R = k + ⌊k/3⌋ + 7 rows. The mask selects row p when
`floor((p+1)*t/R) - floor(p*t/R) == 1`, with t = k, and `test_masks_are_exact_in_double` checks every row.

**Offsets (design section 4, as V1450's D2).** At 4,097 terms, lanes and blocks differ only in where the last term
goes. A fixed offset could therefore give a case on which both orders return the same words, and such a case says
nothing. Case i starts at `((i−1)·104,729 + seek·7,919) mod M`, where `seek` is the first j ≥ 0 at which at least
one output that is not all −0 has different words under the two kernels. The check uses the case's own
arithmetic: binary64; binary32 for `gsums`, each add rounded to single; and `mean1` divided by k once. **Every
probe and smoke case separates at seek 0.** `test_every_case_separates_at_its_first_seek` checks every case with an
independent formulation of both kernels. `test_the_two_formulations_agree` checks the kernels themselves at
lengths across every edge.

## Cases (one global numbering, probe 200 / smoke 11; all `record_only`)

| Part | Family | MATLAB | k | Data | Cases (words) |
|---|---|---|---|---|---|
| A | `a1` | `sum(X)` | 4,097 (first blocked), 4,100 | ka and kc | 40 (820) |
| B | `b1` | `sum(X)` | 8,193, 16,385 | ka | 20 (410) |
| C | `c1` | `sum(X)` | 35,778, 71,631, 88,999 (ka); 88,999 (kc) | ka and kc | 40 (820) |
| D | `d1z` | `sum(X)`, columns c ≡ 1 (mod 4) all −0 | 4,097, 88,999 | ka | 20 (410) |
| E | `eg` | `sum(P(find(mask),:))` (kfold_cpm_withmatrix.m:70-74) and `sum(P(mask,:),1)` (cpm.m:32,36; cross.m:61) | 4,097, 35,778 | ka | 40 (820) |
| F | `fm` | `mean(X,1)` (lasso's centring; computeLambdaMax.m:46) | 4,097, 35,778 | ka | 20 (410) |
| G | `gs` | `double(sum(S(find(mask),:)))`, S = `single(P)` (OHBM accepts a single connectome) | 4,097, 35,778 | ka | 20 (410) |

Every (part, op, data, k) group holds every n from 16 to 25 once, so each n has 20 cases. That gives 200 cases,
4,100 words and 126.9 M array elements per repetition. The largest array is 88,999 × 25 (2.2 M elements,
17.8 MB). k stays below 89,000, which is VSUM's own block length, where the two kernels coincide. Cases with
k = 88,999 are marked `bridge`.

**Smoke (11 cases, run first):** `sum(X)` at 4,097 × 16, 4,097 × 17, 4,100 × 24, 16,385 × 20 and 88,999 × 25 (ka),
and 4,097 × 22 (kc). Then one −0 case (88,999 × 23), the `find` gather (35,778 × 21), `mean1` (4,097 × 19), the
single gather (35,778 × 20), and, as case 11, the logical-mask gather (4,097 × 21). The smoke covers every n except
18, both masters, the −0 branch and every op the probe uses, and it carries the probe's largest array.
`capture_v1451.m` prints each case's build and call time and MATLAB's peak resident memory so far (VmHWM) to the
job log only. Neither reaches a record file.

## Copied from V1449, with a declared rename map

The kit is V1449's `v1449_dim1_probe/`, copied through the rename map (`v1449_dim1_probe → v1451_dim1_n0_pin`,
`v1449-dim1-probe → v1451-dim1-n0-pin`, `make_dim1probe → make_dim1pin`, `V1449_DIM1_PROBE_ → V1451_DIM1_N0_PIN_`,
`CPMDIM1PROBE01 → CPMDIM1PIN01`, then the bare `V1449`/`v1449`, token-anchored). The map changes nothing else.
`test_harness_equals_v1449_after_rename` enforces this file by file. The declared exceptions are:

- **`capture_v1451.m`**: two ops are added. In `build`, `mean1` is built as sum1, and `gsums` is built as gsum
  followed by `A=single(A)`. In `op`, `mean1` gives `y=mean(A,1)`, and `gsums` gives `y=double(sum(A(find(mk),:)))`
  (the single result is widened losslessly, so `put`'s double-only check stays). There are also two header lines,
  and the header names `mean`. `test_capture_adds_only_the_declared_lines` pins exactly these lines.
- **`run_v1451.m` / `run_v1451_clean.m`**: the header names `mean`, and the collect-all preflight adds `mean`,
  `single` and `double`. The counts are 200 / 11.
- **`pair_gate.py`**: V1449's gate plus the additive `v1451` suite entry and mode, `CPM_V1451_MODE` in
  ENVIRONMENT, and V1451's `check_provenance` branch **first** (`test_pair_gate_only_adds_to_v1449`).
- The generator, this README, the test and the two pin files are new.

The 11 gate files are byte-identical to V1449's and V1444's.

## The gate's provenance branches

There is one `check_provenance` branch per suite that sets a mode, in this order. A V1451 job sets only
`CPM_V1451_MODE`, so it takes the first branch:

| Suite | Mode variable | Classification |
|---|---|---|
| v1451 | `CPM_V1451_MODE` | `V1451_DIM1_N0_PIN_<MODE>` (this kit) |
| v1449 | `CPM_V1449_MODE` | `V1449_DIM1_PROBE_<MODE>` |
| v1447 | `CPM_V1447_MODE` | `V1447_DIM2_PROBE_<MODE>` |
| v1444 | `CPM_V1444_MODE` | `V1444_SUM89K_<MODE>` |
| v1443 | `CPM_V1443_MODE` | `V1443_KIT_C_<MODE>` |
| v1433 | `CPM_V1433_MODE` | `V1433_DIRECT_CPM_CV_<MODE>` (the final `else`) |

`test_every_suite_branch` parses the chain and runs each suite's classification through it.
`test_finish_end_to_end_on_a_fabricated_run` drives `begin-clean`, `begin-probed`, `reopen` and `finish` on a
fabricated V1451 tree in both modes, with only `lscpu` stubbed and a real seal. It expects
`PAIR_MATCH NO_OBSERVED_WORD_EFFECT`, and then `WORD_EFFECT_OBSERVED` after one probed word is changed.
`test_finish_refuses_without_the_v1451_branch` is the mutation check. Without V1451's branch, the same run ends in
V1447 smoke 49450187081's exact refusal.

## Files

- `make_dim1pin.py`: the generator. `capture_v1451.m`: one repetition of every case, in V1427's
  `words/fields/status` layout.
- `run_v1451.m` / `run_v1451_clean.m`: the drivers. The mode is `CPM_V1451_MODE`, either `probe` or `smoke`.
- Gate files: `capture_entry.m`, `check_effective_mkl.m`, `clean_entry.m`, `effective_warmup.m`, `hash_loaded.py`,
  `mkl_probe.c`, `run_receipt.m`, `verify_effective.py`, `wrapper_static.sh`, `wrapper_target.c`,
  `wrapper_target.py`. `pair_gate.py` is described above.
- `test_v1451_kit.py`: run `python3 -I -B test_v1451_kit.py`, and again with `-O`. This repository has no PR CI, so
  these local tests are the kit's check, on Python 3.9 and 3.14.
- 20 pinned files.
- Workflows: `matlab-r2026b-v1451-dim1-n0-pin-smoke.yml` (8 draws per OS, smoke seeds) and
  `matlab-r2026b-v1451-dim1-n0-pin.yml` (40 per OS, the probe). They are V1449's pair after the rename, with only
  their name and design lines, pins and counts changed (`test_twins`). The smoke runs first. Only the lead
  dispatches either one.
