"""Strategy-factory market panels: saved snapshots to session-aligned bars.

Intraday: any folder tree of `SYMBOL.parquet` minute files in the `market_data` layout.
Sessions are kept only when every symbol has its first minute and at most a small,
reported fraction of missing minutes; gaps are carried as zero-volume valuation marks.
Daily: one dividend-and-split-adjusted daily snapshot (total return) plus one split-only
snapshot (price), kept on sessions where every symbol has a bar.
No downloads, order APIs or reserved-holdout dates are read.
"""

import json
from dataclasses import dataclass
from pathlib import Path

import exchange_calendars as xc
import numpy as np
import pandas as pd

from intraday_research.market_data import validate_frame

TZ = "America/New_York"
FIELDS = ["open", "high", "low", "close", "volume", "vwap"]


@dataclass
class Bars:
    """Bars of one size. Rows are bar starts; `pos` is the bar number within its session."""

    minutes: int
    open: pd.DataFrame
    high: pd.DataFrame
    low: pd.DataFrame
    close: pd.DataFrame
    volume: pd.DataFrame
    vwap: pd.DataFrame
    session: np.ndarray
    code: np.ndarray
    pos: np.ndarray
    last: np.ndarray
    minutes_from_open: np.ndarray


@dataclass
class DailyPanel:
    """Daily bars per session. `open`/`close` include dividends; `price` excludes them."""

    symbols: list
    sessions: pd.DataFrame
    open: pd.DataFrame
    close: pd.DataFrame
    high: pd.DataFrame
    low: pd.DataFrame
    price: pd.DataFrame
    report: dict


@dataclass
class Panel:
    symbols: list
    sessions: pd.DataFrame
    bars: dict
    day_open: pd.DataFrame
    day_close: pd.DataFrame
    report: dict


def read_minutes(folders, symbols, reserved):
    frames = []
    for folder in folders:
        for symbol in symbols:
            for path in sorted(Path(folder).rglob(f"{symbol}.parquet")):
                frames.append(pd.read_parquet(path))
    if not frames:
        raise ValueError(f"No minute files for {symbols} under {folders}")
    frame = pd.concat(frames, ignore_index=True)
    frame["timestamp"] = pd.to_datetime(frame.timestamp, utc=True)
    frame = frame[frame.symbol.isin(symbols)].drop_duplicates(["symbol", "timestamp"])
    clock = frame.timestamp.dt.tz_convert(TZ).dt.strftime("%H:%M")
    frame = frame[(clock >= "09:30") & (clock < "16:00")]
    validate_frame(frame)
    day = frame.timestamp.dt.tz_convert(TZ).dt.date.astype(str)
    if ((day >= reserved[0]) & (day <= reserved[1])).any():
        raise ValueError("Reserved holdout dates are present in the factory inputs")
    return frame


def session_frames(frame, symbols, max_missing):
    """Return complete regular-session minute frames per kept session, plus drop reasons."""
    days = frame.timestamp.dt.tz_convert(TZ).dt.date
    calendar = xc.get_calendar("XNYS", start=str(days.min()), end=str(days.max()))
    schedule = calendar.schedule.loc[str(days.min()) : str(days.max())]
    present = set(days.astype(str))
    fields = {
        k: frame.pivot(index="timestamp", columns="symbol", values=k).reindex(columns=symbols)
        for k in FIELDS
    }
    kept, dropped = {}, []
    for day, row in schedule.iterrows():
        name = str(day.date())
        if name not in present:
            continue
        index = pd.date_range(row.open, row.close, freq="min", inclusive="left")
        got = {k: v.reindex(index) for k, v in fields.items()}
        missing = got["close"].isna().mean()
        if got["open"].iloc[0].isna().any() or (missing > max_missing).any():
            dropped.append({"date": name, "missing_fraction": missing.round(4).to_dict()})
            continue
        close = got["close"].ffill()
        for k in ["open", "high", "low"]:
            got[k] = got[k].fillna(close)
        got["close"] = close
        got["vwap"] = got["vwap"].fillna(close)
        got["volume"] = got["volume"].fillna(0)
        kept[name] = got
    return kept, dropped


def resample(kept, minutes, symbols):
    parts = {k: [] for k in FIELDS}
    for got in kept.values():
        index = got["close"].index
        start = index[0]
        step = pd.Timedelta(f"{minutes}min")
        bucket = start + ((index - start) // step) * step
        g = {k: v.groupby(bucket) for k, v in got.items()}
        parts["open"].append(g["open"].first())
        parts["high"].append(g["high"].max())
        parts["low"].append(g["low"].min())
        parts["close"].append(g["close"].last())
        vol = g["volume"].sum()
        notional = (got["vwap"] * got["volume"]).groupby(bucket).sum()
        parts["volume"].append(vol)
        parts["vwap"].append((notional / vol.where(vol > 0)).fillna(g["close"].last()))
    data = {k: pd.concat(v).reindex(columns=symbols) for k, v in parts.items()}
    for v in data.values():
        v.index = v.index.tz_convert(TZ)
    index = data["close"].index
    session = np.asarray(index.date.astype(str))
    code = pd.factorize(session)[0]
    pos = pd.Series(np.ones(len(index), int)).groupby(code).cumsum().to_numpy() - 1
    last = np.r_[code[1:] != code[:-1], True]
    first_ts = pd.Series(index).groupby(code).transform("first")
    from_open = ((pd.Series(index) - first_ts).dt.total_seconds() // 60).to_numpy().astype(int)
    return Bars(minutes, **data, session=session, code=code, pos=pos, last=last,
                minutes_from_open=from_open)  # fmt: skip


def label_sessions(names, splits, present, gap_days=7):
    """Label kept sessions by block and split.

    Blocks follow the downloaded snapshots in `present` (every date with data), so a session
    dropped for missing minutes never splits a block; snapshots over 130 sessions use quarters.
    """
    days = pd.Series(sorted(present))
    gaps = pd.to_datetime(days).diff().dt.days.fillna(0) > gap_days
    snapshot = pd.DataFrame({"segment": gaps.cumsum().to_numpy()}, index=days)
    snapshot["size"] = snapshot.groupby("segment").segment.transform("count")
    span = days.groupby(snapshot.segment.to_numpy()).agg(["first", "last"])
    rows = pd.DataFrame({"date": names}).join(snapshot, on="date")
    segment = rows.segment.to_numpy()
    first, last = span.loc[segment, "first"].str[:7], span.loc[segment, "last"].str[:7]
    rows["block"] = (first + ".." + last).to_numpy()
    year = rows.date.str[:4]
    quarter = ((rows.date.str[5:7].astype(int) - 1) // 3 + 1).astype(str)
    long_run = rows["size"] > 130
    rows.loc[long_run, "block"] = year + "Q" + quarter
    rows["split"] = "in_sample"
    for name, (start, end) in splits.items():
        rows.loc[(rows.date >= start) & (rows.date <= end), "split"] = name
    if (rows.date > max(end for _, end in splits.values())).any():
        raise ValueError("Sessions after the last configured window are not allowed")
    rows["consecutive"] = calendar_consecutive(names) & np.r_[False, segment[1:] == segment[:-1]]
    return rows.drop(columns="size").set_index("date")


def calendar_consecutive(names):
    calendar = xc.get_calendar("XNYS", start=names[0], end=names[-1])
    sessions = [str(d.date()) for d in calendar.sessions_in_range(names[0], names[-1])]
    order = {d: i for i, d in enumerate(sessions)}
    idx = np.array([order[d] for d in names])
    return np.r_[False, np.diff(idx) == 1]


def load_panel(plan):
    symbols = plan["symbols"]
    frame = read_minutes(plan["data"], symbols, plan["reserved_holdout"])
    kept, dropped = session_frames(frame, symbols, plan["max_missing_minutes"])
    names = sorted(kept)
    present = frame.timestamp.dt.tz_convert(TZ).dt.date.astype(str).unique()
    sessions = label_sessions(names, plan["splits"], present)
    bars = {m: resample(kept, m, symbols) for m in plan["bar_minutes"]}
    day_open = pd.DataFrame({d: kept[d]["open"].iloc[0] for d in names}).T
    day_close = pd.DataFrame({d: kept[d]["close"].iloc[-1] for d in names}).T
    report = {
        "sessions": len(names),
        "dropped_sessions": dropped,
        "first": names[0],
        "last": names[-1],
        "by_split": sessions.split.value_counts().to_dict(),
        "blocks": sessions.groupby("block", sort=False).size().to_dict(),
        "policy": "Keep sessions with every first minute and <= max_missing_minutes missing; "
        "gaps carry the last close as a zero-volume mark",
    }
    return Panel(symbols, sessions, bars, day_open, day_close, report)


def read_daily(folder, symbols, adjustment, reserved):
    """One daily snapshot as session x symbol frames; the manifest must match `adjustment`.

    `reserved` is the holdout to refuse; only the registered holdout evaluation passes None.
    """
    manifest = json.loads((Path(folder) / "manifest.json").read_text())
    if manifest.get("timeframe") != "1Day" or manifest.get("adjustment") != adjustment:
        raise ValueError(f"{folder} must be a 1Day snapshot with adjustment={adjustment}")
    frames = [pd.read_parquet(Path(folder) / f"{s}.parquet") for s in symbols]
    frame = pd.concat(frames, ignore_index=True)
    frame["timestamp"] = pd.to_datetime(frame.timestamp, utc=True)
    validate_frame(frame)
    frame["date"] = frame.timestamp.dt.tz_convert(TZ).dt.date.astype(str)
    if reserved and ((frame.date >= reserved[0]) & (frame.date <= reserved[1])).any():
        raise ValueError("Reserved holdout dates are present in the factory inputs")
    return {k: frame.pivot(index="date", columns="symbol", values=k).reindex(columns=symbols)
            for k in ["open", "high", "low", "close"]}  # fmt: skip


def load_daily_panel(plan):
    symbols, data = plan["symbols"], plan["data"]
    total = read_daily(data["total_return"], symbols, "all", plan["reserved_holdout"])
    price = read_daily(data["price"], symbols, "split", plan["reserved_holdout"])["close"]
    present = sorted(set(total["close"].index) | set(price.index))
    full = total["close"].notna().all(axis=1) & price.reindex(total["close"].index).notna().all(
        axis=1)  # fmt: skip
    names = sorted(full.index[full])
    calendar = xc.get_calendar("XNYS", start=present[0], end=present[-1])
    off = sorted(set(names) - {str(d.date()) for d in calendar.sessions_in_range(
        present[0], present[-1])})  # fmt: skip
    if off:
        raise ValueError(f"Daily bars on non-sessions: {off[:5]}")
    sessions = label_sessions(names, plan["splits"], present)
    frames = {k: v.loc[names] for k, v in total.items()}
    report = {
        "sessions": len(names),
        "dropped_sessions": sorted(set(present) - set(names)),
        "first": names[0],
        "last": names[-1],
        "by_split": sessions.split.value_counts().to_dict(),
        "blocks": sessions.groupby("block", sort=False).size().to_dict(),
        "policy": "Keep sessions where every symbol has a total-return and a price bar",
    }
    return DailyPanel(symbols, sessions, frames["open"], frames["close"], frames["high"],
                      frames["low"], price.loc[names], report)  # fmt: skip
