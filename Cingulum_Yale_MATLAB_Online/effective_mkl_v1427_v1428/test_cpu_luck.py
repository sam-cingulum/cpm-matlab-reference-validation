"""cpu_luck.py against brute force through the real scoring functions, and the chosen design's numbers."""
import itertools
import unittest
from fractions import Fraction as F

import cpu_luck as luck
import score_replicas as sr

C7763 = "AMD EPYC 7763 64-Core Processor"
C9V45 = "AMD EPYC 9V45 96-Core Processor"
OTHER = "AMD EPYC 9V74 80-Core Processor"
MODELS = {"7": C7763, "9": C9V45, "o": OTHER}


def job(model):
    return (None, {"cpu_model": model, "cpu_approved": sr.compare_arms.APPROVED_CPU.fullmatch(model) is not None})


def first_rule(jobs, arm, count):
    """The 29 Nov rule, as a reference: the lowest-numbered approved replica."""
    for n in range(1, count + 1):
        if jobs[("os", arm, n)][1]["cpu_approved"]:
            return n
    return None


def lucky(rule, assignment, n, kq, kv):
    """One OS, from the real scorer's selection functions (prefer) or the reference (first)."""
    jobs = {}
    for arm, count, models in (("uninstrumented", n, assignment[0]), ("query-only", kq, assignment[1]),
                               ("verbose-only", kv, assignment[2])):
        for number, code in enumerate(models, 1):
            jobs[("os", arm, number)] = job(MODELS[code])
    saved = dict(sr.REPLICAS)
    sr.REPLICAS.update({"uninstrumented": n, "query-only": kq, "verbose-only": kv})
    try:
        for arm in ("uninstrumented", "query-only", "verbose-only"):
            if rule == "prefer":
                number, why = sr.scored_replica(jobs, "os", arm)
            else:
                number, why = first_rule(jobs, arm, sr.REPLICAS[arm]), None
            if number is None:
                return False
            if arm != "uninstrumented":
                baseline, why = sr.baseline_replica(jobs, "os", jobs[("os", arm, number)][1]["cpu_model"])
                if baseline is None:
                    return False
        return True
    finally:
        sr.REPLICAS.clear()
        sr.REPLICAS.update(saved)


def brute_force(rule, mix, n, kq, kv):
    p7, p9 = mix
    prob = {"7": p7, "9": p9, "o": 1 - p7 - p9}
    total = F(0)
    for plain in itertools.product("79o", repeat=n):
        for query in itertools.product("79o", repeat=kq):
            for verbose in itertools.product("79o", repeat=kv):
                if lucky(rule, (plain, query, verbose), n, kq, kv):
                    chance = F(1)
                    for code in (*plain, *query, *verbose):
                        chance *= prob[code]
                    total += chance
    return total


class CpuLuckTest(unittest.TestCase):
    def test_closed_form_equals_brute_force_over_every_cpu_assignment(self):
        mixes = (F(11, 30), F(4, 30)), (F(1, 2), F(1, 4)), (F(1, 10), F(1, 5))
        for rule in ("prefer", "first"):
            for design in ((1, 1, 1), (2, 1, 2), (3, 2, 2), (2, 3, 2), (4, 2, 1)):
                for mix in mixes:
                    with self.subTest(rule=rule, design=design, mix=mix):
                        self.assertEqual(luck.lucky_per_os(rule, mix, *design), brute_force(rule, mix, *design))

    def test_chosen_design_is_the_scorers_and_meets_the_target(self):
        design = tuple(sr.REPLICAS[arm] for arm in sr.ARMS)
        self.assertEqual(design, (15, 12, 12))
        self.assertEqual(sr.JOBS, 78)
        # Under 5% from CPU luck at the mix of run 46266477832 (the lead's target); under 1% in fact.
        failure = luck.luck_failure("prefer", luck.THIS_RUN, *design)
        self.assertLess(failure, F(1, 100))
        self.assertLess(luck.luck_failure("prefer", luck.SCENARIOS["earlier lanes (.60, .27)"], *design), F(1, 1000))
        self.assertLess(luck.luck_failure("prefer", luck.SCENARIOS["poor (.25, .10)"], *design), F(8, 100))
        # What the first design had: more likely than not to be NOT_PASS from CPU luck alone.
        self.assertGreater(luck.luck_failure("first", luck.THIS_RUN, 9, 3, 3), F(1, 2))
        # The new rule is never worse than the old one on the same design.
        for design in luck.DESIGNS:
            for mix in luck.SCENARIOS.values():
                self.assertLessEqual(luck.luck_failure("prefer", mix, *design), luck.luck_failure("first", mix, *design))

    def test_table_prints(self):
        text = luck.table()
        self.assertIn("| 15 / 12 / 12 | 78 | prefer |", text)


if __name__ == "__main__":
    unittest.main()
