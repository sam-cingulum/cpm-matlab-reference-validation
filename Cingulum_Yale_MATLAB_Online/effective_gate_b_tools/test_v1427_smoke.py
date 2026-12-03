"""Source-only smoke checks: no MATLAB invocation or registered inputs."""
import contextlib
import csv
import io
import pathlib
import re
import tempfile
import unittest
import importlib.util
import sys

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('smoke', HERE / 'v1427_smoke.py')
smoke = importlib.util.module_from_spec(spec)
spec.loader.exec_module(smoke)
WORKFLOWS = HERE.parents[1] / '.github/workflows'


class SmokeTests(unittest.TestCase):
    def test_prepare_and_only_count_differences(self):
        with tempfile.TemporaryDirectory() as directory:
            dest = pathlib.Path(directory) / 'smoke'
            smoke.prepare(smoke.SOURCE, dest)
            for name in smoke.RUNNERS:
                original = (smoke.SOURCE / name).read_bytes()
                copied = (dest / name).read_bytes()
                self.assertEqual(copied.replace(smoke.NEW, smoke.OLD), original)
                self.assertNotEqual(copied, original)
            self.assertFalse((dest / 'make_inputs.py').exists())
            self.assertFalse((dest / 'input_sha256.txt').exists())
            with (dest / 'input/cases.csv').open() as f:
                rows = list(csv.DictReader(f))
            self.assertEqual([row['case'] for row in rows], ['1','2','3','4'])
            self.assertEqual([row['family'] for row in rows], ['well_conditioned','duplicate','near_rank_threshold','imbalanced_scale'])
            self.assertEqual((dest / 'input/inputs.bin').stat().st_size, sum(int(r['n'])*(8*int(r['p'])+4) for r in rows))
            with (dest / smoke.RUNNERS[0]).open('ab') as f:
                f.write(b'\n% unexpected edit')
            with self.assertRaisesRegex(ValueError, 'unexpected smoke change'):
                smoke.check_sources(smoke.SOURCE, dest)

    def test_pinned_workflow_steps(self):
        registered = (WORKFLOWS / 'matlab-r2026b-mixed-regress-v1427-effective-mkl.yml').read_text()
        workflow = (WORKFLOWS / 'matlab-r2026b-mixed-regress-v1427-smoke.yml').read_text()
        pins = lambda s: re.findall(r'^ {10}[0-9a-f]{64}  \S+$', s, re.M)
        self.assertEqual(pins(workflow), pins(registered))
        self.assertEqual(len(pins(workflow)), 17)
        self.assertIn('replica: [1, 2, 3, 4, 5, 6, 7, 8]', workflow)
        self.assertIn('os: [ubuntu-22.04, ubuntu-24.04]', workflow)
        self.assertIn('on:\n  workflow_dispatch:\n', workflow)
        self.assertNotIn('"$d/make_inputs.py"', workflow)
        self.assertIn('v1427-synthetic-smoke-', workflow)
        self.assertNotIn('name: v1427-mixed-regress-effective-', workflow)
        for marker in ('begin-clean', 'begin-probed', 'pair_gate.py" reopen', 'verify_effective.py', 'pair_gate.py finish .'):
            self.assertIn(marker, workflow)
        self.assertLess(workflow.index('Verify smoke results and source equivalence'), workflow.index('Smoke evidence complete'))

    def test_per_os_aggregation_fails_closed(self):
        jobs = [{'name': f'original-only ({os}, {replica})', 'status':'completed', 'conclusion':'failure',
                 'steps':[{'name':'Smoke evidence complete','conclusion':'skipped'}]}
                for os in ('ubuntu-22.04', 'ubuntu-24.04') for replica in range(1,9)]
        def pass_job(i):
            jobs[i]['conclusion'] = 'success'
            jobs[i]['steps'][0]['conclusion'] = 'success'
        with contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(ValueError, 'no qualified'):
                smoke.score_jobs(jobs)
            pass_job(0)
            with self.assertRaisesRegex(ValueError, 'ubuntu-24.04'):
                smoke.score_jobs(jobs)
            pass_job(15)
            smoke.score_jobs(jobs)
            with self.assertRaisesRegex(ValueError, 'missing matrix jobs'):
                smoke.score_jobs(jobs[:-1])
            with self.assertRaisesRegex(ValueError, 'invalid matrix job'):
                smoke.score_jobs(jobs + [jobs[0]])


if __name__ == '__main__':
    unittest.main()
