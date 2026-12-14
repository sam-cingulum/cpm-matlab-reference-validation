"""Synthetic workspace-scale CPM cohorts for the cpm-scale batteries (V1440 timing smoke, later kits A-C).

Standard library only. Identical bytes on Python 3.10 (ubuntu-22.04) and 3.12 (ubuntu-24.04): randomness is
SHAKE-256 of a domain string, and the only floating-point operations are + - * and one math.sqrt(3), all
correctly rounded IEEE binary64, so nothing depends on libm or the Python version. No patient data, ever.

Model (de-identified, symmetric connectomes; edges are the upper triangle in row-major order, which is
squareform/pdist order: (1,2), (1,3), ..., (1,R), (2,3), ...):
  * each parcel belongs to one of 8 networks; the 36 network pairs are blocks;
  * every block is driven by one latent factor: block (a,a) by factor 0 and block (b,c) by factor 1 (the two
    "signal" blocks the behaviour depends on), every other block by one of factors 2-5 (nuisance structure);
  * edge value = base + loading * factor score of the subject + 0.5 * noise; base is 0.3 within a network and
    0.05 between, plus up to 0.1; loadings are 0.15 * (0.5 + u) in the signal blocks and 0.6 * (0.5 + u) elsewhere;
    noise is an Irwin-Hall sum of four 16-bit uniforms, scaled to unit variance;
  * optional zero parcels: every edge touching one is exactly 0.0 for every subject (constant edges).
Behaviour per subject: y_cont = s0 + s1 + e (full precision); y_sig = integer score 0-40 (heavy ties);
y_null = noise only, quarter steps; y_one = the planted edge plus a little noise; covariates age (integers
22-37), sex (0/1), motion and motion2 = motion + 2^-40 * noise (a near-collinear pair); pca1-pca6 = six
correlated quarter-step measures.

Usage:  python3 -I scale_inputs.py <cases.json> <group> <out-dir>
writes, for each cohort the group needs, <cohort>.edges.f64 (subject-major: each subject's edges contiguous),
<cohort>.behav.f64 (column-major, one column per name in the manifest) and <cohort>.json (the manifest, with
each file's SHA-256 and size). All binary is little-endian binary64.
"""
import array
import hashlib
import json
import math
import pathlib
import struct
import sys

SCHEMA = "cpm-scale-inputs-v1"
NETWORKS = 8
SQRT3 = math.sqrt(3.0)
NOISE_K = 0.5 * SQRT3 / 65536.0
NOISE_MID = 131070                       # 4 * 65535 / 2: the centre of the sum of four 16-bit integers
BEHAVIOUR = ("y_cont", "y_sig", "y_null", "y_one", "age", "sex", "motion", "motion2",
             "pca1", "pca2", "pca3", "pca4", "pca5", "pca6")
PCA_WEIGHTS = ((1.0, 0.25), (0.75, 0.5), (0.5, 0.75), (0.25, 1.0), (1.0, 1.0), (0.5, 0.5))


class InputError(Exception):
    pass


def require(ok, message):
    if not ok:
        raise InputError(message)


def stream(domain, nbytes):
    return hashlib.shake_256(domain.encode("ascii")).digest(nbytes)


def uniforms(domain, count):
    """count values in [0, 1), each a 53-bit integer times 2^-53 (exact)."""
    words = struct.unpack("<%dQ" % count, stream(domain, 8 * count))
    return [(w >> 11) * 2.0 ** -53 for w in words]


def normals(domain, count):
    """Irwin-Hall sums of four 53-bit uniforms, centred and scaled to unit variance."""
    u = uniforms(domain, 4 * count)
    return [(u[4 * i] + u[4 * i + 1] + u[4 * i + 2] + u[4 * i + 3] - 2.0) * SQRT3 for i in range(count)]


def quarter(value):
    return math.floor(value * 4.0 + 0.5) * 0.25


class Cohort:
    def __init__(self, spec):
        require(set(spec) == {"name", "kit", "regions", "subjects", "seed", "zero_parcels"}, "cohort fields")
        self.name, self.kit = spec["name"], spec["kit"]
        self.regions, self.subjects, self.seed = spec["regions"], spec["subjects"], spec["seed"]
        self.zero_parcels = spec["zero_parcels"]
        require(isinstance(self.name, str) and self.name.replace("_", "").isalnum(), "cohort name")
        require(self.regions in (268, 379) or 4 <= self.regions <= 64, "regions")
        require(1 <= self.subjects <= 2000 and 0 <= self.zero_parcels <= 2, "subjects or zero parcels")
        self.edges = self.regions * (self.regions - 1) // 2

    def domain(self, stream_name):
        return f"cpm-scale/{self.kit}/{self.name}/{stream_name}/{self.seed}"

    def layout(self):
        r = self.regions
        net = [int(u * NETWORKS) for u in uniforms(self.domain("networks"), r)]
        pick = uniforms(self.domain("signal-blocks"), 3)
        a = int(pick[0] * NETWORKS)
        b = int(pick[1] * NETWORKS)
        c = (b + 1 + int(pick[2] * (NETWORKS - 1))) % NETWORKS
        blocks = {}
        draws = uniforms(self.domain("block-factors"), NETWORKS * NETWORKS)
        for i in range(NETWORKS):
            for j in range(i, NETWORKS):
                blocks[(i, j)] = 2 + int(draws[i * NETWORKS + j] * 4)
        blocks[(a, a)] = 0
        blocks[(min(b, c), max(b, c))] = 1
        ub = uniforms(self.domain("base"), self.edges)
        ul = uniforms(self.domain("loading"), self.edges)
        base, load, factor = [], [], []
        e = 0
        for i in range(r):
            for j in range(i + 1, r):
                key = (min(net[i], net[j]), max(net[i], net[j]))
                f = blocks[key]
                base.append((0.3 if net[i] == net[j] else 0.05) + 0.1 * ub[e])
                load.append((0.15 if f < 2 else 0.6) * (0.5 + ul[e]))
                factor.append(f)
                e += 1
        zero = []
        if self.zero_parcels:
            order = sorted(range(r), key=lambda p: (uniforms(self.domain(f"zero-parcel/{p}"), 1)[0], p))
            parcels = sorted(order[:self.zero_parcels])
            e = 0
            for i in range(r):
                for j in range(i + 1, r):
                    if i in parcels or j in parcels:
                        zero.append(e)
                    e += 1
        else:
            parcels = []
        constant = set(zero)
        signal = [k for k, f in enumerate(factor) if f == 0 and k not in constant]
        planted = signal[int(uniforms(self.domain("planted-edge"), 1)[0] * len(signal))] if signal else 0
        return base, load, factor, zero, parcels, planted


def write_cohort(cohort, out):
    base, load, factor, zero, parcels, planted = cohort.layout()
    n, ne = cohort.subjects, cohort.edges
    scores = [normals(cohort.domain(f"scores/{f}"), n) for f in range(6)]
    require(sys.byteorder == "little", "little-endian host required")
    edges_path = out / f"{cohort.name}.edges.f64"
    digest = hashlib.sha256()
    planted_values = []
    with edges_path.open("xb") as handle:
        for s in range(n):
            sv = [scores[f][s] for f in range(6)]
            h = array.array("H")
            h.frombytes(stream(cohort.domain(f"edges/{s}"), 8 * ne))
            vals = [b + l * sv[f] + NOISE_K * (h0 + h1 + h2 + h3 - NOISE_MID)
                    for b, l, f, h0, h1, h2, h3 in zip(base, load, factor, h[0::4], h[1::4], h[2::4], h[3::4])]
            for e in zero:
                vals[e] = 0.0
            planted_values.append(vals[planted])
            data = array.array("d", vals).tobytes()
            digest.update(data)
            handle.write(data)
    e0, e1, e2, e3 = (normals(cohort.domain(f"behaviour/{k}"), n) for k in range(4))
    pca_noise = [normals(cohort.domain(f"pca/{k}"), n) for k in range(6)]
    ua = uniforms(cohort.domain("age"), n)
    us = uniforms(cohort.domain("sex"), n)
    columns = {name: [] for name in BEHAVIOUR}
    for s in range(n):
        y = scores[0][s] + scores[1][s] + e0[s]
        columns["y_cont"].append(y)
        columns["y_sig"].append(float(min(40, max(0, math.floor(20.0 + 4.0 * y + 0.5)))))
        columns["y_null"].append(quarter(e1[s]))
        columns["y_one"].append(planted_values[s] + 0.05 * e2[s])
        columns["age"].append(float(22 + int(ua[s] * 16)))
        columns["sex"].append(float(int(us[s] * 2)))
        motion = 0.2 + 0.05 * e3[s] + 0.01 * scores[2][s]
        columns["motion"].append(motion)
        columns["motion2"].append(motion + 2.0 ** -40 * pca_noise[5][s])
        for k, (wa, wb) in enumerate(PCA_WEIGHTS):
            columns[f"pca{k + 1}"].append(quarter(wa * scores[0][s] + wb * scores[1][s] + 0.5 * pca_noise[k][s]))
    behav = b"".join(array.array("d", columns[name]).tobytes() for name in BEHAVIOUR)
    behav_path = out / f"{cohort.name}.behav.f64"
    with behav_path.open("xb") as handle:
        handle.write(behav)
    manifest = {
        "schema": SCHEMA, "kit": cohort.kit, "cohort": cohort.name, "regions": cohort.regions,
        "subjects": n, "edges": ne, "seed": cohort.seed, "zero_parcels": parcels, "constant_edges": len(zero),
        "planted_edge": planted + 1, "behaviour": list(BEHAVIOUR),
        "files": {
            "edges": {"name": edges_path.name, "bytes": 8 * n * ne, "sha256": digest.hexdigest(),
                      "layout": "subject-major binary64 little-endian, edges in squareform order"},
            "behav": {"name": behav_path.name, "bytes": len(behav), "sha256": hashlib.sha256(behav).hexdigest(),
                      "layout": "column-major binary64 little-endian, columns in 'behaviour' order"},
        },
    }
    require(edges_path.stat().st_size == 8 * n * ne, "edges file size")
    with (out / f"{cohort.name}.json").open("x") as handle:
        handle.write(json.dumps(manifest, indent=1, sort_keys=True) + "\n")
    return manifest


def cohorts_for(cases, group):
    require(cases.get("schema") == "cpm-scale-v1440-cases-v1", "cases schema")
    specs = {c["name"]: c for c in cases["cohorts"]}
    require(len(specs) == len(cases["cohorts"]), "duplicate cohort")
    wanted = []
    for case in cases["cases"]:
        if case["group"] == group and case["cohort"] not in wanted:
            wanted.append(case["cohort"])
    require(wanted, f"no cases in group {group}")
    return [Cohort(specs[name]) for name in wanted]


def main(argv):
    require(len(argv) == 4, "usage: scale_inputs.py <cases.json> <group> <out-dir>")
    cases = json.loads(pathlib.Path(argv[1]).read_text())
    group = int(argv[2])
    out = pathlib.Path(argv[3])
    out.mkdir(parents=True, exist_ok=True)
    for cohort in cohorts_for(cases, group):
        m = write_cohort(cohort, out)
        print(f"{m['cohort']}: {m['regions']} regions x {m['subjects']} subjects, "
              f"{m['files']['edges']['bytes']} bytes, sha256 {m['files']['edges']['sha256']}", flush=True)


if __name__ == "__main__":
    try:
        main(sys.argv)
    except (InputError, OSError, ValueError, KeyError) as exc:
        print(f"INPUT_REFUSED: {exc}", file=sys.stderr)
        sys.exit(1)
