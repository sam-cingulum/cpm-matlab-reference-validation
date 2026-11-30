"""Chance that CPU luck alone leaves a gate B workflow without a scored job, by exact arithmetic.

A GitHub-hosted runner's CPU cannot be chosen. Each job lands on EPYC 7763 (probability p7), EPYC 9V45 (p9) or an
unapproved model (refused before MATLAB), independently of every other job (an assumption: the hosted pool is
shared, so scenarios follow). A gate B workflow runs `replicas` jobs on each of the two Ubuntu releases and is
scored per (workflow, OS): the lowest-numbered replica on EPYC 7763, else on 9V45, whatever its outcome. An
(workflow, OS) cell has no scored job exactly when all its replicas are unapproved. A workflow is unlucky when
either of its two cells is; the dispatch (two workflows) is unlucky when any of the four cells is.

Only CPU luck is counted: no install flake, no timeout, no refusal by the gate itself. A job's clean run and probed
run share its one machine, so their CPU always matches, and running them as a pair adds no CPU luck.
The table also gives the chance that some cell has no 7763 job. Such a cell is scored on 9V45 (or not at all), where
V1427's and V1428's words haven't been compared with the 7763 words that the private reference holds.
The mixes are from the custody of the two step (b) runs (identity.txt of every job).
"""
from fractions import Fraction as F

MIXES = {
    "run 46266477832 (11/30, 4/30)": (F(11, 30), F(4, 30)),
    "run 46316546091 (22/78, 13/78)": (F(22, 78), F(13, 78)),
    "poor (.25, .10)": (F(25, 100), F(10, 100)),
}
# Run 46316546091 again, per Ubuntu release: (7763 jobs, 9V45 jobs, all jobs), from identity.txt of its 78 jobs.
# 22 of 39 jobs (56.4%) had an approved CPU on 22.04 and 13 of 39 (33.3%) on 24.04. The mixes above assume that both
# releases draw from the same pool; these counts do not.
PER_OS = {"ubuntu-22.04": (14, 8, 39), "ubuntu-24.04": (8, 5, 39)}
WORKFLOWS = 2


def cell_empty(mix, replicas):
    """P(no replica of one (workflow, OS) cell is on an approved CPU)."""
    return (1 - mix[0] - mix[1]) ** replicas


def cell_prefers_7763(mix, replicas):
    """P(the cell has a 7763 replica, so the 7763-first rule scores a 7763 job)."""
    return 1 - (1 - mix[0]) ** replicas


def workflow_unlucky(mix, replicas):
    return 1 - (1 - cell_empty(mix, replicas)) ** 2


def dispatch_unlucky(mix, replicas):
    return 1 - (1 - cell_empty(mix, replicas)) ** 4


def dispatch_unlucky_per_os(per_os, replicas):
    """P(some cell of the dispatch has no approved CPU) when each OS has its own mix (one cell per workflow and OS)."""
    lucky = F(1)
    for p7, p9, jobs in per_os.values():
        lucky *= (1 - cell_empty((F(p7, jobs), F(p9, jobs)), replicas)) ** WORKFLOWS
    return 1 - lucky


def dispatch_without_7763(mix, replicas):
    """P(some cell of the dispatch has no 7763 job). It is then scored on 9V45, or has no scored job at all."""
    return 1 - cell_prefers_7763(mix, replicas) ** 4


def dispatch_without_7763_per_os(per_os, replicas):
    """The same, when each OS has its own mix."""
    all_7763 = F(1)
    for p7, p9, jobs in per_os.values():
        all_7763 *= cell_prefers_7763((F(p7, jobs), F(p9, jobs)), replicas) ** WORKFLOWS
    return 1 - all_7763


def table(replica_options=(1, 4, 6, 8, 10, 12, 14)):
    names = list(MIXES)
    lines = ["| replicas per OS | jobs (2 workflows) | " + " | ".join(f"unlucky dispatch, {n}" for n in names)
             + " | unlucky dispatch, run 46316546091 per OS | " + " | ".join(f"7763 in a cell, {n}" for n in names)
             + " | " + " | ".join(f"a cell without a 7763, {n}" for n in names)
             + " | a cell without a 7763, run 46316546091 per OS |",
             "|---|---|" + "---|" * (3 * len(names) + 2)]
    for r in replica_options:
        cells = [f"{float(dispatch_unlucky(MIXES[n], r)) * 100:.2f}%" for n in names]
        cells.append(f"{float(dispatch_unlucky_per_os(PER_OS, r)) * 100:.2f}%")
        pref = [f"{float(cell_prefers_7763(MIXES[n], r)) * 100:.1f}%" for n in names]
        without = [f"{float(dispatch_without_7763(MIXES[n], r)) * 100:.2f}%" for n in names]
        without.append(f"{float(dispatch_without_7763_per_os(PER_OS, r)) * 100:.2f}%")
        lines.append(f"| {r} | {4 * r} | " + " | ".join(cells + pref + without) + " |")
    return "\n".join(lines)


if __name__ == "__main__":
    print(table())
