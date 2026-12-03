"""Gate B workflows: they are what make_workflows.py writes, every suite file is pinned, nothing is dispatched.

The generator re-pins whatever it is given, so ExpectedTextTests, StepRunTests and ReviewedBytesTests check the
workflow and MATLAB text against expected_text.py, the registered suites and what the steps do, none of which
the generator writes.

Run:  python3 -I test_workflows.py   and   python3 -I -O test_workflows.py
"""
import hashlib
import importlib.util
import itertools
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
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
expected = load("expected_text")
B_WORKFLOW = REPO / ".github" / "workflows" / "matlab-r2026b-v1427-v1428-effective-mkl.yml"
SUITE_FILES = {"capture_entry.m", "check_effective_mkl.m", "clean_entry.m", "effective_warmup.m", "hash_loaded.py",
               "input_sha256.txt", "make_inputs.py", "mkl_probe.c", "pair_gate.py", "README.md", "run_receipt.m",
               "verify_effective.py", "wrapper_static.sh", "wrapper_target.c", "wrapper_target.py"}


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
            self.assertEqual(names, SUITE_FILES | {suite["RUN"] + ".m", suite["RUN"] + "_clean.m"}, suite["DIR"])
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
                     "Enforce the genuine original", "Static record", "Record the clean run's start", "Clean run",
                     "Seal the clean run", "Probed run", "Reopen the sealed", "Qualify the pinned MKL",
                     "Compare the clean and probed runs", "Preserve original", "Bind uploaded"]
            at = [next(i for i, s in enumerate(steps) if s.startswith(o)) for o in order]
            self.assertEqual(at, sorted(at))
            # the wrapper record is record only: it can never fail the job, and no other step reads it
            block = text.split("Static record")[1].split("- name: Record the clean")[0]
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
        # Allow only the reviewed effective V1427 header repair on this branch.
        # The original registered suites, step (b), and V1428 remain protected.
        repair = {
            ".github/workflows/matlab-r2026b-mixed-regress-v1427-effective-mkl.yml",
            "Cingulum_Yale_MATLAB_Online/effective_gate_b_tools/expected_text.py",
            "Cingulum_Yale_MATLAB_Online/effective_gate_b_tools/test_workflows.py",
            "Cingulum_Yale_MATLAB_Online/mixed_regress_v1427_effective/run_v1427.m",
            "Cingulum_Yale_MATLAB_Online/mixed_regress_v1427_effective/run_v1427_clean.m",
        }
        base = subprocess.run(["git", "-C", str(REPO), "merge-base", "HEAD", "origin/main"], capture_output=True, text=True)
        if base.returncode != 0:
            self.skipTest("no origin/main")
        changed = subprocess.run(["git", "-C", str(REPO), "diff", "--name-status", base.stdout.strip()],
                                 capture_output=True, text=True).stdout.splitlines()
        for line in changed:
            status, path = line.split("\t", 1)
            self.assertIn(status, {"A", "M"} if path in repair else {"A"}, line)
            self.assertFalse(path.startswith("Cingulum_Yale_MATLAB_Online/effective_mkl_v1427_v1428/"), line)


def steps(text):
    """[everything before the first step, step, step, ...]; joined, they are the whole workflow."""
    return re.split(r"(?m)^(?=      - )", text)


def script(step):
    """A step's run script, as GitHub hands it to bash."""
    head, body = step.split("        run: |\n")
    return "".join(line[10:] if line.startswith(" " * 10) else line for line in body.splitlines(keepends=True))


class ExpectedTextTests(unittest.TestCase):
    """The workflows and MATLAB files against expected_text.py, which make_workflows.py never reads or writes."""

    def workflows(self):
        for name, values in expected.SUITES.items():
            text = (REPO / ".github" / "workflows" / name).read_text()
            files = sorted(p.name for p in (ONLINE / values["<DIR>"]).iterdir())
            values = dict(values, **{"<FILES>": " ".join(files)})

            def fill(template, values=values):
                for key, value in values.items():
                    template = template.replace(key, value)
                return template
            yield name, steps(text), fill

    def test_the_header_and_the_list_of_steps(self):
        self.assertEqual({s["WF"] for s in mw.SUITES}, set(expected.SUITES))
        for name, parts, fill in self.workflows():
            with self.subTest(name=name):
                self.assertEqual(parts[0], fill(expected.HEADER))
                self.assertEqual([part.split("\n")[0] for part in parts[1:]], expected.STEP_LINES)

    def test_the_critical_steps_are_exactly_the_expected_text(self):
        for name, parts, fill in self.workflows():
            for index, template in expected.STEPS.items():
                with self.subTest(name=name, step=expected.STEP_LINES[index]):
                    self.assertEqual(parts[1 + index], fill(template))

    def test_each_runner_is_the_registered_one_with_the_expected_edits(self):
        for path, (registered, version) in expected.RUNNERS.items():
            with self.subTest(path=path):
                text = (ONLINE / registered).read_text()
                for old, new in expected.RUNNER_EDITS:
                    self.assertEqual(text.count(old), 1, old)
                    text = text.replace(old, new.replace("<v>", version))
                if version == "v1427":
                    self.assertEqual(text.count("readtable(fullfile(input,'cases.csv'),'TextType','string')"), 1)
                    text = text.replace("readtable(fullfile(input,'cases.csv'),'TextType','string')", "readtable(fullfile(input,'cases.csv'),'TextType','string','VariableNamingRule','preserve')")
                self.assertEqual((ONLINE / path).read_text(), text)

    def test_each_clean_file_is_the_registered_one_with_the_expected_edits(self):
        for path, (registered, version) in expected.RUNNERS.items():
            suite = (ONLINE / path).parent
            for source, target, edits in ((ONLINE / registered, suite / f"run_{version}_clean.m", expected.CLEAN_EDITS),
                                          ((ONLINE / registered).parent / "capture_entry.m", suite / "clean_entry.m",
                                           expected.CLEAN_ENTRY_EDITS)):
                with self.subTest(target=str(target)):
                    text = source.read_text()
                    for old, new in edits:
                        old, new = old.replace("<v>", version), new.replace("<v>", version)
                        self.assertEqual(text.count(old), 1, old)
                        text = text.replace(old, new)
                    if version == "v1427" and target.name == "run_v1427_clean.m":
                        self.assertEqual(text.count("readtable(fullfile(input,'cases.csv'),'TextType','string')"), 1)
                        text = text.replace("readtable(fullfile(input,'cases.csv'),'TextType','string')", "readtable(fullfile(input,'cases.csv'),'TextType','string','VariableNamingRule','preserve')")
                    self.assertEqual(target.read_text(), text)

    def test_the_case_loop_is_the_registered_one_in_both_runs(self):
        for path, (registered, version) in expected.RUNNERS.items():
            for name in (registered, path, str(pathlib.PurePosixPath(path).parent / f"run_{version}_clean.m")):
                with self.subTest(name=name):
                    text = (ONLINE / name).read_text()
                    self.assertEqual(text.count("\nfor rep=1:2\n"), 1)
                    loop = text[text.index("\nfor rep=1:2\n") + 1:text.index("\nfinal_threads=") + 1]
                    self.assertEqual(hashlib.sha256(loop.encode()).hexdigest(), expected.LOOP_SHA256[version])

    def test_the_clean_run_contains_no_probe_code(self):
        for suite in mw.SUITES:
            for name in (suite["RUN"] + "_clean.m", "clean_entry.m", "run_receipt.m"):
                text = (ONLINE / suite["DIR"] / name).read_text()
                code = "\n".join(line for line in text.split("\n") if not line.lstrip().startswith("%"))
                # the receipt looks for probe folders by this name, which is the only mention of a probe allowed here
                self.assertEqual(code.count("_effective_mkl_probe'"), 2 if name == "run_receipt.m" else 0, name)
                code = code.replace("_effective_mkl_probe'", "'")
                for word in expected.NOT_IN_CLEAN:
                    with self.subTest(suite=suite["DIR"], name=name, word=word):
                        self.assertNotIn(word, code)
            for name in (suite["RUN"] + ".m", "capture_entry.m"):
                self.assertNotIn("out_clean", (ONLINE / suite["DIR"] / name).read_text(), name)

    def test_the_matlab_helpers_say_what_is_expected(self):
        stops = lambda text: "".join(line + "\n" for line in text.split("\n")
                                     if re.search(r"\b(assert|error)\(", line) and not line.lstrip().startswith("%"))
        for suite in mw.SUITES:
            with self.subTest(suite=suite["DIR"]):
                read = lambda name: (ONLINE / suite["DIR"] / name).read_text()
                code = "".join(line for line in read("effective_warmup.m").splitlines(keepends=True) if not line.startswith("%"))
                self.assertEqual(code, expected.WARMUP_CODE)
                code = "".join(line for line in read("run_receipt.m").splitlines(keepends=True) if not line.startswith("%"))
                self.assertEqual(code, expected.RECEIPT_CODE)
                entry = read("capture_entry.m")
                self.assertEqual(stops(entry), expected.CAPTURE_ENTRY_STOPS)
                for record in expected.CAPTURE_ENTRY_RECORDS:
                    self.assertEqual(entry.count(record), 1, record)
                self.assertEqual(stops(read("check_effective_mkl.m")), expected.CHECK_STOPS)


class StepRunTests(unittest.TestCase):
    """The scripts of the steps that refuse, run by bash as GitHub runs them, with stub commands."""

    def run_step(self, index, cwd, stubs=None, env=None):
        (cwd / "bin").mkdir(exist_ok=True)
        for name, body in (stubs or {}).items():
            path = cwd / "bin" / name
            path.write_text("#!/bin/bash\n" + body)
            path.chmod(0o755)
        text = script(self.parts[1 + index]).replace("${{ matrix.os }}", "ubuntu-24.04").replace("${{ matrix.replica }}", "3")
        self.assertNotIn("${{", text)
        (cwd / "step.sh").write_text(text)
        base = {"PATH": f"{cwd / 'bin'}:/usr/local/bin:/usr/bin:/bin", "MKL_CBWR": "COMPATIBLE", "GITHUB_RUN_ID": "1",
                "GITHUB_SHA": "2", "GITHUB_REF": "refs/heads/main", "GITHUB_RUN_ATTEMPT": "1", "GITHUB_JOB": "original-only",
                "CPM_BACKEND_RULE": "WRAPPER_TO_PROVIDER"}
        return subprocess.run(["bash", "--noprofile", "--norc", "-eo", "pipefail", "step.sh"], cwd=cwd,
                              env=dict(base, **(env or {})), capture_output=True, text=True)

    def each_workflow(self):
        for name, values in expected.SUITES.items():
            self.parts = steps((REPO / ".github" / "workflows" / name).read_text())
            with tempfile.TemporaryDirectory(prefix="gate-b-step-") as temporary:
                cwd = pathlib.Path(temporary)
                suite = cwd / "Cingulum_Yale_MATLAB_Online" / values["<DIR>"]
                shutil.copytree(ONLINE / values["<DIR>"], suite)
                yield values, cwd, suite

    def test_an_unapproved_cpu_exits_86_and_leaves_its_record(self):
        for values, cwd, suite in self.each_workflow():
            for model, code in (("AMD EPYC 7763 64-Core Processor", 0), ("AMD EPYC 9V45 96-Core Processor", 0),
                                ("AMD EPYC 9V74 80-Core Processor", 86), ("INTEL(R) XEON(R) PLATINUM 8573C", 86),
                                ("AMD EPYC 77630 64-Core Processor", 86), ("", 86)):
                result = self.run_step(2, cwd, {"lscpu": f"echo 'Model name:            {model}'\n"})
                self.assertEqual(result.returncode, code, (model, result.stderr))
                record = (suite / "out" / "original_cpu.txt").read_text()
                self.assertIn(f"Model name:            {model}\n", record)
                self.assertIn("Job OS=ubuntu-24.04\nReplica=3\n", record)

    def test_the_qualify_step_fails_if_any_script_fails(self):
        names = ("hash_loaded.py", "wrapper_target.py", "verify_effective.py")
        for values, cwd, suite in self.each_workflow():
            d = f"Cingulum_Yale_MATLAB_Online/{values['<DIR>']}"
            root = cwd / "MATLAB"
            (root / "bin").mkdir(parents=True)
            (root / "bin" / "matlab").write_text("#!/bin/bash\n")
            (root / "bin" / "matlab").chmod(0o755)
            stubs = {"python3": 'echo "$*" >> calls.txt\ncase "$2" in */"$FAIL") exit 1 ;; esac\n'}
            for failing in (None, *names):
                (cwd / "calls.txt").unlink(missing_ok=True)
                result = self.run_step(12, cwd, stubs, {"FAIL": failing or "none", "PATH":
                                                       f"{cwd / 'bin'}:{root / 'bin'}:/usr/local/bin:/usr/bin:/bin"})
                self.assertEqual(result.returncode == 0, failing is None, (failing, result.stderr))
                # every script runs, in this order and on this output, whichever one fails
                self.assertEqual((cwd / "calls.txt").read_text().splitlines(), [
                    f"-I {d}/hash_loaded.py {d}/out", f"-I {d}/wrapper_target.py {d}/out {root.resolve()}",
                    f"-I {d}/verify_effective.py {d}/out WRAPPER_TO_PROVIDER {root.resolve()}"])

    def test_the_pair_steps_call_the_gate_and_fail_if_it_refuses(self):
        calls = {7: "begin-clean {d} {root} ubuntu-24.04 3", 9: "begin-probed {d} {root} ubuntu-24.04 3 {tmp}/clean_run_sealed",
                 11: "reopen {d} {tmp}/clean_run_sealed", 13: "finish ."}
        for values, cwd, suite in self.each_workflow():
            d = f"Cingulum_Yale_MATLAB_Online/{values['<DIR>']}"
            root = cwd / "MATLAB"
            (root / "bin").mkdir(parents=True)
            (root / "bin" / "matlab").write_text("#!/bin/bash\n")
            (root / "bin" / "matlab").chmod(0o755)
            names = {"d": d, "root": root.resolve(), "tmp": cwd / "temp"}
            for folder in ("out", "out_clean", "out_pair"):
                (suite / folder).mkdir()
                (suite / folder / "evidence.txt").write_text(folder)
            for index, call in calls.items():
                for code in (1, 0):
                    stubs = {"python3": f'echo "$*" > "{cwd}/call.txt"\nexit {code}\n'}
                    result = self.run_step(index, cwd, stubs, {
                        "RUNNER_TEMP": str(cwd / "temp"), "PATH": f"{cwd / 'bin'}:{root / 'bin'}:/usr/local/bin:/usr/bin:/bin"})
                    self.assertEqual(result.returncode, code, (index, result.stderr))
                    script_path = "pair_gate.py" if index == 13 else f"{d}/pair_gate.py"
                    self.assertEqual((cwd / "call.txt").read_text(), f"-I {script_path} {call.format(**names)}\n")
                    if index == 13:
                        # the manifest is written only after finish has passed, and it covers all three folders
                        manifest = suite / "out_pair" / "sha256_manifest.txt"
                        self.assertEqual(manifest.exists(), code == 0)
            lines = [line.split("  ")[1] for line in manifest.read_text().splitlines()]
            self.assertEqual(lines, ["out/evidence.txt", "out_clean/evidence.txt", "out_pair/evidence.txt"])

    def test_the_steps_run_under_the_expected_conditions(self):
        # Only reopen, qualify and the upload always run. The comparison, which writes the verdict, and both MATLAB
        # runs need every earlier step to pass. Only the static record may fail without failing the job.
        for name, values in expected.SUITES.items():
            parts = steps((REPO / ".github" / "workflows" / name).read_text())[1:]
            keys = [(index, line.strip()) for index, part in enumerate(parts) for line in part.split("\n")
                    if re.match(r"        (if|continue-on-error): ", line)]
            self.assertEqual(keys, [(6, "continue-on-error: true"), (11, "if: always()"), (12, "if: always()"),
                                    (14, "if: always()"), (15, "if: success()")], name)
            for command, index in (("begin-clean", 7), ("begin-probed", 9), ("reopen", 11), ("finish", 13)):
                found = [i for i, part in enumerate(parts) if f"pair_gate.py\" {command}" in part
                         or f"pair_gate.py {command}" in part]
                self.assertEqual(found, [index], (name, command))

    def test_the_time_limits_leave_room_for_both_runs(self):
        # README, "Time limits": 8 (setup) + 5 (static record) + 15 + 15 (MATLAB) + 2 (checks and upload) = 45 minutes.
        for name in expected.SUITES:
            text = (REPO / ".github" / "workflows" / name).read_text()
            self.assertEqual(re.findall(r"timeout-minutes: (\d+)", text), ["45", "5", "15", "15"], name)


class ReviewedBytesTests(unittest.TestCase):
    """The backstop for any text no test above covers: hashes that only a reviewed change updates, by hand."""

    def test_every_suite_file_has_its_reviewed_bytes(self):
        files = {f"{s['DIR']}/{p.name}": hashlib.sha256(p.read_bytes()).hexdigest()
                 for s in mw.SUITES for p in (ONLINE / s["DIR"]).iterdir()}
        self.assertEqual(files, expected.FILE_SHA256)

    def test_each_workflow_has_its_reviewed_text(self):
        for name, digest in expected.WORKFLOW_SHA256.items():
            text = (REPO / ".github" / "workflows" / name).read_text()
            text = re.sub(r"(?m)^ {10}[0-9a-f]{64}(?=  \S+$)", " " * 10 + "<sha256>", text)
            self.assertEqual(hashlib.sha256(text.encode()).hexdigest(), digest, name)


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

    def test_per_os_closed_form_matches_brute_force(self):
        # Two OSes with different mixes, two workflows on each: every assignment of approved or not to every job.
        per_os = {"a": (2, 1, 7), "b": (1, 1, 5)}
        approved = [F(3, 7), F(3, 7), F(2, 5), F(2, 5)]
        for replicas in (1, 2, 3):
            total = F(0)
            for jobs in itertools.product((True, False), repeat=replicas * 4):
                chance = F(1)
                for i, ok in enumerate(jobs):
                    chance *= approved[i // replicas] if ok else 1 - approved[i // replicas]
                if any(not any(jobs[c * replicas:(c + 1) * replicas]) for c in range(4)):
                    total += chance
            self.assertEqual(total, luck.dispatch_unlucky_per_os(per_os, replicas), replicas)

    def test_per_os_counts_are_those_of_run_46316546091(self):
        # identity.txt of all 78 jobs: (7763, 9V45, all jobs) per OS. The rest were 9V74 or Intel Xeon.
        self.assertEqual(luck.PER_OS, {"ubuntu-22.04": (14, 8, 39), "ubuntu-24.04": (8, 5, 39)})
        totals = [sum(column) for column in zip(*luck.PER_OS.values())]
        self.assertEqual((F(totals[0], totals[2]), F(totals[1], totals[2])), luck.MIXES["run 46316546091 (22/78, 13/78)"])
        self.assertEqual([f"{float(F(a + b, n)) * 100:.1f}" for a, b, n in luck.PER_OS.values()], ["56.4", "33.3"])
        # the figures in the PR and README, as exact fractions: (17/39)^r and (26/39)^r are the two empty cells
        for replicas, figure in ((10, "3.49"), (14, "0.69")):
            exact = 1 - (1 - F(17, 39) ** replicas) ** 2 * (1 - F(26, 39) ** replicas) ** 2
            self.assertEqual(luck.dispatch_unlucky_per_os(luck.PER_OS, replicas), exact)
            self.assertEqual(f"{float(exact) * 100:.2f}", figure)

    def test_the_chance_of_a_cell_without_a_7763(self):
        # Such a cell is scored on 9V45 or has no scored job. Every assignment of 7763 or not to every job.
        per_os = {"a": (2, 1, 7), "b": (1, 1, 5)}
        for replicas in (1, 2, 3):
            total = F(0)
            for jobs in itertools.product((True, False), repeat=replicas * 4):
                chance = F(1)
                for i, is_7763 in enumerate(jobs):
                    p = (F(2, 7), F(2, 7), F(1, 5), F(1, 5))[i // replicas]
                    chance *= p if is_7763 else 1 - p
                if any(not any(jobs[c * replicas:(c + 1) * replicas]) for c in range(4)):
                    total += chance
            self.assertEqual(total, luck.dispatch_without_7763_per_os(per_os, replicas), replicas)
            same = {"a": (3, 2, 10), "b": (3, 2, 10)}
            self.assertEqual(luck.dispatch_without_7763_per_os(same, replicas),
                             luck.dispatch_without_7763((F(3, 10), F(2, 10)), replicas))
        # the review's figures at 10 replicas, for the three mixes
        self.assertEqual([f"{float(luck.dispatch_without_7763(mix, 10)) * 100:.2f}" for mix in luck.MIXES.values()],
                         ["4.09", "13.78", "20.69"])
        exact = 1 - (1 - F(25, 39) ** 14) ** 2 * (1 - F(31, 39) ** 14) ** 2
        self.assertEqual(luck.dispatch_without_7763_per_os(luck.PER_OS, 14), exact)
        self.assertIn("a cell without a 7763, run 46316546091 per OS", luck.table())

    def test_chosen_design(self):
        self.assertEqual((mw.REPLICAS, mw.MAX_PARALLEL), (14, 6))
        self.assertLess(luck.dispatch_unlucky_per_os(luck.PER_OS, mw.REPLICAS), F(1, 100))
        for mix in luck.MIXES.values():
            self.assertLess(luck.dispatch_unlucky(mix, mw.REPLICAS), F(1, 100))
        table = luck.table()
        for name in luck.MIXES:
            self.assertIn(f"unlucky dispatch, {name}", table)
        self.assertIn("unlucky dispatch, run 46316546091 per OS", table)
        self.assertIn("\n| 14 | 56 | ", table)


if __name__ == "__main__":
    unittest.main()
