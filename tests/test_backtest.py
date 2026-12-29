"""Money and time-boundary checks. Fixtures are synthetic and never research evidence."""

import argparse
import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np
import pandas as pd
from vectorbt.portfolio.enums import RejectedOrderError

from intraday_research.backtest import (
    block_test,
    config_read,
    evaluate_candidates,
    freeze,
    research,
)
from intraday_research.baseline_execution import signals, simulate
from intraday_research.market_data import (
    COLUMNS,
    digest,
    get_pages,
    load_sessions,
    validate_frame,
    write_json,
)
from intraday_research.trade_diagnostics import ledger, totals

CONFIG = json.loads(Path("config/baseline.json").read_text())


def fixture(prices, start="2024-01-02T14:30:00Z"):
    a = np.asarray(prices, dtype=float)
    if a.ndim == 1:
        a = np.column_stack([a, a])
    p = pd.DataFrame(
        a, index=pd.date_range(start, periods=len(a), freq="min"), columns=["SPY", "QQQ"]
    )
    return {k: p.copy() for k in ("open", "high", "low", "close", "vwap")} | {"volume": p * 0 + 100}


def zero_cost():
    c = copy.deepcopy(CONFIG)
    c.update(initial_cash=1000, symbols=["SPY", "QQQ"])
    for k in (
        "commission_per_share",
        "minimum_commission",
        "service_tax_rate",
        "execution_bps_per_side",
        "other_fees_per_share",
        "annual_short_borrow_rate",
    ):
        c[k] = 0
    return c


class ResearchChecks(unittest.TestCase):
    def test_loss_attribution_and_corrupt_fill_detection(self):
        for prices, direction in (([100, 105, 110], 0.5), ([100, 95, 90], -0.5)):
            bars = fixture(prices)
            target = bars["open"] * 0
            target.iloc[:2, 0] = direction
            c = zero_cost()
            c.update(minimum_commission=1, execution_bps_per_side=10, annual_short_borrow_rate=0.36)
            run = simulate(bars, target, c)
            summary = totals(ledger(run, bars, c))
            expected_slip = 5 * (prices[0] + prices[-1]) * 0.001
            expected_borrow = 0.45 if direction < 0 else 0
            self.assertAlmostEqual(summary["gross_before_costs"], 50)
            self.assertAlmostEqual(summary["slippage"], expected_slip)
            self.assertAlmostEqual(summary["borrow"], expected_borrow)
            self.assertAlmostEqual(summary["net"], 50 - expected_slip - 2 - expected_borrow)
            run["orders"].loc[0, "Price"] += 1
            with self.assertRaises(AssertionError):
                ledger(run, bars, c)

    def test_loss_attribution_reversal_and_partial_cover(self):
        bars = fixture([100, 90, 95, 110])
        target = bars["open"] * 0
        target.iloc[:3, 0] = [-0.5, -0.2, 0.4]
        c = zero_cost()
        c.update(annual_short_borrow_rate=0.36)
        run = simulate(bars, target, c)
        audit = ledger(run, bars, c)
        self.assertEqual(audit.position_after.tolist(), [-5, -2, 4, 0])
        self.assertAlmostEqual(audit.borrow.sum(), 3 * 90 * 0.001 + 2 * 95 * 0.001)
        self.assertEqual(totals(audit)["reversals"], 1)
        self.assertAlmostEqual(totals(audit)["gross_before_costs"], 100)

    def test_long_and_short_accounting_and_whole_shares(self):
        for prices, direction in (([100, 105, 110], 0.5), ([100, 95, 90], -0.5)):
            bars = fixture(prices)
            target = bars["open"] * 0
            target.iloc[:2, 0] = direction
            run = simulate(bars, target, zero_cost())
            self.assertAlmostEqual(run["equity"].iloc[-1], 1050)
            self.assertEqual(run["orders"]["Size"].tolist(), [5, 5])

    def test_commissions_and_execution_costs(self):
        bars = fixture([100, 105, 110])
        target = bars["open"] * 0
        target.iloc[:2, 0] = 0.5
        c = zero_cost()
        c.update(minimum_commission=1, execution_bps_per_side=10)
        run = simulate(bars, target, c)
        self.assertAlmostEqual(run["equity"].iloc[-1], 1000 + 5 * (109.89 - 100.1) - 2)
        self.assertAlmostEqual(run["fees"], 2)

    def test_shared_capital_long_short(self):
        bars = fixture([[100, 100], [105, 95], [110, 90]])
        target = bars["open"] * 0
        target.iloc[:2] = [0.4, -0.4]
        run = simulate(bars, target, zero_cost())
        self.assertAlmostEqual(run["equity"].iloc[-1], 1080)
        self.assertLessEqual(run["max_gross"], 0.95)

    def test_borrow_is_charged_on_early_cover(self):
        bars = fixture([100, 90, 90])
        target = bars["open"] * 0
        target.iloc[0, 0] = -0.5
        c = zero_cost()
        c["annual_short_borrow_rate"] = 0.36
        run = simulate(bars, target, c)
        self.assertAlmostEqual(run["borrow"], 0.45)
        self.assertAlmostEqual(run["equity"].iloc[-1], 1049.55)

    def test_no_signal_uses_current_or_future_bar(self):
        bars = fixture(np.linspace(100, 103, 80))
        future = {k: v.copy() for k, v in bars.items()}
        for data in future.values():
            data.iloc[40:] *= 2
        for family, parameters in CONFIG["families"].items():
            a = signals(bars, family, parameters[0], CONFIG)
            b = signals(future, family, parameters[0], CONFIG)
            pd.testing.assert_frame_equal(a.iloc[:41], b.iloc[:41])
            self.assertTrue((a.iloc[:5] == 0).all().all())
            self.assertTrue((a.iloc[-1] == 0).all())

    def test_sessions_reset_and_early_close(self):
        a = fixture(np.linspace(100, 103, 210), "2024-11-29T14:30:00Z")
        b = fixture(np.linspace(90, 95, 390), "2024-12-02T14:30:00Z")
        joined = {k: pd.concat([a[k], b[k]]) for k in a}
        s = signals(joined, "trend", 3, CONFIG)
        self.assertTrue((s.iloc[209] == 0).all())
        self.assertTrue((s.iloc[210:225] == 0).all().all())
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            for symbol in ("SPY", "QQQ"):
                frame = pd.DataFrame({k: a[k][symbol] for k in a}).reset_index(names="timestamp")
                frame["symbol"] = symbol
                frame[COLUMNS].to_parquet(folder / f"{symbol}.parquet", index=False)
            write_json(
                folder / "manifest.json",
                {
                    "start": "2024-11-29",
                    "end": "2024-11-30",
                    "files": {p.name: digest(p) for p in folder.glob("*.parquet")},
                },
            )
            loaded, quality = load_sessions(folder, ["SPY", "QQQ"])
            self.assertEqual(len(loaded["open"]), 210)
            self.assertEqual(quality["complete_sessions"], 1)

    def test_bad_bars_are_rejected(self):
        bars = fixture([100, 100])
        frame = pd.DataFrame({k: bars[k].SPY for k in bars}).reset_index(names="timestamp")
        frame["symbol"] = "SPY"
        validate_frame(frame)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            validate_frame(pd.concat([frame, frame]))
        frame.loc[0, "high"] = 99
        with self.assertRaisesRegex(ValueError, "OHLC"):
            validate_frame(frame)

    def test_data_pagination_and_entitlement_failure(self):
        session = Mock()
        r1 = Mock(status_code=200, ok=True)
        r1.json.return_value = {"bars": {"SPY": [1]}, "next_page_token": "next"}
        r2 = Mock(status_code=200, ok=True)
        r2.json.return_value = {"bars": {"SPY": [2]}, "next_page_token": None}
        session.get.side_effect = [r1, r2]
        self.assertEqual(
            list(get_pages(session, "/v2/stocks/bars", {}, "bars")), [{"SPY": [1]}, {"SPY": [2]}]
        )
        session.get.side_effect = [Mock(status_code=403, ok=False)]
        with self.assertRaisesRegex(ValueError, "HTTP 403"):
            list(get_pages(session, "/v2/stocks/bars", {}, "bars"))

    def test_holdout_cannot_be_screened(self):
        args = argparse.Namespace(command="screen", start="2025-01-01", end=None)
        with self.assertRaisesRegex(ValueError, "Holdout"):
            research(args, CONFIG)

    def test_short_sample_cannot_pass_statistics(self):
        self.assertEqual(block_test(pd.Series([0.1] * 20), 12)["status"], "insufficient history")
        result = block_test(pd.Series(np.sin(np.arange(300)) / 100), 100)
        self.assertGreaterEqual(result["bonferroni_p"], result["one_sided_p"])

    def test_smoke_run_cannot_be_frozen(self):
        with tempfile.TemporaryDirectory() as directory:
            p = Path(directory)
            write_json(p / "run.json", {"status": "COMPLETE", "mode": "screen"})
            write_json(p / "results.json", {"combined": {"sessions": 3}})
            write_json(p / "data_quality.json", {"dropped_sessions": []})
            with self.assertRaisesRegex(ValueError, "756"):
                freeze(p)

    def test_config_load(self):
        self.assertEqual(config_read("config/baseline.json")["initial_cash"], 100000)

    def test_failed_candidate_does_not_abort_other_experiments(self):
        c = zero_cost()
        c["families"] = {f: [ps[0]] for f, ps in c["families"].items()}
        bars = fixture(np.linspace(100, 101, 80))
        flat = simulate(bars, bars["open"] * 0, c)
        with tempfile.TemporaryDirectory() as directory:
            with patch(
                "intraday_research.backtest.simulate",
                side_effect=[RejectedOrderError("test rejection"), flat, flat, flat],
            ):
                table, selection = evaluate_candidates(Path(directory), bars, c)
            self.assertEqual(len(table), 4)
            self.assertNotIn("opening_range", selection)
            self.assertEqual(len(selection), 3)
            self.assertEqual(table.iloc[0]["status"], "rejected")


if __name__ == "__main__":
    unittest.main()
