"""Correctness smoke check; deliberately no machine-specific speed threshold."""
import runpy
import unittest
from pathlib import Path

class BenchmarkTest(unittest.TestCase):
    def test_fictional_benchmark(self):
        module=runpy.run_path(str(Path(__file__).resolve().parents[1]/"benchmarks/service_benchmark.py"))
        result=module["run"](count=3,repeats=2)
        self.assertEqual(result["measurements"]["review"]["samples"],6)
        self.assertEqual(result["measurements"]["ingest"]["samples"],2)
        self.assertGreater(result["ingest_observations_per_second"],0)
        with self.assertRaises(ValueError):
            module["run"](count=501)
