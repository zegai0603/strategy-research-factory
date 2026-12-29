"""Noise-band round 2 on synthetic minutes: missing minutes carried and fills moved to the
next bar, the basket's sleeve sizing, X1 matching round 1, and each filter blocking only new
sides. No request is sent."""

import unittest

import numpy as np
import pandas as pd

from intraday_research import noise_band as nb
from intraday_research import noise_band2 as n2
from tests.test_noise_band import COST, history, inp, session


def traded(b):
    return {**b, "traded": np.ones(len(b["open"]), bool)}


def bars(minutes, day="2020-03-02"):
    """Minute bars for one 390-minute session at the given minutes from the open."""
    open_ = pd.Timestamp(f"{day} 09:30", tz=nb.TZ)
    m = np.asarray(minutes)
    px = 100.0 + m * 0.01
    return pd.DataFrame({"timestamp": (open_ + pd.to_timedelta(m, "min")).tz_convert("UTC"),
                         "open": px, "close": px + 0.005, "vwap": px, "volume": 10.0})  # fmt: skip


class Sessions(unittest.TestCase):
    sched = nb.schedule("2020-03-02", "2020-03-02")

    def test_a_missing_minute_carries_the_previous_close_with_no_volume(self):
        m = [k for k in range(390) if k != 100]
        got = n2.sessions_from(bars(m), self.sched)["2020-03-02"]
        self.assertFalse(got["traded"][100])
        self.assertEqual(got["volume"][100], 0.0)
        for k in ["open", "close", "vwap"]:
            self.assertAlmostEqual(got[k][100], got["close"][99])

    def test_more_than_5_percent_missing_or_no_first_or_last_minute_is_dropped(self):
        self.assertIn("2020-03-02", n2.sessions_from(bars([k for k in range(390) if not 1 <= k <= 19]),
                                                     self.sched))  # 19 of 390 missing  # fmt: skip
        self.assertEqual(n2.sessions_from(bars([k for k in range(390) if not 1 <= k <= 20]),
                                          self.sched), {})  # fmt: skip
        self.assertEqual(n2.sessions_from(bars(range(1, 390)), self.sched), {})
        self.assertEqual(n2.sessions_from(bars(range(389)), self.sched), {})

    def test_an_order_at_a_minute_without_a_bar_fills_at_the_next_bar(self):
        b = traded(session(np.r_[np.full(29, 100.0), 102.0, np.full(360, 102.0)]))
        b["traded"][30:33] = False
        spells, moved = n2.session_trades(b, {30: 1}, 10)
        self.assertEqual(spells, [(33, 389, 1, 10)])
        self.assertEqual(moved, 1)


class Rule(unittest.TestCase):
    def test_without_a_filter_the_changes_are_round_1s(self):
        rng = np.random.default_rng(3)
        for _ in range(50):
            b = session(100 * np.cumprod(1 + rng.normal(0, 0.001, 390)))
            x = inp(100.0, 100.0 * (1 + rng.normal(0, 0.003)), sigma=0.002)
            self.assertEqual(n2.changes(n2.targets(b, x)), nb.decide(b, x))

    def test_a_filter_blocks_new_sides_but_never_an_exit(self):
        raw = {30: 1, 60: 1, 90: -1, 120: 0, 150: -1}
        self.assertEqual(n2.changes(raw, lambda t, side: side == 1), {30: 1, 90: 0})
        self.assertEqual(n2.changes(raw, lambda t, side: t != 30), {60: 1, 90: -1, 120: 0, 150: -1})

    def test_agreement_needs_both_indexes_on_the_same_side(self):
        up = traded(session(np.r_[np.full(29, 100.0), 102.0, np.full(360, 102.0)]))
        flat = traded(session(np.full(390, 100.0)))
        x = {**inp(100.0, 100.0), "vol": 0.01}
        extra = {"volume_mean": None, "trend": np.nan}
        book = {s: {"days": {"d": b}, "inp": {"d": x}, "extra": {"d": extra}}
                for s, b in [("SPY", up), ("QQQ", flat)]}  # fmt: skip
        self.assertEqual(n2.plan("agreement", book), {})
        book["QQQ"]["days"]["d"] = up
        self.assertEqual(n2.plan("agreement", book), {("SPY", "d"): {30: 1}, ("QQQ", "d"): {30: 1}})
        self.assertEqual(n2.plan("none", {"SPY": book["SPY"]}), {("SPY", "d"): {30: 1}})

    def test_volume_confirmation_compares_cumulative_volume_at_the_check(self):
        b = traded(session(np.r_[np.full(29, 100.0), 102.0, np.full(360, 102.0)], volume=10.0))
        x = inp(100.0, 100.0)
        book = {"SPY": {"days": {"d": b}, "inp": {"d": x},
                        "extra": {"d": {"volume_mean": 10.0 * np.arange(1, 391), "trend": 1.0}}}}  # fmt: skip
        self.assertEqual(n2.plan("volume", book), {})  # the usual volume is not above usual
        book["SPY"]["extra"]["d"]["volume_mean"] = 9.9 * np.arange(1, 391)
        self.assertEqual(n2.plan("volume", book), {("SPY", "d"): {30: 1}})

    def test_trend_uses_200_earlier_closes_and_allows_only_its_side(self):
        days = {f"d{k:03d}": session(np.full(390, 100.0 + k)) for k in range(202)}
        got = n2.extras(days)
        self.assertTrue(np.isnan(got["d199"]["trend"]))
        self.assertEqual(got["d200"]["trend"], 1.0)  # 199 above the mean of 0..199
        b = traded(session(np.r_[np.full(29, 100.0), 98.0, np.full(360, 98.0)]))
        book = {"SPY": {"days": {"d": b}, "inp": {"d": inp(100.0, 100.0)},
                        "extra": {"d": {"volume_mean": None, "trend": 1.0}}}}  # fmt: skip
        self.assertEqual(n2.plan("trend", book), {})
        book["SPY"]["extra"]["d"]["trend"] = -1.0
        self.assertEqual(n2.plan("trend", book), {("SPY", "d"): {30: -1}})

    def test_high_vix_reads_the_last_close_before_the_session(self):
        dates = pd.bdate_range("2019-01-01", periods=260).strftime("%Y-%m-%d")
        vix = pd.Series(np.r_[np.full(258, 15.0), 30.0, 10.0], index=dates)
        got = n2.high_vix(vix, [dates[259], "2020-12-31", dates[100]])
        self.assertEqual(got, {dates[259]: True, "2020-12-31": False, dates[100]: False})


class Account(unittest.TestCase):
    def test_a_one_sleeve_book_with_every_minute_is_round_1s_account(self):
        days = {d: traded(b) for d, b in history(30).items()}
        days[sorted(days)[20]] = traded(
            session(np.r_[np.linspace(101.9, 104, 60), np.full(330, 104.0)])
        )
        x = nb.inputs(days, {})
        book = {"SPY": {"days": days, "inp": x, "cost": COST}}
        p = {("SPY", d): n2.changes(n2.targets(days[d], x[d])) for d in days}
        got, _, _ = n2.simulate(
            book, {k: v for k, v in p.items() if v}, "base", calendar=sorted(days)
        )
        want, _ = nb.simulate(days, x, COST, "base")
        self.assertTrue(want.trades.sum() > 0)
        np.testing.assert_allclose(got["return"], want["return"])

    def test_each_sleeve_is_sized_from_equity_over_members(self):
        b = traded(session(np.r_[np.full(29, 100.0), 102.0, np.full(360, 103.0)]))
        x = inp(100.0, 100.0, vol=0.005)  # 0.02 / 0.005 = 4x
        book = {s: {"days": {"d": b}, "inp": {"d": x}, "cost": COST} for s in ["A", "B"]}
        f, ledger, _ = n2.simulate(book, {(s, "d"): {30: 1} for s in book}, "gross", calendar=["d"])
        self.assertEqual(ledger[("A", "d")][0][3], int(np.floor(50_000 * 4 / 100.0)))
        self.assertAlmostEqual(f.loc["d", "gross_pnl"], 2 * 2000 * (103.0 - 102.0))


if __name__ == "__main__":
    unittest.main()
