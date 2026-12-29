"""Registered event rules; directions are known at the decision minute's open."""

import numpy as np
import pandas as pd

from intraday_research.liquidity_execution import session_positions

EVENT_TEMPLATES = {
    "auction_concession_reversal": [5, 10],
    "cpi_opening_continuation": [15, 30],
    "eia_closing_continuation": [30],
}


def validate_events(events, holdout_start):
    seen = set()
    for event in events:
        day = pd.Timestamp(event["date"])
        key = (event["kind"], event["date"])
        if (
            key in seen
            or event["kind"] not in {"auction", "cpi", "eia"}
            or day.strftime("%Y-%m-%d") != event["date"]
            or day >= pd.Timestamp(holdout_start)
            or event.get("verified") is not True
            or not event.get("source")
        ):
            raise ValueError("Duplicate, unverified or out-of-bounds event")
        stamp = pd.Timestamp(f"{event['date']} {event['time']}", tz="America/New_York")
        if stamp.strftime("%H:%M") != event["time"]:
            raise ValueError("Event times must be exact HH:MM New York times")
        if event["kind"] == "cpi" and event["time"] != "08:30":
            raise ValueError("CPI rule requires a verified 08:30 release")
        if event["kind"] == "auction" and (
            event.get("term_years") not in {20, 30} or pd.Timestamp(event["announced"]) >= day
        ):
            raise ValueError("Auction must be an eligible bond announced before the session")
        seen.add(key)


def event_directions(bars, family, parameter, events, plan):
    if family not in EVENT_TEMPLATES or parameter not in EVENT_TEMPLATES[family]:
        raise ValueError("Unknown event family or parameter")
    index = bars["close"].index
    result = bars["close"] * 0.0
    kind = {
        "auction_concession_reversal": "auction",
        "cpi_opening_continuation": "cpi",
        "eia_closing_continuation": "eia",
    }[family]
    symbol = result.columns.get_loc("USO" if kind == "eia" else "TLT")
    calendar = {e["date"]: e for e in events if e["kind"] == kind}
    for loc in session_positions(index):
        times = index[loc]
        day = times[0].tz_convert("America/New_York").strftime("%Y-%m-%d")
        event = calendar.get(day)
        if event is None:
            continue
        if not times.equals(pd.date_range(times[0], periods=len(times), freq="min")):
            raise ValueError("Event signals require complete contiguous minute sessions")
        close = bars["close"].iloc[loc, symbol].to_numpy()
        opens = bars["open"].iloc[loc, symbol].to_numpy()
        seen = (
            bars["observed"].iloc[loc, symbol].to_numpy(dtype=bool)
            if "observed" in bars
            else np.ones(len(loc), dtype=bool)
        )
        liquidation = len(loc) - plan["liquidation_minutes"]
        if kind == "eia":
            if times[0].tz_convert("America/New_York").weekday() != 2 or event["time"] != "10:30":
                continue
            if len(loc) != 390 or not seen[60:90].all():
                continue
            move = close[89] / opens[60] - 1
            result.iloc[loc[360:liquidation], symbol] = np.sign(move)
            continue
        if kind == "cpi":
            entry, exit_at = int(parameter), min(120, liquidation)
            if entry >= exit_at or not seen[:entry].all():
                continue
            move = close[entry - 1] / opens[0] - 1
            if abs(move) >= 0.001:
                result.iloc[loc[entry:exit_at], symbol] = np.sign(move)
            continue
        auction = pd.Timestamp(f"{day} {event['time']}", tz="America/New_York")
        minute = int((auction - times[0]).total_seconds() / 60)
        if minute < 60 or minute + 65 >= liquidation:
            continue
        # Round upward to a completed five-minute decision, relative to session open.
        entry = ((minute + int(parameter) + 4) // 5) * 5
        exit_at = ((minute + 60 + 4) // 5) * 5
        if not seen[minute - 60 : entry].all():
            continue
        reference = opens[minute - 60]
        concession = close[minute - 1] / reference - 1
        if concession > -0.001 or close[entry - 1] >= reference:
            continue
        for decision in range(entry + 5, exit_at, 5):
            if seen[decision - 1] and close[decision - 1] >= reference:
                exit_at = decision
                break
        result.iloc[loc[entry:exit_at], symbol] = 1.0
    return result
