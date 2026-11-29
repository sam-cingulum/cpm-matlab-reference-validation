"""The preregistered replica scoring rule, on synthetic job trees."""
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

import arm_receipt as a
import score_replicas as sr
import test_arm_receipt as tar

VALIDATOR = tar.VALIDATOR

C7763 = "AMD EPYC 7763 64-Core Processor"
C9V45 = "AMD EPYC 9V45 96-Core Processor"
BAD = "AMD EPYC 9V74 96-Core Processor"
XEON = "Intel(R) Xeon(R) 6975P-C"


def identity_text(os_name, arm, replica, model, run="46300000000", head="a" * 40):
    return (f"run={run}\nattempt=1\nref=refs/heads/main\nhead={head}\njob=startup-only\nos={os_name}\n"
            f"arm={arm}\nreplica={replica}\nArchitecture:   x86_64\nModel name:   {model}\n")


class ScoringTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Scoring reads 30 jobs per call; shrink the kernel word counts (the dicts are shared
        # with arm_receipt and compare_arms) so the synthetic trees stay small.
        cls.saved = (dict(a.INPUTS), dict(a.OUTPUTS))
        a.INPUTS.update({k: 64 for k in a.INPUTS})
        a.OUTPUTS.update({"gemm": 64, "dot": 1, "qr-q": 64, "qr-r": 64, "chol": 64})

    @classmethod
    def tearDownClass(cls):
        a.INPUTS.update(cls.saved[0])
        a.OUTPUTS.update(cls.saved[1])

    def tree(self, root, models, ran=None):
        """models[(os, arm, replica)] -> CPU model. A job on an unapproved model only has
        identity.txt (the workflow refuses it before MATLAB); the others run in full."""
        fixture = tar.ReceiptTest("test_arms").fixture
        for os_name in sr.OSES:
            for arm in a.ARMS:
                for replica in range(1, sr.REPLICAS[arm] + 1):
                    model = models.get((os_name, arm, replica), C7763)
                    directory = root/f"{os_name}-{arm}-r{replica}"
                    directory.mkdir()
                    if sr.compare_arms.APPROVED_CPU.fullmatch(model) and (ran is None or (os_name, arm, replica) in ran):
                        job = fixture(directory, arm)
                        job.rename(directory/"job.log")
                    (directory/"identity.txt").write_text(identity_text(os_name, arm, replica, model))
        return root

    def score(self, models, **kwargs):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.tree(pathlib.Path(tmp), models, **kwargs)
            return sr.score(root, VALIDATOR)

    def scored(self, result, os_name):
        return {arm: result["os"][os_name]["arms"][arm]["scored_replica"] for arm in a.ARMS}

    def test_all_approved_scores_replica_one_and_records_the_rest(self):
        result = self.score({})
        for os_name in sr.OSES:
            self.assertEqual(self.scored(result, os_name), {arm: 1 for arm in a.ARMS})
            arms = result["os"][os_name]["arms"]
            self.assertEqual(arms["query-only"]["gate"], "QUERY_GATE_MATCH")
            self.assertEqual(arms["query-only"]["receipt"]["preflight"]["result"], "PREFLIGHT_ABI_OK")
            self.assertEqual(arms["verbose-only"]["receipt"]["preflight"], "NOT_APPLICABLE_NO_QUERY")
            self.assertEqual(arms["verbose-only"]["gate"], "VERBOSE_BACKUP_COMPLETE")
            self.assertEqual(arms["uninstrumented"]["gate"], "REPEAT_EXACT")
            self.assertEqual({k: v["verdict"] for k, v in result["os"][os_name]["side_effects"].items()},
                             {"query-only": "NO_OBSERVED_WORD_EFFECT", "verbose-only": "NO_OBSERVED_WORD_EFFECT"})
            self.assertEqual(result["os"][os_name]["side_effects"]["query-only"]["baseline_replica"], 1)
        table = result["replica_table"]
        self.assertEqual(len(table), 2 * (9 + 3 + 3))
        self.assertEqual(sr.JOBS, 30)
        self.assertEqual(sum(r["scored"] for r in table), 2 * 3)
        self.assertTrue(all(r["approved"] and r["matlab_ran"] for r in table))
        self.assertEqual(result["classification"], "DIAGNOSTIC_ONLY")

    def test_lowest_numbered_approved_replica_is_scored(self):
        models = {("ubuntu-22.04", "query-only", 1): BAD, ("ubuntu-22.04", "query-only", 2): XEON,
                  ("ubuntu-24.04", "uninstrumented", 1): C9V45,
                  ("ubuntu-24.04", "verbose-only", 1): BAD}
        result = self.score(models)
        self.assertEqual(self.scored(result, "ubuntu-22.04"), {"uninstrumented": 1, "query-only": 3, "verbose-only": 1})
        self.assertEqual(self.scored(result, "ubuntu-24.04"), {"uninstrumented": 1, "query-only": 1, "verbose-only": 2})
        rows = {(r["os"], r["arm"], r["replica"]): r for r in result["replica_table"]}
        self.assertEqual((rows["ubuntu-22.04", "query-only", 1]["approved"], rows["ubuntu-22.04", "query-only", 1]["matlab_ran"]),
                         (False, False))
        self.assertEqual(rows["ubuntu-22.04", "query-only", 2]["cpu_model"], XEON)
        self.assertEqual([r["replica"] for r in rows.values() if r["scored"] and r["os"] == "ubuntu-22.04" and r["arm"] == "query-only"], [3])
        # Unscored but approved replicas are still listed with their CPU.
        self.assertFalse(rows["ubuntu-22.04", "query-only", 3]["approved"] and not rows["ubuntu-22.04", "query-only", 3]["scored"])

    def test_no_approved_replica_means_no_scored_job(self):
        models = {("ubuntu-22.04", "query-only", r): BAD for r in (1, 2, 3)}
        result = self.score(models)
        arm = result["os"]["ubuntu-22.04"]["arms"]["query-only"]
        self.assertEqual((arm["scored_replica"], arm["gate"]), (None, "NO_APPROVED_CPU_JOB"))
        self.assertEqual(result["os"]["ubuntu-22.04"]["side_effects"]["query-only"]["verdict"], "NO_SCORED_JOB")
        self.assertEqual(result["os"]["ubuntu-22.04"]["arms"]["verbose-only"]["scored_replica"], 1)

    def test_a_failed_scored_job_is_not_replaced(self):
        # Replica 1 is approved but its MATLAB run produced nothing usable; replicas 2 and 3 are perfect.
        with tempfile.TemporaryDirectory() as tmp:
            root = self.tree(pathlib.Path(tmp), {})
            broken = root/"ubuntu-22.04-query-only-r1"
            (broken/"entry.txt").write_text("arm=query-only\n")
            result = sr.score(root, VALIDATOR)
            arm = result["os"]["ubuntu-22.04"]["arms"]["query-only"]
            self.assertEqual((arm["scored_replica"], arm["gate"]), (1, "RECEIPT_INCOMPLETE_OR_INVALID"))
            self.assertEqual(result["os"]["ubuntu-22.04"]["side_effects"]["query-only"]["verdict"], "NOT_COMPARABLE")
            # An outcome, good or bad, never moves the selection: it reads identity.txt alone.
            for path in broken.iterdir():
                if path.name != "identity.txt":
                    path.unlink()
            self.assertEqual(self.scored(sr.score(root, VALIDATOR), "ubuntu-22.04")["query-only"], 1)

    def test_baseline_has_the_same_cpu_model_as_the_instrument(self):
        models = {("ubuntu-22.04", "uninstrumented", 1): C7763, ("ubuntu-22.04", "query-only", 1): C9V45,
                  ("ubuntu-22.04", "uninstrumented", 2): C9V45, ("ubuntu-22.04", "verbose-only", 1): C7763}
        result = self.score(models)
        effects = result["os"]["ubuntu-22.04"]["side_effects"]
        self.assertEqual((effects["query-only"]["baseline_replica"], effects["query-only"]["cpu_model"]), (2, C9V45))
        self.assertEqual(effects["verbose-only"]["baseline_replica"], 1)
        self.assertEqual(effects["query-only"]["verdict"], "NO_OBSERVED_WORD_EFFECT")
        # No uninstrumented replica on the instrument's model at all.
        models = {("ubuntu-22.04", "query-only", 1): C9V45}
        models.update({("ubuntu-22.04", "uninstrumented", r): C7763 for r in range(1, 10)})
        effects = self.score(models)["os"]["ubuntu-22.04"]["side_effects"]
        self.assertEqual(effects["query-only"], {"verdict": "NO_SAME_CPU_BASELINE", "cpu_model": C9V45})
        self.assertEqual(effects["verbose-only"]["verdict"], "NO_OBSERVED_WORD_EFFECT")

    def test_word_effects_are_attributed_to_the_instrument(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.tree(pathlib.Path(tmp), {})
            for rep in (1, 2):
                (root/"ubuntu-24.04-query-only-r1"/f"dot-r{rep}.bin").write_bytes(bytes.fromhex("0000000000000080"))
            effects = sr.score(root, VALIDATOR)["os"]["ubuntu-24.04"]["side_effects"]
            self.assertEqual(effects["query-only"]["verdict"], "WORD_EFFECT_OBSERVED")
            self.assertEqual(effects["query-only"]["words_equal"]["dot"], [0, 1])
            self.assertEqual(effects["verbose-only"]["verdict"], "NO_OBSERVED_WORD_EFFECT")

    def drop(self, root, os_name, arm, replica):
        import shutil
        shutil.rmtree(root/f"{os_name}-{arm}-r{replica}")

    def test_a_missing_lower_replica_is_inconclusive_and_nothing_higher_is_scored(self):
        # The cherry-pick path: replica 1 (approved, maybe bad) vanishes and a good replica 2 must NOT take over.
        with tempfile.TemporaryDirectory() as tmp:
            root = self.tree(pathlib.Path(tmp), {})
            self.drop(root, "ubuntu-22.04", "query-only", 1)
            result = sr.score(root, VALIDATOR)
            arm = result["os"]["ubuntu-22.04"]["arms"]["query-only"]
            self.assertEqual(arm, {"scored_replica": None, "gate": sr.ABSENT})
            self.assertEqual(result["os"]["ubuntu-22.04"]["side_effects"]["query-only"]["verdict"], "NO_SCORED_JOB")
            row = [r for r in result["replica_table"] if (r["os"], r["arm"], r["replica"]) == ("ubuntu-22.04", "query-only", 1)][0]
            self.assertEqual(row, {"os": "ubuntu-22.04", "arm": "query-only", "replica": 1, "present": False})
            self.assertFalse(any(r["scored"] for r in result["replica_table"]
                                 if (r["os"], r["arm"]) == ("ubuntu-22.04", "query-only") and r["present"]))
            self.assertFalse(result["dispatch_complete"])
            self.assertEqual(result["overall_verdict"], "NOT_PASS")
            # The other arms and the other OS are scored as before.
            self.assertEqual(self.scored(result, "ubuntu-24.04"), {arm: 1 for arm in a.ARMS})
            self.assertEqual(result["os"]["ubuntu-22.04"]["arms"]["verbose-only"]["scored_replica"], 1)

    def test_a_gap_after_unapproved_replicas_is_inconclusive_not_no_approved(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.tree(pathlib.Path(tmp), {("ubuntu-22.04", "query-only", 1): BAD})
            self.drop(root, "ubuntu-22.04", "query-only", 2)
            arm = sr.score(root, VALIDATOR)["os"]["ubuntu-22.04"]["arms"]["query-only"]
            self.assertEqual(arm, {"scored_replica": None, "gate": sr.ABSENT})
        with tempfile.TemporaryDirectory() as tmp:  # replica 3 missing after two unapproved: replica 3 could have been approved
            root = self.tree(pathlib.Path(tmp), {("ubuntu-22.04", "query-only", r): BAD for r in (1, 2)})
            self.drop(root, "ubuntu-22.04", "query-only", 3)
            arm = sr.score(root, VALIDATOR)["os"]["ubuntu-22.04"]["arms"]["query-only"]
            self.assertEqual(arm, {"scored_replica": None, "gate": sr.ABSENT})

    def test_a_missing_higher_replica_does_not_move_the_score_but_blocks_overall_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.tree(pathlib.Path(tmp), {})
            self.drop(root, "ubuntu-24.04", "verbose-only", 3)
            result = sr.score(root, VALIDATOR)
            self.assertEqual(self.scored(result, "ubuntu-24.04")["verbose-only"], 1)
            self.assertFalse(result["dispatch_complete"])
            self.assertEqual(result["overall_verdict"], "NOT_PASS")

    def test_a_missing_baseline_replica_is_inconclusive(self):
        # Uninstrumented replica 1 is absent: replica 2 must not silently become the baseline.
        with tempfile.TemporaryDirectory() as tmp:
            root = self.tree(pathlib.Path(tmp), {})
            self.drop(root, "ubuntu-22.04", "uninstrumented", 1)
            result = sr.score(root, VALIDATOR)
            self.assertEqual(result["os"]["ubuntu-22.04"]["arms"]["uninstrumented"]["gate"], sr.ABSENT)
            effects = result["os"]["ubuntu-22.04"]["side_effects"]
            self.assertEqual(effects["query-only"], {"verdict": sr.ABSENT, "cpu_model": C7763})
            self.assertEqual(effects["verbose-only"]["verdict"], sr.ABSENT)
            self.assertFalse(result["side_effects_all_clear"])
            self.assertEqual(result["os"]["ubuntu-24.04"]["side_effects"]["query-only"]["baseline_replica"], 1)
        # A baseline gap after a matching replica 1 is irrelevant.
        with tempfile.TemporaryDirectory() as tmp:
            root = self.tree(pathlib.Path(tmp), {})
            self.drop(root, "ubuntu-22.04", "uninstrumented", 2)
            effects = sr.score(root, VALIDATOR)["os"]["ubuntu-22.04"]["side_effects"]
            self.assertEqual(effects["query-only"]["baseline_replica"], 1)

    def test_baseline_is_found_among_nine_uninstrumented_replicas(self):
        # Only uninstrumented replica 9 shares the instrument's CPU model: it is the baseline.
        models = {("ubuntu-22.04", "query-only", 1): C9V45}
        models.update({("ubuntu-22.04", "uninstrumented", r): C7763 for r in range(1, 9)})
        models[("ubuntu-22.04", "uninstrumented", 9)] = C9V45
        result = self.score(models)
        effects = result["os"]["ubuntu-22.04"]["side_effects"]
        self.assertEqual((effects["query-only"]["verdict"], effects["query-only"]["baseline_replica"]),
                         ("NO_OBSERVED_WORD_EFFECT", 9))
        self.assertEqual(result["overall_verdict"], "PASS")
        # With the lowest matching replica earlier, that one is used, not the last.
        models[("ubuntu-22.04", "uninstrumented", 5)] = C9V45
        self.assertEqual(self.score(models)["os"]["ubuntu-22.04"]["side_effects"]["query-only"]["baseline_replica"], 5)
        # No matching replica among all nine is NO_SAME_CPU_BASELINE and NOT_PASS.
        models = {("ubuntu-22.04", "query-only", 1): C9V45}
        models.update({("ubuntu-22.04", "uninstrumented", r): C7763 for r in range(1, 10)})
        result = self.score(models)
        self.assertEqual(result["os"]["ubuntu-22.04"]["side_effects"]["query-only"]["verdict"], "NO_SAME_CPU_BASELINE")
        self.assertEqual(result["overall_verdict"], "NOT_PASS")

    def test_a_gap_before_the_matching_baseline_replica_is_inconclusive(self):
        models = {("ubuntu-22.04", "query-only", 1): C9V45, ("ubuntu-22.04", "uninstrumented", 9): C9V45}
        with tempfile.TemporaryDirectory() as tmp:
            root = self.tree(pathlib.Path(tmp), models)
            self.drop(root, "ubuntu-22.04", "uninstrumented", 5)
            result = sr.score(root, VALIDATOR)
            self.assertEqual(result["os"]["ubuntu-22.04"]["side_effects"]["query-only"],
                             {"verdict": sr.ABSENT, "cpu_model": C9V45})
            self.assertEqual(result["overall_verdict"], "NOT_PASS")
        # A gap after the baseline replica does not matter for the comparison (but the dispatch is incomplete).
        with tempfile.TemporaryDirectory() as tmp:
            root = self.tree(pathlib.Path(tmp), {("ubuntu-22.04", "query-only", 1): C7763})
            self.drop(root, "ubuntu-22.04", "uninstrumented", 9)
            result = sr.score(root, VALIDATOR)
            self.assertEqual(result["os"]["ubuntu-22.04"]["side_effects"]["query-only"]["baseline_replica"], 1)
            self.assertFalse(result["dispatch_complete"])
            self.assertEqual(result["overall_verdict"], "NOT_PASS")

    def test_a_failed_scored_arm_is_not_pass_even_when_every_side_effect_is_clear(self):
        # The scored uninstrumented replica 1 sits on 9V45 and its receipt is broken; the instruments run on
        # 7763 and are compared with uninstrumented replica 2 (7763). All 30 jobs are present and every
        # side-effect verdict is clear, so only the "every scored arm gate passes" clause can say NOT_PASS.
        with tempfile.TemporaryDirectory() as tmp:
            root = self.tree(pathlib.Path(tmp), {("ubuntu-22.04", "uninstrumented", 1): C9V45})
            (root/"ubuntu-22.04-uninstrumented-r1"/"entry.txt").write_text("arm=uninstrumented\n")
            result = sr.score(root, VALIDATOR)
            arms = result["os"]["ubuntu-22.04"]["arms"]
            self.assertEqual(arms["uninstrumented"]["scored_replica"], 1)
            self.assertEqual(arms["uninstrumented"]["gate"], "RECEIPT_INCOMPLETE_OR_INVALID")
            effects = result["os"]["ubuntu-22.04"]["side_effects"]
            self.assertEqual({k: (v["verdict"], v["baseline_replica"]) for k, v in effects.items()},
                             {"query-only": ("NO_OBSERVED_WORD_EFFECT", 2), "verbose-only": ("NO_OBSERVED_WORD_EFFECT", 2)})
            self.assertTrue(result["dispatch_complete"])
            self.assertTrue(result["side_effects_all_clear"])
            self.assertEqual(result["overall_verdict"], "NOT_PASS")

    def test_dispatch_complete_needs_all_thirty_jobs(self):
        self.assertTrue(self.score({})["dispatch_complete"])
        for os_name, arm, replica in (("ubuntu-24.04", "uninstrumented", 9), ("ubuntu-22.04", "query-only", 3),
                                      ("ubuntu-24.04", "verbose-only", 3)):
            with tempfile.TemporaryDirectory() as tmp:
                root = self.tree(pathlib.Path(tmp), {})
                self.drop(root, os_name, arm, replica)
                result = sr.score(root, VALIDATOR)
                self.assertFalse(result["dispatch_complete"], (os_name, arm, replica))
                self.assertEqual(result["overall_verdict"], "NOT_PASS")

    def test_overall_verdict_passes_only_when_everything_passes(self):
        a_arms = a.ARMS
        result = self.score({})
        self.assertTrue(result["dispatch_complete"])
        self.assertEqual(result["overall_verdict"], "PASS")
        self.assertTrue(result["side_effects_all_clear"])
        # Any arm without an approved CPU, a failed scored receipt or a word effect is not a pass.
        result = self.score({("ubuntu-22.04", "query-only", r): BAD for r in (1, 2, 3)})
        self.assertTrue(result["dispatch_complete"])
        self.assertEqual(result["os"]["ubuntu-22.04"]["arms"]["query-only"]["gate"], "NO_APPROVED_CPU_JOB")
        self.assertEqual(result["overall_verdict"], "NOT_PASS")
        with tempfile.TemporaryDirectory() as tmp:
            root = self.tree(pathlib.Path(tmp), {})
            (root/"ubuntu-24.04-uninstrumented-r1"/"entry.txt").write_text("arm=uninstrumented\n")
            result = sr.score(root, VALIDATOR)
            self.assertTrue(result["dispatch_complete"])
            self.assertEqual(result["overall_verdict"], "NOT_PASS")
        with tempfile.TemporaryDirectory() as tmp:
            root = self.tree(pathlib.Path(tmp), {})
            for rep in (1, 2):
                (root/"ubuntu-24.04-query-only-r1"/f"dot-r{rep}.bin").write_bytes(bytes.fromhex("0000000000000080"))
            result = sr.score(root, VALIDATOR)
            self.assertFalse(result["side_effects_all_clear"])
            # Zero tolerance: every arm gate passes, yet an observed word effect is not a pass.
            self.assertEqual(result["os"]["ubuntu-24.04"]["side_effects"]["query-only"]["verdict"], "WORD_EFFECT_OBSERVED")
            self.assertTrue(all(result["os"][o]["arms"][a]["gate"] == sr.PASSING_GATES[a] for o in sr.OSES for a in a_arms))
            self.assertEqual(result["overall_verdict"], "NOT_PASS")
        # An unmeasured side effect (no uninstrumented replica on the instrument's CPU model) is not a pass either.
        models = {("ubuntu-22.04", "query-only", 1): C9V45}
        models.update({("ubuntu-22.04", "uninstrumented", r): C7763 for r in range(1, 10)})
        result = self.score(models)
        self.assertTrue(result["dispatch_complete"])
        self.assertEqual(result["os"]["ubuntu-22.04"]["side_effects"]["query-only"]["verdict"], "NO_SAME_CPU_BASELINE")
        self.assertTrue(all(result["os"][o]["arms"][a]["gate"] == sr.PASSING_GATES[a] for o in sr.OSES for a in a_arms))
        self.assertFalse(result["side_effects_all_clear"])
        self.assertEqual(result["overall_verdict"], "NOT_PASS")

    def test_refusals(self):
        def mutate(edit):
            with tempfile.TemporaryDirectory() as tmp:
                root = self.tree(pathlib.Path(tmp), {})
                edit(root)
                with self.assertRaises(ValueError):
                    sr.score(root, VALIDATOR)
        import shutil
        mutate(lambda r: shutil.copytree(r/"ubuntu-22.04-query-only-r1", r/"duplicate"))
        mutate(lambda r: (r/"ubuntu-22.04-query-only-r1"/"identity.txt").write_text(
            identity_text("ubuntu-22.04", "query-only", 1, C7763, run="46300000001")))
        mutate(lambda r: (r/"ubuntu-22.04-query-only-r1"/"identity.txt").write_text(
            identity_text("ubuntu-22.04", "query-only", 1, C7763, head="b" * 40)))
        mutate(lambda r: (r/"ubuntu-22.04-query-only-r1"/"identity.txt").write_text(
            identity_text("ubuntu-22.04", "query-only", 4, C7763)))
        mutate(lambda r: (r/"ubuntu-22.04-query-only-r1"/"identity.txt").write_text(
            identity_text("ubuntu-22.04", "query-only", 0, C7763)))
        mutate(lambda r: (r/"ubuntu-22.04-query-only-r1"/"identity.txt").write_text(
            identity_text("ubuntu-22.04", "query-only", 9, C7763)))
        mutate(lambda r: (r/"ubuntu-22.04-uninstrumented-r1"/"identity.txt").write_text(
            identity_text("ubuntu-22.04", "uninstrumented", 10, C7763)))
        mutate(lambda r: (r/"ubuntu-22.04-query-only-r1"/"identity.txt").write_text(
            identity_text("ubuntu-22.04", "query-only", 1, C7763 + " ")))
        mutate(lambda r: (r/"ubuntu-22.04-query-only-r1"/"identity.txt").write_text(
            identity_text("ubuntu-20.04", "query-only", 1, C7763)))
        mutate(lambda r: (r/"ubuntu-22.04-query-only-r1"/"identity.txt").write_text(
            identity_text("ubuntu-22.04", "other-arm", 1, C7763)))
        mutate(lambda r: (r/"ubuntu-22.04-query-only-r1"/"identity.txt").unlink())
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(ValueError):
            sr.score(pathlib.Path(tmp), VALIDATOR)

    def test_cpu_model_is_judged_exactly(self):
        for model, approved in ((C7763, True), (C9V45, True), ("AMD EPYC 7763", True), ("AMD EPYC 7763 64-Core Processor", True),
                                ("AMD EPYC 7763x", False), ("AMD EPYC 9V74 96-Core Processor", False),
                                ("AMD EPYC 77630", False), ("AMD EPYC 7763 64-Core Processor; Intel", False),
                                ("Intel(R) Xeon(R) 6975P-C", False), ("amd epyc 7763", False)):
            with self.subTest(model=model):
                self.assertEqual(sr.compare_arms.APPROVED_CPU.fullmatch(model) is not None, approved)

    def test_cli_writes_deterministic_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.tree(pathlib.Path(tmp)/"jobs" if (pathlib.Path(tmp)/"jobs").mkdir() is None else None, {})
            target = pathlib.Path(tmp)/"scoring.json"
            here = pathlib.Path(__file__).resolve().parent
            for options in ([], ["-O"]):
                run = subprocess.run([sys.executable, "-B", *options, str(here/"score_replicas.py"), str(root), "--write", str(target)],
                                     capture_output=True, text=True, cwd=here)
                # The CLI uses the real pinned build, which the synthetic fixtures cannot meet (their
                # qualified summaries then claim too much, so the query receipt is invalid); it must
                # still write a complete, parseable scoring.
                self.assertEqual(run.returncode, 0, run.stderr)
                first = target.read_bytes()
                parsed = json.loads(first)
                self.assertEqual(parsed["replicas"], {"uninstrumented": 9, "query-only": 3, "verbose-only": 3})
                self.assertTrue(parsed["dispatch_complete"])
                self.assertEqual(parsed["overall_verdict"], "NOT_PASS")
                self.assertEqual(self.scored(parsed, "ubuntu-22.04"), {arm: 1 for arm in a.ARMS})
                self.assertEqual(parsed["os"]["ubuntu-22.04"]["arms"]["query-only"]["gate"], "RECEIPT_INCOMPLETE_OR_INVALID")
                run = subprocess.run([sys.executable, "-B", *options, str(here/"score_replicas.py"), str(root), "--write", str(target)],
                                     capture_output=True, text=True, cwd=here)
                self.assertEqual(target.read_bytes(), first)
            bad = subprocess.run([sys.executable, "-B", str(here/"score_replicas.py"), str(pathlib.Path(tmp)/"empty"), "--write", str(target)],
                                 capture_output=True, text=True, cwd=here)
            self.assertNotEqual(bad.returncode, 0)
            self.assertIn("UNSCORED", bad.stderr)


if __name__ == "__main__":
    unittest.main()
