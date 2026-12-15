#!/usr/bin/env python3
"""V1447 dim2 probe: inputs for MATLAB sum and mean along dimension 2 and 3 (synthetic, no patient data).

V1447 is a disclosed, record-only probe (design a-49a0fd4003e7, lead rulings m1a2775ce476c4f0): it records which
order MATLAB R2026b uses for sum(X,2), mean(X,2), sum(X,3) and mean(X,3) at widths above PR8c's measured 379
columns and PR8f's 1,000 pages. Nothing it records is scored.

Writes, into OUT_DIR (flat):

  p_<dist>.bin  one master vector per distribution: the 8 bytes `CPMDIM01`, u64 M, then M little-endian binary64
                words. M = 4,194,305 (2^22 + 1 = 5 x 397 x 2,113) in both modes.
  cases.json    the case list, one JSON object per line. MATLAB builds each case's array by indexing and reshape
                only (exact data movement): element k (0-based, column-major) of X is master(1 + mod(offset + k, M)).
                Then rows (dim 2) or positions (dim 3) r, 0-based, with r mod zero_mod == zero_rem are set to -0 by
                assignment; then one call (op). Fields:
                  id          1..N, the global case numbering
                  part        A (dim-2 grid), B (cCPM-shaped mean), C (dim 3), D (graph shapes above 379)
                  family      d2s, d2m, d2z, ccpm, d3, nbr, gD
                  op          sum2, mean2 (X is rows x cols) or sum3, mean3 (X is a x b x c)
                  dist        the master: fz, an, cx, az
                  rows,cols   dim 2 (0 for dim 3);  a,b,c  dim 3 (0 for dim 2)
                  offset      0-based start in the master
                  zero_mod,zero_rem   all -0 rows or positions (0, 0: none)
                  class       record_only, always
                  scope       in_scope, or out_of_scope for part D (graph n > 379: outside graph scope 268/379,
                              lead condition (c); no claim widens from it)
                  words       how many words the call returns (rows, or a*b)

Distributions: byte copies of make_v1444p.py's constructions (fz, an, cx, az; a test compares the source), under
the key `CPMDIM2PROBE01|<dist>|<mode>|<chunk>`. The V1444 holdout key is never used.
  fz  r = 0.98*(2u-1); z = r/sqrt(1 - r*r)                     symmetric, heavy-tailed (Fisher-z-like)
  an  t = ((u1+u2)+...)+u12 - 6, a fixed-order loop; |t| + 0.05  positive, no cancellation
  cx  pairs a = (2u-1)*2^30, -a*(1 + k*2^-40), k = floor(4u')    maximal cancellation
  az  every word 0x8000000000000000                              all -0

Only + - * /, math.floor, math.sqrt and abs on floats, in fixed-order loops; never sum() or math.fsum on floats.
The bytes are the same on every Python from 3.9 (checked on 3.9 and 3.14, and by the job's pins).

usage: make_dim2probe.py probe|smoke OUT_DIR
"""
import hashlib
import json
import math
import os
import struct
import sys

MASTER = {"probe": 4194305, "smoke": 4194305}
DISTS = ("fz", "an", "cx", "az")
CHUNK = 65536
MAGIC = b"CPMDIM01"
NEG_ZERO = struct.unpack("<d", struct.pack("<Q", 0x8000000000000000))[0]
OFFSET_STEP = 104729  # case k starts at ((k - 1) * 104,729) mod M, a prime step

# Part A (design §3.2): the dim-2 grid.
COLS = (380, 1023, 1024, 1025, 2047, 2048, 2049, 4096, 35778, 71631, 88999, 89000, 89001, 143641)
ROWS = (2, 3, 4, 8, 44, 379, 1200)
ROWS_AN_CX = (2, 44, 379)
ROWS_MEAN = (2, 379)
ROWS_ZERO = (2, 8, 379)
# Part B (§3.3): cCPM-shaped mean(X,2), edges x subjects, every 97th edge all -0.
CCPM_ROWS = (35778, 71631)
CCPM_COLS = (380, 1000, 1024, 1025, 1200, 2000)
# Part C (§3.4): dim 3.
D3_AB = ((1, 2), (2, 1), (2, 2), (3, 5), (44, 44))
D3_C = (1023, 1024, 1025, 2048, 4096)
# Part D (§3.5): n x n graph shapes above 379, out of graph scope.
GRAPH_N = (380, 1023, 1024, 1025, 2048, 4096)


def uniforms(dist, mode, chunk, count):
    domain = "CPMDIM2PROBE01|%s|%s|%d" % (dist, mode, chunk)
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


def master(dist, mode):
    m = MASTER[mode]
    if dist == "az":
        return [NEG_ZERO] * m
    out = []
    for c in range((m + CHUNK - 1) // CHUNK):
        out.extend(chunk_values(dist, dist, mode, c, min(CHUNK, m - c * CHUNK)))
    return out


def write_master(path, values):
    with open(path, "wb") as f:
        f.write(MAGIC + struct.pack("<Q", len(values)))
        for i in range(0, len(values), CHUNK):
            part = values[i:i + CHUNK]
            f.write(struct.pack("<%dd" % len(part), *part))


def cases(mode):
    m = MASTER[mode]
    out = []

    def add(part, family, op, dist, rows=0, cols=0, a=0, b=0, c=0, zero=(0, 0), scope="in_scope"):
        n = rows if op in ("sum2", "mean2") else a * b
        out.append({"id": len(out) + 1, "part": part, "family": family, "op": op, "dist": dist, "rows": rows,
                    "cols": cols, "a": a, "b": b, "c": c, "offset": (len(out) * OFFSET_STEP) % m,
                    "zero_mod": zero[0], "zero_rem": zero[1], "class": "record_only", "scope": scope, "words": n})

    zr, ccpm_zero = (4, 1), (97, 0)
    if mode == "probe":
        for r in ROWS:
            for col in COLS:
                add("A", "d2s", "sum2", "fz", r, col)
        for dist in ("an", "cx"):
            for r in ROWS_AN_CX:
                for col in COLS:
                    add("A", "d2s", "sum2", dist, r, col)
        for r in ROWS_MEAN:
            for col in COLS:
                add("A", "d2m", "mean2", "fz", r, col)
        for op in ("sum2", "mean2"):
            for r in ROWS_ZERO:
                for col in COLS:
                    add("A", "d2z", op, "fz", r, col, zero=zr)
        for r in CCPM_ROWS:
            for col in CCPM_COLS:
                add("B", "ccpm", "mean2", "fz", r, col, zero=ccpm_zero)
        for op in ("sum3", "mean3"):
            for zero in ((0, 0), zr):
                for a, b in D3_AB:
                    for c in D3_C:
                        add("C", "d3", op, "fz", a=a, b=b, c=c, zero=zero)
        for c in (1023, 1024, 1025):
            add("C", "nbr", "sum3", "fz", a=268, b=268, c=c)
        add("C", "nbr", "mean3", "fz", a=268, b=268, c=1025)
        add("C", "nbr", "sum3", "fz", a=379, b=379, c=1025)
        for n in GRAPH_N:
            add("D", "gD", "sum2", "fz", n, n, scope="out_of_scope")
    else:
        # Smoke (design §3.6): harness, counts and time, reaching every op and every -0 branch the probe uses. The
        # last two cases are the probe's two largest arrays (1,200 x 143,641 and 379 x 379 x 1,025), so the smoke
        # measures the peak memory and the slowest builds.
        for zero in ((0, 0), zr):
            for op in ("sum2", "mean2"):
                for r in (2, 379):
                    for col in (1023, 1025, 89000):
                        add("A", "d2z" if zero[0] else ("d2s" if op == "sum2" else "d2m"), op, "fz", r, col, zero=zero)
        add("B", "ccpm", "mean2", "fz", 35778, 1025, zero=ccpm_zero)
        add("C", "d3", "sum3", "fz", a=44, b=44, c=1025)
        add("C", "d3", "mean3", "fz", a=44, b=44, c=1025, zero=zr)  # reaches the dim-3 -0 assignment and mean3
        add("A", "d2s", "sum2", "fz", 1200, 143641)
        add("C", "nbr", "sum3", "fz", a=379, b=379, c=1025)
    return out


def main(argv):
    if len(argv) != 3 or argv[1] not in MASTER:
        sys.exit("usage: make_dim2probe.py probe|smoke OUT_DIR")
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
