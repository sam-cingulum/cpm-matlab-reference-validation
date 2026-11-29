"""Gate B workflows: they are what make_workflows.py writes, every suite file is pinned, nothing is dispatched.

Run:  python3 -I test_workflows.py   and   python3 -I -O test_workflows.py
"""
import hashlib
import importlib.util
import itertools
import pathlib
import re
import sys
import unittest

sys.dont_write_bytecode = True
from fractions import Fraction as F

TOOLS = pathlib.Path(__file__).resolve().parent
ONLINE = TOOLS.parent
REPO = ONLINE.parent


def load(name):
    spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


mw = load("make_workflows")
luck = load("gate_b_luck")
B_WORKFLOW = REPO / ".github" / "workflows" / "matlab-r2026b-v1427-v1428-effective-mkl.yml"
SUITE_FILES = {"capture_entry.m", "check_effective_mkl.m", "effective_warmup.m", "hash_loaded.py", "input_sha256.txt",
               "make_inputs.py", "mkl_probe.c", "README.md", "verify_effective.py", "wrapper_static.sh",
               "wrapper_target.c", "wrapper_target.py"}


class WorkflowTests(unittest.TestCase):
    def test_committed_workflows_are_what_the_generator_writes(self):
        for suite in mw.SUITES:
            path = REPO / ".github" / "workflows" / suite["WF"]
            self.assertTrue(path.is_file(), suite["WF"])
            self.assertEqual(path.read_text(), mw.render(suite), suite["WF"])
            self.assertIsNone(re.search(r"@[A-Z_]+@", path.read_text()), "an unfilled placeholder")

    def test_every_suite_file_is_pinned_and_counted(self):
        for suite in mw.SUITES:
            directory = ONLINE / suite["DIR"]
            names = {p.name for p in directory.iterdir()}
            self.assertEqual(names, SUITE_FILES | {suite["RUN"] + ".m"}, suite["DIR"])
            text = (REPO / ".github" / "workflows" / suite["WF"]).read_text()
            pins = re.findall(r"^ {10}([0-9a-f]{64})  (\S+)$", text, re.M)
            self.assertEqual({n for _, n in pins}, names)
            for digest, name in pins:
                self.assertEqual(hashlib.sha256((directory / name).read_bytes()).hexdigest(), digest, name)
            self.assertIn(f'-eq {len(names)}\n', text)
            self.assertIn("sha256sum @FILES@".replace("@FILES@", " ".join(sorted(names))), text)

    def test_rule_triggers_and_actions(self):
        b = B_WORKFLOW.read_text()
        pinned = ("actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683",
                  "matlab-actions/setup-matlab@f9e43010f1ae678f7cfa0542fe2a4f60f7d1ad8d",
                  "matlab-actions/run-command@bfa857648f4895aa98a446fe41c85e0788421ed5",
                  "actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02",
                  "625bc659a790963d52dca039c66bcbde68c319caba37f89b85dd977c6a3be848",
                  "afbb1eb0bf3423ab2b049f10047f1d89de097848ded1dd25db060baf81427d04", '"$(stat -c %s "$mkl")" = 59532072',
                  "353b7e6f100697279efc400afb2e8c1ea8339b414e48343826af7a3aca374c90",
                  "6d250ed80a4d93a1e8c23057f9b8285be8d4171ad33aecd28d85db218388a491",
                  "9450d17e364086ae75dce1fb2e324c969667d862109dfcdfe7fe4b9333f90afd",
                  "AMD EPYC (7763|9V45)( [A-Za-z0-9-]+)*$", "exit 86")
        for suite in mw.SUITES:
            text = (REPO / ".github" / "workflows" / suite["WF"]).read_text()
            self.assertIn("  CPM_BACKEND_RULE: WRAPPER_TO_PROVIDER\n", text)
            self.assertIn("on:\n  workflow_dispatch:\n", text)
            for forbidden in ("pull_request", "push:", "schedule", "workflow_run", "issue_comment"):
                self.assertNotIn(forbidden, text)
            self.assertIn("  MKL_CBWR: COMPATIBLE\n", text)
            for pin in pinned:
                self.assertIn(pin, b, pin)
                self.assertIn(pin, text, pin)
            # the only uses: lines are the four pinned actions
            self.assertEqual(sorted(set(re.findall(r"uses: (\S+)", text))),
                             sorted(p for p in pinned[:4]))

    def test_matrix_and_steps(self):
        for suite in mw.SUITES:
            text = (REPO / ".github" / "workflows" / suite["WF"]).read_text()
            self.assertIn(f"max-parallel: {mw.MAX_PARALLEL}\n", text)
            self.assertIn("replica: [" + ", ".join(map(str, range(1, mw.REPLICAS + 1))) + "]", text)
            self.assertIn("os: [ubuntu-22.04, ubuntu-24.04]", text)
            self.assertNotIn("exclude:", text)
            steps = re.findall(r"^      - (?:name|uses): (.+)$", text, re.M)
            order = ["Refuse an undecided", "Reject CPUs", "Regenerate and verify", "matlab-actions/setup-matlab",
                     "Enforce the genuine original", "Static record", "Execute two original", "Qualify the pinned MKL",
                     "Compare repetitions", "Preserve original", "Bind uploaded"]
            at = [next(i for i, s in enumerate(steps) if s.startswith(o)) for o in order]
            self.assertEqual(at, sorted(at))
            # the wrapper record is record only: it can never fail the job, and no other step reads it
            block = text.split("Static record")[1].split("- name: Execute")[0]
            self.assertIn("continue-on-error: true", block)
            self.assertNotIn("wrapper-static", text.split("Qualify the pinned MKL")[1].split("- name: Compare")[0])
            # the qualify step runs always, hash_loaded then wrapper_target then verify_effective
            q = text.split("Qualify the pinned MKL")[1].split("- name: Compare")[0]
            self.assertIn("if: always()", q)
            self.assertLess(q.index("hash_loaded.py"), q.index("wrapper_target.py"))
            self.assertLess(q.index("wrapper_target.py"), q.index("verify_effective.py"))
            self.assertIn('test "$status" -eq 0', q)
            self.assertIn("${{ matrix.replica }}", text)

    def test_the_old_step_b_workflow_and_registered_suites_are_untouched(self):
        # this change adds files only: neither step (b)'s workflow nor the registered V1427/V1428 workflows change.
        import subprocess
        base = subprocess.run(["git", "-C", str(REPO), "merge-base", "HEAD", "origin/main"], capture_output=True, text=True)
        if base.returncode != 0:
            self.skipTest("no origin/main")
        changed = subprocess.run(["git", "-C", str(REPO), "diff", "--name-status", base.stdout.strip()],
                                 capture_output=True, text=True).stdout.splitlines()
        for line in changed:
            status, path = line.split("\t", 1)
            self.assertEqual(status, "A", line)
            self.assertFalse(path.startswith("Cingulum_Yale_MATLAB_Online/effective_mkl_v1427_v1428/"), line)


class LuckTests(unittest.TestCase):
    def test_closed_form_matches_brute_force(self):
        mix = (F(3, 10), F(2, 10))
        for replicas in (1, 2, 3):
            cells = 4
            total = F(0)
            models = (("7763", mix[0]), ("9V45", mix[1]), ("other", 1 - mix[0] - mix[1]))
            for assignment in itertools.product(models, repeat=replicas * cells):
                chance = F(1)
                for _, p in assignment:
                    chance *= p
                per_cell = [assignment[i * replicas:(i + 1) * replicas] for i in range(cells)]
                if any(all(m == "other" for m, _ in cell) for cell in per_cell):
                    total += chance
            self.assertEqual(total, luck.dispatch_unlucky(mix, replicas), replicas)

    def test_chosen_design(self):
        mixes = luck.MIXES
        self.assertLess(luck.dispatch_unlucky(mixes["run 46266477832 (11/30, 4/30)"], mw.REPLICAS), F(1, 100) * 3)
        self.assertGreater(luck.cell_prefers_7763(mixes["run 46316546091 (22/78, 13/78)"], mw.REPLICAS), F(9, 10))


if __name__ == "__main__":
    unittest.main()
