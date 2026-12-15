# V1449 dim1 probe: MATLAB's dim-1 sums of k × n matrices, the gather, `nanmean` and cCPM's `sum(sum(c .* m))` (one thread, record only)

Synthetic inputs only (no patient data). A **disclosed, record-only** probe on genuine MathWorks MATLAB R2026b
Update 1 (`release: R2026bU1`, `26.2.0.3433840 (R2026b) Update 1`) on an approved AMD EPYC 7763 or 9V45 runner,
one thread, effective-MKL Gate B (clean ×2, probed ×2 in the battery process), exactly as V1444 and V1447. V12
stays SEALED. **Nothing here is scored and it certifies nothing.** The words are recorded so the private fitter
(cingulum-cpm `tests/parity/v1449_dim1_probe/`) can find MATLAB's order. That fitter's candidate registry merges
before this probe is dispatched (design a-aeac609ef078, lead rulings m1a277a1d52c970e and m1a277aeb2dfe64a). Any
rule it finds is tested blind on new seeds; none is adopted from this probe.

**Why:** Kit A probe 49444448882 (disclosed) showed that MATLAB's `sum(train_data(pos_edge,:))` differs from four
lanes on every column with more than 4,096 terms (90/90 train, 90/90 test; k 4,139 to 9,733, n 100 to 1,800) and
equals it on every column with at most 4,070 (332/332). V1444's msum1, `sum(reshape(x,R,C),1)`, matched cpm-graph's
`vector_sum` (four lanes below 89,000 terms, 4,096-term blocks from 89,000) at (88,999, 2), (89,000, 2), (89,000, 7),
(93,096, 7), (143,641, 29) and (179,700, 23) (`make_v1444p.py` MATRICES; scored PASS). Kit A's yale_main
`nanmean(x(pmask>0,i))` (one k × 1 column) stayed four lanes up to k = 9,006. So with n ≤ 29 the switch to blocks
is at 89,000 terms, and with n ≥ 100 it is somewhere in 4,071..4,139. The switch may depend on the column count
(somewhere in 30..100) or on the size k × n. This probe locates that switch and the length threshold, and how the
partials of more than three blocks are combined. It also records the gather and the exact call forms the routes
use. (An earlier reading, that n ≤ 29 never blocks, was wrong; lead ruling m1a277c4e59af847.)

**CPU guard, draws and installed products:** as V1447. Exact model strings `AMD EPYC 7763 64-Core Processor` or
`AMD EPYC 9V45 96-Core Processor`. 1 shard × 2 OS × 40 replicas, no fill rule, attempt 1 only, never rerun.
`Statistics_and_Machine_Learning_Toolbox Bioinformatics_Toolbox` (`nanmean` is in the first). The lead picks the
slot: after the V1447 probe and V1446, and never alongside another 2 × 40 MATLAB run.

## Inputs

`make_dim1probe.py probe|smoke input/` writes two masters `p_ka.bin` and `p_kc.bin` (`CPMDIM11`, u64 M, M binary64
words; M = 4,194,305 in both modes) and `cases.json`. Stdlib only, exact operations, no float `sum`/`fsum`: the
bytes are the same on Python 3.9 to 3.14, and the job requires `inputs.sha256` (probe) or `smoke.sha256`. The
inputs are rebuilt in every job and never uploaded. New key `CPMDIM1PROBE01|…`; no Kit A, V1444 or V1447 key.

- **ka (Kit A-like):** Kit A's edge value `b + l*s + NOISE_K*(h0+h1+h2+h3 - NOISE_MID)` (`kit_a_inputs.py`), with
  Kit A's constants and its per-edge draws made per element. As Kit A's edges: mean about 0.13, about 57% positive.
- **kc (centred):** ka − 0.125, one IEEE subtraction per word: mixed signs, about 50% positive, so sums cancel.

A filled R × C array holds, at 0-based (p, r), `master(1+mod(offset+p+R*r, M))`, built in chunks of at most 8M
elements by indexing and `reshape` only. A mask over R parent rows selects row p when
`floor((p+1)*t/R) - floor(p*t/R) == 1` (t rows, spread unevenly as R = k + floor(k/3) + 7). Every product is an
integer below 2^53 and a quotient of two exact doubles is correctly rounded, so MATLAB's mask equals the
generator's integer rule; `test_masks_are_exact_in_double` checks every row of every case.

## Cases (one global numbering, probe 725 / smoke 23; all `record_only`)

| Part | MATLAB | k | n | Data | Cases (words) |
|---|---|---|---|---|---|
| A | `sum(X)` | 4,071, 4,095, 4,096, 4,097, 4,098, 4,100, 4,138, 4,139 | 1, 2, 3, 4, 8, 16, 29–34, 40, 48, 63–65, 80, 96, 99–101, 128, 333, 667, 1,080, 1,800 (27) | ka and kc | 432 (79,792) |
| B | `sum(X)` | 8,191–8,193, 12,287–12,289, 16,383–16,385 | the first ruling's 20 (A's without 34, 40, 48, 63, 65, 80, 96) | ka | 180 (41,049) |
| C | `sum(X)` | 35,778, 71,631 (the largest selectable edge sets), 88,999 (V1444 bridge, `bridge`) | 1, 2, 3, 4, 8, 16, 23, 29, 30, 32, 33, 64, 100, 101, 333, 1,800 | ka | 48 (7,737) |
| D | `sum(X)`, columns c ≡ 1 (mod 4) all −0 | 4,097, 8,193, 12,289 | 3, 100, 1,800 | ka | 9 (5,709) |
| E | `sum(P(idx,:))`, idx = `find(mask)` (kfold_cpm_withmatrix.m:70-74), and `sum(X)` of the same values built without a gather | 4,097, 9,733 | 100, 900 | ka | 8 (4,000) |
| E | `sum(X,1)` (cpm.m:32,36) and `sum(P(mask,:),1)` with a logical mask | 4,097 × 100; 9,733 × 900 | | ka | 4 (2,000) |
| F | `nanmean(P(mask,i))`, i = 1..4: yale_main's call (cpm_train.m:18, cpm_test.m:10) on a k × 1 column gathered from a parent | every k of A, B and C (20) | 4 columns | ka and kc | 40 (160) |
| F | `sum(sum(c .* m))`, c an E × 1 column, m logical with E/3 true (cCPM.m:131,145) | E = 35,778, 71,631 | 1 | ka and kc | 4 (4) |

725 cases, 140,451 words (about 1.1 MB), about 1.48 G array elements per repetition. The largest array is
88,999 × 1,800 (160.2 M elements, 1.19 GiB).

**cCPM.m:129-131, the exact shape.** `train_mats_temp = sum((squeeze(train_mats(:,j_train,:)) - mean_feature) .* weight, 2)`
is an E × 1 column (the squeeze of E × 1 × num_task is E × num_task, summed along dimension 2), and `edge_idx`
(`edge_p < thresh`) is an E × 1 logical. So `train_mats_temp .* edge_idx` is a plain E × 1 double column whose
unselected entries are +0 or −0 (−0 where the value is negative), and the inner `sum` reduces all E terms. Part F's
`ccpm` cases make exactly that expression at E = 35,778 and 71,631.

**Smoke (23 cases, run first):** `sum(X)` at k ∈ {4,096, 4,097, 12,289, 88,999} × n ∈ {2, 100, 1,800} (ka) and
4,097 × {2, 100, 1,800} (kc); one −0 case; the gather pair (`gsum`, `xsum`) at 4,097 × 100 (the design's 18); one
Part F `nanmean` case (k = 71,631) and one n = 48 case (lead change 7); and one case each of `sum(X,1)`, cCPM's
`sum(sum(c .* m))` and the logical gather, so the smoke reaches every op, both distributions and the −0 branch the
probe uses. It carries the probe's largest array (88,999 × 1,800) to measure peak memory and the slowest build.
`capture_v1449.m` prints each case's build and call time and MATLAB's peak resident memory so far (VmHWM from
`/proc/self/status`) to the job log only; neither reaches a record file.

Every result is written under the field name `record_only`. `pair_gate.py` checks each field name against its
class in `cases.json` and requires clean == probed.

## The gate's provenance branches (lead change 6, V1447 smoke 49450187081)

`pair_gate.py` is V1444's plus additive `v1449` and `v1447` suites, with one `check_provenance` branch per suite
that sets a mode. V1447's smoke was refused in every approved job because its copy had no branch of its own; this
copy has V1449's first, then V1447's (pull 34's fix), then V1444's, V1443's and V1433's:

| Suite | Mode variable | Classification | V1449's path |
|---|---|---|---|
| v1449 | `CPM_V1449_MODE` | `V1449_DIM1_PROBE_<MODE>` | the first branch: a V1449 job sets only this variable |
| v1447 | `CPM_V1447_MODE` | `V1447_DIM2_PROBE_<MODE>` | never reached |
| v1444 | `CPM_V1444_MODE` | `V1444_SUM89K_<MODE>` | never reached |
| v1443 | `CPM_V1443_MODE` | `V1443_KIT_C_<MODE>` | never reached |
| v1433 | `CPM_V1433_MODE` | `V1433_DIRECT_CPM_CV_<MODE>` (the final `else`) | never reached |
| v1427, v1428 | none | their own folders' gates | not this copy: `this_suite` finds this folder's `run_v1449_clean.m` |

`test_every_suite_branch` parses the branch chain and runs each suite's classification through it; a V1449
classification is refused on every other suite's branch, and the others on V1449's.
`test_finish_end_to_end_on_a_fabricated_run` drives `begin-clean`, `begin-probed`, `reopen` and `finish` on a
fabricated V1449 tree in both modes (only `lscpu` stubbed), expects `PAIR_MATCH NO_OBSERVED_WORD_EFFECT`, and then
expects `WORD_EFFECT_OBSERVED` after one probed word is changed.

## Files

- `make_dim1probe.py`: the generator. `capture_v1449.m`: one repetition of every case, V1427's
  `words/fields/status` layout.
- `run_v1449.m` / `run_v1449_clean.m`: V1447's drivers with V1449's names, mode (`CPM_V1449_MODE`: `probe` or
  `smoke`), counts and collect-all preflight (`sum`, `nanmean`, `reshape`, `mod`, `floor`, `find`, `nnz`,
  `typecast`, `zeros`, `jsondecode`, `fileread`, `fread`, `evalc`, `lastwarn`, `regexp`).
- Gate files, byte-identical to `v1444_sum89k/`'s: `capture_entry.m`, `check_effective_mkl.m`, `clean_entry.m`,
  `effective_warmup.m`, `hash_loaded.py`, `mkl_probe.c`, `run_receipt.m`, `verify_effective.py`,
  `wrapper_static.sh`, `wrapper_target.c`, `wrapper_target.py`. `pair_gate.py` as above.
- `test_v1449_kit.py` (run `python3 -I -B test_v1449_kit.py`, plus `-O`; this repository has no PR CI, so these
  local tests are the kit's check): Kit A's constants and formula; no other kit's key; the inputs match the pins;
  the case table and the lead's grid; exact masks; the smoke list; the runners' and the gate's counts; the gate
  branches and the end-to-end `finish`; VmHWM reaches the job log only; and **the two workflows differ from
  V1447's pair only in folder, suite, generator, pins and counts**.
- 20 pinned files.
- Workflows: `matlab-r2026b-v1449-dim1-probe-smoke.yml` (8 draws per OS, smoke seeds) and
  `matlab-r2026b-v1449-dim1-probe.yml` (40 per OS, the probe). Smoke first. Only the lead dispatches either.
