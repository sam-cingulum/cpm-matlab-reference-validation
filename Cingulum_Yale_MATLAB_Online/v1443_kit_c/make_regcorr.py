#!/usr/bin/env python3
"""Kit C (V1443) regress and corr/partialcorr inputs at Kit A's training sizes (synthetic, no patient data).

Containers read by `crates/cpm-core/examples/v1443_kit_c_forecast.rs` and by the public MATLAB driver:

  regress  `CPMRGB01`: magic, u64 case count, then per case u64 rows, u64 cols and the column-major
           little-endian doubles of X and y.  MATLAB: `b = regress(y, X)` (double).
  corr     `CPMCOR01`: magic, u64 case count, then per case u64 kind (0 Pearson, 1 Spearman, 2 Kendall,
           3 partial Pearson, 4 partial Spearman), u64 rows, cols, zcols and the column-major doubles
           of X, y and Z.  MATLAB: `[r, p] = corr(X, y, 'type', t)` or `partialcorr(X, y, Z, 'type', t)`.

regress designs are OHBM's `[sumpos', sumneg', ones]`: both sums present; the negative set empty (a zero
column: `stats:regress:RankDefDesignMat`); both sets empty; and a tied integer score.
corr columns are edge-like r-scale values (24 per case): most unrelated to y, some planted near the
p = 0.01 and 0.05 thresholds, one constant (NaN r), one on a coarse grid (ties). y is an integer score.
partialcorr covariates are age (integer), sex (0/1) and motion (continuous).

Randomness is SHAKE-256 of `cpm-scale/v1443/<family>/<set>/<seed>/<design>/<rows>/<stream>`, stdlib only.

usage: make_regcorr.py regress|corr holdout|smoke OUT.bin
"""
import hashlib
import math
import struct
import sys

SEEDS = {("regress", "holdout"): 1443003, ("corr", "holdout"): 1443004,
         ("regress", "smoke"): 1443103, ("corr", "smoke"): 1443104}
ROWS = {"holdout": (899, 900, 999, 1079, 1080, 1799, 1800), "smoke": (899, 1080, 1799)}
REG_DESIGNS = ("sums", "empty_neg", "empty_both", "tied_score")
CORR_KINDS = (0, 1, 2, 3, 4)
SQRT3 = math.sqrt(3.0)


def uniforms(domain, count):
    words = struct.unpack("<%dQ" % count, hashlib.shake_256(domain.encode("ascii")).digest(8 * count))
    return [(w >> 11) * 2.0 ** -53 for w in words]


def normals(domain, count):
    u = uniforms(domain, 4 * count)
    return [(u[4 * i] + u[4 * i + 1] + u[4 * i + 2] + u[4 * i + 3] - 2.0) * SQRT3 for i in range(count)]


def score(signal, noise):
    return [float(math.floor(100.0 + 15.0 * (0.3 * s + 0.95 * e) + 0.5)) for s, e in zip(signal, noise)]


def regress_case(dom, design, n):
    zp, zn, e = normals(dom + "/pos", n), normals(dom + "/neg", n), normals(dom + "/noise", n)
    sp = [450.0 + 15.0 * z for z in zp]
    sn = [-2.5 + 0.8 * z for z in zn]
    ones = [1.0] * n
    y = score(zp, e)
    if design == "sums":
        return [sp, sn, ones], y
    if design == "empty_neg":
        return [sp, [0.0] * n, ones], y
    if design == "empty_both":
        return [[0.0] * n, [0.0] * n, ones], y
    if design == "tied_score":
        return [sp, sn, ones], [float(min(20, max(0, math.floor(10.0 + 3.0 * (0.4 * a + 0.9 * b) + 0.5)))) for a, b in zip(zp, e)]
    raise ValueError(design)


def corr_case(dom, kind, n):
    zs, e = normals(dom + "/signal", n), normals(dom + "/noise", n)
    y = score(zs, e)
    # Plain left-to-right sums: Python 3.12+ sum() of floats is compensated (Neumaier) and 3.10's is not, so sum()
    # gave different bytes on ubuntu-22.04 and 24.04 (V1443 smoke run 49407566059). x*x, not x**2 (no libm pow).
    total = 0.0
    for v in y:
        total = total + v
    my = total / n
    total = 0.0
    for v in y:
        d = v - my
        total = total + d * d
    sy = math.sqrt(total / (n - 1))
    yz = [(v - my) / sy for v in y]
    cols = []
    # r targets near the two thresholds: |t| = r sqrt(n-2)/sqrt(1-r^2) at p = 0.01 and 0.05, both signs.
    targets = []
    for p_z in (2.5758293035489, 1.959963984540054):
        r0 = p_z / math.sqrt(n - 2 + p_z * p_z)
        targets += [r0 * 0.98, r0 * 1.02, -r0 * 0.98, -r0 * 1.02]
    for j in range(24):
        noise = normals(dom + "/col%d" % j, n)
        if j < len(targets):
            r = targets[j]
            c = [r * a + math.sqrt(1.0 - r * r) * b for a, b in zip(yz, noise)]
        else:
            c = noise
        cols.append([0.3 + 0.1 * v for v in c])
    cols[20] = [0.25] * n  # constant edge: NaN r
    cols[21] = [math.floor(v * 4.0 + 0.5) * 0.25 for v in normals(dom + "/grid", n)]  # ties
    z = []
    if kind >= 3:
        u = uniforms(dom + "/cov", 3 * n)
        z = [[float(20 + math.floor(60.0 * u[i])) for i in range(n)],
             [1.0 if u[n + i] < 0.5 else 0.0 for i in range(n)],
             [0.05 + 0.1 * u[2 * n + i] for i in range(n)]]
    return cols, y, z


def pack(cols):
    return b"".join(struct.pack("<%dd" % len(c), *c) for c in cols)


def check(cols, n):
    for c in cols:
        assert len(c) == n and all(math.isfinite(v) for v in c)
        assert not any(v == 0.0 and math.copysign(1.0, v) < 0 for v in c), "negative zero"


def main(argv):
    if len(argv) != 4 or argv[1] not in ("regress", "corr") or argv[2] not in ROWS:
        raise SystemExit(__doc__)
    fam, st, out = argv[1], argv[2], argv[3]
    seed = SEEDS[(fam, st)]
    names = REG_DESIGNS if fam == "regress" else CORR_KINDS
    plan = [(name, n) for n in ROWS[st] for name in names]
    with open(out, "wb") as f:
        f.write(b"CPMRGB01" if fam == "regress" else b"CPMCOR01")
        f.write(struct.pack("<Q", len(plan)))
        for name, n in plan:
            dom = "cpm-scale/v1443/%s/%s/%d/%s/%d" % (fam, st, seed, name, n)
            if fam == "regress":
                x, y = regress_case(dom, name, n)
                check(x + [y], n)
                f.write(struct.pack("<QQ", n, len(x)) + pack(x) + pack([y]))
            else:
                x, y, z = corr_case(dom, name, n)
                check(x + [y] + z, n)
                f.write(struct.pack("<QQQQ", name, n, len(x), len(z)) + pack(x) + pack([y]) + pack(z))
    print("%s %s cases %d" % (fam, st, len(plan)))


if __name__ == "__main__":
    main(sys.argv)
