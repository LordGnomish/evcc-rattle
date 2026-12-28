import json
import pathlib
import tempfile
import unittest
from check_sarif import count_results
class SarifTests(unittest.TestCase):
    def test_missing_rejected(self):
        with self.assertRaises(ValueError): count_results([])
    def test_actual_result_counts(self):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)/"out.sarif"
            p.write_text(json.dumps({"version":"2.1.0","runs":[{"tool":{"driver":{"name":"CodeQL"}},"results":[{"ruleId":"synthetic"}]}]}))
            self.assertEqual(count_results([p]),(1,1))
            p.write_text(json.dumps({"version":"2.1.0","runs":[{"tool":{"driver":{"name":"CodeQL"}},"results":[]}]}))
            self.assertEqual(count_results([p]),(1,0))
    def test_wrong_scanner_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)/"out.sarif";p.write_text(json.dumps({"version":"2.1.0","runs":[{"tool":{"driver":{"name":"Wrong"}},"results":[]}]}))
            with self.assertRaises(ValueError):count_results([p])
