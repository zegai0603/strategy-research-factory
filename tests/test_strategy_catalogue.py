"""Synthetic contract checks, never strategy selection evidence."""

import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from intraday_research.baseline_execution import signals
from intraday_research.liquidity_execution import BASELINES, directions, fee_for, simulate_catalogue
from intraday_research.strategy_catalogue import (
    bootstrap,
    execute_attempt,
    ingest,
    variants,
    verify_plan,
)

ARCHIVED = unittest.skipUnless(
    Path("runs/catalogue-20260910/preregistration.json").exists(),
    "archived study registration was removed in the 2026-10-18 storage cleanup",
)


PLAN = json.loads(Path("config/strategy_catalogue.json").read_text())


def fixture(n=100, start="2024-01-02T14:30:00Z"):
    price = pd.DataFrame(
        100.0, index=pd.date_range(start, periods=n, freq="min"), columns=PLAN["symbols"]
    )
    return {k: price.copy() for k in ["open", "high", "low", "close", "vwap"]} | {
        "volume": price * 10000
    }


class CatalogueChecks(unittest.TestCase):
    def test_failed_attempt_is_journaled_and_next_attempt_runs(self):
        b = fixture(50)
        s = b["close"] * 0
        valid = simulate_catalogue(b, s, PLAN)
        with tempfile.TemporaryDirectory() as folder:
            with patch(
                "intraday_research.strategy_catalogue.simulate_catalogue",
                side_effect=[ValueError("synthetic failure"), valid],
            ):
                failed = execute_attempt(
                    folder, "development", "first", "trend", 3, "base", b, s, PLAN
                )
                passed = execute_attempt(
                    folder, "development", "second", "trend", 6, "base", b, s, PLAN
                )
            self.assertIsNone(failed)
            self.assertTrue(passed["metrics"]["valid"])
            records = [
                json.loads(line)
                for line in (Path(folder) / "attempts.jsonl").read_text().splitlines()
            ]
            self.assertEqual(
                [r["status"] for r in records], ["started", "failed", "started", "completed"]
            )

    @ARCHIVED
    def test_budget_and_registration(self):
        plan, _ = verify_plan("config/strategy_catalogue.json", "runs/catalogue-20260910")
        self.assertEqual(len(variants(plan)), 24)
        self.assertEqual(len(plan["families"]), 10)
        with tempfile.TemporaryDirectory() as directory:
            changed = Path(directory) / "plan.json"
            changed.write_text(json.dumps({**plan, "initial_cash": 1}))
            with self.assertRaisesRegex(ValueError, "changed"):
                verify_plan(changed, "runs/catalogue-20260910")

    def test_baselines_unchanged_and_all_signals_causal(self):
        bars = fixture(390)
        rng = np.random.default_rng(123)
        prices = 100 * np.exp(np.cumsum(rng.normal(0, 0.002, size=(390, 5)), axis=0))
        for k in ["open", "high", "low", "close", "vwap"]:
            bars[k].iloc[:] = prices
        future = {k: v.copy() for k, v in bars.items()}
        for v in future.values():
            v.iloc[100:] *= 2
        for _, family, p in variants(PLAN):
            a, b = directions(bars, family, p, PLAN), directions(future, family, p, PLAN)
            pd.testing.assert_frame_equal(a.iloc[:101], b.iloc[:101])
            if family in BASELINES:
                pd.testing.assert_frame_equal(a, signals(bars, family, p, PLAN))

    def test_failed_breakout_requires_later_reentry_and_exits_midpoint(self):
        b = fixture()
        b["high"].iloc[:30] = 101
        b["low"].iloc[:30] = 99
        b["close"].iloc[34] = 102
        b["close"].iloc[39] = 100.5
        s = directions(b, "failed_breakout", 30, PLAN)
        self.assertEqual(s.iloc[35, 0], 0)
        self.assertEqual(s.iloc[40, 0], -1)
        self.assertEqual(s.iloc[45, 0], 0)
        self.assertFalse(s.iloc[45:].any().any())

    def test_cross_section_and_late_momentum_early_close(self):
        b = fixture(210)
        b["close"].iloc[59, :3] = [101, 99, 100]
        s = directions(b, "cross_section_momentum", 30, PLAN)
        np.testing.assert_equal(s.iloc[60].to_numpy(), [1, -1, 0, 0, 0])
        b["close"].iloc[29, :3] = [101, 99, 100]
        s = directions(b, "late_momentum", 0.001, PLAN)
        np.testing.assert_equal(s.iloc[180].to_numpy(), [1, -1, 0, 0, 0])
        r = simulate_catalogue(b, s, PLAN)
        self.assertEqual(r["orders"].minute.min(), 181)
        self.assertEqual(r["orders"].minute.max(), 200)
        self.assertTrue(r["metrics"]["valid"])

    def test_compression_and_volume_signal_rules(self):
        b = fixture()
        b["high"].iloc[10:40] = 102
        b["low"].iloc[10:40] = 98
        b["high"].iloc[40:55] = 100.1
        b["low"].iloc[40:55] = 99.9
        b["close"].iloc[59] = 101
        s = directions(b, "compression_breakout", 0.5, PLAN)
        self.assertTrue((s.iloc[60:90] == 1).all().all())
        self.assertTrue((s.iloc[90] == 0).all())
        b = fixture()
        b["volume"].iloc[30:35] *= 3
        b["close"].iloc[34] = 101
        s = directions(b, "volume_shock_reversal", 2, PLAN)
        self.assertTrue((s.iloc[35:50] == -1).all().all())
        self.assertTrue((s.iloc[50] == 0).all())

    def test_same_slot_prior_sessions_only_and_early_close_missing_slot(self):
        panels = [
            fixture(210 if d == 0 else 390, f"2024-01-{d + 2:02d}T14:30:00Z") for d in range(6)
        ]
        for b in panels[:5]:
            b["close"].iloc[59] = 101
        b = {k: pd.concat([p[k] for p in panels]) for k in panels[0]}
        s = directions(b, "same_slot_momentum", 0.0005, PLAN)
        cutoff = 210 + 4 * 390
        self.assertFalse(s.iloc[:cutoff].any().any())
        self.assertTrue((s.iloc[cutoff + 30] == 1).all())
        future = {k: v.copy() for k, v in b.items()}
        for v in future.values():
            v.iloc[cutoff:] *= 2
        pd.testing.assert_frame_equal(s, directions(future, "same_slot_momentum", 0.0005, PLAN))
        self.assertTrue((s.iloc[cutoff + 210] == 0).all())

    def test_latency_previous_volume_and_flat_account_reconcile(self):
        b = fixture(50)
        b["volume"].iloc[:8, 0] = 0
        s = b["close"] * 0
        s.iloc[5:20, 0] = 1
        b["close"].iloc[15:, 0] = 102
        b["open"].iloc[15:, 0] = 102
        r = simulate_catalogue(b, s, PLAN)
        orders = r["orders"]
        self.assertEqual(orders.minute.iloc[0], 9)  # Minute 8 volume becomes known at 9.
        self.assertEqual(orders.minute.iloc[-1], 21)
        self.assertEqual(orders.delta.sum(), 0)
        self.assertAlmostEqual(r["metrics"]["net_pnl"], orders.net_realized.sum(), places=7)
        expected = -(orders.delta * orders.price + orders.fee + orders.borrow).sum()
        self.assertAlmostEqual(r["metrics"]["net_pnl"], expected, places=7)
        self.assertGreater(r["metrics"]["blocked_events"], 0)

    def test_partial_fills_frozen_targets_reversal_and_shared_capacity(self):
        b = fixture(100)
        b["volume"].iloc[:] = 5000  # At most 50 shares/minute per symbol.
        s = b["close"] * 0
        s.iloc[5:25] = [1, -1, 1, -1, 1]
        s.iloc[25:60] = [-1, 1, -1, 1, -1]
        r = simulate_catalogue(b, s, PLAN)
        orders = r["orders"]
        cap = orders.assign(size=orders.delta.abs()).groupby(["minute", "symbol"])["size"].sum()
        self.assertLessEqual(cap.max(), 50)
        self.assertGreater(r["metrics"]["partial_fill_events"], 0)
        self.assertLess(r["metrics"]["max_gross"], 0.951)
        self.assertTrue(r["metrics"]["valid"])
        self.assertTrue((orders.groupby("symbol").delta.sum() == 0).all())
        self.assertAlmostEqual(r["metrics"]["net_pnl"], orders.net_realized.sum(), places=7)
        self.assertFalse(orders.minute.between(10, 24).any())

    def test_pair_never_opens_when_one_leg_has_no_capacity(self):
        b = fixture(60)
        b["volume"].iloc[:15, 1] = 0
        s = b["close"] * 0
        s.iloc[5:35, :2] = [1, -1]
        r = simulate_catalogue(b, s, PLAN, paired=True)
        self.assertEqual(r["orders"].minute.min(), 16)
        entries = r["orders"][r["orders"].minute == 16]
        self.assertEqual(set(entries.symbol), {"SPY", "QQQ"})
        self.assertEqual(entries.delta.sum(), 0)
        self.assertTrue(r["metrics"]["valid"])

    def test_no_unlimited_exit_liquidity(self):
        b = fixture(50)
        b["volume"].iloc[39:, 0] = 0
        s = b["close"] * 0
        s.iloc[5:, 0] = 1
        r = simulate_catalogue(b, s, PLAN)
        self.assertFalse(r["metrics"]["valid"])
        self.assertIn("unflattened_session", r["metrics"]["problems"])
        self.assertGreater(r["metrics"]["max_residual_notional"], 0)

    def test_current_bar_range_and_volume_do_not_change_same_open_fill(self):
        b = fixture(50)
        s = b["close"] * 0
        s.iloc[5:20, 0] = -1
        first = simulate_catalogue(b, s, PLAN)["orders"].iloc[0]
        b["high"].iloc[6] = 200
        b["volume"].iloc[6] = 0
        second = simulate_catalogue(b, s, PLAN)["orders"].iloc[0]
        pd.testing.assert_series_equal(first, second)

    def test_fee_stress_and_borrow(self):
        self.assertAlmostEqual(fee_for(100.0, 100.0, 1.0), 1.01 * 1.09)
        self.assertAlmostEqual(fee_for(-100.0, 100.0, 1.0), (1 + 0.21 + 0.02 + 0.01) * 1.09)
        b = fixture(50)
        s = b["close"] * 0
        s.iloc[5:20, 0] = -1
        base = simulate_catalogue(b, s, PLAN)["metrics"]
        stress = simulate_catalogue(b, s, PLAN, "double_costs_borrow")["metrics"]
        self.assertGreater(stress["borrow"], 0)
        self.assertEqual(base["borrow"], 0)
        self.assertLess(stress["net_pnl"], base["net_pnl"])

    def test_bootstrap_common_draws_null_and_reproducibility(self):
        plan = copy.deepcopy(PLAN)
        plan["bootstrap"]["repeats"] = 999
        index = pd.Index([f"2019-10-{i:02d}" for i in range(1, 21)])
        frame = pd.DataFrame({"a": np.sin(np.arange(20)) * 0.001, "zero": 0.0}, index=index)
        frame["copy"] = frame.a
        a = bootstrap(frame, plan)
        pd.testing.assert_frame_equal(a, bootstrap(frame, plan))
        np.testing.assert_equal(a.loc["a"].to_numpy(), a.loc["copy"].to_numpy())
        self.assertEqual(a.loc["zero", "p_raw"], 1)
        self.assertTrue((a.p_bonferroni >= a.p_raw).all())

    def test_export_cap_and_holdout_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            job = {"key": "2025-01-02", "period": "2025-01"}
            (folder / "requests.json").write_text(json.dumps([job]))
            with self.assertRaisesRegex(ValueError, "outside"):
                ingest(folder, PLAN)
            job = {
                "key": "2019-10-01",
                "period": "2019-10",
                "start": "2019-10-01T13:30:00Z",
                "end": "2019-10-01T20:00:00Z",
            }
            (folder / "requests.json").write_text(json.dumps([job]))
            export = {
                "request": {
                    **job,
                    "symbols": ["SPY"],
                    "timeframe": "1Min",
                    "feed": "sip",
                    "limit": 1,
                },
                "counts": {"records": 1},
                "bars": {"SPY": [[job["start"], 100, 100, 100, 100, 100, 100]]},
            }
            (folder / "2019-10-01.json").write_text(json.dumps(export))
            with self.assertRaisesRegex(ValueError, "Truncated"):
                ingest(folder, PLAN)


if __name__ == "__main__":
    unittest.main()
