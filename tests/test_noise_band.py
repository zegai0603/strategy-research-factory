"""Noise-band rule on synthetic minutes: sigma's window, bounds with a dividend, check times,
check price and fill timing, exits and reversals, the forced close, sizing, costs and
borrow, the coin-flip control, and decisions blind to later minutes."""

import unittest

import numpy as np
import pandas as pd

from intraday_research import noise_band as nb

COST = {"commission_per_share": 0.0035, "commission_min": 0.35, "commission_tax": 0.09,
        "other_fees_per_share": 0.001, "friction_bps_per_side": {"gross": 0.0, "base": 2.0},
        "fee_multiple": {"gross": 0.0, "base": 1.0}, "borrow_annual": {"gross": 0.0, "base": 0.03}}  # fmt: skip


def session(path, n=390, volume=100.0):
    """Minute bars whose closes follow `path` (filled flat to n); open = previous close."""
    close = np.full(n, float(path[-1]))
    close[: len(path)] = path
    open_ = np.r_[close[0], close[:-1]]
    return {"open": open_, "close": close, "vwap": close.copy(), "volume": np.full(n, volume)}


def history(k=16, step=0.001, n=390):
    """k quiet sessions: each drifts up `step` a minute for 30 minutes, then flat."""
    days = {}
    for i, d in enumerate(pd.bdate_range("2020-01-02", periods=k).strftime("%Y-%m-%d")):
        base = 100.0 + i * 0.1
        days[d] = session(base * (1 + step * np.minimum(np.arange(n), 30) / 30), n)
    return days


def inp(open_, prev, sigma=0.01, vol=0.01):
    return {"open": open_, "prev_close": prev, "sigma": np.full(400, sigma), "vol": vol}


class Inputs(unittest.TestCase):
    def test_sigma_uses_only_the_14_previous_sessions(self):
        days = history()
        dates = sorted(days)
        got = nb.inputs(days, {})
        self.assertIsNone(got[dates[13]]["sigma"])
        past = np.array([np.abs(days[d]["close"] / days[d]["open"][0] - 1) for d in dates[:14]])
        np.testing.assert_allclose(got[dates[14]]["sigma"][1:391], past.mean(axis=0))
        changed = {**days, dates[14]: session(np.full(390, 50.0)),
                   dates[15]: session(np.full(390, 500.0))}  # fmt: skip
        np.testing.assert_allclose(nb.inputs(changed, {})[dates[14]]["sigma"],
                                   got[dates[14]]["sigma"])  # fmt: skip
        self.assertTrue(np.isnan(got[dates[14]]["vol"]))  # 14 returns need 15 earlier closes
        self.assertTrue(np.isfinite(got[dates[15]]["vol"]))

    def test_previous_close_is_less_the_dividend_going_ex(self):
        days = history()
        dates = sorted(days)
        got = nb.inputs(days, {dates[15]: 1.5})
        self.assertAlmostEqual(got[dates[15]]["prev_close"], days[dates[14]]["close"][-1] - 1.5)


class Rule(unittest.TestCase):
    def test_check_times_on_full_and_13_00_days(self):
        self.assertEqual(nb.checks(390), list(range(30, 361, 30)))  # 10:00 .. 15:30
        self.assertEqual(nb.checks(210), list(range(30, 181, 30)))  # 10:00 .. 12:30

    def test_bounds_use_the_dividend_adjusted_close(self):
        # open 100, previous close 102 before a 1.5 dividend: upper is from max(100, 100.5)
        path = np.r_[np.full(29, 100.0), 101.6, np.full(360, 101.6)]
        b = session(path)
        self.assertEqual(nb.decide(b, inp(100.0, 100.5)), {30: 1})  # 101.6 > 100.5 x 1.01
        self.assertEqual(nb.decide(b, inp(100.0, 102.0)), {})  # 101.6 < 102 x 1.01

    def test_the_check_reads_the_previous_minutes_close_and_fills_at_the_next_open(self):
        path = np.r_[np.full(29, 100.0), 102.0, 90.0, np.full(359, 90.0)]
        b = session(path)
        targets = nb.decide(b, inp(100.0, 100.0))
        self.assertEqual(targets[30], 1)  # close of the 09:59 bar (102), not the 10:00 bar (90)
        spells = nb.session_trades(b, targets, 10)
        self.assertEqual(spells[0][:3], (30, spells[0][1], 1))
        self.assertEqual(b["open"][30], 102.0)  # filled at the 10:00 bar's open
        self.assertEqual(nb.session_trades(b, targets, 10, lag=2)[0][0], 32)

    def test_long_exit_below_the_band_and_a_reversal(self):
        o = 100.0
        b = session(np.r_[np.full(29, o), 102.0, np.full(30, 102.0), 100.5, np.full(329, 100.5)])
        self.assertEqual(nb.decide(b, inp(o, o)), {30: 1, 90: 0})  # 100.5 <= upper 101
        b = session(np.r_[np.full(29, o), 102.0, np.full(30, 102.0), 98.0, np.full(329, 98.0)])
        self.assertEqual(nb.decide(b, inp(o, o)), {30: 1, 90: -1})  # out and short at once

    def test_the_vwap_stop_closes_a_long_and_a_short_still_beyond_the_band(self):
        o = 100.0
        b = session(np.r_[np.full(29, o), 102.0, np.full(30, 102.0), 101.5, np.full(329, 101.5)])
        # by 10:30 VWAP is about 101.9: 101.5 is above the upper bound (101), below VWAP
        b["vwap"][:59] = 100.5
        b["vwap"][59:] = 104.7
        self.assertEqual(nb.decide(b, inp(o, o)), {30: 1, 90: 0})
        b = session(np.r_[np.full(29, o), 98.0, np.full(30, 98.0), 98.5, np.full(329, 98.5)])
        # by 10:30 VWAP is about 98.2: 98.5 is below the lower bound (99), above VWAP
        b["vwap"][:59] = 99.5
        b["vwap"][59:] = 95.6
        self.assertEqual(nb.decide(b, inp(o, o)), {30: -1, 90: 0})

    def test_a_breakout_needs_the_right_side_of_vwap(self):
        o = 100.0
        b = session(np.r_[np.full(29, o), 101.6, np.full(360, 101.6)])
        b["vwap"][:] = 102.0  # above the upper bound (101) but below VWAP: no entry
        self.assertEqual(nb.decide(b, inp(o, o)), {})

    def test_everything_closes_at_the_final_minutes_open(self):
        b = session(np.r_[np.full(29, 100.0), 102.0, np.full(360, 102.0)])
        self.assertEqual(nb.session_trades(b, {30: 1}, 7), [(30, 389, 1, 7)])
        b13 = session(np.r_[np.full(29, 100.0), 102.0, np.full(180, 102.0)], n=210)
        self.assertEqual(nb.session_trades(b13, {30: 1}, 7), [(30, 209, 1, 7)])


class Account(unittest.TestCase):
    def test_sizing_targets_2_percent_with_a_4x_cap_and_whole_shares(self):
        self.assertEqual(nb.shares_for(100_000, inp(100.0, 100.0, vol=0.01)), 2000)
        self.assertEqual(nb.shares_for(100_000, inp(100.0, 100.0, vol=0.002)), 4000)  # capped
        self.assertEqual(nb.shares_for(100_000, inp(300.0, 300.0, vol=0.03)), 222)  # floor

    def test_order_costs_and_a_day_of_borrow_on_a_short_cover(self):
        c = nb.order_cost(1000, 50.0, COST, "base")
        self.assertAlmostEqual(c, 3.5 * 1.09 + 1.0 + 1000 * 50 * 2e-4)
        self.assertAlmostEqual(nb.order_cost(10, 50.0, COST, "base"),
                               0.35 * 1.09 + 0.01 + 10 * 50 * 2e-4)  # fmt: skip
        self.assertAlmostEqual(nb.order_cost(1000, 50.0, COST, "base", covered=1000),
                               c + 1000 * 50 * 0.03 / 360)  # fmt: skip
        self.assertEqual(nb.order_cost(1000, 50.0, COST, "gross", covered=1000), 0.0)

    def test_a_reversal_is_one_order_and_pnl_follows_the_opens(self):
        b = session(np.r_[np.full(30, 100.0), np.full(60, 102.0), np.full(300, 101.0)])
        spells = [(30, 90, 1, 100), (90, 389, -1, 100)]
        pnl, costs = nb.run_day(b, spells, "base", COST)
        o = b["open"]
        self.assertAlmostEqual(pnl, 100 * (o[90] - o[30]) - 100 * (o[389] - o[90]))
        expected = (nb.order_cost(100, o[30], COST, "base")
                    + nb.order_cost(200, o[90], COST, "base")
                    + nb.order_cost(100, o[389], COST, "base", covered=100))  # fmt: skip
        self.assertAlmostEqual(costs, expected)

    def test_the_coin_flip_control_keeps_times_and_shares(self):
        days = history(18)
        dates = sorted(days)
        days[dates[16]] = session(np.r_[np.full(29, 101.6), 110.0, np.full(360, 110.0)])
        x = nb.inputs(days, {})
        _, ledger = nb.simulate(days, x, COST, "gross")
        self.assertTrue(ledger[dates[16]])
        rng = np.random.default_rng(0)
        given = {d: [(a, z, int(rng.choice([-1, 1])), q) for a, z, _, q in s]
                 for d, s in ledger.items()}  # fmt: skip
        _, control = nb.simulate(days, x, COST, "gross", given=given)
        for d in ledger:
            self.assertEqual([(a, z, q) for a, z, _, q in control[d]],
                             [(a, z, q) for a, z, _, q in ledger[d]])  # fmt: skip
            self.assertEqual([s for _, _, s, _ in control[d]], [s for _, _, s, _ in given[d]])

    def test_a_losing_control_keeps_the_rules_leverage_on_its_own_equity(self):
        days = history(40)
        dates = sorted(days)
        for i, d in enumerate(dates[16:], 16):  # breakouts that run on: the rule wins
            up = 1 if i % 2 else -1
            days[d] = session(days[dates[i - 1]]["close"][-1] * (1 + up * 0.02 * np.minimum(
                np.arange(390), 300) / 300))  # fmt: skip
        x = nb.inputs(days, {})
        rule, ledger = nb.simulate(days, x, COST, "gross")
        self.assertTrue(any(ledger.values()))
        given = {
            d: [(a, z, -s, q) for a, z, s, q in sp] for d, sp in ledger.items()
        }  # always wrong
        equity = rule.equity_start.to_dict()
        ctl, cl = nb.simulate(days, x, COST, "gross", given=given, rule_equity=equity)
        self.assertLess(ctl.equity_start.iloc[-1], 0.9 * rule.equity_start.iloc[0])  # it lost
        for d, sp in cl.items():
            for (a, _, _, q), (_, _, _, rq) in zip(sp, ledger[d]):
                o = days[d]["open"][0]
                lev, rlev = q * o / ctl.loc[d, "equity_start"], rq * o / equity[d]
                self.assertLessEqual(lev, rlev + 1e-9)
                self.assertLessEqual(lev, 4.0)
                self.assertGreater(lev, rlev - o / ctl.loc[d, "equity_start"] - 1e-9)  # floor


class Amendment(unittest.TestCase):
    def test_the_held_out_costs_take_the_measured_friction_and_nothing_else(self):
        import json
        import tempfile

        reg = {"costs": {**COST, "friction_bps_per_side": {"gross": 0.0, "base": 2.0}}}
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump({"friction_bps_per_side": {"SPY": {"base": 0.3, "stress": 0.6,
                                                         "harsh": 0.9}}}, f)  # fmt: skip
        got = nb.measured_costs(reg, "SPY", f.name)
        self.assertEqual(got["friction_bps_per_side"],
                         {"gross": 0.0, "base": 0.3, "stress": 0.6, "harsh": 0.9})  # fmt: skip
        self.assertEqual({k: v for k, v in got.items() if k != "friction_bps_per_side"},
                         {k: v for k, v in COST.items() if k != "friction_bps_per_side"})  # fmt: skip
        self.assertEqual(reg["costs"]["friction_bps_per_side"]["base"], 2.0)  # unchanged

    def test_an_unmeasured_friction_refuses_the_held_out_run(self):
        import json
        import tempfile

        unfilled = {k: "FILL AFTER MEASUREMENT" for k in ["base", "stress", "harsh"]}
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump({"friction_bps_per_side": {"SPY": unfilled}}, f)
        with self.assertRaises(ValueError):
            nb.measured_costs({"costs": COST}, "SPY", f.name)


class Causality(unittest.TestCase):
    def test_noise_after_a_check_changes_no_earlier_decision(self):
        rng = np.random.default_rng(1)
        path = 100 * np.exp(np.cumsum(rng.normal(0, 0.002, 390)))
        b = session(path)
        x = inp(path[0], path[0], sigma=0.003)
        full = nb.decide(b, x)
        for t in nb.checks(390):
            noisy = {k: v.copy() for k, v in b.items()}
            for k in ["open", "close", "vwap"]:
                noisy[k][t:] *= rng.uniform(0.9, 1.1, 390 - t)
            noisy["volume"][t:] *= rng.uniform(0.1, 10, 390 - t)
            got = nb.decide(noisy, x)
            self.assertEqual({k: v for k, v in got.items() if k <= t},
                             {k: v for k, v in full.items() if k <= t})  # fmt: skip


if __name__ == "__main__":
    unittest.main()
