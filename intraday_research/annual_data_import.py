"""Verify bounded daily connector exports and assemble a reusable annual ETF snapshot."""

import argparse
import json
from pathlib import Path

import pandas as pd

from intraday_research.market_data import digest, normalize, validate_frame, write_json


def assemble(folder, symbols=None):
    folder = Path(folder)
    symbols = ["SPY", "QQQ", "IWM", "TLT", "GLD"] if symbols is None else symbols
    if (
        not symbols
        or len(set(symbols)) != len(symbols)
        or any(not isinstance(s, str) or not s.isalnum() or not s.isupper() for s in symbols)
    ):
        raise ValueError("Expected unique uppercase stock symbols")
    if (folder / "manifest.json").exists():
        raise ValueError("Snapshot already finalized; do not overwrite results")
    jobs = json.loads((folder / "requests.json").read_text())
    frames, checksums, missing = [], {}, []
    for job in jobs:
        path = folder / (job["key"] + ".json")
        if not "2025-01-01" <= job["key"] <= "2025-12-31":
            raise ValueError("This acquisition is restricted to the registered 2025 year")
        if not path.exists():
            missing.append(job["key"])
            continue
        body = json.loads(path.read_text())
        request = body["request"]
        if request["feed"] != "sip" or request["timeframe"] != "1Min":
            raise ValueError(f"Wrong feed/timeframe: {path}")
        for field in ["start", "end"]:
            if pd.Timestamp(request[field]) != pd.Timestamp(job[field]):
                raise ValueError(f"Wrong bounds: {path}")
        if set(body["bars"]) != set(symbols) or set(request["symbols"]) != set(symbols):
            raise ValueError(f"Missing symbols: {path}")
        count = sum(len(rows) for rows in body["bars"].values())
        if count >= request["limit"] or count != body["counts"]["records"]:
            raise ValueError(f"Truncated or inconsistent response: {path}")
        for symbol, rows in body["bars"].items():
            records = [
                r
                if isinstance(r, dict)
                else dict(zip(["timestamp", "open", "high", "low", "close", "volume", "vwap"], r))
                for r in rows
            ]
            frame = normalize(records, symbol)
            if (frame.timestamp < pd.Timestamp(job["start"])).any() or (
                frame.timestamp > pd.Timestamp(job["end"])
            ).any():
                raise ValueError(f"Out-of-bounds data: {path}")
            frame = frame[frame.timestamp < pd.Timestamp(job["end"])]
            validate_frame(frame)
            frames.append(frame)
        checksums[path.name] = digest(path)
    if not frames:
        raise ValueError("No available sessions")
    frame = pd.concat(frames, ignore_index=True)
    validate_frame(frame)
    for symbol in symbols:
        frame[frame.symbol == symbol].sort_values("timestamp").to_parquet(
            folder / f"{symbol}.parquet", index=False
        )
    write_json(
        folder / "manifest.json",
        {
            "source": "Connected Alpaca one-minute SIP daily exports",
            "symbols": symbols,
            "start": "2025-01-01",
            "end": "2025-12-31",
            "adjustment": "Connector default; not independently verified",
            "files": {p.name: digest(p) for p in folder.glob("*.parquet")},
            "raw_checksums": checksums,
            "missing_download_sessions": missing,
            "request_manifest_sha256": digest(folder / "requests.json"),
            "acquisition_errors": sorted(p.name for p in folder.glob("error-*.json")),
        },
    )
    return {
        "rows": len(frame),
        "downloaded_sessions": len(checksums),
        "missing_download_sessions": missing,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--symbols", nargs="+")
    args = parser.parse_args()
    print(assemble(args.folder, args.symbols))
