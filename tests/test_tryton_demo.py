"""The optional integration test exercises real Tryton, including its workflow."""

from importlib.util import find_spec
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import Mock

from guard.tryton_demo import read_opportunity


ROOT = Path(__file__).resolve().parents[1]


class TrytonTests(unittest.TestCase):
    def test_missing_or_ambiguous_reference_stops_verification(self):
        model = Mock()
        for rows in ([], [Mock(), Mock()]):
            model.find.return_value = rows
            with self.assertRaises(ValueError):
                read_opportunity(model, 87)
            model.find.assert_called_with([("id", "=", 87), ("description", "=", "HG-009")],
                                          limit=2)

    @unittest.skipUnless(find_spec("trytond") and find_spec("proteus"),
                         "Install requirements-tryton.txt for the real CRM scenario")
    def test_run_real_opportunity_in_isolation(self):
        # Dedicated process keeps Tryton's global configuration out of the runner.
        result = subprocess.run(
            [sys.executable, "-B", "-m", "guard.tryton_demo"], cwd=ROOT,
            capture_output=True, text=True, timeout=240)
        self.assertEqual(result.returncode, 0, result.stderr)
        reads = json.loads(result.stdout)
        self.assertEqual([r["observed"] for r in reads],
                         ["lead", "opportunity", "converted", "won"])
        self.assertEqual([r["result"] for r in reads],
                         ["mismatch", "mismatch", "mismatch", "match"])
        self.assertEqual({r["queue_decision"] for r in reads}, {"review"})
        self.assertEqual(reads, json.loads(
            (ROOT / "docs" / "tryton-run.json").read_text(encoding="utf-8")))
