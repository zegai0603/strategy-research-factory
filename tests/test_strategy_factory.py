"""Strategy-factory causality, accounting and overfitting-statistic checks.

Fixtures are synthetic random walks and never research evidence.
"""

import copy
import json
import tempfile
import unittest
from pathlib import Path

import exchange_calendars as xc
import numpy as np
import pandas as pd

from intraday_research.factory_data import label_sessions, load_daily_panel, load_panel
from intraday_research.factory_selection import (
    deflated_sharpe,
    expected_max_sharpe,
    layered_weights,
    pbo,
)
from intraday_research.factory_strategies import daily_positions, generate, generate_daily
from intraday_research.strategy_factory import (
    DailyEngine,
    Engine,
    order_fees,
    score,
    select,
    simulate_account,
    simulate_daily_account,
)

PLAN = json.loads(Path("config/strategy_factory.json").read_text())
SYMBOLS = PLAN["symbols"]
DAILY = json.loads(Path("config/strategy_factory_daily.json").read_text())


def write_minutes(folder, start="2024-01-02", end="2024-01-31", seed=0, shock_after=None):
    rng = np.random.default_rng(seed)
    cal = xc.get_calendar("XNYS", start=start, end=end)
    rows = []
    for _, row in cal.schedule.loc[start:end].iterrows():
        index = pd.date_range(row.open, row.close, freq="min", inclusive="left")
        for k, sym in enumerate(SYMBOLS):
            steps = rng.normal(0, 4e-4, len(index))
            if shock_after is not None:
                steps[index >= shock_after] += 0.01
            close = (100 + 20 * k) * np.exp(np.cumsum(steps))
            frame = pd.DataFrame({"symbol": sym, "timestamp": index, "close": close})
            frame["open"] = np.r_[close[0], close[:-1]]
            frame["high"] = frame[["open", "close"]].max(axis=1) * 1.0001
            frame["low"] = frame[["open", "close"]].min(axis=1) * 0.9999
            frame["volume"] = rng.integers(100, 10_000, len(index))
            frame["vwap"] = (frame.high + frame.low) / 2
            rows.append(frame)
    frame = pd.concat(rows)
    folder.mkdir(parents=True, exist_ok=True)
    for sym, part in frame.groupby("symbol"):
        part.to_parquet(folder / f"{sym}.parquet", index=False)


def plan_for(folder):
    plan = copy.deepcopy(PLAN)
    plan["data"] = [str(folder)]
    plan["splits"] = {"validation": ["2024-01-22", "2024-01-25"],
                      "test": ["2024-01-26", "2024-01-31"]}  # fmt: skip
    plan["gates"]["min_active_days"] = 1
    return plan


class FactoryChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        write_minutes(root / "a")
        cls.plan = plan_for(root / "a")
        cls.panel = load_panel(cls.plan)
        cls.engine = Engine(cls.panel, cls.plan)
        cut = pd.Timestamp("2024-01-17 12:00", tz="America/New_York")
        write_minutes(root / "b", shock_after=cut.tz_convert("UTC"))
        cls.cut = cut
        cls.shocked = Engine(load_panel(plan_for(root / "b")), cls.plan)
        specs = generate(SYMBOLS, PLAN["bar_minutes"])
        seen, cls.sample = set(), []
        for spec in specs:
            if (spec.family, spec.minutes) not in seen:
                seen.add((spec.family, spec.minutes))
                cls.sample.append(spec)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_future_prices_never_change_earlier_positions(self):
        index = self.engine.grid.close.index
        before = index < self.cut
        days = self.panel.sessions.index < "2024-01-17"
        for spec in self.sample:
            a, b = self.engine.legs(spec), self.shocked.legs(spec)
            for sym in a:
                if spec.horizon == "overnight":
                    np.testing.assert_array_equal(a[sym][days], b[sym][days], spec.name)
                else:
                    np.testing.assert_array_equal(a[sym][before], b[sym][before], spec.name)

    def test_intraday_rules_are_flat_at_every_close(self):
        last = self.engine.grid.last
        for spec in self.sample:
            if spec.horizon == "intraday":
                for p in self.engine.legs(spec).values():
                    self.assertTrue((p[last] == 0).all(), spec.name)
                    self.assertTrue(set(np.unique(np.abs(p))) <= {0.0, 0.5, 1.0}, spec.name)

    def test_coarse_decisions_start_at_their_bar_close(self):
        spec = next(s for s in self.sample if s.family == "clock")
        p = self.engine.legs(spec)[spec.symbols[0]]
        minutes = self.engine.grid.minutes_from_open
        start = spec.get("start")
        live = minutes[p != 0]
        self.assertTrue(len(live) and live.min() >= start - 5 and live.max() < start + 30)

    def test_account_charges_fees_slippage_and_matches_returns(self):
        e = self.engine
        intraday = np.zeros(e.grid.close.shape)
        intraday[:, 0] = 1.0
        intraday[e.grid.last] = 0.0
        nightly = np.zeros(self.panel.day_close.shape)
        daily = simulate_account(e, intraday, nightly, self.plan, "base")
        first = daily.iloc[0]
        rows = e.grid.code == 0
        expected = first.equity_start * e.ret[rows, 0].sum()
        self.assertAlmostEqual(first.gross_pnl, expected, places=6)
        open_px, close_px = e.grid.close.iloc[0, 0], e.grid.close[rows].iloc[-1, 0]
        shares = np.array([first.equity_start / open_px, first.equity_start / close_px])
        self.assertAlmostEqual(first.fees, order_fees(self.plan["costs"], shares).sum(), places=6)
        slip = self.plan["costs"]["slippage_bps"]["base"] / 1e4
        self.assertAlmostEqual(first.slippage, slip * 2 * first.equity_start, places=6)
        self.assertAlmostEqual(first.net_pnl, first.gross_pnl - first.fees - first.slippage
                               - first.borrow, places=6)  # fmt: skip

    def test_selection_ignores_validation_and_test_returns(self):
        specs = self.sample
        days = self.panel.sessions.index
        rng = np.random.default_rng(3)
        base = pd.DataFrame(rng.normal(2e-4, 1e-3, (len(days), len(specs))), index=days,
                            columns=[s.name for s in specs])  # fmt: skip
        returns = {k: base.copy() for k in ["base", "stress", "delay"]}
        table = pd.DataFrame({"family": [s.family for s in specs], "sleeve": [s.sleeve for s in
                              specs], "active": [np.ones(len(days), bool)] * len(specs)},
                             index=base.columns)  # fmt: skip
        plan = copy.deepcopy(self.plan)
        plan["gates"].update(min_sharpe=-99, min_stress_sharpe=-99, min_delay_sharpe=-99,
                             min_positive_blocks=0)  # fmt: skip
        s = self.panel.sessions
        first = select(score(table, returns, s, plan["gates"])[0], returns, s, plan)
        later = s.split != "in_sample"
        changed = {k: v.copy() for k, v in returns.items()}
        for v in changed.values():
            v.loc[later] = rng.normal(0, 1e-2, (later.sum(), v.shape[1]))
        second = select(score(table, changed, s, plan["gates"])[0], changed, s, plan)
        self.assertEqual(first[0], second[0])
        pd.testing.assert_series_equal(first[1], second[1])

    def test_dropped_sessions_do_not_split_blocks(self):
        present = [str(d.date()) for d in xc.get_calendar("XNYS").sessions_in_range(
            "2023-01-03", "2023-12-29")]  # fmt: skip
        kept = [d for d in present if not "2023-05-01" <= d <= "2023-05-19"]
        splits = {"validation": ["2023-11-01", "2023-11-30"], "test": ["2023-12-01", "2023-12-29"]}
        s = label_sessions(kept, splits, present)
        self.assertEqual(sorted(s.block.unique()), ["2023Q1", "2023Q2", "2023Q3", "2023Q4"])
        self.assertFalse(s.consecutive["2023-05-22"])
        self.assertTrue(s.consecutive["2023-05-23"])

    def test_reserved_holdout_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_minutes(Path(tmp), start="2026-01-05", end="2026-01-06")
            plan = plan_for(Path(tmp))
            with self.assertRaisesRegex(ValueError, "Reserved holdout"):
                load_panel(plan)


def write_daily(root, start="2023-01-03", end="2024-12-31", seed=0, shock_after=None):
    """Synthetic total-return and price snapshots; each symbol pays a different yield."""
    rng = np.random.default_rng(seed)
    days = xc.get_calendar("XNYS", start=start, end=end).sessions_in_range(start, end)
    stamp = pd.DatetimeIndex(days).tz_localize("America/New_York").tz_convert("UTC")
    for kind, adjustment in [("total", "all"), ("price", "split")]:
        (root / kind).mkdir(parents=True, exist_ok=True)
        (root / kind / "manifest.json").write_text(json.dumps({"timeframe": "1Day",
                                                               "adjustment": adjustment}))  # fmt: skip
    for k, sym in enumerate(DAILY["symbols"]):
        steps = rng.normal(2e-4, 0.01, len(days))
        if shock_after is not None:
            steps[days >= shock_after] += 0.05
        close = (50 + 10 * k) * np.exp(np.cumsum(steps))
        income = np.exp(np.arange(len(days)) * 0.0001 * k)
        for kind, px in [("total", close), ("price", close / income)]:
            frame = pd.DataFrame({"symbol": sym, "timestamp": stamp, "close": px,
                                  "open": px * np.exp(rng.normal(0, 0.002, len(days)))})  # fmt: skip
            frame["high"] = frame[["open", "close"]].max(axis=1) * 1.004
            frame["low"] = frame[["open", "close"]].min(axis=1) * 0.996
            frame["volume"] = 1_000_000
            frame["vwap"] = (frame.high + frame.low) / 2
            frame.to_parquet(root / kind / f"{sym}.parquet", index=False)


def daily_plan(root):
    plan = copy.deepcopy(DAILY)
    plan["data"] = {"total_return": str(root / "total"), "price": str(root / "price")}
    plan["splits"] = {"validation": ["2024-07-01", "2024-09-30"],
                      "test": ["2024-10-01", "2024-12-31"]}  # fmt: skip
    return plan


class DailyFactoryChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        write_daily(root / "a")
        cls.plan = daily_plan(root / "a")
        cls.panel = load_daily_panel(cls.plan)
        cls.engine = DailyEngine(cls.panel, cls.plan)
        cls.cut = "2024-06-03"
        write_daily(root / "b", shock_after=pd.Timestamp(cls.cut))
        cls.shocked = DailyEngine(load_daily_panel(daily_plan(root / "b")), cls.plan)
        seen, cls.sample = set(), []
        for spec in generate_daily(DAILY["symbols"]):
            key = (spec.family, dict(spec.params).get("rebalance"), dict(spec.params).get("trend"))
            if key not in seen:
                seen.add(key)
                cls.sample.append(spec)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_future_prices_never_change_earlier_targets(self):
        before = self.panel.sessions.index < self.cut
        for spec in self.sample:
            a, b = self.engine.legs(spec), self.shocked.legs(spec)
            for sym in a:
                np.testing.assert_array_equal(a[sym][before], b[sym][before], spec.name)

    def test_target_decided_at_close_is_earned_from_the_next_open(self):
        e = self.engine
        spec = next(s for s in self.sample if s.family == "tsmom")
        sym = spec.symbols[0]
        p, ret, j = e.legs(spec)[sym], e.ret[:, e.col[sym]], e.col[sym]
        out, _, _ = e.returns(spec)
        c = e.cost["base"][sym]
        held = np.r_[0.0, p[:-1]]
        expected = held * ret - np.abs(held - np.r_[0.0, held[:-1]]) * c
        np.testing.assert_allclose(out["base"], expected)
        opens = self.panel.open.to_numpy()[:, j]
        self.assertAlmostEqual(ret[10], opens[11] / opens[10] - 1)
        late = np.r_[0.0, 0.0, p[:-2]]
        gross = late * ret - np.abs(late - np.r_[0.0, late[:-1]]) * c
        np.testing.assert_allclose(out["delay"], gross)

    def test_carry_ranks_on_income_not_price(self):
        spec = next(s for s in generate_daily(DAILY["symbols"]) if s.family == "carry"
                    and dict(s.params) == {"top": 3, "short": 0, "trend": 0, "side": 1})  # fmt: skip
        w = pd.DataFrame(daily_positions(spec, self.panel)).iloc[-1]
        self.assertEqual(sorted(w[w > 0].index), sorted(DAILY["symbols"][-3:]))
        self.assertAlmostEqual(w.sum(), 1.0)

    def test_daily_account_charges_fees_and_follows_open_to_open_returns(self):
        e = self.engine
        targets = np.zeros(self.panel.close.shape)
        targets[:, 0] = 1.0
        daily = simulate_daily_account(e, targets, self.plan, "base")
        self.assertEqual(daily.traded_notional.iloc[0], 0.0)
        day = daily.iloc[1]
        self.assertAlmostEqual(day.gross_pnl, day.equity_start * e.ret[1, 0], places=6)
        shares = day.equity_start / self.panel.open.iloc[1, 0]
        self.assertAlmostEqual(day.fees, order_fees(self.plan["costs"], np.array([shares]))[0])
        slip = self.plan["costs"]["slippage_bps"]["base"] / 1e4
        self.assertAlmostEqual(day.slippage, slip * day.equity_start, places=6)

    def test_daily_snapshots_must_match_their_adjustment(self):
        plan = copy.deepcopy(self.plan)
        plan["data"] = {"total_return": plan["data"]["price"], "price": plan["data"]["price"]}
        with self.assertRaisesRegex(ValueError, "adjustment=all"):
            load_daily_panel(plan)


class StatisticsChecks(unittest.TestCase):
    def test_noise_has_no_deflated_edge_and_pbo_near_half(self):
        rng = np.random.default_rng(7)
        noise = rng.normal(0, 0.01, (400, 300))
        sr = noise.mean(axis=0) / noise.std(axis=0, ddof=1)
        bench = expected_max_sharpe(float(sr.var()), noise.shape[1])
        best = noise[:, np.argmax(sr)]
        self.assertLess(deflated_sharpe(best, bench), 0.6)
        self.assertGreater(deflated_sharpe(best, 0.0), 0.95)
        value, _ = pbo(noise, 10)
        self.assertTrue(0.3 < value < 0.7, value)

    def test_persistent_edge_has_low_pbo(self):
        rng = np.random.default_rng(8)
        m = rng.normal(0, 0.01, (400, 50))
        m[:, 0] += 0.004
        self.assertLess(pbo(m, 10)[0], 0.1)

    def test_layered_weights_hit_target_vol(self):
        rng = np.random.default_rng(9)
        r = pd.DataFrame(rng.normal(0, [0.01, 0.02, 0.005], (500, 3)), columns=list("abc"))
        sleeves = pd.Series(["x", "x", "y"], index=list("abc"))
        w, share = layered_weights(r, sleeves, 0.1)
        self.assertAlmostEqual((r @ w).std(ddof=1) * np.sqrt(252), 0.1, places=6)
        self.assertGreater(w["a"], w["b"])
        self.assertAlmostEqual(share.sum(), 1.0)


if __name__ == "__main__":
    unittest.main()
