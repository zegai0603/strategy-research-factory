"""Point-in-time S&P 500 membership and daily stock bars for the stock relationships study.

Membership comes from the community fja05680/sp500 history: one row per change date listing
every member. A ticker is a member on a session when the latest row on or before that
session lists it. Alpaca serves a renamed company's whole history under its current symbol
and only part of it under an old one, and some old tickers now belong to other companies, so
`SOURCES` maps those membership tickers to the symbol that holds their bars for each date
range. Returns are computed within one source symbol; the first session after a switch has
no return. Bars are Alpaca free SIP daily bars, dividend-adjusted (`all`) for returns and
split-only (`split`) for share prices. Nothing after 2025 is downloaded or read.
"""

import argparse
import csv
import json
from pathlib import Path

import exchange_calendars as xc
import numpy as np
import pandas as pd
import requests

from intraday_research.market_data import (
    RENAMES,
    digest,
    get_pages,
    load_keys,
    validate_frame,
    write_json,
)

MEMBERSHIP_URL = (
    "https://raw.githubusercontent.com/fja05680/sp500/master/"
    "S%26P%20500%20Historical%20Components%20%26%20Changes%20(Updated).csv"
)
LAST_DAY = "2025-12-31"
# Membership ticker -> [(source symbol, first date or None, last date or None)], checked
# against Alpaca on 19 October 2026: each source's bars and first close match the company.
SOURCES = {
    "AABA": [("YHOO", None, None)],
    "ANDV": [("TSO", None, "2017-07-31"), ("ANDV", "2017-08-01", None)],
    "APTV": [("DLPH", None, "2017-12-04"), ("APTV", "2017-12-05", None)],
    "BHGE": [("BHI", None, "2017-07-03"), ("BKR", "2017-07-05", None)],
    "BLL": [("BALL", None, None)],
    "CCE": [("CCEP", None, None)],
    "FI": [("FISV", None, None)],
    "IR": [("TT", None, "2020-02-28"), ("IR", "2020-03-02", None)],
    "JEC": [("J", None, None)],
    "PKI": [("RVTY", None, None)],
    "WLTW": [("WTW", None, None)],
    "WYND": [("TNL", None, None)],
}


def read_membership(path):
    """Change-date rows as {date: set of tickers}, in date order."""
    with open(path, newline="") as f:
        rows = list(csv.reader(f))
    if rows[0] != ["date", "tickers"]:
        raise ValueError("Unexpected membership header")
    return {d: set(t.split(",")) for d, t in sorted(rows[1:])}


def members(changes, sessions):
    """Sessions x tickers: True when the latest change row on or before the session lists it."""
    dates = sorted(changes)
    if dates[0] > sessions[0]:
        raise ValueError("Membership history starts after the first session")
    rows = np.searchsorted(dates, sessions, side="right") - 1
    tickers = sorted(set().union(*(changes[dates[i]] for i in set(rows))))
    mask = pd.DataFrame(False, index=sessions, columns=tickers)
    for i in sorted(set(rows)):
        mask.loc[np.asarray(sessions)[rows == i], sorted(changes[dates[i]])] = True
    return mask


def sources_for(ticker):
    return SOURCES.get(ticker, [(ticker, None, None)])


def download_stocks(out, symbols, start, end, adjustment, batch=100):
    """All symbols' daily bars into one parquet with a manifest; refuses dates after 2025."""
    out = Path(out)
    if out.exists():
        raise ValueError("Choose a new output directory to preserve the original snapshot")
    if end > LAST_DAY:
        raise ValueError(f"Stock bars after {LAST_DAY} are reserved")
    session = requests.Session()
    session.headers.update(load_keys())
    params = {"start": start + "T00:00:00Z", "end": end + "T23:59:59Z", "feed": "sip",
              "adjustment": adjustment, "timeframe": "1Day", "limit": 10000, "sort": "asc"}  # fmt: skip
    frames = []
    for i in range(0, len(symbols), batch):
        chunk = symbols[i : i + batch]
        rows = []
        for page in get_pages(session, "/v2/stocks/bars", {**params, "symbols": ",".join(chunk)},
                              "bars"):  # fmt: skip
            rows.extend({**bar, "symbol": sym} for sym, bars in page.items() for bar in bars)
        frames.append(pd.DataFrame(rows))
        print(f"Downloaded {min(i + batch, len(symbols))}/{len(symbols)} symbols", flush=True)
    frame = pd.concat(frames, ignore_index=True).rename(columns=RENAMES)
    frame["timestamp"] = pd.to_datetime(frame.timestamp, utc=True)
    frame = frame[["symbol", "timestamp", "open", "high", "low", "close", "volume", "vwap"]]
    validate_frame(frame)
    out.mkdir(parents=True)
    frame.to_parquet(out / "bars.parquet", index=False)
    write_json(out / "manifest.json", {
        "source": "Alpaca historical SIP REST", "timeframe": "1Day", "adjustment": adjustment,
        "start": start, "end": end, "requested": symbols,
        "missing": sorted(set(symbols) - set(frame.symbol)),
        "retrieved_at": pd.Timestamp.now(tz="UTC").isoformat(),
        "files": {"bars.parquet": digest(out / "bars.parquet")}})  # fmt: skip


def read_stocks(folder, adjustment):
    manifest = json.loads((Path(folder) / "manifest.json").read_text())
    if manifest.get("timeframe") != "1Day" or manifest.get("adjustment") != adjustment:
        raise ValueError(f"{folder} must be a 1Day snapshot with adjustment={adjustment}")
    if manifest["end"] > LAST_DAY:
        raise ValueError(f"Stock bars after {LAST_DAY} are reserved")
    frame = pd.read_parquet(Path(folder) / "bars.parquet")
    frame["date"] = frame.timestamp.dt.tz_convert("America/New_York").dt.date.astype(str)
    return {k: frame.pivot(index="date", columns="symbol", values=k)
            for k in ["open", "close"]}  # fmt: skip


def splice(bars, mask):
    """Per membership ticker: source prices by date range and a flag on switch sessions."""
    out = {k: pd.DataFrame(np.nan, index=mask.index, columns=mask.columns) for k in bars}
    switch = pd.DataFrame(False, index=mask.index, columns=mask.columns)
    for ticker in mask.columns:
        for n, (source, first, last) in enumerate(sources_for(ticker)):
            if source not in bars["close"]:
                continue
            rows = (mask.index >= (first or mask.index[0])) & (mask.index <= (last or LAST_DAY))
            for k, frame in bars.items():
                out[k].loc[rows, ticker] = frame[source].reindex(mask.index[rows]).to_numpy()
            if n and rows.any():
                switch.loc[mask.index[rows][0], ticker] = True
    return out, switch


def stock_returns(prices, switch):
    """Session returns that never span a missing bar or a change of source symbol."""
    ret = prices / prices.shift(1) - 1
    return ret.mask(switch | prices.shift(1).isna())


def coverage(mask, close):
    """Membership sessions without a bar, per ticker, largest first."""
    gaps = (mask & close.isna()).sum()
    total = mask.sum()
    report = pd.DataFrame({"member_sessions": total, "missing": gaps})
    return report[report.missing > 0].sort_values("missing", ascending=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    get = commands.add_parser("download")
    get.add_argument("--membership", required=True)
    get.add_argument("--out", required=True)
    get.add_argument("--start", default="2015-01-01")
    get.add_argument("--end", default=LAST_DAY)
    check = commands.add_parser("coverage")
    check.add_argument("--membership", required=True)
    check.add_argument("--data", required=True)
    check.add_argument("--start", default="2016-01-04")
    args = parser.parse_args()
    changes = read_membership(args.membership)
    if args.command == "download":
        days = [str(d.date()) for d in xc.get_calendar("XNYS").sessions_in_range(args.start,
                                                                                 args.end)]  # fmt: skip
        tickers = members(changes, days).columns
        symbols = sorted({s for t in tickers for s, _, _ in sources_for(t)})
        for adjustment in ["all", "split"]:
            download_stocks(f"{args.out}-{adjustment}", symbols, args.start, args.end, adjustment)
    else:
        days = [str(d.date()) for d in xc.get_calendar("XNYS").sessions_in_range(args.start,
                                                                                 LAST_DAY)]  # fmt: skip
        mask = members(changes, days)
        prices, _ = splice(read_stocks(args.data, "all"), mask)
        report = coverage(mask, prices["close"])
        print(f"{len(mask.columns)} tickers; {len(report)} with missing member sessions; "
              f"{report.missing.sum()} of {mask.to_numpy().sum()} member sessions missing")  # fmt: skip
        print(report.head(40).to_string())


if __name__ == "__main__":
    main()
