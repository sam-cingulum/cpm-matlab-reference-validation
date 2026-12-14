#!/usr/bin/env python3
"""Kit C (V1443) robustfit and X\\B inputs at the shapes Kit A's modules call (synthetic, no patient data).

The containers are V1354's, byte for byte in layout, so the unchanged V1354 forecast program
(`crates/cpm-core/examples/v1354_large_rows_firstblind_forecast.rs`) and V1354's MATLAB reader take them:

  rf  `CPMRFI01`: magic, u64 case count, then per case u64 rows, u64 predictors and the
      column-major little-endian doubles of X and of y (MATLAB `[b, stats] = robustfit(X, y)`).
  xb  `CPMMLI01`: magic, u64 case count, then per case u64 rows, cols, width and the
      column-major doubles of X and B (MATLAB `X\\B`).

Rows are the training sizes Kit A reaches (k = 10 at N = 1,000/1,200/2,000, leave-one-out at
1,000, and their neighbours): 899, 900, 999, 1,079, 1,080, 1,199, 1,799, 1,800.

Designs, shaped like the modules' own inputs (T0 V1440: ~1,500-3,300 positive and 5-280 negative
edges selected per fold):
  feature    one predictor, Yale cpm_train's network-strength difference
  sums       two predictors, OHBM's positive and negative edge sums
  tied       one predictor on a coarse grid and a narrow integer score (heavy ties)
  outliers   `sums` with 3% planted gross errors (long bisquare iteration)
  two_lines  one predictor, half the rows on each of two crossing lines (iteration-limit recipe)
X\\B adds `[sums 1]`, `[feature 1]`, `[sumpos 0 1]` (empty negative set: rank deficient) and a
six-column right-hand side (the PCA measures).

Randomness is SHAKE-256 of `cpm-scale/v1443/<stratum>/<set>/<seed>/<family>/<rows>/<stream>`, stdlib
only, so the bytes do not depend on numpy or the host BLAS. Behaviour scores are integers (ties).

usage: make_rfxb.py rf|xb holdout|smoke OUT.bin
"""
import hashlib
import math
import struct
import sys

SEEDS = {("rf", "holdout"): 1443001, ("xb", "holdout"): 1443002,
         ("rf", "smoke"): 1443101, ("xb", "smoke"): 1443102}
ROWS = {"holdout": (899, 900, 999, 1079, 1080, 1199, 1799, 1800),
        "smoke": (899, 1080, 1799)}
RF_FAMILIES = ("feature", "sums", "tied", "outliers", "two_lines")
XB_DESIGNS = ("sums1", "feature1", "empty_neg", "sums_pca6")
SQRT3 = math.sqrt(3.0)


def uniforms(domain, count):
    words = struct.unpack("<%dQ" % count, hashlib.shake_256(domain.encode("ascii")).digest(8 * count))
    return [(w >> 11) * 2.0 ** -53 for w in words]


def normals(domain, count):
    u = uniforms(domain, 4 * count)
    return [(u[4 * i] + u[4 * i + 1] + u[4 * i + 2] + u[4 * i + 3] - 2.0) * SQRT3 for i in range(count)]


def quarter(v):
    return math.floor(v * 4.0 + 0.5) * 0.25


def score(signal, noise, centre=100.0, spread=15.0):
    """An integer behaviour score (IQ-like), so ties are frequent."""
    return [float(math.floor(centre + spread * (0.3 * s + 0.95 * e) + 0.5)) for s, e in zip(signal, noise)]


def sums(dom, n):
    """OHBM's per-subject sums over ~1,500 positive and ~10 negative selected edges (r-scale values)."""
    zp, zn = normals(dom + "/pos", n), normals(dom + "/neg", n)
    return [450.0 + 15.0 * z for z in zp], [-2.5 + 0.8 * z for z in zn], zp


def rf_case(st, family, n):
    dom = "cpm-scale/v1443/rf/%s/%s/%d" % (st, family, n)
    e = normals(dom + "/noise", n)
    if family == "feature":
        z = normals(dom + "/x", n)
        return [[0.02 * v for v in z]], score(z, e)
    if family == "sums":
        sp, sn, zp = sums(dom, n)
        return [sp, sn], score(zp, e)
    if family == "tied":
        z = normals(dom + "/x", n)
        x = [quarter(0.75 * v) for v in z]
        y = [float(min(20, max(0, math.floor(10.0 + 3.0 * (0.4 * a + 0.9 * b) + 0.5)))) for a, b in zip(z, e)]
        return [x], y
    if family == "outliers":
        sp, sn, zp = sums(dom, n)
        y = score(zp, e)
        u = uniforms(dom + "/flag", n)
        s = uniforms(dom + "/sign", n)
        y = [v + (60.0 if b < 0.5 else -60.0) if a < 0.03 else v for v, a, b in zip(y, u, s)]
        return [sp, sn], y
    if family == "two_lines":
        z = normals(dom + "/x", n)
        y = [float(math.floor(100.0 + (25.0 if i % 2 else -25.0) * v + 2.0 * b + 0.5)) for i, (v, b) in enumerate(zip(z, e))]
        return [z], y
    raise ValueError(family)


def xb_case(st, design, n):
    dom = "cpm-scale/v1443/xb/%s/%s/%d" % (st, design, n)
    e = normals(dom + "/noise", n)
    ones = [1.0] * n
    if design == "sums1":
        sp, sn, zp = sums(dom, n)
        return [sp, sn, ones], [score(zp, e)]
    if design == "feature1":
        z = normals(dom + "/x", n)
        return [[0.02 * v for v in z], ones], [score(z, e)]
    if design == "empty_neg":
        sp, _, zp = sums(dom, n)
        return [sp, [0.0] * n, ones], [score(zp, e)]
    if design == "sums_pca6":
        sp, sn, zp = sums(dom, n)
        return [sp, sn, ones], [score(zp, normals(dom + "/noise%d" % j, n)) for j in range(6)]
    raise ValueError(design)


def columns_bytes(cols):
    return b"".join(struct.pack("<%dd" % len(c), *c) for c in cols)


def check(cols, n):
    for c in cols:
        assert len(c) == n and all(math.isfinite(v) for v in c)
        assert not any(v == 0.0 and math.copysign(1.0, v) < 0 for v in c), "negative zero"


def main(argv):
    if len(argv) != 4 or argv[1] not in ("rf", "xb") or argv[2] not in ROWS:
        raise SystemExit(__doc__)
    stratum, st, out = argv[1], argv[2], argv[3]
    names = RF_FAMILIES if stratum == "rf" else XB_DESIGNS
    plan = [(name, n) for n in ROWS[st] for name in names]
    seed = SEEDS[(stratum, st)]
    with open(out, "wb") as f:
        f.write(b"CPMRFI01" if stratum == "rf" else b"CPMMLI01")
        f.write(struct.pack("<Q", len(plan)))
        for name, n in plan:
            if stratum == "rf":
                x, y = rf_case("%s/%d" % (st, seed), name, n)
                check(x + [y], n)
                f.write(struct.pack("<QQ", n, len(x)))
                f.write(columns_bytes(x) + columns_bytes([y]))
            else:
                x, b = xb_case("%s/%d" % (st, seed), name, n)
                check(x + b, n)
                f.write(struct.pack("<QQQ", n, len(x), len(b)))
                f.write(columns_bytes(x) + columns_bytes(b))
    print("%s %s cases %d" % (stratum, st, len(plan)))


if __name__ == "__main__":
    main(sys.argv)
