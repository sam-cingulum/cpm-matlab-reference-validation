# V1427 original-only acquisition with the effective-MKL gate (gate B, re-pinned onto main 7afd40db)

Original MATLAB only: 4,794 fresh mixed regress cases (14,280 binary32 coefficient words), on genuine MATLAB R2026b Update 1 (26.2.0.3433840),
AMD EPYC 7763 or 9V45, `-singleCompThread`. Each job runs MATLAB twice, first the clean run and then the probed
run, with two repetitions in each. All four must be byte-identical. Nothing native
runs here, and nothing here predicts or scores. Nothing in this directory has run on genuine MATLAB: the gate's
parts were run there only as step (b) (run 46316546091, which scored PASS), and the wrapper-target proof never.

This directory supersedes `../mixed_regress_v1427/` for acquisition only. The inputs are unchanged: `make_inputs.py` and
`input_sha256.txt` are byte copies, and the case loop is
unchanged in `run_v1427_clean.m` (the clean run) and `run_v1427.m` (the probed run). What changed is the gate.

## What the gate requires (rulings of Sam, 29 and 30 Nov 2026, and decisions made for this gate)

- **No PATH shim.** The MathWorks action launches MATLAB directly; the workflow pins the action bundles, the
  original `libmwmathspec.so` and the one MKL build (`mkl.so`, size 59532072, SHA-256 `afbb1eb0...7d04`).
- **Controls.** The initial process environment is exact (MKL_NUM_THREADS=1, OMP_NUM_THREADS=1,
  MKL_CBWR=COMPATIBLE as the job label). Current OMP_NUM_THREADS and MKL_CBWR are exact. The current getenv
  MKL_NUM_THREADS is **recorded only** (MATLAB clears it; run 46266477832). Exactly one `-singleCompThread`, exactly
  one `-batch` and no `-r`. The form of the command after `-batch` is **recorded only** (MATCH, MISMATCH, ABSENT or
  AMBIGUOUS; never the command itself), because no genuine run has shown MATLAB's own unredacted token.
- **Threads.** In process, before and after: `mkl_serv_get_max_threads`, `mkl_serv_domain_get_max_threads` (BLAS,
  LAPACK) are 1, and `mkl_serv_get_dynamic` is 0 or 1 and unchanged. Getters only, never a setter.
  Gate B keeps `MKL_VERBOSE` off: the backup record (`NThr:1`) is in the verbose-only jobs of step (b)'s run
  46316546091, and they do not cover the calculations that only Gate B uses (ruled by Sam, 30 Nov 2026).
  `maxNumCompThreads` must also be 1 in both runs. That check comes from the registered suites and is not part of
  the ruling, which only records it as backup.
- **CBWR.** `MKL_CBWR_Get(BRANCH)` and `MKL_CBWR_Get(ALL)` both report AUTO (2) before and after: the effective mode,
  not the COMPATIBLE label. The version string names oneMKL 2025.3 build 20251007.
- **CPU.** A job on any CPU but AMD EPYC 7763 or 9V45 refuses before MATLAB starts, and `verify_effective.py` checks
  the model again from `original_cpu.txt`. Replicas (matrix `replica`, 14 on each OS) give each OS a chance at an
  approved CPU. At the CPU rates each OS had in run 46316546091, CPU luck alone fails the dispatch of both
  workflows 0.69% of the time (`../effective_gate_b_tools/gate_b_luck.py`; only CPU luck is counted). Both runs of a
  job share its one machine, so running them as a pair adds no CPU luck. With 14 replicas, the chance that at least one
  workflow and OS has no 7763 job, so that it is scored on 9V45 or not at all, is 0.67%, 3.81% or 6.94% for the three
  mixes in that script, and 8.24% at run 46316546091's rates for each OS. The private reference is one set of words for
  both CPUs, and nobody has compared these cases' words on the two. If they differ, a 9V45 job fails.
  **Scoring rule (preregistered here, applied by the private scorer; step (b)'s selection and absence rules):**
  - A job's OS, replica and CPU model come only from its own `out/original_cpu.txt` (`Job OS=`, `Replica=`,
    `Model name:`), never from how the job ended.
  - The scored job of an OS is its lowest-numbered replica on EPYC 7763, else on 9V45, whatever its outcome. The
    others are recorded, a failed scored job is never replaced, and nothing is ever rerun.
  - **Absence.** A replica is absent if it has no job, no artifact, or no CPU record (no `original_cpu.txt`, or not
    exactly one of each of those three lines in it). An absent replica is not a skipped one. The replicas are read in
    order, once for 7763 and then, if there is none, once for 9V45. An absent replica met before the scored job is
    found could have been that job, so the OS is `INCONCLUSIVE_LOWER_REPLICA_ABSENT` and nothing is scored for it.
  - If every replica is present and none is on an approved CPU, the OS has no scored job (`NO_APPROVED_CPU_JOB`).
  - Any absent replica, even after the scored job, means the dispatch is not complete, and that is NOT_PASS. So
    are an inconclusive OS, an OS without a scored job and a failed scored job.
- **No ABI preflight.** Step (b)'s no-MATLAB ABI preflight is left out: it passed in step (b) on the exact `mkl.so`
  bytes that this workflow pins (size and SHA-256), and any other bytes refuse the job before MATLAB starts.
- **Side effects.** The check is the clean run against the probed run (next section). The probed run also runs
  `effective_warmup.m`, a fixed BLAS/LAPACK workload, before the probes are compiled (`warmup_before.bin`) and after
  the last probe and wrapper-target call (`warmup_after.bin`). The two files must be equal bytes. That is an extra check,
  which can only refuse. `pair_gate.py finish` writes `side_effects.txt` (NO_OBSERVED_WORD_EFFECT) last of all, in a
  step that runs only if every earlier step passed. So a job that any check refuses cannot contain it. **A scorer must
  not rely on that file alone**: it must also check the job's outcome and recompute the checks from the raw files.
- **Backend rule.** `CPM_BACKEND_RULE: WRAPPER_TO_PROVIDER`. MATLAB's `dgemm_`/`ddot_` (libmwblas.so) and
  `dgeqrf_`/`dpotrf_` (libmwlapack.so) are global wrappers, not the provider. Each one's instructions are
  `mov GOT(<name>vector)(%rip),%rax; jmp *(%rax)` (run 46316546091, `wrapper-static.txt`; `../wrapper_target_v1/README.md`
  says what that capped record doesn't show). `wrapper_target.c`
  reads the GOT slot, then the `<name>vector` variable it points to (never writing either), which must be the wrapper's
  own and lie in the wrapper library itself, and follows
  the function pointer into an r-x mapping of the qualified provider, in both phases, after the warm-up. The whole
  chain (entry, hops, slots, vectors, target and export) must be the same in both phases.
  `wrapper_target.py` turns the two phases into `wrapper_target.txt`, and `verify_effective.py` recomputes that
  verdict, and requires it to start with `WRAPPER_TARGETS_PROVIDER | ` for this provider. A NULL slot, an unfilled
  vector, a changed chain or an out-of-provider target is `WRAPPER_TARGET_UNPROVEN` and refuses.
  **The proof shows that each wrapper reaches the provider, not that it reaches the provider's same-named function.**
  There is no same-named-export rule. `wrapper_target.txt` records each target's symbol, its offset and whether it is
  the provider's same-named export (`export`) or not (`internal`).
- **Warm-up.** Run before the probes, so MATLAB has mapped `mkl.so` and filled the wrapper vectors. Only the probed run has it. It is the step (b)
  warm-up (tiers 4 and 64: A*B, A\\r, chol), plus `dot` and `qr` at the step (b) kernel sizes, because in run 46316546091
  MATLAB's first DDOT and DGEQRF came only in the measured kernels.

## The clean run and the probed run (ruled by Sam, 30 Nov 2026)

Each job starts MATLAB twice on its one machine: **the clean run first, then the probed run, in every job**. The order
was fixed before any run. Each run is a new MATLAB process that writes to its own folder (`out_clean/` and `out/`).
The commit, job, machine, pinned action and MATLAB, startup options, workflow environment, inputs, case loop, number of
repetitions and output format are the same for both. **The real results must be the same bytes**: words, status and,
where the suite writes it, fields, between the two repetitions of each run and between the two runs. Any difference is
NOT_PASS. So is a missing or failed run, or any difference in the file set, sizes, case counts or CPU record. One half
of a pair is never replaced or rerun. The scored job is still chosen by CPU before any result is read, and its outcome
stands.

**What this cannot show.** Every probed run comes second, so this design can't separate the effect of the order or of
warm file caches from the effect of the probes. Both runs share the runner account, so MATLAB itself may keep its own
state (preferences, caches, licensing) from the clean run to the probed run. Nothing here reads, clears or redirects
that state, because doing so would make the two runs differ. The seal covers this suite's files and outputs only.

**How it works.** `pair_gate.py` runs outside MATLAB, before and after each run:

1. `begin-clean` refuses if any run has left an output or a probe folder. It records the job, the workflow environment
   (a fixed list of variables), the CPU, the boot, the uptime, and the hashes of every suite file, the inputs, `mkl.so`
   and `libmwmathspec.so`.
2. `begin-probed` needs a complete clean run and refuses if any probed output or a probe folder already exists, so no
   probe was compiled during the clean run. It makes the same record again and lists each clean file's size, hash,
   inode and times. It then moves `out_clean/` out of this directory with mode 000. Code running as the
   same user could still change the mode, read the files and change the mode back without the seal showing it. The
   pinned code never does that.
3. `reopen` always runs. It records whether the folder was still closed and moves it back, so that the evidence is
   uploaded even if a later step fails.
4. `finish` runs only if every earlier step passed. It checks the seal and the exact files. Each must be a regular
   file that shares its data with no other, and only the static record and the provider error file may be empty. The
   two records must match except for their role and uptime, and the suite's files must not have changed. Each MATLAB
   process must have started inside its own run, and they must be two processes. The flag counts and provenance must
   match, and the case counts must match the file sizes. Last, it makes the comparisons above. CPU records are compared
   without the clock-speed fields (any `lscpu` field ending in `MHz`), because those change by the second.

Record only, and never compared: the current MKL_NUM_THREADS, its two copies in `provenance.json`, the BLAS and LAPACK
version text in `provenance.json`, and the form of the `-batch` command.

**The clean run's receipt.** Both runs call `run_receipt.m` after the last case and after `provenance.json`. It records
the process and its start time, the release, the argv flag counts, the probe folders in `tempdir`, whether one is on
the path, and the loaded functions and MEX files. `finish` refuses a clean run that loaded `effective_warmup`,
`check_effective_mkl`, `mkl_probe` or `wrapper_target`, mapped one of their MEX files, or had a probe folder. Nothing
requires the probed run's lists to contain those names, so they don't prove that the name check works. MATLAB
might load `addpath` or `mex` by itself, so those names don't refuse. The main proof that the clean run has no
warm-up, MEX compile, probe or probe-folder `addpath` is its pinned source, which the tests check line by line. The
pinned `run-command` action adds its own `plugins` folder to MATLAB's path in both runs. The receipt and the
missing probe folder support it. Functions cleared from memory before the receipt would not be listed.
`out_pair/clean_receipt.json` sums up the clean run: release, flag counts, initial process environment, CPU, the suite,
input, `mkl.so` and `libmwmathspec.so` hashes from its start record, cases, repetitions and result hashes. **The clean
run's receipt does not prove the effective MKL settings. Only the probed run does.** **Which `mkl.so` the clean run
loaded is inferred, not proven**, because its receipt doesn't record it. The inference rests on the file pinned before
any run, the matching file hashes before each run, the matching release and start records, and the probed run's proof
of its own provider.

### Every difference between the registered suite and the clean run

`run_<version>_clean.m` is the registered `run_<version>.m`, and `clean_entry.m` is its `capture_entry.m`, with only
these changes. Nothing is added before the cases.

| Change | Reason |
|---|---|
| The function names, and comments | They are new files. |
| `out` becomes `out_clean`, in both files | Each run has its own folder. |
| The runner calls `clean_entry` instead of `capture_entry` | The probed run's `capture_entry.m` is a different file. |
| The runner's two checks that the current MKL_NUM_THREADS is 1 are gone, and the entry file's check covers only the other two variables | MATLAB clears it (run 46266477832), so the registered checks can't pass. It is recorded only (Sam, 29 Nov 2026). The initial process environment must still be exact. |
| `run_receipt(out,'clean')` is the last call, after `provenance.json` | The clean run's own record. |

### Every difference between the clean run and the probed run

| Probed run only | Reason |
|---|---|
| `effective_warmup` before the cases and again after the last probe | The warm-up, and its extra check. |
| `mkdir` and `addpath` of the probe folder, two `mex` compiles, and two `which` checks | The probes. |
| `mkl_probe`, `check_effective_mkl` and `wrapper_target` before and after the cases, and checks that the provider and dynamic flag didn't change | The proof of the effective MKL settings and the wrapper targets. |
| `capture_entry.m` is the gate's version, not `clean_entry.m`: it also counts `-batch`, `-r` and other flags, writes `argv_census.tsv`, and records the form of the `-batch` command | The startup gate. The clean run counts the same flags in its receipt, after the cases, so that nothing is added before them. |
| Extra fields in `provenance.json` (the gate, the expected mode, the provider and the entry counts) | Records of the above. |
| The folder `out`, the receipt's role, and comments | Each run's own names. |

## Time limits

**No registered run time exists for either suite.** V1428's registered workflow has never run. V1427's only run,
46136330390, never reached the cases: MATLAB exited with status 1 and the step hung until the 30-minute job limit
(1,689 s in the MATLAB step). That isn't a case time, but it is why each MATLAB step has its own limit.

The limits use what similar runs took. The MATLAB step of V1422 to V1425, with two repetitions each, took 17, 13, 9 and
5 s (runs 45932656059, 45935975850, 46075683724 and 46103640544). Their cases differ from these, so they show only the
scale. In step (b) (run 46316546091, 35 successful jobs), one MATLAB start with its measurements took 5 to 11 s,
including the probe compile in the query jobs. `setup-matlab` took 54 to 111 s and checkout 5 to 14 s. Each whole job
took 74 to 143 s.

| Part | Limit | Why |
|---|---|---|
| Everything before the MATLAB runs, except the static record | 8 min (no step limit) | Whole step (b) jobs took up to 143 s. |
| Static record | 5 min | Its own limit, as in step (b). |
| Clean run | 15 min | The limit the single MATLAB step already had. Similar runs took at most 17 s, but these cases are untimed, and a run that stops at its limit can't be repeated. |
| Probed run | 15 min | The same, plus the warm-ups, two compiles and the probes. |
| Checks and upload | 2 min (no step limit) | Hashing, comparing and uploading small files. |
| **Job** | **45 min** | The sum, so a hung MATLAB run meets its own step limit first. The steps that always run can then still save the evidence. |

Only genuine MATLAB can show how long these cases take, or how long the two starts and the compile take together.
Everything runs on GitHub's free hosted runners, with at most 6 jobs at a time in each workflow.

## Artifact

The artifact's root holds `out/` (the job record and the probed run), `out_clean/` (the clean run) and `out_pair/` (the
two start records, the seal, the clean receipt and `sha256_manifest.txt`, which covers every file in the three folders
except itself). A job that stops early has only the folders it reached. The job's CPU record is
`out/original_cpu.txt`, and `out_clean/original_cpu.txt` starts with a copy of it.

## Files

`run_<version>_clean.m`, `clean_entry.m`, `run_receipt.m` and `pair_gate.py` are described above. The last three are
the same in both suites.

`hash_loaded.py` and `mkl_probe.c` are byte copies of `../effective_mkl_v1427_v1428/` at main 7afd40db; `wrapper_target.c`
and `wrapper_target.py` are byte copies of `../wrapper_target_v1/`; `wrapper_static.sh` is a byte copy of step (b)'s
record-only script. The tests are in `../effective_gate_b_tools/`, and they check these equalities. They also check the
workflow and MATLAB text against `../effective_gate_b_tools/expected_text.py`, which the workflow generator never
writes, so a change to either must be made there by hand too.

Workflow: `.github/workflows/matlab-r2026b-mixed-regress-v1427-effective-mkl.yml`. Every suite file is pinned by SHA-256 in its first step.
