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

The probe has not yet run on genuine MATLAB: no workflow carrying it has
been dispatched, so its behaviour against MathWorks' bundled MKL is
unverified until the first run.

Local synthetic checks, each also under python3 -O: python3
test_arm_receipt.py -v, python3 test_hash_loaded.py -v, and python3
test_probe_abi.py -v (needs a C compiler; mock providers only).
No frozen holdout data is used. No genuine runtime results are claimed
before dispatch and independent custody review.
