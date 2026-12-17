# V1441 Kit A amendment 1: re-record the printed text of the error cases

The suite of the pre-registered amendment `tests/parity/v1441_kit_a/AMENDMENT_ERROR_CONSOLE.md` in
`cingulumtechnology/cingulum-cpm`. Read that file first: it fixes the cause, the case list, the controls, the run, the pass
rule and what each outcome means, and it cannot change without Sam.

`v1441_kit_a/` (runs 1 and 2) is untouched. This directory is a sibling suite with the same gates.

## What it runs

Shards A2 and A3 only, and in each shard only the 16 cases named by `only.json` (pinned by the workflow), in `cases.json`
order: 2 listed error cases and 14 controls per shard (A2: 8, 9 and 4-7, 10-19; A3: 48, 49 and 44-47, 50-59). A shard's
cohort is the one cohort its cases use (c379n1000 for A2, c268n1000 for A3); `kit_a_inputs.py binary ... only.json`
regenerates only that cohort, and the job checks its manifest against `manifests.sha256` as the Kit A jobs do.

## What differs from `v1441_kit_a/`

| file | difference |
|---|---|
| `capture_v1441_console.m` | `capture_v1441.m` with two differences: `call` takes the text with `console=evalc('try, [vals{1:nout}]=fn(); catch ME_, err_=ME_; end')` and reads `ok`, `eid`, `emsg` from `err_`, so the text printed before an error is kept; only the cases of `only.json` for the shard run |
| `run_v1441_console.m`, `run_v1441_console_clean.m` | `run_v1441.m` and `run_v1441_clean.m` calling `capture_v1441_console`, with 16 cases per shard and the classification `V1441_KIT_A_CONSOLE_<MODE>_<SHARD>` |
| `pair_gate.py` | a `v1441_console` suite entry (shards A2 and A3, 16 cases each) and its classification; nothing else |
| `kit_a_inputs.py` | an optional last argument `only.json` that restricts the cohorts to those of the named cases; nothing else |
| `only.json` | new: the pre-registered case list |
| `README.md` | this file |

Byte-identical to `v1441_kit_a/`: `capture_entry.m`, `check_effective_mkl.m`, `clean_entry.m`, `effective_warmup.m`,
`hash_loaded.py`, `mkl_probe.c`, `run_receipt.m`, `verify_effective.py`, `wrapper_static.sh`, `wrapper_target.c`,
`wrapper_target.py`, `cases.json`, `manifests.sha256`, `upstream.sha256`.

## Workflows

- `matlab-r2026b-v1441-kit-a-console-smoke.yml`: the same suite on smoke seeds (`CPM_V1441_MODE=smoke`), 6 replicas per OS
  per shard. A check of the files and the scorer path on unsealed data; it is not part of any verdict.
- `matlab-r2026b-v1441-kit-a-console-holdout.yml`: the holdout, shards A2 and A3, 56 replicas per OS per shard (224 jobs),
  attempt 1 only, never rerun.

Both pin every file of this directory by sha256 before anything runs, refuse CPUs outside the AMD EPYC 7763 and 9V45 pool,
fetch and verify the pinned upstream source, enforce the R2026b Update 1 MKL, LAPACK, BLAS and action-bundle pins, and run
the clean and probed MATLAB runs with the paired Gate B evidence, exactly as the Kit A runs do.
