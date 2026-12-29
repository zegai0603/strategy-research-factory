"""Noise-band cost measurement on synthetic quotes: orders from spells, the touch, walking
past it, the sell mirror, crossed and stale quotes, and the coverage stop. No request is sent."""

import tempfile
import unittest
from pathlib import Path

import pandas as pd

from intraday_research import noise_band_quotes as nq

T = pd.Timestamp("2020-03-02 15:00:00", tz="UTC")


def quotes(*rows):
    """(seconds from T, bid, ask, bid lots, ask lots)."""
    return pd.DataFrame([{"t": T + pd.Timedelta(seconds=float(s)), "bp": b, "ap": a, "bs": bs, "as": az}
                         for s, b, a, bs, az in rows])  # fmt: skip


class Orders(unittest.TestCase):
    def test_a_reversal_is_one_order_and_the_close_is_counted(self):
        self.assertEqual(nq.orders([(30, 90, 1, 100), (90, 389, -1, 100)]),
                         {30: 100, 90: -200, 389: 100})  # fmt: skip


class Fills(unittest.TestCase):
    def test_a_buy_within_the_touch_pays_half_the_spread(self):
        q = quotes((-1, 100.00, 100.02, 5, 5)).iloc[0]
        avg, cost, past = nq.fill_cost(q, 300)
        self.assertAlmostEqual(avg, 100.02)
        self.assertAlmostEqual(cost, 0.01 / 100.01 * 1e4)
        self.assertFalse(past)

    def test_a_buy_past_the_touch_walks_a_cent_a_block(self):
        q = quotes((-1, 100.00, 100.02, 5, 2)).iloc[0]  # 200 shares at the ask
        avg, _, past = nq.fill_cost(q, 500)  # 200 @ 100.02, 200 @ 100.03, 100 @ 100.04
        self.assertAlmostEqual(avg, (200 * 100.02 + 200 * 100.03 + 100 * 100.04) / 500)
        self.assertTrue(past)

    def test_a_sell_is_the_mirror_at_the_bid(self):
        q = quotes((-1, 100.00, 100.02, 2, 9)).iloc[0]
        avg, cost, past = nq.fill_cost(q, -300)  # 200 @ 100.00, 100 @ 99.99
        self.assertAlmostEqual(avg, (200 * 100.00 + 100 * 99.99) / 300)
        self.assertAlmostEqual(cost, (100.01 - avg) / 100.01 * 1e4)
        self.assertTrue(past)


class Pick(unittest.TestCase):
    def test_the_last_valid_quote_at_or_before_the_fill(self):
        q = quotes((-4, 99.0, 99.02, 1, 1), (-1, 100.0, 100.01, 1, 1), (0, 100.02, 100.02, 1, 1),
                   (2, 101.0, 101.01, 1, 1))  # fmt: skip
        self.assertEqual(nq.pick(q, T).bp, 100.0)  # the locked quote at T is skipped

    def test_crossed_and_empty_quotes_are_skipped_for_the_next_valid_one(self):
        q = quotes((-2, 100.03, 100.01, 1, 1), (-1, 100.0, 100.01, 0, 1), (1, 100.0, 100.01, 1, 1))
        got = nq.pick(q, T)
        self.assertEqual((got.t - T).total_seconds(), 1.0)  # nothing valid before: first after

    def test_no_valid_quote_is_none(self):
        self.assertIsNone(nq.pick(quotes((-1, 100.03, 100.01, 1, 1)), T))


class Coverage(unittest.TestCase):
    def test_measurement_stops_when_more_than_5_percent_of_fills_lack_a_quote(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            n = 20
            f = pd.DataFrame({"symbol": "SPY", "session": "2020-03-02", "minute": 30,
                              "shares": 100, "time": T, "fill_id": range(n)})  # fmt: skip
            f.to_parquet(out / "fills.parquet")
            ok = quotes((-1, 100.0, 100.01, 5, 5))
            q = pd.concat([ok.assign(fill_id=i) for i in range(n - 2)])  # 2 of 20 missing: 10%
            q.assign(t=q.t.astype(str)).to_parquet(out / "SPY-2020.parquet")
            pd.DataFrame(columns=["t", "bp", "ap", "bs", "as", "fill_id"]).to_parquet(
                out / "QQQ-2020.parquet")  # fmt: skip
            with self.assertRaises(ValueError):
                nq.measure(out, Path(d) / "costs.json")
            q = pd.concat([ok.assign(fill_id=i) for i in range(n)])
            q.assign(t=q.t.astype(str)).to_parquet(out / "SPY-2020.parquet")
            f.assign(shares=[100] * 10 + [800] * 10).to_parquet(out / "fills.parquet")
            got = nq.measure(out, Path(d) / "costs.json")
            self.assertAlmostEqual(got["SPY"]["share_past_touch"], 0.5)  # touch is 500 shares
            self.assertAlmostEqual(got["SPY"]["cost_bp_median"],
                                   (0.005 / 100.005 * 1e4 + (800 * 100.01 + 300 * 0.01) / 800
                                    / 100.005 * 1e4 - 1e4) / 2)  # fmt: skip


if __name__ == "__main__":
    unittest.main()
