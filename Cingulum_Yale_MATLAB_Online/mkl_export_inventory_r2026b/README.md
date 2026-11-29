# R2026b MKL export inventory (no MATLAB execution)

A read-only listing of what MATLAB R2026b's own maths libraries export and
import. The workflow installs MATLAB with the same pinned setup action and
products as the effective-MKL diagnostic (gate A, run 46219940834) and reads the
installed files with readelf, nm and strings. **It never starts MATLAB.**

Why: gate A found that mkl.so is loaded lazily, that MKL_Get_Max_Threads,
MKL_Domain_Get_Max_Threads and MKL_Get_Dynamic did not resolve in it, and that
MKL_VERBOSE reports CNR:AUTO while MKL_CBWR=COMPATIBLE is set. Before any
probe change, the inventory records which entry points exist, under which
names (exact, case or Fortran variants), and which MATLAB libraries import CBWR
or thread setters and getters.

Workflow: `.github/workflows/matlab-r2026b-mkl-export-inventory.yml`, a
workflow_dispatch only, matrix ubuntu-22.04 and ubuntu-24.04, one job per OS.

## How "no MATLAB" is enforced

1. **No step can start MATLAB.** The workflow has exactly three `uses:` steps:
   checkout, setup-matlab and upload-artifact, all pinned by commit SHA. There is
   no matlab-actions/run-command step, and no `run:` line calls matlab,
   matlab-batch or mpm (pinned by `test_inventory_receipt.Workflow`). The
   pinned setup-matlab bundle (dist/setup/index.js 353b7e6f…, checked in the job)
   runs only chmod, mpm install, MathWorks' dependency script and tar. It puts
   MATLAB's bin and matlab-batch on PATH but never runs them.
2. **MATLAB is off PATH.** The inventory step removes every PATH entry under
   /opt/hostedtoolcache/MATLAB or /opt/hostedtoolcache/matlab-batch, records
   each one, and exits 88 if `command -v` still finds matlab, matlab-batch or
   mpm.
3. **Every exec is traced.** inventory.sh runs under
   `strace -f -e trace=execve,execveat` via `env -i PATH=/usr/bin:/bin`. The
   reader parses every execve and execveat record, including split
   unfinished/resumed ones; an execveat is judged by its resolved path and a
   record it cannot resolve is refused. Paths are normalised lexically (`.`,
   `..`, repeated slashes) before the under-MATLAB test, so `/usr/bin/../../opt/
   hostedtoolcache/MATLAB/...` is still caught. It refuses any
   attempt, successful or failed, at a path under either tool cache or at a
   program named MATLAB, MathWorks or mpm. It also refuses any successful exec
   that is not exactly /usr/bin or /bin plus one of env, bash, mktemp, mkdir,
   readelf, nm, strings, sha256sum, find, sort, stat, cut, grep or cat. The trace
   must begin with env and show readelf, nm and strings running.
4. **No MATLAB process at any point we can see.** Three snapshots of every live
   process (pid, comm and resolved /proc/PID/exe, taken with sudo) are recorded:
   before setup-matlab, after it, and after the inventory. Any comm or executable
   that names MATLAB, MathWorks or mpm, or lies under either tool cache, refuses
   the receipt.
5. **No MATLAB preference folder.** MATLAB creates ~/.matlab at startup. It must
   be absent before setup and after the inventory.

What this does not cover: a process that starts and exits between two
snapshots inside the setup-matlab step itself. The pinned bundle's source (1),
the prefdir check (5) and the snapshot after setup (4) cover that step.

## Record

`out/` per job (uploaded with `manifest.txt`, a sha256 of every file):

- identity.txt: run, attempt, ref, head, job, os, then **lscpu (CPU model)**,
  uname, the suite and workflow SHA-256, libmwmathspec.so (pinned 625bc659…),
  the setup bundle and the MATLAB root.
- no_matlab.txt, procs-{before_setup,after_setup,after_inventory}.tsv,
  execve.trace, trace_tool.txt (strace and binutils package versions).
- lib/NAME.{dynamic,dynsym,versions,nm-defined,nm-undefined,strings}.txt for
  mkl.so, libmwblas.so, libmwlapack.so, libmwompwrapper.so (bin/glnxa64),
  libiomp5.so (sys/os/glnxa64) and libmwmathspec.so; targets.tsv says which are
  present.
- files.tsv: size and SHA-256 of every installed file whose name contains mkl,
  blas, lapack, libiomp, ompwrapper or gomp, every .spec, and libmwmathspec.so.
- scanned.tsv and symbols.tsv: every library, MEX file and executable under
  bin/glnxa64 and sys/os/glnxa64, with each dynamic symbol naming cbwr, mkl_,
  threads, omp_ or kmp_ (any case), imported or defined. The scanned.tsv state is
  `elf` (readelf and nm both worked), `elf_nm_failed` (a valid ELF header but nm
  failed; the reader reports it as an inventory problem) or `not_elf` (only when
  `readelf -h` itself fails). nm rows of kind GNU_UNIQUE and `<OS specific>: N`
  are parsed, and identity lines follow a strict grammar.
- text/: bin/matlab, bin/.matlab7rc.sh, VersionInfo.xml, and every line under
  bin/ and toolbox/local naming MKL_, KMP_, OMP_, CBWR, BLAS_VERSION or
  LAPACK_VERSION.
- inventory_receipt.json, written by inventory_receipt.py.

## Receipt

`python3 inventory_receipt.py OUT [--write RECEIPT.json]` gives two separate
verdicts:

- `no_matlab`: MATLAB_EXECUTION_EXCLUDED, or NOT_EXCLUDED with every reason;
- `inventory`: INVENTORY_COMPLETE, or INCOMPLETE with every reason.

Files the workflow or inventory.sh generate are read as exact bytes: strict
UTF-8, LF only, a final LF, no CR. Tool output is decoded strictly where it is
parsed. MathWorks text is kept by digest. A parse gap never hides raw output,
because everything is in custody.

The report holds facts only:
- for each of the probe's five names, and each target library, the readelf
  type, bind, visibility and section, and the nm kinds;
- case and Fortran variants, such as mkl_get_max_threads and mkl_cbwr_get_;
- which installed files import or define each filtered symbol;
- the NEEDED, SONAME and RUNPATH entries;
- the CBWR and CNR lines and MKL_, KMP_ and OMP_ names among mkl.so's strings.

It qualifies nothing. An export shows that a name exists, not that MATLAB
calls it, and a string shows text, not behaviour. The three CBWR hypotheses
(MATLAB sets CBWR itself; mkl.so ignores MKL_CBWR; the CNR text is only a
label) are settled only by the later runtime dispatch. The inventory says
which getter names that dispatch can use, and which libraries to watch.

## Tests

    python3 -B test_inventory_receipt.py      # and with -O

- 50 no-MATLAB adversaries and 40 inventory adversaries; each must flip its own
  verdict only.
- The valid fixture uses real strace 5.16/6.8 and binutils 2.38/2.42 output
  (fixtures/, captured in ubuntu:22.04 and ubuntu:24.04).
- Static checks of the workflow.
- An end-to-end run of inventory.sh under strace on a stand-in install. It is
  skipped without strace and binutils. It passes on the host and in both
  Ubuntu images.

## One shot

Dispatch only on the lead's go, once, after review and merge. Never rerun.
The evidence goes to `~/.local/state/cpm-fable/` with SHA256SUMS.
