#!/usr/bin/env python3
"""Kit C (V1443) Hotelling inputs (Yale T2Hot2ihe) at workspace group sizes (synthetic, no patient data).

The file is V1374's JSON layout, so the unchanged V1374 forecast program
(`crates/cpm-core/examples/gamma_ooura_hotelling_rcond_v191.rs`) and V1374's MATLAB driver take it:
a list of `{"id", "width", "n1", "n2", "x"}` with `x` the big-endian hex binary64 words, feature by
feature, group 1's rows then group 2's.

Groups: 1,000 to 2,000 rows in total (the two halves of a 1,000-2,000-subject cohort, balanced and
not), widths 1 to 6 (the six PCA measures), V1374's four regimes (moderate effect, heteroscedastic
feature scales, large-offset cancellation, near null). Randomness is SHAKE-256 of
`cpm-scale/v1443/hotelling/<set>/<seed>/<case>/<stream>`, stdlib only.

usage: make_hotelling.py holdout|smoke OUT.json
"""
import hashlib
import json
import math
import struct
import sys

SEEDS = {"holdout": 1443005, "smoke": 1443105}
PAIRS = {"holdout": ((600, 600), (500, 700), (1000, 200), (540, 540), (900, 900), (1000, 1000)),
         "smoke": ((600, 600), (1000, 200))}
SQRT3 = math.sqrt(3.0)
SCALES = (4e-6, 3e3, 0.07, 9e5, 2e-3, 55.0)


def normals(domain, count):
    words = struct.unpack("<%dQ" % (4 * count), hashlib.shake_256(domain.encode("ascii")).digest(32 * count))
    u = [(w >> 11) * 2.0 ** -53 for w in words]
    return [(u[4 * i] + u[4 * i + 1] + u[4 * i + 2] + u[4 * i + 3] - 2.0) * SQRT3 for i in range(count)]


def draw(dom, width, n1, n2, regime):
    out = []
    for k in range(width):
        for group, n in enumerate((n1, n2)):
            e = normals("%s/e/%d/%d" % (dom, k, group), n)
            c = normals("%s/shared/%d" % (dom, group), n)
            for a, b in zip(e, c):
                if regime == 0:
                    v = a + 0.3 * b + group * (0.5 + 0.1 * k)
                elif regime == 1:
                    v = SCALES[k] * ((1.0 + 0.6 * group) * a + 0.2 * b + group * 0.3)
                elif regime == 2:
                    v = (-1 if k % 2 else 1) * (3e6 + k * 1e6) + (0.01 + 0.002 * k) * (a + 0.25 * b + group * 0.4)
                else:
                    v = a + 0.4 * b + group * (0.002 + 0.001 * k)
                assert math.isfinite(v)
                out.append(struct.pack(">d", v).hex())
    return out


def main(argv):
    if len(argv) != 3 or argv[1] not in SEEDS:
        raise SystemExit(__doc__)
    st = argv[1]
    cases = []
    for width in range(1, 7):
        for j, (n1, n2) in enumerate(PAIRS[st]):
            idx = len(cases)
            dom = "cpm-scale/v1443/hotelling/%s/%d/%d" % (st, SEEDS[st], idx)
            cases.append({"id": "hotelling_v1443_%s_%d" % (st, idx), "width": width, "n1": n1, "n2": n2,
                          "x": draw(dom, width, n1, n2, (j + width) % 4)})
    for c in cases:
        assert len(c["x"]) == c["width"] * (c["n1"] + c["n2"])
    with open(argv[2], "w") as f:
        f.write(json.dumps(cases, separators=(",", ":")) + "\n")
    print("hotelling %s cases %d" % (st, len(cases)))


if __name__ == "__main__":
    main(sys.argv)
