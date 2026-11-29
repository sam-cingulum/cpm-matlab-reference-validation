# Wrapper-target proof: probe add-on v1, adopted by gate B (30 Nov 2026)

Source-only. **It doesn't change `mkl_probe.c`, `hash_loaded.py` or any step (b) file.** Gate A and step (b) showed that
MATLAB's `dgemm_`/`ddot_` (libmwblas.so) and `dgeqrf_`/`dpotrf_` (libmwlapack.so) are global wrappers, not the provider.
The gate B suites carry byte copies of `wrapper_target.c` and `wrapper_target.py`; `../effective_gate_b_tools/test_gate_b.py` checks that.
Mock objects only: **none of this has run on genuine MATLAB.**

**What it proves.** It shows which code MATLAB's wrapper entry points actually dispatch to:
- `dgemm_` and `ddot_` in `<root>/bin/glnxa64/libmwblas.so`;
- `dgeqrf_` and `dpotrf_` in `<root>/bin/glnxa64/libmwlapack.so`.

It proves this by following the machine-code chain without executing it:
- `endbr64`;
- `jmp rel8/rel32`;
- `jmp *slot(%rip)`, with or without a bnd prefix;
- `mov slot(%rip),%rax; jmp *%rax`;
- `mov slot(%rip),%r11; jmp *%r11`;
- **`mov slot(%rip),%rax; jmp *(%rax)`**, a double indirection (added 30 Nov 2026).

**The double indirection is the real shape.** In every query-only job of run 46316546091 (`wrapper-static.txt`, identical
in all 14), each of the four entry points is `48 8b 05 <rel32>; ff 20`: `mov GOT(<name>vector)(%rip),%rax; jmp *(%rax)`. The GOT
slot (`R_X86_64_GLOB_DAT`) holds the address of the wrapper's own data symbol `<name>vector` (`dgemm_vector`, ...), and the
jump goes to the function pointer stored in that variable, which MATLAB's binder fills at run time. The decoder reads the
slot, then the variable (read only, never written), and follows the pointer. A `vector` record names the variable's
object and offset and whether it is the wrapper's own symbol (`dlsym` of the wrapper handle): a variable defined
elsewhere (an interposing library) ends the chain `WRAPPER_TARGET_UNPROVEN`. The variable must lie in a readable,
non-executable mapping of a loaded object. The ends that are not the provider, with their reasons:
`null_slot` (the GOT slot is NULL), `unmapped_vector` (the variable is not in readable data), `null_vector` (not
filled), `unfilled_vector` (the pointer still lies inside the wrapper itself, an unfilled resolver stub).

Every code hop must sit in an r-x file mapping of the object `dladdr` names (exact path, device and inode). Every slot is
read, never written, from a readable range of a loaded object. Every object on the chain must be under the MATLAB root.

The verdict is `WRAPPER_TARGETS_PROVIDER` only if, **in both phases**, all four chains end in an executable mapping of the
provider that the 164b516 probe qualified in that phase. That match covers path, device, inode and size, and the verdict
reports the probe's in-process SHA-256. Wrapper identities and chains must also be equal across the two phases.
Every other outcome is `WRAPPER_TARGET_UNPROVEN: <reasons>`:
- undecoded bytes (the first 16 are recorded), an unmapped address, or more than 8 hops;
- an unloaded or absent wrapper;
- a global symbol that isn't the wrapper's own;
- a lazy PLT entry that isn't bound yet;
- a NULL or unfilled dispatch vector (see above), or a vector that is not the wrapper's own `<name>vector`.

It uses no setters, makes no BLAS/LAPACK calls, changes no environment and loads no libraries (`RTLD_NOLOAD` only).

**Known limits** (each one fails closed):
- **Lazy binding and unfilled vectors.** If the wrapper forwards through a lazily bound PLT, or its vector is filled at the
  first call of each entry point, the before-probe sees `lazy_unbound`, `null_vector` or `unfilled_vector` unless a call
  came first. The verdict is then UNPROVEN, and the after phase alone doesn't count. Gate B answers this with its warm-up
  (`effective_warmup.m`, run before the probes), which calls all four measured entry points' kernels: A*B (DGEMM),
  chol (DPOTRF), dot (DDOT) and qr (DGEQRF). Whether MATLAB's binder fills all vectors at load or each at its first call
  is **not known**; in run 46316546091 the step (b) warm-up reached DGEMM and DPOTRF but not DDOT or DGEQRF.
- **Indirect dispatch.** Dispatch through computed tables or vtables, or through any instruction pattern not listed above,
  is `undecoded`. The bytes are recorded so D3 can extend the decoder in a reviewed change.
- **Which symbol.** The chain proves which *library* is called. The provider symbol it lands on is recorded: `export` if it
  is the provider's same-name export, otherwise `internal`, with the name from `dladdr`.

**Files**
- `wrapper_target.c`: MEX `wrapper_target(matlabroot, provider, log)`.
- `wrapper_target.py`: strict reader. Unknown records are rejected; it exits 1 only if the input is unreadable.
- `test_wrapper_target.py`: gcc mock objects (needs a temp directory on a device that `stat` and `/proc/self/maps` agree on,
  such as /dev/shm, not btrfs):
  - double indirection through `<name>vector`, with and without endbr64: filled; never filled (NULL); filled with a stub
    inside the wrapper; a NULL GOT slot; a slot holding an unmapped address; a vector that is code; filled with a decoy
    library; filled with a forwarder outside the MATLAB root; and a vector variable defined by an interposing library;
  - pointer table, with and without endbr64;
  - mov+jmp via rax/r11, and endbr64 + bnd jmp;
  - PLT bound with `-z now`, and lazy;
  - a decoy library, a chain through a MATLAB object, and a chain outside the root;
  - an undecodable body, a missing wrapper and an unloaded wrapper;
  - reader tamper cases, including every `vector` row defect;
  - each run in normal and -O mode.
- `mutate.py`: mutants of the reader and the C, each of which `test_wrapper_target.py` must fail.

**Adopted in gate B:**
1. `run_v1427.m`/`run_v1428.m` call `wrapper_target(matlabroot, provider, log)` right after each `mkl_probe` call, writing
   `wrapper_before.tsv` and `wrapper_after.tsv`, after the shared warm-up.
2. The workflow runs `wrapper_target.py` before `verify_effective.py`.
3. `verify_effective.py` recomputes the reader's verdict (`wrapper_target.compute`), requires it to equal `wrapper_target.txt`
   and to start with `WRAPPER_TARGETS_PROVIDER | ` for the qualified provider, under `CPM_BACKEND_RULE: WRAPPER_TO_PROVIDER`.
   The private scorer's `effective_custody.py` must require the same (not part of this repo).
