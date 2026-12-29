"""Round 2 rules: short-sale pressure timing, group capitulation events, the learned ranker's
target alignment, refits and absence of look-ahead. Fixtures are synthetic; no snapshot is
read.
"""

import unittest

import numpy as np
import pandas as pd

from intraday_research import stock_events2 as s2

NUMBERS = {"z": -2.5, "breadth": 0.8, "gap_sessions": 5, "laggards": 5}


def days(n, start="2016-01-04"):
    return [str(d.date()) for d in pd.bdate_range(start, periods=n)]


def panel(n, k, seed=0, scale=0.01):
    rng = np.random.default_rng(seed)
    return pd.DataFrame(rng.normal(0, scale, (n, k)), index=days(n),
                        columns=[f"S{i:02d}" for i in range(k)])  # fmt: skip


class Pressure(unittest.TestCase):
    def test_a_short_ratio_spike_counts_from_the_next_session_only(self):
        ratio = 0.45 + panel(120, 3, scale=0.01)
        ratio.iloc[100, 0] = 0.9
        p = s2.pressure(ratio)
        self.assertLess(abs(p.iloc[100, 0]), 2)  # the spike's own session cannot use it
        self.assertGreater(p.iloc[101, 0], 5)
        self.assertGreater(p.iloc[105, 0], 5)
        self.assertLess(p.iloc[106, 0], 2)

    def test_signals_short_high_buy_low_and_the_control_keeps_the_count(self):
        idx = days(3)
        p = pd.DataFrame([[3.0, -2.5, 0.1, np.nan], [0.0, 0.0, 0.0, 0.0], [2.0, 1.0, -1.0, 9]],
                         index=idx, columns=list("ABCD"))  # fmt: skip
        elig = pd.DataFrame(True, index=idx, columns=list("ABCD"))
        elig.iloc[2, 3] = False
        sig = s2.pressure_signals(p, elig, 2.0)
        self.assertEqual(sorted(sig[0]), [("A", -1, 3.0), ("B", 1, 2.5)])
        self.assertNotIn(1, sig)
        self.assertEqual(sig[2], [("A", -1, 2.0)])  # D is not eligible
        ctl = s2.pressure_signals(p, elig, 2.0, np.random.default_rng(1))
        self.assertEqual({d: len(v) for d, v in ctl.items()}, {0: 2, 2: 1})


class Capitulation(unittest.TestCase):
    def setUp(self):
        self.ret = panel(200, 8, seed=2)
        self.ret.iloc[140:150] = self.ret.iloc[140:150].abs()
        self.cols = list(self.ret.columns)
        for d in (150, 151, 152, 154):
            self.ret.iloc[d] = -0.04
        self.ret.iloc[152, 0] = -0.10
        self.on = pd.DataFrame(True, index=self.ret.index, columns=self.cols)
        self.groups = [{"name": "g", "tickers": self.cols}]

    def test_a_group_wide_fall_is_one_event_and_buys_the_members(self):
        found = s2.capitulation_events(self.groups, self.on, self.ret, NUMBERS)
        events = found["g"][0]
        self.assertIn(150, events)
        self.assertFalse(any(150 < e <= 155 for e in events))  # one event per run of falls
        sig = s2.capitulation_signals(found, list(self.ret.index))
        self.assertEqual(len(sig[150]), 8)
        self.assertTrue(all(side == 1 for _, side, _ in sig[150]))
        lag = s2.capitulation_signals(found, list(self.ret.index), laggards=5)
        self.assertEqual(len(lag[150]), 5)

    def test_the_control_moves_events_within_their_year(self):
        found = s2.capitulation_events(self.groups, self.on, self.ret, NUMBERS)
        n = len(found["g"][0])
        sig = s2.capitulation_signals(found, list(self.ret.index), rng=np.random.default_rng(3))
        self.assertEqual(len(sig), n)
        self.assertTrue(all(self.ret.index[d][:4] == "2016" for d in sig))


class Learned(unittest.TestCase):
    def test_target_is_the_next_five_sessions_against_the_cross_section(self):
        ret = panel(40, 5, seed=4, scale=0.0)
        ret.iloc[20, 0] = 0.10
        elig = pd.DataFrame(True, index=ret.index, columns=ret.columns)
        y = s2.forward_target(ret, elig)
        self.assertEqual([y.iloc[d].idxmax() for d in range(15, 20)], ["S00"] * 5)
        self.assertNotEqual(y.iloc[20, 0], 1.0)
        self.assertTrue(y.iloc[35:].isna().all().all())

    def test_features_at_a_session_do_not_change_with_later_data(self):
        n, k = 300, 6
        rng = np.random.default_rng(5)
        close = pd.DataFrame(50 * np.exp(np.cumsum(rng.normal(0, 0.01, (n, k)), axis=0)),
                             index=days(n), columns=[f"S{i}" for i in range(k)])  # fmt: skip
        px = {"close": close, "open": close.shift(1).fillna(close) * 1.001,
              "high": close * 1.01, "low": close * 0.99,
              "volume": close * 0 + rng.integers(1e5, 2e5, (n, k))}  # fmt: skip
        ret = close.pct_change()
        spy = ret.mean(axis=1)
        zero = close * 0
        groups_of = {t: "g" for t in close.columns}
        group_ret = {"g": ret.mean(axis=1)}
        ratio = 0.4 + zero + rng.normal(0, 0.02, (n, k))
        full = s2.learned_features(px, ret, spy, groups_of, group_ret, (zero, zero, zero), ratio,
                                   s2.pressure(ratio))  # fmt: skip
        t = 250
        cut = {kk: v.iloc[: t + 1] for kk, v in px.items()}
        part = s2.learned_features(cut, ret.iloc[: t + 1], spy.iloc[: t + 1], groups_of,
                                   {"g": group_ret["g"].iloc[: t + 1]},
                                   (zero.iloc[: t + 1],) * 3, ratio.iloc[: t + 1],
                                   s2.pressure(ratio.iloc[: t + 1]))  # fmt: skip
        for name in full:
            a, b = full[name].iloc[t], part[name].iloc[t]
            np.testing.assert_allclose(a.to_numpy(float), b.to_numpy(float), err_msg=name)

    def test_a_predictive_feature_is_learned_and_shuffled_targets_lose_it(self):
        n, k = 700, 60
        idx = days(n)
        rng = np.random.default_rng(6)
        signal = pd.DataFrame(rng.normal(0, 1, (n, k)), index=idx,
                              columns=[f"S{i:02d}" for i in range(k)])  # fmt: skip
        noise = pd.DataFrame(rng.normal(0, 1, (n, k)), index=idx, columns=signal.columns)
        ret = 0.01 * signal.shift(1).fillna(0) + 0.01 * noise
        elig = pd.DataFrame(True, index=idx, columns=signal.columns)
        feats = {"dist200": signal, "noise": noise.shift(1)}
        ranked, first = s2.ranked_features(feats, elig)
        target = s2.forward_target(ret, elig, horizon=1)
        model = {"max_iter": 50, "max_depth": 2, "min_samples_leaf": 50, "random_state": 0}
        nums = {"every": 1, "per_side": 5, "horizon": 1}
        year = idx[-1][:4]
        sig = s2.learned_signals(ranked, first, target, elig, idx, [year], model, nums)
        start = next(i for i, d in enumerate(idx) if d[:4] == year)
        self.assertEqual(min(sig), start)
        S = signal.to_numpy()
        col = {c: i for i, c in enumerate(signal.columns)}
        longs = [S[d, col[t]] for d, es in sig.items() for t, side, _ in es if side > 0]
        shorts = [S[d, col[t]] for d, es in sig.items() for t, side, _ in es if side < 0]
        self.assertGreater(np.mean(longs) - np.mean(shorts), 2.0)
        ctl = s2.learned_signals(ranked, first, target, elig, idx, [year], model, nums,
                                 np.random.default_rng(0))  # fmt: skip
        cl = [S[d, col[t]] for d, es in ctl.items() for t, side, _ in es if side > 0]
        cs = [S[d, col[t]] for d, es in ctl.items() for t, side, _ in es if side < 0]
        self.assertLess(abs(np.mean(cl) - np.mean(cs)), 1.0)


if __name__ == "__main__":
    unittest.main()
