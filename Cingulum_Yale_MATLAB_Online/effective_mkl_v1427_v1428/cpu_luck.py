"""Chance that CPU luck alone makes the replicated dispatch NOT_PASS, by exact arithmetic.

A GitHub-hosted runner's CPU cannot be chosen. Each job lands on EPYC 7763 (probability p7), EPYC 9V45 (p9)
or an unapproved model (po = 1 - p7 - p9, refused before MATLAB), independently of every other job (an
assumption: the hosted pool is shared, so see the scenarios below). Per OS the dispatch is lucky enough when

  * the uninstrumented arm has a scored job (an approved replica among its n),
  * the query-only arm (kq replicas) and the verbose-only arm (kv replicas) each have a scored job, and
  * each of those two has a same-CPU-model baseline among the n uninstrumented replicas
    (score_replicas.py rules 3 and 4; a missing baseline is NO_SAME_CPU_BASELINE and NOT_PASS).

Both Ubuntu releases must be lucky, so the failure chance is 1 - lucky_per_os**2. Two scoring rules:

  "prefer"  the rule in score_replicas.py: the scored job of an arm is its lowest-numbered replica on EPYC 7763,
            else on 9V45 (a function of identity.txt only);
  "first"   the first 29 Nov rule: the lowest-numbered approved replica, whatever the model.

The uninstrumented replicas are shared by the two instrumented arms, so the sum runs over which approved models
the n plain replicas contain; given that, the two arms are independent. Only CPU luck is counted: no install
flake, no timeout, no word effect. test_cpu_luck.py checks the closed form against brute force over every CPU
assignment of small designs, through the real scoring functions.
"""
from fractions import Fraction as F

# Hosted-runner CPU mix of run 46266477832 (30 jobs, identity.txt of every job): 7763 11, 9V45 4, other 15.
THIS_RUN = (F(11, 30), F(4, 30))
SCENARIOS = {
    "this run (11/30, 4/30)": THIS_RUN,
    "earlier lanes (.60, .27)": (F(60, 100), F(27, 100)),     # custody of earlier MATLAB lanes
    "poor (.25, .10)": (F(25, 100), F(10, 100)),              # only 35% approved
}


def plain_pool(p7, p9, n):
    """P(the n plain replicas contain a 7763, a 9V45) for each (has7, has9)."""
    po = 1 - p7 - p9
    no7, no9, none = (1 - p7)**n, (1 - p9)**n, po**n
    return {(False, False): none, (True, False): no9 - none, (False, True): no7 - none,
            (True, True): 1 - no7 - no9 + none}


def arm_success(rule, p7, p9, k, pool):
    """P(an instrumented arm of k replicas has a scored job whose model is in the plain pool)."""
    has7, has9 = pool
    po = 1 - p7 - p9
    if rule == "prefer":
        return (1 - (1 - p7)**k if has7 else 0) + ((1 - p7)**k - po**k if has9 else 0)
    if rule == "first":
        any_approved = 1 - po**k
        return (p7 / (p7 + p9) * any_approved if has7 else 0) + (p9 / (p7 + p9) * any_approved if has9 else 0)
    raise ValueError(rule)


def lucky_per_os(rule, mix, n, kq, kv):
    p7, p9 = mix
    return sum(chance * arm_success(rule, p7, p9, kq, pool) * arm_success(rule, p7, p9, kv, pool)
               for pool, chance in plain_pool(p7, p9, n).items())


def luck_failure(rule, mix, n, kq, kv):
    """Chance that CPU luck alone gives NOT_PASS (either OS unlucky)."""
    return 1 - lucky_per_os(rule, mix, n, kq, kv)**2


DESIGNS = ((9, 3, 3), (9, 6, 6), (12, 9, 9), (15, 12, 12), (20, 12, 12), (24, 16, 16))


def table():
    names = list(SCENARIOS)
    lines = ["| plain / query / verbose per OS | jobs | rule | " + " | ".join(names) + " |",
             "|---|---|---|" + "---|" * len(names)]
    for n, kq, kv in DESIGNS:
        for rule in ("first", "prefer"):
            cells = [f"{float(luck_failure(rule, SCENARIOS[name], n, kq, kv)) * 100:.2f}%" for name in names]
            lines.append(f"| {n} / {kq} / {kv} | {2 * (n + kq + kv)} | {rule} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


if __name__ == "__main__":
    print(table())
