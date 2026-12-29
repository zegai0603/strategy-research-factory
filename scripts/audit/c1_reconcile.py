"""Check 1, part B: recompute sampled trades from raw data without the engine.

Imports nothing from stock_events*. Reads the trade logs written by c1_log.py, Alpaca raw
bars, splits and cash dividends (fetched here, cached under runs/audit/c1/alpaca/), the bar
files as stored, and SPY's dates for the session calendar. For 20 base and 10 delay trades of
round 3b H1 and round 5 P2 (seed 3) it recomputes the fill prices, the exit, the
split-and-dividend-adjusted return and the costs, and rebuilds H1's daily base account from
its trade log."""

import json
from itertools import pairwise
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from intraday_research.market_data import get_pages, load_keys

C1 = Path("runs/audit/c1")
CACHE = C1 / "alpaca"
CACHE.mkdir(parents=True, exist_ok=True)
SPY = pd.read_parquet("data/daily-2016-2025/SPY.parquet")
CAL = list(SPY.timestamp.dt.tz_convert("America/New_York").dt.date.astype(str))
NIGHTS = dict(zip(CAL[1:], (pd.to_datetime(CAL[1:]) - pd.to_datetime(CAL[:-1])).days))
session = requests.Session()
session.headers.update(load_keys())


def fetch(kind, symbol, lo, hi, asof):
    path = CACHE / f"{kind}-{symbol}-{lo}-{hi}-{asof}.json"
    if path.exists():
        return json.loads(path.read_text())
    if kind == "bars":
        params = {
            "symbols": symbol,
            "timeframe": "1Day",
            "adjustment": "raw",
            "feed": "sip",
            "start": lo + "T00:00:00Z",
            "end": hi + "T23:59:59Z",
            "limit": 10000,
        }
        if asof:
            params["asof"] = asof
        rows = [
            b
            for page in get_pages(session, "/v2/stocks/bars", params, "bars")
            for b in page.get(symbol, [])
        ]
    else:
        params = {
            "symbols": symbol,
            "types": "cash_dividend,forward_split,reverse_split",
            "start": lo,
            "end": hi,
            "limit": 1000,
        }
        rows = []
        for page in get_pages(session, "/v1/corporate-actions", params, "corporate_actions"):
            for k, v in page.items():
                rows += [{**x, "type": k} for x in v]
    path.write_text(json.dumps(rows))
    return rows


def raw_bars(symbol, lo, hi, asof):
    b = pd.DataFrame(fetch("bars", symbol, lo, hi, asof))
    if b.empty:
        return b
    b["date"] = pd.to_datetime(b.t, utc=True).dt.tz_convert("America/New_York").dt.date.astype(str)
    return b.set_index("date")


def actions(symbol, lo, hi):
    a = pd.DataFrame(fetch("actions", symbol, lo, hi, None))
    return a if not a.empty else pd.DataFrame(columns=["type", "ex_date"])


def price_at(b, day, field):
    """The field on `day`, or the last close before it when the stock has no bar that day."""
    if day in b.index and np.isfinite(b.loc[day, field]):
        return float(b.loc[day, field]), day
    before = b[b.index < day]
    return float(before.c.iloc[-1]), before.index[-1]


def adj_ratio(b, acts, e_day, x_day, field_e, field_x):
    """Raw price ratio, net of splits, times the dividend factor, between two fills."""
    pe, _ = price_at(b, e_day, field_e)
    px, _ = price_at(b, x_day, field_x)
    split = div = 1.0
    notes = []
    for a in acts.itertuples():
        if not (e_day < a.ex_date <= x_day):
            continue
        if a.type in ("forward_splits", "reverse_splits"):
            split *= float(a.old_rate) / float(a.new_rate)
            notes.append(f"split {a.old_rate}:{a.new_rate} {a.ex_date}")
        elif a.type == "cash_dividends":
            prev = b[b.index < a.ex_date].c.iloc[-1]
            div *= 1 / (1 - float(a.rate) / prev)
            notes.append(f"div {a.rate} {a.ex_date}")
    return px / pe / split * div, pe, px, notes


def recheck(name, sc, trades, meta, symbol_of, asof, file_bars, slip_of, borrow_rate):
    days = meta["days"]
    hold = meta["rule"]["positions"]["hold_sessions"]
    done = trades[(trades.exit_d >= 0) & (trades.entry_d >= meta["i0"])]
    pick = done.iloc[
        np.random.default_rng(3).choice(len(done), 20 if sc == "base" else 10, replace=False)
    ]
    marks = pd.read_parquet(C1 / f"{name}-{sc}-marks.parquet")
    rows = []
    for t in pick.itertuples():
        sym = symbol_of(t.security)
        lo = CAL[max(CAL.index(t.entry_day) - 70, 0)]
        hi = t.exit_day
        b = raw_bars(sym, lo, hi, asof)
        acts = actions(
            sym, lo, str((pd.Timestamp(hi) + pd.Timedelta(days=60)).date())
        )  # Alpaca filters by process (payable) date, not ex-date
        fe = "c" if sc == "base" else "o"
        fx = "c" if (sc == "base" or t.why == "delisted") else "o"
        ratio, pe, px, notes = adj_ratio(b, acts, t.entry_day, t.exit_day, fe, fx)
        eng = t.exit_value / t.entry_value
        f = file_bars[file_bars.symbol == sym].set_index("date")
        file_px = f["close" if sc == "base" else "open"].get(t.entry_day, np.nan)
        # Adjusted prices are stored to the cent (a tenth of a cent under $10): bound the
        # rounding error of the engine's two prices.
        bound = sum((0.0005 if p < 10 else 0.005) / abs(p) for p in (t.entry_price, t.exit_price))
        row = {
            "security": t.security,
            "side": t.side,
            "entry": t.entry_day,
            "exit": t.exit_day,
            "sessions_held": CAL.index(t.exit_day) - CAL.index(t.entry_day),
            "hold_rule": hold,
            "why": t.why,
            "raw_entry": pe,
            "raw_exit": px,
            "corporate_actions": "; ".join(notes),
            "engine_fill": t.entry_price,
            "file_fill": float(file_px),
            "fill_diff_bp": (t.entry_price / file_px - 1) * 1e4,
            "engine_return_bp": (eng - 1) * 1e4,
            "raw_return_bp": (ratio - 1) * 1e4,
            "return_diff_bp": (eng - ratio) * 1e4,
            "rounding_bound_bp": bound * 1e4,
            "size_check_bp": (abs(t.entry_value) / (0.05 * t.entry_equity) - 1) * 1e4,
        }
        # Costs from independent inputs: own slippage, own exit value, own borrow path.
        s_in, s_out = slip_of(t, f, sc)
        delisted = t.why == "delisted"  # closed at the last close with no trade cost (base)
        v0 = t.entry_value
        v1 = v0 * ratio
        fee = 0.3e-4
        cost = abs(v0) * s_in + (abs(v0) * fee if v0 < 0 else 0)
        eng_cost = abs(v0) * s_in_engine(t, "entry", sc, slip_of) + (abs(v0) * fee if v0 < 0 else 0)
        if not delisted:
            cost += abs(v1) * s_out + (v1 * fee if v1 > 0 else 0)
            eng_cost += abs(t.exit_value) * s_in_engine(t, "exit", sc, slip_of) + (
                t.exit_value * fee if t.exit_value > 0 else 0
            )
        row.update(
            {
                "slip_entry_bp": s_in * 1e4,
                "slip_exit_bp": s_out * 1e4,
                "cost_indep": cost,
                "cost_engine": eng_cost,
                "cost_diff_bp_of_position": (eng_cost - cost) / abs(v0) * 1e4,
            }
        )
        if v0 < 0 and sc == "base":
            m = (
                marks[
                    (marks.security == t.security) & (marks.d > t.entry_d) & (marks.d <= t.exit_d)
                ]
                .groupby("d")
                .value.last()
            )
            eng_b = sum(borrow_rate / 360 * NIGHTS[days[d]] * -v for d, v in m.items())
            ind_b = 0.0
            for k in range(CAL.index(t.entry_day) + 1, CAL.index(t.exit_day) + 1):
                r_k, *_ = adj_ratio(b, acts, t.entry_day, CAL[k], "c", "c")
                ind_b += borrow_rate / 360 * NIGHTS[CAL[k]] * -v0 * r_k
            row.update(
                {
                    "borrow_engine": eng_b,
                    "borrow_indep": ind_b,
                    "borrow_diff_bp_of_position": (eng_b - ind_b) / abs(v0) * 1e4,
                }
            )
        rows.append(row)
    return pd.DataFrame(rows)


def s_in_engine(t, which, sc, slip_of):
    """The slippage the engine charged: logged for round 5, the registered constant for 3b."""
    col = f"{which}_slip"
    return getattr(t, col) if hasattr(t, col) else slip_of.const[sc]


def h1_slip(t, f, sc):
    return h1_slip.const[sc], h1_slip.const[sc]


h1_slip.const = {"base": 2e-4, "delay": 2e-4}


def half_spread(f, day):
    """Abdi-Ranaldo half-spread over the 60 calendar sessions through `day` (at least 48),
    from the stored adjusted high, low and close, as registered for round 5."""
    s = f.reindex(CAL[: CAL.index(day) + 1]).iloc[-61:]
    c, eta = np.log(s.close), (np.log(s.high) + np.log(s.low)) / 2
    term = ((c.shift(1) - eta.shift(1)) * (c.shift(1) - eta)).iloc[1:]
    if term.notna().sum() < 48:
        return np.nan
    return min(np.sqrt(max(4 * term.mean(), 0)) / 2, 0.05)


def p2_slip(t, f, sc):
    h_in = half_spread(f, t.entry_day)
    h_out = half_spread(f, t.exit_day) if t.why != "delisted" else np.nan
    return max(5e-4, np.nan_to_num(h_in)), max(5e-4, np.nan_to_num(h_out))


p2_slip.const = {}


def rebuild_h1():
    """H1's daily base account from its trade log and the engine's close panel, with my own
    accounting: marks, borrow by calendar night, slippage and fees, sizing at 5% of equity."""
    meta = json.loads((C1 / "H1-meta.json").read_text())
    days = meta["days"]
    close = pd.read_parquet(C1 / "H1-close.parquet").to_numpy()
    cols = list(pd.read_parquet(C1 / "H1-close.parquet").columns)
    t = pd.read_parquet(C1 / "H1-base-trades.parquet")
    eng = pd.read_parquet(C1 / "H1-base-engine.parquet")
    entries = {d: g for d, g in t.groupby("entry_d")}
    exits = {d: g for d, g in t[t.exit_d >= 0].groupby("exit_d")}
    equity, held, last = 1.0, {}, np.full(len(cols), np.nan)
    out = []
    for d in range(len(days)):
        start = equity
        px = close[d]
        for s, (v, j) in list(held.items()):
            if np.isfinite(last[j]) and np.isfinite(px[j]) and last[j] > 0:
                held[s] = (v * px[j] / last[j], j)
                equity += held[s][0] - v
        nights = 1 if d == 0 else (pd.Timestamp(days[d]) - pd.Timestamp(days[d - 1])).days
        equity -= 0.005 / 360 * nights * sum(-v for v, _ in held.values() if v < 0)
        last = np.where(np.isfinite(px), px, last)
        pre, cost = equity, 0.0
        for s in exits[d].security if d in exits else []:
            v, _ = held.pop(s)
            cost += abs(v) * 2e-4 + (v * 0.3e-4 if v > 0 else 0)
        for s, side in zip(entries[d].security, entries[d].side) if d in entries else []:
            v = side * 0.05 * pre
            held[s] = (v, cols.index(s))
            cost += abs(v) * 2e-4 + (-v * 0.3e-4 if v < 0 else 0)
        equity -= cost
        out.append(equity / start - 1)
    mine = pd.Series(out, index=days)
    diff = (mine - eng["return"]).abs() * 1e4
    return {
        "days": len(days),
        "max_abs_diff_bp": float(diff.max()),
        "days_over_0.1bp": int((diff > 0.1).sum()),
        "worst_day": diff.idxmax(),
        "equity_end_engine": float(eng.equity.iloc[-1]),
        "equity_end_rebuilt": float(np.prod(1 + mine)),
    }


def invariants(name, meta):
    t = pd.read_parquet(C1 / f"{name}-base-trades.parquet")
    eng = pd.read_parquet(C1 / f"{name}-base-engine.parquet")
    hold = meta["rule"]["positions"]["hold_sessions"]
    done = t[t.exit_d >= 0]
    held = done.exit_d - done.entry_d
    spells = sorted(zip(t.security, t.entry_d, t.exit_d.where(t.exit_d >= 0, 10**9)))
    overlap = sum(1 for a, b in pairwise(spells) if a[0] == b[0] and b[1] < a[2])
    return {
        "trades": len(t),
        "exits_at_hold": int((held == hold).sum()),
        "exits_not_at_hold": done[held != hold].why.value_counts().to_dict(),
        "max_positions": int(eng.positions.max()),
        "overlapping_spells": overlap,
    }


if __name__ == "__main__":
    report = {}
    sp = pd.read_parquet("data/sp500-daily-2015-2025-all/bars.parquet")
    sp["date"] = sp.timestamp.dt.tz_convert("America/New_York").dt.date.astype(str)
    sp = sp.rename(columns={})
    ls = pd.read_parquet("data/listed-daily-2016-2025b/bars.parquet")
    for name, asof, bars, slip, rate in [
        ("H1", None, sp, h1_slip, 0.005),
        ("P2", "-", ls, p2_slip, 0.01),
    ]:
        meta = json.loads((C1 / f"{name}-meta.json").read_text())
        assert meta["days"] == CAL[CAL.index(meta["days"][0]) :][: len(meta["days"])]
        for sc in ["base", "delay"]:
            t = pd.read_parquet(C1 / f"{name}-{sc}-trades.parquet")
            r = recheck(name, sc, t, meta, lambda s: s.split("#")[0], asof, bars, slip, rate)
            r.to_csv(C1 / f"{name}-{sc}-recheck.csv", index=False)
            report[f"{name}-{sc}"] = r
        report[f"{name}-invariants"] = invariants(name, meta)
    report["H1-rebuild"] = rebuild_h1()
    for k, v in report.items():
        print("==", k)
        print(v.to_string() if isinstance(v, pd.DataFrame) else json.dumps(v, indent=1))
