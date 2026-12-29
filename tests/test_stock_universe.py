"""Point-in-time membership, source splicing and returns for the stock study.

Fixtures are tiny hand-made tables and never research evidence.
"""

import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from intraday_research.stock_universe import (
    coverage,
    members,
    read_membership,
    read_stocks,
    splice,
    stock_returns,
)

DAYS = ["2017-07-03", "2017-07-05", "2017-07-06", "2017-07-07"]


class StockUniverseChecks(unittest.TestCase):
    def test_membership_uses_the_latest_change_row_on_or_before_each_session(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "history.csv"
            path.write_text('date,tickers\n2017-07-05,"AAA,CCC"\n2017-06-30,"AAA,BBB"\n')
            mask = members(read_membership(path), DAYS)
        self.assertEqual(list(mask.columns), ["AAA", "BBB", "CCC"])
        self.assertEqual(mask.BBB.tolist(), [True, False, False, False])
        self.assertEqual(mask.CCC.tolist(), [False, True, True, True])
        self.assertTrue(mask.AAA.all())

    def test_renamed_ticker_switches_source_without_a_spliced_return(self):
        mask = pd.DataFrame(True, index=DAYS, columns=["BHGE"])
        close = pd.DataFrame({"BHI": [50.0, np.nan, np.nan, np.nan],
                              "BKR": [np.nan, 30.0, 33.0, 30.0]}, index=DAYS)  # fmt: skip
        prices, switch = splice({"close": close}, mask)
        self.assertEqual(prices["close"].BHGE.tolist(), [50.0, 30.0, 33.0, 30.0])
        ret = stock_returns(prices["close"], switch)
        self.assertTrue(np.isnan(ret.BHGE.iloc[1]))
        np.testing.assert_allclose(ret.BHGE.iloc[2:], [0.1, 30 / 33 - 1])

    def test_missing_bars_and_reused_tickers_leave_no_returns(self):
        mask = pd.DataFrame(True, index=DAYS, columns=["STI", "XYZ"])
        close = pd.DataFrame({"XYZ": [10.0, np.nan, 11.0, 12.0]}, index=DAYS)
        prices, switch = splice({"close": close}, mask)
        self.assertTrue(prices["close"].STI.isna().all())
        ret = stock_returns(prices["close"], switch)
        self.assertTrue(ret.XYZ.iloc[:3].isna().all())
        report = coverage(mask, prices["close"])
        self.assertEqual(report.missing.to_dict(), {"STI": 4, "XYZ": 1})

    def test_reader_refuses_snapshots_past_2025(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "manifest.json").write_text(json.dumps({"timeframe": "1Day",
                                                              "adjustment": "all",
                                                              "end": "2026-01-31"}))  # fmt: skip
            with self.assertRaisesRegex(ValueError, "reserved"):
                read_stocks(tmp, "all")
            with self.assertRaisesRegex(ValueError, "adjustment=split"):
                read_stocks(tmp, "split")


if __name__ == "__main__":
    unittest.main()
