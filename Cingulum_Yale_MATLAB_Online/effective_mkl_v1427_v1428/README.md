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

Effective profile (owner decision 29 Nov 2026): the query-only arm reads,
from the same mapped provider before the first kernel and after the last,
MKL_Get_Max_Threads, MKL_Domain_Get_Max_Threads for BLAS and LAPACK, and
MKL_CBWR_Get with MKL_CBWR_BRANCH and MKL_CBWR_ALL (exact case-sensitive C
API, getters only, no setters; declarations and constants from the pinned
mkl_service.h and mkl_types.h). hash_loaded.py writes effective_profile.txt:
EFFECTIVE_PROFILE_MATCH only if every thread limit is 1 and both CBWR values
equal the job profile in both phases (COMPATIBLE = 3; DEFAULT, MKL_CBWR
unset, = MKL_CBWR_BRANCH_OFF 1; AUTO, STRICT bits or error codes fail). It
exits 1 when provider evidence is unqualified. This in-process proof
replaces the MATLAB current getenv requirement; the initial procfs
environment must still match exactly.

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

The probe has not yet run on genuine MATLAB: no workflow carrying it has
been dispatched, so its behaviour against MathWorks' bundled MKL is
unverified until the first run.

Local synthetic checks, each also under python3 -O: python3
test_arm_receipt.py -v, python3 test_hash_loaded.py -v, and python3
test_probe_abi.py -v (needs a C compiler; mock providers only).
probe_cases.py holds the cases the first two share.
No frozen holdout data is used. No genuine runtime results are claimed
before dispatch and independent custody review.
