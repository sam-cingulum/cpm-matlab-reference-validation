"""Deterministic fresh dyadic cohorts. No historical case or forecast reads."""
import hashlib
import json
import struct
import sys

DESIGNS = [
    ("screen", 43, 37, 0.75), ("screen", 43, 38, 1.0),
    ("screen", 43, 39, 0.5), ("support", 43, 40, 0.9),
    ("support", 43, 43, 0.6), ("screen", 43, 44, 1.0),
    ("support", 53, 47, 0.8), ("support", 53, 48, 1.0),
    ("tile", 118, 9, 0.75), ("tile", 122, 10, 1.0),
    ("tile", 131, 12, 0.5), ("tile", 141, 14, 0.9),
    ("ordinary", 34, 6, 0.65), ("tied", 27, 7, 1.0),
    ("default", 49, 13, 1.0), ("default", 26, 27, 1.0),
]
SMOKE = [("screen", 22, 20, 0.8), ("default", 25, 4, 1.0)]


def word(value):
    return struct.pack(">d", value).hex()


def make(specs, domain):
    cases = []
    for case, (kind, n, m, alpha) in enumerate(specs):
        def draw(column, row):
            key = f"V1432/{domain}/{case}/{column}/{row}".encode()
            return (int.from_bytes(hashlib.sha256(key).digest()[:2], "big") - 32768) / 16384

        cols = []
        for j in range(m):
            col = [draw(j, i) for i in range(n)]
            if kind in ("screen", "support") and j % 4 == 1:
                col = [a + b / 8 for a, b in zip(cols[-1], col)]
            if kind == "tied" and j == 1:
                col = cols[0].copy()
            cols.append(col)
        y = [
            0.375 + cols[0][i] * 0.75 - cols[2][i] * 0.375
            + cols[-1][i] * 0.0625 + draw(m, i) / 16
            for i in range(n)
        ]
        cases.append(dict(id=f"{domain}-{case+1:02d}-{kind}", seed=1432000 + case + (100 if domain == "smoke" else 0),
                          n=n, x=[word(v) for c in cols for v in c], y=list(map(word, y)),
                          alpha=alpha, default_alpha=kind == "default"))
    return cases


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--smoke"]):
        raise SystemExit("usage: make_inputs.py [--smoke]")
    smoke = bool(sys.argv[1:])
    print(json.dumps(make(SMOKE if smoke else DESIGNS, "smoke" if smoke else "holdout"),
                     separators=(",", ":")))
