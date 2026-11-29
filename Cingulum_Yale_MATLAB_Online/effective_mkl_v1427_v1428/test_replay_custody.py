"""Read-only replay of genuine dispatch 46266477832 through this suite's receipt and scorer.

A CODE test, never a verdict on that run: run 46266477832 stays NOT_PASS under the rule that was in force
(Sam's ruling 29 Nov 2026) and its custody and scoring.json are never touched or rewritten. This only
shows what the fixed receipt code does with the real artifacts, and so that no second stale check hides
behind the first one (arm_gate returns at the first failing clause).

Set CPM_REPLAY_EXTRACTED to the custody's extracted/ directory (30 job directories, each with the
authenticated job.log). Without it the test is skipped, since the artifacts are 8 MB of binary words per job.
Nothing is written there: the test lists the tree (name, size, mtime) before and after and requires it equal.
"""
import os
import pathlib
import unittest

import arm_receipt
import score_replicas

EXTRACTED = os.environ.get("CPM_REPLAY_EXTRACTED")
EXPECTED_GATES = {"uninstrumented": "REPEAT_EXACT", "query-only": "QUERY_GATE_MATCH",
                  "verbose-only": "VERBOSE_BACKUP_COMPLETE"}
# The jobs the preregistered rule scored in that run: (os, arm) -> replica.
SCORED = {("ubuntu-22.04", "uninstrumented"): 2, ("ubuntu-22.04", "query-only"): 1, ("ubuntu-22.04", "verbose-only"): 1,
          ("ubuntu-24.04", "uninstrumented"): 1, ("ubuntu-24.04", "query-only"): 2, ("ubuntu-24.04", "verbose-only"): 1}


def listing(root):
    return sorted((str(p.relative_to(root)), p.stat().st_size, p.stat().st_mtime_ns)
                  for p in pathlib.Path(root).rglob("*") if p.is_file())


@unittest.skipUnless(EXTRACTED, "CPM_REPLAY_EXTRACTED not set (genuine run 46266477832 custody)")
class ReplayTest(unittest.TestCase):
    def test_every_matlab_job_and_the_six_scored_arm_gates(self):
        root = pathlib.Path(EXTRACTED)
        before = listing(root)
        jobs = score_replicas.load_jobs(root)
        ran = {key: value for key, value in jobs.items() if (value[0]/"entry.txt").is_file()}
        self.assertEqual(len(ran), 15)       # the 15 jobs on an approved CPU; the other 15 refused before MATLAB
        for (os_name, arm, number), (directory, fields) in sorted(ran.items()):
            r = score_replicas.job_receipt(directory, arm, None)
            label = (os_name, arm, number)
            self.assertEqual(r["status"], "EXACT_REPEAT_DIAGNOSTIC", label)
            self.assertEqual(r["strict_startup"], "STRICT_CONTROLS_MATCH", label)
            for block in r["stages"].values():
                self.assertEqual(block["controls"]["MKL_NUM_THREADS"], {"initial": ["1"], "current": "<empty>"}, label)
        result = score_replicas.score(root)
        for os_name in score_replicas.OSES:
            for arm in arm_receipt.ARMS:
                report = result["os"][os_name]["arms"][arm]
                self.assertEqual(report["scored_replica"], SCORED[os_name, arm])
                self.assertEqual(report["gate"], EXPECTED_GATES[arm], (os_name, arm))
        self.assertEqual(listing(root), before)    # read-only


if __name__ == "__main__":
    unittest.main()
