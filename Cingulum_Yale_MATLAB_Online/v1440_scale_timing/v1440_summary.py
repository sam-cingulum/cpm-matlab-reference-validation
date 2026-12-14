"""V1440 TIMING ONLY: the run's health verdict and its timing summary (synthetic, unregistered, certifies nothing).

    python3 -I -B v1440_summary.py <jobs.json> <records-dir> <attempt> <out-dir>

jobs.json is this attempt's jobs from the Actions API (names, conclusions, step names and times). records-dir holds
one folder per draw, draw-g<group>-<os>-<replica>-a<attempt>, from the draw-record artifacts. The verdict follows the
graph harness's G1 gated run (graphvar-matlab-reference PR #2): it fails if a matrix job is missing or has no draw
record or both kinds, if a refused draw did not end success, if an approved draw did not end success with
NO_OBSERVED_WORD_EFFECT, or if a group had no approved draw at all. It never judges an output value.
Writes <out-dir>/summary.md and <out-dir>/timing.tsv (every timing row of every approved draw, with its CPU).
"""
import collections
import json
import pathlib
import re
import statistics
import sys

GROUPS = range(1, 9)
OSES = ("ubuntu-22.04", "ubuntu-24.04")
REPLICAS = range(1, 5)
JOB = re.compile(r"original-only \(([1-8]), (ubuntu-2[24]\.04), ([1-4])\)")
STEP_KEYS = {"generate": "Generate", "setup": "setup-matlab", "clean": "Clean run", "probed": "Probed run"}


def parse_job(name):
    m = JOB.fullmatch(name or "")
    return (int(m[1]), m[2], int(m[3])) if m else None


def first_line(path):
    if not path.is_file():
        return None
    lines = path.read_text(errors="replace").splitlines()
    return lines[0].strip() if lines else ""


def cpu_model(record):
    path = record / "original_cpu.txt"
    if path.is_file():
        for line in path.read_text(errors="replace").splitlines():
            if line.startswith("Model name:"):
                return line.split(":", 1)[1].strip()
    return "unknown"


def short_cpu(model):
    m = re.search(r"EPYC (\w+)", model)
    return m[1] if m else model


def seconds(step):
    from datetime import datetime
    try:
        a = datetime.fromisoformat(step["started_at"].replace("Z", "+00:00"))
        b = datetime.fromisoformat(step["completed_at"].replace("Z", "+00:00"))
        return (b - a).total_seconds()
    except (KeyError, TypeError, ValueError, AttributeError):
        return None


def extrapolate(detail, wall):
    m = re.search(r"edges_done=(\d+) of (\d+)", detail or "")
    if not m or int(m[1]) == 0:
        return None
    return round(wall * int(m[2]) / int(m[1]), 2)


def read_timing(path):
    if not path.is_file():
        return []
    lines = path.read_text(errors="replace").splitlines()
    return [line.split("\t") for line in lines[1:] if line.count("\t") == 6]


def main(argv):
    jobs_file, records, attempt, out = argv[1], pathlib.Path(argv[2]), argv[3], pathlib.Path(argv[4])
    jobs = json.loads(pathlib.Path(jobs_file).read_text())
    problems, draws = [], {}
    for job in jobs:
        key = parse_job(job.get("name"))
        if key is None:
            continue
        if key in draws:
            problems.append(f"two jobs for {key}")
        draws[key] = job
    expected = {(g, o, r) for g in GROUPS for o in OSES for r in REPLICAS}
    for key in sorted(expected - set(draws)):
        problems.append(f"no job for group {key[0]} {key[1]} replica {key[2]}")
    known = {f"draw-g{g}-{o}-{r}-a{attempt}" for g, o, r in draws}
    for extra in sorted(p.name for p in records.iterdir() if p.is_dir()) if records.is_dir() else []:
        if extra not in known:
            problems.append(f"draw record {extra} matches no job of this attempt")

    rows, timing, approved_groups = [], [], collections.Counter()
    for g, o, r in sorted(draws):
        job = draws[(g, o, r)]
        label, conclusion = f"group {g} {o} replica {r}", job.get("conclusion")
        rec = records / f"draw-g{g}-{o}-{r}-a{attempt}"
        refused = (first_line(rec / "refused.txt") or "").startswith("REFUSED\t")
        approved = (first_line(rec / "cpu_state.txt") or "").startswith("APPROVED")
        gate = first_line(rec / "side_effects.txt")
        cpu = cpu_model(rec)
        steps = {s.get("name", ""): s for s in job.get("steps") or []}
        failed = [n for n, s in steps.items() if s.get("conclusion") == "failure"]
        if refused and approved:
            state = "INCONSISTENT"
            problems.append(f"{label}: both a refusal and an approval record")
        elif refused:
            state = "refused"
            if conclusion != "success":
                problems.append(f"{label}: refused draw ended '{conclusion}', not success")
        elif approved:
            approved_groups[g] += 1
            state = "gate pass" if gate == "NO_OBSERVED_WORD_EFFECT" and conclusion == "success" else "FAILED"
            if state == "FAILED":
                problems.append(f"{label} ({short_cpu(cpu)}): approved draw ended '{conclusion}'"
                                f"{', failed step: ' + failed[0] if failed else ''}"
                                f"{'' if gate == 'NO_OBSERVED_WORD_EFFECT' else ', no NO_OBSERVED_WORD_EFFECT'}")
            durations = {}
            for key, needle in STEP_KEYS.items():
                for name, s in steps.items():
                    if needle in name:
                        durations[key] = seconds(s)
                        break
            for role in ("clean", "probed"):
                for t in read_timing(rec / f"{role}_timing.tsv"):
                    timing.append([str(g), o, str(r), short_cpu(cpu), role] + t)
            rows.append((g, o, r, short_cpu(cpu), state, conclusion, durations))
            continue
        else:
            state = "NO RECORD"
            problems.append(f"{label}: neither a refusal nor an approval record (job ended '{conclusion}')")
        rows.append((g, o, r, short_cpu(cpu) if not refused else "-", state, conclusion, {}))
    for g in GROUPS:
        if approved_groups[g] == 0:
            problems.append(f"group {g}: no draw landed on an approved CPU, so it was not timed")

    out.mkdir(parents=True, exist_ok=True)
    header = ["group", "os", "replica", "cpu", "run", "case", "phase", "wall_s", "cpu_s", "hwm_kb", "rss_kb", "detail"]
    (out / "timing.tsv").write_text("\t".join(header) + "\n" + "".join("\t".join(t) + "\n" for t in timing))

    md = ["## V1440 scale timing smoke (TIMING ONLY: synthetic, unregistered, certifies nothing)", "",
          f"**Run health: {'PASS' if not problems else 'FAIL'}.** "
          f"{sum(1 for x in rows if x[4] not in ('refused',))} approved-CPU draw(s), "
          f"{sum(1 for x in rows if x[4] == 'refused')} refused, {len(rows)} job(s) in attempt {attempt}.", "",
          "### Approved draws (minutes per step)", "",
          "| Group | OS | Replica | CPU | Result | Generate | setup-matlab | Clean run | Probed run |",
          "|---|---|---|---|---|---|---|---|---|"]
    for g, o, r, cpu, state, conclusion, d in rows:
        if state == "refused":
            continue
        cell = lambda k: "-" if d.get(k) is None else f"{d[k] / 60:.1f}"
        md.append(f"| {g} | {o} | {r} | {cpu} | {state} | {cell('generate')} | {cell('setup')} | {cell('clean')} | {cell('probed')} |")
    calls = collections.defaultdict(list)
    for t in timing:
        g, o, r, cpu, role, case, phase, wall, cpus, hwm, rss, detail = t
        if phase in ("call", "load"):
            calls[(int(g), case, phase, cpu)].append((float(wall), int(float(hwm)), detail))
    md += ["", "### Per case (both runs of every approved draw: median and max wall seconds, max peak RSS)", "",
           "| Group | Case | Phase | CPU | n | Median s | Max s | Peak RSS GB | Kendall fold estimate s | Detail (first) |",
           "|---|---|---|---|---|---|---|---|---|---|"]
    for (g, case, phase, cpu), v in sorted(calls.items()):
        walls = [w for w, _, _ in v]
        est = extrapolate(v[0][2], max(walls)) if "kendall_fold" in case and phase == "call" else None
        md.append(f"| {g} | {case} | {phase} | {cpu} | {len(v)} | {statistics.median(walls):.1f} | {max(walls):.1f} | "
                  f"{max(h for _, h, _ in v) / 1048576:.2f} | {'' if est is None else est} | {v[0][2][:80]} |")
    if problems:
        md += ["", "### Why the run health failed", ""] + [f"- {p}" for p in problems]
    (out / "summary.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))
    for p in problems:
        print(f"::error title=V1440 run health::{p}")
    print("RUN_HEALTH_PASS" if not problems else "RUN_HEALTH_FAIL")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
