"""Paper mix runner: key guard, stock targets, order netting, close and next-open plans.

Fixtures are synthetic random walks and a fake Alpaca API; nothing reaches Alpaca.
"""

import json
import tempfile
import unittest
from pathlib import Path

import exchange_calendars as xc
import numpy as np
import pandas as pd
import requests
from urllib3.exceptions import ConnectTimeoutError, MaxRetryError

from intraday_research.paper_mix import (
    DATA,
    PAPER,
    Account,
    load_keys,
    net_orders,
    plan,
    resilient,
    run,
    stock_targets,
    submit,
)

CAL = xc.get_calendar("XNYS")
TODAY = "2026-10-21"
LAST = pd.Timestamp("2026-10-20")
AT = f"{TODAY}T15:40:00-04:00"
NEXT_OPEN = "2026-10-22T09:30:00-04:00"
MORNING = "2026-10-22T08:45:00-04:00"  # market shut, before the fallback open
STOCKS = [f"S{i:02d}" for i in range(30)]


def walk(seed, n, drift=0.0004, vol=0.012, dip=False):
    r = np.random.default_rng(seed).normal(drift, vol, n)
    if dip:
        r[-2:] = -0.025
    return 50 * np.exp(np.cumsum(r))


def fake_bars():
    sessions = CAL.sessions_in_range(LAST - pd.Timedelta(days=500), pd.Timestamp(TODAY))
    out = {}
    for i, s in enumerate(STOCKS + ["UUP", "TLT"]):
        dip = s in STOCKS[:3]  # steady risers that fall hard into the last session
        close = walk(i, len(sessions), drift=0.003 if dip else 0.0004, dip=dip)
        out[s] = [{"t": f"{d:%Y-%m-%d}T04:00:00Z", "o": c, "h": c * 1.01, "l": c * 0.99, "c": c}
                  for d, c in zip(sessions, close)]  # fmt: skip
    return out


class Reply:
    def __init__(self, body, code=200):
        self.body, self.status_code, self.ok, self.text = body, code, code < 400, ""

    def json(self):
        return self.body


class FakeSession:
    """Answers the paper and data endpoints the runner reads; records every order body."""

    def __init__(self, bars, positions=None, at=AT, is_open=True, trade_day=TODAY):
        self.bars, self.positions, self.posted = bars, positions or {}, []
        self.at, self.is_open, self.trade_day = at, is_open, trade_day
        self.final = {}  # symbol: (status, filled_qty) that Alpaca reports later

    def get(self, url, params=None, timeout=None):
        if url == DATA + "/v2/stocks/bars":
            first, end = params["start"][:10], params["end"][:10]
            return Reply({"bars": {s: [b for b in self.bars[s] if first <= b["t"][:10] <= end]
                                   for s in params["symbols"].split(",") if s in self.bars}})  # fmt: skip
        if url == DATA + "/v2/stocks/snapshots":
            out = {}
            for s in params["symbols"].split(","):
                # the day's move from the last close: dippers fall 1.5% more, the rest rise 1%
                last = self.bars[s][-2]["c"] if s in self.bars else 100.0  # LAST close
                move = 0.985 if s in STOCKS[:3] else 1.01
                out[s] = {"latestTrade": {"p": last * move, "t": f"{self.trade_day}T19:39:00Z"}}
            return Reply(out)
        assert url.startswith(PAPER + "/")
        path = url[len(PAPER) :]
        if path == "/v2/clock":
            return Reply({"is_open": self.is_open, "timestamp": self.at, "next_open": NEXT_OPEN})
        if path == "/v2/account":
            return Reply({"status": "ACTIVE", "trading_blocked": False,
                          "account_blocked": False, "equity": "100000"})  # fmt: skip
        if path == "/v2/positions":
            return Reply([{"symbol": s, "qty": str(q)} for s, q in self.positions.items()])
        if path.startswith("/v2/orders/"):
            n = int(path.rsplit("/", 1)[1])  # orders another fake session sent count as filled
            o = self.posted[n - 1] if n <= len(self.posted) else {"symbol": "?", "qty": "1"}
            status, filled = self.final.get(o["symbol"], ("filled", o["qty"]))
            return Reply({**o, "status": status, "filled_qty": filled, "filled_avg_price": None})
        return Reply([])

    def post(self, url, json=None, timeout=None):
        assert url == PAPER + "/v2/orders"
        self.posted.append(json)
        return Reply({**json, "id": str(len(self.posted)), "status": "accepted"})


def write_membership(folder):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "membership-20261020.csv").write_text(
        'date,tickers\n2020-01-02,"' + ",".join(STOCKS) + '"\n'
    )


class KeyGuard(unittest.TestCase):
    def test_refuses_the_fixed_portfolio_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            mine, other = Path(tmp) / ".env.paper-mix", Path(tmp) / ".env"
            mine.write_text("APCA_API_KEY_ID=PK1\nAPCA_API_SECRET_KEY=x\n")
            other.write_text("APCA_API_KEY_ID=PK1\nAPCA_API_SECRET_KEY=y\n")
            with self.assertRaises(ValueError):
                load_keys(mine, other)
            other.write_text("APCA_API_KEY_ID=PK2\nAPCA_API_SECRET_KEY=y\n")
            self.assertEqual(load_keys(mine, other)["APCA-API-KEY-ID"], "PK1")

    def test_refuses_missing_keys(self):
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(ValueError):
            load_keys(Path(tmp) / ".env.paper-mix", Path(tmp) / ".env")


class Network(unittest.TestCase):
    def test_a_failed_connection_is_retried_for_gets_only(self):
        retry = resilient(requests.Session()).get_adapter(PAPER).max_retries
        self.assertEqual((retry.connect, retry.read, retry.status), (5, 0, 0))
        self.assertEqual(set(retry.allowed_methods), {"GET"})
        waited = 0.0
        for _ in range(5):  # every retry, then the sixth failure gives up
            retry = retry.increment("GET", "/v2/clock", error=ConnectTimeoutError())
            waited += retry.get_backoff_time()
        self.assertLessEqual(waited, 150)  # inside the 15:40-15:49 window
        with self.assertRaises(MaxRetryError):
            retry.increment("GET", "/v2/clock", error=ConnectTimeoutError())


class Targets(unittest.TestCase):
    def test_stock_exits_then_lowest_rsi_entries(self):
        sig = pd.DataFrame({"close": [10.0, 10, 10, 10, 10, 10],
                            "has": True, "eligible": [True, True, True, True, True, False],
                            "trend": True, "rsi": [50, 5, 40, 3, 8, 1],
                            "ma5": [9.0, 11, 11, 11, 11, 11]},
                           index=["A", "B", "C", "D", "E", "F"])  # fmt: skip
        held, age = {"A": 100, "B": 100, "C": 100}, {"A": 2, "B": 10, "C": 3}
        target, sells, new = stock_targets(sig, held, age, 100_000)
        self.assertEqual(sells, ["A", "B"])  # above its 5-day average; held 10 sessions
        self.assertEqual(new, ["D", "B", "E"])  # F is not eligible; B may be bought back
        self.assertEqual(target, {"C": 100, "D": 1000, "B": 1000, "E": 1000})

    def test_stock_entries_stop_when_the_account_is_spent(self):
        sig = pd.DataFrame({"close": 10.0, "has": True, "eligible": True, "trend": True,
                            "rsi": [5.0, 6, 7], "ma5": 11.0}, index=["A", "B", "C"])  # fmt: skip
        target, _, new = stock_targets(sig, {}, {}, 18_000)
        self.assertEqual(new, ["A", "B", "C"])
        self.assertEqual(sum(target.values()), 540)

    def test_flip_only_closes_and_small_changes_wait(self):
        prices = pd.Series({"TLT": 90.0, "GLD": 300.0})
        self.assertEqual(net_orders({"TLT": -10}, {"TLT": 5}, prices),
                         [{"symbol": "TLT", "side": "sell", "qty": 5, "price": 90.0}])  # fmt: skip
        self.assertEqual(net_orders({"GLD": 11}, {"GLD": 10}, prices, 500.0), [])
        self.assertEqual(len(net_orders({}, {"GLD": 1}, prices, 500.0)), 1)


class PlanAndSubmit(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name) / "paper-mix"
        write_membership(self.out)
        self.bars = fake_bars()

    def tearDown(self):
        self.tmp.cleanup()

    def test_plan_refuses_outside_the_close_window(self):
        for kw in [{"is_open": False}, {"at": f"{TODAY}T14:00:00-04:00"},
                   {"at": f"{TODAY}T15:49:30-04:00"}]:  # fmt: skip
            with self.subTest(**kw), self.assertRaises(ValueError):
                plan(self.out, Account(FakeSession(self.bars, **kw)))

    def test_run_is_quiet_while_the_market_is_open_outside_the_window(self):
        session = FakeSession(self.bars, at=f"{TODAY}T11:00:00-04:00")
        self.assertIn("skipped", run(self.out, Account(session)))
        self.assertEqual(session.posted, [])

    def test_plan_refuses_stale_trades(self):
        with self.assertRaises(ValueError):
            plan(self.out, Account(FakeSession(self.bars, trade_day="2026-10-20")))

    def test_run_sends_close_orders_once_and_closes_etfs(self):
        session = FakeSession(self.bars, positions={"UUP": 810, "TLT": -1})
        account = Account(session)
        path, result = plan(self.out, account)
        self.assertEqual((result["mode"], result["session"]), ("close", TODAY))
        self.assertEqual(result["etf_sells"], ["TLT", "UUP"])
        self.assertTrue(result["stock_buys"])
        self.assertTrue(all(result["lowest_rsi"][s]["rsi"] < 10 for s in result["stock_buys"]))
        for s in result["stock_buys"]:  # a full 10% slot each
            value = result["stock_targets"][s] * result["lowest_rsi"][s]["close"]
            self.assertAlmostEqual(value, 10_000, delta=result["lowest_rsi"][s]["close"])
        sent = submit(path, account)
        self.assertEqual(len(sent), len(result["orders"]))
        by = {o["symbol"]: o for o in session.posted}
        self.assertEqual((by["UUP"]["side"], by["UUP"]["qty"]), ("sell", "810"))
        self.assertEqual((by["TLT"]["side"], by["TLT"]["qty"]), ("buy", "1"))
        ids = [o["client_order_id"] for o in session.posted]
        self.assertTrue(all(i.startswith(f"mix-{TODAY}-") for i in ids))
        self.assertTrue(all(o["type"] == "market" and o["time_in_force"] == "day"
                            for o in session.posted))  # fmt: skip
        entries = json.loads((self.out / "entries.json").read_text())
        self.assertEqual({s for s, d in entries.items() if d == TODAY}, set(result["stock_buys"]))
        self.assertIn("skipped", run(self.out, account))
        self.assertEqual(len(session.posted), len(sent))

    def test_submit_refuses_after_the_cutoff(self):
        path, _ = plan(self.out, Account(FakeSession(self.bars)))
        late = FakeSession(self.bars, at=f"{TODAY}T15:50:00-04:00")
        with self.assertRaises(ValueError):
            submit(path, Account(late))
        self.assertEqual(late.posted, [])
        morning = FakeSession(self.bars, at=MORNING, is_open=False)  # the unsent close falls back
        self.assertEqual(run(self.out, Account(morning))["mode"], "open")
        self.assertTrue(morning.posted)

    def test_missed_close_is_traded_at_the_next_open(self):
        session = FakeSession(self.bars, positions={"UUP": 810}, at=MORNING, is_open=False)
        account = Account(session)
        result = run(self.out, account)
        self.assertEqual(result["mode"], "open")
        plan_ = json.loads(Path(result["plan"]).read_text())
        self.assertEqual((plan_["mode"], plan_["session"]), ("open", TODAY))
        self.assertTrue(plan_["stock_buys"])
        self.assertTrue(all(o["time_in_force"] == "day" for o in session.posted))
        ids = [o["client_order_id"] for o in session.posted]
        self.assertTrue(all(i.startswith(f"mix-{TODAY}-") for i in ids))
        self.assertIn({"symbol": "UUP", "qty": "810", "side": "sell"},
                      [{k: o[k] for k in ["symbol", "qty", "side"]} for o in session.posted])  # fmt: skip
        entries = json.loads((self.out / "entries.json").read_text())
        self.assertEqual({s for s, d in entries.items() if d == TODAY}, set(plan_["stock_buys"]))
        self.assertIn("skipped", run(self.out, account))
        self.assertEqual(len(session.posted), len(plan_["orders"]))

    def test_fallback_waits_for_final_bars_and_skips_a_traded_close(self):
        early = FakeSession(self.bars, at=f"{TODAY}T16:10:00-04:00", is_open=False)
        self.assertIn("skipped", run(self.out, Account(early)))
        self.assertEqual(early.posted, [])
        run(self.out, Account(FakeSession(self.bars)))  # traded at the close
        later = FakeSession(self.bars, at=MORNING, is_open=False)
        self.assertIn("already traded", run(self.out, Account(later))["skipped"])
        self.assertEqual(later.posted, [])

    def test_later_runs_record_how_the_orders_ended(self):
        session = FakeSession(self.bars, positions={"UUP": 810})
        run(self.out, Account(session))  # traded at the close
        session.at, session.is_open = f"{TODAY}T15:45:00-04:00", True
        session.final = {"UUP": ("new", "0")}  # still working: nothing recorded yet
        self.assertNotIn("fills", run(self.out, Account(session)))
        session.at, session.is_open = f"{TODAY}T16:40:00-04:00", False
        session.final = {"UUP": ("expired", "300")}
        fills = run(self.out, Account(session))["fills"][TODAY]
        self.assertEqual(fills, {"filled": len(session.posted) - 1, "partial": 1, "unfilled": 0})
        rows = json.loads((self.out / TODAY / "fills.json").read_text())
        self.assertIn(("UUP", "expired", "300"), [(r["symbol"], r["status"], r["filled_qty"])
                                                  for r in rows])  # fmt: skip
        self.assertNotIn("fills", run(self.out, Account(session)))  # recorded once

    def test_an_etf_left_by_an_expired_close_order_is_sold_with_a_day_market_order(self):
        # 21-23 October 2026: market-on-close (`cls`) sells of the ETFs were accepted at 15:40
        # and expired at 16:00 in Alpaca's paper simulator, most with nothing filled. The plan
        # re-sells whatever is still held, and no order is ever sent on the close auction.
        session = FakeSession(self.bars, positions={"UUP": 510})  # 300 of 810 filled earlier
        account = Account(session)
        path, result = plan(self.out, account)
        self.assertEqual(result["etf_sells"], ["UUP"])
        submit(path, account)
        uup = [o for o in session.posted if o["symbol"] == "UUP"]
        self.assertEqual([(o["side"], o["qty"]) for o in uup], [("sell", "510")])
        self.assertNotIn("cls", {o["time_in_force"] for o in session.posted})
        self.assertEqual({o["type"] for o in session.posted}, {"market"})

    def sent(self, session, **plan_):
        folder = self.out / session
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "plan.json").write_text(json.dumps({"mode": "close", "session": session,
                                                      **plan_}))  # fmt: skip
        (folder / "submitted.json").write_text("{}")

    def test_an_exit_whose_sell_expired_is_sold_at_the_next_close(self):
        # ADM, October 2026: bought on the 19th's signal; the rule exited it on the 23rd, the
        # sell expired unfilled, and the 26th's plan, with no entry left, kept it at age 0
        self.sent("2026-10-16", stock_buys=["S10"], stock_sells=[],
                  entries_after={"S10": "2026-10-16"})  # fmt: skip
        self.sent("2026-10-20", stock_buys=[], stock_sells=["S10"], entries_after={})
        (self.out / "entries.json").write_text("{}")
        session = FakeSession(self.bars, positions={"S10": 62})
        result = plan(self.out, Account(session))[1]
        self.assertIn({"symbol": "S10", "side": "sell", "qty": 62}, [
            {k: o[k] for k in ["symbol", "side", "qty"]} for o in result["orders"]])  # fmt: skip
        self.assertEqual(result["carried_exits"],
                         {"S10": {"exit_session": "2026-10-20", "entry": "2026-10-16"}})  # fmt: skip
        self.assertIn("S10", result["stock_sells"])
        self.assertNotIn("S10", result["stock_targets"])
        self.assertEqual(result["stock_age"]["S10"], 3)  # from its entry, not 0
        self.assertEqual(result["entries_after"]["S10"], "2026-10-16")  # kept for the record

    def test_the_rest_of_a_partly_filled_exit_is_sold(self):
        # ESS, 21 October 2026: 18 to sell, 7 filled; the 11 left are still an exit
        self.sent("2026-10-16", stock_buys=["S11"], stock_sells=[],
                  entries_after={"S11": "2026-10-16"})  # fmt: skip
        self.sent("2026-10-20", stock_buys=[], stock_sells=["S11"],
                  entries_after={"S11": "2026-10-16"})  # fmt: skip
        result = plan(self.out, Account(FakeSession(self.bars, positions={"S11": 11})))[1]
        sells = {o["symbol"]: o["qty"] for o in result["orders"] if o["side"] == "sell"}
        self.assertEqual(sells["S11"], 11)
        self.assertEqual(result["carried_exits"]["S11"]["entry"], "2026-10-16")

    def test_a_name_bought_again_after_its_exit_is_not_an_exit(self):
        self.sent("2026-10-16", stock_buys=[], stock_sells=["S12"], entries_after={})
        self.sent("2026-10-20", stock_buys=["S12"], stock_sells=[],
                  entries_after={"S12": "2026-10-20"})  # fmt: skip
        (self.out / "entries.json").write_text(json.dumps({"S12": "2026-10-20"}))
        result = plan(self.out, Account(FakeSession(self.bars, positions={"S12": 5})))[1]
        self.assertEqual(result["carried_exits"], {})

    def test_plan_refuses_a_held_stock_with_no_entry(self):
        with self.assertRaises(ValueError):  # never counted as a new entry at age 0
            plan(self.out, Account(FakeSession(self.bars, positions={"S12": 5})))

    def test_plan_refuses_symbols_it_did_not_buy(self):
        with self.assertRaises(ValueError):
            plan(self.out, Account(FakeSession(self.bars, positions={"TSLA": 3})))


if __name__ == "__main__":
    unittest.main()
