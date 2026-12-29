"""Causal observation, halt, context and account checks for the second catalogue."""

import copy
import json
import unittest
from pathlib import Path

import pandas as pd

from intraday_research.context_catalogue import (
    apply_availability,
    context_directions,
    control_directions,
    gap_evidence,
    read_plan,
)
from intraday_research.liquidity_execution import directions, simulate_catalogue
from tests.test_strategy_catalogue import fixture

ARCHIVED = unittest.skipUnless(
    Path("runs/catalogue2-registration/preregistration.json").exists(),
    "archived study registration was removed in the 2026-10-18 storage cleanup",
)


PLAN = json.loads(Path("config/context_catalogue.json").read_text())


def observed(bars):
    b = {k: v.copy() for k, v in bars.items()}
    b["observed"] = b["close"].notna()
    b["tradable"] = b["observed"].copy()
    return b


def combine(panels):
    return {k: pd.concat([b[k] for b in panels]) for k in panels[0]}


def records(b):
    rows = []
    for symbol in PLAN["symbols"]:
        f = pd.DataFrame(
            {k: b[k][symbol] for k in ["open", "high", "low", "close", "volume", "vwap"]}
        ).reset_index(names="timestamp")
        f["symbol"] = symbol
        rows.append(f)
    return pd.concat(rows, ignore_index=True)


class SecondCatalogueChecks(unittest.TestCase):
    @ARCHIVED
    def test_registration_and_gap_provenance(self):
        self.assertEqual(read_plan()["hypothesis_budget"], 10)
        self.assertEqual(len(gap_evidence("data/catalogue2-evidence")), 12)

    def test_resolved_gap_is_valuation_only_and_unknown_gap_rejected(self):
        b = fixture(390, "2019-10-21T13:30:00Z")
        raw = records(b)
        timestamp = b["close"].index[40]
        raw = raw[~((raw.timestamp == timestamp) & raw.symbol.eq("SPY"))]
        loaded, q = apply_availability(
            raw, "2019-10-21", "2019-10-21", PLAN["symbols"], {(timestamp, "SPY"): 10}, []
        )
        self.assertEqual(q["resolved_sessions"], 1)
        self.assertEqual(loaded["close"].loc[timestamp, "SPY"], 100)
        self.assertEqual(loaded["volume"].loc[timestamp, "SPY"], 0)
        self.assertFalse(loaded["observed"].loc[timestamp, "SPY"])
        with self.assertRaisesRegex(ValueError, "No resolved"):
            apply_availability(raw, "2019-10-21", "2019-10-21", PLAN["symbols"], {}, [])
        signal = loaded["close"] * 0
        signal.iloc[39:60, 0] = 1
        run = simulate_catalogue(loaded, signal, PLAN)
        self.assertEqual(run["orders"].minute.min(), 42)

    def test_halt_and_reopening_minutes_have_no_orders(self):
        b = fixture(390, "2020-03-09T13:30:00Z")
        loaded, _ = apply_availability(
            records(b), "2020-03-09", "2020-03-09", PLAN["symbols"], {}, PLAN["halts"]
        )
        self.assertFalse(loaded["tradable"].iloc[4:20].any().any())
        target = loaded["close"] * 0
        target.iloc[5:60, 0] = 1
        run = simulate_catalogue(loaded, target, PLAN)
        self.assertEqual(run["orders"].minute.min(), 21)
        self.assertTrue(run["metrics"]["valid"])
        self.assertAlmostEqual(
            run["metrics"]["net_pnl"], run["orders"].net_realized.sum(), places=7
        )

    def test_unavailable_liquidation_invalidates_account(self):
        b = observed(fixture(100))
        target = b["close"] * 0
        target.iloc[10:, 0] = 1
        b["tradable"].iloc[89:] = False
        run = simulate_catalogue(b, target, PLAN)
        self.assertIn("unflattened_session", run["metrics"]["problems"])

    def test_default_availability_preserves_old_simulator_results(self):
        b = fixture(100)
        target = b["close"] * 0
        target.iloc[5:40] = [1, -1, 1, -1, 1]
        a = simulate_catalogue(b, target, PLAN)
        other = simulate_catalogue(observed(b), target, PLAN)
        pd.testing.assert_series_equal(a["equity"], other["equity"])
        pd.testing.assert_frame_equal(a["orders"], other["orders"])

    def test_controls_never_use_carried_marks_for_new_signals(self):
        b = observed(fixture(100))
        b["observed"].iloc[30:35, 0] = False
        b["close"].iloc[30:40, 0] = 110
        s = control_directions(b, "trend", 3, PLAN)
        self.assertEqual(s.iloc[40, 0], 0)
        original = json.loads(Path("config/strategy_catalogue.json").read_text())
        b = observed(fixture(100))
        for family, p in PLAN["controls"]:
            pd.testing.assert_frame_equal(
                control_directions(b, family, p, PLAN).iloc[:-10],
                directions(b, family, p, original).iloc[:-10],
            )

    def test_prior_session_rules_and_no_cross_date_price_reference(self):
        a = observed(fixture(390, "2019-10-01T13:30:00Z"))
        a["close"].iloc[-1, :3] = 101
        b = observed(fixture(390, "2019-10-02T13:30:00Z"))
        b["close"].iloc[14, :3] = 99.5
        b["close"].iloc[29, :3] = 100.5
        panel = combine([a, b])
        s = context_directions(panel, "prior_close_reversal", 0.003, PLAN)
        self.assertTrue((s.iloc[405:480, :3] == -1).all().all())
        self.assertFalse(s.iloc[480:].any().any())
        s = context_directions(panel, "prior_day_continuation", 0.005, PLAN)
        self.assertTrue((s.iloc[420:570, :3] == 1).all().all())
        scaled = copy.deepcopy(panel)
        for k in ["open", "high", "low", "close", "vwap"]:
            scaled[k].iloc[390:] *= 2
        pd.testing.assert_frame_equal(
            s, context_directions(scaled, "prior_day_continuation", 0.005, PLAN)
        )
        panel["observed"].iloc[370, 0] = False
        s = context_directions(panel, "prior_day_continuation", 0.005, PLAN)
        self.assertFalse(s.SPY.any())

    def test_relative_volume_selects_one_instrument_from_prior_history(self):
        dates = ["2019-10-01", "2019-10-02", "2019-10-03", "2019-10-04", "2019-10-07", "2019-10-08"]
        panels = [observed(fixture(390, d + "T13:30:00Z")) for d in dates]
        panels[-1]["volume"].iloc[:30, 2] *= 3
        panels[-1]["close"].iloc[29, 2] = 101
        b = combine(panels)
        s = context_directions(b, "relative_volume_selection", 1.5, PLAN)
        self.assertFalse(s.iloc[: 5 * 390].any().any())
        self.assertEqual(s.iloc[5 * 390 + 30].tolist(), [0, 0, 1, 0, 0])
        self.assertEqual(s.iloc[5 * 390 + 150].sum(), 0)

    def test_cross_asset_and_fomc_timing(self):
        b = observed(fixture(390, "2022-06-15T13:30:00Z"))
        b["close"].iloc[59, [0, 3]] = [101, 99]
        s = context_directions(b, "stock_bond_rotation", 0.001, PLAN)
        self.assertEqual(s.iloc[60].tolist(), [1, 0, 0, -1, 0])
        # 14:00 ET release is m=270; reaction is known at m=280, fill at 281.
        b["close"].iloc[279] = 101
        s = context_directions(b, "post_fomc_drift", 0.001, PLAN)
        self.assertFalse(s.iloc[:280].any().any())
        self.assertTrue((s.iloc[280:330] == 1).all().all())
        run = simulate_catalogue(b, s, PLAN)
        self.assertEqual(run["orders"].minute.min(), 281)
        self.assertEqual(run["orders"].minute.max(), 331)
        b["observed"].iloc[273, 0] = False
        s = context_directions(b, "post_fomc_drift", 0.001, PLAN)
        self.assertFalse(s.SPY.any())

    def test_no_strategy_observes_future_prices_or_volume(self):
        dates = ["2019-10-23", "2019-10-24", "2019-10-25", "2019-10-28", "2019-10-29", "2019-10-30"]
        b = combine([observed(fixture(390, d + "T13:30:00Z")) for d in dates])
        cut = 5 * 390 + 30
        other = copy.deepcopy(b)
        for k in ["open", "close", "high", "low", "vwap", "volume"]:
            other[k].iloc[cut:] *= 2
        for family, spec in PLAN["families"].items():
            for p in spec["parameters"]:
                a = context_directions(b, family, p, PLAN)
                c = context_directions(other, family, p, PLAN)
                pd.testing.assert_frame_equal(a.iloc[: cut + 1], c.iloc[: cut + 1])


if __name__ == "__main__":
    unittest.main()
