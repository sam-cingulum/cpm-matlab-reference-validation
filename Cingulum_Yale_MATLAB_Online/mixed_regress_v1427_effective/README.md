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
  MKL_NUM_THREADS is **recorded only** (MATLAB clears it; run 46266477832). One `-singleCompThread`, one `-batch` in
  the helper's form, no `-r`.
- **Threads.** In process, before and after: `mkl_serv_get_max_threads`, `mkl_serv_domain_get_max_threads` (BLAS,
  LAPACK) are 1, and `mkl_serv_get_dynamic` is 0 or 1 and unchanged. Getters only, never a setter.
- **CBWR.** `MKL_CBWR_Get(BRANCH)` and `MKL_CBWR_Get(ALL)` both report AUTO (2) before and after: the effective mode,
  not the COMPATIBLE label. The version string names oneMKL 2025.3 build 20251007.
- **CPU.** A job on any CPU but AMD EPYC 7763 or 9V45 refuses before MATLAB starts, and `verify_effective.py` checks
  the model again from `original_cpu.txt`. Replicas (matrix `replica`) give each OS a chance at an approved CPU.
  **Scoring rule (preregistered here, applied by the private scorer):** the scored job of an OS is its
  lowest-numbered replica on EPYC 7763, else on 9V45, whatever its outcome; the others are recorded and nothing is
  ever rerun.
- **Side effects.** `effective_warmup.m` writes a fixed BLAS/LAPACK workload's words before the probes are compiled
  (`warmup_before.bin`) and again after the last probe and wrapper-target call (`warmup_after.bin`). They must be
  equal bytes; `verify_effective.py` then writes `side_effects.txt` as NO_OBSERVED_WORD_EFFECT. A PASS includes it.
- **Backend rule.** `CPM_BACKEND_RULE: WRAPPER_TO_PROVIDER`. MATLAB's `dgemm_`/`ddot_` (libmwblas.so) and
  `dgeqrf_`/`dpotrf_` (libmwlapack.so) are global wrappers, not the provider. Each is
  `mov GOT(<name>vector)(%rip),%rax; jmp *(%rax)` (run 46316546091, `wrapper-static.txt`). `wrapper_target.c`
  reads the GOT slot, then the wrapper's own `<name>vector` variable it points to (never writing either), and follows
  the function pointer into an r-x mapping of the qualified provider, in both phases, after the warm-up.
  `wrapper_target.py` turns the two phases into `wrapper_target.txt`, and `verify_effective.py` recomputes that
  verdict, and requires it to start with `WRAPPER_TARGETS_PROVIDER | ` for this provider. A NULL slot, an unfilled
  vector or an out-of-provider target is `WRAPPER_TARGET_UNPROVEN` and refuses.
- **Warm-up.** Run before the probes, so MATLAB has mapped `mkl.so` and filled the wrapper vectors. It is the step (b)
  warm-up (tiers 4 and 64: A*B, A\\r, chol), plus `dot` and `qr` at the step (b) kernel sizes, because in run 46316546091
  MATLAB's first DDOT and DGEQRF came only in the measured kernels.

## Files

`hash_loaded.py` and `mkl_probe.c` are byte copies of `../effective_mkl_v1427_v1428/` at main 7afd40db; `wrapper_target.c`
and `wrapper_target.py` are byte copies of `../wrapper_target_v1/`; `wrapper_static.sh` is a byte copy of step (b)'s
record-only script. The tests are in `../effective_gate_b_tools/`, and they check these equalities.

Workflow: `.github/workflows/matlab-r2026b-mixed-regress-v1427-effective-mkl.yml`. Every suite file is pinned by SHA-256 in its first step.
