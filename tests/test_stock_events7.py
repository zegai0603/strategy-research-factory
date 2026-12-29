"""Round 7 on synthetic prices: the two scores, the top-10% list and its shuffled control, and
a monthly rebalance that trades only the names that change. No request is sent."""

import unittest

import numpy as np
import pandas as pd

from intraday_research import stock_events7 as s7

DAYS = [str(d.date()) for d in pd.bdate_range("2019-01-01", periods=300)]
DDS = {"beta_sessions": 252, "down_sessions": 126, "min_down_days": 40, "min_obs": 220}
POS = {"top_share": 0.1, "max_positions": 50, "weight": 0.02}
COSTS = {"sell_fee_bps": 0.3, "delisting_haircut": {"base": 0.0, "stress": 0.1}}


class Scores(unittest.TestCase):
    def test_momentum_is_the_return_from_252_to_21_sessions_before(self):
        rng = np.random.default_rng(1)
        close = pd.DataFrame(
            100 * np.cumprod(1 + rng.normal(0, 0.01, (300, 3)), axis=0), index=DAYS
        )
        ret = close.pct_change()
        got = s7.momentum(ret, 252, 21, 220)
        d = 280
        np.testing.assert_allclose(got.iloc[d], close.iloc[d - 21] / close.iloc[d - 252] - 1)
        self.assertTrue(got.iloc[240].isna().all())  # 219 returns in the window, not 220
        self.assertTrue(got.iloc[241].notna().all())

    def test_down_day_strength_removes_beta_and_keeps_what_is_left_on_down_days(self):
        rng = np.random.default_rng(2)
        spy = pd.Series(rng.normal(0, 0.01, 300), index=DAYS)
        down = spy < 0
        noise = rng.normal(0, 0.002, 300)
        ret = pd.DataFrame({"low_beta": 0.3 * spy, "high_beta": 1.5 * spy,
                            "holds_up": 1.0 * spy + np.where(down, 0.004, -0.004) + noise})  # fmt: skip
        score, beta = s7.down_day_strength(ret, spy, [299], DDS)
        self.assertAlmostEqual(beta.iloc[299]["low_beta"], 0.3)
        self.assertAlmostEqual(score.iloc[299]["low_beta"], 0.0)
        self.assertAlmostEqual(score.iloc[299]["high_beta"], 0.0)
        self.assertGreater(score.iloc[299]["holds_up"], 0.0)  # its beta absorbs part of it
        few = ret.copy()
        few.iloc[173:299, 0] = np.nan  # no return on any of the last 126 sessions
        self.assertTrue(np.isnan(s7.down_day_strength(few, spy, [299], DDS)[0].iloc[299, 0]))


class Lists(unittest.TestCase):
    def test_the_top_tenth_of_eligible_members_capped_at_50(self):
        cols = [f"S{k:03d}" for k in range(700)]
        score = pd.DataFrame([np.arange(700.0)], index=["d"], columns=cols)
        elig = pd.DataFrame([np.arange(700) >= 100], index=["d"], columns=cols)
        got = s7.targets(score, elig, [0], POS)[0]
        self.assertEqual([t for t, _ in got], [f"S{k:03d}" for k in range(699, 649, -1)])
        elig.iloc[0, :] = np.arange(700) >= 455  # 245 eligible: the top 24
        self.assertEqual(len(s7.targets(score, elig, [0], POS)[0]), 24)

    def test_the_control_shuffles_scores_only_among_eligible_members(self):
        cols = [f"S{k}" for k in range(200)]
        score = pd.DataFrame([np.arange(200.0)], columns=cols)
        elig = pd.DataFrame([np.arange(200) < 100], columns=cols)
        got = s7.targets(score, elig, [0], POS, np.random.default_rng(0))[0]
        self.assertEqual(len(got), 10)
        self.assertTrue(all(int(t[1:]) < 100 for t, _ in got))
        self.assertNotEqual([t for t, _ in got], [f"S{k}" for k in range(99, 89, -1)])


class Account(unittest.TestCase):
    def setUp(self):
        self.days = DAYS[:6]
        self.close = pd.DataFrame({"A": 10.0, "B": 20.0, "C": 30.0}, index=self.days)
        self.slip = self.close * 0 + 0.001
        self.rules = {"positions": POS, "costs": COSTS}

    def test_only_the_names_that_change_are_traded(self):
        tg = {0: [("A", 2), ("B", 1)], 3: [("B", 2), ("C", 1)]}
        self.close.loc[self.days[1:], "B"] = 22.0
        r = s7.simulate(self.days, self.close, self.close, tg, self.rules, "base", "close",
                        self.slip, np.array([5, 5, 5]))  # fmt: skip
        self.assertAlmostEqual(r.traded.iloc[0], 0.04)
        # day 3: A sold (0.02, unchanged price), C bought at 2% of equity; B untouched
        eq = r.equity.iloc[2]
        self.assertAlmostEqual(r.traded.iloc[3], 0.02 + 0.02 * eq)
        self.assertAlmostEqual(r.costs.iloc[3], 0.02 * (0.001 + 0.3e-4) + 0.02 * eq * 0.001)
        self.assertEqual(r.positions.iloc[3], 2)
        self.assertAlmostEqual(r.long.iloc[3], 0.022 + 0.02 * eq)

    def test_a_delisted_long_is_closed_with_the_haircut(self):
        r = s7.simulate(self.days, self.close, self.close, {0: [("A", 1)]}, self.rules, "stress",
                        "close", self.slip, np.array([2, 5, 5]))  # fmt: skip
        self.assertAlmostEqual(r.delisted.iloc[3], 0.1 * 0.02)
        self.assertEqual(r.positions.iloc[3], 0)


if __name__ == "__main__":
    unittest.main()
