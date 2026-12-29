"""Fixed SPY gap rule and narrowly authorized retrospective research scopes."""

import exchange_calendars as xc
import numpy as np
import pandas as pd

PILOT_DATES = ["2025-01-06", "2025-01-07", "2025-01-08"]
CONTEXT_DATE = "2025-01-03"
FAMILY = "overnight_gap_reversal"


def validate_gap_replay(policy):
    replay = policy.get("gap_replay", {})
    status = replay.get("corporate_action_status", {})
    pilot_scope = (
        policy.get("stage") == "pilot_only"
        and policy.get("evaluation") == []
        and policy.get("prior_comparison_floor", 0) >= 221
        and replay.get("basis") == "retrospective_mechanics_only"
        and replay.get("authorized_on") == "2026-09-15"
        and set(status) == {CONTEXT_DATE, *PILOT_DATES}
    )
    development_scope = False
    if policy.get("stage") == "bounded_development":
        sessions = xc.get_calendar("XNYS", start="2025-01-01", end="2025-12-31").sessions
        development_scope = (
            len(policy.get("evaluation", [])) == 1
            and policy["evaluation"][0].get("start") == "2025-01-01"
            and policy["evaluation"][0].get("end") == "2025-12-31"
            and policy.get("prior_comparison_floor", 0) >= 222
            and replay.get("basis") == "retrospective_exploratory_development"
            and replay.get("authorized_on") == "2026-09-16"
            and set(status) == set(sessions.strftime("%Y-%m-%d"))
            and policy.get("selector")
            == {
                "lookback_sessions": 5,
                "minimum_median_dollar_volume": 100000000,
                "maximum_selected_symbols": 2,
            }
        )
    if (
        not (pilot_scope or development_scope)
        or policy.get("pilot_dates") != PILOT_DATES
        or policy["pilot"]["start"] != CONTEXT_DATE
        or policy["pilot"]["end"] != PILOT_DATES[-1]
        or policy.get("templates") != {FAMILY: [30]}
        or policy["universes"]["liquid_etfs"]["symbols"] != ["SPY"]
        or policy.get("execution_floor_bps", {}).get("SPY") != 1.2
        or policy.get("total_variant_budget") != 1
        or not replay.get("evidence")
        or any(s not in {"clear", "excluded", "unverified"} for s in status.values())
    ):
        raise ValueError("Gap replay requires an authorized fixed retrospective research policy")


def overnight_gap_directions(bars, parameter, corporate_action_status):
    if parameter != 30 or list(bars["close"].columns) != ["SPY"]:
        raise ValueError("Gap rule supports only SPY and exit minute 30")
    index = bars["close"].index
    if index.tz is None or not index.is_unique or not index.is_monotonic_increasing:
        raise ValueError("Gap rule requires unique ordered timezone-aware minutes")
    result = pd.DataFrame(0.0, index=index, columns=["SPY"])
    if index.empty:
        return result
    days = index.tz_convert("America/New_York").strftime("%Y-%m-%d")
    calendar = xc.get_calendar(
        "XNYS", start=pd.Timestamp(days[0]) - pd.Timedelta(days=14), end=days[-1]
    )
    observed = bars.get("observed", bars["close"].notna()).eq(True)
    for day in days.unique():
        session = pd.Timestamp(day)
        if not calendar.is_session(session):
            continue
        previous = calendar.previous_session(session)
        if any(
            corporate_action_status.get(str(d.date())) != "clear"
            or calendar.session_close(d) - calendar.session_open(d) != pd.Timedelta(minutes=390)
            for d in [previous, session]
        ):
            continue
        opening = calendar.session_open(session)
        prior_minutes = pd.date_range(
            calendar.session_open(previous),
            calendar.session_close(previous),
            freq="min",
            inclusive="left",
        )
        formation = pd.date_range(opening, periods=5, freq="min")
        if not prior_minutes.isin(index).all() or not formation.isin(index).all():
            continue
        if not observed.loc[formation, "SPY"].all() or not observed.loc[prior_minutes[-1], "SPY"]:
            continue
        current_open = bars["open"].loc[opening, "SPY"]
        previous_close = bars["close"].loc[prior_minutes[-1], "SPY"]
        if (
            not np.isfinite([current_open, previous_close]).all()
            or min(current_open, previous_close) <= 0
        ):
            continue
        holding = (index >= opening + pd.Timedelta(minutes=5)) & (
            index < opening + pd.Timedelta(minutes=30)
        )
        result.loc[holding, "SPY"] = -np.sign(current_open / previous_close - 1)
    return result
