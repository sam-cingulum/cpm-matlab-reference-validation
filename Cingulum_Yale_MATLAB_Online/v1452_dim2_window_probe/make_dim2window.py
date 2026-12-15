#!/usr/bin/env python3
"""V1452 dim-2 window probe: inputs for MATLAB sum and mean along dimension 2 and 3 (synthetic, no patient data).

V1452 is a disclosed, record-only probe (design a-bb6528c5e0f0, lead ruling m1a2782e77c88fc6). V1447 and V1450
showed that every sum(X,2), mean(X,2), sum(X,3) and mean(X,3) word they recorded is either the serial order (S) or
1,024-term blocks (B1024), and that every recorded case fits "S iff L < 2048 and (N <= 15 or N*L < E)" with E in
(19,800, 20,520] (N outputs, L terms). That rule was found after the words were seen (V1450 is STOP), and any rule
consistent with V1447 + V1450 can still flip only where N >= 16 and 1,026 <= L <= 1,364: below 1,026 terms the two
orders agree, N <= 15 is S at seven lengths, B starts at N 16 from L 1,365, and at L 2,048 B starts at N 2. V1452
records that window at every (N, L) for sum2 (N 16..24), so the record does not depend on the clause's form, and
records every shape where E (in that interval) can matter, N 16..20 with 19,800 < N*L <= 20,520, for mean2, sum3
and mean3 too, so each op on its own pins E (lead review m1a278468d2b137d). 4,033 cases; the smoke 16.

Writes, into OUT_DIR (flat), in V1447's formats:

  p_<dist>.bin  one master vector per distribution: the 8 bytes `CPMDIM01`, u64 M, then M little-endian binary64
                words. M = 4,194,305 (2^22 + 1) in both modes. an, cx and az are written as in V1447 and V1450
                (capture_v1452.m reads every master it lists) but no V1452 case uses them.
  cases.json    the case list, one JSON object per line. MATLAB builds each case's array by indexing and reshape
                only (exact data movement): element k (0-based, column-major) of X is master(1 + mod(offset + k, M)).
                Then one call (op). Fields:
                  id          1..N, the global case numbering
                  part        W (sum2, every (N, L), N 16..24, L 1,026..1,364), M (mean2), T (dim 3 in the window;
                              M and T at every 16th L, the boundary lengths and every L with 19,800 < N*L <= 20,520),
                              R (dim 3, r0 at c 1,365 / 1,638 / 2,047), U (sum2, N 25..88 every 16th L),
                              F (controls: N 15, and N 16..19 at 2,047 and 2,048)
                  family      win, mean, d3, d3r0, upper, ctl15, ctl
                  op          sum2, mean2 (X is rows x cols) or sum3, mean3 (X is a x b x c)
                  dist        the master: fz
                  rows,cols   dim 2 (0 for dim 3);  a,b,c  dim 3 (0 for dim 2)
                  offset      0-based start in the master: ((id - 1) * 104,729 + seek * 7,919) mod M
                  seek        the first j >= 0 at which the case separates S from B1024 (below)
                  zero_mod,zero_rem   0, 0 (no -0 rows in V1452; kept so the capture is V1450's)
                  class       record_only, always
                  scope       in_scope, always (N <= 88 outputs)
                  words       how many words the call returns (rows, or a*b)

The seek (V1450 lead ruling D2, kept). For each case, j = 0, 1, 2, ... is tried until at least one output has
different S and B1024 words (for mean, after the one division by L). Both sums are formed here in pure Python,
strictly left to right: S adds term t to the running sum for t = 1..L-1; B1024 does the same within each 1,024-term
block and then adds the block sums in order.

Distributions: byte copies of make_dim2probe.py's constructions (fz, an, cx, az; a test compares the source),
under the key `CPMV1452|<dist>|<mode>|<chunk>`. The V1447, V1450, V1444 and holdout keys are never used.
  fz  r = 0.98*(2u-1); z = r/sqrt(1 - r*r)                     symmetric, heavy-tailed (Fisher-z-like)
  an  t = ((u1+u2)+...)+u12 - 6, a fixed-order loop; |t| + 0.05  positive, no cancellation
  cx  pairs a = (2u-1)*2^30, -a*(1 + k*2^-40), k = floor(4u')    maximal cancellation
  az  every word 0x8000000000000000                              all -0

Only + - * /, math.floor, math.sqrt and abs on floats, in fixed-order loops; never sum() or math.fsum on floats.
The bytes are the same on every Python from 3.9 (checked on 3.9 and 3.14, and by the job's pins).

usage: make_dim2window.py probe|smoke OUT_DIR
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
OFFSET_STEP = 104729  # case k (1-based) starts at ((k - 1) * 104,729 + seek * 7,919) mod M, prime steps
SEEK_STEP = 7919
SEEK_LIMIT = 64
BLOCK = 1024

# The grid (design a-bb6528c5e0f0 sections 3 and 2 D1/D2). E_BOUNDARY = 20,480 places M's and T's boundary lengths.
W_L = range(1026, 1365)            # every length the window leaves open
EVERY16 = range(1026, 1365, 16)    # 1026, 1042, ..., 1362 (22 lengths)
EVERY8 = range(1026, 1365, 8)      # 1026, 1034, ..., 1362 (43 lengths)
E_BOUNDARY = 20480
D3_AB = {16: (4, 4), 17: (1, 17), 18: (3, 6), 19: (19, 1), 20: (4, 5)}
D3_R0 = {16: (2, 8), 20: (5, 4), 30: (5, 6), 43: (43, 1)}
UPPER_N = (25, 32, 44, 64, 88)
E_LO = 19800                       # V1450: E in (19,800, 20,520]
E_HI = 20520


def uniforms(dist, mode, chunk, count):
    domain = "CPMV1452|%s|%s|%d" % (dist, mode, chunk)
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


def boundary_l(n):
    """The first L at which n*L >= E_BOUNDARY: the predicted first B1024 length under H16,20480."""
    return -(-E_BOUNDARY // n)


def window_lengths(n):
    """Every 16th length, plus Lb - 1, Lb and Lb + 1 when they all lie in the window (N 16..19; N 20's Lb is 1,024)."""
    out = set(EVERY16)
    lb = boundary_l(n)
    if W_L[0] <= lb - 1 and lb + 1 <= W_L[-1]:
        out |= {lb - 1, lb, lb + 1}
    return sorted(out)


def e0_lengths(n):
    """Every L in 1,026..2,047 with E_LO < n*L <= E_HI: where two E in that interval can differ for n outputs."""
    return [length for length in range(W_L[0], 2048) if E_LO < n * length <= E_HI]


def mt_lengths(n):
    """M's and T's lengths: window_lengths(n) plus every e0_lengths(n) (lead review m1a278468d2b137d)."""
    return sorted(set(window_lengths(n)) | set(e0_lengths(n)))


def shape(case):
    if case["op"] in ("sum2", "mean2"):
        return case["rows"], case["cols"]
    return case["a"] * case["b"], case["c"]


def s_and_b1024(terms):
    """The serial sum and the 1,024-block sum of one output's terms, each strictly left to right."""
    s = terms[0]
    for v in terms[1:]:
        s = s + v
    b = None
    for a in range(0, len(terms), BLOCK):
        p = terms[a]
        for v in terms[a + 1:a + BLOCK]:
            p = p + v
        b = p if b is None else b + p
    return s, b


def bits(x):
    return struct.pack("<d", x)


def separates(case, values):
    """Does some output that is not all -0 give different S and B1024 words?"""
    n, length = shape(case)
    m = len(values)
    for r in range(n):
        if case["zero_mod"] and r % case["zero_mod"] == case["zero_rem"]:
            continue
        s, b = s_and_b1024([values[(case["offset"] + r + n * t) % m] for t in range(length)])
        if case["op"].startswith("mean"):
            s, b = s / length, b / length
        if bits(s) != bits(b):
            return True
    return False


_MASTERS = {}


def master_values(dist, mode):
    if (dist, mode) not in _MASTERS:
        _MASTERS[(dist, mode)] = master(dist, mode)
    return _MASTERS[(dist, mode)]


def shapes(mode):
    """(part, family, op, dist, rows, cols, a, b, c, zero) in case order."""
    out = []

    def add(part, family, op, dist, rows=0, cols=0, a=0, b=0, c=0, zero=(0, 0)):
        out.append((part, family, op, dist, rows, cols, a, b, c, zero))

    if mode == "probe":
        for length in W_L:                                   # W: sum2 at every (N, L), N 16..24
            for r in range(16, 25):
                add("W", "win", "sum2", "fz", r, length)
        for r in range(16, 21):                              # M: mean2, N 16..20
            for length in mt_lengths(r):
                add("M", "mean", "mean2", "fz", r, length)
        for op in ("sum3", "mean3"):                         # T: dim 3, a*b 16..20, the same lengths
            for n in sorted(D3_AB):
                a, b = D3_AB[n]
                for c in mt_lengths(n):
                    add("T", "d3", op, "fz", a=a, b=b, c=c)
        for op in ("sum3", "mean3"):                         # R: dim-3 r0, a*b 16/20/30/43 at c 1,365/1,638/2,047
            for n in sorted(D3_R0):
                a, b = D3_R0[n]
                for c in (1365, 1638, 2047):
                    add("R", "d3r0", op, "fz", a=a, b=b, c=c)
        for r in UPPER_N:                                    # U (D2): N above W at every 16th length
            for length in EVERY16:
                add("U", "upper", "sum2", "fz", r, length)
        for length in EVERY8:                                # F: N 15 across the window
            add("F", "ctl15", "sum2", "fz", 15, length)
        for length in (1365, 2047):                          # F: N 15 above the window (r0 15 on the grid, D1c)
            add("F", "ctl15", "sum2", "fz", 15, length)
        for length in (2047, 2048):                          # F: N 16..19 at 2,047 and 2,048
            for r in range(16, 20):
                add("F", "ctl", "sum2", "fz", r, length)
    else:
        # Smoke: every part and op, both ends of W, the H16,20480 boundary pairs, and the probe's largest array
        # (U, 88 x 1,362), on the smoke key.
        for r, length in ((16, 1026), (24, 1364), (16, 1279), (16, 1280), (19, 1077), (19, 1078)):
            add("W", "win", "sum2", "fz", r, length)
        for length in (1137, 1138):
            add("M", "mean", "mean2", "fz", 18, length)
        add("T", "d3", "sum3", "fz", a=4, b=4, c=1026)
        add("T", "d3", "mean3", "fz", a=3, b=6, c=1137)
        add("R", "d3r0", "sum3", "fz", a=2, b=8, c=1365)
        add("U", "upper", "sum2", "fz", 88, 1362)
        for r, length in ((15, 1026), (15, 2047), (16, 2047), (19, 2048)):
            add("F", "ctl15" if r == 15 else "ctl", "sum2", "fz", r, length)
    return out


_CASES = {}


def cases(mode):
    if mode in _CASES:
        return [dict(c) for c in _CASES[mode]]
    m = MASTER[mode]
    out = []
    for part, family, op, dist, rows, cols, a, b, c, zero in shapes(mode):
        n = rows if op in ("sum2", "mean2") else a * b
        case = {"id": len(out) + 1, "part": part, "family": family, "op": op, "dist": dist, "rows": rows,
                "cols": cols, "a": a, "b": b, "c": c, "zero_mod": zero[0], "zero_rem": zero[1],
                "class": "record_only", "scope": "in_scope", "words": n}
        for j in range(SEEK_LIMIT):
            case["offset"] = (len(out) * OFFSET_STEP + j * SEEK_STEP) % m
            case["seek"] = j
            if separates(case, master_values(dist, mode)):
                break
        else:
            raise ValueError("case %d separates S from B1024 at no seek below %d" % (case["id"], SEEK_LIMIT))
        out.append(case)
    _CASES[mode] = out
    return [dict(c) for c in out]


def main(argv):
    if len(argv) != 3 or argv[1] not in MASTER:
        sys.exit("usage: make_dim2window.py probe|smoke OUT_DIR")
    mode, out = argv[1], argv[2]
    os.makedirs(out, exist_ok=True)
    for dist in DISTS:
        write_master(os.path.join(out, "p_%s.bin" % dist), master_values(dist, mode))
    rows = [json.dumps(c, sort_keys=True, separators=(",", ":")) for c in cases(mode)]
    with open(os.path.join(out, "cases.json"), "w", encoding="ascii", newline="\n") as f:
        f.write("[\n" + ",\n".join(rows) + "\n]\n")
    print("%s: %d masters of %d words, %d cases" % (mode, len(DISTS), MASTER[mode], len(rows)))


if __name__ == "__main__":
    main(sys.argv)
