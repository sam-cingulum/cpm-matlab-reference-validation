#!/usr/bin/env python3
"""V1449 dim-1 probe: inputs for MATLAB's dim-1 sums of k x n matrices (synthetic, no patient data).

V1449 is a disclosed, record-only probe (design a-aeac609ef078, lead rulings m1a277a1d52c970e and
m1a277aeb2dfe64a). It records the order MATLAB R2026b uses for `sum(X)` / `sum(X,1)` of a k x n matrix, the
`sum(P(idx,:))` gather, yale_main's `nanmean(x(mask,i))` and cCPM's `sum(sum(c .* m))`, for k from 4,071 to
88,999 and n from 1 to 1,800. Kit A probe 49444448882 showed train sums with k > 4,070 and n >= 100 differ from
four lanes, while V1444's msum1 (n <= 29, k up to 179,700) matched lanes. Nothing V1449 records is scored.

Writes, into OUT_DIR (flat):

  p_<dist>.bin  one master vector per distribution: the 8 bytes `CPMDIM11`, u64 M, then M little-endian binary64
                words. M = 4,194,305 (2^22 + 1) in both modes.
  cases.json    the case list. MATLAB builds every array by indexing and reshape only (exact data movement).
                A "filled" array with `rows` rows and `cols` columns holds, at 0-based (p, r),
                master(1 + mod(offset + p + rows*r, M)). Fields:
                  id          1..N, the global case numbering
                  part        A (threshold x column count), B (blocks and outer rule), C (reachable maximum and the
                              V1444 bridge), D (-0 columns), E (gather and dim-argument forms), F (yale_main
                              nanmean and cCPM sum(sum(c .* m)))
                  family      what the part tests (a1, b1, c1, d1z, eg, ed, f1, fc)
                  op          sum1    y = sum(X)                X = filled k x n (columns -0 per zero_mod)
                              sum1d   y = sum(X,1)              X as sum1
                              gsum    y = sum(P(idx,:))         P = filled parent_rows x n, idx = find(mask)
                                                                (kfold_cpm_withmatrix.m:70-74)
                              gsuml   y = sum(P(mask,:),1)      P and mask as gsum (cpm.m:32,36; cross.m:61)
                              xsum    y = sum(X)                X = P(idx,:) built DIRECTLY from the master by
                                                                index arithmetic (no gather), for comparison
                              nanmeanf  y(i) = nanmean(P(mask,i)), i = 1..n   P = filled parent_rows x n
                                                                (cpm_train.m:18, cpm_test.m:10; a k x 1 column)
                              ccpm    y = sum(sum(c .* m))      c = filled parent_rows x 1, m = mask (logical),
                                                                k = parent_rows (cCPM.m:129-131, 143-145)
                  dist        the master: ka (Kit A-like) or kc (centred)
                  k           the reduced length (terms per output)
                  n           the outputs (columns)
                  parent_rows 0 for sum1/sum1d; else the parent's rows
                  mask_true   0 for sum1/sum1d; else how many rows the mask selects (k, or cCPM's selected edges)
                  offset      0-based start in the master
                  zero_mod,zero_rem   columns c, 0-based, with c mod zero_mod == zero_rem are all -0 (0, 0: none)
                  class       record_only, always
                  scope       in_scope, or bridge for k = 88,999 (above 71,631, the largest selectable edge set;
                              it joins V1444's msum1 lengths)
                  words       how many words the call returns

The mask. Row p (0-based) of a parent with R rows is selected when floor((p+1)*t/R) - floor(p*t/R) == 1, with
t = mask_true: exactly t rows, spread evenly. MATLAB evaluates it in doubles; every product is an integer below
2^53 and the division of two exact doubles is correctly rounded, so it equals this file's integer arithmetic (a
test checks the floor of the float division against integer division for every case).

Distributions, under the key `CPMDIM1PROBE01|<dist-stream>|<mode>|<chunk>` (no Kit A, V1444 or V1447 key is used):
  ka  Kit A's edge value b + l*s + NOISE_K*(h0+h1+h2+h3 - NOISE_MID) (kit_a_inputs.py write_cohort), with the
      per-edge network draws made per element: b = (0.3 if same network else 0.05) + 0.1*u, l = (0.15 if a
      signal block else 0.6)*(0.5 + u'), s = Kit A's Irwin-Hall normal, h* = four 16-bit integers. As Kit A's
      edges: mean about 0.13, about 57% positive, magnitudes up to about 4.
  kc  ka - 0.125 (one IEEE subtraction per word): mixed signs, so sums cancel.

Only + - * /, math.floor and the constant math.sqrt(3) on floats, in fixed-order loops; never sum() or
math.fsum on floats. The bytes are the same on every Python from 3.9 (the job checks the pins).

usage: make_dim1probe.py probe|smoke OUT_DIR
"""
import array
import hashlib
import json
import math
import os
import struct
import sys

MASTER = {"probe": 4194305, "smoke": 4194305}
DISTS = ("ka", "kc")
CHUNK = 65536
MAGIC = b"CPMDIM11"
OFFSET_STEP = 104729  # case j starts at ((j - 1) * 104,729) mod M, a prime step
CENTRE = 0.125

# Kit A's constants (kit_a_inputs.py; a test compares them).
NETWORKS = 8
SQRT3 = math.sqrt(3.0)
NOISE_K = 0.5 * SQRT3 / 65536.0
NOISE_MID = 131070

# The grid (design a-aeac609ef078 §3, lead ruling m1a277aeb2dfe64a changes 3-5 and 7).
K_A = (4071, 4095, 4096, 4097, 4098, 4100, 4138, 4139)
N_A = (1, 2, 3, 4, 8, 16, 29, 30, 31, 32, 33, 34, 40, 48, 63, 64, 65, 80, 96, 99, 100, 101, 128, 333, 667, 1080,
       1800)
K_B = (8191, 8192, 8193, 12287, 12288, 12289, 16383, 16384, 16385)
N_B = (1, 2, 3, 4, 8, 16, 29, 30, 31, 32, 33, 64, 99, 100, 101, 128, 333, 667, 1080, 1800)
K_C = (35778, 71631, 88999)
N_C = (1, 2, 3, 4, 8, 16, 23, 29, 30, 32, 33, 64, 100, 101, 333, 1800)
K_D, N_D = (4097, 8193, 12289), (3, 100, 1800)
K_E, N_E = (4097, 9733), (100, 900)
NANMEAN_COLS = 4
CCPM_E = (35778, 71631)
BRIDGE_K = 88999


def uniforms(stream, mode, chunk, count):
    domain = "CPMDIM1PROBE01|%s|%s|%d" % (stream, mode, chunk)
    words = struct.unpack("<%dQ" % count, hashlib.shake_256(domain.encode("ascii")).digest(8 * count))
    return [(w >> 11) * 2.0 ** -53 for w in words]


def noise_words(mode, chunk, count):
    domain = "CPMDIM1PROBE01|noise|%s|%d" % (mode, chunk)
    h = array.array("H")
    h.frombytes(hashlib.shake_256(domain.encode("ascii")).digest(8 * count))
    if sys.byteorder != "little":
        h.byteswap()
    return h


def ka_chunk(mode, chunk, count):
    """count Kit A-like values: Kit A's edge formula with its per-edge draws made per element."""
    u = uniforms("ka", mode, chunk, 8 * count)
    h = noise_words(mode, chunk, count)
    out = []
    for i in range(count):
        g = u[8 * i:8 * i + 8]
        same = int(g[0] * NETWORKS) == 0          # a pair in one network: 1 in 8, as Kit A's 8 networks
        signal = int(g[2] * 18.0) == 0            # a signal block (factor 0 or 1): 2 of Kit A's 36 blocks
        b = (0.3 if same else 0.05) + 0.1 * g[1]
        l = (0.15 if signal else 0.6) * (0.5 + g[3])
        s = (g[4] + g[5] + g[6] + g[7] - 2.0) * SQRT3
        h0, h1, h2, h3 = h[4 * i], h[4 * i + 1], h[4 * i + 2], h[4 * i + 3]
        out.append(b + l * s + NOISE_K * (h0 + h1 + h2 + h3 - NOISE_MID))
    return out


def master(dist, mode):
    m = MASTER[mode]
    out = []
    for c in range((m + CHUNK - 1) // CHUNK):
        out.extend(ka_chunk(mode, c, min(CHUNK, m - c * CHUNK)))
    if dist == "kc":
        out = [v - CENTRE for v in out]
    elif dist != "ka":
        raise ValueError(dist)
    return out


def write_master(path, values):
    with open(path, "wb") as f:
        f.write(MAGIC + struct.pack("<Q", len(values)))
        for i in range(0, len(values), CHUNK):
            part = values[i:i + CHUNK]
            f.write(struct.pack("<%dd" % len(part), *part))


def parent_rows(k):
    """The gather parent's rows for k selected rows: k + k // 3 + 7 (an uneven selection pattern)."""
    return k + k // 3 + 7


def mask(rows, true):
    """The selected rows, 0-based, as MATLAB's floor((p+1)*t/R) - floor(p*t/R) == 1."""
    return [p for p in range(rows) if ((p + 1) * true) // rows - (p * true) // rows == 1]


def cases(mode):
    m = MASTER[mode]
    out = []

    def add(part, family, op, dist, k, n, parent=0, true=0, zero=(0, 0)):
        words = {"nanmeanf": n, "ccpm": 1}.get(op, n)
        out.append({"id": len(out) + 1, "part": part, "family": family, "op": op, "dist": dist, "k": k, "n": n,
                    "parent_rows": parent, "mask_true": true, "offset": (len(out) * OFFSET_STEP) % m,
                    "zero_mod": zero[0], "zero_rem": zero[1], "class": "record_only",
                    "scope": "bridge" if k == BRIDGE_K else "in_scope", "words": words})

    zc = (4, 1)
    if mode == "probe":
        for dist in DISTS:
            for k in K_A:
                for n in N_A:
                    add("A", "a1", "sum1", dist, k, n)
        for k in K_B:
            for n in N_B:
                add("B", "b1", "sum1", "ka", k, n)
        for k in K_C:
            for n in N_C:
                add("C", "c1", "sum1", "ka", k, n)
        for k in K_D:
            for n in N_D:
                add("D", "d1z", "sum1", "ka", k, n, zero=zc)
        for k in K_E:
            for n in N_E:
                add("E", "eg", "gsum", "ka", k, n, parent_rows(k), k)
                add("E", "eg", "xsum", "ka", k, n, parent_rows(k), k)
        for k, n in ((4097, 100), (9733, 900)):
            add("E", "ed", "sum1d", "ka", k, n)
            add("E", "eg", "gsuml", "ka", k, n, parent_rows(k), k)
        for dist in DISTS:
            for k in K_A + K_B + K_C:
                add("F", "f1", "nanmeanf", dist, k, NANMEAN_COLS, parent_rows(k), k)
        for dist in DISTS:
            for e in CCPM_E:
                add("F", "fc", "ccpm", dist, e, 1, e, e // 3)
    else:
        # Smoke (design §3, lead ruling change 7): harness, counts, time and peak memory. It reaches every op and
        # the -0 branch, and carries the probe's largest array (88,999 x 1,800).
        for k in (4096, 4097, 12289, 88999):
            for n in (2, 100, 1800):
                add("C" if k == 88999 else ("B" if k == 12289 else "A"), "s1", "sum1", "ka", k, n)
        for n in (2, 100, 1800):
            add("A", "s1", "sum1", "kc", 4097, n)
        add("D", "d1z", "sum1", "ka", 4097, 100, zero=zc)
        add("E", "eg", "gsum", "ka", 4097, 100, parent_rows(4097), 4097)
        add("E", "eg", "xsum", "ka", 4097, 100, parent_rows(4097), 4097)
        add("F", "f1", "nanmeanf", "ka", 71631, NANMEAN_COLS, parent_rows(71631), 71631)
        add("A", "s1", "sum1", "ka", 4097, 48)
        add("E", "ed", "sum1d", "ka", 4097, 100)
        add("F", "fc", "ccpm", "kc", 35778, 1, 35778, 35778 // 3)
        add("E", "eg", "gsuml", "ka", 4097, 100, parent_rows(4097), 4097)
    return out


def main(argv):
    if len(argv) != 3 or argv[1] not in MASTER:
        sys.exit("usage: make_dim1probe.py probe|smoke OUT_DIR")
    mode, out = argv[1], argv[2]
    os.makedirs(out, exist_ok=True)
    values = master("ka", mode)
    write_master(os.path.join(out, "p_ka.bin"), values)
    write_master(os.path.join(out, "p_kc.bin"), [v - CENTRE for v in values])
    rows = [json.dumps(c, sort_keys=True, separators=(",", ":")) for c in cases(mode)]
    with open(os.path.join(out, "cases.json"), "w", encoding="ascii", newline="\n") as f:
        f.write("[\n" + ",\n".join(rows) + "\n]\n")
    print("%s: %d masters of %d words, %d cases" % (mode, len(DISTS), MASTER[mode], len(rows)))


if __name__ == "__main__":
    main(sys.argv)
