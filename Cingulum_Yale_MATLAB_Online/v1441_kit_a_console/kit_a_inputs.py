"""Synthetic workspace-scale cohorts for Kit A (V1441) of the cpm-scale batteries.

Byte-identical in the private kit folder (cingulum-cpm tests/parity/v1441_kit_a) and the public battery folder
(cpm-matlab-reference-validation Cingulum_Yale_MATLAB_Online/v1441_kit_a). Standard library only. Identical bytes
on Python 3.10 (ubuntu-22.04) and 3.12 (ubuntu-24.04): randomness is SHAKE-256 of a domain string, and the only
floating-point operations are + - * and one math.sqrt(3), all correctly rounded IEEE binary64, so nothing depends
on libm or the Python version. No patient data, ever. The model is V1440's (scale_inputs.py); Kit A adds:
  * new draws only: domains start cpm-scale/v1441/, seeds 1441001+ (holdout) and 1441101+ (smoke);
  * shared layouts: a test site names its training site as `layout`, so both sites have the same networks,
    signal blocks, planted edge and active edges, with their own subjects (cross cases);
  * active edges: a small cohort can keep only `active_edges` edges varying; every other edge is exactly 0.0 for
    every subject (constant, so corr gives NaN and cross never selects it). With thresh 1 this plants an exact
    cross-rcpm lasso shape, subjects x active edges (V1431's uncovered 48x49, 52x53, 33x5, 24x6, 23x24);
  * the full array digest: SHA-256 of the nodes x nodes x subjects array MATLAB and the Rust route both build
    (column-major, both triangles hold the edge's own word by assignment, diagonal +0), so either side refuses a
    rebuild that is not word-identical (lead ruling 1, m1a276300edbaca0);
  * per-column SHA-256 of every behaviour column, and a Cingulum Dataset JSON writer for the Rust routes.

Edges are the upper triangle in row-major order ((1,2), (1,3), ..., (1,R), (2,3), ...), which is the order of
certified.rs cohort() and of MATLAB's squareform. Values are finite doubles; no NaN or Inf is ever written (Kit A
scope line: OHBM nonfinite inputs are out of scope, lead ruling 5).

Usage:
  kit_a_inputs.py binary  <cases.json> <holdout|smoke> <shard|all> <dir>  cohorts a shard needs: .f64 + manifest
  kit_a_inputs.py dataset <dir> <cohort> <y-column> <out.json>           Cingulum Dataset JSON from those bytes
  kit_a_inputs.py rows    <dir> <cohort> <col[,col...]> <out.json>       covariate or control rows (JSON)
"""
import array
import hashlib
import json
import math
import pathlib
import struct
import sys

SCHEMA = "cpm-scale-v1441-inputs-v1"
CASES_SCHEMA = "cpm-scale-v1441-cases-v1"
KIT = "v1441"
NETWORKS = 8
SQRT3 = math.sqrt(3.0)
NOISE_K = 0.5 * SQRT3 / 65536.0
NOISE_MID = 131070                       # 4 * 65535 / 2: the centre of the sum of four 16-bit integers
BEHAVIOUR = ("y_cont", "y_sig", "y_null", "y_one", "age", "sex", "motion", "motion2",
             "pca1", "pca2", "pca3", "pca4", "pca5", "pca6")
PCA_WEIGHTS = ((1.0, 0.25), (0.75, 0.5), (0.5, 0.75), (0.25, 1.0), (1.0, 1.0), (0.5, 0.5))
SETS = ("holdout", "smoke")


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
    FIELDS = {"name", "regions", "subjects", "zero_parcels", "active_edges", "layout", "seeds"}

    def __init__(self, spec, specs, which):
        require(set(spec) == self.FIELDS, f"cohort fields of {spec.get('name')}")
        self.name, self.regions, self.subjects = spec["name"], spec["regions"], spec["subjects"]
        self.zero_parcels, self.active = spec["zero_parcels"], spec["active_edges"]
        require(which in SETS, "set")
        self.seed = spec["seeds"][which]
        require(isinstance(self.name, str) and self.name.isalnum(), "cohort name")
        require(self.regions in (268, 379) or 4 <= self.regions <= 64, "regions")
        require(6 <= self.subjects <= 2000 and 0 <= self.zero_parcels <= 2, "subjects or zero parcels")
        self.edges = self.regions * (self.regions - 1) // 2
        require(0 <= self.active <= self.edges and not (self.active and self.zero_parcels), "active edges")
        lay = specs[spec["layout"]]
        require(lay["regions"] == self.regions and lay["layout"] == lay["name"], "layout cohort")
        require(lay["zero_parcels"] == self.zero_parcels and lay["active_edges"] == self.active, "layout shape")
        self.layout_name, self.layout_seed = lay["name"], lay["seeds"][which]
        require(isinstance(self.seed, int) and 1441001 <= self.seed <= 1441199, "seed range")

    def domain(self, stream_name):
        return f"cpm-scale/{KIT}/{self.name}/{stream_name}/{self.seed}"

    def layout_domain(self, stream_name):
        return f"cpm-scale/{KIT}/{self.layout_name}/{stream_name}/{self.layout_seed}"

    def layout(self):
        r = self.regions
        net = [int(u * NETWORKS) for u in uniforms(self.layout_domain("networks"), r)]
        pick = uniforms(self.layout_domain("signal-blocks"), 3)
        a = int(pick[0] * NETWORKS)
        b = int(pick[1] * NETWORKS)
        c = (b + 1 + int(pick[2] * (NETWORKS - 1))) % NETWORKS
        blocks = {}
        draws = uniforms(self.layout_domain("block-factors"), NETWORKS * NETWORKS)
        for i in range(NETWORKS):
            for j in range(i, NETWORKS):
                blocks[(i, j)] = 2 + int(draws[i * NETWORKS + j] * 4)
        blocks[(a, a)] = 0
        blocks[(min(b, c), max(b, c))] = 1
        ub = uniforms(self.layout_domain("base"), self.edges)
        ul = uniforms(self.layout_domain("loading"), self.edges)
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
        parcels = []
        if self.zero_parcels:
            order = sorted(range(r), key=lambda p: (uniforms(self.layout_domain(f"zero-parcel/{p}"), 1)[0], p))
            parcels = sorted(order[:self.zero_parcels])
            constant = []
            e = 0
            for i in range(r):
                for j in range(i + 1, r):
                    if i in parcels or j in parcels:
                        constant.append(e)
                    e += 1
        elif self.active:
            draws = uniforms(self.layout_domain("active-edges"), self.edges)
            keep = set(sorted(range(self.edges), key=lambda k: (draws[k], k))[:self.active])
            constant = [k for k in range(self.edges) if k not in keep]
        else:
            constant = []
        fixed = set(constant)
        live = [k for k in range(self.edges) if k not in fixed]
        signal = [k for k in live if factor[k] == 0]
        pool = signal or live
        planted = pool[int(uniforms(self.layout_domain("planted-edge"), 1)[0] * len(pool))]
        return base, load, factor, constant, parcels, planted


def column_major_index(regions):
    """For each position of a column-major regions x regions slab, its edge index; the diagonal maps to `edges`
    (a +0 placeholder). Position (a, b) holds edge e(min, max), as an assignment of the same word to both
    triangles, exactly as certified.rs cohort() does."""
    edges = regions * (regions - 1) // 2
    index = [0] * (regions * regions)
    e = 0
    for a in range(regions):
        index[a + a * regions] = edges
        for b in range(a + 1, regions):
            index[a + b * regions] = e
            index[b + a * regions] = e
            e += 1
    return index


def write_cohort(cohort, out):
    base, load, factor, constant, parcels, planted = cohort.layout()
    n, ne, r = cohort.subjects, cohort.edges, cohort.regions
    scores = [normals(cohort.domain(f"scores/{f}"), n) for f in range(6)]
    require(sys.byteorder == "little", "little-endian host required")
    edges_path = out / f"{cohort.name}.edges.f64"
    digest = hashlib.sha256()
    full = hashlib.sha256()
    index = column_major_index(r)
    planted_values = []
    with edges_path.open("xb") as handle:
        for s in range(n):
            sv = [scores[f][s] for f in range(6)]
            h = array.array("H")
            h.frombytes(stream(cohort.domain(f"edges/{s}"), 8 * ne))
            vals = [b + l * sv[f] + NOISE_K * (h0 + h1 + h2 + h3 - NOISE_MID)
                    for b, l, f, h0, h1, h2, h3 in zip(base, load, factor, h[0::4], h[1::4], h[2::4], h[3::4])]
            for e in constant:
                vals[e] = 0.0
            planted_values.append(vals[planted])
            data = array.array("d", vals).tobytes()
            digest.update(data)
            handle.write(data)
            vals.append(0.0)
            full.update(array.array("d", [vals[i] for i in index]).tobytes())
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
    blobs = {name: array.array("d", columns[name]).tobytes() for name in BEHAVIOUR}
    behav = b"".join(blobs[name] for name in BEHAVIOUR)
    behav_path = out / f"{cohort.name}.behav.f64"
    with behav_path.open("xb") as handle:
        handle.write(behav)
    manifest = {
        "schema": SCHEMA, "kit": KIT, "cohort": cohort.name, "regions": r, "subjects": n, "edges": ne,
        "seed": cohort.seed, "layout": cohort.layout_name, "layout_seed": cohort.layout_seed,
        "zero_parcels": [p + 1 for p in parcels], "constant_edges": len(constant), "active_edges": cohort.active,
        "planted_edge": planted + 1, "behaviour": list(BEHAVIOUR),
        "column_sha256": {name: hashlib.sha256(blobs[name]).hexdigest() for name in BEHAVIOUR},
        "full_array_sha256": full.hexdigest(),
        "full_array_layout": "nodes x nodes x subjects, column-major binary64 little-endian; (a,b) and (b,a) hold "
                             "the same edge word by assignment; diagonal +0",
        "files": {
            "edges": {"name": edges_path.name, "bytes": 8 * n * ne, "sha256": digest.hexdigest(),
                      "layout": "subject-major binary64 little-endian, edges in row-major upper-triangle order"},
            "behav": {"name": behav_path.name, "bytes": len(behav), "sha256": hashlib.sha256(behav).hexdigest(),
                      "layout": "column-major binary64 little-endian, columns in 'behaviour' order"},
        },
    }
    require(edges_path.stat().st_size == 8 * n * ne, "edges file size")
    with (out / f"{cohort.name}.json").open("x") as handle:
        handle.write(json.dumps(manifest, indent=1, sort_keys=True) + "\n")
    return manifest


def load_cases(path):
    cases = json.loads(pathlib.Path(path).read_text())
    require(cases.get("schema") == CASES_SCHEMA, "cases schema")
    specs = {c["name"]: c for c in cases["cohorts"]}
    require(len(specs) == len(cases["cohorts"]), "duplicate cohort")
    return cases, specs


def cohorts_for(cases, specs, shard, only=None):
    """The cohorts of a shard's cases. `only` (the cases only.json names for the shard) keeps the cohorts of those cases."""
    wanted = []
    for case in cases["cases"]:
        if (shard == "all" or case["shard"] == shard) and (only is None or case["case"] in only):
            for name in (case["cohort"], case.get("test")):
                if name and name not in wanted:
                    wanted.append(name)
    require(wanted, f"no cases in shard {shard}")
    return wanted


def read_cohort(directory, name):
    directory = pathlib.Path(directory)
    manifest = json.loads((directory / f"{name}.json").read_text())
    require(manifest.get("schema") == SCHEMA and manifest["cohort"] == name, "manifest")
    behav = array.array("d")
    behav.frombytes((directory / manifest["files"]["behav"]["name"]).read_bytes())
    require(hashlib.sha256(behav.tobytes()).hexdigest() == manifest["files"]["behav"]["sha256"], "behaviour bytes")
    n = manifest["subjects"]
    columns = {name: behav[k * n:(k + 1) * n] for k, name in enumerate(manifest["behaviour"])}
    return manifest, columns


def write_dataset(directory, name, y_name, out_path):
    """The Cingulum Dataset JSON of one cohort and one outcome column: shortest round-trip decimals (Python repr),
    which serde_json with float_roundtrip reads back to the same words; ids <cohort>-s0001... (one participant per
    subject, never shared between cohorts, so the CLI adds no cohort warning); edges in file order."""
    manifest, columns = read_cohort(directory, name)
    require(y_name in columns, f"no column {y_name}")
    n, ne = manifest["subjects"], manifest["edges"]
    digest = hashlib.sha256()
    with pathlib.Path(directory, manifest["files"]["edges"]["name"]).open("rb") as source, \
            pathlib.Path(out_path).open("x") as handle:
        handle.write('{"atlas":%s,"outcome_name":%s,"observations":[' % (
            json.dumps(f"synthetic-{manifest['regions']}-v1441"), json.dumps(y_name)))
        for s in range(n):
            raw = source.read(8 * ne)
            require(len(raw) == 8 * ne, "edges file length")
            digest.update(raw)
            vals = array.array("d")
            vals.frombytes(raw)
            handle.write("," if s else "")
            handle.write('{"id":"%s-s%04d","outcome":%s,"edges":%s}' % (
                name, s + 1, json.dumps(columns[y_name][s]), json.dumps(vals.tolist(), separators=(",", ":"))))
        handle.write("]}\n")
        require(not source.read(1), "edges file length")
    require(digest.hexdigest() == manifest["files"]["edges"]["sha256"], "edges bytes")


def write_rows(directory, name, names, out_path):
    _, columns = read_cohort(directory, name)
    picked = names.split(",")
    require(all(c in columns for c in picked) and len(set(picked)) == len(picked), "row columns")
    n = len(columns[picked[0]])
    rows = [[columns[c][s] for c in picked] for s in range(n)]
    with pathlib.Path(out_path).open("x") as handle:
        handle.write(json.dumps(rows, separators=(",", ":")) + "\n")


def main(argv):
    require(len(argv) >= 2, __doc__)
    mode = argv[1]
    if mode == "binary":
        require(len(argv) in (6, 7) and argv[3] in SETS,
                "usage: binary <cases.json> <holdout|smoke> <shard|all> <dir> [<only.json>]")
        cases, specs = load_cases(argv[2])
        out = pathlib.Path(argv[5])
        out.mkdir(parents=True, exist_ok=True)
        only = None
        if len(argv) == 7:
            named = json.loads(pathlib.Path(argv[6]).read_text())
            require(argv[4] in named and isinstance(named[argv[4]], list), "only.json does not name the shard")
            only = set(named[argv[4]])
        for name in cohorts_for(cases, specs, argv[4], only):
            m = write_cohort(Cohort(specs[name], specs, argv[3]), out)
            print(f"{m['cohort']}: {m['regions']} regions x {m['subjects']} subjects, edges sha256 "
                  f"{m['files']['edges']['sha256']}, full array sha256 {m['full_array_sha256']}", flush=True)
    elif mode == "dataset":
        require(len(argv) == 6, "usage: dataset <dir> <cohort> <y-column> <out.json>")
        write_dataset(argv[2], argv[3], argv[4], argv[5])
    elif mode == "rows":
        require(len(argv) == 6, "usage: rows <dir> <cohort> <col[,col...]> <out.json>")
        write_rows(argv[2], argv[3], argv[4], argv[5])
    else:
        raise InputError(f"unknown mode {mode}")


if __name__ == "__main__":
    try:
        main(sys.argv)
    except (InputError, OSError, ValueError, KeyError) as exc:
        print(f"INPUT_REFUSED: {exc}", file=sys.stderr)
        sys.exit(1)
