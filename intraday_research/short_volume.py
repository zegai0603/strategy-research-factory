"""FINRA daily short-sale volume for S&P 500 members: download and session figures.

FINRA publishes, for each trade-reporting facility and trading day, a file of short-sale
volume and total volume by symbol. It covers trades reported off-exchange (the two TRFs and
the ORF), not exchange trades, and it is volume sold short that day, not short interest. The
facility files are summed: FNSQ, FNYX and FORF throughout, and FNQC from when it has rows.
FINRA's combined CNMS file starts only in August 2018, so it is not used.

A day's files appear in the evening, so a session's figures are first usable at the next
session's 15:40 decision; `short_ratio` keeps them on the session they describe and callers
lag them. Class shares are written with a slash (BRK/B) and stored with a dot (BRK.B).
Symbols are matched to membership tickers like news, by the symbol in use that day
(`finra_symbols`). Every request is a GET to FINRA's public file host, at most
four a second; nothing after 2025 is requested.
"""

import argparse
import json
import time
from pathlib import Path

import pandas as pd
import requests

from intraday_research.event_flags import NEWS_SYMBOLS, months, news_symbols, sessions, tickers
from intraday_research.market_data import digest, write_json
from intraday_research.stock_universe import LAST_DAY

FIRST_DAY = "2015-06-01"
FACILITIES = ["FNSQ", "FNYX", "FORF", "FNQC"]
URL = "https://cdn.finra.org/equity/regsho/daily/{facility}shvol{day}.txt"
HEADER = ["Date", "Symbol", "ShortVolume", "ShortExemptVolume", "TotalVolume", "Market"]
COLUMNS = ["date", "symbol", "facility", "short", "exempt", "total"]

# Where FINRA's symbol differs from the news symbol. The membership file names Under
# Armour's classes by their later tickers: UAA is class A throughout and UA is class C. In
# FINRA's files class A traded as UA and class C as UA/C until 6 December 2016.
FINRA_SYMBOLS = {
    "UA": [("UA.C", None, "2016-12-06"), ("UA", "2016-12-07", None)],
}  # fmt: skip


def finra_symbols(ticker):
    return FINRA_SYMBOLS.get(ticker) or news_symbols(ticker)


def parse(text, facility, keep):
    """Rows of one facility file for the symbols in `keep`; the file's last line is its row
    count and must match."""
    lines = text.strip().splitlines()
    if lines[0].split("|") != HEADER:
        raise ValueError(f"{facility}: unexpected header {lines[0]!r}")
    rows = [line.split("|") for line in lines[1:] if "|" in line]
    if "|" in lines[-1] or int(lines[-1]) != len(rows):
        raise ValueError(f"{facility}: the row count line does not match {len(rows)} rows")
    frame = pd.DataFrame(rows, columns=HEADER)
    frame["symbol"] = frame.Symbol.str.replace("/", ".", regex=False)
    frame = frame[frame.symbol.isin(keep)]
    day = pd.to_datetime(frame.Date, format="%Y%m%d").dt.strftime("%Y-%m-%d")
    return pd.DataFrame({"date": day, "symbol": frame.symbol, "facility": facility,
                         "short": frame.ShortVolume.astype(float).astype("int64"),
                         "exempt": frame.ShortExemptVolume.astype(float).astype("int64"),
                         "total": frame.TotalVolume.astype(float).astype("int64")},
                        columns=COLUMNS)  # fmt: skip


def fetch(session, facility, day):
    """A facility's file text for a session, or None when FINRA has none (it answers 403)."""
    url = URL.format(facility=facility, day=day.replace("-", ""))
    for attempt in range(4):
        try:
            response = session.get(url, timeout=60)
        except requests.RequestException:
            response = None
        if response is not None and response.status_code == 200:
            return response.text
        if response is not None and response.status_code in (403, 404):
            return None
        if attempt == 3:
            status = response.status_code if response is not None else "no response"
            raise ValueError(f"FINRA request failed after retries: {url} ({status})")
        time.sleep(2 ** (attempt + 1))
    return None


def symbols_kept(membership):
    """Membership tickers, the symbols holding their bars or news, and renamed tickers."""
    names, _ = tickers(membership)
    dated = {s for table in (NEWS_SYMBOLS, FINRA_SYMBOLS) for spans in table.values()
             for s, _, _ in spans}  # fmt: skip
    return sorted(set(names) | dated)


def download(out, membership, start=FIRST_DAY, end=LAST_DAY, pause=0.25):
    """Month by month into `out/parts/`; a finished month is kept, so a stopped run resumes.
    The manifest, with every session and facility that had no file, is written only when
    every month is present."""
    if end > LAST_DAY:
        raise ValueError(f"Nothing after {LAST_DAY} is requested")
    out = Path(out)
    if (out / "manifest.json").exists():
        raise ValueError(f"{out} is complete; a new snapshot needs a new folder")
    parts = out / "parts"
    parts.mkdir(parents=True, exist_ok=True)
    keep = set(symbols_kept(membership))
    session = requests.Session()
    session.headers["User-Agent"] = "Mozilla/5.0 (compatible; intraday-research)"
    days = sessions(start, end)
    for month in months(start, end):
        path = parts / f"{month}.parquet"
        if path.exists():
            continue
        frames, missing = [], []
        for day in [d for d in days if d.startswith(month)]:
            for facility in FACILITIES:
                text = fetch(session, facility, day)
                time.sleep(pause)
                if text is None:
                    missing.append(f"{day} {facility}")
                    continue
                frames.append(parse(text, facility, keep))
        frame = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=COLUMNS)
        write_json(parts / f"{month}.json", {"rows": len(frame), "missing": missing})
        frame.to_parquet(path.with_suffix(".tmp"), index=False)
        path.with_suffix(".tmp").rename(path)
        print(f"short volume {month}: {len(frame):,} rows, {len(missing)} files absent",
              flush=True)  # fmt: skip
    frame = pd.concat([pd.read_parquet(f) for f in sorted(parts.glob("*.parquet"))],
                      ignore_index=True).sort_values(["date", "symbol", "facility"])  # fmt: skip
    frame.to_parquet(out / "short_volume.parquet", index=False)
    absent = [m for f in sorted(parts.glob("*.json"))
              for m in json.loads(f.read_text())["missing"]]  # fmt: skip
    by_facility = pd.Series([a.split()[1] for a in absent], dtype=str).value_counts()
    write_json(out / "manifest.json", {
        "source": "FINRA Reg SHO daily short sale volume files, GET only",
        "facilities": FACILITIES, "start": start, "end": end, "symbols": sorted(keep),
        "rows": len(frame), "first": frame.date.min(), "last": frame.date.max(),
        "sessions": len(days), "files_absent": by_facility.to_dict(), "absent": absent,
        "retrieved_at": pd.Timestamp.now(tz="UTC").isoformat(),
        "files": {"short_volume.parquet": digest(out / "short_volume.parquet")},
    })  # fmt: skip


def short_ratio(frame, mask):
    """Sessions x tickers: short volume over total volume summed across facilities, on the
    session the figures describe, and the total volume itself; NaN without a row."""
    days = list(mask.index)
    daily = frame.groupby(["date", "symbol"])[["short", "total"]].sum()
    short = daily["short"].unstack()
    total = daily["total"].unstack()
    ratio = pd.DataFrame(float("nan"), index=days, columns=mask.columns)
    volume = ratio.copy()
    for t in mask.columns:
        s_sum = pd.Series(0.0, index=days)
        v_sum = pd.Series(0.0, index=days)
        seen = pd.Series(False, index=days)
        for s, first, last in finra_symbols(t):
            if s not in total:
                continue
            rows = (s_sum.index >= (first or days[0])) & (s_sum.index <= (last or LAST_DAY))
            v = total[s].reindex(days)
            ok = rows & v.notna().to_numpy()
            s_sum[ok] += short[s].reindex(days)[ok].fillna(0)
            v_sum[ok] += v[ok]
            seen |= ok
        volume[t] = v_sum.where(seen)
        ratio[t] = (s_sum / v_sum).where(seen & (v_sum > 0))
    return ratio, volume


def coverage(ratio, volume, mask):
    """Per year: member-days with a figure, and the median short ratio."""
    year = mask.index.str[:4]
    out = {}
    for y in sorted(set(year)):
        rows = year == y
        on = mask[rows]
        has = volume[rows].where(on).gt(0)
        out[y] = {"member_days": int(on.to_numpy().sum()),
                  "share_with_volume": round(float(has.to_numpy().sum()
                                                   / max(1, on.to_numpy().sum())), 4),
                  "median_ratio": round(float(ratio[rows].where(on).stack().median()), 4)}  # fmt: skip
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    get = commands.add_parser("download")
    get.add_argument("--out", required=True)
    get.add_argument("--membership", required=True)
    get.add_argument("--start", default=FIRST_DAY)
    get.add_argument("--end", default=LAST_DAY)
    rep = commands.add_parser("coverage")
    rep.add_argument("--out", required=True)
    rep.add_argument("--membership", required=True)
    rep.add_argument("--data", required=True)
    args = parser.parse_args()
    if args.command == "download":
        download(args.out, args.membership, args.start, args.end)
        return
    _, mask = tickers(args.membership)
    frame = pd.read_parquet(Path(args.data) / "short_volume.parquet")
    ratio, volume = short_ratio(frame, mask)
    write_json(args.out, {"manifest": digest(Path(args.data) / "manifest.json"),
                          "year": coverage(ratio, volume, mask)})  # fmt: skip


if __name__ == "__main__":
    main()
