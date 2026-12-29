"""Causal event rules and the pilot-only workflow, including failed coverage."""

import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from intraday_research import agent_workflow as workflow
from intraday_research.event_signals import event_directions, validate_events
from intraday_research.liquidity_execution import simulate_catalogue
from tests.test_strategy_catalogue import PLAN, fixture


def auction(day="2025-01-08"):
    return {
        "kind": "auction",
        "date": day,
        "time": "13:00",
        "term_years": 30,
        "announced": "2025-01-02",
        "verified": True,
        "source": "https://example.test",
    }


def cpi(day="2025-01-15"):
    return {
        "kind": "cpi",
        "date": day,
        "time": "08:30",
        "verified": True,
        "source": "https://example.test",
    }


class EventChecks(unittest.TestCase):
    def test_auction_decision_latency_recovery_and_timeout(self):
        bars = fixture(390, "2025-01-08T14:30:00Z")
        for field in ["open", "high", "low", "close", "vwap"]:
            bars[field].loc[bars[field].index[209:], "TLT"] = 99.8
        bars["close"].iloc[229, bars["close"].columns.get_loc("TLT")] = 100
        bars["high"].iloc[229, bars["high"].columns.get_loc("TLT")] = 100
        signal = event_directions(bars, "auction_concession_reversal", 5, [auction()], PLAN)
        self.assertFalse(signal.iloc[:215].any().any())
        self.assertTrue((signal.TLT.iloc[215:230] == 1).all())
        self.assertFalse(signal.iloc[230:].any().any())
        run = simulate_catalogue(bars, signal, PLAN)
        self.assertTrue(run["metrics"]["valid"])
        self.assertEqual(
            run["orders"].timestamp.tolist(), [bars["close"].index[216], bars["close"].index[231]]
        )
        self.assertAlmostEqual(run["metrics"]["net_pnl"], run["orders"].net_realized.sum())
        bars["close"].loc[:, "TLT"] = 99.8
        timeout = event_directions(bars, "auction_concession_reversal", 10, [auction()], PLAN)
        self.assertTrue((timeout.TLT.iloc[220:270] == 1).all())
        self.assertFalse(timeout.iloc[270:].any().any())

    def test_auction_entry_filters_and_missing_observations(self):
        bars = fixture(390, "2025-01-08T14:30:00Z")
        self.assertFalse(
            event_directions(bars, "auction_concession_reversal", 5, [auction()], PLAN).any().any()
        )
        bars["close"].loc[:, "TLT"] = 99.8
        bars["close"].iloc[214, bars["close"].columns.get_loc("TLT")] = 100.1
        self.assertFalse(
            event_directions(bars, "auction_concession_reversal", 5, [auction()], PLAN).any().any()
        )
        bars["close"].loc[:, "TLT"] = 99.8
        bars["observed"] = bars["close"] > 0
        bars["observed"].iloc[200, bars["close"].columns.get_loc("TLT")] = False
        self.assertFalse(
            event_directions(bars, "auction_concession_reversal", 5, [auction()], PLAN).any().any()
        )

    def test_cpi_both_directions_dst_and_no_event(self):
        for date, utc_open in [("2025-01-15", "14:30"), ("2025-03-12", "13:30")]:
            for price in [99.8, 100.2]:
                bars = fixture(390, f"{date}T{utc_open}:00Z")
                bars["close"].loc[:, "TLT"] = price
                for parameter in [15, 30]:
                    signal = event_directions(
                        bars, "cpi_opening_continuation", parameter, [cpi(date)], PLAN
                    )
                    self.assertFalse(signal.iloc[:parameter].any().any())
                    self.assertTrue(
                        (signal.TLT.iloc[parameter:120] == (1 if price > 100 else -1)).all()
                    )
                    self.assertFalse(signal.iloc[120:].any().any())
                    self.assertFalse(signal.drop(columns="TLT").any().any())
                self.assertFalse(
                    event_directions(bars, "cpi_opening_continuation", 15, [], PLAN).any().any()
                )

    def test_future_prices_cannot_change_earlier_decisions(self):
        for family, parameter, event, date in [
            ("auction_concession_reversal", 5, auction(), "2025-01-08"),
            ("cpi_opening_continuation", 15, cpi(), "2025-01-15"),
        ]:
            bars = fixture(390, f"{date}T14:30:00Z")
            bars["close"].loc[:, "TLT"] = 99.8
            original = event_directions(bars, family, parameter, [event], PLAN)
            for cut in [14, 15, 119, 209, 214, 215, 229, 269]:
                changed = copy.deepcopy(bars)
                for field in ["open", "high", "low", "close", "vwap"]:
                    changed[field].iloc[cut:] *= 1.5
                actual = event_directions(changed, family, parameter, [event], PLAN)
                pd.testing.assert_frame_equal(original.iloc[: cut + 1], actual.iloc[: cut + 1])

    def test_event_validation_and_early_close(self):
        validate_events([auction(), cpi()], "2026-01-01")
        for events in [
            [auction(), auction()],
            [cpi("2026-01-15")],
            [{**cpi(), "time": "09:00"}],
            [{**auction(), "verified": False}],
            [{**auction(), "term_years": 10}],
        ]:
            with self.assertRaises(ValueError):
                validate_events(events, "2026-01-01")
        bars = fixture(210, "2025-01-08T14:30:00Z")
        bars["close"].loc[:, "TLT"] = 99.8
        self.assertFalse(
            event_directions(bars, "auction_concession_reversal", 5, [auction()], PLAN).any().any()
        )

    def test_pilot_only_does_not_evaluate_development_and_no_trade_cannot_pass(self):
        bars = fixture(390, "2025-01-15T14:30:00Z")
        policy = {
            "stage": "pilot_only",
            "pilot": {},
            "pilot_dates": ["2025-01-15"],
            "universes": {"liquid_etfs": {"symbols": PLAN["symbols"]}},
            "events": [cpi()],
        }
        reg = {
            "multiplicity": 211,
            "trials": [
                {
                    "id": "cpi-15",
                    "parameter": 15,
                    "blocked": None,
                    "spec": {"symbols": ["TLT"], "family": "cpi_opening_continuation"},
                }
            ],
        }
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(workflow, "load_period", return_value=(bars, {})) as loader,
            patch.object(workflow, "_evaluate_periods") as full,
        ):
            workflow._evaluate(Path(folder), policy, reg)
            full.assert_not_called()
            self.assertEqual(loader.call_count, 1)
            completion = json.loads((Path(folder) / "completion.json").read_text())
            self.assertEqual(completion["status"], "INCOMPLETE")
            self.assertEqual(len(completion["failed_or_unexercised"]), 4)
            self.assertTrue(
                all(x["reason"] == "no_trade_coverage" for x in completion["failed_or_unexercised"])
            )


if __name__ == "__main__":
    unittest.main()
