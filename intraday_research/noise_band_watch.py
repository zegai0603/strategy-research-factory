"""The X3 watch book: noise-band round 2's X3 (SPY-QQQ agreement), unchanged, booked forward
session by session on paper. It places no orders and reads no account.

X3 failed development (stress Sharpe 0.30 against SPY's 0.86), so it is watched, not traded.
Each run fetches SPY and QQQ 1-minute SIP bars for every completed session since the last
booked one, plus history for the noise and sizing, and SPY and QQQ cash dividends; it then
books each new session at base and stress costs (round 2's measured friction) with SPY's
return over the same session. A session either symbol does not count for under round 2's
5%-missing-minute rule, or without enough history, is booked flat as skipped with the
reason, as round 2 scores such a day. Missed runs catch up, so a sleeping Mac loses nothing.

Registered in `config/noise_band_x3_watch.json` with its start session and the code and
registration hashes, which every run checks. The book is `runs/ledger/noise_band_x3_watch/
equity.csv`; minute bars are cached in `data/noise-band-watch`.
"""

import argparse
import json
import tempfile
from pathlib import Path

import pandas as pd
import requests

from intraday_research import noise_band as nb
from intraday_research import noise_band2 as n2
from intraday_research import stock_events as se
from intraday_research.market_data import digest, get_pages, load_keys, normalize

REGISTRATION = "config/noise_band_x3_watch.json"
OUT = Path("runs/ledger/noise_band_x3_watch")
CACHE = Path("data/noise-band-watch")
SYMBOLS = ["SPY", "QQQ"]
HISTORY = 30  # calendar sessions fetched before the first one booked; inputs need 15 counted
SETTLE = pd.Timedelta(minutes=20)  # after the close, before a session is booked
COLUMNS = ["session", "status", "reason", "trades", "base_return", "stress_return",
           "spy_return", "equity", "stress_equity", "positions"]  # fmt: skip


def check(reg):
    for path, want in reg["sha256"].items():
        if digest(path) != want:
            raise ValueError(f"{path} does not match the watch registration")


def to_book(reg, now):
    """Completed sessions from the start through the last one closed `SETTLE` before `now`."""
    today = now.tz_convert(nb.TZ).strftime("%Y-%m-%d")
    if today < reg["start_session"]:
        return []
    cal = nb.schedule(reg["start_session"], today)
    closes = cal.open + pd.to_timedelta(cal.minutes, "min")
    return list(cal.index[closes + SETTLE <= now])


def book_sessions(round2, days, divs, spy, sessions, equity):
    """Rows for `sessions`, from the books' equity before the first: {"base": x, "stress": y}.
    `days` holds each symbol's counted sessions (round 2's rule) through the last session."""
    book = {s: {"days": days[s], "inp": nb.inputs(days[s], divs.get(s, {})),
                "extra": n2.extras(days[s]), "cost": n2.costs(round2, s)} for s in SYMBOLS}  # fmt: skip
    plan = n2.plan("agreement", book)
    cap = round2["account"]["max_leverage"]
    frames = {sc: n2.simulate(book, plan, sc, equity[sc], 0, cap, sessions)[0]
              for sc in ["base", "stress"]}  # fmt: skip
    rows = []
    for d in sessions:
        reason = [f"{s}: more than 5% of minutes missing, or no first or last bar"
                  for s in SYMBOLS if d not in days[s]]  # fmt: skip
        reason += [f"{s}: under 15 counted sessions of history" for s in SYMBOLS
                   if d in days[s] and not n2.targets(days[s][d], book[s]["inp"][d])]  # fmt: skip
        b, x = frames["base"].loc[d], frames["stress"].loc[d]
        rows.append({"session": d, "status": "skipped" if reason else "booked",
                     "reason": "; ".join(reason), "trades": int(b.trades),
                     "base_return": float(b["return"]), "stress_return": float(x["return"]),
                     "spy_return": float(spy[d]), "equity": b.equity_start * (1 + b["return"]),
                     "stress_equity": x.equity_start * (1 + x["return"]), "positions": 0})  # fmt: skip
    return rows


# Data: read-only GETs to Alpaca's data host


def fetch(sessions, cache, now):
    """Each symbol's minute bars for `sessions`, from the cache or Alpaca, as one frame; a
    session's bars are cached once its close has settled, so a later run reads the same bars."""
    http = requests.Session()
    http.headers.update(load_keys())
    out = {}
    for s in SYMBOLS:
        folder = Path(cache) / s
        folder.mkdir(parents=True, exist_ok=True)
        missing = [d for d in sessions if not (folder / f"{d}.parquet").exists()]
        if missing:
            end = min(
                pd.Timestamp(f"{missing[-1]} 23:59:59", tz="UTC"), now - pd.Timedelta(minutes=16)
            )
            params = {"symbols": s, "start": f"{missing[0]}T00:00:00Z", "end": end.isoformat(),
                      "feed": "sip", "adjustment": "raw", "timeframe": "1Min", "limit": 10000,
                      "sort": "asc"}  # fmt: skip
            rows = [r for page in get_pages(http, "/v2/stocks/bars", params, "bars")
                    for r in page.get(s, [])]  # fmt: skip
            bars = normalize(rows, s) if rows else pd.DataFrame(columns=["timestamp"])
            day = pd.DatetimeIndex(pd.to_datetime(bars.timestamp, utc=True)).tz_convert(nb.TZ)
            day = day.strftime("%Y-%m-%d")
            for d in missing:
                bars[day == d].to_parquet(folder / f"{d}.parquet", index=False)
        parts = [p for d in sessions if len(p := pd.read_parquet(folder / f"{d}.parquet"))]
        if not parts:
            raise ValueError(f"Alpaca returned no {s} bars for {sessions[0]} to {sessions[-1]}")
        out[s] = pd.concat(parts, ignore_index=True)
    return out


def dividends(lo, hi):
    """{symbol: {ex_date: cash}} for ex-dates from `lo` to `hi`. Alpaca filters by payment
    date, so the request runs 90 days past `hi`."""
    http = requests.Session()
    http.headers.update(load_keys())
    end = (pd.Timestamp(hi) + pd.Timedelta(days=90)).strftime("%Y-%m-%d")
    params = {"symbols": ",".join(SYMBOLS), "types": "cash_dividend", "start": lo, "end": end,
              "limit": 1000}  # fmt: skip
    out = {s: {} for s in SYMBOLS}
    for page in get_pages(http, "/v1/corporate-actions", params, "corporate_actions"):
        for r in page.get("cash_dividends", []):
            if lo <= r["ex_date"] <= hi:
                out[r["symbol"]][r["ex_date"]] = float(r["rate"])
    return out


def spy_returns(lo, hi):
    """SPY's total return by session (dividend-adjusted daily closes), from `lo` to `hi`."""
    http = requests.Session()
    http.headers.update(load_keys())
    params = {"symbols": "SPY", "start": f"{lo}T00:00:00Z", "end": f"{hi}T23:59:59Z",
              "feed": "sip", "adjustment": "all", "timeframe": "1Day", "limit": 10000}  # fmt: skip
    rows = [r for page in get_pages(http, "/v2/stocks/bars", params, "bars")
            for r in page.get("SPY", [])]  # fmt: skip
    bars = normalize(rows, "SPY")
    close = pd.Series(bars.close.to_numpy(float),
                      index=bars.timestamp.dt.tz_convert(nb.TZ).dt.strftime("%Y-%m-%d"))  # fmt: skip
    return close.pct_change()


def build(sessions, reg, now, cache):
    """What `book_sessions` needs to book `sessions`: bars from `HISTORY` sessions before."""
    first = sessions[0]
    lo = nb.schedule("2015-01-02", first).index[-HISTORY - 1]
    cal = nb.schedule(lo, sessions[-1])
    bars = fetch(list(cal.index), cache, now)
    days = {s: n2.sessions_from(bars[s], cal) for s in SYMBOLS}
    return days, dividends(lo, sessions[-1]), spy_returns(lo, sessions[-1])


# Book


def run(now=None, out=OUT, cache=CACHE):
    now = now or pd.Timestamp.now(tz="UTC")
    reg = json.loads(Path(REGISTRATION).read_text())
    check(reg)
    round2 = json.loads(Path(reg["round2"]).read_text())
    path = Path(out) / "equity.csv"
    old = pd.read_csv(path).fillna({"reason": ""}) if path.exists() else None
    done = set(old.session) if old is not None else set()
    sessions = [d for d in to_book(reg, now) if d not in done]
    if not sessions:
        return []
    last = old.iloc[-1] if old is not None else None
    equity = ({"base": last.equity, "stress": last.stress_equity} if last is not None else
              {"base": reg["equity"], "stress": reg["equity"]})  # fmt: skip
    rows = book_sessions(round2, *build(sessions, reg, now, cache), sessions, equity)
    Path(out).mkdir(parents=True, exist_ok=True)
    new = pd.DataFrame(rows, columns=COLUMNS)
    pd.concat([old, new] if old is not None else [new]).to_csv(path, index=False)
    return rows


def review(out=OUT):
    """The registered pass rule's numbers so far: stress Sharpe against SPY's, and alpha t."""
    f = pd.read_csv(Path(out) / "equity.csv").set_index("session")
    spy = f.spy_return
    return {sc: se.summary(f[f"{sc}_return"], spy) for sc in ["base", "stress"]}


def dry_run(session, now=None):
    """Book one past session from a scratch cache and $100,000 without writing the book."""
    reg = json.loads(Path(REGISTRATION).read_text())
    check(reg)
    round2 = json.loads(Path(reg["round2"]).read_text())
    now = now or pd.Timestamp.now(tz="UTC")
    with tempfile.TemporaryDirectory() as cache:
        data = build([session], reg, now, cache)
    return book_sessions(round2, *data, [session], {"base": reg["equity"], "stress": reg["equity"]})


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["run", "review", "dry-run"])
    parser.add_argument("--session", help="dry-run: a past session to book without saving")
    args = parser.parse_args()
    if args.command == "run":
        rows = run()
        print(pd.Timestamp.now(tz="UTC").isoformat(timespec="seconds"),
              f"booked {len(rows)}" if rows else "nothing to book", flush=True)  # fmt: skip
        for r in rows:
            print(json.dumps(r), flush=True)
    elif args.command == "review":
        print(json.dumps(review(), indent=1))
    else:
        print(json.dumps(dry_run(args.session), indent=1))


if __name__ == "__main__":
    main()
