#!/usr/bin/env python3
"""V1451 dim-1 n0-pin probe: inputs for MATLAB's dim-1 reductions of k x n matrices (synthetic, no patient data).

V1451 is a disclosed, record-only probe (design a-66f997101c42; lead tasking m1a278191c35ff19, rulings
m1a2782270621ac0 and m1a27829752eb5de). V1449 (probe 49463758724) fitted NS23@4097/first: MATLAB R2026b's
dim-1 sum of a k x n matrix is four lanes over the column when n < n0 or k < 4,097, else 4,096-term blocks from
term 0, each by four lanes, the partials added serially. It left n0 bracketed, 16 < n0 <= 23 (no n in 17..22).
V1451 records every n from 16 to 25 at k >= 4,097 for `sum(X)`, the two CPM training gathers, `mean(X,1)` and
the gather of a single matrix. Nothing V1451 records is scored.

Writes, into OUT_DIR (flat):

  p_<dist>.bin  one master vector per distribution: the 8 bytes `CPMDIM11` (V1449's, which the capture asserts),
                u64 M, then M little-endian binary64 words. M = 4,194,305 (2^22 + 1) in both modes.
  cases.json    the case list. MATLAB builds every array by indexing and reshape only (exact data movement).
                A "filled" array with `rows` rows and `cols` columns holds, at 0-based (p, r),
                master(1 + mod(offset + p + rows*r, M)). Fields:
                  id          1..N, the global case numbering
                  part        A (first blocked length), B (several blocks), C (mid lengths and the largest below
                              89,000), D (-0 columns), E (the gathers), F (mean along dim 1), G (the gather of a
                              single matrix)
                  family      what the part tests (a1, b1, c1, d1z, eg, fm, gs; s1 in the smoke)
                  op          sum1    y = sum(X)                X = filled k x n (columns -0 per zero_mod)
                              gsum    y = sum(P(idx,:))         P = filled parent_rows x n, idx = find(mask)
                                                                (kfold_cpm_withmatrix.m:70-74)
                              gsuml   y = sum(P(mask,:),1)      P and mask as gsum (cpm.m:32,36; cross.m:61)
                              mean1   y = mean(X,1)             X as sum1 (lasso's per-predictor centring;
                                                                computeLambdaMax.m:46)
                              gsums   y = double(sum(S(idx,:))) S = single(P), P and idx as gsum (OHBM accepts
                                                                a single connectome); the single result is
                                                                widened losslessly
                  dist        the master: ka (Kit A-like) or kc (centred)
                  k           the reduced length (terms per output)
                  n           the outputs (columns)
                  parent_rows 0 for sum1/mean1; else the parent's rows, k + k // 3 + 7
                  mask_true   0 for sum1/mean1; else how many rows the mask selects (k)
                  offset      0-based start in the master: ((id - 1) * 104,729 + seek * 7,919) mod M
                  seek        the first j >= 0 at which the case separates (below)
                  zero_mod,zero_rem   columns c, 0-based, with c mod zero_mod == zero_rem are all -0 (0, 0: none)
                  class       record_only, always
                  scope       in_scope, or bridge for k = 88,999
                  words       how many words the call returns

The mask. Row p (0-based) of a parent with R rows is selected when floor((p+1)*t/R) - floor(p*t/R) == 1, with
t = mask_true: exactly t rows, spread evenly. MATLAB evaluates it in doubles; every product is an integer below
2^53 and the division of two exact doubles is correctly rounded, so it equals this file's integer arithmetic (a
test checks the floor of the float division against integer division for every case).

Separation. A case is kept at the first seek where at least one output (not all -0) has different words under
four lanes and under 4,096-term blocks, in the case's own arithmetic: binary64, or binary32 for gsums (each add
rounded to single), and mean1 divided by k once. Every probe and smoke case separates at seek 0.

Distributions, under the key `CPMDIM1PIN01|<dist-stream>|<mode>|<chunk>` (no Kit A, V1444, V1447 or V1449 key
is used):
  ka  Kit A's edge value b + l*s + NOISE_K*(h0+h1+h2+h3 - NOISE_MID) (kit_a_inputs.py write_cohort), with the
      per-edge network draws made per element: b = (0.3 if same network else 0.05) + 0.1*u, l = (0.15 if a
      signal block else 0.6)*(0.5 + u'), s = Kit A's Irwin-Hall normal, h* = four 16-bit integers. As Kit A's
      edges: mean about 0.13, about 57% positive, magnitudes up to about 4.
  kc  ka - 0.125 (one IEEE subtraction per word): mixed signs, so sums cancel.

Only + - * /, math.floor and the constant math.sqrt(3) on floats, in fixed-order loops; never sum() or
math.fsum on floats. The bytes are the same on every Python from 3.9 (the job checks the pins).

usage: make_dim1pin.py probe|smoke OUT_DIR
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

# The grid (design a-66f997101c42 section 3, lead rulings m1a2782270621ac0 and m1a27829752eb5de).
# Every N from 16 to 25 (16 and 25 are controls).
N_PIN = tuple(range(16, 26))
K_A = (4097, 4100)                   # first blocked length, and one past it; ka and kc
K_B = (8193, 16385)                  # several blocks
K_C = (35778, 71631, 88999)          # mid lengths and the largest below VSUM's own 89,000 blocks
K_D = (4097, 88999)                  # -0 columns
K_E = (4097, 35778)                  # the gathers CPM training sums use
K_F = (4097, 35778)                  # mean(X,1): lasso's per-predictor centring over training subjects
K_G = (4097, 35778)                  # sum(P(find(mask),:)) of a single matrix (OHBM accepts single)
SEEK_STEP = 7919
SEEK_LIMIT = 64
WIDTH = 4096
LANES_FROM = 44


def uniforms(stream, mode, chunk, count):
    domain = "CPMDIM1PIN01|%s|%s|%d" % (stream, mode, chunk)
    words = struct.unpack("<%dQ" % count, hashlib.shake_256(domain.encode("ascii")).digest(8 * count))
    return [(w >> 11) * 2.0 ** -53 for w in words]


def noise_words(mode, chunk, count):
    domain = "CPMDIM1PIN01|noise|%s|%d" % (mode, chunk)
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


def lanes4(values):
    """Four lanes from 44 terms (below, serial from the first term), reduced ((l0 + l1) + l2) + l3."""
    if len(values) < LANES_FROM:
        acc = values[0]
        for v in values[1:]:
            acc = acc + v
        return acc
    lanes = [values[0], values[1], values[2], values[3]]
    for i in range(4, len(values)):
        lanes[i % 4] = lanes[i % 4] + values[i]
    return ((lanes[0] + lanes[1]) + lanes[2]) + lanes[3]


def blocked(values):
    """4,096-term blocks from term 0, each by lanes4, the partials serially from the first."""
    acc = None
    for a in range(0, len(values), WIDTH):
        p = lanes4(values[a:a + WIDTH])
        acc = p if acc is None else acc + p
    return acc


def f32(x):
    """IEEE single rounding (round to nearest even), as MATLAB's single(); a binary64 sum of two singles rounded
    once more to single is the correctly rounded single sum (53 >= 2*24 + 2)."""
    return struct.unpack("<f", struct.pack("<f", x))[0]


def lanes4_f32(values):
    if len(values) < LANES_FROM:
        acc = values[0]
        for v in values[1:]:
            acc = f32(acc + v)
        return acc
    lanes = [values[0], values[1], values[2], values[3]]
    for i in range(4, len(values)):
        lanes[i % 4] = f32(lanes[i % 4] + values[i])
    return f32(f32(f32(lanes[0] + lanes[1]) + lanes[2]) + lanes[3])


def blocked_f32(values):
    acc = None
    for a in range(0, len(values), WIDTH):
        p = lanes4_f32(values[a:a + WIDTH])
        acc = p if acc is None else f32(acc + p)
    return acc


def column_terms(case, values, r, rows_sel):
    m = len(values)
    if case["op"] == "gsums":
        pr = case["parent_rows"]
        return [f32(values[(case["offset"] + p + pr * r) % m]) for p in rows_sel]
    if case["op"] in ("sum1", "sum1d", "mean1"):
        return [values[(case["offset"] + t + case["k"] * r) % m] for t in range(case["k"])]
    pr = case["parent_rows"]
    return [values[(case["offset"] + p + pr * r) % m] for p in rows_sel]


def separating_columns(case, values, first_only=True):
    """Outputs (not all -0) whose lanes4 and blocked words differ: NS<n0> for n0 <= N against n0 > N."""
    rows_sel = mask(case["parent_rows"], case["mask_true"]) if case["parent_rows"] else None
    out = []
    for r in range(case["n"]):
        if case["zero_mod"] and r % case["zero_mod"] == case["zero_rem"]:
            continue
        x = column_terms(case, values, r, rows_sel)
        if case["op"] == "gsums":
            a, b = lanes4_f32(x), blocked_f32(x)
        else:
            a, b = lanes4(x), blocked(x)
        if case["op"] == "mean1":
            a, b = a / case["k"], b / case["k"]
        if struct.pack("<d", a) != struct.pack("<d", b):
            out.append(r)
            if first_only:
                break
    return out


_MASTERS = {}


def master_values(dist, mode):
    if (dist, mode) not in _MASTERS:
        _MASTERS[(dist, mode)] = master(dist, mode)
    return _MASTERS[(dist, mode)]


def shapes(mode):
    out = []

    def add(part, family, op, dist, k, n, parent=0, true=0, zero=(0, 0)):
        out.append((part, family, op, dist, k, n, parent, true, zero))

    zc = (4, 1)
    if mode == "probe":
        for dist in DISTS:
            for k in K_A:
                for n in N_PIN:
                    add("A", "a1", "sum1", dist, k, n)
        for k in K_B:
            for n in N_PIN:
                add("B", "b1", "sum1", "ka", k, n)
        for k in K_C:
            for n in N_PIN:
                add("C", "c1", "sum1", "ka", k, n)
        for n in N_PIN:
            add("C", "c1", "sum1", "kc", 88999, n)
        for k in K_D:
            for n in N_PIN:
                add("D", "d1z", "sum1", "ka", k, n, zero=zc)
        for k in K_E:
            for n in N_PIN:
                add("E", "eg", "gsum", "ka", k, n, parent_rows(k), k)
                add("E", "eg", "gsuml", "ka", k, n, parent_rows(k), k)
        for k in K_F:
            for n in N_PIN:
                add("F", "fm", "mean1", "ka", k, n)
        for k in K_G:
            for n in N_PIN:
                add("G", "gs", "gsums", "ka", k, n, parent_rows(k), k)
    else:
        for k, n in ((4097, 16), (4097, 17), (4100, 24), (16385, 20), (88999, 25)):
            add("A" if k < 8000 else ("B" if k < 30000 else "C"), "s1", "sum1", "ka", k, n)
        add("A", "s1", "sum1", "kc", 4097, 22)
        add("D", "d1z", "sum1", "ka", 88999, 23, zero=zc)
        add("E", "eg", "gsum", "ka", 35778, 21, parent_rows(35778), 35778)
        add("F", "fm", "mean1", "ka", 4097, 19)
        add("G", "gs", "gsums", "ka", 35778, 20, parent_rows(35778), 35778)
        add("E", "eg", "gsuml", "ka", 4097, 21, parent_rows(4097), 4097)   # the second gather (design section 3)
    return out


_CASES = {}


def cases(mode):
    if mode in _CASES:
        return [dict(c) for c in _CASES[mode]]
    m = MASTER[mode]
    out = []
    for part, family, op, dist, k, n, parent, true, zero in shapes(mode):
        case = {"id": len(out) + 1, "part": part, "family": family, "op": op, "dist": dist, "k": k, "n": n,
                "parent_rows": parent, "mask_true": true, "zero_mod": zero[0], "zero_rem": zero[1],
                "class": "record_only", "scope": "bridge" if k == 88999 else "in_scope", "words": n}
        for j in range(SEEK_LIMIT):
            case["offset"] = (len(out) * OFFSET_STEP + j * SEEK_STEP) % m
            case["seek"] = j
            if separating_columns(case, master_values(dist, mode)):
                break
        else:
            raise ValueError("case %d separates at no seek below %d" % (case["id"], SEEK_LIMIT))
        out.append(case)
    _CASES[mode] = out
    return [dict(c) for c in out]


def main(argv):
    if len(argv) != 3 or argv[1] not in MASTER:
        sys.exit("usage: make_dim1pin.py probe|smoke OUT_DIR")
    mode, out = argv[1], argv[2]
    os.makedirs(out, exist_ok=True)
    values = master_values("ka", mode)
    write_master(os.path.join(out, "p_ka.bin"), values)
    write_master(os.path.join(out, "p_kc.bin"), [v - CENTRE for v in values])
    rows = [json.dumps(c, sort_keys=True, separators=(",", ":")) for c in cases(mode)]
    with open(os.path.join(out, "cases.json"), "w", encoding="ascii", newline="\n") as f:
        f.write("[\n" + ",\n".join(rows) + "\n]\n")
    print("%s: %d masters of %d words, %d cases" % (mode, len(DISTS), MASTER[mode], len(rows)))


if __name__ == "__main__":
    main(sys.argv)
