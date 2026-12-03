import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_cases import cases
from export_inputs import export


class Export(unittest.TestCase):
    def test_raw_word_order(self):
        # Explicit on-disk scratch, not the workstation's RAM-backed /tmp.
        scratch = Path.home() / '.cache' / 'agent-checkouts' / 'cpm-exact'
        scratch.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=scratch) as root:
            root = Path(root)
            source = root / 'source.json'
            case_list = cases(True)
            source.write_text(json.dumps(dict(schema='v1433-direct-cpm-cv-input-v1', mode='smoke', cases=case_list)))
            export(source, root / 'export')
            metadata = json.loads((root / 'export/cases.json').read_text())
            self.assertEqual(len(metadata['cases']), 4)
            self.assertEqual(metadata['adapter_only'], [])
            for case, item in zip(case_list, metadata['cases']):
                data = (root / 'export' / item['file']).read_bytes()
                got = [data[i:i+8][::-1].hex() for i in range(0, len(data), 8)]
                self.assertEqual(got, case['outcome'] + [w for row in case['edges'] for w in row])
                self.assertEqual(item['width'], len(case['edges'][0]))
            with self.assertRaises(FileExistsError):
                export(source, root / 'export')

    def test_nonfinite_and_adapter_identity(self):
        scratch = Path.home() / '.cache' / 'agent-checkouts' / 'cpm-exact'
        scratch.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=scratch) as root:
            root = Path(root)
            # Fabricated input only, no holdout forecast or reference output.
            raw = cases(True)[0]
            raw['edges'][0][0] = '7ff8000000000000'
            raw['edges'][1][1] = '7ff0000000000000'
            adapter = dict(raw, id='adapter', scope='adapter_only', mutation='missing-edge')
            source = root / 'source.json'
            source.write_text(json.dumps(dict(schema='v1433-direct-cpm-cv-input-v1', mode='smoke', cases=[raw,adapter])))
            export(source, root / 'export')
            metadata = json.loads((root / 'export/cases.json').read_text())
            self.assertEqual(metadata['adapter_only'], ['adapter'])
            data = (root / 'export' / metadata['cases'][0]['file']).read_bytes()
            start = 8 * len(raw['outcome'])
            self.assertEqual(data[start:start+8][::-1].hex(), '7ff8000000000000')
            offset = start + 8 * (len(raw['edges'][0]) + 1)
            self.assertEqual(data[offset:offset+8][::-1].hex(), '7ff0000000000000')


class CaptureScope(unittest.TestCase):
    def test_capture_only_change(self):
        source = (Path(__file__).resolve().parent / 'capture_direct_cv.m').read_text()
        repairs = [
            ("    console = evalc('[prediction, outcome] = invoke_cv(x,y,threshold,c.k);');",
             "    prediction = []; outcome = struct();\n    console = evalc('[prediction, outcome] = invoke_cv(x,y,threshold,c.k);');"),
            ("    console = evalc('[trace,fold_prediction,fold_outcome,mask] = invoke_fold(x,y,threshold,train,held);');",
             "    fold_trace = struct(); fold_prediction = []; fold_outcome = struct(); mask = [];\n    console = evalc('[fold_trace,fold_prediction,fold_outcome,mask] = invoke_fold(x,y,threshold,train,held);');"),
            ("'warning_message',message,'trace',trace);",
             "'warning_message',message,'trace',fold_trace);"),
            ("    screening_console = evalc('screening = diagnose_screening(x,y,threshold,train);');",
             "    screening = struct();\n    screening_console = evalc('screening = diagnose_screening(x,y,threshold,train);');"),
            ("        diagnostic_console = evalc('diagnostic = diagnose_fold(x,y,train,held,mask);');",
             "        diagnostic = struct();\n        diagnostic_console = evalc('diagnostic = diagnose_fold(x,y,train,held,mask);');"),
        ]
        self.assertEqual(source.count('evalc('), 4)
        for old, new in repairs:
            self.assertEqual(source.count(new), 1)
            source = source.replace(new, old)
        self.assertEqual(hashlib.sha256(source.encode()).hexdigest(),
                         'db5cd1c773885a5d91d6d25e4a6b61d19a2ad7ddc585761fbef2b40e000e8d2d')


if __name__ == '__main__':
    unittest.main()
