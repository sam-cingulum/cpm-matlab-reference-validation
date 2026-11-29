"""Compare raw binary64 evidence from independently custody-verified arm archives.

compare_pair() judges one instrumented arm against an uninstrumented baseline:
exact words of every warm-up and kernel output, so a query or verbose
perturbation is attributed to that instrument alone. compare() applies it to
the three extracted output directories (uninstrumented, query-only,
verbose-only) of one replica set. No numerical qualification is inferred from
cross-arm equality. The two jobs must share run, attempt, ref, head, OS and
exact approved CPU model, and carry identical input bytes; the replica number
may differ (score_replicas.py picks replicas by its preregistered rule).
Job-log and artifact API custody is external.
"""
import argparse
import json
import pathlib
import re

from arm_receipt import (ARMS, INPUTS, OUTPUTS, WARMUP_INPUTS, WARMUP_OUTPUTS, exact_lines, read_words,
                         receipt, require)

APPROVED_CPU = re.compile(r"AMD EPYC (7763|9V45)( [A-Za-z0-9-]+)*")
OSES = ("ubuntu-22.04", "ubuntu-24.04")
# What identifies one dispatch and one machine type; the arm and the replica differ by design.
SAME_ACROSS_ARMS = ("run", "attempt", "ref", "head", "os", "cpu_model")


def identity_fields(out):
    """identity.txt under the exact LF grammar, for any job (arm, replica and CPU as written).

    The CPU model is returned whether or not it is approved: a job on an unapproved CPU is
    refused by the workflow before MATLAB, and the scorer still has to list it."""
    # Exact bytes, the same LF grammar as the receipt: no newline translation,
    # and no surrounding whitespace on any value this comparison relies on.
    lines = exact_lines((out/"identity.txt").read_bytes(), "identity.txt")
    fields = {}
    for name in ("run", "attempt", "ref", "head", "os", "arm", "replica"):
        found = [line.split("=", 1)[1] for line in lines if line.startswith(name+"=")]
        require(len(found) == 1 and bool(found[0]) and found[0] == found[0].strip(),
                f"missing, duplicate or padded {name}")
        fields[name] = found[0]
    require(fields["arm"] in ARMS, "unknown identity arm")
    require(fields["os"] in OSES, "wrong OS")
    require(re.fullmatch(r"[a-f0-9]{40}", fields["head"]) is not None, "invalid execution head")
    require(all(re.fullmatch(r"[1-9][0-9]*", fields[k]) for k in ("run", "attempt", "replica")),
            "invalid run/attempt/replica")
    # lscpu pads the value with spaces after the colon.
    models = [line.split(":", 1)[1].lstrip(" ") for line in lines if line.startswith("Model name:")]
    require(len(models) == 1 and bool(models[0]) and models[0] == models[0].strip(),
            "missing, duplicate or padded CPU model")
    fields["cpu_model"] = models[0]
    # The fullmatch refuses anything trailing.
    fields["cpu_approved"] = APPROVED_CPU.fullmatch(models[0]) is not None
    return fields


def identity(out, arm):
    fields = identity_fields(out)
    require(fields.pop("arm") == arm, "wrong identity arm")
    require(fields.pop("cpu_approved"), "unapproved or ambiguous CPU")
    return fields


def compare_pair(base, inst, arm, validator=None):
    """One instrument against the uninstrumented baseline: words of every output."""
    identities = identity(base, ARMS[0]), identity(inst, arm)
    require(all(identities[0][k] == identities[1][k] for k in SAME_ACROSS_ARMS),
            "arms differ in run/attempt/head/OS/CPU")
    require(receipt(base, ARMS[0], validator=validator)["status"] == "EXACT_REPEAT_DIAGNOSTIC"
            and receipt(inst, arm, validator=validator)["status"] == "EXACT_REPEAT_DIAGNOSTIC",
            "arm receipt invalid or repeat mismatch")
    for name, count in {**INPUTS, **WARMUP_INPUTS}.items():
        stem = name if name in WARMUP_INPUTS else f"input-{name}"
        require(read_words(base/f"{stem}.bin", count) == read_words(inst/f"{stem}.bin", count),
                f"input mismatch: {name}")
    comparisons = {}
    # Warm-up words are single; for the kernels the first repetition is the one compared.
    items = ([(name, name, count) for name, count in WARMUP_OUTPUTS.items()]
             + [(name, f"{name}-r1", count) for name, count in OUTPUTS.items()])
    for key, stem, count in items:
        wanted = read_words(base/f"{stem}.bin", count)
        actual = read_words(inst/f"{stem}.bin", count)
        comparisons[key] = {"words": count, arm: sum(a == b for a, b in zip(
            memoryview(wanted).cast("Q"), memoryview(actual).cast("Q")))}
    return comparisons


def verdict(comparisons, arm):
    return ("NO_OBSERVED_WORD_EFFECT" if all(row[arm] == row["words"] for row in comparisons.values())
            else "WORD_EFFECT_OBSERVED")


def compare(dirs, validator=None):
    identities = [identity(out, arm) for out, arm in zip(dirs, ARMS)]
    require(all(all(item[k] == identities[0][k] for k in SAME_ACROSS_ARMS) for item in identities),
            "arms differ in run/attempt/head/OS/CPU")
    pairs = {arm: compare_pair(dirs[0], out, arm, validator) for out, arm in zip(dirs[1:], ARMS[1:])}
    comparisons = {}
    for arm, rows in pairs.items():
        for name, row in rows.items():
            comparisons.setdefault(name, {"words": row["words"]})[arm] = row[arm]
    # Side effects of each instrument are judged only against the uninstrumented
    # baseline arm, word for word over every warm-up output and the first
    # repetition of every kernel output.
    side_effects = {arm: verdict(rows, arm) for arm, rows in pairs.items()}
    return {"identity": {k: identities[0][k] for k in SAME_ACROSS_ARMS}, "classification": "DIAGNOSTIC_ONLY",
            "baseline": ARMS[0], "instrument_side_effects": side_effects,
            "comparisons": comparisons, "all_exact": all(
                row[arm] == row["words"] for row in comparisons.values() for arm in ARMS[1:])}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arm in ARMS:
        p.add_argument(arm, type=pathlib.Path)
    args = p.parse_args()
    try:
        print(json.dumps(compare([vars(args)[arm] for arm in ARMS]), indent=2))
    except (OSError, ValueError) as exc:
        p.exit(1, f"UNQUALIFIED_CROSS_ARM_COMPARISON: {exc}\n")
