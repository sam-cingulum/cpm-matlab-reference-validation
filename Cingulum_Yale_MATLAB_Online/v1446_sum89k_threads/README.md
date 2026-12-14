# V1446 sum89k thread lane (record only)

**Never scored, never in LEDGER, never sets or widens the stamp** (lead ruling m1a276d61f94caea). Certification
stays "genuine MATLAB, approved CPU, one thread" (V1444, `../v1444_sum89k/`). This lane records how far MATLAB
R2026b Update 1's multi-thread `sum` words reach. Run 45827566598 showed t4 ≠ t1 at 19 of the 20 lengths of
90,000 terms or more.

**Inputs:** V1444's holdout inputs. `make_v1444p.py` and `inputs.sha256` are byte copies of V1444's (the workflow
`cmp`s both). **Dispatch only after the V1444 freeze is pushed:** session S1 computes V1444's own cases.

**Cases:** V1444's `vsum`, `msum1`, `msum2` and `msum2s` cases, 222 of 417, each keeping its V1444 id. `vmean` is
`vsum`/L, and the omitnan cases are left out. Each case runs three times in each session (`words_1..3`).

**Sessions:** one fresh MATLAB process per setting, each its own workflow step, none started with
`-singleCompThread`:

| Session | Thread setting before any case |
|---|---|
| S0 | none: MATLAB's default, recorded |
| S1 | `maxNumCompThreads(1)`; the session refuses unless it reads back 1 |
| S2 | `maxNumCompThreads(2)`; refuses unless 2 |
| S4 | `maxNumCompThreads(4)`; refuses unless 4 |
| S4b | a second, separate S4 session |
| S0b | a second default session |

The job sets no MKL or OMP thread variable (the workflow checks they are unset) and keeps `MKL_CBWR=COMPATIBLE`
(lead ruling, item 3). Each session writes `out/<session>/threads_record.txt`. It holds:
- `feature('numcores')`;
- `maxNumCompThreads` at entry, after the set and after the last case, and any warning from the set;
- `getenv` of MKL_NUM_THREADS, OMP_NUM_THREADS and MKL_CBWR;
- the `-singleCompThread` count, which must be 0;
- nproc, uname and lscpu.

**Draws:** the CPU guard and binary pins are V1444's. 32 draws per OS (lead ruling, item 5), max-parallel 12,
attempt 1 only, never rerun. Products are Kit C's list, verbatim.

**Classification is private and done afterwards;** the record says nothing about it. It covers:
- S1 against V1444's Gate B words;
- S2, S4 and S0 against S1;
- the three repetitions within each session;
- S4 against S4b, and S0 against S0b;
- the same CPU across draws.

The write-up states the lengths, families, thread counts and CPUs where words differ, and whether the
multi-thread words repeat.
