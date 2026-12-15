#!/usr/bin/env python3
"""V1444 "sum89k": inputs for MATLAB sum and mean of 89,000 or more terms (synthetic, no patient data).

Writes, into OUT_DIR (flat):

  p_<dist>.bin  one master vector per distribution: the 8 bytes `CPMSUM01`, u64 M, then M little-endian
                binary64 words. M = 4,194,305 (2^22 + 1) for the holdout and 179,700 for the smoke.
  cases.json    the case list, one JSON object per line. Every case is a slice of one master, taken in MATLAB
                by indexing and `reshape` only (exact data movement), optionally with NaN planted by index
                assignment at the listed runs; then one call (op). Fields:
                  id          1..N, the global case numbering MATLAB and the forecast both use
                  family      vsum, vmean, msum1 (scored) or msum2, msum2s, osum, omean, omean1, nanmean (record only;
                              msum2/msum2s by lead ruling m1a2771710206276 after smoke 49427031572)
                  op          sum, mean, sum1, sum2, sum_omitnan, mean_omitnan, mean1_omitnan, nanmean
                  dist        the master: fz, an, hm, cx, nz, az
                  orient      col (x), row (x.'), mat (reshape(x, rows, cols)), mat_t (reshape(x, rows, cols).')
                  first,count the slice x = master(first:first+count-1), 1-based
                  rows,cols   the reshape (0 for vectors)
                  nan_starts, nan_ends   1-based runs within x set to NaN before any reshape (empty: none)
                  class       scored or record_only
                  words       how many words the call returns

Distributions (u: an exact uniform in [0, 1), the next 8 SHAKE-256 bytes as a big-endian integer >> 11, / 2^53):
  fz  r = 0.98*(2u-1); z = r/sqrt(1 - r*r)                     symmetric, heavy-tailed (Fisher-z-like)
  an  t = ((u1+u2)+...)+u12 - 6, a fixed-order loop; |t| + 0.05  positive, no cancellation
  hm  1/(1 + floor(u*2^20))                                      wide exponent range
  cx  pairs a = (2u-1)*2^30, -a*(1 + k*2^-40), k = floor(4u')    maximal cancellation
  nz  fz values (own stream) with runs of -0 at fixed offsets    -0 runs straddling and filling 4,096-blocks
  az  every word 0x8000000000000000                              all -0

Randomness: SHAKE-256 of `CPMV1444P01|<dist>|<mode>|<chunk>`, one domain per 65,536 elements (stdlib SHAKE
cannot stream, so a chunk is one digest). Only + - * /, math.floor, math.sqrt and abs on floats, in fixed-order
loops; never sum() or math.fsum on floats (a test reads this file's syntax tree). The bytes are the same on every
Python from 3.9 (checked on 3.9 and 3.14, and by the job's pins on 3.10 and 3.12).

usage: make_v1444p.py holdout|smoke OUT_DIR
"""
import hashlib
import json
import math
import os
import struct
import sys

MASTER = {"holdout": 4194305, "smoke": 179700}
DISTS = ("fz", "an", "hm", "cx", "nz", "az")
CHUNK = 65536
BLOCK = 4096
MAGIC = b"CPMSUM01"
NEG_ZERO = struct.unpack("<d", struct.pack("<Q", 0x8000000000000000))[0]

# The twelve vector lengths (lead job m1a276cc9f1cdbf5). The boundary family is taken as prefixes, so neighbouring
# lengths differ by exactly the elements added; the others as suffixes, independent of the prefixes.
LENGTHS = (88999, 89000, 89001, 93095, 93096, 89253, 100000, 143262, 143641, 179700, 1000000, 4194305)
PREFIX = (88999, 89000, 89001, 93095, 93096, 89253)
MATRICES = ((88999, 2), (89000, 2), (89000, 7), (93096, 7), (143641, 29), (179700, 23))
STRIDED = ((2, 89000), (7, 143641))


def uniforms(dist, mode, chunk, count):
    domain = "CPMV1444P01|%s|%s|%d" % (dist, mode, chunk)
    words = struct.unpack(">%dQ" % count, hashlib.shake_256(domain.encode("ascii")).digest(8 * count))
    return [(w >> 11) * 2.0 ** -53 for w in words]


def fisher_z(u):
    r = 0.98 * (2.0 * u - 1.0)
    return r / math.sqrt(1.0 - r * r)


def chunk_values(dist, key, mode, chunk, n):
    """n values of one chunk; key is the stream's name (nz draws its own fz-like stream)."""
    if dist in ("fz", "nz"):
        return [fisher_z(u) for u in uniforms(key, mode, chunk, n)]
    if dist == "an":
        u = uniforms(key, mode, chunk, 12 * n)
        out = []
        for i in range(n):
            t = u[12 * i]
            for j in range(1, 12):
                t = t + u[12 * i + j]
            out.append(abs(t - 6.0) + 0.05)
        return out
    if dist == "hm":
        return [1.0 / (1.0 + math.floor(u * 2.0 ** 20)) for u in uniforms(key, mode, chunk, n)]
    if dist == "cx":
        pairs = (n + 1) // 2
        u = uniforms(key, mode, chunk, 2 * pairs)
        out = []
        for p in range(pairs):
            a = (2.0 * u[2 * p] - 1.0) * 2.0 ** 30
            out.append(a)
            if len(out) < n:
                k = math.floor(4.0 * u[2 * p + 1])
                out.append(-a * (1.0 + k * 2.0 ** -40))
        return out
    raise ValueError(dist)


def negzero_runs(m):
    """1-based inclusive -0 runs of nz: three in the prefix region the boundary lengths read, seven in the last
    100,000 elements the suffix lengths read."""
    runs = [(2 * BLOCK + 1, 3 * BLOCK),                  # fills block 3 exactly (aligned)
            (4 * BLOCK + 2049, 5 * BLOCK + 2048),        # one block's worth from offset 2,048 of block 5
            (21 * BLOCK + 1, 89001)]                     # the whole last partial block of the 89,001 prefix
    start = m - 99000
    for i, length in enumerate((1, 43, 44, 4095, 4096, 4097, 8192)):
        a = start + 12000 * i
        runs.append((a, a + length - 1))
    ordered = sorted(runs)
    for (a0, b0), (a1, b1) in zip(ordered, ordered[1:]):
        if a1 <= b0 + 1:
            raise ValueError("nz runs overlap or touch")
    if ordered[-1][1] > m:
        raise ValueError("nz run past the end")
    return runs


def master(dist, mode):
    m = MASTER[mode]
    if dist == "az":
        return [NEG_ZERO] * m
    out = []
    for c in range((m + CHUNK - 1) // CHUNK):
        out.extend(chunk_values(dist, dist, mode, c, min(CHUNK, m - c * CHUNK)))
    if dist == "nz":
        for a, b in negzero_runs(m):
            for i in range(a - 1, b):
                out[i] = NEG_ZERO
    return out


def write_master(path, values):
    with open(path, "wb") as f:
        f.write(MAGIC + struct.pack("<Q", len(values)))
        for i in range(0, len(values), CHUNK):
            part = values[i:i + CHUNK]
            f.write(struct.pack("<%dd" % len(part), *part))


def slice_at(m, length):
    """1-based first index: a prefix for the boundary family, a suffix otherwise."""
    return 1 if length in PREFIX else m - length + 1


def nan_runs(pattern, length):
    """1-based inclusive NaN runs within a slice of this length, merged and in order."""
    if pattern == "none":
        return [], []
    if pattern == "all":
        return [1], [length]
    if pattern == "light":
        singles = [1, 4097, length]
        runs = []
    elif pattern == "heavy":
        # singles around the lane and block edges; one whole 4,096-block (block 3); a 200-element run across the
        # boundary of blocks 5 and 6; and singles at the 89k threshold and at the end.
        singles = [1, 2, 44, 4096, 4097, 88999, 89000, length]
        runs = [(2 * BLOCK + 1, 3 * BLOCK), (5 * BLOCK - 99, 5 * BLOCK + 100)]
    else:
        raise ValueError(pattern)
    runs = runs + [(s, s) for s in singles if s <= length]
    merged = []
    for a, b in sorted(runs):
        if merged and a <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return [a for a, _ in merged], [b for _, b in merged]


def cases(mode):
    m = MASTER[mode]
    out = []

    def add(family, op, dist, orient, first, count, rows, cols, pattern, cls, words):
        starts, ends = nan_runs(pattern, count)
        out.append({"id": len(out) + 1, "family": family, "op": op, "dist": dist, "orient": orient,
                    "first": first, "count": count, "rows": rows, "cols": cols, "nan_pattern": pattern,
                    "nan_starts": starts, "nan_ends": ends, "class": cls, "words": words})

    def vector(family, op, dist, orient, length, pattern="none", cls="scored"):
        add(family, op, dist, orient, slice_at(m, length), length, 0, 0, pattern, cls, 1)

    def matrix(family, op, dist, orient, rows, cols, words, pattern="none", cls="scored"):
        add(family, op, dist, orient, 1, rows * cols, rows, cols, pattern, cls, words)

    if mode == "holdout":
        for length in LENGTHS:
            for dist in DISTS:
                for orient in ("row", "col"):
                    vector("vsum", "sum", dist, orient, length)
        for length in LENGTHS:
            for dist in ("fz", "an", "cx", "az"):
                for orient in ("row", "col"):
                    vector("vmean", "mean", dist, orient, length)
        for rows, cols in MATRICES:
            for dist in DISTS:
                matrix("msum1", "sum1", dist, "mat", rows, cols, cols)
        for rows, cols in MATRICES:
            for dist in DISTS:
                matrix("msum2", "sum2", dist, "mat_t", rows, cols, cols, "none", "record_only")
        for rows, cols in STRIDED:
            for dist in ("fz", "cx", "az"):
                matrix("msum2s", "sum2", dist, "mat", rows, cols, rows, "none", "record_only")
        # Record only (lead ruling m1a276d61f94caea item 2): unscored; pair_gate still requires clean == probed.
        ro = "record_only"
        for length in LENGTHS:
            for dist in ("fz", "az"):
                vector("osum", "sum_omitnan", dist, "col", length, "none", ro)
        for length in (89000, 143641):
            vector("osum", "sum_omitnan", "fz", "row", length, "none", ro)
        for length in LENGTHS:
            vector("omean", "mean_omitnan", "fz", "col", length, "none", ro)
        for length in LENGTHS:
            for dist in ("fz", "an"):
                vector("osum", "sum_omitnan", dist, "col", length, "heavy", ro)
        for length in LENGTHS:
            vector("osum", "sum_omitnan", "fz", "col", length, "light", ro)
        for length in LENGTHS:
            vector("omean", "mean_omitnan", "fz", "col", length, "heavy", ro)
        for length in (89000, 143641, 4194305):
            vector("osum", "sum_omitnan", "az", "col", length, "heavy", ro)
        vector("osum", "sum_omitnan", "fz", "col", 89000, "all", ro)
        for rows, cols in ((89000, 2), (143641, 29)):
            for pattern in ("none", "heavy"):
                matrix("omean1", "mean1_omitnan", "fz", "mat", rows, cols, cols, pattern, ro)
        for length in (89000, 89001, 143641):
            vector("nanmean", "nanmean", "fz", "col", length, "heavy", ro)
        for rows, cols in ((89000, 2), (143641, 29)):
            matrix("nanmean", "nanmean", "fz", "mat", rows, cols, cols, "heavy", ro)
    else:
        for length in (88999, 89000, 143641):
            for dist in ("fz", "az"):
                for orient in ("row", "col"):
                    vector("vsum", "sum", dist, orient, length)
        # Smoke covers every (op, orient, nan_pattern, class) the holdout uses (lead m1a276f6ff121458 change 1;
        # the private test_make_v1444p.py refuses a gap). The holdout branch above is untouched.
        for length in (89000, 143641):
            for dist in ("fz", "az"):
                for orient in ("row", "col"):
                    vector("vmean", "mean", dist, orient, length)
        matrix("msum1", "sum1", "fz", "mat", 89000, 2, 2)
        matrix("msum2", "sum2", "fz", "mat_t", 89000, 2, 2, "none", "record_only")
        for dist in ("fz", "az"):
            matrix("msum2s", "sum2", dist, "mat", 2, 89000, 2, "none", "record_only")
        ro = "record_only"
        vector("osum", "sum_omitnan", "fz", "col", 89000, "none", ro)
        vector("osum", "sum_omitnan", "fz", "row", 89000, "none", ro)
        vector("osum", "sum_omitnan", "fz", "col", 89000, "heavy", ro)
        vector("osum", "sum_omitnan", "fz", "col", 89001, "light", ro)
        vector("osum", "sum_omitnan", "fz", "col", 89000, "all", ro)
        vector("omean", "mean_omitnan", "fz", "col", 89000, "none", ro)
        vector("omean", "mean_omitnan", "fz", "col", 143641, "heavy", ro)
        for pattern in ("none", "heavy"):
            matrix("omean1", "mean1_omitnan", "fz", "mat", 89000, 2, 2, pattern, ro)
        vector("nanmean", "nanmean", "fz", "col", 89000, "heavy", ro)
        matrix("nanmean", "nanmean", "fz", "mat", 89000, 2, 2, "heavy", ro)
    for c in out:
        if c["first"] < 1 or c["first"] + c["count"] - 1 > m:
            raise ValueError("case %d is outside its master" % c["id"])
    return out


def main(argv):
    if len(argv) != 3 or argv[1] not in MASTER:
        sys.exit("usage: make_v1444p.py holdout|smoke OUT_DIR")
    mode, out = argv[1], argv[2]
    os.makedirs(out, exist_ok=True)
    for dist in DISTS:
        write_master(os.path.join(out, "p_%s.bin" % dist), master(dist, mode))
    rows = [json.dumps(c, sort_keys=True, separators=(",", ":")) for c in cases(mode)]
    with open(os.path.join(out, "cases.json"), "w", encoding="ascii", newline="\n") as f:
        f.write("[\n" + ",\n".join(rows) + "\n]\n")
    print("%s: %d masters of %d words, %d cases" % (mode, len(DISTS), MASTER[mode], len(rows)))


if __name__ == "__main__":
    main(sys.argv)
