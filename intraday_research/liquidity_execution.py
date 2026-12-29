"""Fixed catalogue signals and causal, capacity-limited shared-account simulation."""

import numpy as np
import pandas as pd
from numba import njit

from intraday_research.baseline_execution import signals, weights

BASELINES = {"opening_range", "trend", "vwap_reversion", "relative_value"}
PAIRED = {"relative_value", "cross_section_momentum"}


def session_positions(index):
    days = index.tz_convert("America/New_York").date
    return [g.to_numpy() for _, g in pd.Series(np.arange(len(index)), index=index).groupby(days)]


def directions(bars, family, parameter, plan):
    if family in BASELINES:
        return signals(bars, family, parameter, plan)
    if family not in plan["families"]:
        raise ValueError(f"Unknown family: {family}")
    close = bars["close"]
    result = np.zeros(close.shape)
    arrays = {k: v.to_numpy() for k, v in bars.items()}
    equity_cols = [close.columns.get_loc(s) for s in ("SPY", "QQQ", "IWM")]
    history = []
    for loc in session_positions(close.index):
        p = {k: a[loc] for k, a in arrays.items()}
        o, h, lo, c, v = (p[k] for k in ("open", "high", "low", "close", "volume"))
        n, width = c.shape
        target = np.zeros(width)
        expiry = np.zeros(width, dtype=int)
        broken = np.zeros(width)
        used = np.zeros(width, dtype=bool)
        for m in range(5, n, 5):
            last = c[m - 1]
            if family == "failed_breakout" and m >= int(parameter):
                top, bottom = h[: int(parameter)].max(0), lo[: int(parameter)].min(0)
                midpoint = (top + bottom) / 2
                for j in range(width):
                    if target[j] and (m >= expiry[j] or target[j] * (last[j] - midpoint[j]) >= 0):
                        target[j] = 0
                    if used[j] or m >= 120:
                        continue
                    if broken[j] and bottom[j] <= last[j] <= top[j]:
                        target[j] = -broken[j]
                        expiry[j], used[j] = m + 30, True
                    elif broken[j] == 0:
                        broken[j] = 1 if last[j] > top[j] else -1 if last[j] < bottom[j] else 0
            elif family == "cross_section_momentum" and 60 <= m <= 330 and m % 30 == 0:
                r = last[equity_cols] / o[m - int(parameter), equity_cols] - 1
                ranks = np.argsort(r, kind="stable")
                target[:] = 0
                if r[ranks[-1]] - r[ranks[0]] > 0.001:
                    target[equity_cols[ranks[-1]]] = 1
                    target[equity_cols[ranks[0]]] = -1
            elif family == "late_momentum" and m == n - 30:
                r = c[29, equity_cols] / o[0, equity_cols] - 1
                target[equity_cols] = np.where(abs(r) > parameter, np.sign(r), 0)
            elif family in {"compression_breakout", "volume_shock_reversal"}:
                target[m >= expiry] = 0
                entry = np.zeros(width)
                if family == "compression_breakout" and m >= 60:
                    top, bottom = h[m - 20 : m - 5].max(0), lo[m - 20 : m - 5].min(0)
                    older = h[m - 50 : m - 20].max(0) - lo[m - 50 : m - 20].min(0)
                    narrow = (older > 0) & ((top - bottom) <= parameter * older)
                    entry = np.where(
                        narrow & (last >= top * 1.0005),
                        1,
                        np.where(narrow & (last <= bottom * 0.9995), -1, 0),
                    )
                elif family == "volume_shock_reversal" and m >= 35:
                    previous = v[m - 35 : m - 5].sum(0) / 6
                    shock = (previous > 0) & (v[m - 5 : m].sum(0) >= parameter * previous)
                    r = last / o[m - 5] - 1
                    entry = np.where(shock & (abs(r) >= 0.002), -np.sign(r), 0)
                can_enter = (target == 0) & (entry != 0)
                target[can_enter] = entry[can_enter]
                expiry[can_enter] = m + (30 if family == "compression_breakout" else 15)
            elif family == "same_slot_momentum" and m % 30 == 0:
                target[:] = 0
                if (
                    len(history) >= 5
                    and m + 30 <= n - plan["liquidation_minutes"]
                    and all(m + 30 <= len(day[0]) for day in history[-5:])
                ):
                    r = np.mean([day[1][m + 29] / day[0][m] - 1 for day in history[-5:]], axis=0)
                    target = np.where(abs(r) >= parameter, np.sign(r), 0)
            result[loc[m : m + 5]] = target
        history.append((o, c))
    return pd.DataFrame(result, index=close.index, columns=close.columns)


@njit(cache=True)
def fee_for(delta, price, multiplier):
    size = abs(delta)
    commission = min(max(size * 0.005, 1.0), size * price * 0.01)
    sec = np.ceil(size * price * 0.0000206 * 100) / 100 if delta < 0 else 0.0
    taf = np.ceil(min(size * 0.000195, 9.79) * 100) / 100 if delta < 0 else 0.0
    cat = np.ceil(size * 0.000003 * 100) / 100
    return (commission + sec + taf + cat) * 1.09 * multiplier


@njit(cache=True)
def _execute(
    o,
    h,
    low,
    c,
    volume,
    targets,
    starts,
    ends,
    floors,
    initial,
    gross_limit,
    participation,
    multiplier,
    borrow_rate,
    range_fraction,
    paired,
    available,
):
    n, width = o.shape
    cash = initial
    pos = np.zeros(width)
    goal = np.zeros(width)
    average = np.zeros(width)
    equity = np.empty(n)
    gross = np.empty(n)
    residual = np.zeros(n)
    # Tuple: minute, symbol, delta, price, fee, borrow, impact, old_position, realized, ref.
    records = [(0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)]
    records.pop()
    attempted = 0.0
    filled = 0.0
    partial = 0
    blocked = 0
    superseded = 0.0
    imbalance = 0.0
    for i in range(n):
        value = cash + np.sum(pos * o[i])
        changed = starts[i] or np.any(targets[i] != targets[i - 1])
        if changed:
            sizing_prices = o[i] if starts[i] else c[i - 1]
            sizing_equity = cash + np.sum(pos * sizing_prices)
            for j in range(width):
                if starts[i] or paired or targets[i, j] != targets[i - 1, j]:
                    superseded += abs(goal[j] - pos[j])
                    goal[j] = np.trunc(targets[i, j] * max(sizing_equity, 0.0) / sizing_prices[j])
        caps = np.zeros(width)
        if not starts[i]:
            caps = np.floor(volume[i - 1] * participation)
            caps[~(available[i] & available[i - 1])] = 0
        for phase in range(2):
            wanted = np.zeros(width)
            for j in range(width):
                delta = goal[j] - pos[j]
                if phase == 0 and pos[j] * delta < 0:
                    wanted[j] = np.sign(delta) * min(abs(delta), abs(pos[j]))
                elif (
                    phase == 1
                    and (pos[j] == 0 or goal[j] * pos[j] > 0)
                    and abs(goal[j]) > abs(pos[j])
                ):
                    wanted[j] = delta
            # A pair rotation/reversal must finish reducing old legs before opening new ones.
            if paired and phase == 1:
                reducing = False
                for j in range(width):
                    if pos[j] * (goal[j] - pos[j]) < 0:
                        reducing = True
                if reducing:
                    wanted[:] = 0
            attempted += np.sum(np.abs(wanted))
            quantity = np.minimum(np.abs(wanted), caps) * np.sign(wanted)
            if paired and np.count_nonzero(wanted) > 1:
                fraction = 1.0
                for j in range(width):
                    if wanted[j] != 0:
                        fraction = min(fraction, caps[j] / abs(wanted[j]))
                quantity = np.trunc(wanted * fraction)
                if np.any((wanted != 0) & (quantity == 0)):
                    quantity[:] = 0
            # Gross capacity uses equity, not cash inflated by short proceeds.
            if phase == 1:
                value = cash + np.sum(pos * o[i])
                headroom = max(0.0, gross_limit * value - np.sum(np.abs(pos) * o[i]))
                requested_value = np.sum(np.abs(quantity) * o[i])
                if requested_value > headroom:
                    quantity = np.trunc(quantity * headroom / requested_value)
                if (
                    paired
                    and np.count_nonzero(wanted) > 1
                    and np.any((wanted != 0) & (quantity == 0))
                ):
                    quantity[:] = 0
            for j in range(width):
                q = quantity[j]
                if wanted[j] != 0 and q == 0:
                    blocked += 1
                elif q != 0 and abs(q) < abs(wanted[j]):
                    partial += 1
                if q == 0:
                    continue
                spread = floors[j]
                if not starts[i] and c[i - 1, j] > 0:
                    spread = max(
                        spread, range_fraction * (h[i - 1, j] - low[i - 1, j]) / c[i - 1, j] * 10000
                    )
                price = o[i, j] * (1 + np.sign(q) * spread * multiplier / 10000)
                fee = fee_for(q, price, multiplier)
                covered = min(max(-pos[j], 0.0), max(q, 0.0))
                borrow = covered * price * borrow_rate / 360
                realized = 0.0
                if phase == 0:
                    realized = abs(q) * np.sign(pos[j]) * (price - average[j])
                else:
                    average[j] = (abs(pos[j]) * average[j] + abs(q) * price) / (
                        abs(pos[j]) + abs(q)
                    )
                records.append(
                    (
                        float(i),
                        float(j),
                        q,
                        price,
                        fee,
                        borrow,
                        abs(q) * abs(price - o[i, j]),
                        pos[j],
                        realized,
                        o[i, j],
                    )
                )
                cash -= q * price + fee + borrow
                pos[j] += q
                caps[j] -= abs(q)
                filled += abs(q)
                if pos[j] == 0:
                    average[j] = 0
            if paired and phase == 1 and np.any(pos):
                imbalance = max(imbalance, abs(np.sum(pos * o[i])))
        equity[i] = cash + np.sum(pos * c[i])
        gross[i] = np.sum(np.abs(pos) * c[i]) / max(equity[i], 0.000001)
        if ends[i]:
            residual[i] = np.sum(np.abs(pos) * c[i])
    return (
        equity,
        gross,
        residual,
        records,
        attempted,
        filled,
        partial,
        blocked,
        superseded,
        imbalance,
    )


def simulate_catalogue(bars, direction, plan, scenario="base", paired=False):
    if scenario not in plan["scenarios"]:
        raise ValueError("Unregistered execution scenario")
    index = bars["close"].index
    if not direction.index.equals(index) or not direction.columns.equals(bars["close"].columns):
        raise ValueError("Signals and market data must align exactly")
    if not np.isfinite(direction.to_numpy()).all() or (direction.abs() > 1).any().any():
        raise ValueError("Invalid directions")
    target = weights(direction, plan)
    starts, ends = np.zeros(len(index), dtype=bool), np.zeros(len(index), dtype=bool)
    delay = 3 if scenario == "delay_3min" else plan["latency_minutes"]
    for loc in session_positions(index):
        target.iloc[loc] = target.iloc[loc].shift(delay).fillna(0)
        target.iloc[loc[-plan["liquidation_minutes"] :]] = 0
        starts[loc[0]], ends[loc[-1]] = True, True
    arrays = [
        np.ascontiguousarray(bars[k].to_numpy(dtype=float))
        for k in ("open", "high", "low", "close", "volume")
    ]
    double = scenario == "double_costs_borrow"
    available = bars.get("tradable", pd.DataFrame(True, index=index, columns=target.columns))
    if not available.index.equals(index) or not available.columns.equals(target.columns):
        raise ValueError("Execution availability must align with bars")
    if available.isna().any().any() or not available.isin([True, False]).all().all():
        raise ValueError("Execution availability must be boolean")
    output = _execute(
        *arrays,
        target.to_numpy(),
        starts,
        ends,
        np.array([plan["execution_floor_bps"][s] for s in target.columns]),
        plan["initial_cash"],
        plan["gross_limit"],
        plan["participation"] * (0.5 if scenario == "half_liquidity" else 1),
        2.0 if double else 1.0,
        0.03 if double else 0.0,
        plan["range_cost_fraction"],
        paired,
        available.to_numpy(dtype=np.bool_),
    )
    eq, gross, residual, records, attempted, filled, partial, blocked, superseded, imbalance = (
        output
    )
    orders = pd.DataFrame(
        records,
        columns=[
            "minute",
            "column",
            "delta",
            "price",
            "fee",
            "borrow",
            "impact",
            "position_before",
            "realized",
            "reference",
        ],
    )
    orders["timestamp"] = index.take(orders.minute.astype(int))
    orders["symbol"] = target.columns.take(orders.column.astype(int))
    orders["direction"] = np.where(
        orders.position_before * orders.delta < 0,
        np.sign(orders.position_before),
        np.sign(orders.delta),
    )
    orders["net_realized"] = orders.realized - orders.fee - orders.borrow
    equity = pd.Series(eq, index=index, name="equity")
    eod = equity.iloc[np.flatnonzero(ends)]
    daily = pd.DataFrame({"equity": eod.to_numpy()}, index=index[ends].strftime("%Y-%m-%d"))
    daily["pnl"] = daily.equity.diff().fillna(daily.equity.iloc[0] - plan["initial_cash"])
    daily["return"] = daily.equity.pct_change().fillna(
        daily.equity.iloc[0] / plan["initial_cash"] - 1
    )
    problems = []
    if np.max(residual) > 0:
        problems.append("unflattened_session")
    if np.min(eq) <= 0 or np.max(gross) > 1.001:
        problems.append("account_risk_breach")
    metrics = {
        "net_pnl": float(eq[-1] - plan["initial_cash"]),
        "net_return": float(eq[-1] / plan["initial_cash"] - 1),
        "max_drawdown": float(
            (1 - equity / equity.cummax().clip(lower=plan["initial_cash"])).max()
        ),
        "turnover": float((orders.delta.abs() * orders.price).sum() / plan["initial_cash"]),
        "fees": float(orders.fee.sum()),
        "borrow": float(orders.borrow.sum()),
        "impact": float(orders.impact.sum()),
        "orders": len(orders),
        "sessions": len(daily),
        "max_gross": float(max(gross)),
        "max_residual_notional": float(max(residual)),
        "attempted_shares_including_retries": float(attempted),
        "filled_shares": float(filled),
        "fill_ratio_including_retries": float(filled / attempted) if attempted else None,
        "partial_fill_events": int(partial),
        "blocked_events": int(blocked),
        "superseded_pending_shares": float(superseded),
        "max_pair_dollar_imbalance": float(imbalance),
        "valid": not problems,
        "problems": ",".join(problems),
    }
    return {
        "metrics": metrics,
        "orders": orders,
        "daily": daily,
        "equity": equity,
        "residual": pd.Series(residual, index=index),
        "target": target,
    }
