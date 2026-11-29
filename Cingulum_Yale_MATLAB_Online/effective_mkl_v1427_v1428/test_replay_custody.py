"""Read-only replay of genuine dispatch 46266477832 through this suite's receipt and arm gates.

A CODE test, never a verdict on that run: run 46266477832 stays NOT_PASS (Sam, 30 Nov 2026: no re-scoring)
and its custody and scoring.json are never touched or rewritten. This only shows what the fixed receipt and
arm_gate code do with each of the 15 real MATLAB jobs, so that no second stale check hides behind the first
one (arm_gate returns at the first failing clause). It does not score: which replica is scored is a
selection rule, and that rule changed after the run.

Set CPM_REPLAY_EXTRACTED to the custody's extracted/ directory (30 job directories, each with the
authenticated job.log). Without it the test is skipped, since the artifacts are 8 MB of binary words per job.
Nothing is written there: the test lists the tree (name, size, mtime) before and after and requires it equal.
"""
import os
import pathlib
import unittest

import score_replicas

EXTRACTED = os.environ.get("CPM_REPLAY_EXTRACTED")
EXPECTED_GATES = {"uninstrumented": "REPEAT_EXACT", "query-only": "QUERY_GATE_MATCH",
                  "verbose-only": "VERBOSE_BACKUP_COMPLETE"}


def listing(root):
    return sorted((str(p.relative_to(root)), p.stat().st_size, p.stat().st_mtime_ns)
                  for p in pathlib.Path(root).rglob("*") if p.is_file())


@unittest.skipUnless(EXTRACTED, "CPM_REPLAY_EXTRACTED not set (genuine run 46266477832 custody)")
class ReplayTest(unittest.TestCase):
    def test_every_matlab_job_receipt_and_arm_gate(self):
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
            # The gate of every one of them, not only of the jobs that run scored (that rule is not this code's).
            self.assertEqual(score_replicas.arm_gate(arm, r), EXPECTED_GATES[arm], label)
            for block in r["stages"].values():
                self.assertEqual(block["controls"]["MKL_NUM_THREADS"], {"initial": ["1"], "current": "<empty>"}, label)
        self.assertEqual(listing(root), before)    # read-only


if __name__ == "__main__":
    unittest.main()
