#!/usr/bin/env python3
"""Kit C (V1443) lasso CV case lists at Kit B's training sizes and selected-edge widths (synthetic).

The files are V1386's case lists, so the unchanged V1386 forecast program
(`crates/cpm-core/examples/v1386_lasso_cv_firstblind_forecast.rs`) and V1386's MATLAB `lasso_part`
take them: `lasso_cases.csv` (`case,seed,n,p,kind,alpha`) for MATLAB's own
`lasso(X, y, 'Alpha', a, 'CV', 10)` of n x p twister data drawn from `seed`, and a header-only Yale
`cases.csv` (Kit C runs no Yale case; Kit B does, through the routes).

Sizes: n is the inner training size of a 10-fold split at N = 1,000, 1,200 and 2,000 (900, 1,080 and
1,800 rows); p is the per-fold selected-edge count T0 (V1440 run 49384290066, group 5) measured at
268/379 regions (~1,500 to 5,300). Kinds are V1386's: 0 plain, 1 quarter-grid ties, 2 one zero
column, 4 scaled columns. Alpha 1e-6 is Yale's rcpm/cross default; 1e-9 is the ridge call T0 timed.

Seeds: holdout 1,443,500 + case, smoke 1,443,600 + case (disjoint from V1386's 138,650,000 + case).

usage: make_lasso.py holdout|smoke OUT_DIR
"""
import os
import sys

YALE_HEADER = "case,func,seed,nr,nc,n,nt,kind,nb,ties,thresh,alpha,penalty,folds,nargs"
BASE = {"holdout": 1443500, "smoke": 1443600}


def plan(st):
    if st == "smoke":
        return [(900, 1500, 0, "1e-6"), (1080, 1500, 1, "1e-6"), (1800, 1500, 0, "1e-9")]
    rows = [(n, p, 0, "1e-6") for n in (900, 1080, 1800) for p in (1500, 3300, 5300)]
    rows += [(1080, 3300, 1, "1e-6"), (1800, 5300, 1, "1e-6"), (1080, 3300, 2, "1e-6"),
             (1800, 3300, 4, "1e-6"), (1080, 3300, 0, "1e-9"), (1800, 5300, 0, "1e-9")]
    return rows


def main(argv):
    if len(argv) != 3 or argv[1] not in BASE:
        raise SystemExit(__doc__)
    st, out = argv[1], argv[2]
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "cases.csv"), "w", newline="\n") as f:
        f.write(YALE_HEADER + "\n")
    with open(os.path.join(out, "lasso_cases.csv"), "w", newline="\n") as f:
        f.write("case,seed,n,p,kind,alpha\n")
        for c, (n, p, kind, alpha) in enumerate(plan(st)):
            f.write("%d,%d,%d,%d,%d,%s\n" % (c, BASE[st] + c, n, p, kind, alpha))
    print("lasso %s cases %d" % (st, len(plan(st))))


if __name__ == "__main__":
    main(sys.argv)
