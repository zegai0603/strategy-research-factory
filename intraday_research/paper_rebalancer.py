"""Monthly paper-account rebalancer for the registered fixed portfolio; never a live account.

`plan` downloads recent daily bars, takes the registered targets from the latest completed
month end, and writes the netted whole-share orders for the next open without sending
anything. `submit` sends exactly a reviewed plan's orders as day market orders to the Alpaca
paper host while the market is closed, so they execute from the next open, and refuses when
the account or the next open no longer match the plan. `status` reads the paper account. Every request goes to `PAPER`.

Payouts are gains only: each month, equity above the registered starting capital (after
earlier payouts) is set aside as cash and recorded in `payouts.json` beside the plan folders
once that month's orders are sent. The paper account cannot withdraw, so set-aside cash
stays in it uninvested.
"""

import argparse
import json
from dataclasses import replace
from pathlib import Path

import exchange_calendars as xc
import numpy as np
import pandas as pd
import requests

from intraday_research.factory_data import load_daily_panel
from intraday_research.fixed_portfolio import REGISTRATION, targets
from intraday_research.market_data import download, load_keys, write_json

PAPER = "https://paper-api.alpaca.markets"
TZ = "America/New_York"
LOOKBACK_DAYS = 550


class PaperAccount:
    """Alpaca trading API, paper host only."""

    def __init__(self, session=None):
        self.session = session or requests.Session()
        if session is None:
            self.session.headers.update(load_keys())

    def get(self, path, **params):
        response = self.session.get(PAPER + path, params=params, timeout=30)
        if not response.ok:
            raise ValueError(f"Alpaca paper HTTP {response.status_code} on {path}")
        return response.json()

    def post(self, path, body):
        response = self.session.post(PAPER + path, json=body, timeout=30)
        if not response.ok:
            raise ValueError(f"Alpaca paper HTTP {response.status_code}: {response.text[:300]}")
        return response.json()


def snapshot(account):
    acct = account.get("/v2/account")
    if acct["status"] != "ACTIVE" or acct["trading_blocked"] or acct["account_blocked"]:
        raise ValueError("Paper account is not active for trading")
    positions = {p["symbol"]: float(p["qty"]) for p in account.get("/v2/positions")}
    return {"equity": float(acct["equity"]), "positions": positions,
            "open_orders": len(account.get("/v2/orders", status="open"))}  # fmt: skip


def last_month_end(sessions, calendar):
    """Latest session that ends its month; the final session counts only if the next does not."""
    dates = pd.to_datetime(sessions)
    ends = np.r_[dates.month[1:] != dates.month[:-1], calendar.next_session(dates[-1]).month
                 != dates[-1].month]  # fmt: skip
    if not ends.any():
        raise ValueError("No completed month end in the downloaded bars")
    return sessions[np.flatnonzero(ends)[-1]]


def month_end_weights(panel, rules, calendar):
    """Registered overlay weights decided at the latest completed month end."""
    decided = last_month_end(list(panel.sessions.index), calendar)
    cut = {k: getattr(panel, k).loc[:decided] for k in ["open", "close", "high", "low", "price"]}
    weights = targets(replace(panel, sessions=panel.sessions.loc[:decided], **cut), rules).iloc[-1]
    if weights.sum() == 0:
        raise ValueError("Targets are still warming up; download more history")
    return decided, weights


def orders(weights, prices, equity, positions, min_notional):
    """Whole-share orders that move holdings to `weights` of equity; sells first."""
    extra = sorted(set(positions) - set(weights.index))
    if extra:
        raise ValueError(f"Paper account holds symbols outside the portfolio: {extra}")
    want = np.floor(weights * equity / prices)
    have = pd.Series(positions, dtype=float).reindex(weights.index).fillna(0.0)
    out = []
    for symbol, qty in (want - have).items():
        if qty != 0 and abs(qty) * prices[symbol] >= min_notional:
            out.append({"symbol": symbol, "side": "buy" if qty > 0 else "sell",
                        "qty": int(abs(qty)), "price": float(prices[symbol])})  # fmt: skip
    return sorted(out, key=lambda o: o["side"] == "buy")


def read_paid(ledger):
    ledger = Path(ledger)
    return json.loads(ledger.read_text())[-1]["paid_total"] if ledger.exists() else 0.0


def build_plan(panel, reg, clock, snap, calendar, paid_total=0.0):
    if clock["is_open"]:
        raise ValueError("Plan only while the market is closed")
    next_open = pd.Timestamp(clock["next_open"]).tz_convert(TZ)
    last = panel.sessions.index[-1]
    if str(calendar.previous_session(pd.Timestamp(next_open.date())).date()) != last:
        raise ValueError(f"Bars end {last}, not the session before the {next_open:%Y-%m-%d} open")
    if snap["open_orders"]:
        raise ValueError("Paper account has open orders; resolve them before planning")
    decided, weights = month_end_weights(panel, reg["rules"], calendar)
    prices = panel.price.loc[last]
    investable = snap["equity"] - paid_total
    payout = max(0.0, investable - reg["portfolio"]["initial_equity"])
    trades = orders(weights, prices, investable - payout, snap["positions"],
                    reg["portfolio"]["min_trade_notional"])  # fmt: skip
    return {"decided": decided, "last_session": last, "next_open": clock["next_open"],
            "equity": snap["equity"], "paid_total": paid_total, "payout": round(payout, 2),
            "invested_equity": investable - payout, "positions": snap["positions"],
            "weights": weights.round(6).to_dict(), "prices": prices.to_dict(),
            "orders": trades}  # fmt: skip


def plan(out, account=None, today=None):
    out = Path(out)
    if out.exists():
        raise ValueError(f"Output directory already exists: {out}")
    reg = json.loads(Path(REGISTRATION).read_text())
    account = account or PaperAccount()
    clock, snap = account.get("/v2/clock"), snapshot(account)
    today = pd.Timestamp(today or pd.Timestamp.now(tz=TZ).date())
    start = str((today - pd.Timedelta(days=LOOKBACK_DAYS)).date())
    end = str((today - pd.Timedelta(days=1)).date())
    data = {"total_return": out / "data-total", "price": out / "data-split"}
    download(data["total_return"], reg["symbols"], start, end, adjustment="all", timeframe="1Day")
    download(data["price"], reg["symbols"], start, end, adjustment="split", timeframe="1Day")
    panel = load_daily_panel({"symbols": reg["symbols"], "reserved_holdout": None,
                              "splits": {"paper": [start, end]},
                              "data": {k: str(v) for k, v in data.items()}})  # fmt: skip
    paid = read_paid(out.parent / "payouts.json")
    result = build_plan(panel, reg, clock, snap, xc.get_calendar("XNYS"), paid)
    write_json(out / "plan.json", result)
    return result


def submit(plan_path, account=None, now=None):
    plan_path = Path(plan_path)
    done = plan_path.with_name("submitted.json")
    if done.exists():
        raise ValueError(f"Plan already submitted: {done}")
    reviewed = json.loads(plan_path.read_text())
    ledger = plan_path.parent.parent / "payouts.json"
    if read_paid(ledger) != reviewed["paid_total"]:
        raise ValueError("Payout ledger changed since the plan; run plan again")
    account = account or PaperAccount()
    clock = account.get("/v2/clock")
    if clock["is_open"] or clock["next_open"] != reviewed["next_open"]:
        raise ValueError("Plan is not for the next open; run plan again")
    now = (now or pd.Timestamp.now(tz=TZ)).tz_convert(TZ)
    snap = snapshot(account)
    if snap["open_orders"] or snap["positions"] != reviewed["positions"]:
        raise ValueError("Paper positions or open orders changed since the plan; run plan again")
    sent = []
    try:
        for o in reviewed["orders"]:
            body = {"symbol": o["symbol"], "qty": str(o["qty"]), "side": o["side"],
                    "type": "market", "time_in_force": "day",
                    "client_order_id": f"fp-{reviewed['next_open'][:10]}-{o['symbol']}"}  # fmt: skip
            reply = account.post("/v2/orders", body)
            sent.append({k: reply.get(k) for k in ["id", "client_order_id", "symbol", "side",
                                                   "qty", "status"]})  # fmt: skip
    finally:
        write_json(done, {"submitted_at": now.isoformat(), "orders": sent,
                          "complete": len(sent) == len(reviewed["orders"])})  # fmt: skip
    rows = json.loads(ledger.read_text()) if ledger.exists() else []
    rows.append({"open": reviewed["next_open"][:10], "payout": reviewed["payout"],
                 "paid_total": round(reviewed["paid_total"] + reviewed["payout"], 2)})  # fmt: skip
    write_json(ledger, rows)
    return sent


def status(account=None, ledger="runs/paper/payouts.json"):
    account = account or PaperAccount()
    snap = snapshot(account)
    held = account.get("/v2/positions")
    rows = {p["symbol"]: {"qty": float(p["qty"]), "value": float(p["market_value"]),
                          "weight": round(float(p["market_value"]) / snap["equity"], 4)}
            for p in held}  # fmt: skip
    closed = account.get("/v2/orders", status="closed", limit=20)
    recent = [{k: o.get(k) for k in ["client_order_id", "symbol", "side", "filled_qty",
                                     "filled_avg_price", "status", "filled_at"]}
              for o in closed]  # fmt: skip
    return {"equity": snap["equity"], "paid_total": read_paid(ledger),
            "open_orders": snap["open_orders"], "positions": rows,
            "recent_orders": recent}  # fmt: skip


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    make = commands.add_parser("plan")
    make.add_argument("--out", default=f"runs/paper/{pd.Timestamp.now(tz=TZ):%Y-%m-%d}")
    send = commands.add_parser("submit")
    send.add_argument("--plan", required=True)
    commands.add_parser("status")
    args = parser.parse_args()
    if args.command == "plan":
        result = plan(args.out)
        keys = ["decided", "next_open", "equity", "payout", "invested_equity", "orders"]
        print(json.dumps({k: result[k] for k in keys}, indent=1))
    elif args.command == "submit":
        print(json.dumps(submit(args.plan), indent=1))
    else:
        print(json.dumps(status(), indent=1))


if __name__ == "__main__":
    main()
