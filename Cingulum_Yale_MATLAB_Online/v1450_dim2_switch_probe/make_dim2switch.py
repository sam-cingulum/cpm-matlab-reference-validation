#!/usr/bin/env python3
"""V1450 dim-2 switch probe: inputs for MATLAB sum and mean along dimension 2 and 3 (synthetic, no patient data).

V1450 is a disclosed, record-only probe (design a-8ce2adba075f, lead rulings m1a277f30dab64f6). V1447 showed that
every sum(X,2), mean(X,2), sum(X,3) and mean(X,3) word it recorded is either the serial order (S) or 1,024-term
blocks (B1024), chosen by shape: S at 2,047 columns for 2 to 8 rows, B1024 from 44 rows and at every length from
2,048. V1450 records the window where that choice is still open (1,026 to 2,047 terms) on a grid that separates the
candidate rules registered privately before the dispatch. Nothing it records is scored.

Writes, into OUT_DIR (flat), in V1447's formats:

  p_<dist>.bin  one master vector per distribution: the 8 bytes `CPMDIM01`, u64 M, then M little-endian binary64
                words. M = 4,194,305 (2^22 + 1) in both modes. cx and az are written as in V1447 (capture_v1450.m
                reads every master it lists) but no V1450 case uses them.
  cases.json    the case list, one JSON object per line. MATLAB builds each case's array by indexing and reshape
                only (exact data movement): element k (0-based, column-major) of X is master(1 + mod(offset + k, M)).
                Then rows (dim 2) r, 0-based, with r mod zero_mod == zero_rem are set to -0 by assignment; then one
                call (op). Fields:
                  id          1..N, the global case numbering
                  part        A (sum2 fz ladders), B (mean2 fz), C (sum2 an ladders), D (-0 rows), E (dim 3),
                              F (controls at 2,048 columns)
                  family      lad, mean, an, zero, d3, ctl
                  op          sum2, mean2 (X is rows x cols) or sum3, mean3 (X is a x b x c)
                  dist        the master: fz or an
                  rows,cols   dim 2 (0 for dim 3);  a,b,c  dim 3 (0 for dim 2)
                  offset      0-based start in the master: ((id - 1) * 104,729 + seek * 7,919) mod M
                  seek        the first j >= 0 at which the case separates S from B1024 (below)
                  zero_mod,zero_rem   all -0 rows (0, 0: none)
                  class       record_only, always
                  scope       in_scope, always (N <= 88 outputs)
                  words       how many words the call returns (rows, or a*b)

The seek (lead ruling D2). Near 1,026 terms S and B1024 differ only in how the last terms associate, so a fixed
offset can leave a case where both orders give the same words and the case tells the rules nothing. For each case,
j = 0, 1, 2, ... is tried until at least one output that is not all -0 has different S and B1024 words (for mean,
after the one division by L). Both sums are formed here in pure Python, strictly left to right: S adds term t to
the running sum for t = 1..L-1; B1024 does the same within each 1,024-term block and then adds the block sums in
order.

Distributions: byte copies of make_dim2probe.py's constructions (fz, an, cx, az; a test compares the source),
under the key `CPMV1450|<dist>|<mode>|<chunk>`. The V1447, V1444 and holdout keys are never used.
  fz  r = 0.98*(2u-1); z = r/sqrt(1 - r*r)                     symmetric, heavy-tailed (Fisher-z-like)
  an  t = ((u1+u2)+...)+u12 - 6, a fixed-order loop; |t| + 0.05  positive, no cancellation
  cx  pairs a = (2u-1)*2^30, -a*(1 + k*2^-40), k = floor(4u')    maximal cancellation
  az  every word 0x8000000000000000                              all -0

Only + - * /, math.floor, math.sqrt and abs on floats, in fixed-order loops; never sum() or math.fsum on floats.
The bytes are the same on every Python from 3.9 (checked on 3.9 and 3.14, and by the job's pins).

usage: make_dim2switch.py probe|smoke OUT_DIR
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

# The grid (design a-8ce2adba075f section 3). E_HI = 44 x 2,047: V1447 has B1024 there, so no N*L threshold passes it.
LADDER_L = (1026, 1100, 1365, 1500, 1638, 1821, 2000, 2046, 2047)
E_HI = 44 * 2047


def uniforms(dist, mode, chunk, count):
    domain = "CPMV1450|%s|%s|%d" % (dist, mode, chunk)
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


def ladder_rows(length):
    """2 rows up to the first row count whose N*L passes E_HI."""
    return range(2, E_HI // length + 2)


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

    zr = (4, 1)
    if mode == "probe":
        for length in LADDER_L:
            for r in ladder_rows(length):
                add("A", "lad", "sum2", "fz", r, length)
        for r in range(9, 44):
            add("B", "mean", "mean2", "fz", r, 2047)
        for length in LADDER_L:
            for r in (2, 3):
                add("B", "mean", "mean2", "fz", r, length)
        for length in (1100, 2047):
            for r in ladder_rows(length):
                add("C", "an", "sum2", "an", r, length)
        for op in ("sum2", "mean2"):
            for length in (1100, 1638, 2047):
                for r in (8, 9, 16, 44):
                    add("D", "zero", op, "fz", r, length, zero=zr)
        for op in ("sum3", "mean3"):
            for a, b in ((1, 2), (2, 1), (2, 2), (3, 3), (3, 5), (4, 11)):
                for c in (1026, 1500, 2047):
                    add("E", "d3", op, "fz", a=a, b=b, c=c)
        for r in (2, 8, 9, 44):
            add("F", "ctl", "sum2", "fz", r, 2048)
    else:
        # Smoke (design section 4): harness, counts and time on the smoke key, reaching every op, both used
        # masters, the dim-2 -0 assignment, dim 3, the controls, and the probe's largest array (45 x 2,047).
        for r, length in ((2, 1026), (88, 1026), (9, 1500), (45, 2047)):
            add("A", "lad", "sum2", "fz", r, length)
        for r, length in ((3, 2047), (43, 1100)):
            add("B", "mean", "mean2", "fz", r, length)
        for r, length in ((45, 2047), (5, 1100)):
            add("C", "an", "sum2", "an", r, length)
        add("D", "zero", "sum2", "fz", 9, 1638, zero=zr)
        add("D", "zero", "mean2", "fz", 44, 2047, zero=zr)
        add("E", "d3", "sum3", "fz", a=2, b=2, c=1026)
        add("E", "d3", "sum3", "fz", a=4, b=11, c=2047)
        add("E", "d3", "mean3", "fz", a=3, b=5, c=1500)
        add("E", "d3", "mean3", "fz", a=1, b=2, c=2047)
        add("F", "ctl", "sum2", "fz", 8, 2048)
        add("F", "ctl", "sum2", "fz", 44, 2048)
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
        sys.exit("usage: make_dim2switch.py probe|smoke OUT_DIR")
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
