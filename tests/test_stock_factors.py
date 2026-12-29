"""Slow factor rules: causality, skip month, eligibility, holding and controls.

Fixtures are synthetic returns and never research evidence.
"""

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

import exchange_calendars as xc
import numpy as np
import pandas as pd

from intraday_research.stock_factors import (
    REGISTRATION,
    equal_weight,
    factor_scores,
    hold,
    month_ends,
    select,
)
from intraday_research.strategy_factory import simulate_daily_account

REG = json.loads(Path(REGISTRATION).read_text())
ELIGIBILITY = {**REG["eligibility"], "min_eligible": 10}
DAYS = [str(d.date()) for d in xc.get_calendar("XNYS").sessions_in_range("2015-01-02",
                                                                         "2017-06-30")]  # fmt: skip
ENDS = np.flatnonzero(month_ends(pd.Index(DAYS)))


def synthetic(n=40, seed=0, shock_after=None):
    """Market plus noise of different sizes per stock."""
    rng = np.random.default_rng(seed)
    T = len(DAYS)
    ret = rng.normal(0.0004, 0.01, (T, 1)) + rng.normal(0, 1, (T, n)) * np.linspace(0.005, 0.03, n)
    if shock_after is not None:
        ret[np.asarray(DAYS) >= shock_after, :5] += 0.05
    cc = pd.DataFrame(ret, index=DAYS, columns=[f"S{k:02d}" for k in range(n)])
    return cc, pd.DataFrame(True, index=DAYS, columns=cc.columns)


def scores(cc, mask):
    return factor_scores(cc, mask, REG["factors"], ELIGIBILITY)


class StockFactorChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cc, cls.mask = synthetic()
        cls.scores = scores(cls.cc, cls.mask)

    def test_future_returns_never_change_earlier_scores_or_baskets(self):
        shocked, _ = synthetic(shock_after="2016-09-01")
        later = scores(shocked, self.mask)
        before = np.asarray(DAYS) < "2016-09-01"
        for name in self.scores:
            np.testing.assert_array_equal(self.scores[name][before], later[name][before])
            a = select(self.scores[name], 5, True, 0.5)
            b = select(later[name], 5, True, 0.5)
            np.testing.assert_array_equal(a[before], b[before])
        self.assertFalse(np.isnan(later["momentum"][~before]).all())

    def test_momentum_skips_the_latest_month(self):
        cc = self.cc * 0
        t = ENDS[ENDS >= 251][2]
        cc.iloc[t - 100, 3] = 0.5
        cc.iloc[t - 5, 7] = 0.8
        mom = scores(cc, self.mask)["momentum"]
        self.assertAlmostEqual(mom[t, 3], 0.5)
        self.assertAlmostEqual(mom[t, 7], 0.0)
        self.assertEqual(np.nanargmax(mom[t]), 3)
        self.assertTrue(np.isnan(mom[t - 1]).all())

    def test_low_volatility_prefers_calm_stocks_and_excludes_ineligible(self):
        cc, mask = self.cc.copy(), self.mask.copy()
        t = ENDS[ENDS >= 251][-1]
        mask.iloc[t, 0] = False
        cc.iloc[t - 30 : t - 10, 1] = np.nan
        low = scores(cc, mask)["low_volatility"]
        self.assertTrue(np.isnan(low[t, :2]).all())
        self.assertEqual(np.nanargmax(low[t]), 2)
        self.assertTrue(np.isnan(low[:250]).all())

    def test_baskets_trade_only_after_month_ends(self):
        score = self.scores["combined"]
        decided = ~np.isnan(score).all(1)
        ret = self.cc.to_numpy()
        w = hold(select(score, 10, False, 1.0), decided, ret)
        sessions = pd.DataFrame({"split": "development"}, index=DAYS)
        opens = pd.DataFrame(np.cumprod(1 + ret, 0) * 50, index=DAYS)
        engine = SimpleNamespace(panel=SimpleNamespace(sessions=sessions, open=opens), ret=ret)
        plan = {"costs": REG["costs"], "portfolio": REG["portfolio"]}
        daily = simulate_daily_account(engine, w, plan, "base")
        traded = daily.traded_notional.to_numpy() > 0
        np.testing.assert_array_equal(traded[1:], decided[:-1])
        np.testing.assert_allclose(w[decided.argmax() :].sum(1), 1.0)

    def test_sides_benchmark_and_controls(self):
        score = self.scores["momentum"]
        live = ~np.isnan(score).all(1)
        ls = select(score, 5, True, 0.5)[live]
        np.testing.assert_allclose(ls.sum(1), 0, atol=1e-12)
        np.testing.assert_allclose(np.abs(ls).sum(1), 1.0)
        np.testing.assert_allclose(equal_weight(score)[live].sum(1), 1.0)
        control = select(score, 5, False, 1.0, np.random.default_rng(0))[live]
        rule = select(score, 5, False, 1.0)[live]
        self.assertTrue((~np.isnan(score[live][control > 0])).all())
        self.assertFalse(np.array_equal(control, rule))


if __name__ == "__main__":
    unittest.main()
