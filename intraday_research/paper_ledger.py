"""Self-run paper ledger: many registered strategies forward-tested side by side; no orders.

Alpaca allows three paper accounts per login and two are in use, so candidates are tested
here instead. Each book in `ledger_books.BOOKS` is a virtual account with its own cash,
positions and daily equity. Nothing is sent to any broker: the ledger only reads Alpaca's
data host.

Two steps, both run by `run` from a scheduled job:

- **plan**, in the 15:30–15:49 New York window: every book decides from daily bars up to the
  previous session plus each stock's latest IEX trade as the day's close, the same inputs
  `paper_mix` uses. Its whole-share orders are written to `<book>/<session>/plan.json` with
  the time and a hash of the book's code. A plan is never rewritten.
- **advance**, once a session's bars are final: books are marked to the official daily bars
  and planned orders are filled at the session's official close (or, for a close that was
  missed, at the next session's official open, as in `paper_mix`), plus the book's slippage.
  Each session appends one row to `<book>/equity.csv`.

Positions are carried as split-adjusted value, so splits need no handling; dividends are paid
to cash for holders at the previous close (charged for shorts), and short positions pay
borrow by calendar day. A second equity line charges the book's stress slippage on all traded
notional. Records live in `runs/ledger/` (git ignored).
"""

import argparse
import csv
import hashlib
import inspect
import json
from pathlib import Path

import exchange_calendars as xc
import numpy as np
import pandas as pd
import requests

from intraday_research import job_lock, ledger_books, paper_mix
from intraday_research.market_data import get_pages, load_keys, write_json

DATA = "https://data.alpaca.markets"
TZ = paper_mix.TZ
OUT = Path("runs/ledger")
HISTORY_DAYS = 450
EQUITY_FIELDS = ["session", "cash", "long", "short", "equity", "stress_equity", "dividends",
                 "borrow", "traded", "positions"]  # fmt: skip


class Data:
    """Read-only Alpaca data host: daily bars and IEX snapshots. It has no way to trade."""

    def __init__(self, session=None):
        self.session = session or requests.Session()
        if session is None:
            self.session.headers.update(load_keys())

    def bars(self, symbols, start, end, adjustment):
        """Daily OHLCV frames by field, New York session dates, up to SIP's 16-minute delay."""
        stop = min(pd.Timestamp(end + "T23:59:59Z"),
                   pd.Timestamp.now(tz="UTC") - paper_mix.SIP_DELAY)  # fmt: skip
        params = {"start": start + "T00:00:00Z", "end": f"{stop:%Y-%m-%dT%H:%M:%SZ}",
                  "feed": "sip", "adjustment": adjustment, "timeframe": "1Day",
                  "limit": 10000, "sort": "asc"}  # fmt: skip
        rows = []
        for i in range(0, len(symbols), 100):
            chunk = {**params, "symbols": ",".join(symbols[i : i + 100])}
            for page in get_pages(self.session, "/v2/stocks/bars", chunk, "bars"):
                rows.extend({**b, "symbol": s} for s, bars in page.items() for b in bars)
        if not rows:
            raise ValueError(f"No {adjustment} bars for {start} to {end}")
        frame = pd.DataFrame(rows)
        frame["date"] = (pd.to_datetime(frame.t, utc=True).dt.tz_convert(TZ)
                         .dt.tz_localize(None).dt.normalize())  # fmt: skip
        fields = [("open", "o"), ("high", "h"), ("low", "l"), ("close", "c"), ("volume", "v")]
        return {k: frame.pivot(index="date", columns="symbol", values=c).reindex(columns=symbols)
                for k, c in fields}  # fmt: skip

    def snapshots(self, symbols):
        """{symbol: {'price', 'time', 'open', 'high', 'low', 'volume'}} from IEX; the day's
        open, high, low and volume are IEX-only, not the consolidated tape."""
        out = {}
        for i in range(0, len(symbols), 100):
            params = {"symbols": ",".join(symbols[i : i + 100]), "feed": "iex"}
            response = self.session.get(DATA + "/v2/stocks/snapshots", params=params, timeout=30)
            if not response.ok:
                raise ValueError(f"Alpaca data HTTP {response.status_code} on snapshots")
            for sym, snap in response.json().items():
                trade, day = (snap or {}).get("latestTrade"), (snap or {}).get("dailyBar") or {}
                if trade:
                    out[sym] = {"price": float(trade["p"]),
                                "time": pd.Timestamp(trade["t"]).tz_convert(TZ),
                                **{k: float(day[c]) for k, c in [("open", "o"), ("high", "h"),
                                   ("low", "l"), ("volume", "v")] if c in day}}  # fmt: skip
        return out


class Reader:
    """GET-only access to a paper account, for copying and checking it; it cannot send."""

    def __init__(self, headers=None, session=None):
        self.session = session or requests.Session()
        if headers:
            self.session.headers.update(headers)

    def get(self, url, **params):
        response = self.session.get(url, params=params, timeout=30)
        if not response.ok:
            raise ValueError(f"Alpaca HTTP {response.status_code} on {url.split('.markets')[-1]}")
        return response.json()


# Book records


def book_dir(out, book_id):
    return Path(out) / book_id


def code_hash(book):
    """Hash of the book's decision function and its registration, written into every plan."""
    rest = {k: v for k, v in book.items() if k != "decide"}
    text = inspect.getsource(book["decide"]) + json.dumps(rest, sort_keys=True, default=str)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def new_state(book, session):
    return {"cash": float(book["capital"]), "positions": {}, "entries": {},
            "last_session": f"{session:%Y-%m-%d}", "dividends": 0.0, "borrow": 0.0,
            "traded": 0.0}  # fmt: skip


def read_state(out, book_id):
    path = book_dir(out, book_id) / "state.json"
    return json.loads(path.read_text()) if path.exists() else None


def write_state(out, book_id, state):
    folder = book_dir(out, book_id)
    folder.mkdir(parents=True, exist_ok=True)
    tmp = folder / "state.json.tmp"
    write_json(tmp, state)
    tmp.replace(folder / "state.json")


def append_equity(out, book_id, row):
    path = book_dir(out, book_id) / "equity.csv"
    fresh = not path.exists()
    with open(path, "a", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=EQUITY_FIELDS)
        if fresh:
            writer.writeheader()
        writer.writerow({k: row[k] for k in EQUITY_FIELDS})


def pending_plans(out, book_id, after):
    """Unfilled plans for sessions on or after `after`, oldest first."""
    folder, found = book_dir(out, book_id), []
    for path in sorted(folder.glob("*/plan*.json")):
        if path.parent.name >= after and not (path.parent / "fill.json").exists():
            found.append(json.loads(path.read_text()))
    return found


# Advance: marks, dividends, fills, borrow


def fill_price(raw, side, slippage):
    return raw * (1 + slippage) if side == "buy" else raw * (1 - slippage)


def execute(state, orders, prices, value, slippage, signal_session):
    """Fill `orders` at raw `prices`; `value` holds split-adjusted position values at the
    same moment and is updated in place. Returns the fills."""
    fills = []
    for o in orders:
        s, qty = o["symbol"], o["qty"] if o["side"] == "buy" else -o["qty"]
        px = prices.get(s, np.nan)
        if not np.isfinite(px):
            fills.append({**o, "status": "no price"})
            continue
        paid = fill_price(px, o["side"], slippage)
        before = value.get(s, 0.0) / px
        shares = round(before + qty, 6)
        state["cash"] -= qty * paid
        state["traded"] += abs(qty) * px
        if abs(shares) < 1e-6:
            value.pop(s, None)
            state["entries"].pop(s, None)
        else:
            value[s] = shares * px
            if abs(before) < 1e-6 or before * shares < 0:
                state["entries"][s] = signal_session
        fills.append({**o, "status": "filled", "raw": round(px, 4), "price": round(paid, 4)})
    return fills


def advance_session(state, book, session, prev, bars, plans, calendar):
    """Move a book from the close of `prev` to the close of `session`."""
    split, total, raw = bars["split"], bars["all"], bars["raw"]
    s, p = pd.Timestamp(session), pd.Timestamp(prev)
    value = {k: v["value"] for k, v in state["positions"].items()}
    # dividends go to holders at the previous close; the total-return ratio less the price one
    for sym in list(value):
        r_split = split["close"].at[s, sym] / split["close"].at[p, sym]
        r_total = total["close"].at[s, sym] / total["close"].at[p, sym]
        if not (np.isfinite(r_split) and np.isfinite(r_total)):
            continue  # no bar today: carried at the last value
        state["cash"] += value[sym] * (r_total - r_split)
        state["dividends"] += value[sym] * (r_total - r_split)
    fills = {}
    # orders planned on a missed close fill at this session's open
    opens = [x for x in plans if x["mode"] == "open" and x["fill_session"] == session]
    if opens:
        for sym in value:
            o, c = split["open"].at[s, sym], split["close"].at[p, sym]
            value[sym] *= o / c if np.isfinite(o) and np.isfinite(c) else 1.0
        for plan in opens:
            fills[plan["session"]] = execute(state, plan["orders"], raw["open"].loc[s].to_dict(),
                                             value, book["slippage"], plan["session"])  # fmt: skip
        for sym in value:  # from the open to the close
            o, c = split["open"].at[s, sym], split["close"].at[s, sym]
            value[sym] *= c / o if np.isfinite(o) and np.isfinite(c) else 1.0
    else:
        for sym in value:
            c0, c1 = split["close"].at[p, sym], split["close"].at[s, sym]
            value[sym] *= c1 / c0 if np.isfinite(c0) and np.isfinite(c1) else 1.0
    for plan in [x for x in plans if x["mode"] == "close" and x["session"] == session]:
        cutoff = calendar.session_close(s) - pd.Timedelta(minutes=10)
        if pd.Timestamp(plan["planned_at"]) >= cutoff:
            raise ValueError(f"{book['id']}'s {session} plan was made after the close cutoff")
        closes = raw["close"].loc[s].to_dict()
        fills[plan["session"]] = execute(state, plan["orders"], closes, value,
                                         book["slippage"], plan["session"])  # fmt: skip
    days = (s - p).days
    shorts = sum(-v for v in value.values() if v < 0)
    cost = shorts * book["borrow"] * days / 360
    state["cash"] -= cost
    state["borrow"] += cost
    last_raw = raw["close"].loc[:s].ffill().loc[s]
    state["positions"] = {k: {"value": v, "shares": round(v / last_raw[k], 6)
                              if np.isfinite(last_raw[k]) else None}
                          for k, v in value.items()}  # fmt: skip
    state["last_session"] = session
    long = sum(v for v in value.values() if v > 0)
    equity = state["cash"] + long - shorts
    row = {"session": session, "cash": round(state["cash"], 2), "long": round(long, 2),
           "short": round(shorts, 2), "equity": round(equity, 2),
           "stress_equity": round(equity - (book["stress_slippage"] - book["slippage"])
                                  * state["traded"], 2),
           "dividends": round(state["dividends"], 2), "borrow": round(state["borrow"], 2),
           "traded": round(state["traded"], 2), "positions": len(value)}  # fmt: skip
    return row, fills


def final_session(now, calendar):
    """The latest session whose daily bars are final: its close at least 30 minutes ago."""
    minute = now.tz_convert("UTC").floor("min")
    last = calendar.previous_close(minute)
    session = pd.Timestamp(last.tz_convert(TZ).date())
    if now < last.tz_convert(TZ) + paper_mix.FALLBACK_DELAY:
        session = calendar.previous_session(session)
    return session


def advance(out, data, calendar, now, books=None):
    """Advance every started book to the latest final session; returns {book: rows}."""
    books = books or ledger_books.BOOKS
    last = final_session(now, calendar)
    states = {b["id"]: read_state(out, b["id"]) for b in books}
    started = [b for b in books if states[b["id"]] is not None]
    todo = {b["id"]: [d for d in calendar.sessions_in_range(states[b["id"]]["last_session"], last)
                      if f"{d:%Y-%m-%d}" > states[b["id"]]["last_session"]]
            for b in started}  # fmt: skip
    if not any(todo.values()):
        return {}
    first = min(states[b]["last_session"] for b, d in todo.items() if d)
    symbols = sorted({s for b in started for s in states[b["id"]]["positions"]}
                     | {o["symbol"] for b in started
                        for p in pending_plans(out, b["id"], first) for o in p["orders"]})  # fmt: skip
    bars = {} if not symbols else {a: data.bars(symbols, first, f"{last:%Y-%m-%d}", a)
                                   for a in ("raw", "split", "all")}  # fmt: skip
    for a in ("split", "all") if symbols else ():
        # a stock without a bar keeps its last close, so its marks resume when trading does
        bars[a]["close"] = bars[a]["close"].ffill()
    done = {}
    for book in started:
        state, rows = states[book["id"]], []
        plans = pending_plans(out, book["id"], first)
        for d in todo[book["id"]]:
            session, prev = f"{d:%Y-%m-%d}", state["last_session"]
            if symbols and pd.Timestamp(session) not in bars["raw"]["close"].index:
                raise ValueError(f"No bars for the {session} session yet")
            row, fills = (advance_session(state, book, session, prev, bars, plans, calendar)
                          if symbols else idle_row(state, session))  # fmt: skip
            for planned, f in fills.items():
                write_json(book_dir(out, book["id"]) / planned / "fill.json",
                           {"filled_session": session, "fills": f})  # fmt: skip
            append_equity(out, book["id"], row)
            rows.append(row)
        write_state(out, book["id"], state)
        done[book["id"]] = rows
    return done


def idle_row(state, session):
    state["last_session"] = session
    row = {"session": session, "cash": round(state["cash"], 2), "long": 0.0, "short": 0.0,
           "equity": round(state["cash"], 2), "stress_equity": round(state["cash"], 2),
           "dividends": round(state["dividends"], 2), "borrow": round(state["borrow"], 2),
           "traded": round(state["traded"], 2), "positions": 0}  # fmt: skip
    return row, {}


# Plan


def market_frame(history, snaps, session, mode):
    """Adjusted daily frames for the book's decision. In 'close' mode the session's row is
    today's latest IEX trade (close) and IEX day bar (open, high, low, volume)."""
    px = {k: v.copy() for k, v in history.items()}
    if mode == "close":
        day = {s: x["time"].normalize().tz_localize(None) for s, x in snaps.items()}
        fresh = {s: x for s, x in snaps.items() if day[s] == session}
        for field, key in [("close", "price"), ("open", "open"), ("high", "high"),
                           ("low", "low"), ("volume", "volume")]:  # fmt: skip
            px[field].loc[session] = pd.Series({s: x.get(key, np.nan) for s, x in fresh.items()},
                                               dtype=float).reindex(px[field].columns)  # fmt: skip
    return px


def book_view(state, prices, calendar, session, pending_open):
    """What a book sees when it decides: shares, entry ages and equity at today's prices.
    Orders still waiting for this session's open count as done at today's price."""
    # a holding without a bar at its last mark is counted at its value over today's price
    shares = {s: p["shares"] if p["shares"] is not None else p["value"] / prices[s]
              for s, p in state["positions"].items()}  # fmt: skip
    cash = state["cash"]
    for o in pending_open:
        q = o["qty"] if o["side"] == "buy" else -o["qty"]
        shares[o["symbol"]] = shares.get(o["symbol"], 0) + q
        cash -= q * prices.get(o["symbol"], o["price"])
    shares = {s: round(q) for s, q in shares.items() if abs(q) > 1e-6}
    equity = cash + sum(q * prices.get(s, np.nan) for s, q in shares.items())
    entries = dict(state["entries"])
    for o in pending_open:
        entries.setdefault(o["symbol"], o["session"])
    age = {s: paper_mix.sessions_between(calendar, entries.get(s, f"{session:%Y-%m-%d}"), session)
           for s in shares}  # fmt: skip
    return {"shares": shares, "equity": float(equity), "cash": float(cash), "entries": entries,
            "age": age}  # fmt: skip


def plan(out, data, calendar, clock, members, books=None):
    """Write each started book's plan for the coming close (or, after a missed close, the
    next open). Books whose plan already exists are skipped."""
    books = books or ledger_books.BOOKS
    mode, session, now = paper_mix.which_close(clock, calendar)
    if mode is None:
        raise ValueError("Plan in the close window, or while the market is shut after a close")
    name = "plan.json" if mode == "close" else "plan-open.json"
    todo = [b for b in books if read_state(out, b["id"]) is not None
            and not (book_dir(out, b["id"]) / f"{session:%Y-%m-%d}").exists()]  # fmt: skip
    if not todo:
        return {}
    states = {b["id"]: read_state(out, b["id"]) for b in todo}
    want = calendar.previous_session(session) if mode == "close" else session
    for b in todo:
        if states[b["id"]]["last_session"] != f"{want:%Y-%m-%d}":
            raise ValueError(f"{b['id']} is at {states[b['id']]['last_session']}, not "
                             f"{want:%Y-%m-%d}; advance first")  # fmt: skip
    symbols = sorted(set(members) | {s for st in states.values() for s in st["positions"]}
                     | {s for b in todo for s in b.get("symbols", [])})  # fmt: skip
    start = f"{session - pd.Timedelta(days=HISTORY_DAYS):%Y-%m-%d}"
    history = data.bars(symbols, start, f"{want:%Y-%m-%d}", "all")
    if history["close"].index[-1] != want:
        raise ValueError(f"Bars end {history['close'].index[-1]:%Y-%m-%d}, not {want:%Y-%m-%d}")
    snaps = data.snapshots(symbols) if mode == "close" else {}
    px = market_frame(history, snaps, session, mode)
    listed = [s for s in members if s in px["close"].columns]
    today = px["close"].loc[session if mode == "close" else want]
    if today[listed].notna().sum() < 0.95 * len(members):
        raise ValueError("Fewer than 95% of members have a price for the decision")
    made = {}
    for book in todo:
        state = states[book["id"]]
        # an order holds no session; its entry is its plan's signal session, as `execute` books it
        waiting = [{**o, "session": p["session"]}
                   for p in pending_plans(out, book["id"], f"{want:%Y-%m-%d}")
                   if p["mode"] == "open" for o in p["orders"]]  # fmt: skip
        view = book_view(state, today.to_dict(), calendar, session, waiting)
        target = book["decide"](view, {"px": px, "members": set(members), "session": session,
                                       "mode": mode})  # fmt: skip
        if not book.get("allow_short"):
            target = {s: max(q, 0) for s, q in target.items()}
        orders = paper_mix.net_orders(target, view["shares"], today.fillna(0.0))
        record = {"book": book["id"], "mode": mode, "session": f"{session:%Y-%m-%d}",
                  "fill_session": (f"{session:%Y-%m-%d}" if mode == "close"
                                   else f"{calendar.next_session(session):%Y-%m-%d}"),
                  "planned_at": f"{now.isoformat()}", "code": code_hash(book),
                  "equity": round(view["equity"], 2), "shares": view["shares"],
                  "target": {s: int(q) for s, q in target.items() if q},
                  "orders": orders}  # fmt: skip
        folder = book_dir(out, book["id"]) / f"{session:%Y-%m-%d}"
        folder.mkdir(parents=True)
        write_json(folder / name, record)
        made[book["id"]] = record
    return made


def start(out, book, session):
    """Open a new book with its starting cash at `session`'s close."""
    if read_state(out, book["id"]) is not None:
        raise ValueError(f"{book['id']} has already started")
    write_state(out, book["id"], new_state(book, session))


def seed_from_account(out, book, session, positions, cash, entries, closes):
    """Open a book as a copy of a real paper account at `session`'s close: its share counts,
    its cash and its entry dates. `closes` are raw closes for the held symbols."""
    if read_state(out, book["id"]) is not None:
        raise ValueError(f"{book['id']} has already started")
    state = new_state(book, session)
    value = {s: q * closes[s] for s, q in positions.items() if q}
    if not all(np.isfinite(v) for v in value.values()):
        raise ValueError("A held symbol has no close for the seed session")
    state["cash"] = float(cash)
    state["positions"] = {s: {"value": v, "shares": float(positions[s])} for s, v in value.items()}
    state["entries"] = {s: entries.get(s, f"{session:%Y-%m-%d}") for s in value}
    equity = cash + sum(value.values())
    state["seeded"] = {"equity": round(equity, 2), "cash": cash, "positions": positions}
    write_state(out, book["id"], state)
    append_equity(out, book["id"], {"session": f"{session:%Y-%m-%d}", "cash": round(cash, 2),
                                    "long": round(sum(v for v in value.values() if v > 0), 2),
                                    "short": round(sum(-v for v in value.values() if v < 0), 2),
                                    "equity": round(equity, 2), "stress_equity": round(equity, 2),
                                    "dividends": 0.0, "borrow": 0.0, "traded": 0.0,
                                    "positions": len(value)})  # fmt: skip
    return state


def seed_from_paper_mix(out, book, reader, data, now, calendar):
    """Copy the paper-mix account at the last final close. GET requests only, while the
    market is shut and the account has no open orders."""
    if calendar.is_open_on_minute(now.tz_convert("UTC").floor("min")):
        raise ValueError("Seed while the market is shut")
    if reader.get(paper_mix.PAPER + "/v2/orders", status="open"):
        raise ValueError("The paper-mix account has open orders")
    session = final_session(now, calendar)
    acct = reader.get(paper_mix.PAPER + "/v2/account")
    held = reader.get(paper_mix.PAPER + "/v2/positions")
    positions = {p["symbol"]: float(p["qty"]) for p in held}
    day, closes = f"{session:%Y-%m-%d}", {}
    if positions:
        closes = data.bars(sorted(positions), day, day, "raw")["close"].loc[session]
    entries = paper_mix.read_entries(paper_mix.OUT)
    return seed_from_account(out, book, session, positions, float(acct["cash"]), entries, closes)


def compare_with_paper_mix(out, book, reader, mix=paper_mix.OUT):
    """Session by session, the copy book's orders and fills against the paper-mix account's.
    Writes `<book>/compare.csv`; returns its rows."""
    folder, rows = book_dir(out, book["id"]), []
    sessions = sorted(p.name for p in folder.glob("20*") if p.is_dir())
    if not sessions:
        return rows
    orders = reader.get(paper_mix.PAPER + "/v2/orders", status="closed", limit=500,
                        after=f"{sessions[0]}T00:00:00Z", direction="asc")  # fmt: skip
    fills = {o["client_order_id"]: o for o in orders if float(o.get("filled_qty") or 0) > 0}
    for session in sessions:
        mine = next(iter(sorted((folder / session).glob("plan*.json"))), None)
        theirs = next(iter(sorted((Path(mix) / session).glob("plan*.json"))), None)
        if mine is None or theirs is None:
            continue
        mine, theirs = json.loads(mine.read_text()), json.loads(theirs.read_text())
        done = folder / session / "fill.json"
        filled = ({f["symbol"]: f for f in json.loads(done.read_text())["fills"]}
                  if done.exists() else {})  # fmt: skip
        a = {(o["symbol"], o["side"]): o["qty"] for o in mine["orders"]}
        b = {(o["symbol"], o["side"]): o["qty"] for o in theirs["orders"]}
        for sym, side in sorted(set(a) | set(b)):
            real = fills.get(f"mix-{session}-{sym}", {})
            ledger = filled.get(sym, {}).get("raw")
            account = float(real["filled_avg_price"]) if real.get("filled_avg_price") else None
            gap = round((ledger / account - 1) * 1e4, 2) if ledger and account else None
            rows.append({"session": session, "symbol": sym, "side": side,
                         "ledger_qty": a.get((sym, side), 0), "account_qty": b.get((sym, side), 0),
                         "ledger_close": ledger, "account_fill": account, "gap_bp": gap,
                         "same_order": (sym, side) in a and (sym, side) in b})  # fmt: skip
    if rows:
        pd.DataFrame(rows).to_csv(folder / "compare.csv", index=False)
    return rows


def run(out=OUT, data=None, now=None, books=None, reader=None, catch_up=False):
    """Advance every book to the latest final close, check the copy book against the
    paper-mix account, then plan if in the close window or after a missed close. With
    `catch_up` (the dashboard's Refresh), it never plans."""
    data = data or Data()
    books = books or ledger_books.BOOKS
    calendar = xc.get_calendar("XNYS")
    now = now or pd.Timestamp.now(tz=TZ)
    advanced = advance(out, data, calendar, now, books)
    result = {"advanced": {k: len(v) for k, v in advanced.items()}}
    for book in [b for b in books if b.get("seed") == "paper-mix" and read_state(out, b["id"])]:
        try:
            reader = reader or Reader(paper_mix.load_keys())
            rows = compare_with_paper_mix(out, book, reader)
            result["compared"] = sum(r["same_order"] for r in rows), len(rows)
        except (ValueError, OSError, requests.RequestException) as error:
            result["compare_error"] = f"{type(error).__name__}: {error}"
    if catch_up:
        return {**result, "planned": "catch-up only: never plans"}
    clock = clock_at(now, calendar)
    mode, session, _ = paper_mix.which_close(clock, calendar)
    if mode is None:
        return {**result, "planned": "not in a planning window"}
    members, _ = paper_mix.current_members(Path(out), pd.Timestamp(now.date()))
    made = plan(out, data, calendar, clock, members, books)
    return {**result, "mode": mode, "session": f"{session:%Y-%m-%d}",
            "planned": {k: len(v["orders"]) for k, v in made.items()}}  # fmt: skip


def clock_at(now, calendar):
    """Alpaca's clock fields, from the exchange calendar instead of the trading host."""
    minute = now.tz_convert("UTC").floor("min")
    is_open = calendar.is_open_on_minute(minute)
    nxt = calendar.next_open(minute)
    return {"timestamp": now.isoformat(), "is_open": bool(is_open),
            "next_open": nxt.tz_convert(TZ).isoformat()}  # fmt: skip


def status(out=OUT, books=None):
    rows = []
    for book in books or ledger_books.BOOKS:
        path = book_dir(out, book["id"]) / "equity.csv"
        if not path.exists():
            rows.append({"book": book["id"], "started": False})
            continue
        curve = pd.read_csv(path)
        first = read_state(out, book["id"]).get("seeded", {}).get("equity", book["capital"])
        last = curve.iloc[-1]
        rows.append({"book": book["id"], "session": last.session, "equity": last.equity,
                     "return": round(last.equity / first - 1, 4),
                     "stress_return": round(last.stress_equity / first - 1, 4),
                     "drawdown": round(last.equity / max(curve.equity.max(), first) - 1, 4),
                     "positions": int(last.positions)})  # fmt: skip
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    go = commands.add_parser("run")
    go.add_argument("--catch-up", action="store_true", help="advance and compare; never plan")
    commands.add_parser("status")
    begin = commands.add_parser("start", help="open a book with its starting cash")
    begin.add_argument("--book", required=True)
    begin.add_argument("--session", required=True, help="the close the book starts at")
    copy = commands.add_parser("seed", help="open a book as a copy of the paper-mix account")
    copy.add_argument("--book", required=True)
    args = parser.parse_args()
    if args.command == "run":
        with job_lock.hold():  # never alongside the dashboard job or a Refresh
            result = run(catch_up=args.catch_up)
        print(pd.Timestamp.now(tz=TZ).isoformat(), json.dumps(result, default=str), flush=True)
    elif args.command == "start":
        start(OUT, ledger_books.by_id(args.book), pd.Timestamp(args.session))
        print(f"{args.book} starts at the {args.session} close")
    elif args.command == "seed":
        state = seed_from_paper_mix(OUT, ledger_books.by_id(args.book),
                                    Reader(paper_mix.load_keys()), Data(),
                                    pd.Timestamp.now(tz=TZ), xc.get_calendar("XNYS"))  # fmt: skip
        print(json.dumps({k: state[k] for k in ["last_session", "cash", "seeded"]}, indent=1))
    else:
        print(json.dumps(status(), indent=1, default=str))


if __name__ == "__main__":
    main()
