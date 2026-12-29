"""Hand-calculated checks for frozen-order pricing and fee direction/rounding."""

import json
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from intraday_research.execution_cost_review import (
    broker_fees,
    quote_table,
    regulatory_fees,
    replay,
)


class CostReviewChecks(unittest.TestCase):
    def test_quote_completeness_timestamp_and_crossed_market(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            q = {
                "key": "SPY-example",
                "symbol": "SPY",
                "event": "2024-01-02T14:35:00Z",
                "end": "2024-01-02T14:35:01Z",
                "delay_seconds": 1,
            }
            record = {
                "key": q["key"],
                "data": {
                    "request": {
                        "symbols": ["SPY"],
                        "feed": "sip",
                        "sort": "desc",
                        "limit": 1,
                        "end": q["end"],
                    },
                    "quotes": {
                        "SPY": [
                            {
                                "timestamp": "2024-01-02T14:35:00.900Z",
                                "bid_price": 100,
                                "ask_price": 101,
                                "bid_size": 2,
                                "ask_size": 3,
                                "conditions": ["R"],
                            }
                        ]
                    },
                },
            }
            (folder / "requests.json").write_text(json.dumps([q]))
            with self.assertRaises(ValueError):
                quote_table(folder)
            for field, value in [("timestamp", "2024-01-02T14:35:02Z"), ("bid_price", 102)]:
                quote = record["data"]["quotes"]["SPY"][0]
                old = quote[field]
                quote[field] = value
                (folder / "part-00.json").write_text(json.dumps([record]))
                with self.assertRaisesRegex(ValueError, "invalid quote"):
                    quote_table(folder)
                quote[field] = old
            (folder / "part-00.json").write_text(json.dumps([record]))
            self.assertEqual(quote_table(folder).ask_shares.iloc[0], 300)

    def test_sell_only_regulatory_charges_and_broker_minimum(self):
        orders = pd.DataFrame(
            {
                "Timestamp": pd.to_datetime(["2024-01-02T14:35Z", "2024-01-02T14:40Z"]),
                "Side": ["Buy", "Sell"],
                "Size": [10, 10],
            }
        )
        # SEC .02266 -> .03; TAF .00195 -> .01; CAT .00006 -> .01.
        self.assertAlmostEqual(regulatory_fees(orders, [100, 110]), 0.05)
        self.assertAlmostEqual(broker_fees(orders, [100, 110], "Alpaca retail ETB"), 0.05)
        self.assertAlmostEqual(broker_fees(orders, [100, 110], "IBKR Pro fixed"), 2.05 * 1.09)
        self.assertAlmostEqual(
            broker_fees(orders, [100, 110], "IBKR Pro tiered taker"),
            (0.7 + 20 * 0.0032 + 0.7 * 0.000735 + 0.05) * 1.09,
        )

    def test_bid_ask_direction_and_extra_execution_buffer(self):
        for sides, opens, bids, asks in [
            (["Buy", "Sell"], [100, 110], [99, 109], [101, 111]),
            (["Sell", "Buy"], [110, 100], [109, 99], [111, 101]),
        ]:
            index = pd.to_datetime(["2024-01-02T14:35Z", "2024-01-02T14:40Z"])
            signs = [1 if side == "Buy" else -1 for side in sides]
            orders = pd.DataFrame(
                {
                    "Timestamp": index,
                    "Column": ["SPY"] * 2,
                    "Side": sides,
                    "Size": [10, 10],
                    "reference_open": opens,
                    "gross_cashflow": [-s * 10 * p for s, p in zip(signs, opens)],
                }
            )
            quotes = pd.DataFrame(
                {
                    "Timestamp": index,
                    "Column": ["SPY"] * 2,
                    "delay_seconds": [1, 1],
                    "bid": bids,
                    "ask": asks,
                    "bid_shares": [5, 100],
                    "ask_shares": [5, 100],
                    "age_seconds": [0.1, 0.2],
                    "conditions": ["R", "R"],
                }
            )
            a = replay(orders, quotes, 1, "Alpaca retail ETB", 0)
            b = replay(orders, quotes, 1, "Alpaca retail ETB", 1)
            self.assertAlmostEqual(a["gross_at_original_opens"], 100)
            self.assertAlmostEqual(a["quote_execution_cost"], 20)
            self.assertAlmostEqual(b["quote_execution_cost"], 20.21)
            self.assertEqual(a["exceed_displayed_size"], 1)
            self.assertLess(b["net"], a["net"])
            with self.assertRaisesRegex(ValueError, "Every order"):
                replay(orders, quotes.iloc[:1], 1, "Alpaca retail ETB", 0)


if __name__ == "__main__":
    unittest.main()
