"""Validate the 2025 connector importer without using synthetic prices as research."""

import copy
import tempfile
import unittest
from pathlib import Path

from intraday_research.annual_data_import import assemble
from intraday_research.market_data import write_json


class AnnualImportTests(unittest.TestCase):
    def test_single_symbol_preserves_validation_and_original_defaults(self):
        job = {"key": "2025-01-02", "start": "2025-01-02T14:30:00Z", "end": "2025-01-02T21:00:00Z"}
        record = {
            "request": {
                **job,
                "symbols": ["USO"],
                "feed": "sip",
                "timeframe": "1Min",
                "limit": 1000,
            },
            "counts": {"records": 1},
            "bars": {
                "USO": [
                    {
                        "timestamp": job["start"],
                        "open": 100,
                        "high": 101,
                        "low": 99,
                        "close": 100,
                        "volume": 10,
                        "vwap": 100,
                    }
                ]
            },
        }
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            write_json(root / "requests.json", [job])
            write_json(root / "2025-01-02.json", record)
            for invalid in [[], ["USO", "USO"], ["../USO"], ["uso"]]:
                with self.assertRaisesRegex(ValueError, "unique uppercase"):
                    assemble(root, invalid)
            with self.assertRaisesRegex(ValueError, "Missing symbols"):
                assemble(root)
            bad = copy.deepcopy(record)
            bad["request"]["limit"] = 1
            write_json(root / "2025-01-02.json", bad)
            with self.assertRaisesRegex(ValueError, "Truncated"):
                assemble(root, ["USO"])
            write_json(root / "2025-01-02.json", record)
            self.assertEqual(assemble(root, ["USO"])["rows"], 1)
            self.assertTrue((root / "USO.parquet").exists())
            self.assertFalse((root / "SPY.parquet").exists())

    def test_import_preserves_gaps_and_rejects_corrupt_or_holdout_exports(self):
        job = {"key": "2025-01-02", "start": "2025-01-02T14:30:00Z", "end": "2025-01-02T21:00:00Z"}
        symbols = ["SPY", "QQQ", "IWM", "TLT", "GLD"]
        record = {
            "request": {
                **job,
                "symbols": symbols,
                "feed": "sip",
                "timeframe": "1Min",
                "limit": 10000,
            },
            "counts": {"records": 5},
            "bars": {s: [[job["start"], 100, 101, 99, 100, 10, 100]] for s in symbols},
        }
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            write_json(root / "requests.json", [job, {**job, "key": "2025-01-03"}])
            bad = copy.deepcopy(record)
            bad["counts"]["records"] = 10000
            write_json(root / "2025-01-02.json", bad)
            with self.assertRaisesRegex(ValueError, "Truncated"):
                assemble(root)
            bad = copy.deepcopy(record)
            bad["bars"]["SPY"][0][0] = "2026-01-01T15:00:00Z"
            write_json(root / "2025-01-02.json", bad)
            with self.assertRaisesRegex(ValueError, "Out-of-bounds"):
                assemble(root)
            write_json(root / "2025-01-02.json", record)
            result = assemble(root)
            self.assertEqual(result["rows"], 5)
            self.assertEqual(result["missing_download_sessions"], ["2025-01-03"])
            with self.assertRaisesRegex(ValueError, "already finalized"):
                assemble(root)


if __name__ == "__main__":
    unittest.main()
