"""Paper ledger: plans, fills at the close and the next open, dividends, splits, borrow, and a
copy of the paper-mix rule. Fixtures are synthetic bars and a fake data host; nothing is sent.
"""

import json
import tempfile
import unittest
from pathlib import Path

import exchange_calendars as xc
import numpy as np
import pandas as pd

from intraday_research import ledger_books, paper_ledger, paper_mix

CAL = xc.get_calendar("XNYS")
TZ = paper_mix.TZ
STOCKS = [f"S{i:02d}" for i in range(30)]
D1, D2, D3 = "2026-10-20", "2026-10-21", "2026-10-22"


def at(day, hhmm):
    return pd.Timestamp(f"{day} {hhmm}").tz_localize(TZ)


class FakeData:
    """Daily frames by adjustment ('raw', 'split', 'all'); snapshots at a given price."""

    def __init__(self, frames, trades=None, trade_day=None):
        self.frames, self.trades, self.trade_day = frames, trades or {}, trade_day

    def bars(self, symbols, start, end, adjustment):
        out = {}
        for field, frame in self.frames[adjustment].items():
            out[field] = frame.loc[start:end].reindex(columns=symbols)
        return out

    def snapshots(self, symbols):
        when = at(self.trade_day, "15:39")
        return {s: {"price": p, "time": when, "open": p, "high": p, "low": p, "volume": 1e6}
                for s, p in self.trades.items() if s in symbols}  # fmt: skip


def frames(close, open_=None):
    """{field: frame} from a close frame; open defaults to the close."""
    open_ = close if open_ is None else open_
    return {"open": open_, "high": np.maximum(open_, close), "low": np.minimum(open_, close),
            "close": close, "volume": close * 0 + 1e6}  # fmt: skip


def spy_frames(raw, split=None, total=None):
    days = CAL.sessions_in_range("2025-06-02", D3)
    raw = pd.DataFrame({"SPY": raw}, index=days)
    split = raw if split is None else pd.DataFrame({"SPY": split}, index=days)
    total = split if total is None else pd.DataFrame({"SPY": total}, index=days)
    return {"raw": frames(raw), "split": frames(split), "all": frames(total)}


def flat(n, value=500.0):
    return np.full(n, value)


class Ledger(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name)
        (self.out / "membership-20261020.csv").write_text('date,tickers\n2020-01-02,"SPY"\n')
        self.book = ledger_books.by_id("spy_hold")
        self.n = len(CAL.sessions_in_range("2025-06-02", D3))

    def tearDown(self):
        self.tmp.cleanup()

    def run_at(self, data, when):
        return paper_ledger.run(self.out, data, when, [self.book])

    def curve(self):
        return pd.read_csv(self.out / "spy_hold" / "equity.csv")

    def test_plan_then_fill_at_the_close_with_slippage(self):
        closes = flat(self.n)
        closes[-2] = 510.0  # D2's official close
        data = FakeData(spy_frames(closes), {"SPY": 505.0}, D2)
        paper_ledger.start(self.out, self.book, pd.Timestamp(D1))
        result = self.run_at(data, at(D2, "15:40"))
        self.assertEqual(result["planned"], {"spy_hold": 1})
        plan = json.loads((self.out / "spy_hold" / D2 / "plan.json").read_text())
        self.assertEqual(plan["orders"][0]["qty"], int(100_000 // 505.0))  # sized at the trade
        self.run_at(data, at(D2, "16:31"))
        fill = json.loads((self.out / "spy_hold" / D2 / "fill.json").read_text())["fills"][0]
        self.assertAlmostEqual(fill["price"], 510.0 * 1.0002, places=4)  # official close
        row = self.curve().iloc[-1]
        self.assertEqual(row.session, D2)
        self.assertAlmostEqual(row.equity, 100_000 - 198 * 510 * 0.0002, places=2)
        self.assertAlmostEqual(row.stress_equity, row.equity - 0.0003 * 198 * 510, places=2)

    def test_a_plan_is_made_once_and_never_rewritten(self):
        data = FakeData(spy_frames(flat(self.n)), {"SPY": 500.0}, D2)
        paper_ledger.start(self.out, self.book, pd.Timestamp(D1))
        self.run_at(data, at(D2, "15:40"))
        path = self.out / "spy_hold" / D2 / "plan.json"
        before = path.read_text()
        data.trades = {"SPY": 400.0}
        self.assertEqual(self.run_at(data, at(D2, "15:45"))["planned"], {})
        self.assertEqual(path.read_text(), before)

    def test_quiet_outside_the_window(self):
        data = FakeData(spy_frames(flat(self.n)), {"SPY": 500.0}, D2)
        paper_ledger.start(self.out, self.book, pd.Timestamp(D1))
        self.assertIn("not in", self.run_at(data, at(D2, "11:00"))["planned"])
        self.assertFalse((self.out / "spy_hold" / D2).exists())

    def test_missed_close_fills_at_the_next_open(self):
        opens = flat(self.n)
        opens[-1] = 490.0  # D3's open
        f = spy_frames(flat(self.n))
        for k in f:
            f[k]["open"] = f[k]["open"].copy()
            f[k]["open"].iloc[-1] = 490.0
        data = FakeData(f)
        paper_ledger.start(self.out, self.book, pd.Timestamp(D1))
        result = self.run_at(data, at(D3, "08:45"))  # D2's close was missed
        self.assertEqual((result["mode"], result["session"]), ("open", D2))
        plan = json.loads((self.out / "spy_hold" / D2 / "plan-open.json").read_text())
        self.assertEqual(plan["fill_session"], D3)
        self.run_at(data, at(D3, "17:00"))
        fill = json.loads((self.out / "spy_hold" / D2 / "fill.json").read_text())
        self.assertEqual(fill["filled_session"], D3)
        self.assertAlmostEqual(fill["fills"][0]["price"], 490.0 * 1.0002, places=4)
        qty = fill["fills"][0]["qty"]
        row = self.curve().iloc[-1]  # bought at 490, marked at the 500 close
        self.assertAlmostEqual(row.equity, 100_000 + qty * (500 - 490 * 1.0002), places=2)

    def test_a_close_plan_counts_an_unfilled_open_plan_from_a_missed_close(self):
        # 27 and 28 Oct 2026: the 15:42 plan crashed on a pending plan-open.json, whose orders
        # are {price, qty, side, symbol} with no session, so every close was missed
        data = FakeData(spy_frames(flat(self.n)), {"SPY": 500.0}, D3)
        paper_ledger.start(self.out, self.book, pd.Timestamp(D1))
        self.run_at(data, at(D3, "08:45"))  # D2's close was missed: an open plan for D3
        pending = json.loads((self.out / "spy_hold" / D2 / "plan-open.json").read_text())
        self.assertEqual(sorted(pending["orders"][0]), ["price", "qty", "side", "symbol"])
        result = self.run_at(data, at(D3, "15:40"))
        self.assertEqual((result["mode"], result["planned"]), ("close", {"spy_hold": 0}))  # orders
        plan = json.loads((self.out / "spy_hold" / D3 / "plan.json").read_text())
        self.assertEqual(plan["shares"], {"SPY": pending["orders"][0]["qty"]})
        self.assertEqual(plan["orders"], [])  # the pending buy is not bought twice

    def test_a_catch_up_run_in_the_close_window_never_plans(self):
        # the dashboard's Refresh: between 15:30 and 15:49 it must not make the close plan
        data = FakeData(spy_frames(flat(self.n)), {"SPY": 500.0}, D2)
        paper_ledger.start(self.out, self.book, pd.Timestamp(D1))
        result = paper_ledger.run(self.out, data, at(D2, "15:40"), [self.book], catch_up=True)
        self.assertEqual(result["planned"], "catch-up only: never plans")
        self.assertFalse((self.out / "spy_hold" / D2).exists())
        self.assertEqual(self.run_at(data, at(D2, "15:42"))["planned"], {"spy_hold": 1})

    def test_split_keeps_equity_and_dividend_goes_to_cash(self):
        raw, split, total = flat(self.n), flat(self.n), flat(self.n)
        raw[-1] = 250.0  # a 2-for-1 split on D3: raw halves, split-adjusted is unchanged
        total[:-1] = 500.0 / 1.01  # a 1% dividend going ex on D3
        data = FakeData(spy_frames(raw, split, total), {"SPY": 500.0}, D2)
        paper_ledger.start(self.out, self.book, pd.Timestamp(D1))
        self.run_at(data, at(D2, "15:40"))
        self.run_at(data, at(D3, "17:00"))
        state = paper_ledger.read_state(self.out, "spy_hold")
        self.assertEqual(state["positions"]["SPY"]["shares"], 2 * 200)
        rows = self.curve()
        held = 200 * 500.0
        self.assertAlmostEqual(rows.iloc[-1].dividends, held * 0.01, places=2)
        self.assertAlmostEqual(rows.iloc[-1].equity - rows.iloc[-2].equity, held * 0.01, places=2)

    def test_short_book_pays_borrow_and_dividends(self):
        short = {**self.book, "id": "spy_short", "allow_short": True, "borrow": 0.036,
                 "decide": lambda view, market: view["shares"] or {"SPY": -100}}  # fmt: skip
        total = flat(self.n)
        total[:-1] = 500.0 / 1.01
        data = FakeData(spy_frames(flat(self.n), None, total), {"SPY": 500.0}, D2)
        paper_ledger.start(self.out, short, pd.Timestamp(D1))
        paper_ledger.run(self.out, data, at(D2, "15:40"), [short])
        paper_ledger.run(self.out, data, at(D3, "17:00"), [short])
        rows = pd.read_csv(self.out / "spy_short" / "equity.csv")
        self.assertAlmostEqual(rows.iloc[-1].dividends, -500.0, places=2)
        self.assertAlmostEqual(rows.iloc[-1].borrow, 50_000 * 0.036 / 360 * 2, places=2)

    def test_a_halted_holding_keeps_its_value_and_resumes(self):
        closes = flat(self.n)
        closes[-2], closes[-1] = np.nan, 510.0  # no D2 bar, then trading again on D3
        data = FakeData(spy_frames(closes))
        paper_ledger.seed_from_account(self.out, self.book, pd.Timestamp(D1), {"SPY": 100},
                                       50_000.0, {}, {"SPY": 500.0})  # fmt: skip
        self.run_at(data, at(D3, "17:00"))
        rows = self.curve()
        self.assertEqual(list(rows.equity), [100_000.0, 100_000.0, 101_000.0])

    def test_long_only_books_cannot_short(self):
        bad = {**self.book, "id": "bad", "decide": lambda view, market: {"SPY": -10}}
        data = FakeData(spy_frames(flat(self.n)), {"SPY": 500.0}, D2)
        paper_ledger.start(self.out, bad, pd.Timestamp(D1))
        made = paper_ledger.run(self.out, data, at(D2, "15:40"), [bad])
        self.assertEqual(made["planned"], {"bad": 0})

    def test_plan_refuses_a_book_that_is_behind(self):
        data = FakeData(spy_frames(flat(self.n)), {"SPY": 500.0}, D3)
        paper_ledger.start(self.out, self.book, pd.Timestamp(D1))
        clock = paper_ledger.clock_at(at(D3, "15:40"), CAL)
        with self.assertRaises(ValueError):
            paper_ledger.plan(self.out, data, CAL, clock, ["SPY"], [self.book])


class CopiesThePaperMix(unittest.TestCase):
    """The copy book's orders equal the paper-mix runner's on the same inputs."""

    def test_same_orders_as_paper_mix(self):
        from tests.test_paper_mix import STOCKS as MIX_STOCKS
        from tests.test_paper_mix import fake_bars

        raw = fake_bars()
        days = sorted({b["t"][:10] for b in raw["S00"]})
        close = pd.DataFrame({s: [b["c"] for b in raw[s]] for s in MIX_STOCKS},
                             index=pd.DatetimeIndex(days))  # fmt: skip
        f = frames(close.loc[:"2026-10-20"])
        trades = {s: close[s].iloc[-2] * (0.985 if s in MIX_STOCKS[:3] else 1.01)
                  for s in MIX_STOCKS}  # fmt: skip
        session = pd.Timestamp("2026-10-21")
        px = paper_ledger.market_frame(f, {s: {"price": p, "time": at("2026-10-21", "15:39")}
                                           for s, p in trades.items()}, session, "close")  # fmt: skip
        snap = {"equity": 100_000.0, "positions": {}, "open_orders": 0}
        mix = paper_mix.build_plan({"close": f["close"]}, {s: (p, at("2026-10-21", "15:39"))
                                   for s, p in trades.items()}, set(MIX_STOCKS), snap, {},
                                   "close", session, CAL)  # fmt: skip
        view = {"shares": {}, "equity": 100_000.0, "cash": 100_000.0, "entries": {}, "age": {}}
        target = ledger_books.decide_stock_rsi2(view, {"px": px, "members": set(MIX_STOCKS),
                                                       "session": session, "mode": "close"})  # fmt: skip
        self.assertTrue(target)
        self.assertEqual(target, mix["stock_targets"])


class FakeReader:
    def __init__(self, fills=None):
        self.fills = fills or []

    def get(self, url, **params):
        path = url[len(paper_mix.PAPER) :]
        if path == "/v2/account":
            return {"cash": "50000"}
        if path == "/v2/positions":
            return [{"symbol": "SPY", "qty": "100"}]
        if path == "/v2/orders":
            return [] if params.get("status") == "open" else self.fills
        raise AssertionError(path)


class SeedAndCompare(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name) / "ledger"
        self.mix = Path(self.tmp.name) / "paper-mix"
        self.out.mkdir()
        (self.out / "membership-20261020.csv").write_text('date,tickers\n2020-01-02,"SPY"\n')
        n = len(CAL.sessions_in_range("2025-06-02", D3))
        closes = flat(n)
        closes[-1] = 520.0
        self.data = FakeData(spy_frames(closes), {"SPY": 515.0}, D3)
        self.book = {**ledger_books.by_id("spy_hold"), "id": "copy", "seed": "paper-mix",
                     "decide": lambda view, market: {}}  # fmt: skip

    def tearDown(self):
        self.tmp.cleanup()

    def test_seed_copies_the_account_at_the_last_close(self):
        state = paper_ledger.seed_from_paper_mix(self.out, self.book, FakeReader(), self.data,
                                                 at(D2, "17:00"), CAL)  # fmt: skip
        self.assertEqual(state["last_session"], D2)
        self.assertEqual(state["seeded"]["equity"], 50_000 + 100 * 500.0)
        with self.assertRaises(ValueError):  # never while the market is open
            paper_ledger.seed_from_paper_mix(self.out, {**self.book, "id": "x"}, FakeReader(),
                                             self.data, at(D3, "11:00"), CAL)  # fmt: skip

    def test_compare_lines_up_orders_and_fills(self):
        paper_ledger.seed_from_paper_mix(self.out, self.book, FakeReader(), self.data,
                                         at(D2, "17:00"), CAL)  # fmt: skip
        reader = FakeReader([{"client_order_id": f"mix-{D3}-SPY", "filled_qty": "100",
                              "filled_avg_price": "519.48"}])  # fmt: skip
        paper_ledger.run(self.out, self.data, at(D3, "15:40"), [self.book], reader)
        (self.mix / D3).mkdir(parents=True)
        sell = {"symbol": "SPY", "side": "sell", "qty": 100, "price": 515.0}
        (self.mix / D3 / "plan.json").write_text(json.dumps({"orders": [sell]}))
        paper_ledger.run(self.out, self.data, at(D3, "17:00"), [self.book], reader)
        rows = paper_ledger.compare_with_paper_mix(self.out, self.book, reader, self.mix)
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0]["same_order"])
        self.assertEqual(rows[0]["ledger_close"], 520.0)
        self.assertAlmostEqual(rows[0]["gap_bp"], (520 / 519.48 - 1) * 1e4, places=1)


class Dashboard(unittest.TestCase):
    def test_panel_lists_every_registered_book(self):
        from intraday_research import dashboard

        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "spy_hold"
            folder.mkdir()
            pd.DataFrame([{"session": D1, "equity": 100_000.0, "stress_equity": 100_000.0,
                           "positions": 0},
                          {"session": D2, "equity": 101_000.0, "stress_equity": 100_900.0,
                           "positions": 1}]).to_csv(folder / "equity.csv", index=False)  # fmt: skip
            rows = dashboard.ledger_rows(tmp)
            page = dashboard.ledger_panel(rows)
        self.assertEqual(len(rows), len(ledger_books.BOOKS))
        self.assertIn(f"{len(ledger_books.BOOKS)} registered · 1 running", page)
        self.assertIn("+1.00%", page)
        self.assertIn("not started", page)


if __name__ == "__main__":
    unittest.main()
