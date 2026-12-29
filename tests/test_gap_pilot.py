"""Synthetic gap mechanics and the actual context-aware pilot integration."""

import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from intraday_research.agent_workflow import _evaluate_pilot, read, strategy_signal, validate_policy
from intraday_research.gap_signals import (
    CONTEXT_DATE,
    FAMILY,
    PILOT_DATES,
    overnight_gap_directions,
    validate_gap_replay,
)
from intraday_research.liquidity_execution import simulate_catalogue
from tests.test_strategy_catalogue import PLAN, fixture

ARCHIVED = unittest.skipUnless(
    Path("runs/post-uso-discovery-input-20260914/policy.json").exists(),
    "archived study registration was removed in the 2026-10-18 storage cleanup",
)


def gap_bars(dates=None, prices=None, counts=None):
    dates = dates or [CONTEXT_DATE, *PILOT_DATES]
    prices = prices or [100, 101, 100, 100]
    panels = []
    for i, day in enumerate(dates):
        opening = pd.Timestamp(day + " 09:30", tz="America/New_York").tz_convert("UTC")
        panel = {
            k: v[["SPY"]] for k, v in fixture((counts or [390] * len(dates))[i], opening).items()
        }
        for field in ["open", "close", "high", "low", "vwap"]:
            panel[field].iloc[:] = prices[i]
        panels.append(panel)
    bars = {k: pd.concat([p[k] for p in panels]) for k in panels[0]}
    bars["observed"] = bars["close"].notna()
    bars["tradable"] = bars["observed"].copy()
    return bars


def gap_policy():
    p = read("runs/post-uso-discovery-input-20260914/policy.json")
    p.update(
        stage="pilot_only",
        pilot_dates=PILOT_DATES,
        prior_comparison_floor=221,
        templates={FAMILY: [30]},
        execution_floor_bps={"SPY": 1.2},
        pilot={"folder": "data/recent-2025", "start": CONTEXT_DATE, "end": PILOT_DATES[-1]},
        gap_replay={
            "basis": "retrospective_mechanics_only",
            "authorized_on": "2026-09-15",
            "evidence": {"data/test-evidence.json": "synthetic"},
            "corporate_action_status": {d: "clear" for d in [CONTEXT_DATE, *PILOT_DATES]},
        },
    )
    p["universes"]["liquid_etfs"]["symbols"] = ["SPY"]
    return p


class GapChecks(unittest.TestCase):
    @ARCHIVED
    def test_directions_zero_and_clock_window(self):
        bars = gap_bars()
        status = gap_policy()["gap_replay"]["corporate_action_status"]
        actual = overnight_gap_directions(bars, 30, status)
        expected = actual * 0
        for day, sign in zip(PILOT_DATES, [-1, 1, 0]):
            a = pd.Timestamp(day + " 09:35", tz="America/New_York")
            b = pd.Timestamp(day + " 09:59", tz="America/New_York")
            expected.loc[a:b, "SPY"] = sign
        pd.testing.assert_frame_equal(actual, expected)

    @ARCHIVED
    def test_prefix_and_future_mutation_causality(self):
        bars, policy = gap_bars(), gap_policy()
        signal = strategy_signal(bars, FAMILY, 30, PLAN, policy)
        for cut in [389, 390, 394, 395, 400, 419, 420, 785]:
            prefix = {k: v.iloc[: cut + 1] for k, v in bars.items()}
            pd.testing.assert_frame_equal(
                signal.iloc[: cut + 1], strategy_signal(prefix, FAMILY, 30, PLAN, policy)
            )
            future = copy.deepcopy(bars)
            for field, frame in future.items():
                if field in {"observed", "tradable"}:
                    frame.iloc[cut:] = False
                else:
                    frame.iloc[cut:] *= 2
            pd.testing.assert_frame_equal(
                signal.iloc[: cut + 1],
                strategy_signal(future, FAMILY, 30, PLAN, policy).iloc[: cut + 1],
            )

    @ARCHIVED
    def test_masks_actions_and_missing_previous_session(self):
        for row in [389, 390, 391, 392, 393, 394]:
            bars = gap_bars()
            bars["observed"].iloc[row, 0] = False
            signal = overnight_gap_directions(
                bars, 30, gap_policy()["gap_replay"]["corporate_action_status"]
            )
            self.assertFalse(signal.iloc[390:780].any().any())
        for day in [CONTEXT_DATE, PILOT_DATES[0]]:
            for state in ["excluded", "unverified", None]:
                status = gap_policy()["gap_replay"]["corporate_action_status"]
                status[day] = state
                self.assertFalse(
                    overnight_gap_directions(gap_bars(), 30, status).iloc[390:780].any().any()
                )
        bars = gap_bars(["2025-01-02", "2025-01-06"], [100, 101])
        self.assertFalse(
            overnight_gap_directions(bars, 30, {d: "clear" for d in ["2025-01-02", "2025-01-06"]})
            .any()
            .any()
        )

    def test_holidays_dst_short_sessions_and_incomplete_context(self):
        for dates, counts, expected in [
            (["2024-12-31", "2025-01-02"], [390, 390], True),
            (["2025-03-07", "2025-03-10"], [390, 390], True),
            (["2024-11-27", "2024-11-29"], [390, 210], False),
            (["2024-11-29", "2024-12-02"], [210, 390], False),
            ([CONTEXT_DATE, PILOT_DATES[0]], [389, 390], False),
        ]:
            bars = gap_bars(dates, [100, 101], counts)
            signal = overnight_gap_directions(bars, 30, {d: "clear" for d in dates})
            self.assertEqual(bool(signal.any().any()), expected)

    def test_latency_partial_fills_and_tradable_mask(self):
        bars = gap_bars([CONTEXT_DATE, PILOT_DATES[0]], [100, 101])
        signal = overnight_gap_directions(
            bars, 30, {d: "clear" for d in [CONTEXT_DATE, PILOT_DATES[0]]}
        )
        bars = {k: v.iloc[390:].copy() for k, v in bars.items()}
        signal = signal.iloc[390:]
        bars["volume"].iloc[:] = 2000  # 20 shares/minute, 10 under half-cap stress.
        bars["tradable"].iloc[6:8] = False
        for scenario in PLAN["scenarios"]:
            run = simulate_catalogue(bars, signal, PLAN, scenario)
            self.assertTrue(run["metrics"]["valid"])
            self.assertGreater(len(run["orders"]), 2)
            self.assertEqual(run["orders"].delta.sum(), 0)
            self.assertGreaterEqual(run["orders"].timestamp.iloc[0], signal.index[9])
            self.assertGreater(run["orders"].timestamp.iloc[-1], signal.index[33])
            self.assertTrue((run["orders"].timestamp < signal.index[-1]).all())

    @ARCHIVED
    def test_scope_guard_rejects_development_and_expansion(self):
        validate_policy(gap_policy())
        for field, value in [
            ("stage", "development"),
            ("evaluation", [{}]),
            ("pilot_dates", ["2025-01-10"]),
            ("templates", {FAMILY: [15]}),
            ("execution_floor_bps", {"SPY": 0.1}),
            ("gap_replay", {}),
        ]:
            policy = gap_policy()
            policy[field] = value
            with self.assertRaises(ValueError):
                validate_gap_replay(policy)
        with self.assertRaises(ValueError):
            overnight_gap_directions(gap_bars(), 15, {})

    @ARCHIVED
    def test_actual_pilot_path_keeps_context_out_of_account(self):
        bars, policy = gap_bars(), gap_policy()
        reg = {
            "multiplicity": 222,
            "trials": [
                {
                    "id": "spy-gap-30",
                    "parameter": 30,
                    "blocked": None,
                    "spec": {"family": FAMILY, "symbols": ["SPY"]},
                }
            ],
        }
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            with patch("intraday_research.agent_workflow.load_period", return_value=(bars, {})):
                _evaluate_pilot(folder, policy, reg)
            completion = read(folder / "completion.json")
            self.assertEqual(completion["status"], "COMPLETE")
            self.assertEqual(completion["qualified"], [])
            self.assertEqual(completion["data_basis"], "retrospective_mechanics_only")
            for scenario in PLAN["scenarios"]:
                saved = folder / ("spy-gap-30--" + scenario)
                signal = pd.read_parquet(saved / "signals.parquet")
                equity = pd.read_parquet(saved / "equity.parquet")
                self.assertEqual(len(signal), 1170)
                self.assertEqual(signal.iloc[5, 0], -1)
                self.assertEqual(len(equity), 1170)
                daily = pd.read_csv(saved / "daily.csv", index_col=0)
                self.assertEqual(list(daily.index), PILOT_DATES)
                self.assertEqual(daily.pnl.iloc[-1], 0)  # Retain the zero-gap no-trade day.
