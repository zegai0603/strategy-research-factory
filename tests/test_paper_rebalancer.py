"""Paper rebalancer: month-end targets, order netting and submission refusals.

Fixtures are synthetic random walks and a fake paper API; nothing reaches Alpaca.
"""

import json
import tempfile
import unittest
from pathlib import Path

import exchange_calendars as xc
import pandas as pd

from intraday_research.factory_data import load_daily_panel
from intraday_research.fixed_portfolio import REGISTRATION, targets
from intraday_research.paper_rebalancer import (
    PAPER,
    PaperAccount,
    build_plan,
    month_end_weights,
    orders,
    submit,
)
from tests.test_strategy_factory import DAILY, write_daily

REG = json.loads(Path(REGISTRATION).read_text())
CAL = xc.get_calendar("XNYS")
OPEN = "2025-01-02T09:30:00-05:00"


class Reply:
    def __init__(self, body, code=200):
        self.body, self.status_code, self.ok, self.text = body, code, code < 400, ""

    def json(self):
        return self.body


class FakeSession:
    """Answers the paper endpoints the rebalancer reads; records every order body."""

    def __init__(self, positions=None, open_orders=0, next_open=OPEN, is_open=False):
        self.positions, self.is_open = positions or {}, is_open
        self.open_orders, self.next_open, self.posted = open_orders, next_open, []

    def get(self, url, params=None, timeout=None):
        assert url.startswith(PAPER + "/")
        path = url[len(PAPER) :]
        if path == "/v2/clock":
            return Reply({"is_open": self.is_open, "next_open": self.next_open})
        if path == "/v2/account":
            return Reply({"status": "ACTIVE", "trading_blocked": False,
                          "account_blocked": False, "equity": "100000"})  # fmt: skip
        if path == "/v2/positions":
            return Reply([{"symbol": s, "qty": str(q)} for s, q in self.positions.items()])
        return Reply([{}] * self.open_orders)

    def post(self, url, json=None, timeout=None):
        assert url == PAPER + "/v2/orders"
        self.posted.append(json)
        return Reply({**json, "id": str(len(self.posted)), "status": "accepted"})


def panel_until(root, end):
    return load_daily_panel({"symbols": DAILY["symbols"], "reserved_holdout": None,
                             "splits": {"paper": ["2023-01-03", end]},
                             "data": {"total_return": str(root / "total"),
                                      "price": str(root / "price")}})  # fmt: skip


class PaperRebalancerChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        write_daily(root / "a")
        write_daily(root / "b", end="2024-12-20")
        cls.full, cls.mid = (
            panel_until(root / "a", "2024-12-31"),
            panel_until(root / "b", "2024-12-20"),
        )

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_targets_come_from_the_last_completed_month_end(self):
        decided, weights = month_end_weights(self.full, REG["rules"], CAL)
        self.assertEqual(decided, "2024-12-31")
        decided, weights = month_end_weights(self.mid, REG["rules"], CAL)
        self.assertEqual(decided, "2024-11-29")
        # The backtest treats the final bar as a rebalance; a live month is still running.
        book = targets(self.mid, REG["rules"])
        pd.testing.assert_series_equal(weights, book.loc["2024-11-29"], check_names=False)
        self.assertFalse(weights.equals(book.iloc[-1]))

    def test_orders_net_holdings_skip_small_trades_and_sell_first(self):
        weights = pd.Series({"SPY": 0.5, "TLT": 0.3, "GLD": 0.2})
        prices = pd.Series({"SPY": 500.0, "TLT": 90.0, "GLD": 200.0})
        held = {"SPY": 120, "TLT": 333, "GLD": 50}
        out = orders(weights, prices, 100_000, held, 100)
        self.assertEqual(out, [{"symbol": "SPY", "side": "sell", "qty": 20, "price": 500.0},
                               {"symbol": "GLD", "side": "buy", "qty": 50, "price": 200.0}])  # fmt: skip
        with self.assertRaisesRegex(ValueError, "outside the portfolio"):
            orders(weights, prices, 100_000, {"AAPL": 1}, 100)

    def test_plan_refuses_stale_bars_and_open_orders(self):
        snap = {"equity": 100_000.0, "positions": {}, "open_orders": 0}
        clock = {"is_open": False, "next_open": OPEN}
        result = build_plan(self.full, REG, clock, snap, CAL)
        self.assertEqual(result["decided"], "2024-12-31")
        self.assertTrue(all(o["side"] == "buy" for o in result["orders"]))
        with self.assertRaisesRegex(ValueError, "not the session before"):
            build_plan(self.mid, REG, clock, snap, CAL)
        with self.assertRaisesRegex(ValueError, "open orders"):
            build_plan(self.full, REG, clock, {**snap, "open_orders": 1}, CAL)

    def test_payout_sets_aside_gains_above_starting_capital(self):
        clock = {"is_open": False, "next_open": OPEN}
        up = build_plan(self.full, REG, clock, {"equity": 112_000.0, "positions": {},
                                                "open_orders": 0}, CAL, paid_total=5_000.0)  # fmt: skip
        self.assertEqual(up["payout"], 7_000.0)
        self.assertEqual(up["invested_equity"], 100_000.0)
        down = build_plan(self.full, REG, clock, {"equity": 103_000.0, "positions": {},
                                                  "open_orders": 0}, CAL, paid_total=5_000.0)  # fmt: skip
        self.assertEqual(down["payout"], 0.0)
        self.assertEqual(down["invested_equity"], 98_000.0)
        value = sum(o["qty"] * o["price"] for o in down["orders"])
        self.assertLessEqual(value, 98_000.0 * sum(down["weights"].values()))

    def test_submit_sends_the_plan_once_and_records_the_payout(self):
        snap = {"equity": 101_000.0, "positions": {}, "open_orders": 0}
        reviewed = build_plan(self.full, REG, {"is_open": False, "next_open": OPEN}, snap, CAL)
        night = pd.Timestamp("2025-01-01 20:00", tz="America/New_York")
        with tempfile.TemporaryDirectory() as tmp:
            path = write_plan(Path(tmp), reviewed)
            fake = FakeSession()
            sent = submit(path, PaperAccount(fake), now=night)
            self.assertEqual(len(sent), len(reviewed["orders"]))
            self.assertTrue(all(b["time_in_force"] == "day" and b["type"] == "market"
                                for b in fake.posted))  # fmt: skip
            self.assertEqual(
                fake.posted[0]["client_order_id"],
                f"fp-2025-01-02-{reviewed['orders'][0]['symbol']}",
            )
            self.assertTrue(json.loads((path.parent / "submitted.json").read_text())["complete"])
            ledger = json.loads((Path(tmp) / "payouts.json").read_text())
            self.assertEqual(ledger, [{"open": "2025-01-02", "payout": 1000.0,
                                       "paid_total": 1000.0}])  # fmt: skip
            with self.assertRaisesRegex(ValueError, "already submitted"):
                submit(path, PaperAccount(FakeSession()), now=night)

    def test_submit_refuses_changed_account_ledger_or_open(self):
        snap = {"equity": 100_000.0, "positions": {}, "open_orders": 0}
        reviewed = build_plan(self.full, REG, {"is_open": False, "next_open": OPEN}, snap, CAL)
        night = pd.Timestamp("2025-01-01 20:00", tz="America/New_York")
        cases = [(FakeSession(positions={"SPY": 3}), night, "changed since the plan"),
                 (FakeSession(open_orders=1), night, "changed since the plan"),
                 (FakeSession(next_open="2025-01-03T09:30:00-05:00"), night, "next open"),
                 (FakeSession(is_open=True), night, "next open"),
                 (FakeSession(), night, "ledger changed")]  # fmt: skip
        for fake, now, message in cases:
            with tempfile.TemporaryDirectory() as tmp:
                path = write_plan(Path(tmp), reviewed)
                if message == "ledger changed":
                    (Path(tmp) / "payouts.json").write_text(json.dumps([{"paid_total": 1.0}]))
                with self.assertRaisesRegex(ValueError, message):
                    submit(path, PaperAccount(fake), now=now)
                self.assertEqual(fake.posted, [])


def write_plan(root, reviewed):
    path = root / "2025-01-01" / "plan.json"
    path.parent.mkdir()
    path.write_text(json.dumps(reviewed))
    return path


if __name__ == "__main__":
    unittest.main()
