"""Read-only Alpaca downloads, connector imports, and strict session validation."""

import hashlib
import json
import os
import time
from pathlib import Path

import exchange_calendars as xc
import numpy as np
import pandas as pd
import requests

COLUMNS = ["symbol", "timestamp", "open", "high", "low", "close", "volume", "vwap"]
RENAMES = {
    "t": "timestamp",
    "o": "open",
    "h": "high",
    "l": "low",
    "c": "close",
    "v": "volume",
    "vw": "vwap",
}


def digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json(path, value):
    Path(path).write_text(json.dumps(value, indent=2, default=str, allow_nan=False) + "\n")


def normalize(records, symbol):
    frame = pd.DataFrame(records).rename(columns=RENAMES)
    if frame.empty:
        raise ValueError(f"No bars returned for {symbol}")
    frame["symbol"] = symbol
    if "vwap" not in frame:
        raise ValueError("Per-bar VWAP is required; do not silently approximate it")
    frame["timestamp"] = pd.to_datetime(frame.timestamp, utc=True)
    return frame[COLUMNS]


def load_keys():
    # Only explicit project .env; never inspect other accounts or credential stores.
    values = {}
    if Path(".env").exists():
        for line in Path(".env").read_text().splitlines():
            if line.strip() and not line.lstrip().startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip().strip("\"'")
    keys = [os.getenv(k) or values.get(k) for k in ("APCA_API_KEY_ID", "APCA_API_SECRET_KEY")]
    if not all(keys):
        raise ValueError(
            "Set APCA_API_KEY_ID and APCA_API_SECRET_KEY in local .env; see .env.example"
        )
    return dict(zip(("APCA-API-KEY-ID", "APCA-API-SECRET-KEY"), keys))


def get_pages(session, endpoint, params, result_key):
    params = params.copy()
    while True:
        for attempt in range(4):
            response = session.get(
                "https://data.alpaca.markets" + endpoint, params=params, timeout=60
            )
            if response.status_code == 429 or response.status_code >= 500:
                if attempt == 3:
                    raise ValueError(
                        f"Alpaca request failed after retries: HTTP {response.status_code}"
                    )
                time.sleep(min(2 ** (attempt + 1), 8))
                continue
            if not response.ok:
                raise ValueError(
                    f"Alpaca HTTP {response.status_code}; check credentials and SIP entitlement"
                )
            break
        body = response.json()
        yield body.get(result_key, {})
        token = body.get("next_page_token")
        if not token:
            break
        if token == params.get("page_token"):
            raise ValueError("Alpaca repeated a pagination token")
        params["page_token"] = token


def download(out, symbols, start, end, adjustment="raw", timeframe="1Min"):
    out = Path(out)
    if out.exists():
        raise ValueError("Choose a new output directory to preserve the original data snapshot")
    session = requests.Session()
    session.headers.update(load_keys())
    out.mkdir(parents=True)
    # Incomplete downloads deliberately have no manifest and cannot be backtested.
    params = {
        "start": start + "T00:00:00Z",
        "end": end + "T23:59:59Z",
        "feed": "sip",
        "adjustment": adjustment,
        "timeframe": timeframe,
        "limit": 10000,
        "sort": "asc",
    }
    for symbol in symbols:
        rows = []
        for page in get_pages(session, "/v2/stocks/bars", {**params, "symbols": symbol}, "bars"):
            rows.extend(page.get(symbol, []))
        normalize(rows, symbol).to_parquet(out / f"{symbol}.parquet", index=False)
        print(f"Downloaded {symbol}: {len(rows):,} {timeframe} bars", flush=True)
    rows = []
    for page in get_pages(
        session,
        "/v2/stocks/bars",
        {**params, "symbols": "SPY", "timeframe": "1Day", "adjustment": "all"},
        "bars",
    ):
        rows.extend(page.get("SPY", []))
    normalize(rows, "SPY").to_parquet(out / "benchmark.parquet", index=False)
    actions = list(
        get_pages(
            session,
            "/v1/corporate-actions",
            {"symbols": ",".join(symbols), "start": start, "end": end, "limit": 1000},
            "corporate_actions",
        )
    )
    write_json(out / "corporate_actions.json", actions)
    write_json(
        out / "manifest.json",
        {
            "source": "Alpaca historical SIP REST",
            "symbols": symbols,
            "start": start,
            "end": end,
            "adjustment": adjustment,
            "timeframe": timeframe,
            "benchmark": "SPY dividend/split-adjusted buy-and-hold proxy",
            "retrieved_at": pd.Timestamp.now(tz="UTC").isoformat(),
            "files": {p.name: digest(p) for p in out.glob("*.parquet")},
            "notes": [
                "Corporate actions are returned by process date, not guaranteed announcement time.",
                "Signals reset each session; raw prices are never compared across sessions.",
            ],
        },
    )


def import_connector(source, out, symbols):
    out = Path(out)
    if out.exists():
        raise ValueError("Choose a new output directory")
    frames, requests_meta = [], []
    for symbol in symbols:
        body = json.loads((Path(source) / f"{symbol}.json").read_text())
        if "structuredContent" in body:
            body = body["structuredContent"]
        request = body["request"]
        if request.get("timeframe") != "1Min" or request.get("feed") != "sip":
            raise ValueError("Connector exports must be one-minute SIP data")
        frame = normalize(body["bars"].get(symbol, []), symbol)
        if len(frame) >= request.get("limit", 10000):
            raise ValueError("Export reached its record limit; completeness cannot be established")
        frames.append(frame)
        requests_meta.append(request)
    if len({(r["start"], r["end"]) for r in requests_meta}) != 1:
        raise ValueError("All exports must cover the same requested interval")
    out.mkdir(parents=True)
    for symbol, frame in zip(symbols, frames):
        frame.to_parquet(out / f"{symbol}.parquet", index=False)
    write_json(
        out / "manifest.json",
        {
            "source": "Connected Alpaca historical SIP export",
            "symbols": symbols,
            "start": requests_meta[0]["start"][:10],
            "end": requests_meta[0]["end"][:10],
            "adjustment": "connector default (not independently verified)",
            "benchmark": "SPY price-only; total-return benchmark unavailable in this export",
            "retrieved_at": pd.Timestamp.now(tz="UTC").isoformat(),
            "files": {p.name: digest(p) for p in out.glob("*.parquet")},
            "notes": [
                "Setup sample only; connector export does not certify corporate actions or borrow history."
            ],
        },
    )


def validate_frame(frame):
    if frame.empty or not set(COLUMNS).issubset(frame):
        raise ValueError("Empty dataset or required columns missing")
    if frame.duplicated(["symbol", "timestamp"]).any():
        raise ValueError("Duplicate symbol/timestamp bars")
    nums = frame[["open", "high", "low", "close", "volume", "vwap"]].to_numpy(float)
    if not np.isfinite(nums).all() or (nums[:, :4] <= 0).any() or (nums[:, 4] < 0).any():
        raise ValueError("Nonfinite or invalid price/volume")
    if (
        (frame.high < frame[["open", "close", "low"]].max(axis=1))
        | (frame.low > frame[["open", "close", "high"]].min(axis=1))
    ).any():
        raise ValueError("Impossible OHLC bar")
    if ((frame.vwap <= 0) & (frame.volume > 0)).any():
        raise ValueError("Invalid VWAP for traded bar")
    if (frame.timestamp != frame.timestamp.dt.floor("min")).any():
        raise ValueError("Minute bar timestamps must align to minute boundaries")


def load_sessions(folder, symbols, start=None, end=None):
    folder = Path(folder)
    meta = json.loads((folder / "manifest.json").read_text())
    start = max(start or meta["start"], meta["start"])
    end = min(end or meta["end"], meta["end"])
    if start > end:
        raise ValueError("No data in requested period")
    for name, checksum in meta["files"].items():
        if digest(folder / name) != checksum:
            raise ValueError(f"Snapshot checksum changed: {name}")
    frame = pd.concat([pd.read_parquet(folder / f"{s}.parquet") for s in symbols])
    frame["timestamp"] = pd.to_datetime(frame.timestamp, utc=True)
    validate_frame(frame)
    calendar = xc.get_calendar("XNYS", start=start, end=end)
    schedule = calendar.schedule.loc[start:end]
    if schedule.empty:
        raise ValueError("No exchange sessions in requested interval")
    fields = {
        k: frame.pivot(index="timestamp", columns="symbol", values=k).reindex(columns=symbols)
        for k in ["open", "high", "low", "close", "volume", "vwap"]
    }
    good, dropped, indexes = [], [], []
    for day, session in schedule.iterrows():
        index = pd.date_range(session.open, session.close, freq="min", inclusive="left")
        missing = fields["open"].reindex(index).isna().sum()
        if missing.any():
            dropped.append({"date": str(day.date()), "missing_minutes": missing.to_dict()})
        else:
            good.append(str(day.date()))
            indexes.append(index)
    if not indexes:
        raise ValueError(f"No complete sessions across all instruments; gaps: {dropped[:5]}")
    index = indexes[0].append(indexes[1:])
    bars = {k: v.reindex(index) for k, v in fields.items()}
    report = {
        "expected_sessions": len(schedule),
        "complete_sessions": len(good),
        "dropped_sessions": dropped,
        "start": start,
        "end": end,
        "policy": "Drop whole shared-portfolio sessions with any missing minute; never fabricate bars",
        "source": meta,
    }
    return bars, report


def benchmark_returns(folder, bars):
    days = bars["close"].index.tz_convert("America/New_York").date
    path = Path(folder) / "benchmark.parquet"
    if path.exists():
        b = pd.read_parquet(path)
        b.index = pd.to_datetime(b.timestamp, utc=True).dt.tz_convert("America/New_York").dt.date
        first, last = days[0], days[-1]
        b = b.loc[first:last]
        r = b.close.pct_change()
        r.iloc[0] = b.close.iloc[0] / b.open.iloc[0] - 1
        if not set(days).issubset(r.index):
            raise ValueError("Benchmark is missing evaluation sessions")
        return r, "SPY dividend/split-adjusted total-return proxy (before investment costs)"
    daily = bars["close"]["SPY"].groupby(days).last()
    r = daily.pct_change()
    r.iloc[0] = daily.iloc[0] / bars["open"]["SPY"].iloc[0] - 1
    return (
        r,
        "SPY PRICE ONLY — dividends/corporate actions unverified; not a total-return comparison",
    )
