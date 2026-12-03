"""Deterministic fresh dyadic cohorts. No historical case or forecast reads."""
import hashlib
import json
import struct
import sys

DESIGNS = [
    ("screen", 31, 29, 1.0), ("screen", 40, 39, 0.75),
    ("screen", 41, 42, 1.0), ("screen", 48, 49, 0.5),
    ("support", 37, 32, 0.9), ("support", 36, 40, 1.0),
    ("support", 51, 47, 0.6), ("support", 52, 53, 1.0),
    ("tile", 119, 7, 1.0), ("tile", 120, 8, 0.8),
    ("tile", 121, 9, 1.0), ("tile", 130, 13, 0.5),
    ("ordinary", 33, 5, 0.65), ("tied", 24, 6, 1.0),
    ("default", 47, 11, 1.0), ("default", 23, 24, 1.0),
]
SMOKE = [("ordinary", 20, 3, 0.75), ("default", 21, 4, 1.0)]


def word(value):
    return struct.pack(">d", value).hex()


def make(specs, domain):
    cases = []
    for case, (kind, n, m, alpha) in enumerate(specs):
        def draw(column, row):
            key = f"V1431/{domain}/{case}/{column}/{row}".encode()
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
        cases.append(dict(id=f"{domain}-{case+1:02d}-{kind}", seed=1431000 + case + (100 if domain == "smoke" else 0),
                          n=n, x=[word(v) for c in cols for v in c], y=list(map(word, y)),
                          alpha=alpha, default_alpha=kind == "default"))
    return cases


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--smoke"]):
        raise SystemExit("usage: make_inputs.py [--smoke]")
    smoke = bool(sys.argv[1:])
    print(json.dumps(make(SMOKE if smoke else DESIGNS, "smoke" if smoke else "holdout"),
                     separators=(",", ":")))
