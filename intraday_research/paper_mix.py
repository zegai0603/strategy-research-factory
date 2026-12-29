"""Daily paper-account runner for the stock dip rule at the close; never a live account.

The whole account runs `stock_rsi2` from the strategy catalogue: up to 10 S&P 500 members at
10% of equity each, bought when the close is above the 200-session average and the 2-day RSI
is below 10, sold above the 5-session average, after 10 sessions or when no longer eligible.
Until 20 October 2026 half the account ran the ETF system; the runner now only closes those
ETF positions.

`plan` runs shortly before the close: it takes each stock's latest IEX trade as the day's
close, appends it to the daily bars and writes the netted whole-share orders without sending
anything. `submit` sends exactly a plan's orders as market orders, which fill at once (Alpaca
paper left most market-on-close orders unfilled, 21–23 October 2026). If that window was
missed, `plan` and `submit` instead work from the finished close while the market is shut
and send day orders that fill at the next open, the backtest's next-open variant. `run` does
both, once per session's close, for the scheduled job, and does nothing when there is nothing
to trade. `status` reads the account.

This is a separate paper account with its own keys in `.env.paper-mix`; the runner refuses
the keys in `.env`, which belong to the fixed-portfolio paper account. Every trading request
goes to `PAPER`. Stock bars from 2026 are read only to set paper targets.
"""

import argparse
import json
from pathlib import Path

import exchange_calendars as xc
import numpy as np
import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from intraday_research.market_data import get_pages, write_json
from intraday_research.stock_universe import MEMBERSHIP_URL, read_membership

PAPER = "https://paper-api.alpaca.markets"
DATA = "https://data.alpaca.markets"
TZ = "America/New_York"
KEYS = Path(".env.paper-mix")
OTHER_KEYS = Path(".env")
OUT = Path("runs/paper-mix")
# ETFs the 50/50 mix held until 20 October 2026; any still held are sold at the next trade.
# The stock rule's backtest worst drawdown at the close (2017-2025) and the review line,
# as in docs/paper-mix.md's Review; the dashboard reads them from here.
BACKTEST_WORST_DRAWDOWN = -0.22
REVIEW_DRAWDOWN = -0.30
ETFS = {"SPY": "Equity", "QQQ": "Equity", "IWM": "Equity", "DIA": "Equity", "EFA": "Equity",
        "EEM": "Equity", "XLE": "Equity", "TLT": "Bond", "IEF": "Bond", "LQD": "Bond",
        "HYG": "Bond", "GLD": "Metals", "SLV": "Metals", "USO": "Energy", "UNG": "Energy",
        "UUP": "FX"}  # fmt: skip
SLOTS = 10
STOCK_DAYS = 450
MEMBERSHIP_MAX_AGE = 7
# Plan from 15:30 and send by 15:49, about 10–30 minutes before the close.
WINDOW = ("15:30", "15:49")
# A missed close is traded at the next open, once the day's bars are final.
FALLBACK_DELAY = pd.Timedelta(minutes=30)
SIP_DELAY = pd.Timedelta(minutes=16)


def read_env(path):
    values = {}
    if Path(path).exists():
        for line in Path(path).read_text().splitlines():
            if line.strip() and not line.lstrip().startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip().strip("\"'")
    return values


def load_keys(path=KEYS, other=OTHER_KEYS):
    """Keys from `.env.paper-mix` only; never the environment or the other account's file."""
    values = read_env(path)
    key, secret = values.get("APCA_API_KEY_ID"), values.get("APCA_API_SECRET_KEY")
    if not (key and secret):
        raise ValueError(f"Set APCA_API_KEY_ID and APCA_API_SECRET_KEY in {path}")
    if key == read_env(other).get("APCA_API_KEY_ID"):
        raise ValueError(f"{path} holds the fixed-portfolio account's keys; use the new account's")
    return {"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": secret}


def resilient(session):
    """Retry a GET whose connection failed, such as a DNS lookup while the Mac's network
    wakes, for about two minutes; nothing is resent once a request has reached Alpaca, and
    order POSTs are never retried."""
    retry = Retry(total=None, connect=5, read=0, status=0, other=0, backoff_factor=4,
                  allowed_methods=["GET"])  # fmt: skip
    session.mount("https://", HTTPAdapter(max_retries=retry))
    return session


class Account:
    """Alpaca trading API on the paper host, plus daily bars and snapshots from the data host."""

    def __init__(self, session=None):
        self.session = session or resilient(requests.Session())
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

    def bars(self, symbols, start, end, batch=100):
        """Dividend- and split-adjusted daily OHLC, one frame per field, New York dates."""
        # Alpaca's free data plan refuses SIP bars from the last 15 minutes
        stop = min(pd.Timestamp(end + "T23:59:59Z"), pd.Timestamp.now(tz="UTC") - SIP_DELAY)
        params = {"start": start + "T00:00:00Z", "end": f"{stop:%Y-%m-%dT%H:%M:%SZ}", "feed": "sip",
                  "adjustment": "all", "timeframe": "1Day", "limit": 10000, "sort": "asc"}  # fmt: skip
        rows = []
        for i in range(0, len(symbols), batch):
            chunk = {**params, "symbols": ",".join(symbols[i : i + batch])}
            for page in get_pages(self.session, "/v2/stocks/bars", chunk, "bars"):
                rows.extend({**bar, "symbol": sym} for sym, bars in page.items() for bar in bars)
        frame = pd.DataFrame(rows)
        frame["date"] = (pd.to_datetime(frame.t, utc=True).dt.tz_convert(TZ)
                         .dt.tz_localize(None).dt.normalize())  # fmt: skip
        return {k: frame.pivot(index="date", columns="symbol", values=c)
                for k, c in [("open", "o"), ("high", "h"), ("low", "l"), ("close", "c")]}  # fmt: skip

    def last_trades(self, symbols, batch=100):
        """Latest IEX trade per symbol as {symbol: (price, New York time)}; real time on any plan."""
        out = {}
        for i in range(0, len(symbols), batch):
            params = {"symbols": ",".join(symbols[i : i + batch]), "feed": "iex"}
            response = self.session.get(DATA + "/v2/stocks/snapshots", params=params, timeout=30)
            if not response.ok:
                raise ValueError(f"Alpaca data HTTP {response.status_code} on snapshots")
            for sym, snap in response.json().items():
                trade = (snap or {}).get("latestTrade")
                if trade:
                    out[sym] = (float(trade["p"]), pd.Timestamp(trade["t"]).tz_convert(TZ))
        return out


# Stock dip rule, as in strategy-catalogue/code/stock_dip.py.


def stock_signals(px, members):
    """Latest-session close, eligibility, uptrend, RSI(2) and 5-day average per stock."""
    C = px["close"]
    has = C.notna()
    hist = has.rolling(252, min_periods=1).sum()
    Cf = C.ffill()
    ma200, ma5 = Cf.rolling(200, min_periods=190).mean(), Cf.rolling(5).mean()
    d = Cf.diff()
    up = d.clip(lower=0).ewm(alpha=0.5, min_periods=2).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=0.5, min_periods=2).mean()
    rsi = 100 - 100 / (1 + up / dn.replace(0, np.nan))
    rsi[dn == 0] = 100
    t = C.index[-1]
    eligible = (C.columns.isin(sorted(members)) & has.loc[t].to_numpy()
                & (C.loc[t] > 5).to_numpy() & (hist.loc[t] >= 240).to_numpy())  # fmt: skip
    return pd.DataFrame({"close": Cf.loc[t], "has": has.loc[t], "eligible": eligible,
                         "trend": Cf.loc[t] > ma200.loc[t], "rsi": rsi.loc[t],
                         "ma5": ma5.loc[t]})  # fmt: skip


def stock_targets(sig, held, age, budget):
    """Share targets: exits, then the lowest-RSI entries into free slots of budget / SLOTS.

    held: {symbol: shares}; age: {symbol: sessions since the entry close};
    budget: account equity."""
    sells = []
    for s in sorted(held):
        row = sig.loc[s] if s in sig.index else None
        if row is None or not row.has:
            if age[s] >= 15:
                sells.append(s)
        elif row.close > row.ma5 or age[s] >= 10 or not row.eligible:
            sells.append(s)
    keep = {s: q for s, q in held.items() if s not in sells}
    cash = budget - sum(q * np.nan_to_num(sig.close.get(s, 0.0)) for s, q in keep.items())
    ok = sig[sig.eligible & sig.trend & (sig.rsi < 10) & ~sig.index.isin(list(keep))]
    picks = ok.sort_values("rsi", kind="stable").index[: max(SLOTS - len(keep), 0)]
    target, new = dict(keep), []
    for s in picks:
        amount = min(budget / SLOTS, cash)
        if amount <= 0:
            break
        qty = int(amount // sig.close[s])
        if qty:
            target[s], cash = qty, cash - qty * sig.close[s]
            new.append(s)
    return target, sells, new


def net_orders(target, held, prices, min_notional=0.0):
    """Whole-share orders from holdings to targets; a long/short flip only closes this time."""
    out = []
    for s in sorted(set(target) | set(held)):
        want, have = target.get(s, 0), held.get(s, 0)
        if want * have < 0:
            want = 0
        qty = want - have
        if qty == 0 or (want != 0 and abs(qty) * prices[s] < min_notional):
            continue
        out.append({"symbol": s, "side": "buy" if qty > 0 else "sell", "qty": int(abs(qty)),
                    "price": round(float(prices[s]), 4)})  # fmt: skip
    return sorted(out, key=lambda o: o["side"] == "buy")


def sessions_between(calendar, first, last):
    return len(calendar.sessions_in_range(first, last)) - 1


def current_members(folder, today):
    """Latest S&P 500 list from the membership history, refreshed when over a week old."""
    folder.mkdir(parents=True, exist_ok=True)
    cached = sorted(folder.glob("membership-*.csv"))
    if not cached or (today - pd.Timestamp(cached[-1].stem[-8:])).days > MEMBERSHIP_MAX_AGE:
        response = requests.get(MEMBERSHIP_URL, timeout=60)
        response.raise_for_status()
        cached.append(folder / f"membership-{today:%Y%m%d}.csv")
        cached[-1].write_text(response.text)
    changes = read_membership(cached[-1])
    return changes[max(changes)], cached[-1].name


def snapshot(account):
    acct = account.get("/v2/account")
    if acct["status"] != "ACTIVE" or acct["trading_blocked"] or acct["account_blocked"]:
        raise ValueError("Paper account is not active for trading")
    positions = {p["symbol"]: int(float(p["qty"])) for p in account.get("/v2/positions")}
    return {"equity": float(acct["equity"]), "positions": positions,
            "open_orders": len(account.get("/v2/orders", status="open"))}  # fmt: skip


def read_entries(out):
    path = Path(out) / "entries.json"
    return json.loads(path.read_text()) if path.exists() else {}


def exit_history(out):
    """From the sent plans, oldest first: each name's latest exit since it was last bought,
    with the entry session the runner held for it then, and the last entry known per name."""
    exited, known = {}, {}
    for path in sorted(Path(out).glob("20*-*-*/plan*.json")):
        if not path.with_name(path.name.replace("plan", "submitted")).exists():
            continue
        p = json.loads(path.read_text())
        session = p.get("session", p.get("last_session"))
        for s in p.get("stock_sells", []):
            exited[s] = {"exit_session": session, "entry": known.get(s)}
        for s in p.get("stock_buys", []):
            exited.pop(s, None)
        known.update(p.get("entries_after", {}))
    return exited, known


def reconcile(out, positions):
    """Entries and unfinished exits for the stocks actually held. A held name whose latest
    planned exit came after its last buy was not fully sold: it stays an exit, with its
    original entry. Others keep entries.json's session, else the last one the plans knew."""
    exited, known = exit_history(out)
    saved = read_entries(out)
    held = [s for s in positions if s not in ETFS]
    pending = {s: exited[s] for s in held if s in exited}
    entries = {s: (pending[s]["entry"] if s in pending and pending[s]["entry"]
                   else saved.get(s, known.get(s))) for s in held}  # fmt: skip
    return {s: e for s, e in entries.items() if e}, pending


def which_close(clock, calendar):
    """(mode, session, now): which session's close to trade and how.

    'close' while the market is open between 15:30 and 15:49 on a session: today's close,
    with market orders that fill at once. 'open' while the market is shut and at least
    FALLBACK_DELAY after the last session's close: that close, with day orders that fill at the
    next open.
    None otherwise (the market is open outside the window, or the day's bars are not final)."""
    now = pd.Timestamp(clock["timestamp"]).tz_convert(TZ)
    today = pd.Timestamp(now.date())
    if clock["is_open"]:
        start, end = (pd.Timestamp(f"{now:%Y-%m-%d} {t}").tz_localize(TZ) for t in WINDOW)
        ok = calendar.is_session(today) and start <= now < end
        return ("close" if ok else None), today, now
    next_open = pd.Timestamp(clock["next_open"]).tz_convert(TZ)
    last = calendar.previous_session(pd.Timestamp(next_open.date()))
    ready = now >= calendar.session_close(last).tz_convert(TZ) + FALLBACK_DELAY
    return ("open" if ready else None), last, now


def traded(folder):
    """True once any plan for this session's close has been sent."""
    return any(Path(folder).glob("submitted*.json"))


def build_plan(stock_px, trades, members, snap, entries, mode, session, calendar, pending=None):
    """Orders for `session`'s close. mode 'close': `trades` (latest IEX trades) stand in for
    today's close on bars up to the previous session. mode 'open': the bars end on `session`.
    `pending`: held names the rule already exited whose sell did not fill; sold now."""
    if snap["open_orders"]:
        raise ValueError("Paper account has open orders; resolve them before planning")
    end = stock_px["close"].index[-1]
    want = calendar.previous_session(session) if mode == "close" else session
    if end != want:
        raise ValueError(f"Stock bars end {end:%Y-%m-%d}, not {want:%Y-%m-%d}")
    px = {"close": stock_px["close"].copy()}
    if mode == "close":
        fresh = {s: p for s, (p, t) in trades.items() if t.normalize().tz_localize(None) == session}
        px["close"].loc[session] = pd.Series(fresh).reindex(px["close"].columns)
    listed = sorted(set(members) & set(px["close"].columns))
    if px["close"].loc[session, listed].notna().sum() < 0.95 * len(members):
        raise ValueError(f"Fewer than 95% of S&P 500 members have a {session:%Y-%m-%d} price")
    equity = snap["equity"]
    etf_held = {s: q for s, q in snap["positions"].items() if s in ETFS}
    stock_held = {s: q for s, q in snap["positions"].items() if s not in ETFS}
    unknown = sorted(set(stock_held) - set(entries) - set(members))
    if unknown:
        raise ValueError(f"Account holds symbols this runner did not buy: {unknown}")
    lost = sorted(set(stock_held) - set(entries))
    if lost:  # never restart a holding's clock at age 0
        raise ValueError(f"No entry session for held stocks: {lost}")
    pending = {t: v for t, v in (pending or {}).items() if t in stock_held}
    sig = stock_signals(px, members)
    missing = sorted(s for s in etf_held if s not in sig.index or not sig.has[s])
    if missing:
        raise ValueError(f"No {session:%Y-%m-%d} price for held ETFs: {missing}")
    age = {s: sessions_between(calendar, entries[s], session) for s in stock_held}
    rule_held = {s: q for s, q in stock_held.items() if s not in pending}
    target, sells, new = stock_targets(sig, rule_held, age, equity)
    orders = net_orders(target, stock_held, sig.close) + net_orders({}, etf_held, sig.close)
    orders = sorted(orders, key=lambda o: o["side"] == "buy")
    sells = sells + sorted(pending)
    # sold names keep their entry until a later plan finds them gone
    kept = {s: entries[s] for s in list(target) + sells if s not in new}
    after = {**kept, **{s: f"{session:%Y-%m-%d}" for s in new}}
    watch = sig[sig.eligible & sig.trend].sort_values("rsi").head(15)
    return {"mode": mode, "session": f"{session:%Y-%m-%d}", "equity": equity,
            "positions": snap["positions"], "stock_age": age, "stock_sells": sells,
            "stock_buys": new, "carried_exits": pending, "stock_targets": target,
            "etf_sells": sorted(etf_held),
            "lowest_rsi": watch[["close", "rsi", "ma5"]].round(3).to_dict("index"),
            "orders": orders, "entries_after": after}  # fmt: skip


def plan(out=OUT, account=None):
    out = Path(out)
    account = account or Account()
    calendar = xc.get_calendar("XNYS")
    clock, snap = account.get("/v2/clock"), snapshot(account)
    mode, session, now = which_close(clock, calendar)
    if mode is None:
        raise ValueError(f"Plan in the {WINDOW[0]}–{WINDOW[1]} New York window, or while the "
                         "market is shut after a close; not now")  # fmt: skip
    folder = out / f"{session:%Y-%m-%d}"
    path = folder / ("plan.json" if mode == "close" else "plan-open.json")
    if traded(folder) or path.exists():
        raise ValueError(f"The {session:%Y-%m-%d} close is already planned or traded: {folder}")
    members, source = current_members(out, pd.Timestamp(now.date()))
    end = calendar.previous_session(session) if mode == "close" else session
    symbols = sorted(set(members) | {s for s in snap["positions"] if s in ETFS})
    stock_px = account.bars(symbols, str((session - pd.Timedelta(days=STOCK_DAYS)).date()),
                            f"{end:%Y-%m-%d}")  # fmt: skip
    trades = account.last_trades(symbols) if mode == "close" else None
    entries, pending = reconcile(out, snap["positions"])
    result = build_plan(stock_px, trades, members, snap, entries, mode, session, calendar, pending)
    result.update(planned_at=clock["timestamp"], next_open=clock.get("next_open"),
                  membership=source)  # fmt: skip
    folder.mkdir(parents=True, exist_ok=True)
    write_json(path, result)
    return path, result


def submit(plan_path, account=None):
    plan_path = Path(plan_path)
    done = plan_path.with_name(plan_path.name.replace("plan", "submitted"))
    if traded(plan_path.parent):
        raise ValueError(f"This session's close was already sent: {plan_path.parent}")
    reviewed = json.loads(plan_path.read_text())
    account = account or Account()
    clock = account.get("/v2/clock")
    mode, session, now = which_close(clock, xc.get_calendar("XNYS"))
    if (
        mode != reviewed["mode"]
        or f"{session:%Y-%m-%d}" != reviewed["session"]
        or (mode == "open" and clock["next_open"] != reviewed["next_open"])
    ):
        raise ValueError("Plan is no longer for the coming close or open; plan again")
    snap = snapshot(account)
    if snap["open_orders"] or snap["positions"] != reviewed["positions"]:
        raise ValueError("Paper positions or open orders changed since the plan; run plan again")
    sent = []
    try:
        for o in reviewed["orders"]:
            body = {"symbol": o["symbol"], "qty": str(o["qty"]), "side": o["side"],
                    "type": "market", "time_in_force": "day",
                    "client_order_id": f"mix-{reviewed['session']}-{o['symbol']}"}  # fmt: skip
            reply = account.post("/v2/orders", body)
            sent.append({k: reply.get(k) for k in ["id", "client_order_id", "symbol", "side",
                                                   "qty", "status"]})  # fmt: skip
    finally:
        write_json(done, {"submitted_at": now.isoformat(), "orders": sent,
                          "complete": len(sent) == len(reviewed["orders"])})  # fmt: skip
        # also after a partial send, so the buys that did go out keep their entry session
        write_json(plan_path.parent.parent / "entries.json", reviewed["entries_after"])
    return sent


DONE = {"filled", "expired", "canceled", "rejected", "done_for_day"}


def record_fills(out, account):
    """Write fills.json for each recent session whose sent orders have all finished.

    Returns {session: counts} for the sessions it wrote, so the log shows any order that
    expired or was rejected instead of stopping at the status Alpaca gave when it was sent."""
    found = {}
    for folder in sorted(Path(out).glob("20*-*-*"))[-5:]:
        if (folder / "fills.json").exists() or not traded(folder):
            continue
        ids = [o["id"] for f in sorted(folder.glob("submitted*.json"))
               for o in json.loads(f.read_text()).get("orders", []) if o.get("id")]  # fmt: skip
        final = [account.get(f"/v2/orders/{i}") for i in ids]
        if any(o["status"] not in DONE for o in final):
            continue
        rows = [{k: o.get(k) for k in ["client_order_id", "symbol", "side", "qty", "filled_qty",
                                       "filled_avg_price", "status"]} for o in final]  # fmt: skip
        write_json(folder / "fills.json", rows)
        full = sum(float(r["filled_qty"]) == float(r["qty"]) for r in rows)
        part = sum(0 < float(r["filled_qty"]) < float(r["qty"]) for r in rows)
        found[folder.name] = {"filled": full, "partial": part, "unfilled": len(rows) - full - part}
    return found


def run(out=OUT, account=None):
    """Trade the coming close once: at the close in the window, else at the next open.

    Quiet while the market is open outside the window, before a day's bars are final, and when
    that close was already traded. Each run first records how earlier sessions' orders ended."""
    account = account or Account()
    try:
        fills = record_fills(out, account)
    except (requests.RequestException, KeyError, ValueError, OSError) as e:  # never block a trade
        fills = {"error": repr(e)}
    note = {"fills": fills} if fills else {}
    clock = account.get("/v2/clock")
    mode, session, now = which_close(clock, xc.get_calendar("XNYS"))
    if mode is None:
        return {**note, "skipped": f"nothing to trade at {now:%Y-%m-%d %H:%M} New York"}
    if traded(Path(out) / f"{session:%Y-%m-%d}"):
        return {**note, "skipped": f"the {session:%Y-%m-%d} close was already traded"}
    path, result = plan(out, account)
    return {**note, "mode": mode, "plan": str(path), "orders": len(result["orders"]),
            "sent": submit(path, account)}  # fmt: skip


def status(account=None):
    account = account or Account()
    snap = snapshot(account)
    rows = {p["symbol"]: {"qty": float(p["qty"]), "value": float(p["market_value"]),
                          "kind": "etf" if p["symbol"] in ETFS else "stock",
                          "weight": round(float(p["market_value"]) / snap["equity"], 4)}
            for p in account.get("/v2/positions")}  # fmt: skip
    closed = account.get("/v2/orders", status="closed", limit=20)
    recent = [{k: o.get(k) for k in ["client_order_id", "symbol", "side", "filled_qty",
                                     "filled_avg_price", "status", "filled_at"]}
              for o in closed]  # fmt: skip
    return {"equity": snap["equity"], "open_orders": snap["open_orders"], "positions": rows,
            "recent_orders": recent}  # fmt: skip


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("plan")
    send = commands.add_parser("submit")
    send.add_argument("--plan", required=True)
    commands.add_parser("run")
    commands.add_parser("status")
    args = parser.parse_args()
    if args.command == "plan":
        path, result = plan()
        keys = ["mode", "session", "equity", "stock_sells", "stock_buys", "etf_sells", "orders"]
        print(path)
        print(json.dumps({k: result[k] for k in keys}, indent=1))
    elif args.command == "submit":
        print(json.dumps(submit(args.plan), indent=1))
    elif args.command == "run":
        print(pd.Timestamp.now(tz=TZ).isoformat(), json.dumps(run(), indent=1), flush=True)
    else:
        print(json.dumps(status(), indent=1))


if __name__ == "__main__":
    main()
