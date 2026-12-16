# V1453 dim23 firstblind: MATLAB `sum`/`mean` along dimension 2 and 3 against a frozen Rust forecast (one thread)

Synthetic inputs only (no patient data). A **firstblind** on genuine MathWorks MATLAB R2026b Update 1: the private
Rust forecast is frozen on a fresh seed before MATLAB runs, then scored once by a registered private scorer. Gate B
as V1452: one thread, effective MKL, clean ×2 and probed ×2 in the battery process. V12 stays SEALED.

Design a-43fbd67252b4 section 4; lead rulings m1a27a773fd2cbb1 (D7 yes, part X) and m1a27a7be6347a5c (the plan
with corrections 1 and 2, no trim, part W under terms a-e).

## What it tests

V1447, V1450 and V1452 recorded MATLAB's `sum(X,2)`, `mean(X,2)`, `sum(X,3)` and `mean(X,3)` and found every word
to be one of two orders, chosen by **H16,20007** (N outputs, L terms per output):

- **S:** serial from the output's first term;
- **B1024:** 1,024-term segments from term 1, each serial, then the segment sums serially.

S is used iff L < 2,048 and (N < 16 or N·L < 20,007); otherwise B1024. The engine (cpm-core
`matlab_binary64::dim23`) applies that rule inside the boxes those runs recorded, and refuses outside them. V1453
asks whether it holds on data and shapes nobody has seen: a fresh seed, new shapes, and the callers' real shapes.

## Parts (736 cases, the same grid for every seed; the seed draws E, F, G and Z's shapes and all data)

| Part | Class | Cases | What |
|---|---|---|---|
| A | scored | 24 | L 2,047 / 2,048 at N 2, 7, 15, all four ops |
| B | scored | 24 | N 15 / 16 at L 1,290, 1,500, 1,900 |
| C | scored | 68 | the E0 bracket: N 16-19 at the last-S / first-B L; dim 3 through 13 a×b shapes |
| D | scored | 16 | L 1,025 / 1,026; dim 2 N 20, 200; dim 3 a·b 20, 44 (correction 1) |
| E | scored | 400 | the window interior, drawn in the boxes: R2, R3, R4 (sum2 220, others 60 each) |
| F | scored | 48 | long dim 2: 8 lengths in [2,050, 143,640], two beside 89,000, none recorded × N 2, 20, 379 |
| G | scored | 24 | long dim 3: c 2,049, 3,000 and one drawn ≤ 4,095 × a·b 2, 16, 44, 1,936 |
| H | scored | 46 | callers' shapes: sum2 n×n (n 268 … 2,048); sum3/mean3 of 1×268, 1×379, 268², 379² at c 5-1,000, and 1×268, 1×379 at c 2,048, 3,000 (correction 2) |
| X | extrapolation | 18 | outside the boxes, forecast from `recorded_rule`: sum3/mean3 a·b 268, 379 at c 1,100, 1,500, 2,047; 10×20×1,026; 268²×1,100; sum2 1,500², 2,047² |
| Z | scored | 40 | −0: outputs all −0 in R3 (never recorded there); all −0 and mixed ±0 arrays in R2/R4/R5; −0 fibres and rows |
| W1 | w1 | 16 | 3-D `sum(X,2)` / `mean(X,2)`, rows × L × pages, L ≤ 1,025, pages 2-6, rows ≥ 2 |
| W2 | extrapolation | 12 | 3-D `sum(X,2)` / `mean(X,2)`, L 1,026-1,500 (below) |

About 1.31 G elements and 1.98 M words per repetition on the smoke seed; the generator refuses more than 1.5 G
(D7). Every shape's class is checked against an independent port of `kernel_for` / `kernel_for_pages`
(`test_v1453_kit.py`): A-H, Z and W1 inside the engine's boxes, X and W2 refused by it.

### W2: the single frozen reading (lead ruling m1a27a7be6347a5c b; written here before the freeze)

For a rows × L × pages `sum(X,2)`, H16,20007 can be read three ways (`tests/parity/ccpm_replay/PROBE_3D_DESIGN.md`):

- `per_page`: each page is its own 2-D call, N = rows and N·L elements;
- `rows`: N = rows, with the elements of the whole array (rows·L·pages);
- `rows_pages`: N = rows·pages outputs, with N·L elements.

**The forecast uses one reading only: `rows_pages`, `recorded_rule(rows·pages, L)`.** Each W2 case's
`separates` field names the readings it tells apart (`rows_pages|per_page,rows`, `per_page|rows,rows_pages`), or
`none` (a control), or `vector-path` (the four 1-row cases, 1 × L × pages, which ask whether MATLAB takes its
vector path page by page). 6 of the 12 separate the frozen reading from another, and every pair of readings is
separated by some case. A miss is a gap on record: the engine stays refused there, and nothing is re-forecast.

## Scoring (private, registered before the freeze)

Each binary64 word is compared as its 64-bit pattern (−0 ≠ +0, NaN payloads count). There are three verdict lines,
reported per part and op:

- **A-H and Z (`scored`):** PASS iff every word equals the frozen forecast. Any miss is FAIL on record (an engine
  defect).
- **W1 (`w1`):** its own line. PASS certifies the 3-D dim-2 S path at the tested shapes only; any widening is a
  later PR. A miss is W1 FAIL on record and does not change the A-H verdict. It would also be a finding against
  the certified V109/V153 region, so the scorer prints its case and field.
- **X and W2 (`extrapolation`):** all equal means the extrapolation is confirmed. A box widens only through a later
  ledger entry and a small PR. A miss is a gap on record: the box stays and nothing is re-forecast. The scorer also
  checks that every X and W2 shape is refused by the engine at the frozen revision.

## Inputs and seeds

`make_dim23blind.py SEED input/` writes five masters `p_<dist>.bin` (`CPMDIM01`, u64 M, M = 4,194,305 binary64
words; fz, an, cx as V1452, az all −0, mz mixed ±0) and `cases.json`. Every value and every drawn shape comes from
SHAKE-256 under `CPMV1453|<seed>|…`. It uses only + − × ÷, `floor`, `sqrt` and `abs`, in fixed-order loops, and
never a float `sum`/`fsum`. The seek (V1450 D2) gives every case of ≥ 1,026 terms an offset where some output
separates S from B1024. On the smoke seed every case separates at seek 0.

- **Smoke:** `SMOKE_SEED` (1453), disclosed; `smoke.sha256` pins its inputs.
- **Holdout:** a seed the lead commits only on the private freeze branch. It is never the smoke seed and is
  committed nowhere before.

## After the freeze (the lead's disclosure commit, before the holdout dispatch)

Once the freeze record is committed privately, the lead's public commit:

1. sets `CPM_V1453_SEED: "<seed>"` in `matlab-r2026b-v1453-dim23-firstblind.yml`;
2. adds `holdout.sha256`, equal to the freeze record's `inputs.sha256`;
3. adds `holdout.sha256` to both workflows' pins, their file count and their suite lists (after `hash_loaded.py`).

Until then a holdout job stops with exit 88 before MATLAB starts. `test_v1453_kit.py` accepts the kit only with
both the seed and `holdout.sha256`, or with neither.

## Gate, draws and cost

The gate is V1452's, with the same CPU guard: exact model strings `AMD EPYC 7763 64-Core Processor` or
`AMD EPYC 9V45 96-Core Processor`, otherwise exit 86. Draws: 1 shard × 2 OS × 40 replicas (smoke: 12). There is no
fill rule: attempt 1 only, never rerun.

The private scorer audits every draw, its artifact's custody first (the ZIP's SHA-256 equals the API digest before
any member is read), and sorts each into one state (lead review m1a27b03d2fd7698):
- **scored:** the job succeeded on an approved CPU, its log binds the artifact, and the draw passes every check,
  Gate B reconstructed included. Every scored draw is compared with the forecast, and all must hold one words digest.
- **refused CPU:** the job failed at "Reject CPUs outside the approved AMD 7763 or 9V45 pool" on an unapproved
  model. Not scored, and it does not block.
- **LOST:** an approved model in the custody-checked `original_cpu.txt`, a job that did not succeed, no
  `words_`/`fields_`/`status_` file in `out/` or `out_clean/`, and a first failed step before "Clean run, two original
  MATLAB repetitions…" (e.g. setup-matlab exit 255). A draw with no artifact is also LOST (CPU unknown). A LOST draw
  is listed with its step, never scored, never counts as an OS's scored draw, and does not block.
- **STOP:** anything else: an approved job that failed once MATLAB started (a timeout, out of memory), an unapproved
  model in a successful job, an approved model refused at the CPU step, a draw failing any check, or two scored
  draws whose words differ.

The verdict is STOP if any draw stops. It is **NO VERDICT** if more than 3 draws in all are LOST, or if an OS has no
scored draw (per OS: each of ubuntu-22.04 and ubuntu-24.04 needs at least one). Otherwise it gives the three lines
(A-H and Z; W1; X and W2) and a census of the scored draws by OS × CPU model, so the ledger names the CPUs covered.

Expected cost, scaled by elements from V1447's probe (3.19 G per repetition, 5-13 min per job, 2.8 GB VmHWM):
about 3-6 min per job, 2-3 GB, and about 16 MB of words per job. The timeouts are V1452's: 35-minute MATLAB
steps, and 150-minute (holdout) or 90-minute (smoke) jobs.

## Kit (`test_v1453_kit.py`, stdlib only; `python3 -I -B test_v1453_kit.py`, also with `-O`)

The rename map, applied in order: `v1452_dim2_window_probe` → `v1453_dim23_firstblind`, `V1452_DIM2_WINDOW` →
`V1453_DIM23_FIRSTBLIND`, `v1452-dim2-window` → `v1453-dim23-firstblind`, `make_dim2window.py` →
`make_dim23blind.py`, `1452` → `1453`.

- **Byte copies of V1452's:** `capture_entry.m`, `check_effective_mkl.m`, `clean_entry.m`,
  `effective_warmup.m`, `hash_loaded.py`, `mkl_probe.c`, `run_receipt.m`, `verify_effective.py`,
  `wrapper_static.sh`, `wrapper_target.c` and `wrapper_target.py`.
- **`run_v1453.m` and `run_v1453_clean.m`:** V1452's after the rename, plus four declared lines: the count (736 in
  both modes), the modes (`holdout`, `smoke`), `prod` in the checked built-ins, and the header line.
- **`capture_v1453.m`:** V1452's capture, plus:
  - 3-D `sum(X,2)` builds (rows × L × pages; a rows × 1 × pages result is written as rows × pages, the same
    words in the same order);
  - the `mz` master;
  - fields named for the case's class;
  - the exact shape: a returned result must be rows × 1 (2-D) or rows × 1 × pages (3-D) for `sum(X,2)` and
    `mean(X,2)`, and a × b for `sum(X,3)` and `mean(X,3)`; otherwise the case records the error `v1453:shape`
    (the two sizes) and no words.

  Its call, record, op and status code are V1452's.
- **`pair_gate.py`:** V1452's, plus V1453's suite entry, mode and `check_provenance` branch. The fields must
  carry their case's class.
- **Workflows:** V1452's pair after the rename, plus:
  - the two name lines and the holdout's design line;
  - the holdout's mode and its seed line;
  - the input step (seed, pins, six input files);
  - the suite list;
  - the smoke's draw comment;
  - the matrix comment on replicas (V1452's names a lowest-numbered-replica rule this scorer does not have).

  Pins and counts besides.

**Erratum carried from V1452.** V1452's smoke workflow, line 25, says "8 draws per OS", but its matrix ran 12, as
V1452's README line 105 says. The matrix is what ran. That file is registered, and run 49480208050 is bound to it,
so it is left as it is. This kit's smoke says 12, and the test asserts it.

Workflows: `matlab-r2026b-v1453-dim23-firstblind-smoke.yml` (12 draws per OS, the smoke seed) and
`matlab-r2026b-v1453-dim23-firstblind.yml` (40 per OS, the holdout). Order:
1. freeze;
2. kit smoke (labelled not a certification);
3. holdout;
4. scoring.

The lead dispatches. Nothing is dispatched before the freeze, and never two MATLAB runs at once.
