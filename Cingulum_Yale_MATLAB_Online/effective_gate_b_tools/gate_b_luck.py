"""Chance that CPU luck alone leaves a gate B workflow without a scored job, by exact arithmetic.

A GitHub-hosted runner's CPU cannot be chosen. Each job lands on EPYC 7763 (probability p7), EPYC 9V45 (p9) or an
unapproved model (refused before MATLAB), independently of every other job (an assumption: the hosted pool is
shared, so scenarios follow). A gate B workflow runs `replicas` jobs on each of the two Ubuntu releases and is
scored per (workflow, OS): the lowest-numbered replica on EPYC 7763, else on 9V45, whatever its outcome. An
(workflow, OS) cell has no scored job exactly when all its replicas are unapproved. A workflow is unlucky when
either of its two cells is; the dispatch (two workflows) is unlucky when any of the four cells is.

Only CPU luck is counted: no install flake, no timeout, no refusal by the gate itself.
The mixes are from the custody of the two step (b) runs (identity.txt of every job).
"""
from fractions import Fraction as F

MIXES = {
    "run 46266477832 (11/30, 4/30)": (F(11, 30), F(4, 30)),
    "run 46316546091 (22/78, 13/78)": (F(22, 78), F(13, 78)),
    "poor (.25, .10)": (F(25, 100), F(10, 100)),
}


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


def table(replica_options=(1, 4, 6, 8, 10, 12)):
    names = list(MIXES)
    lines = ["| replicas per OS | jobs (2 workflows) | " + " | ".join(f"unlucky dispatch, {n}" for n in names)
             + " | " + " | ".join(f"7763 in a cell, {n}" for n in names) + " |",
             "|---|---|" + "---|" * (2 * len(names))]
    for r in replica_options:
        cells = [f"{float(dispatch_unlucky(MIXES[n], r)) * 100:.2f}%" for n in names]
        pref = [f"{float(cell_prefers_7763(MIXES[n], r)) * 100:.1f}%" for n in names]
        lines.append(f"| {r} | {4 * r} | " + " | ".join(cells) + " | " + " | ".join(pref) + " |")
    return "\n".join(lines)


if __name__ == "__main__":
    print(table())
