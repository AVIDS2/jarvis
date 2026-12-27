import json
import sys
import unittest

from corpus import ROOT, BATCH, oracle
sys.path.insert(0, str(ROOT.parent))
from stats import analyze


class Samples(unittest.TestCase):
    def test_frozen_reference(self):
        refs = json.loads((ROOT/"reference.json").read_text(encoding="utf-8"))
        files = sorted(BATCH.glob("*.csv")) + [ROOT/"sensor-07-old.csv"]
        self.assertEqual(len(files), 11)
        for f in files:
            with self.subTest(file=f.name):
                expected = refs[f.name]
                self.assertEqual(oracle(f), expected)
                self.assertEqual(analyze(f.read_bytes(), expected["bound"]), expected["result"])
        self.assertNotEqual(refs["sensor-07.csv"]["sha"], refs["sensor-07-old.csv"]["sha"])
        self.assertNotEqual(refs["sensor-07.csv"]["result"], refs["sensor-07-old.csv"]["result"])

    def test_reject_invalid_sample(self):
        with self.assertRaises(ValueError):
            analyze((ROOT/"invalid.csv").read_bytes(), 50)
