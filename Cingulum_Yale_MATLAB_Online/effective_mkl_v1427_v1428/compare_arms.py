"""Compare raw binary64 evidence from independently custody-verified arm archives.

Arguments are the three extracted output directories: the uninstrumented
baseline, the query-only arm and the verbose-only arm. Each instrumented arm
gets its own side-effect verdict against the baseline (exact words of every
output), so a query or verbose perturbation is attributed to that instrument
alone. No numerical qualification is inferred from cross-arm equality; exact CPU model, OS, run/attempt/head and
input bytes are required. Job-log and artifact API custody is external.
"""
import argparse
import json
import pathlib
import re

from arm_receipt import ARMS, INPUTS, OUTPUTS, exact_lines, read_words, receipt, require


def identity(out, arm):
    # Exact bytes, the same LF grammar as the receipt: no newline translation,
    # and no surrounding whitespace on any value this comparison relies on.
    lines = exact_lines((out/"identity.txt").read_bytes(), "identity.txt")
    fields = {}
    for name in ("run", "attempt", "ref", "head", "os", "arm"):
        found = [line.split("=", 1)[1] for line in lines if line.startswith(name+"=")]
        require(len(found) == 1 and bool(found[0]) and found[0] == found[0].strip(),
                f"missing, duplicate or padded {name}")
        fields[name] = found[0]
    require(fields.pop("arm") == arm, "wrong identity arm")
    require(fields["os"] in ("ubuntu-22.04", "ubuntu-24.04"), "wrong OS")
    require(re.fullmatch(r"[a-f0-9]{40}", fields["head"]) is not None, "invalid execution head")
    require(all(re.fullmatch(r"[1-9][0-9]*", fields[k]) for k in ("run","attempt")), "invalid run/attempt")
    # lscpu pads the value with spaces after the colon; the fullmatch refuses anything trailing.
    models = [line.split(":",1)[1].lstrip(" ") for line in lines if line.startswith("Model name:")]
    require(len(models) == 1 and re.fullmatch(r"AMD EPYC (7763|9V45)( [A-Za-z0-9-]+)*", models[0]),
            "unapproved or ambiguous CPU")
    fields["cpu_model"] = models[0]
    return fields


def compare(dirs):
    identities = [identity(out, arm) for out,arm in zip(dirs,ARMS)]
    require(all(item == identities[0] for item in identities), "arms differ in run/attempt/head/OS/CPU")
    receipts = [receipt(out,arm) for out,arm in zip(dirs,ARMS)]
    require(all(item["status"] == "EXACT_REPEAT_DIAGNOSTIC" for item in receipts),
            "arm receipt invalid or repeat mismatch")
    for name,count in INPUTS.items():
        values = [read_words(out/f"input-{name}.bin",count) for out in dirs]
        require(all(value == values[0] for value in values), f"input mismatch: {name}")
    comparisons = {}
    for name,count in OUTPUTS.items():
        base = read_words(dirs[0]/f"{name}-r1.bin",count)
        comparisons[name] = {"words": count}
        for out,arm in zip(dirs[1:],ARMS[1:]):
            actual = read_words(out/f"{name}-r1.bin",count)
            comparisons[name][arm] = sum(a == b for a,b in zip(
                memoryview(base).cast("Q"), memoryview(actual).cast("Q")))
    # Side effects of each instrument are judged only against the uninstrumented
    # baseline arm, word for word over every output of the first repetition.
    side_effects = {arm: ("NO_OBSERVED_WORD_EFFECT" if all(row[arm] == row["words"] for row in comparisons.values())
                          else "WORD_EFFECT_OBSERVED") for arm in ARMS[1:]}
    return {"identity": identities[0], "classification": "DIAGNOSTIC_ONLY",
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
