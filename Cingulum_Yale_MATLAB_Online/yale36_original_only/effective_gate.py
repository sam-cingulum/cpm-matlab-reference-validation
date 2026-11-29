"""In-job effective MKL gate: CPM's shared validator decides, before and after the Yale calls.

run_yale36_original_only.m runs this twice, in a child Python without MATLAB's
library path:
  before  after the before-probe and ahead of the first original Yale call:
          hash_loaded.parse_phase() on the raw mkl_before.tsv bytes (headers,
          constants, every query, symbol mapping, in-process digest pair, identity
          bracketing and backend records of that one phase; digest_unavailable,
          noload_unavailable and query_unavailable are fatal there), then
          hash_loaded.profile_problems() on its values (every thread limit 1, both
          CBWR values equal to the job profile).
  after   after the after-probe: hash_loaded.structural() on both phases, then the
          effective profile text from hash_loaded.verdict_texts() must be a match.
There is no second parser here: every decision is a call into CPM's pinned
hash_loaded.py, whose bytes are checked against VALIDATOR_SHA256 and compiled
from exactly those bytes. Backend ownership stays a record (not decided here).
The verdict file holds exactly one LF-terminated line; the exit status is 0 only
for the match line. Nothing here touches MKL or the MATLAB process.
"""
import hashlib
import pathlib
import sys
import types

VALIDATOR_SHA256 = "0bde1419c886499003b8090dff287d5d2e2e25b9c5dcfe023fb4287d788d6bc2"
PROFILES = {"COMPATIBLE": "COMPATIBLE", "DEFAULT": None}
VERDICT_FILES = {"before": "precall_gate.txt", "after": "postcall_gate.txt"}
MATCH = {"before": "PRECALL_EFFECTIVE_PROFILE_MATCH\n", "after": "POSTCALL_EFFECTIVE_PROFILE_MATCH\n"}
REFUSED = {"before": "PRECALL_REFUSED", "after": "POSTCALL_REFUSED"}


def load_validator(directory):
    path = directory / "hash_loaded.py"
    source = path.read_bytes()
    if hashlib.sha256(source).hexdigest() != VALIDATOR_SHA256:
        raise ValueError("hash_loaded.py differs from the pinned CPM validator")
    module = types.ModuleType("cpm_hash_loaded")
    module.__file__ = str(path)
    exec(compile(source, str(path), "exec"), module.__dict__)
    return module


def problems(hl, out, phase, profile):
    if phase == "before":
        evidence = hl.parse_phase((out / "mkl_before.tsv").read_bytes(), hl.MATLAB_ROOT)
        return hl.profile_problems("before", evidence["values"], profile)
    evidence = hl.structural(out, hl.MATLAB_ROOT)
    _, profile_text = hl.verdict_texts(evidence, profile)
    return [] if profile_text == hl.PROFILE_MATCH + "\n" else [profile_text.rstrip("\n")]


def main(argv):
    if len(argv) != 4 or argv[1] not in VERDICT_FILES or argv[3] not in PROFILES:
        print("usage: effective_gate.py before|after OUT_DIR COMPATIBLE|DEFAULT", file=sys.stderr)
        return 2
    phase, out, profile = argv[1], pathlib.Path(argv[2]), PROFILES[argv[3]]
    verdict = out / VERDICT_FILES[phase]
    verdict.write_bytes((REFUSED[phase] + ": gate did not complete\n").encode("utf-8"))
    try:
        hl = load_validator(pathlib.Path(__file__).resolve().parent)
        found = problems(hl, out, phase, profile)
    except Exception as exc:  # every failure refuses; the reason is recorded
        found = [f"{type(exc).__name__}: {exc}"]
    text = MATCH[phase] if not found else REFUSED[phase] + ": " + "; ".join(found) + "\n"
    text = text[:-1].replace("\r", " ").replace("\n", " ") + "\n"
    verdict.write_bytes(text.encode("utf-8"))
    print(text, end="", file=sys.stderr if found else sys.stdout)
    return 0 if not found else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
