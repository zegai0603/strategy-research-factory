"""Round 4 rules: the spread estimate, correlation peers fixed by month, peer-relative
breakaways, and the account with per-stock costs and delistings. Fixtures are synthetic;
no snapshot is read."""

import unittest

import numpy as np
import pandas as pd

from intraday_research import stock_events4 as s4

RULES = {"peers": {"k": 2, "lookback": 60, "min_obs": 50, "min_peers": 2},
         "breakaway": {"window": 3, "threshold": 3.0}}  # fmt: skip
COSTS = {"slippage": {"base": {"floor_bps": 2.0, "half_spread_multiple": 1.0},
                      "stress": {"floor_bps": 5.0, "half_spread_multiple": 1.5}},
         "sell_fee_bps": 0.0, "borrow": {"base": 0.0, "stress": 0.0},
         "delisting_haircut": {"base": 0.0, "stress": 0.10}}  # fmt: skip


def days(n, start="2018-01-01"):
    return [str(d.date()) for d in pd.bdate_range(start, periods=n)]


class Spread(unittest.TestCase):
    def test_a_close_bouncing_between_bid_and_ask_gives_its_half_spread(self):
        idx = days(200)
        rng = np.random.default_rng(0)
        mid = 50 * np.exp(np.cumsum(rng.normal(0, 0.0005, 200)))
        half = 0.002
        close = mid * (1 + half * rng.choice([-1, 1], 200))
        px = {"close": pd.DataFrame({"A": close, "Z": mid}, index=idx),
              "high": pd.DataFrame({"A": mid * (1 + half), "Z": mid}, index=idx),
              "low": pd.DataFrame({"A": mid * (1 - half), "Z": mid}, index=idx)}  # fmt: skip
        h = s4.half_spread(px)
        self.assertTrue(h.iloc[:48].isna().all().all())
        self.assertAlmostEqual(float(h.A.iloc[-1]), half, delta=0.0007)
        self.assertEqual(float(h.Z.iloc[-1]), 0.0)

    def test_slippage_takes_the_larger_of_the_floor_and_the_multiple(self):
        h = pd.DataFrame({"A": [0.0001, 0.001]})
        np.testing.assert_allclose(s4.slippage(h, "stress", COSTS).A, [0.0005, 0.0015])
        np.testing.assert_allclose(s4.slippage(h, "delay", COSTS).A, [0.0002, 0.001])
        self.assertEqual(float(s4.slippage(h, "gross", COSTS).A.sum()), 0.0)


class Peers(unittest.TestCase):
    def setUp(self):
        self.idx = days(140)
        rng = np.random.default_rng(1)
        f1, f2 = rng.normal(0, 0.01, 140), rng.normal(0, 0.01, 140)
        noise = lambda: rng.normal(0, 0.002, 140)
        self.ret = pd.DataFrame({"A": f1 + noise(), "B": f1 + noise(), "C": f1 + noise(),
                                 "D": f2 + noise(), "E": f2 + noise(), "F": f2 + noise()},
                                index=self.idx)  # fmt: skip
        self.member = pd.DataFrame(True, index=self.idx, columns=self.ret.columns)

    def test_peers_are_the_most_correlated_other_members(self):
        start = self.idx.index("2018-03-01")
        cols, peers = s4.peer_sets(self.ret, self.member, start, k=2, lookback=60, min_obs=40)
        names = self.ret.columns
        got = {names[c]: sorted(names[p]) for c, p in zip(cols, peers)}
        self.assertEqual(got["A"], ["B", "C"])
        self.assertEqual(got["E"], ["D", "F"])

    def test_random_peers_exclude_the_stock_itself(self):
        start = self.idx.index("2018-03-01")
        cols, peers = s4.peer_sets(self.ret, self.member, start, 2, 60, 40,
                                   np.random.default_rng(0))  # fmt: skip
        self.assertTrue(all(c not in p for c, p in zip(cols, peers)))

    def test_a_breakaway_from_its_peers_is_faded(self):
        ret = self.ret.copy()
        gap = ret * 0.0
        d = self.idx.index("2018-06-01")
        ret.iloc[d - 2 : d + 1, 0] += 0.04  # A runs away from B and C over 3 sessions
        ex, gx, z = s4.peer_frames(ret, gap, self.member, self.idx, RULES)
        self.assertAlmostEqual(ex.iloc[d, 0], ret.iloc[d, 0] - ret.iloc[d, 1:3].mean())
        elig = self.member.copy()
        sig = s4.breakaway_signals(ex, gx, z, elig, RULES)
        self.assertIn(("A", -1), [(t, s) for t, s, _ in sig.get(d, [])])
        longs = s4.breakaway_signals(ex, gx, z, elig, RULES, side=1).get(d, [])
        self.assertEqual({(t, s) for t, s, _ in longs}, {("B", 1), ("C", 1)})  # A's peers lag
        gx2 = ex.copy()  # the same move made by overnight gaps is skipped
        self.assertNotIn("A", [t for t, _, _ in
                               s4.breakaway_signals(ex, gx2, z, elig, RULES).get(d, [])])  # fmt: skip

    def test_a_month_uses_only_its_own_peers(self):
        ret = self.ret.copy()
        ex, _, _ = s4.peer_frames(ret, ret * 0.0, self.member, self.idx, RULES)
        d = self.idx.index("2018-05-01")  # first session of May
        before = s4.peer_frames(ret.iloc[: d + 1], ret.iloc[: d + 1] * 0.0,
                                self.member.iloc[: d + 1], self.idx[: d + 1], RULES)[0]  # fmt: skip
        np.testing.assert_allclose(ex.iloc[d].to_numpy(), before.iloc[d].to_numpy())


class Account(unittest.TestCase):
    def setUp(self):
        self.idx = days(10)
        self.close = pd.DataFrame({"A": [10.0] * 10, "B": [20.0] * 4 + [np.nan] * 6},
                                  index=self.idx)  # fmt: skip
        self.rules = {"positions": {"weight": 0.1, "max_positions": 10, "hold_sessions": 5},
                      "costs": COSTS}  # fmt: skip
        self.last_bar = np.array([9, 3])

    def book(self, sig, scenario, slip=0.0, rules=None):
        slip = pd.DataFrame(slip, index=self.idx, columns=self.close.columns)
        return s4.simulate(self.idx, self.close, self.close, sig, rules or self.rules, scenario,
                           "close", slip, self.last_bar)  # fmt: skip

    def test_a_delisted_long_is_closed_at_its_last_close_less_the_haircut(self):
        sig = {1: [("B", 1, 1.0)]}
        base, stress = self.book(sig, "base"), self.book(sig, "stress")
        self.assertAlmostEqual(base.equity.iloc[-1], 1.0)
        self.assertAlmostEqual(stress.equity.iloc[-1], 1.0 - 0.1 * 0.10)
        self.assertEqual(int(stress.positions.iloc[4]), 0)  # closed on session 4

    def test_costs_are_charged_per_stock(self):
        sig = {1: [("A", 1, 1.0)]}
        r = self.book(sig, "base", slip=0.01)
        self.assertAlmostEqual(r.equity.iloc[-1], 1.0 - 2 * 0.1 * 0.01, places=4)

    def test_at_most_one_new_position_a_side_a_session(self):
        close = pd.DataFrame(10.0, index=self.idx, columns=list("ABCD"))
        rules = {"positions": {**self.rules["positions"], "entries_per_side": 1},
                 "costs": COSTS}  # fmt: skip
        sig = {1: [("A", 1, 4.0), ("B", 1, 3.0), ("C", -1, 2.0), ("D", -1, 1.0)]}
        slip = pd.DataFrame(0.0, index=self.idx, columns=close.columns)
        r = s4.simulate(self.idx, close, close, sig, rules, "base", "close", slip,
                        np.full(4, 9))  # fmt: skip
        self.assertEqual(int(r.positions.iloc[1]), 2)


if __name__ == "__main__":
    unittest.main()
