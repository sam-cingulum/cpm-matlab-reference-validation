"""The preregistered replica scoring rule (15 plain + 12 + 12 replicas per OS, 7763 preferred), on synthetic job trees."""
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


def only(os_name, arm, model, count=None):
    """models for every replica of (os, arm) on one CPU model."""
    return {(os_name, arm, r): model for r in range(1, (count or sr.REPLICAS[arm]) + 1)}


class ScoringTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Scoring reads 78 jobs per call; shrink the kernel word counts (the dicts are shared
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
        self.assertEqual(len(table), 2 * (15 + 12 + 12))
        self.assertEqual(sr.JOBS, 78)
        self.assertEqual(sr.REPLICAS, {"uninstrumented": 15, "query-only": 12, "verbose-only": 12})
        self.assertEqual(sum(r["scored"] for r in table), 2 * 3)
        self.assertTrue(all(r["approved"] and r["matlab_ran"] for r in table))
        self.assertEqual(result["classification"], "DIAGNOSTIC_ONLY")

    def test_lowest_numbered_replica_on_the_preferred_model_is_scored(self):
        models = {("ubuntu-22.04", "query-only", 1): BAD, ("ubuntu-22.04", "query-only", 2): XEON,
                  ("ubuntu-24.04", "uninstrumented", 1): C9V45,
                  ("ubuntu-24.04", "verbose-only", 1): BAD}
        result = self.score(models)
        self.assertEqual(self.scored(result, "ubuntu-22.04"), {"uninstrumented": 1, "query-only": 3, "verbose-only": 1})
        # 9V45 is approved but 7763 is preferred: the 7763 job at replica 2 is scored, not the 9V45 at 1.
        self.assertEqual(self.scored(result, "ubuntu-24.04"), {"uninstrumented": 2, "query-only": 1, "verbose-only": 2})
        rows = {(r["os"], r["arm"], r["replica"]): r for r in result["replica_table"]}
        self.assertEqual((rows["ubuntu-22.04", "query-only", 1]["approved"], rows["ubuntu-22.04", "query-only", 1]["matlab_ran"]),
                         (False, False))
        self.assertEqual(rows["ubuntu-22.04", "query-only", 2]["cpu_model"], XEON)
        self.assertEqual([r["replica"] for r in rows.values() if r["scored"] and r["os"] == "ubuntu-22.04" and r["arm"] == "query-only"], [3])
        # The unscored 9V45 replica is still listed, approved and having run MATLAB.
        row = rows["ubuntu-24.04", "uninstrumented", 1]
        self.assertEqual((row["cpu_model"], row["approved"], row["scored"], row["matlab_ran"]), (C9V45, True, False, True))

    def test_preference_is_7763_then_9v45_and_reads_identity_only(self):
        for models, expected in (
                # 7763 anywhere beats an earlier 9V45.
                ({**only("ubuntu-22.04", "query-only", C9V45, 11), ("ubuntu-22.04", "query-only", 12): C7763}, 12),
                ({("ubuntu-22.04", "query-only", 1): C9V45, ("ubuntu-22.04", "query-only", 2): BAD}, 3),
                # No 7763 at all: the lowest 9V45.
                ({**only("ubuntu-22.04", "query-only", XEON), ("ubuntu-22.04", "query-only", 7): C9V45,
                  ("ubuntu-22.04", "query-only", 9): C9V45}, 7),
                ({**only("ubuntu-22.04", "query-only", C9V45)}, 1)):
            with self.subTest(expected=expected):
                result = self.score(models)
                self.assertEqual(self.scored(result, "ubuntu-22.04")["query-only"], expected)
                self.assertEqual(self.scored(result, "ubuntu-24.04")["query-only"], 1)
        # A preferred-family job that failed is still the scored one.
        with tempfile.TemporaryDirectory() as tmp:
            root = self.tree(pathlib.Path(tmp), {("ubuntu-22.04", "query-only", 1): C9V45})
            (root/"ubuntu-22.04-query-only-r2"/"entry.txt").write_text("arm=query-only\n")
            arm = sr.score(root, VALIDATOR)["os"]["ubuntu-22.04"]["arms"]["query-only"]
            self.assertEqual((arm["scored_replica"], arm["cpu_model"], arm["gate"]), (2, C7763, "RECEIPT_INCOMPLETE_OR_INVALID"))
        self.assertEqual((sr.cpu_family(C7763), sr.cpu_family(C9V45), sr.cpu_family(BAD), sr.cpu_family(XEON)),
                         ("7763", "9V45", None, None))
        self.assertEqual(sr.PREFERENCE, ("7763", "9V45"))

    def test_no_approved_replica_means_no_scored_job(self):
        models = only("ubuntu-22.04", "query-only", BAD)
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
        # query-only has only 9V45 replicas; verbose-only has 7763. The plain replicas: 1 is 7763, 2 is 9V45.
        models = {**only("ubuntu-22.04", "query-only", C9V45),
                  ("ubuntu-22.04", "uninstrumented", 1): C7763, ("ubuntu-22.04", "uninstrumented", 2): C9V45}
        result = self.score(models)
        effects = result["os"]["ubuntu-22.04"]["side_effects"]
        self.assertEqual((effects["query-only"]["baseline_replica"], effects["query-only"]["cpu_model"]), (2, C9V45))
        self.assertEqual(effects["verbose-only"]["baseline_replica"], 1)
        self.assertEqual(effects["query-only"]["verdict"], "NO_OBSERVED_WORD_EFFECT")
        # With 7763 preferred, a 7763 instrument job is judged against the scored uninstrumented job itself.
        self.assertEqual(result["os"]["ubuntu-22.04"]["arms"]["uninstrumented"]["scored_replica"], 1)
        # No uninstrumented replica on the instrument's model at all.
        models = {**only("ubuntu-22.04", "query-only", C9V45), **only("ubuntu-22.04", "uninstrumented", C7763)}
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
        # An earlier 9V45 does not settle it: the absent replica could have been the preferred 7763.
        with tempfile.TemporaryDirectory() as tmp:
            root = self.tree(pathlib.Path(tmp), {("ubuntu-22.04", "query-only", 1): C9V45})
            self.drop(root, "ubuntu-22.04", "query-only", 2)
            arm = sr.score(root, VALIDATOR)["os"]["ubuntu-22.04"]["arms"]["query-only"]
            self.assertEqual(arm, {"scored_replica": None, "gate": sr.ABSENT})
        # A gap after the preferred job is found changes nothing.
        with tempfile.TemporaryDirectory() as tmp:
            root = self.tree(pathlib.Path(tmp), {("ubuntu-22.04", "query-only", 1): C9V45})
            self.drop(root, "ubuntu-22.04", "query-only", 3)
            arm = sr.score(root, VALIDATOR)["os"]["ubuntu-22.04"]["arms"]["query-only"]
            self.assertEqual(arm["scored_replica"], 2)
        # No 7763 at all, every replica present: the 9V45 is scored; with a gap anywhere it is not.
        with tempfile.TemporaryDirectory() as tmp:
            root = self.tree(pathlib.Path(tmp), only("ubuntu-22.04", "query-only", C9V45))
            self.drop(root, "ubuntu-22.04", "query-only", 12)
            arm = sr.score(root, VALIDATOR)["os"]["ubuntu-22.04"]["arms"]["query-only"]
            self.assertEqual(arm, {"scored_replica": None, "gate": sr.ABSENT})

    def test_a_missing_higher_replica_does_not_move_the_score_but_blocks_overall_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.tree(pathlib.Path(tmp), {})
            self.drop(root, "ubuntu-24.04", "verbose-only", 12)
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

    def test_baseline_is_found_among_fifteen_uninstrumented_replicas(self):
        # Only uninstrumented replica 15 shares the instrument's CPU model: it is the baseline.
        models = {**only("ubuntu-22.04", "query-only", C9V45)}
        models.update({("ubuntu-22.04", "uninstrumented", r): C7763 for r in range(1, 15)})
        models[("ubuntu-22.04", "uninstrumented", 15)] = C9V45
        result = self.score(models)
        effects = result["os"]["ubuntu-22.04"]["side_effects"]
        self.assertEqual((effects["query-only"]["verdict"], effects["query-only"]["baseline_replica"]),
                         ("NO_OBSERVED_WORD_EFFECT", 15))
        self.assertEqual(result["overall_verdict"], "PASS")
        # With the lowest matching replica earlier, that one is used, not the last.
        models[("ubuntu-22.04", "uninstrumented", 5)] = C9V45
        self.assertEqual(self.score(models)["os"]["ubuntu-22.04"]["side_effects"]["query-only"]["baseline_replica"], 5)
        # No matching replica among all fifteen is NO_SAME_CPU_BASELINE and NOT_PASS.
        models = {**only("ubuntu-22.04", "query-only", C9V45), **only("ubuntu-22.04", "uninstrumented", C7763)}
        result = self.score(models)
        self.assertEqual(result["os"]["ubuntu-22.04"]["side_effects"]["query-only"]["verdict"], "NO_SAME_CPU_BASELINE")
        self.assertEqual(result["overall_verdict"], "NOT_PASS")

    def test_a_gap_before_the_matching_baseline_replica_is_inconclusive(self):
        models = {**only("ubuntu-22.04", "query-only", C9V45), ("ubuntu-22.04", "uninstrumented", 15): C9V45}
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
            self.drop(root, "ubuntu-22.04", "uninstrumented", 15)
            result = sr.score(root, VALIDATOR)
            self.assertEqual(result["os"]["ubuntu-22.04"]["side_effects"]["query-only"]["baseline_replica"], 1)
            self.assertFalse(result["dispatch_complete"])
            self.assertEqual(result["overall_verdict"], "NOT_PASS")

    def test_a_failed_scored_arm_is_not_pass_even_when_every_side_effect_is_clear(self):
        # The instruments of 22.04 only ran on 9V45 and are compared with plain replica 2 (9V45). The scored plain
        # replica is 1 (7763, the preferred model) and its receipt is broken. All 78 jobs are present and every
        # side-effect verdict is clear, so only the "every scored arm gate passes" clause can say NOT_PASS.
        models = {**only("ubuntu-22.04", "query-only", C9V45), **only("ubuntu-22.04", "verbose-only", C9V45),
                  ("ubuntu-22.04", "uninstrumented", 2): C9V45}
        with tempfile.TemporaryDirectory() as tmp:
            root = self.tree(pathlib.Path(tmp), models)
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

    def test_dispatch_complete_needs_all_78_jobs(self):
        self.assertTrue(self.score({})["dispatch_complete"])
        for os_name, arm, replica in (("ubuntu-24.04", "uninstrumented", 15), ("ubuntu-22.04", "query-only", 12),
                                      ("ubuntu-24.04", "verbose-only", 12)):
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
        result = self.score(only("ubuntu-22.04", "query-only", BAD))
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
        models = {**only("ubuntu-22.04", "query-only", C9V45), **only("ubuntu-22.04", "uninstrumented", C7763)}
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
            identity_text("ubuntu-22.04", "query-only", 13, C7763)))
        mutate(lambda r: (r/"ubuntu-22.04-query-only-r1"/"identity.txt").write_text(
            identity_text("ubuntu-22.04", "query-only", 0, C7763)))
        mutate(lambda r: (r/"ubuntu-22.04-query-only-r1"/"identity.txt").write_text(
            identity_text("ubuntu-22.04", "verbose-only", 15, C7763)))
        mutate(lambda r: (r/"ubuntu-22.04-uninstrumented-r1"/"identity.txt").write_text(
            identity_text("ubuntu-22.04", "uninstrumented", 16, C7763)))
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
                self.assertEqual(parsed["replicas"], {"uninstrumented": 15, "query-only": 12, "verbose-only": 12})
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

    def passing_receipts(self, tmp):
        """A genuine passing receipt per arm, built by the real receipt code from the synthetic job."""
        fixture = tar.ReceiptTest("test_arms").fixture
        receipts = {}
        for arm in a.ARMS:
            directory = pathlib.Path(tmp)/arm
            directory.mkdir()
            fixture(directory, arm).rename(directory/"job.log")
            receipts[arm] = sr.job_receipt(directory, arm, VALIDATOR)
        return receipts

    def test_arm_gate_branches(self):
        """Every clause of arm_gate, one field flipped at a time from a passing receipt, exact gate string each time."""
        def flipped(receipt, **changes):
            copy = json.loads(json.dumps(receipt))
            for key, value in changes.items():
                if key.startswith("job_log."):
                    copy["job_log"][key.split(".", 1)[1]] = value
                else:
                    copy[key] = value
            return copy

        with tempfile.TemporaryDirectory() as tmp:
            receipts = self.passing_receipts(tmp)
        uninstrumented, query, verbose = (receipts[arm] for arm in ("uninstrumented", "query-only", "verbose-only"))
        # The unflipped receipts pass, each with its own gate.
        self.assertEqual({arm: sr.arm_gate(arm, receipts[arm]) for arm in a.ARMS},
                         {"uninstrumented": "REPEAT_EXACT", "query-only": "QUERY_GATE_MATCH", "verbose-only": "VERBOSE_BACKUP_COMPLETE"})
        self.assertEqual(sr.PASSING_GATES, {"uninstrumented": "REPEAT_EXACT", "query-only": "QUERY_GATE_MATCH",
                                            "verbose-only": "VERBOSE_BACKUP_COMPLETE"})
        for arm in a.ARMS:
            base = receipts[arm]
            # Receipt status: anything but the exact-repeat diagnostic names itself, first.
            for status in ("INCOMPLETE_OR_INVALID", "REPEAT_MISMATCH", "EXACT_REPEAT_DIAGNOSTIC_X"):
                self.assertEqual(sr.arm_gate(arm, flipped(base, status=status)), "RECEIPT_" + status, (arm, status))
            # Startup controls: any value but a match fails, in every arm.
            for value in ("STRICT_CONTROLS_FAIL", "", None):
                self.assertEqual(sr.arm_gate(arm, flipped(base, strict_startup=value)), "STARTUP_CONTROLS_FAIL", (arm, value))
            # Order: the receipt status wins over the startup controls.
            self.assertEqual(sr.arm_gate(arm, flipped(base, status="INCOMPLETE_OR_INVALID", strict_startup="X")),
                             "RECEIPT_INCOMPLETE_OR_INVALID")
        # query-only: provider qualified, then the effective profile.
        for value in (a.UNQUALIFIED, "OTHER", None):
            self.assertEqual(sr.arm_gate("query-only", flipped(query, provider=value)), "PROVIDER_UNQUALIFIED", value)
        for value in (a.hl.PROFILE_MISMATCH, a.UNQUALIFIED_PROFILE, "OTHER", None):
            self.assertEqual(sr.arm_gate("query-only", flipped(query, effective_profile=value)), "EFFECTIVE_PROFILE_MISMATCH", value)
        # Order: controls, then provider, then profile.
        self.assertEqual(sr.arm_gate("query-only", flipped(query, provider=a.UNQUALIFIED, effective_profile="OTHER")), "PROVIDER_UNQUALIFIED")
        self.assertEqual(sr.arm_gate("query-only", flipped(query, strict_startup="X", provider=a.UNQUALIFIED)), "STARTUP_CONTROLS_FAIL")
        # The query fields mean nothing to the other arms, and the verbose log means nothing to query-only.
        self.assertEqual(sr.arm_gate("uninstrumented", flipped(uninstrumented, provider="X", effective_profile="Y")), "REPEAT_EXACT")
        self.assertEqual(sr.arm_gate("verbose-only", flipped(verbose, provider="X", effective_profile="Y")), "VERBOSE_BACKUP_COMPLETE")
        self.assertEqual(sr.arm_gate("query-only", flipped(query, **{"job_log.status": "VERBOSE_NTHR_INCOMPLETE"})), "QUERY_GATE_MATCH")
        # verbose-only: awaiting log, coverage, every NThr:1.
        self.assertEqual(sr.arm_gate("verbose-only", flipped(verbose, **{"job_log.status": "AWAITING_AUTHENTICATED_JOB_LOG"})),
                         "AWAITING_AUTHENTICATED_JOB_LOG")
        for value in ("VERBOSE_NTHR_INCOMPLETE", "QUIET_LOG_OBSERVED", "OTHER"):
            self.assertEqual(sr.arm_gate("verbose-only", flipped(verbose, **{"job_log.status": value})), "VERBOSE_BACKUP_INCOMPLETE", value)
        self.assertEqual(sr.arm_gate("verbose-only", flipped(verbose, **{"job_log.all_reported_NThr_one": False})), "VERBOSE_BACKUP_INCOMPLETE")
        self.assertEqual(sr.arm_gate("verbose-only", flipped(verbose, **{"job_log.status": "VERBOSE_NTHR_INCOMPLETE",
                                                                         "job_log.all_reported_NThr_one": False})),
                         "VERBOSE_BACKUP_INCOMPLETE")
        # Order: controls first, then the awaiting log.
        self.assertEqual(sr.arm_gate("verbose-only", flipped(verbose, strict_startup="X",
                                                              **{"job_log.status": "AWAITING_AUTHENTICATED_JOB_LOG"})),
                         "STARTUP_CONTROLS_FAIL")


if __name__ == "__main__":
    unittest.main()
