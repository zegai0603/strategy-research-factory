"""Stock relationships rules: causality, bands, pair books and controls.

Fixtures are synthetic factor-plus-noise returns and never research evidence.
"""

import json
import unittest
from pathlib import Path

import exchange_calendars as xc
import numpy as np
import pandas as pd

from intraday_research.stock_relationships import (
    REGISTRATION,
    band_weights,
    closest_pairs,
    pair_weights,
    relabelled,
    residual_scores,
)

REG = json.loads(Path(REGISTRATION).read_text())
DAYS = [str(d.date()) for d in xc.get_calendar("XNYS").sessions_in_range("2015-01-02",
                                                                         "2017-06-30")]  # fmt: skip


def synthetic(n=60, seed=0, shock_after=None):
    """Returns from three factors plus mean-reverting noise; one twin share class."""
    rng = np.random.default_rng(seed)
    T = len(DAYS)
    factors = rng.normal(0, 0.01, (T, 3))
    loads = rng.normal(1, 0.3, (3, n))
    noise = np.zeros((T, n))
    for t in range(1, T):
        noise[t] = 0.7 * noise[t - 1] + rng.normal(0, 0.01, n)
    level = factors @ loads + noise
    ret = np.diff(np.r_[np.zeros((1, n)), level], axis=0) + 0.0003
    ret[:, 1] = ret[:, 0] + rng.normal(0, 0.0005, T)
    if shock_after is not None:
        ret[np.asarray(DAYS) >= shock_after] += 0.03
    cc = pd.DataFrame(ret, index=DAYS, columns=[f"S{k:02d}" for k in range(n)])
    return cc, pd.DataFrame(True, index=DAYS, columns=cc.columns)


class StockRelationshipChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cc, cls.mask = synthetic()
        cls.shocked, _ = synthetic(shock_after="2016-09-01")
        cls.scores = residual_scores(cls.cc, cls.mask, 3, REG["residual"], REG["eligibility"])

    def test_future_returns_never_change_earlier_scores_or_pairs(self):
        later = residual_scores(self.shocked, self.mask, 3, REG["residual"], REG["eligibility"])
        before = np.asarray(DAYS) < "2016-09-01"
        np.testing.assert_array_equal(self.scores[before], later[before])
        a = pair_weights(self.cc, self.mask, REG["pairs"], 5)
        b = pair_weights(self.shocked, self.mask, REG["pairs"], 5)
        np.testing.assert_array_equal(a[before], b[before])

    def test_scores_start_after_a_year_of_history_and_exclude_non_members(self):
        mask = self.mask.copy()
        mask.loc["2016-06-01":, "S05"] = False
        S = residual_scores(self.cc, mask, 3, REG["residual"], REG["eligibility"])
        self.assertTrue(np.isnan(S[:251]).all())
        self.assertGreater((~np.isnan(S[251:])).mean(), 0.5)
        self.assertTrue(np.isnan(S[np.asarray(DAYS) >= "2016-06-01", 5]).all())

    def test_bands_open_and_close_and_sides_are_balanced(self):
        rules = {**REG["residual"], "min_positions_per_side": 1}
        S = np.array([[-1.3, 1.3], [-0.6, 0.8], [-0.4, 0.7], [np.nan, 2.0]])
        w = band_weights(S, rules)
        np.testing.assert_array_equal(w, [[1, -1], [1, -1], [0, 0], [0, 0]])
        w = band_weights(self.scores, REG["residual"])
        live = np.abs(w).sum(1) > 0
        np.testing.assert_allclose(w[live].sum(1), 0, atol=1e-12)
        np.testing.assert_allclose(np.abs(w[live]).sum(1), 2.0)

    def test_pairs_skip_share_classes_stay_under_the_cap_and_six_books(self):
        P = np.cumprod(1 + self.cc.iloc[:252].to_numpy(), 0)
        i, j = closest_pairs(P, 5, REG["pairs"]["max_return_correlation"])
        self.assertNotIn((0, 1), set(zip(i, j)))
        w = pair_weights(self.cc, self.mask, REG["pairs"], 5)
        self.assertLessEqual(np.abs(w).sum(1).max(), 2.0 + 1e-12)
        np.testing.assert_allclose(w.sum(1), 0, atol=1e-12)
        self.assertTrue((np.abs(w).sum(1) > 0).any())

    def test_controls_keep_eligibility_and_differ_from_the_rule(self):
        control = relabelled(self.scores, 0)
        np.testing.assert_array_equal(np.isnan(control), np.isnan(self.scores))
        self.assertFalse(np.array_equal(np.nan_to_num(control), np.nan_to_num(self.scores)))
        random = pair_weights(self.cc, self.mask, REG["pairs"], 5, seed=0)
        self.assertFalse(np.array_equal(random, pair_weights(self.cc, self.mask, REG["pairs"],
                                                             5)))  # fmt: skip


if __name__ == "__main__":
    unittest.main()
