# V1427 original-only acquisition with the effective-MKL gate (gate B, re-pinned onto main 7afd40db)

Original MATLAB only: 4,794 fresh mixed regress cases (14,280 binary32 coefficient words), on genuine MATLAB R2026b Update 1 (26.2.0.3433840),
AMD EPYC 7763 or 9V45, `-singleCompThread`. Two repetitions in each job must be byte-identical. Nothing native
runs here, and nothing here predicts or scores. Nothing in this directory has run on genuine MATLAB: the gate's
parts were run there only as step (b) (run 46316546091, which scored PASS), and the wrapper-target proof never.

This directory supersedes `../mixed_regress_v1427/` for acquisition only. The inputs are unchanged: `make_inputs.py` and
`input_sha256.txt` are byte copies, and the case loop in `run_v1427.m` is unchanged. What changed is the startup gate.

## What the gate requires (rulings of Sam, 29 and 30 Nov 2026)

- **No PATH shim.** The MathWorks action launches MATLAB directly; the workflow pins the action bundles, the
  original `libmwmathspec.so` and the one MKL build (`mkl.so`, size 59532072, SHA-256 `afbb1eb0...7d04`).
- **Controls.** The initial process environment is exact (MKL_NUM_THREADS=1, OMP_NUM_THREADS=1,
  MKL_CBWR=COMPATIBLE as the job label). Current OMP_NUM_THREADS and MKL_CBWR are exact. The current getenv
  MKL_NUM_THREADS is **recorded only** (MATLAB clears it; run 46266477832). Exactly one `-singleCompThread`, exactly
  one `-batch` and no `-r`. The form of the command after `-batch` is **recorded only** (MATCH, MISMATCH, ABSENT or
  AMBIGUOUS; never the command itself), because no genuine run has shown MATLAB's own unredacted token.
- **Threads.** In process, before and after: `mkl_serv_get_max_threads`, `mkl_serv_domain_get_max_threads` (BLAS,
  LAPACK) are 1, and `mkl_serv_get_dynamic` is 0 or 1 and unchanged. Getters only, never a setter.
- **CBWR.** `MKL_CBWR_Get(BRANCH)` and `MKL_CBWR_Get(ALL)` both report AUTO (2) before and after: the effective mode,
  not the COMPATIBLE label. The version string names oneMKL 2025.3 build 20251007.
- **CPU.** A job on any CPU but AMD EPYC 7763 or 9V45 refuses before MATLAB starts, and `verify_effective.py` checks
  the model again from `original_cpu.txt`. Replicas (matrix `replica`, 14 on each OS) give each OS a chance at an
  approved CPU. At the CPU rates each OS had in run 46316546091, CPU luck alone fails the dispatch of both
  workflows 0.69% of the time (`../effective_gate_b_tools/gate_b_luck.py`; only CPU luck is counted).
  **Scoring rule (preregistered here, applied by the private scorer; step (b)'s selection and absence rules):**
  - A job's OS, replica and CPU model come only from its own `original_cpu.txt` (`Job OS=`, `Replica=`,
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
- **Side effects.** `effective_warmup.m` writes a fixed BLAS/LAPACK workload's words before the probes are compiled
  (`warmup_before.bin`) and again after the last probe and wrapper-target call (`warmup_after.bin`). They must be
  equal bytes. `side_effects.txt` (NO_OBSERVED_WORD_EFFECT) is written last, by `verify_effective.py --side-effects`,
  once the gate, the summary scripts and the repetition comparison have all passed. So a job that any check refuses
  cannot contain it. **A scorer must not rely on that file alone**: it must also check the job's outcome and recompute
  the gate from the raw files.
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
- **Warm-up.** Run before the probes, so MATLAB has mapped `mkl.so` and filled the wrapper vectors. It is the step (b)
  warm-up (tiers 4 and 64: A*B, A\\r, chol), plus `dot` and `qr` at the step (b) kernel sizes, because in run 46316546091
  MATLAB's first DDOT and DGEQRF came only in the measured kernels.

## Files

`hash_loaded.py` and `mkl_probe.c` are byte copies of `../effective_mkl_v1427_v1428/` at main 7afd40db; `wrapper_target.c`
and `wrapper_target.py` are byte copies of `../wrapper_target_v1/`; `wrapper_static.sh` is a byte copy of step (b)'s
record-only script. The tests are in `../effective_gate_b_tools/`, and they check these equalities. They also check the
workflow and MATLAB text against `../effective_gate_b_tools/expected_text.py`, which the workflow generator never
writes, so a change to either must be made there by hand too.

Workflow: `.github/workflows/matlab-r2026b-mixed-regress-v1427-effective-mkl.yml`. Every suite file is pinned by SHA-256 in its first step.
