"""Session-local signals and shared-capital VectorBT execution."""

import numpy as np
import pandas as pd
import vectorbt as vbt
from numba import njit
from vectorbt.portfolio import nb
from vectorbt.portfolio.enums import Direction, SizeType


def signals(bars, family, parameter, config):
    """Each row is a target direction known at that minute's OPEN, never its close."""
    index, columns = bars["close"].index, bars["close"].columns
    result = pd.DataFrame(0.0, index=index, columns=columns)
    output = result.to_numpy()
    dates = index.tz_convert("America/New_York").date
    step = config["bar_minutes"]
    for _, loc in pd.Series(np.arange(len(index)), index=index).groupby(dates):
        positions = loc.to_numpy()
        p = {name: data.iloc[positions] for name, data in bars.items()}
        target = np.zeros(len(columns))
        opening = p["open"].iloc[0]
        cumulative_volume = p["volume"].cumsum()
        cumulative_vwap = (p["vwap"] * p["volume"]).cumsum() / cumulative_volume
        for minute in range(step, len(positions), step):
            if minute > 0:
                last = p["close"].iloc[minute - 1]
                if family == "opening_range" and minute >= int(parameter):
                    hi = p["high"].iloc[: int(parameter)].max()
                    lo = p["low"].iloc[: int(parameter)].min()
                    target = np.where(last > hi, 1, np.where(last < lo, -1, target))
                elif family == "trend" and minute >= int(parameter) * step:
                    history = p["close"].iloc[step - 1 : minute : step].tail(int(parameter))
                    target = np.sign(last - history.mean()).to_numpy()
                elif family == "vwap_reversion":
                    dev = last / cumulative_vwap.iloc[minute - 1] - 1
                    target = np.where(abs(dev) > parameter, -np.sign(dev), 0)
                elif family == "relative_value":
                    target = np.zeros(len(columns))
                    a, b = columns.get_loc("SPY"), columns.get_loc("QQQ")
                    spread = (last / opening - 1).iloc[a] - (last / opening - 1).iloc[b]
                    if abs(spread) > parameter:
                        target[a], target[b] = -np.sign(spread), np.sign(spread)
            output[positions[minute : minute + step]] = target
        output[positions[-1]] = 0  # Scheduled exit at final minute OPEN, including early closes.
    return result


def weights(directions, config):
    out = directions * config["per_symbol_limit"]
    gross = out.abs().sum(axis=1)
    return out.mul(
        np.minimum(1, config["gross_limit"] / gross.replace(0, np.nan)).fillna(1), axis=0
    )


@njit(cache=True)
def prepare(c, targets, opens):
    for col in range(c.from_col, c.to_col):
        c.last_val_price[col] = opens[c.i, col]
    order_values = np.empty(c.group_len)
    nb.sort_call_seq_nb(
        c, targets, np.asarray(SizeType.TargetPercent), np.asarray(Direction.Both), order_values
    )
    return ()


@njit(cache=True)
def execute(
    c, targets, opens, per_share, minimum, tax, other, slippage, gross_limit, charged, borrow_rate
):
    w = targets[c.i, c.col]
    price = opens[c.i, c.col]
    gross_other = 0.0
    for col in range(c.from_col, c.to_col):
        if col != c.col:
            gross_other += abs(c.last_position[col] * opens[c.i, col])
    capacity = max(0.0, (gross_limit * c.value_now - gross_other) / price)
    desired = np.trunc(w * c.value_now / price)
    desired = np.sign(desired) * min(abs(desired), np.floor(capacity))
    changed = c.i == 0 or w != targets[c.i - 1, c.col]
    over_limit = abs(c.position_now) > capacity + 1
    # No continuous tiny rebalancing. Rebalance on signal changes or a risk reduction.
    if not changed and not over_limit:
        return nb.NoOrder
    delta = desired - c.position_now
    if abs(delta) < 1:
        return nb.NoOrder
    fee = max(abs(delta) * per_share, minimum) * (1 + tax) + abs(delta) * other
    # Conservative scenario: one whole day of borrow on every share covered, even intraday.
    # Settling in the covering order also reduces subsequent buying power.
    covered = min(max(0.0, -c.position_now), max(0.0, delta))
    borrow = covered * price * borrow_rate / 360
    fee += borrow
    charged[c.i, c.col] = borrow
    return nb.order_nb(
        size=delta,
        price=price,
        fixed_fees=fee,
        slippage=slippage,
        direction=Direction.Both,
        allow_partial=False,
        raise_reject=True,
    )


def simulate(bars, target, config, cost_multiplier=1.0, delay_minutes=0):
    days = bars["close"].index.tz_convert("America/New_York").date
    if delay_minutes:
        target = target.groupby(days).shift(delay_minutes).fillna(0)
        target.loc[target.groupby(days).tail(1).index] = 0
    opens = np.ascontiguousarray(bars["open"].to_numpy())
    target_array = np.ascontiguousarray(target.to_numpy())
    charged = np.zeros_like(target_array)
    pf = vbt.Portfolio.from_order_func(
        bars["close"],
        execute,
        target_array,
        opens,
        config["commission_per_share"] * cost_multiplier,
        config["minimum_commission"] * cost_multiplier,
        config["service_tax_rate"],
        config["other_fees_per_share"] * cost_multiplier,
        config["execution_bps_per_side"] / 10000 * cost_multiplier,
        config["gross_limit"],
        charged,
        config["annual_short_borrow_rate"] * cost_multiplier,
        pre_segment_func_nb=prepare,
        pre_segment_args=(target_array, opens),
        init_cash=config["initial_cash"],
        cash_sharing=True,
        group_by=True,
        update_value=True,
        freq="1min",
        max_logs=0,
    )
    assets = pf.assets()
    if assets.groupby(days).last().abs().to_numpy().max() > 1e-8:
        raise ValueError("A session failed to flatten; backtest invalid")
    equity = pf.value()
    daily = equity.groupby(days).last().pct_change()
    daily.iloc[0] = equity.groupby(days).last().iloc[0] / config["initial_cash"] - 1
    gross = (assets.abs() * bars["close"]).sum(axis=1) / equity
    if (equity <= 0).any() or gross.max() > 1.001:
        raise ValueError("Portfolio exceeded 1x gross exposure or exhausted equity")
    orders = pf.orders.records_readable.copy()
    turnover = float((orders["Size"] * orders["Price"]).sum() / config["initial_cash"])
    return {
        "daily": daily,
        "equity": equity,
        "orders": orders,
        "trades": pf.trades.records_readable,
        "logs": pf.logs.records_readable,
        "fees": float(orders["Fees"].sum() - charged.sum()),
        "borrow": float(charged.sum()),
        "max_gross": float(gross.max()),
        "turnover": turnover,
    }


def metrics(run, initial_cash):
    r, equity = run["daily"], run["equity"]
    total = float(equity.iloc[-1] / initial_cash - 1)
    peak = equity.cummax().clip(lower=initial_cash)
    volatility = float(r.std(ddof=1)) if len(r) > 1 else 0.0
    sharpe = float(r.mean() / volatility * np.sqrt(252)) if volatility > 0 else None
    # Suppress annualized claims on short setup samples.
    return {
        "net_return": total,
        "annualized_return": (1 + total) ** (252 / len(r)) - 1 if len(r) >= 252 else None,
        "daily_sharpe": sharpe if len(r) >= 60 else None,
        "max_drawdown": float((1 - equity / peak).max()),
        "sessions": len(r),
        "orders": len(run["orders"]),
        "fees": run["fees"],
        "borrow": run["borrow"],
        "turnover": run["turnover"],
        "max_gross": run["max_gross"],
    }
