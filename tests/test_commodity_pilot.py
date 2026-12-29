import copy
import unittest

import pandas as pd

from intraday_research.agent_workflow import apply_verified_availability
from intraday_research.context_catalogue import apply_availability
from intraday_research.event_signals import event_directions
from intraday_research.liquidity_execution import simulate_catalogue
from tests.test_strategy_catalogue import PLAN, fixture

PLAN = {**PLAN, "execution_floor_bps": {**PLAN["execution_floor_bps"], "USO": 2.0}}


def uso_bars(date="2025-01-08", utc="14:30", count=390):
    return {
        k: v[["TLT"]].rename(columns={"TLT": "USO"})
        for k, v in fixture(count, f"{date}T{utc}:00Z").items()
    }


def eia(date="2025-01-08", time="10:30"):
    return {
        "kind": "eia",
        "date": date,
        "time": time,
        "verified": True,
        "source": "https://www.eia.gov/petroleum/supply/weekly/schedule.php",
    }


class CommodityChecks(unittest.TestCase):
    def test_eia_directions_dst_holidays_and_missing_formation(self):
        for date, utc in [("2025-01-08", "14:30"), ("2025-03-12", "13:30")]:
            for price in [99, 100, 101]:
                bars = uso_bars(date, utc)
                bars["close"].iloc[89, 0] = price
                signal = event_directions(bars, "eia_closing_continuation", 30, [eia(date)], PLAN)
                self.assertFalse(signal.iloc[:360].any().any())
                self.assertTrue((signal.iloc[360:380, 0] == (price - 100)).all())
                self.assertFalse(signal.iloc[380:].any().any())
                bars["observed"] = bars["close"] > 0
                bars["observed"].iloc[70, 0] = False
                self.assertFalse(
                    event_directions(bars, "eia_closing_continuation", 30, [eia(date)], PLAN)
                    .any()
                    .any()
                )
        for event, count in [(eia("2025-01-23", "12:00"), 390), (eia(), 210)]:
            bars = uso_bars(event["date"], count=count)
            bars["close"].iloc[89, 0] = 101
            self.assertFalse(
                event_directions(bars, "eia_closing_continuation", 30, [event], PLAN).any().any()
            )
        self.assertFalse(
            event_directions(uso_bars(), "eia_closing_continuation", 30, [], PLAN).any().any()
        )

    def test_eia_causality_latency_and_flattening(self):
        bars = uso_bars()
        bars["close"].iloc[89, 0] = 101
        signal = event_directions(bars, "eia_closing_continuation", 30, [eia()], PLAN)
        for cut in [60, 89, 90, 359, 360, 379]:
            changed = copy.deepcopy(bars)
            for field in ["open", "high", "low", "close", "vwap"]:
                changed[field].iloc[cut:] *= 1.5
            actual = event_directions(changed, "eia_closing_continuation", 30, [eia()], PLAN)
            pd.testing.assert_frame_equal(signal.iloc[: cut + 1], actual.iloc[: cut + 1])
        for scenario, lag in [("base", 1), ("delay_3min", 3)]:
            run = simulate_catalogue(bars, signal, PLAN, scenario)
            self.assertTrue(run["metrics"]["valid"])
            self.assertEqual(run["orders"].timestamp.iloc[0], bars["close"].index[360 + lag])
            self.assertEqual(run["orders"].delta.sum(), 0)
            self.assertEqual(run["orders"].timestamp.iloc[-1], bars["close"].index[380])

    def test_verified_absence_never_becomes_observed_or_tradable(self):
        bars = uso_bars()
        raw = pd.DataFrame({k: v.USO for k, v in bars.items()})
        raw["timestamp"], raw["symbol"] = raw.index, "USO"
        missing = raw.index[100]
        raw = raw.drop(index=missing).reset_index(drop=True)
        with self.assertRaises(ValueError):
            apply_availability(raw, "2025-01-08", "2025-01-08", ["USO"], {}, [])
        panel, quality = apply_verified_availability(
            raw, "2025-01-08", "2025-01-08", ["USO"], {(missing, "USO"): "no_trades"}
        )
        self.assertEqual(quality["resolved_sessions"], 1)
        self.assertFalse(panel["observed"].loc[missing, "USO"])
        self.assertFalse(panel["tradable"].loc[missing, "USO"])
        self.assertEqual(panel["volume"].loc[missing, "USO"], 0)
        run = simulate_catalogue(panel, panel["close"] * 0 + 1, PLAN)
        self.assertNotIn(missing, set(run["orders"].timestamp))
        with self.assertRaises(ValueError):
            apply_verified_availability(
                raw, "2025-01-08", "2025-01-08", ["USO"], {(missing, "USO"): "assumed"}
            )
