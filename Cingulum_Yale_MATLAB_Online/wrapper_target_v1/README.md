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
slot holds the address of a data symbol `<name>vector` (`dgemm_vector`, ...), and the
jump goes to the function pointer stored in that variable, which is filled at run time (by what, and when, has not been
observed). The decoder reads the
slot, then the variable (read only, never written), and follows the pointer. A `vector` record names the variable's
object and offset and says `own` only if it is the `<name>vector` that `dlsym` finds from the wrapper handle **and** it lies
in the wrapper library itself, because `dlsym` also searches the wrapper's dependencies. The reader requires `own` and,
separately, that the record's library is that entry point's wrapper. A variable defined
elsewhere (an interposing library or a dependency) ends the chain `WRAPPER_TARGET_UNPROVEN`. The variable must lie in a
readable, non-executable mapping of a loaded object.

**What that record shows, and doesn't.** `wrapper_static.sh` caps each tool's output: 1500 lines of `objdump -T` symbols and
3000 lines of `readelf -r` relocations for each library, headers included.
- **libmwblas.so is complete.** It has both vector symbols (global, size 0, in `.data`) and both `R_X86_64_GLOB_DAT` rows:
  slot `20160` → `dgemm_vector` `21648`, and slot `20150` → `ddot_vector` `21638`.
- **libmwlapack.so is cut off.** Its relocation section has 4062 entries. The part shown includes `dgeqrf_vector`'s
  `GLOB_DAT` row (slot `1b70a0` → `1bfa08`) but **not `dpotrf_vector`'s**. Its symbol list is cut off too, and includes **neither
  the `dgeqrf_vector` nor the `dpotrf_vector` row**. For `dpotrf_`, the link from slot to vector rests only on
  objdump's comment in the disassembly (slot `1b7820`, `<dpotrf_vector@@Base-0x8968>`, so the vector is at `1c0188`).
- The record is static. It doesn't show what the vectors hold at run time, or what fills them.

The proof doesn't use this record: the decoder reads the live slots and vectors itself.

The ends that are not the provider, with their reasons:
`null_slot` (the GOT slot is NULL), `unmapped_vector` (the variable is not in readable data), `null_vector` (not
filled), `unfilled_vector` (the pointer still lies inside the wrapper itself, an unfilled resolver stub).

Every code hop must sit in an r-x file mapping of the object `dladdr` names (exact path, device and inode). Every slot is
read, never written, from a readable range of a loaded object. Every object on the chain must be under the MATLAB root.

The verdict is `WRAPPER_TARGETS_PROVIDER` only if, **in both phases**, all four chains end in an executable mapping of the
provider that the 164b516 probe qualified in that phase. That match covers path, device, inode and size, and the verdict
reports the probe's in-process SHA-256. In each phase, hop 0 must be the entry point itself (same library and offset).
Wrapper identities and whole chains must also be equal across the two phases: the entry, every hop (kind, library, offset
and bytes), every slot and vector, the target (offset, permissions and symbol) and the provider's same-named export. The
reason names each entry point and the fields that changed.
Every other outcome is `WRAPPER_TARGET_UNPROVEN: <reasons>`:
- undecoded bytes (the first 16 are recorded), an unmapped address, or more than 8 hops;
- an unloaded or absent wrapper;
- a global symbol that isn't the wrapper's own;
- a lazy PLT entry that isn't bound yet;
- a NULL or unfilled dispatch vector (see above), or a vector that is not the wrapper's own `<name>vector` or is not in
  the wrapper library;
- a chain that differs in any way between the phases, or a hop 0 that isn't the entry point.

It uses no setters, makes no BLAS/LAPACK calls, changes no environment and loads no libraries (`RTLD_NOLOAD` only).

**What it doesn't prove.** The verdict shows that each wrapper reaches the **provider library**, as Sam's ruling requires.
It doesn't show that a wrapper reaches the provider's **same-named function**, and there is no such rule: a wrapper whose
vector holds another function of the provider still gets `WRAPPER_TARGETS_PROVIDER`. `wrapper_target.txt` records each
target for a reader to check, as `<entry>=<symbol> (export|internal, offset <offset>, <n> hops)`. `<symbol>` comes from `dladdr`
(`-` if the address has no name), `<offset>` is from the provider's load base, and `export` means the target is the
provider's same-named export.

**Known limits** (the first two fail closed):
- **Lazy binding and unfilled vectors.** If the wrapper forwards through a lazily bound PLT, or its vector is filled at the
  first call of each entry point, the before-probe sees `lazy_unbound`, `null_vector` or `unfilled_vector` unless a call
  came first. The verdict is then UNPROVEN, and the after phase alone doesn't count. Gate B answers this with its warm-up
  (`effective_warmup.m`, run before the probes), which calls all four measured entry points' kernels: A*B (DGEMM),
  chol (DPOTRF), dot (DDOT) and qr (DGEQRF). Whether MATLAB's binder fills all vectors at load or each at its first call
  is **not known**; in run 46316546091 the step (b) warm-up reached DGEMM and DPOTRF but not DDOT or DGEQRF.
- **Indirect dispatch.** Dispatch through computed tables or vtables, or through any instruction pattern not listed above,
  is `undecoded`. The bytes are recorded so D3 can extend the decoder in a reviewed change.
- **Which function.** See "What it doesn't prove": the target function is recorded, not required.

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
  - MATLAB's recorded shape exactly (untyped, size-0 vectors in `.data`): filled; a different unnamed provider function
    in the after phase; vectors or entries defined only in a dependency; a wrapper bound to its own vectors beside an
    interposer; another provider function (proven and recorded); pointers to provider data, writable or unreadable
    code, anonymous memory or a wild address; a file on disk with another inode, device or path; slots and vectors
    that aren't fully readable; and an entry whose decoded bytes run past the executable mapping;
  - reader tamper cases, including every `vector` row defect, and written records that change each recorded chain
    column between the phases;
  - each run in normal and -O mode.
- `mutate.py`: mutants of the reader and the C, each of which `test_wrapper_target.py` must fail. It runs the unmutated
  code first, names the test that killed each mutant, and flags any kill that is only a compile error.

**Adopted in gate B:**
1. `run_v1427.m`/`run_v1428.m` call `wrapper_target(matlabroot, provider, log)` right after each `mkl_probe` call, writing
   `wrapper_before.tsv` and `wrapper_after.tsv`, after the shared warm-up.
2. The workflow runs `wrapper_target.py` before `verify_effective.py`.
3. `verify_effective.py` recomputes the reader's verdict (`wrapper_target.compute`), requires it to equal `wrapper_target.txt`
   and to start with `WRAPPER_TARGETS_PROVIDER | ` for the qualified provider, under `CPM_BACKEND_RULE: WRAPPER_TO_PROVIDER`.
   The private scorer's `effective_custody.py` must require the same (not part of this repo).
