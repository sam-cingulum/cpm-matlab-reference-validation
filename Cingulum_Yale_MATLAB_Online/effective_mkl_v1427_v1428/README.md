# Effective MKL instrumentation isolation

Each of three independent MATLAB processes uses the same pinned action and
one startup -singleCompThread flag, in each Ubuntu 22.04/24.04 matrix.
Only the query-only arm compiles and invokes the read-only MEX. Only the
verbose-only action step receives MKL_VERBOSE=1 at process startup.
Uninstrumented means no MEX or verbose controls; common entry, procfs,
thread-count, mapping and exact binary64 recording are present in all arms.
No runtime setter or replacement library is used.

Both repetitions save all GEMM, dot, QR Q/R and Cholesky words and deterministic
inputs in little-endian binary64 files, in MATLAB column-major order.
The receipt records exact repeat equality and the existing strict startup
control outcome independently. Provider logs are mandatory only in the
query-only arm; in the other two arms their presence is rejected.
Mapped paths/device/inode are observed in each MATLAB phase. Provider-file
SHA-256 is calculated after MATLAB exits and is explicitly post-run evidence.

The raw authenticated GitHub job log must be acquired with the matching
run/attempt/job/artifact metadata and verified ZIP, then separately supplied:

    python3 arm_receipt.py EXTRACTED_OUT ARM --job-log RAW_JOB_LOG --write RECEIPT.json
    python3 compare_arms.py UNINSTRUMENTED_OUT QUERY_ONLY_OUT VERBOSE_ONLY_OUT

The comparison requires matched approved CPU model, OS, execution head,
run and attempt, and exact input bytes. The receipt binds verbose function
calls to kernel markers and records actual NThr, explicit CBWR and CNR
tokens separately. Missing operation-specific NThr evidence, missing
explicit CBWR, and quiet-arm verbose contamination are visible. CNR is not
assumed to prove CBWR. GitHub API custody remains an external prerequisite
to interpreting these diagnostic receipts. The in-job receipt deliberately
marks raw-job-log evidence as pending until acquisition. A valid exact
repeat receipt, mapped provider or exact cross-arm result does not alone
qualify MATLAB startup or any numerical certification.

Effective profile (owner rulings 29 Nov 2026, step (b); this suite is edited in
place, so the v1427/v1428 workflow and probe files are the same paths as gate A.
Gate A run 46219940834 stays spent and nothing here reruns it):

- CBWR: the gate requires the effective mode the loaded MKL reports in-process.
  MKL_CBWR_Get(MKL_CBWR_BRANCH) and MKL_CBWR_Get(MKL_CBWR_ALL) are recorded raw
  and must both equal MKL_CBWR_AUTO = 2 (mkl_types.h:138; BRANCH_OFF 1 :137,
  COMPATIBLE 3 :139), before and after. The job label (COMPATIBLE, or None for
  MKL_CBWR unset) is only a label; the verdict no longer depends on it. Any
  other effective mode, including COMPATIBLE 3, fails closed. The CPU must also
  be an approved model (AMD EPYC 7763 or 9V45), checked from identity.txt.
- Threads: the internal getters mkl_serv_get_max_threads,
  mkl_serv_domain_get_max_threads (BLAS 1, LAPACK 5) and mkl_serv_get_dynamic,
  read in-process, getters only, before and after. Every thread value must be 1;
  dynamic is recorded, must be 0 or 1, and must not change between phases.
  Sam's ruling 29 Nov: mkl_serv_get_dynamic may be 0 or 1 and must not change
  before/after; both thread counts must be 1. Never
  any setter. MKL_VERBOSE NThr:1 per call and maxNumCompThreads = 1 are backup
  evidence only. ABI evidence: on the local oneMKL 2026.0 the domain argument is
  passed by value (libmkl_intel_thread.so.3 reads %edi) and mkl_serv_get_max_threads
  is the same function with domain -1. MATLAB's own 2025.3 runtime was not
  checkable offline; the no-MATLAB preflight (preflight.sh, in every query-only job before MATLAB
  starts) is therefore the first test of these getters against the real library.
- Pinned build: the provider is bin/glnxa64/mkl.so with size 59532072, SHA-256
  afbb1eb0bf3423ab2b049f10047f1d89de097848ded1dd25db060baf81427d04 (identical on
  both OS in the 46253901459 inventory) and a version string containing
  "Version 2025.3-Product Build 20251007". Any other build fails closed.
- Warm-up: the same warm-up is run in every arm before the before-probe (stage
  after_warmup, query-only: before the MEX is compiled and probed). Tier 4 is the
  ruled 4x4 A*B, A\b and chol; tier 64 repeats them at 64x64 in case MATLAB keeps
  tiny products to itself (an addition to the ruling). The words are saved
  (warm4-*.bin, warm64-*.bin) and compared across arms.
- Replicas and scoring (second dispatch, after run 46266477832): one dispatch runs 15 uninstrumented
  replicas and 12 replicas of each instrumented arm (query-only, verbose-only) on each OS, 78 jobs.
  Run 46266477832 found only 15 of its 30 hosted runners on an approved CPU (EPYC 7763 11, 9V45 4; the
  others 9V74 or Intel Xeon, refused before MATLAB), and a missing same-CPU baseline is NOT_PASS, so the
  9/3/3 design of that run was more likely than not (57% at that mix) to be NOT_PASS from CPU luck alone,
  whatever the code did. cpu_luck.py has the exact arithmetic (a closed form checked against brute force
  through the real scoring functions by test_cpu_luck.py): 15/12/12 under the rule below is 0.49% at the mix
  of that run, and 6.9% at a pessimistic 35% approved. The workflow matrix is os x arm x replica 1..15 with
  the instrumented arms' replicas 13..15 excluded (a test expands it and compares it with
  score_replicas.REPLICAS). Jobs beyond the matrix limit queue (max-parallel: 6; about half of the jobs
  refuse within a minute). Why 6: no earlier dispatch installed MATLAB on more than 6 runners at once, and a
  transient failure of a scored replica counts under the no-rerun rule. The 15-minute job timeout applies
  per job once it runs, and a workflow run may last up to 35 days.
  Each job refuses early on an unapproved CPU or a mkl.so that does not match the pin. score_replicas.py
  applies the preregistered rule written in its docstring, a function of identity.txt alone and fixed
  before the dispatch: the scored job of an (os, arm) is its lowest-numbered replica on the preferred CPU
  (EPYC 7763; 9V45 only if the arm has no 7763 replica), whatever its outcome; the others are recorded,
  nothing is rerun. The baseline for an instrument arm is the lowest-numbered uninstrumented replica (of
  1..15) on the same CPU model, which for 7763 is the scored uninstrumented job itself. An absent replica met before
  the preferred job is found makes that arm INCONCLUSIVE_LOWER_REPLICA_ABSENT (nothing is scored). The result
  carries dispatch_complete (all 78 jobs), side_effects_all_clear and overall_verdict: PASS only
  when all 78 jobs are present, every arm gate is a passing one and every side-effect verdict is
  NO_OBSERVED_WORD_EFFECT. Zero tolerance: WORD_EFFECT_OBSERVED, NO_SAME_CPU_BASELINE, a missing
  job or any INCONCLUSIVE gate is NOT_PASS.
- No-MATLAB ABI preflight (lead's ruling of 29 Nov 2026; every query-only job, after setup-matlab,
  before MATLAB starts): preflight.sh compiles mkl_probe.c with -DCPM_PREFLIGHT (the same run_probe
  code, a standalone main, still one byte-identical file) and, in a process that is not MATLAB,
  dlopens MATLAB's own bin/glnxa64/mkl.so (size and sha256 pinned) and calls exactly the same
  getters, before and after, in two runs: a = MKL_NUM_THREADS=1, MKL_CBWR=AUTO (must read 1/1/1 and
  AUTO 2/2, and is the gate's own EFFECTIVE_PROFILE_MATCH), b = MKL_NUM_THREADS=2, MKL_CBWR=COMPATIBLE
  (must read 2/2/2 and 3/3). The getters therefore read back what was set, so a wrong ABI (crash,
  garbled domain argument, constant answer) refuses the job before MATLAB; so do a dlopen failure or an
  unresolved dependency. The environment is exactly: LD_LIBRARY_PATH=<root>/bin/glnxa64:<root>/sys/os/glnxa64
  (the sibling libraries of mkl.so, libiomp5 among them), PATH, LC_ALL=C, the two run variables and
  OMP_NUM_THREADS; no LD_PRELOAD. Recorded flat in the artifact: preflight-env.txt (what was set),
  preflight-ldd.txt, preflight-objdump.txt (objdump -T of the five getters and their disassembly),
  preflight-dlopen.txt, the four preflight-{a,b}-{before,after}.tsv phases, and preflight_result.txt
  (PREFLIGHT_ABI_OK plus the sha256 of each file). preflight_check.py judges them with the gate's own
  structural validator; the arm receipt binds them and the provider must be the one MATLAB then used.
  Local limit: mock providers only (the real mkl.so exists only in the job).
- Static wrapper record (30 Nov 2026, record only): every query-only job, after the preflight and before MATLAB
  starts, runs wrapper_static.sh in its own process (continue-on-error, 5-minute timeout, always exits 0): it only
  reads MATLAB's libmwblas.so and libmwlapack.so with readelf, objdump and sha256sum and writes wrapper-static.txt
  (needed libraries, dynamic symbols, relocations, and the first instructions of dgemm_ and ddot_ in libmwblas.so,
  dgeqrf_ and dpotrf_ in libmwlapack.so). No MATLAB, no library load, nothing in the measured process: the receipt, the
  scorer and compare_arms never read it. It gives gate B the real layout of the wrappers before the reviewed
  wrapper-target proof (CPM_BACKEND_RULE WRAPPER_TO_PROVIDER, which fails closed until that proof exists) is written; the
  in-MATLAB wrapper_target add-on is not in this dispatch (see the PR for why).
- Records (not verdicts): effective_records.txt holds the raw CBWR values of both
  phases and is bound byte for byte in the receipt. The receipt field
  hypothesis_records (RECORD_ONLY_NOT_A_VERDICT) restates, for H1 to H3, the
  requested MKL_CBWR environment, native getenv, raw effective CBWR before and
  after and whether it changed, the version string, MKL_VERBOSE CNR tokens, the
  first call, banners and the warm-up call count.

hash_loaded.py writes effective_profile.txt: EFFECTIVE_PROFILE_MATCH only if all
thread getters are 1 and both CBWR values are AUTO in both phases, on the pinned
build; EFFECTIVE_PROFILE_MISMATCH otherwise. It exits 1 when provider evidence
is unqualified. The probe honours provider_digest's return value and records
noload_unavailable instead of calling a getter when a library could not be
re-opened without loading. This in-process proof replaces the MATLAB current
getenv requirement; the initial procfs environment must still match exactly.

Probe evidence required by D3's review (29 Nov 2026), all from the same
mapped provider and all fail-closed in hash_loaded.py:
- Pinned declarations and constants: the probe prints both header SHA-256
  pins and every domain/CBWR constant it passes with its header line
  (MKL_DOMAIN_BLAS 1 mkl_types.h:119, MKL_DOMAIN_LAPACK 5 :123,
  MKL_CBWR_BRANCH 1 :128, MKL_CBWR_ALL ~0 = -1 :129) before the precheck;
  the parser requires these exact values.
- Executable mapping: each queried symbol's address must lie in an r-x,
  non-writable /proc/self/maps record whose pathname, device and inode are
  the provider's, before and after the queries ("symbol" rows); a name
  exported only as data fails.
- Provider bytes: an in-process SHA-256 and size of the provider file is
  taken before and after the queries; both must agree with each other,
  across phases, with the mapped identity size and with the post-run digest.
- Backend ownership: after the postcheck the probe resolves dgemm_, ddot_
  (BLAS), dgeqrf_ and dpotrf_ (LAPACK) through the provider handle and the
  global scope. backend_ownership.txt is BACKEND_PROVIDER_OWNS_ALL only if
  every entry point is executable code of the provider itself and the
  global scope either does not define it or resolves it to the same
  provider in both phases; otherwise BACKEND_UNPROVEN with the reason. This
  is symbol ownership; that MKL executed the kernels is shown only by the
  verbose arm's MKL_VERBOSE records.
- Separate arms: uninstrumented (baseline), query-only and verbose-only run
  as independent MATLAB processes; compare_arms.py gives each instrumented
  arm its own instrument_side_effects verdict against the baseline over
  every output word, so a query or verbose perturbation is attributed to
  that instrument alone.
- Fatal probe records: query_unavailable, digest_unavailable and
  noload_unavailable (a loaded MATLAB math library that could not be
  re-opened without loading, so it was never searched) each make
  hash_loaded.py write UNQUALIFIED_PROVIDER_EVIDENCE.
- One shared validator: hash_loaded.structural() is the only parser of the
  raw phases. It reads the two record files and nothing else: exact record
  grammar and fatal records; canonical rooted paths (exact, absolute, no
  "." or "..", strictly inside /opt/hostedtoolcache/MATLAB); positive inode
  and size; one identity per library within a phase and across phases;
  query type bounds (positive C int thread limits, C int CBWR, dynamic flag
  0 or 1, non-blank version); pins and constants before the precheck;
  symbol, digest and provider-identity rows bracketing the queries; the
  in-process digest size equal to the identity size; the same provider,
  identity and bytes across phases. verdict_texts() gives the exact
  effective_profile.txt and backend_ownership.txt bytes, reasons included,
  and check_hash_listing() requires the post-run listing to hold exactly the
  observed libraries in sorted order, with the in-process provider digest.
- Post-run facts, checked only by hash_loaded.post_run() on the runner and
  not repeatable from receipt bytes: the MATLAB root and every library path
  canonical on disk, a regular file whose dev/inode/size equal the probe's
  identity, unchanged while hashed, and every non-provider library's post-run
  digest. A refusal there is written as "PostRunError: ...".
- Receipt binding: arm_receipt.py runs the same structural() and
  verdict_texts() on the query arm's raw phases, with the job profile pinned
  to COMPATIBLE, and requires every summary byte to equal the result. A
  structural rejection must appear as UNQUALIFIED with exactly that error
  and the unqualified profile, backend and empty listing. Qualified raw
  phases may sit behind an UNQUALIFIED summary only with a PostRunError.
  Anything else, a summary claiming more than the raw phases or a
  different reason, makes the receipt INCOMPLETE_OR_INVALID.
  Summaries are compared as their exact bytes (strict UTF-8, no newline
  translation), so a CRLF, a lone CR or a missing final LF is refused. The
  receipt's provider, profile and backend fields come from those validated
  values; no summary file is read twice. entry.txt and the maps snapshots
  are MATLAB fprintf('%s\n') output: each must be strict UTF-8 LF lines with
  no CR, and only LF separates lines. compare_arms.py reads identity.txt
  under the same grammar, and refuses surrounding whitespace on every value
  it uses (run, attempt, ref, head, os, arm, and the lscpu model after its
  space padding). The job log is GitHub's authenticated output, not a file
  this suite generates, and keeps its tolerant reading so that a genuine
  one-shot log is never refused for its format.
  test_hash_loaded.py checks, on all of its CLI cases, that the receipt
  reproduces what hash_loaded.py wrote; test_arm_receipt.py runs every one
  of those cases through a full receipt in both phases.

Strict startup controls, audited against the rulings of 29 Nov 2026 (second dispatch repair):
run 46266477832 (step (b), NOT_PASS) failed all six scored arm gates as STARTUP_CONTROLS_FAIL because
arm_receipt.py still required MATLAB's own getenv('MKL_NUM_THREADS') to be 1 at every stage. Genuine
MATLAB R2026b clears that variable (<empty> in all 90 snapshots of the 15 MATLAB jobs), and the ruling
had replaced that getenv by the in-process MKL thread getters. The old test suite modelled MATLAB as
leaving it at 1 and even asserted that <empty> fails, so nothing caught it. Now each control, once:

| control | judged? | why |
|---|---|---|
| launch environment MKL_NUM_THREADS=1, OMP_NUM_THREADS=1, MKL_CBWR=COMPATIBLE, each exactly once (/proc/self/environ at every stage) | yes | ruling (i): the process was launched as specified |
| MATLAB getenv MKL_NUM_THREADS | **recorded only** | MATLAB clears it; the in-process getters (EFFECTIVE_PROFILE_MATCH) carry it |
| MATLAB getenv OMP_NUM_THREADS = 1 | yes | observed 90/90; MATLAB leaves it, so a change is an anomaly in the shared launch |
| MATLAB getenv MKL_CBWR = COMPATIBLE | yes | observed 90/90, the job label; the effective mode is judged separately in-process |
| maxNumCompThreads() = 1 at every stage | yes | observed 90/90; -singleCompThread consequence; MKL_VERBOSE NThr:1 stays the backup |
| argv has one -singleCompThread and one -batch | yes | ruling (ii) |
| MKL_VERBOSE: initial 1 only in the verbose arm, quiet arms empty or 0 | yes | arm definition |
| everything else (markers, stages, warm-up order, maps, words, exact repeat) | yes | structure of the one diagnostic; unchanged |

test_strict_startup_controls_audit kills each judged row in the first, a middle and the last stage, and
test_genuine_matlab_entry_logs_match_the_strict_controls reads the real entry.txt of each arm from the run
(real_run_46266477832/). test_replay_custody.py replays the 15 MATLAB jobs of that run, read-only, when
CPM_REPLAY_EXTRACTED points at the custody; that run's verdict stays NOT_PASS and nothing is rescored.

Earlier runs: their COMPATIBLE and DEFAULT labels (words unchanged, no frozen
file edited) carry a written note in EARLIER_RUNS_NOTE.md: the effective mode in
those runs was AUTO.

Yale copy list (the gate is Yale's own to re-pin; byte copies from the merged
main): mkl_probe.c and hash_loaded.py into yale36_original_only/, the matching
VALIDATOR_SHA256 in effective_gate.py, workflow pins and private file lists, and
the same effective_warmup (run_effective_mkl.m, same inputs) before Yale's
before-probe. The Yale expectations change: the profile is thread getters 1 and
effective AUTO (job label COMPATIBLE or None), the pinned mkl.so, internal
mkl_serv_* query names, constants rows BRANCH_OFF/AUTO/COMPATIBLE, unqualified_record
rows and the new effective_records.txt.

The probe has not yet run on genuine MATLAB: no workflow carrying it has
been dispatched, so its behaviour against MathWorks' bundled MKL is
unverified until the first run.

Local synthetic checks, each also under python3 -O: python3
test_arm_receipt.py -v, python3 test_hash_loaded.py -v, and python3
test_probe_abi.py -v (needs a C compiler; mock providers only; set TMPDIR to a
tmpfs or ext4 directory, since on btrfs the device numbers of stat and
/proc/self/maps differ and every provider reads as missing), and python3
test_score_replicas.py -v, and python3 test_preflight.py -v (also needs PyYAML, objdump, ldd and a tmpfs or ext4 TMPDIR).
probe_cases.py holds the cases the first two share.
No frozen holdout data is used. No genuine runtime results are claimed
before dispatch and independent custody review.
