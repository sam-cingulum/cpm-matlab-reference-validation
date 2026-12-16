#!/usr/bin/env python3
"""V1453 dim-2/dim-3 firstblind: inputs for MATLAB sum and mean along dimension 2 and 3 (synthetic, no patient data).

V1453 (design a-43fbd67252b4 section 4, lead rulings m1a27a773fd2cbb1 and m1a27a7be6347a5c) tests the engine's
recorded rule for sum(X,2), mean(X,2), sum(X,3) and mean(X,3) (cpm-core matlab_binary64::dim23: S, or 1,024-term
blocks B1024, chosen by H16,20007, inside the boxes V1447, V1450 and V1452 recorded) on a FRESH SEED, against a Rust
forecast frozen before MATLAB runs. Every master and every seed-drawn shape comes from SEED. The holdout seed is
committed nowhere until the forecast is frozen; the smoke seed (SMOKE_SEED) is disclosed and never the holdout's.

Writes, into OUT_DIR (flat), in V1447's formats:

  p_<dist>.bin  one master vector per distribution: the 8 bytes `CPMDIM01`, u64 M, then M little-endian binary64
                words. M = 4,194,305 (2^22 + 1).
  cases.json    the case list, one JSON object per line. MATLAB builds each case's array by indexing and reshape
                only (exact data movement): element k (0-based, column-major) of X is master(1 + mod(offset + k, M)).
                Outputs r (0-based; rows of sum(X,2), or positions of sum(X,3)) with mod(r, zero_mod) == zero_rem are
                then set to -0 in every term. Then one call (op). Fields:
                  id          1..N, the global case numbering
                  part        A..H, X, Z, W1, W2 (design section 4 and lead ruling m1a27a7be6347a5c; below)
                  family      the part's sub-label (region, or what the case is for)
                  op          sum2, mean2 (X is rows x cols, or rows x cols x pages) or sum3, mean3 (X is a x b x c)
                  dist        the master: fz, an, cx, az or mz
                  rows,cols,pages   dim 2 (0, 0, 0 for dim 3; pages 1 for a 2-D X)
                  a,b,c       dim 3 (0 for dim 2)
                  offset      0-based start in the master: ((id - 1) * 104,729 + seek * 7,919) mod M
                  seek        the first j >= 0 at which the case separates S from B1024 (below); 0 where it cannot
                  zero_mod,zero_rem   the -0 outputs (0, 0: none)
                  class       scored (A-H, Z), w1 (W1, its own verdict line) or extrapolation (X, W2: outside the
                              recorded boxes; a miss is a gap on record, never a FAIL)
                  separates   W2 only: which readings of the rule for a 3-D sum(X,2) the case tells apart ('-' else)
                  words       how many words the call returns (rows * pages, or a * b)

The seek (V1450 lead ruling D2, kept). Where a case has 1,026 or more terms and some output is not all zeros, j = 0,
1, 2, ... is tried until at least one output that is not all -0 has different S and B1024 words (for mean, after the
one division by L). Both sums are formed here in pure Python, strictly left to right: S adds term t to the running
sum for t = 1..L-1; B1024 does the same within each 1,024-term block and then adds the block sums in order. Below
1,026 terms the two orders are the same, so there is no seek (seek 0).

Parts (each shape is checked against the engine's boxes by test_v1453_kit.py and by the forecast program):
  A  L 2,047 / 2,048 at N 2, 7, 15                            all four ops
  B  N 15 / 16 at L 1,290, 1,500, 1,900                       all four ops
  C  the E0 bracket: N 16..19 at the last-S and first-B L      sum2/mean2; sum3/mean3 through 13 a x b shapes
  D  L 1,025 / 1,026: dim 2 N 20, 200; dim 3 a*b 20, 44       all four ops
  E  the window interior, drawn by the seed inside the boxes  R2 (N 2..15), R3 (N 16..19, N*L <= 20,000),
                                                              R4 (N >= 16, N*L >= 20,007, at most 1 M elements);
                                                              sum2 220, others 60
  F  long dim 2: 8 lengths in [2,050, 143,640] (6 drawn, one each in 88,997..88,998 and 89,002..89,003, none
     recorded) x N 2, 20, 379                                 sum2/mean2
  G  long dim 3: c 2,049, 3,000 and one drawn in [2,050, 4,095] x a*b 2, 16, 44, 1,936    sum3/mean3
  H  callers' shapes: sum2 n x n (n 268, 379, 1,026, 1,100, 1,200, 2,048); sum3/mean3 of 1 x 268, 1 x 379,
     268 x 268, 379 x 379 at c 5, 20, 100, 1,000, and 1 x 268, 1 x 379 at c 2,048, 3,000 (graph-like `an` values)
  X  scored extrapolations (the engine refuses them; forecast from recorded_rule): sum3/mean3 of 1 x 268, 1 x 379
     at c 1,100, 1,500, 2,047, of 10 x 20 at 1,026 and of 268 x 268 at 1,100; sum2 of 1,500 x 1,500, 2,047 x 2,047
  Z  -0: some outputs all -0 in R3 (unrecorded), all -0 arrays at fresh lengths in R2/R4/R5, mixed +-0 arrays, -0
     dim-3 fibres and dim-2 rows in R4/R5
  W1 3-D sum(X,2)/mean(X,2), rows x L x pages, L <= 1,025, pages 2..6, rows >= 2 (its own verdict line)
  W2 3-D sum(X,2)/mean(X,2), L 1,026..1,500, scored like X from the single frozen reading recorded_rule(rows*pages,
     L); most cases separate that reading from the others, and four 1-row cases ask the vector-path question

Distributions: fz, an and cx are byte copies of make_dim2window.py's constructions, az is all -0 and mz is mixed
+-0, under the key `CPMV1453|<seed>|<dist>|<chunk>`; the grid's draws use `CPMV1453|<seed>|grid|<chunk>`.
  fz  r = 0.98*(2u-1); z = r/sqrt(1 - r*r)                     symmetric, heavy-tailed (Fisher-z-like)
  an  t = ((u1+u2)+...)+u12 - 6, a fixed-order loop; |t| + 0.05  positive, no cancellation (graph-like weights)
  cx  pairs a = (2u-1)*2^30, -a*(1 + k*2^-40), k = floor(4u')    maximal cancellation
  az  every word 0x8000000000000000                              all -0
  mz  -0 if u < 1/2, else +0                                     mixed signed zeros

Only + - * /, math.floor, math.sqrt and abs on floats, in fixed-order loops; never sum() or math.fsum on floats.

usage: make_dim23blind.py SEED OUT_DIR      (SEED: a decimal integer below 2^63)
"""
import hashlib
import json
import math
import os
import re
import struct
import sys

MASTER = 4194305
DISTS = ("fz", "an", "cx", "az", "mz")
CHUNK = 65536
MAGIC = b"CPMDIM01"
NEG_ZERO = struct.unpack("<d", struct.pack("<Q", 0x8000000000000000))[0]
OFFSET_STEP = 104729  # case k (1-based) starts at ((k - 1) * 104,729 + seek * 7,919) mod M, prime steps
SEEK_STEP = 7919
SEEK_LIMIT = 64
BLOCK = 1024
SEED_FORM = re.compile(r"(0|[1-9][0-9]{0,18})")
ELEMENT_BUDGET = 1500000000   # D7 / lead ruling m1a27a7be6347a5c c: at most ~1.5 G elements per repetition
E_CASE_ELEMENTS = 1000000     # E: at most 1 M elements per drawn R4 case...
E_ELEMENTS = 150000000        # ...and 150 M in all
F_LENGTHS = 650000            # F: the eight lengths add to at most 650,000 (F <= 650,000 x 401 x 2 elements)
OPS = ("sum2", "mean2", "sum3", "mean3")
WINDOW_N = {"sum2": 1200, "mean2": 71631, "sum3": 44, "mean3": 44}   # the recorded window boxes (dim23.rs Boxes)
E_COUNT = {"sum2": 220, "mean2": 60, "sum3": 60, "mean3": 60}
LAST_S = {16: 1250, 17: 1176, 18: 1111, 19: 1052}   # the largest L with N*L <= 20,000 (R3's last S)
C_AB = ((1, 16), (16, 1), (4, 4), (2, 8), (8, 2), (1, 17), (17, 1), (3, 6), (9, 2), (2, 9), (6, 3), (1, 19), (19, 1))
RECORDED_DIM2_LONG = (2048, 2049, 4096, 35778, 71631, 88999, 89000, 89001, 143641)


def uniforms(seed, stream, chunk, count):
    domain = "CPMV1453|%d|%s|%d" % (seed, stream, chunk)
    words = struct.unpack(">%dQ" % count, hashlib.shake_256(domain.encode("ascii")).digest(8 * count))
    return [(w >> 11) * 2.0 ** -53 for w in words]


def fisher_z(u):
    r = 0.98 * (2.0 * u - 1.0)
    return r / math.sqrt(1.0 - r * r)


def chunk_values(dist, seed, chunk, n):
    if dist == "fz":
        return [fisher_z(u) for u in uniforms(seed, dist, chunk, n)]
    if dist == "an":
        u = uniforms(seed, dist, chunk, 12 * n)
        out = []
        for i in range(n):
            t = u[12 * i]
            for j in range(1, 12):
                t = t + u[12 * i + j]
            out.append(abs(t - 6.0) + 0.05)
        return out
    if dist == "cx":
        pairs = (n + 1) // 2
        u = uniforms(seed, dist, chunk, 2 * pairs)
        out = []
        for p in range(pairs):
            a = (2.0 * u[2 * p] - 1.0) * 2.0 ** 30
            out.append(a)
            if len(out) < n:
                k = math.floor(4.0 * u[2 * p + 1])
                out.append(-a * (1.0 + k * 2.0 ** -40))
        return out
    if dist == "mz":
        return [NEG_ZERO if u < 0.5 else 0.0 for u in uniforms(seed, dist, chunk, n)]
    raise ValueError(dist)


def master(dist, seed):
    if dist == "az":
        return [NEG_ZERO] * MASTER
    out = []
    for c in range((MASTER + CHUNK - 1) // CHUNK):
        out.extend(chunk_values(dist, seed, c, min(CHUNK, MASTER - c * CHUNK)))
    return out


def write_master(path, values):
    with open(path, "wb") as f:
        f.write(MAGIC + struct.pack("<Q", len(values)))
        for i in range(0, len(values), CHUNK):
            part = values[i:i + CHUNK]
            f.write(struct.pack("<%dd" % len(part), *part))


class Draws:
    """The grid's seeded draws, one uniform at a time from `CPMV1453|<seed>|grid|<chunk>`."""

    def __init__(self, seed):
        self.seed, self.chunk, self.buf = seed, 0, []

    def u(self):
        if not self.buf:
            self.buf = uniforms(self.seed, "grid", self.chunk, 4096)
            self.chunk += 1
        return self.buf.pop(0)

    def int(self, lo, hi):
        """A uniform integer in lo..hi (inclusive)."""
        return lo + min(hi - lo, math.floor(self.u() * (hi - lo + 1)))

    def pick(self, items):
        return items[self.int(0, len(items) - 1)]


def divisors(n):
    return [d for d in range(1, n + 1) if n % d == 0]


def outputs_and_terms(case):
    """(N outputs, L terms per output) as the call reduces them; a 3-D sum(X,2) has rows * pages outputs."""
    if case["op"] in ("sum2", "mean2"):
        return case["rows"] * case["pages"], case["cols"]
    return case["a"] * case["b"], case["c"]


def elements(case):
    n, length = outputs_and_terms(case)
    return n * length


def term_index(case, r, t):
    """0-based column-major index in X of output r's term t."""
    if case["op"] in ("sum2", "mean2"):
        rows, cols = case["rows"], case["cols"]
        return r % rows + rows * t + rows * cols * (r // rows)
    n = case["a"] * case["b"]
    return r + n * t


def is_zero_output(case, r):
    rows = case["rows"] if case["op"] in ("sum2", "mean2") else case["a"] * case["b"]
    return case["zero_mod"] > 0 and (r % rows) % case["zero_mod"] == case["zero_rem"]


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
    n, length = outputs_and_terms(case)
    m = len(values)
    for r in range(n):
        if is_zero_output(case, r):
            continue
        s, b = s_and_b1024([values[(case["offset"] + term_index(case, r, t)) % m] for t in range(length)])
        if case["op"].startswith("mean"):
            s, b = s / length, b / length
        if bits(s) != bits(b):
            return True
    return False


def seeks(case):
    """Only arrays of 1,026 or more terms with values that are not all signed zeros can separate S from B1024."""
    return outputs_and_terms(case)[1] >= 1026 and case["dist"] not in ("az", "mz")


def shapes(seed):
    """(part, family, op, dist, dims, zero, separates) in case order; dims is (rows, cols, pages) or (a, b, c)."""
    out = []
    draw = Draws(seed)

    def add(part, family, op, dist, dims, zero=(0, 0), sep="-"):
        out.append((part, family, op, dist, dims, zero, sep))

    def dim2(op):
        return op in ("sum2", "mean2")

    def factor(n):
        """a x b with a*b = n, a drawn from n's divisors."""
        a = draw.pick(divisors(n))
        return a, n // a

    def shape(op, n, length, ab=None):
        if dim2(op):
            return (n, length, 1)
        a, b = ab if ab else factor(n)
        return (a, b, length)

    for op in OPS:                                               # A: the L switch at 2,048
        for n, ab in ((2, (2, 1)), (7, (7, 1)), (15, (5, 3))):
            for length in (2047, 2048):
                add("A", "lswitch", op, "fz", shape(op, n, length, ab))
    for op in OPS:                                               # B: the N switch at 16
        for n, ab in ((15, (1, 15)), (16, (8, 2))):
            for length in (1290, 1500, 1900):
                add("B", "nswitch", op, "fz", shape(op, n, length, ab))
    for op in ("sum2", "mean2"):                                 # C: the E0 bracket
        for n in sorted(LAST_S):
            for length in (LAST_S[n], LAST_S[n] + 1):
                add("C", "bracket", op, "fz", (n, length, 1))
    for op in ("sum3", "mean3"):
        for a, b in C_AB:
            for length in (LAST_S[a * b], LAST_S[a * b] + 1):
                add("C", "bracket", op, "fz", (a, b, length))
    for op in OPS:                                               # D: L 1,025 / 1,026
        for n, ab in (((20, None), (200, None)) if dim2(op) else ((20, (4, 5)), (44, (4, 11)))):
            for length in (1025, 1026):
                add("D", "l1026", op, "fz", shape(op, n, length, ab))
    e_total = 0
    for op in OPS:                                               # E: the window interior, seed-drawn in the boxes
        for i in range(E_COUNT[op]):
            region = ("R2", "R3", "R4")[i % 3]
            if region == "R2":
                n, length = draw.int(2, 15), draw.int(1026, 2047)
            elif region == "R3":
                n = draw.int(16, 19)
                length = draw.int(1026, LAST_S[n])
            else:
                length = draw.int(1026, 2047)
                lo = max(16, -(-20007 // length))
                n = draw.int(lo, min(WINDOW_N[op], E_CASE_ELEMENTS // length))
            e_total += n * length
            add("E", region, op, "fz", shape(op, n, length))
    assert e_total <= E_ELEMENTS, e_total
    while True:                                                  # F: long dim 2
        lengths = [draw.int(2050, 143640) for _ in range(6)]
        lengths += [draw.int(88997, 88998), draw.int(89002, 89003)]
        if (len(set(lengths)) == 8 and not set(lengths) & set(RECORDED_DIM2_LONG)
                and lengths[0] + lengths[1] + lengths[2] + lengths[3] + lengths[4] + lengths[5] + lengths[6]
                + lengths[7] <= F_LENGTHS):
            break
    for op in ("sum2", "mean2"):
        for length in lengths:
            for n in (2, 20, 379):
                add("F", "long2", op, "fz", (n, length, 1))
    pages = (2049, 3000, draw.int(2050, 4095))                   # G: long dim 3
    while pages[2] == 3000:
        pages = (2049, 3000, draw.int(2050, 4095))
    for op in ("sum3", "mean3"):
        for c in pages:
            for a, b in ((1, 2), (16, 1), (4, 11), (44, 44)):
                add("G", "long3", op, "fz", (a, b, c))
    for n in (268, 379, 1026, 1100, 1200, 2048):                 # H: the callers' shapes, in the boxes
        add("H", "strength", "sum2", "an", (n, n, 1))
    for op in ("sum3", "mean3"):
        for a, b in ((1, 268), (1, 379), (268, 268), (379, 379)):
            for c in (5, 20, 100, 1000):
                add("H", "normalise", op, "an", (a, b, c))
        for a, b in ((1, 268), (1, 379)):
            for c in (2048, 3000):
                add("H", "normalise", op, "an", (a, b, c))
    for op in ("sum3", "mean3"):                                 # X: scored extrapolations (refused by the engine)
        for a, b in ((1, 268), (1, 379)):
            for c in (1100, 1500, 2047):
                add("X", "normalise", op, "an", (a, b, c))
        add("X", "l1026", op, "an", (10, 20, 1026))
        add("X", "normalise", op, "an", (268, 268, 1100))
    for n in (1500, 2047):
        add("X", "strength", "sum2", "an", (n, n, 1))
    for op in OPS:                                               # Z: -0
        for n, ab in ((16, (4, 4)), (17, (1, 17)), (19, (19, 1))):
            length = draw.int(1026, LAST_S[n])                   # R3, some outputs all -0 (unrecorded there)
            add("Z", "R3-zero-outputs", op, "fz", shape(op, n, length, ab), zero=(3, 1))
    for op in OPS:
        add("Z", "R2-all-minus-zero", op, "az", shape(op, 7, draw.int(1026, 2047), (7, 1)))
        add("Z", "R4-all-minus-zero", op, "az", shape(op, 30, draw.int(1026, 2047), (5, 6)))
        add("Z", "R5-all-minus-zero", op, "az", shape(op, 3, draw.int(2050, 4095), (3, 1)))
    for op in OPS:
        add("Z", "R2-mixed-zero", op, "mz", shape(op, 5, draw.int(1026, 2047), (5, 1)))
        add("Z", "R5-mixed-zero", op, "mz", shape(op, 6, draw.int(2050, 4095), (2, 3)))
    for op in ("sum3", "mean3"):
        add("Z", "R4-zero-fibres", op, "fz", (4, 11, draw.int(1026, 2047)), zero=(4, 2))
        add("Z", "R5-zero-fibres", op, "fz", (2, 3, draw.int(2050, 4095)), zero=(2, 0))
    for op in ("sum2", "mean2"):
        add("Z", "R4-zero-rows", op, "fz", (25, draw.int(1026, 2047), 1), zero=(5, 0))
        add("Z", "R5-zero-rows", op, "fz", (20, draw.int(2050, 4095), 1), zero=(4, 3))
    for op in ("sum2", "mean2"):                                 # W1: 3-D sum(X,2), L <= 1,025 (its own verdict)
        for dims in ((2, 100, 2), (6, 108, 3), (16, 144, 4), (20, 512, 5), (379, 1000, 6), (3, 1023, 2),
                     (16, 1024, 3), (2000, 1025, 6)):
            add("W1", "pages", op, "fz", dims)
    for op in ("sum2", "mean2"):                                 # W2: 3-D sum(X,2), L 1,026..1,500 (like X)
        for dims, sep in (((3, 1200, 6), "rows_pages|per_page,rows"), ((15, 1500, 2), "rows_pages|per_page,rows"),
                          ((16, 1100, 2), "per_page|rows,rows_pages"), ((2, 1100, 2), "none")):
            add("W2", "pages", op, "fz", dims, sep=sep)
        for dims in ((1, 1100, 6), (1, 1500, 4)):
            add("W2", "one-row", op, "fz", dims, sep="vector-path")
    return out


CLASS = {"X": "extrapolation", "W2": "extrapolation", "W1": "w1"}

_CASES = {}
_MASTERS = {}


def master_values(dist, seed):
    if (dist, seed) not in _MASTERS:
        _MASTERS[(dist, seed)] = master(dist, seed)
    return _MASTERS[(dist, seed)]


def cases(seed):
    if seed in _CASES:
        return [dict(c) for c in _CASES[seed]]
    out = []
    for part, family, op, dist, dims, zero, sep in shapes(seed):
        if op in ("sum2", "mean2"):
            rows, cols, pages = dims
            a = b = c = 0
            words = rows * pages
        else:
            a, b, c = dims
            rows = cols = pages = 0
            words = a * b
        case = {"id": len(out) + 1, "part": part, "family": family, "op": op, "dist": dist, "rows": rows,
                "cols": cols, "pages": pages, "a": a, "b": b, "c": c, "zero_mod": zero[0], "zero_rem": zero[1],
                "class": CLASS.get(part, "scored"), "separates": sep, "words": words}
        if seeks(case):
            for j in range(SEEK_LIMIT):
                case["offset"] = (len(out) * OFFSET_STEP + j * SEEK_STEP) % MASTER
                case["seek"] = j
                if separates(case, master_values(dist, seed)):
                    break
            else:
                raise ValueError("case %d separates S from B1024 at no seek below %d" % (case["id"], SEEK_LIMIT))
        else:
            case["offset"] = len(out) * OFFSET_STEP % MASTER
            case["seek"] = 0
        out.append(case)
    total = 0
    for case in out:
        total += elements(case)
    assert total <= ELEMENT_BUDGET, total
    _CASES[seed] = out
    return [dict(c) for c in out]


def parse_seed(text):
    if not SEED_FORM.fullmatch(text) or int(text) >= 1 << 63:
        sys.exit("SEED must be a decimal integer below 2^63")
    return int(text)


def main(argv):
    if len(argv) != 3:
        sys.exit("usage: make_dim23blind.py SEED OUT_DIR")
    seed, out = parse_seed(argv[1]), argv[2]
    os.makedirs(out, exist_ok=True)
    for dist in DISTS:
        write_master(os.path.join(out, "p_%s.bin" % dist), master_values(dist, seed))
    listed = cases(seed)
    rows = [json.dumps(c, sort_keys=True, separators=(",", ":")) for c in listed]
    with open(os.path.join(out, "cases.json"), "w", encoding="ascii", newline="\n") as f:
        f.write("[\n" + ",\n".join(rows) + "\n]\n")
    total = 0
    for case in listed:
        total += elements(case)
    print("%d masters of %d words, %d cases, %d elements per repetition" % (len(DISTS), MASTER, len(rows), total))


if __name__ == "__main__":
    main(sys.argv)
