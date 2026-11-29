"""Preregistered scoring of the replicated effective-MKL dispatch.

One dispatch runs REPLICAS[arm] replicas of every arm on both Ubuntu releases: 15
uninstrumented and 12 each of query-only and verbose-only (30 Nov 2026, after run 46266477832:
that run found only 15 of 30 hosted runners on an approved CPU, and with the first rule a 9/3/3
design would have missed a same-CPU baseline more often than not; see cpu_luck.py for the
arithmetic). A GitHub-hosted runner's CPU cannot be chosen, and a job that lands on an
unapproved CPU model refuses before MATLAB. Written before the dispatch:

  1. A job is identified by its own identity.txt (os, arm, replica), never by a
     directory name. All jobs of one dispatch share run, attempt, ref and head.
  2. A job is approved when its CPU model is exactly an approved one (AMD EPYC
     7763 or 9V45). Approval is read from identity.txt alone, never from how the
     job ended.
  3. For each (os, arm) the scored job is chosen from identity.txt alone, by a fixed CPU
     preference (PREFERENCE: EPYC 7763 first, then 9V45): the lowest-numbered replica
     on the most preferred approved model that the arm has. Whatever happened to it is its
     result: a failed scored job is NOT replaced by a later replica, and nothing
     is ever rerun. An ABSENT job directory is not a skipped replica: the replicas are read in order and a gap
     met before the job of the most preferred model is found (the absent job could have been it) makes
     the arm INCONCLUSIVE_LOWER_REPLICA_ABSENT and nothing is scored (the rule must not depend
     on which directories somebody assembled). If every replica is present and none is approved
     the arm has no scored job (NO_APPROVED_CPU_JOB).
  4. An instrumented arm's side effect is judged against the lowest-numbered
     uninstrumented replica (of 1..15) that has the same approved CPU model as that
     arm's scored job (so the baseline is on the same machine type), read in order
     with the same absence rule (INCONCLUSIVE_LOWER_REPLICA_ABSENT). If there is none,
     the comparison is NO_SAME_CPU_BASELINE, recorded, and no side-effect verdict
     is made. The arm's own receipt is unaffected.
  5. Every other replica is listed with its CPU model and outcome, scored or not.
  6. The hypothesis records (H1 to H3) of an OS are those of its scored jobs,
     restated, never judged.
  7. dispatch_complete is true only when all 2 x (15 + 12 + 12) = 78 job directories are
     present. overall_verdict is PASS only when dispatch_complete is true, all six
     scored arm gates are the passing ones (QUERY_GATE_MATCH, VERBOSE_BACKUP_COMPLETE,
     REPEAT_EXACT) and side_effects_all_clear is true (every instrument side-effect
     verdict is NO_OBSERVED_WORD_EFFECT). Anything else is NOT_PASS: NO_APPROVED_CPU_JOB,
     any INCONCLUSIVE gate, a failed receipt, a missing job, WORD_EFFECT_OBSERVED,
     NO_SAME_CPU_BASELINE, NOT_COMPARABLE or NO_SCORED_JOB. Zero tolerance: an unmeasured
     side effect is not a pass.

The result is facts. Beyond the arm-level fields and overall_verdict defined here
it contains no sentence that says a gate is passed, and it never changes what any
job recorded.
Job logs are the authenticated GitHub logs that custody places beside each job
as job.log; without one the arm's log evidence stays AWAITING_AUTHENTICATED_JOB_LOG.
"""
import argparse
import json
import pathlib

import arm_receipt
import compare_arms
from arm_receipt import ARMS, receipt, require

REPLICAS = {"uninstrumented": 15, "query-only": 12, "verbose-only": 12}   # per OS
JOBS = len(compare_arms.OSES) * sum(REPLICAS.values())   # 78
# The CPU families the scored job is taken from, most preferred first (identity.txt alone decides).
PREFERENCE = ("7763", "9V45")
RULE = ("per (os, arm): replicas are read in order (15 uninstrumented, 12 per instrumented arm per OS); the scored job "
        "is the lowest-numbered replica whose identity.txt CPU model is the most preferred approved one "
        "(EPYC 7763, else 9V45) that the arm has, whatever its outcome; an absent replica met before that job "
        "is found makes the arm INCONCLUSIVE_LOWER_REPLICA_ABSENT and nothing is scored; instrument side effects "
        "are judged against the lowest-numbered uninstrumented replica (of 1..15) on the same CPU model (same "
        "absence rule); all other replicas are recorded; overall_verdict is PASS only when all 78 jobs are "
        "present, every arm gate is a passing one and every side-effect verdict is NO_OBSERVED_WORD_EFFECT")
NO_APPROVED = "NO_APPROVED_CPU_JOB"
ABSENT = "INCONCLUSIVE_LOWER_REPLICA_ABSENT"
PASSING_GATES = {"query-only": "QUERY_GATE_MATCH", "verbose-only": "VERBOSE_BACKUP_COMPLETE",
                 "uninstrumented": "REPEAT_EXACT"}
OSES = compare_arms.OSES
SAME_DISPATCH = ("run", "attempt", "ref", "head")


def load_jobs(jobs_dir):
    """{(os, arm, replica): (directory, identity fields)} from every job directory."""
    jobs = {}
    for directory in sorted(p for p in pathlib.Path(jobs_dir).iterdir() if p.is_dir()):
        require((directory/"identity.txt").is_file(), f"job directory without identity.txt: {directory.name}")
        fields = compare_arms.identity_fields(directory)
        key = (fields["os"], fields["arm"], int(fields["replica"]))
        require(key not in jobs, f"two job directories claim {key}")
        require(1 <= key[2] <= REPLICAS[key[1]], f"replica outside 1..{REPLICAS[key[1]]}: {key}")
        jobs[key] = (directory, fields)
    require(bool(jobs), "no job directories")
    first = next(iter(jobs.values()))[1]
    require(all(all(f[k] == first[k] for k in SAME_DISPATCH) for _, f in jobs.values()),
            "jobs differ in run, attempt, ref or head")
    return jobs


def cpu_family(model):
    """'7763' or '9V45' for an approved model, else None (the same exact grammar as the approval)."""
    match = compare_arms.APPROVED_CPU.fullmatch(model)
    return match.group(1) if match else None


def scored_replica(jobs, os_name, arm):
    """Rule 3, from identity.txt alone: (replica, None) for the lowest-numbered replica on the most preferred
    approved CPU family the arm has, or (None, reason). A gap met before that job is found stops the scan:
    nothing is ever scored past an absent replica that could have been the job."""
    for family in PREFERENCE:
        for number in range(1, REPLICAS[arm] + 1):
            job = jobs.get((os_name, arm, number))
            if job is None:
                return None, ABSENT
            if cpu_family(job[1]["cpu_model"]) == family:
                return number, None
    return None, NO_APPROVED


def baseline_replica(jobs, os_name, model):
    """Rule 4: (replica, None) for the lowest-numbered approved uninstrumented replica on this CPU model,
    or (None, reason) where reason is ABSENT (a lower replica is missing) or None (there is none)."""
    for number in range(1, REPLICAS[ARMS[0]] + 1):
        job = jobs.get((os_name, ARMS[0], number))
        if job is None:
            return None, ABSENT
        if job[1]["cpu_approved"] and job[1]["cpu_model"] == model:
            return number, None
    return None, None


def job_receipt(directory, arm, validator):
    log = directory / "job.log"
    return receipt(directory, arm, log if log.is_file() else None, validator)


def summary(result):
    """The fields of an arm receipt that the scoring reports; the receipt itself stays in custody."""
    keys = ("status", "strict_startup", "provider", "effective_profile", "backend_ownership", "error",
            "provider_reason", "provider_sha256")
    out = {k: result[k] for k in keys if k in result}
    log = result.get("job_log", {})
    out["job_log"] = {k: log[k] for k in ("status", "all_reported_NThr_one", "missing_NThr") if k in log}
    preflight = result.get("preflight")
    if isinstance(preflight, dict):
        out["preflight"] = {"result": preflight["result"], "result_sha256": preflight["result_sha256"],
                            "runs": preflight["runs"]}
    elif preflight is not None:
        out["preflight"] = preflight
    return out


def arm_gate(arm, result):
    """The arm-level fields this scoring defines, nothing more.

    query-only: QUERY_GATE_MATCH when the receipt is an exact-repeat diagnostic, startup controls match,
    the provider is the qualified pinned build and the effective profile is EFFECTIVE_PROFILE_MATCH
    (threads 1 by the internal getters and effective CBWR AUTO, before and after). The approved CPU is
    the scoring rule itself. verbose-only: VERBOSE_BACKUP_COMPLETE when every kernel is covered and
    every reported call says NThr:1. uninstrumented: repeat exactness only."""
    if result["status"] != "EXACT_REPEAT_DIAGNOSTIC":
        return "RECEIPT_" + result["status"]
    if result["strict_startup"] != "STRICT_CONTROLS_MATCH":
        return "STARTUP_CONTROLS_FAIL"
    if arm == "query-only":
        if result["provider"] != arm_receipt.QUALIFIED:
            return "PROVIDER_UNQUALIFIED"
        return "QUERY_GATE_MATCH" if result["effective_profile"] == arm_receipt.hl.PROFILE_MATCH else "EFFECTIVE_PROFILE_MISMATCH"
    if arm == "verbose-only":
        log = result["job_log"]
        if log.get("status") == "AWAITING_AUTHENTICATED_JOB_LOG":
            return "AWAITING_AUTHENTICATED_JOB_LOG"
        return ("VERBOSE_BACKUP_COMPLETE" if log["status"] == "VERBOSE_NTHR_COMPLETE" and log["all_reported_NThr_one"]
                else "VERBOSE_BACKUP_INCOMPLETE")
    return "REPEAT_EXACT"


def score(jobs_dir, validator=None):
    jobs = load_jobs(jobs_dir)
    first = next(iter(jobs.values()))[1]
    result = {"classification": "DIAGNOSTIC_ONLY", "replicas": dict(REPLICAS),
              "dispatch": {k: first[k] for k in SAME_DISPATCH}, "rule": RULE,
              "os": {}, "replica_table": []}
    for os_name in OSES:
        scored, reports = {}, {}
        for arm in ARMS:
            number, why = scored_replica(jobs, os_name, arm)
            if number is None:
                reports[arm] = {"scored_replica": None, "gate": why}
                continue
            directory, fields = jobs[os_name, arm, number]
            scored[arm] = (number, directory, fields)
            r = job_receipt(directory, arm, validator)
            reports[arm] = {"scored_replica": number, "cpu_model": fields["cpu_model"],
                            "gate": arm_gate(arm, r), "receipt": summary(r),
                            "hypothesis_records": r.get("hypothesis_records")}
        comparisons = {}
        for arm in ARMS[1:]:
            if arm not in scored:
                comparisons[arm] = {"verdict": "NO_SCORED_JOB"}
                continue
            model = scored[arm][2]["cpu_model"]
            baseline, why = baseline_replica(jobs, os_name, model)
            if baseline is None:
                comparisons[arm] = {"verdict": why or "NO_SAME_CPU_BASELINE", "cpu_model": model}
                continue
            base = jobs[os_name, ARMS[0], baseline][0]
            try:
                rows = compare_arms.compare_pair(base, scored[arm][1], arm, validator)
            except (OSError, ValueError) as exc:
                comparisons[arm] = {"verdict": "NOT_COMPARABLE", "baseline_replica": baseline, "reason": str(exc)}
                continue
            comparisons[arm] = {"verdict": compare_arms.verdict(rows, arm), "baseline_replica": baseline,
                                "cpu_model": model,
                                "words_equal": {k: [row[arm], row["words"]] for k, row in rows.items()}}
        result["os"][os_name] = {"arms": reports, "side_effects": comparisons}
        for arm in ARMS:
            for number in range(1, REPLICAS[arm] + 1):
                job = jobs.get((os_name, arm, number))
                row = {"os": os_name, "arm": arm, "replica": number,
                       "present": job is not None}
                if job:
                    directory, fields = job
                    row.update({"cpu_model": fields["cpu_model"], "approved": fields["cpu_approved"],
                                "scored": scored.get(arm, (None,))[0] == number,
                                "matlab_ran": (directory/"entry.txt").is_file()})
                result["replica_table"].append(row)
    result["dispatch_complete"] = all((o, a, n) in jobs for o in OSES for a in ARMS for n in range(1, REPLICAS[a] + 1))
    result["side_effects_all_clear"] = all(c["verdict"] == "NO_OBSERVED_WORD_EFFECT"
                                           for o in OSES for c in result["os"][o]["side_effects"].values())
    result["overall_verdict"] = ("PASS" if result["dispatch_complete"] and result["side_effects_all_clear"]
                                 and all(result["os"][o]["arms"][a]["gate"] == PASSING_GATES[a] for o in OSES for a in ARMS)
                                 else "NOT_PASS")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("jobs", type=pathlib.Path, help="directory with one extracted artifact per job")
    parser.add_argument("--write", required=True, type=pathlib.Path)
    args = parser.parse_args()
    try:
        args.write.write_text(json.dumps(score(args.jobs), indent=2, sort_keys=True) + "\n")
    except (OSError, ValueError) as exc:
        parser.exit(1, f"UNSCORED: {exc}\n")
