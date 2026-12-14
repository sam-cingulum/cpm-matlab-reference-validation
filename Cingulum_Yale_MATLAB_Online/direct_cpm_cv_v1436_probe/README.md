# V1436 disclosed omitnan lane-rule probe (reference only, certifies nothing)

**What this is.** A disclosed MATLAB probe with no forecast. It certifies nothing. It settles the one rule V1435
(`direct_cpm_cv_v1435_probe`, run 49395322428) could not settle: the order in which R2026b's `sum(v, 'omitnan')` and
`nanmean(v)` add a column that holds a NaN.

In V1435, none of the five stated hypotheses matched every item:
- `zero_fill` matched all 30 lane items, but MATLAB returned −0 where it predicted +0. That happened for
  `[-0 -0 NaN]` and for 49 × (−0) followed by a NaN.
- `compact_lanes_from_first` matched those signed-zero items but failed the lane items.
- A rule found afterwards, `skip_in_place`, matched all 35 items. It is **not** accepted from V1435, because it was
  found after the run (campaign lead, 15 Dec 2026).

V1436 states all six hypotheses before the run, as executable code in `make_probe.py`, and uses fresh seeds. A rule is
accepted only by DESIGN-V1434 §3.4:
- every echo is exact;
- all four OS × CPU strata give the same bytes;
- exactly one hypothesis matches every item.

**The six hypotheses** (`make_probe.HYPOTHESES`). nanmean is each sum over the kept count; with nothing kept it is
MATLAB's default NaN.

| Name | What happens to a NaN | Branch chosen by | Lanes start from |
|---|---|---|---|
| `compact` | dropped | kept count | +0 |
| `compact_full_count` | dropped | full length | +0 |
| `zero_fill` | +0 in place | full length | +0 |
| `zero_fill_kept_count` | +0 in place | kept count | +0 |
| `compact_lanes_from_first` | dropped | kept count | each lane's first value |
| `skip_in_place` | skipped in place | full length | each lane's first kept value |

For all six, the branch works the same way:
- below 44 values, the values are summed in order from the first;
- from 44 values, four interleaved lanes are used, reduced as ((l0 + l1) + l2) + l3;
- a lane, or a whole column, with no value is +0.

These rules are V1377's and the 679-case sum battery's.

**Items.** There are 34 part A primitives:
- **M1–M16, mixed signs:** values over 17 binades with full mantissas, at lengths 43, 44, 45, 88 and 89. The NaN sits
  at a lane start (positions 0, 1, 3), a lane end, in the last four positions, in two lanes, or fills a whole lane.
- **Z1–Z11, signed zeros and all-NaN:** all −0 columns beside a NaN at lengths 3, 43, 44, 50, 88 and 89 (NaN first or
  last), all-NaN lanes among −0 lanes (lengths 48 and 88), and all-NaN columns (lengths 48 and 5).
- **N1–N2:** an all-NaN lane beside lanes of mixed values (lengths 48 and 89).
- **P1–P5, recorded only:** plain `sum` and `mean` of all −0 columns with no NaN (lengths 3, 43, 44, 50, 88).
  - Each item carries the word certified `yale_main`'s plain sum predicts: −0 below 44 and +0 from 44 (lanes from +0).
  - If MATLAB returns −0 where `yale_main` predicts +0, that is a stop, reported to the lead, never a fix.

**Separation.** `python3 -I -B make_probe.py separation OUT.json` writes, for each of the 15 pairs of hypotheses, the
items whose (sum, nanmean) words differ. Every pair has at least one; `test_v1436.py` checks it.

**Part B** has 6 direct Yale `cpm_cv` calls, using V1435's capture with only the schema name changed:
- **Y1–Y3:** a NaN, +Inf or −Inf response on one subject, forced into fold 1's held set. `make_probe.Twister`
  reproduces MATLAB's `rng(seed, 'twister'); randperm(n)` and matched all 30 V1435 permutations. This closes V1435's
  gap: there, a Y subject was held in fold 1 only by chance (Y2, Y6).
- **LB1–LB2:** two lane cohorts with a NaN among 44 or more masked edges.
- **The ordinary control:** must return with every fold returned.

Seeds: probe 1436001–1436040, smoke 1436101–1436105. These are disjoint from V1433, V1434, V1435 and the scale kits
(1440xxx–1443xxx). The smoke has Y1, the control, M12 (an all-NaN lane at length 88), Z5 and P5.

**Products, preflight, gate, CPU.** As V1435:
- Products are `Statistics_and_Machine_Learning_Toolbox` and `Bioinformatics_Toolbox`.
- The collect-all preflight (`v1436_preflight.m`) is V1435's with `mean` added under `toolbox/matlab`, beside
  `randperm` and `sum`, because the plain items call it. `corr`, `robustfit` and `nanmean` resolve under `toolbox/stats`.
- The provider, MKL, wrapper and custody files are byte-identical to V1435's (and so to V1433's), as is
  `cpu_guard.sh`. It accepts only `AMD EPYC 7763 64-Core Processor` or `AMD EPYC 9V45 96-Core Processor`.
- `pair_gate.py` is V1435's with the suite renamed to `v1436`, its counts, and a row check for the `plain` kind.
- Each job runs two clean and two probed repetitions, and the bytes must match exactly.

**Runs.** Only the campaign lead dispatches, attempt 1 only, never rerun.
- **Smoke** (`matlab-r2026b-direct-cpm-cv-v1436-probe-smoke.yml`): 8 draws per OS. It needs one fully qualified job on
  each OS, and it measures no rule.
- **Full** (`matlab-r2026b-direct-cpm-cv-v1436-probe-full.yml`): 32 draws per OS. The judge takes the lowest-numbered
  qualified replica in each OS × CPU stratum, and all four strata are required.

**Tests.** Run `python3 -I -B test_v1436.py` and `python3 -I -B -m unittest test_pair_gate` in this folder. V12 stays
sealed.
