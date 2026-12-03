"""Require each expected replica to be accounted for and a qualified smoke per OS."""
import json
import sys

def require(ok, reason):
    if not ok:
        raise ValueError(reason)

def score(jobs):
    expected = {f"original-only ({os}, {i})": os
                for os in ("ubuntu-22.04", "ubuntu-24.04") for i in range(1, 9)}
    seen = set()
    passed = set()
    for job in jobs:
        name = job["name"]
        if name not in expected:
            continue
        require(name not in seen and job["status"] == "completed", "invalid matrix job")
        seen.add(name)
        steps = {s["name"]: s["conclusion"] for s in job["steps"]}
        if (job["conclusion"] == "success"
                and steps.get("Compare the clean and probed runs and write the manifest") == "success"
                and steps.get("Bind uploaded artifact identity to the successful matrix job") == "success"):
            passed.add(expected[name])
    require(seen == set(expected), "missing matrix jobs")
    require(passed == set(expected.values()), "no qualified smoke on one or more OS")
    print("Both operating systems have qualified synthetic smoke evidence")

if __name__ == "__main__":
    score(json.load(sys.stdin)["jobs"])
