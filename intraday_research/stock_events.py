"""Single-stock strategy factory, round 1: quiet dips, group breakaways, bellwether spillover.

Every rule decides at a session's close from data through that close, with news and filings
counted up to 15:40 New York (`event_flags`), and trades at that close (or at the next open
where the registration says so, and in the delay scenario). Positions are held as dollar
value on dividend-adjusted prices, so dividends are in the return; a stock without a bar keeps
its last value. Costs are slippage on every traded dollar (2 bp a side base, 5 bp stress, 10 bp
harsh), SEC and FINRA fees on sales, and borrow on short value by calendar day.

The quiet-dip variants change only which candidates `stock_rsi2` may buy; its engine is a
copy of `research/strategy-catalogue/stock_dip.py` with that filter added, so the plain rule
reproduces the catalogue run. The group rules use the 16 groups of `stock_groups`, fixed from
2016-2020. The registration (`config/stock_events.json`) fixes rules, controls and gates
before any return is computed; development runs first, and a variant reaches the held-out
years only if it passed development, once, behind a receipt written before the run.
"""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from intraday_research import event_flags, stock_groups
from intraday_research.market_data import digest, write_json
from intraday_research.stock_universe import members, read_membership, splice, stock_returns

REGISTRATION = "config/stock_events.json"
OUT = Path("runs/stock-events")
SCENARIOS = {"gross": 0.0, "base": 2.0, "stress": 5.0, "harsh": 10.0}
FIELDS = ["open", "high", "low", "close", "volume"]
SEEDS = 20


# Data


def load(reg):
    """Spliced daily bars by membership ticker, the member mask, returns and SPY returns."""
    if digest(reg["membership"]["path"]) != reg["membership"]["sha256"]:
        raise ValueError("Membership file does not match the registered hash")
    bars_path = Path(reg["data"]["bars"]) / "bars.parquet"
    if digest(bars_path) != reg["data"]["bars_sha256"]:
        raise ValueError("Bar snapshot does not match the registered hash")
    days = stock_groups.sessions(reg["periods"]["first_session"], reg["periods"]["heldout"][1])
    mask = members(read_membership(reg["membership"]["path"]), days)
    frame = pd.read_parquet(bars_path)
    frame["date"] = frame.timestamp.dt.tz_convert("America/New_York").dt.date.astype(str)
    bars = {k: frame.pivot(index="date", columns="symbol", values=k) for k in FIELDS}
    px, switch = splice(bars, mask)
    spy = pd.read_parquet(reg["data"]["spy"])
    spy.index = spy.timestamp.dt.tz_convert("America/New_York").dt.date.astype(str)
    spy_ret = spy.close.reindex(days).pct_change()
    return days, mask, px, switch, spy_ret


def compose(px, switch, mask, tickers, successors):
    """Group tickers' bars, taking a renamed company's bars from its new ticker on the days
    the new ticker is the member; the first session on the new ticker has no return."""
    out = {k: px[k].reindex(columns=tickers).copy() for k in px}
    sw = switch.reindex(columns=tickers, fill_value=False).copy()
    on = mask.reindex(columns=tickers, fill_value=False).copy()
    for t in tickers:
        for new in successors.get(t, []):
            if new not in mask:
                continue
            rows = mask[new].to_numpy()
            for k in px:
                out[k].loc[rows, t] = px[k].loc[rows, new].to_numpy()
            first = np.flatnonzero(rows & ~np.r_[False, rows[:-1]])
            sw.iloc[first, sw.columns.get_loc(t)] = True
            on[t] |= mask[new]
    return out, sw, on


def event_counts(reg, mask, kind):
    """Sessions x tickers of news, 8-K or earnings 8-K counts, and the years each passes the
    registered coverage bar."""
    if kind == "news":
        folder = Path(reg["data"]["news"])
        frame = pd.read_parquet(folder / "news.parquet")
        flags = event_flags.news_flags(frame, mask)
    else:
        folder = Path(reg["data"]["filings"])
        frame = pd.read_parquet(folder / "filings.parquet")
        identity = json.loads(Path(reg["data"]["identity"]).read_text())
        flags = event_flags.filing_flags(frame, identity, mask, earnings_only=kind == "earnings")
    if not (folder / "manifest.json").exists():
        raise ValueError(f"{folder} has no manifest; the download did not finish")
    year = mask.index.str[:4]
    share = {y: float(((flags > 0) & mask)[year == y].to_numpy().sum()
                      / mask[year == y].to_numpy().sum()) for y in sorted(set(year))}  # fmt: skip
    median = np.median([share[y] for y in share if "2021" <= y <= "2025"])
    return flags, {y for y, s in share.items() if s >= 0.5 * median}, share


# Quiet dips: stock_rsi2 with loud candidates skipped


def dip_indicators(px, mask):
    """As stock_dip.indicators: eligibility, uptrend, RSI(2) and 5-session average."""
    C = px["close"]
    has = C.notna()
    hist = has.rolling(252, min_periods=1).sum()
    elig = mask & has & (C > 5) & (hist >= 240)
    Cf = C.ffill()
    ma200, ma5 = Cf.rolling(200, min_periods=190).mean(), Cf.rolling(5).mean()
    d = Cf.diff()
    up = d.clip(lower=0).ewm(alpha=0.5, min_periods=2).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=0.5, min_periods=2).mean()
    rsi = 100 - 100 / (1 + up / dn.replace(0, np.nan))
    rsi[dn == 0] = 100
    return elig, Cf > ma200, rsi, ma5


def loud_gap(px):
    """The two overnight gaps make up more than half of the two-day log decline."""
    C, O = np.log(px["close"]), np.log(px["open"])
    move = C - C.shift(2)
    gaps = (O - C.shift(1)) + (O.shift(1) - C.shift(2))
    return (move < 0) & (gaps < 0.5 * move)


def loud_volume(px):
    """Volume on t or t-1 above twice the median of the 50 sessions before it."""
    V = px["volume"]
    spike = V > 2 * V.rolling(50, min_periods=40).median().shift(1)
    return spike | spike.shift(1, fill_value=False)


def loud_events(*flags):
    """Any record counting for session t-1 or t."""
    total = sum(f for f in flags)
    return (total + total.shift(1, fill_value=0)) > 0


def dip_simulate(px, ind, start, end, at="close", slip=0.0, sell_fee=0.0, loud=None,
                 rng=None):  # fmt: skip
    """stock_dip.simulate for rule 'rsi2', plus: candidates marked `loud` are skipped; with
    `rng`, the same number of candidates is skipped at random instead (the control).
    Returns daily returns from `start` to `end` and the number of entries."""
    elig, trend, rsi, ma5 = ind
    dates = px["close"].index
    T = int(np.searchsorted(dates, end, side="right"))
    C, O = px["close"].to_numpy(), px["open"].to_numpy()
    E, TR, RS, M5 = elig.to_numpy(), trend.to_numpy(), rsi.to_numpy(), ma5.to_numpy()
    LD = loud.to_numpy() if loud is not None else None
    s, f = slip / 1e4, sell_fee / 1e4
    t0 = int(np.searchsorted(dates, start))
    cash, pos = 1.0, {}
    eq = np.full(T, np.nan)
    eq[t0 - 1] = 1.0
    pending, entries = None, 0
    for t in range(t0, T):
        for j, p in pos.items():
            if at == "open" and not np.isnan(O[t, j]):
                p[0] *= O[t, j] / p[1]
                p[1] = O[t, j]
        if at == "open" and pending is not None:
            sells, buys = pending
            for j in sells:
                if j in pos and not np.isnan(O[t, j]):
                    cash += pos.pop(j)[0] * (1 - s - f)
            equity = cash + sum(p[0] for p in pos.values())
            for j in buys:
                if j in pos or np.isnan(O[t, j]) or len(pos) >= 10:
                    continue
                amt = min(0.1 * equity, cash)
                if amt <= 0:
                    break
                cash -= amt
                pos[j] = [amt * (1 - s), O[t, j], t]
            pending = None
        for p_j, p in pos.items():
            if not np.isnan(C[t, p_j]):
                p[0] *= C[t, p_j] / p[1]
                p[1] = C[t, p_j]
        sells = []
        for j, p in pos.items():
            held = t - p[2]
            if np.isnan(C[t, j]):
                if held >= 15:
                    sells.append(j)
                continue
            if C[t, j] > M5[t, j] or held >= 10 or not E[t, j]:
                sells.append(j)
        free = 10 - (len(pos) - len(sells))
        held_now = set(pos) - set(sells)
        score = np.where(E[t] & TR[t] & (RS[t] < 10), RS[t], np.nan)
        cand = [j for j in np.argsort(score) if not np.isnan(score[j]) and j not in held_now]
        if LD is not None:
            if rng is None:
                cand = [j for j in cand if not LD[t, j]]
            else:
                k = sum(bool(LD[t, j]) for j in cand)
                drop = set(rng.choice(cand, size=k, replace=False).tolist()) if k else set()
                cand = [j for j in cand if j not in drop]
        buys = cand[: max(free, 0)]
        if at == "close":
            for j in sells:
                cash += pos.pop(j)[0] * (1 - s - f)
            equity = cash + sum(p[0] for p in pos.values())
            for j in buys:
                amt = min(0.1 * equity, cash)
                if amt <= 1e-9:
                    break
                cash -= amt
                pos[j] = [amt * (1 - s), C[t, j], t]
                entries += 1
        else:
            pending = (sells, buys)
            entries += len(buys)
        eq[t] = cash + sum(p[0] for p in pos.values())
    r = pd.Series(eq, index=dates[:T]).pct_change().loc[start:end]
    return r, entries


# Breakaways and spillover: a generic account of fixed-weight positions held N sessions


class Book:
    """Open positions as signed dollar value, with entry session and age in sessions."""

    def __init__(self):
        self.value, self.age = {}, {}

    def __contains__(self, t):
        return t in self.value

    def __len__(self):
        return len(self.value)


def simulate(days, close, open_, signals, rules, scenario="base", fill="close"):
    """Daily account from `signals[d]`, a list of (ticker, side, score) decided at close d.

    Each entry takes `weight` of equity, best score first, while fewer than `max_positions`
    are open; each position is closed after `hold_sessions`. `fill` is "close" or "open" (the
    next session's open)."""
    pos = rules["positions"]
    slip = SCENARIOS["base" if scenario == "delay" else scenario] / 1e4
    sell_fee = 0.0 if scenario == "gross" else rules["costs"]["sell_fee_bps"] / 1e4
    borrow = 0.0 if scenario == "gross" else rules["costs"]["borrow"].get(scenario, 0.005)
    C, O = close.to_numpy(), open_.to_numpy()
    col = {t: i for i, t in enumerate(close.columns)}
    stamps = pd.to_datetime(pd.Index(days))
    nights = np.r_[1, (stamps[1:] - stamps[:-1]).days.to_numpy()]
    equity, book, pending = 1.0, Book(), None
    last = np.full(C.shape[1], np.nan)
    rows = []
    for d in range(len(days)):
        start, traded, cost = equity, 0.0, 0.0
        mark_from = last
        if pending is not None:
            opened = np.where(np.isfinite(O[d]), O[d], last)
            equity += mark(book, last, opened, col)
            traded, cost = trade(book, pending, O[d], last, equity, slip, sell_fee, col, pos)
            equity -= cost
            mark_from = opened
        pnl = mark(book, mark_from, C[d], col)
        carry = borrow / 360 * nights[d] * sum(-v for v in book.value.values() if v < 0)
        equity += pnl - carry
        last = np.where(np.isfinite(C[d]), C[d], last)
        for t in book.age:
            book.age[t] += 1
        exits = [t for t, a in book.age.items() if a >= pos["hold_sessions"]]
        orders = (exits, sorted(signals.get(d, []), key=lambda e: -e[2]))
        pending = None
        if fill == "close":
            t2, c2 = trade(book, orders, C[d], last, equity, slip, sell_fee, col, pos)
            traded, cost = traded + t2, cost + c2
            equity -= c2
        else:
            pending = orders
        rows.append({"date": days[d], "equity_start": start, "equity": equity,
                     "traded": traded, "costs": cost, "borrow": carry,
                     "long": sum(v for v in book.value.values() if v > 0),
                     "short": -sum(v for v in book.value.values() if v < 0),
                     "positions": len(book)})  # fmt: skip
    out = pd.DataFrame(rows).set_index("date")
    out["return"] = out.equity / out.equity_start - 1
    return out


def mark(book, ref, px, col):
    """Revalue each position from `ref` to `px` where both exist; returns the P&L."""
    pnl = 0.0
    for t, v in list(book.value.items()):
        a, b = ref[col[t]], px[col[t]]
        if np.isfinite(a) and np.isfinite(b) and a > 0:
            book.value[t] = v * b / a
            pnl += book.value[t] - v
    return pnl


def trade(book, orders, px, last, equity, slip, sell_fee, col, pos):
    """Close the exits, then open entries while slots are free; returns traded value and
    costs."""
    exits, entries = orders
    traded = cost = 0.0
    for t in exits:
        if t in book:
            v = book.value.pop(t)
            book.age.pop(t)
            traded += abs(v)
            cost += abs(v) * slip + (v * sell_fee if v > 0 else 0.0)
    for t, side, _ in entries:
        if len(book) >= pos["max_positions"]:
            break
        if t in book or not (np.isfinite(px[col[t]]) or np.isfinite(last[col[t]])):
            continue
        v = side * pos["weight"] * equity
        book.value[t], book.age[t] = v, 0
        traded += abs(v)
        cost += abs(v) * slip + (-v * sell_fee if v < 0 else 0.0)
    return traded, cost


def group_frames(groups, on, ret, gap):
    """Per group: member-day mask with a return, leave-one-out excess returns and gaps."""
    out = {}
    for g in groups:
        cols = g["tickers"]
        act = on[cols] & ret[cols].notna()
        n = act.sum(axis=1)
        r, gp = ret[cols].where(act), gap[cols].where(act)
        ok = act.mul(n >= 5, axis=0).astype(bool)
        ex = r - (-r).add(r.sum(axis=1), axis=0).div(n - 1, axis=0)
        gx = gp - (-gp).add(gp.sum(axis=1), axis=0).div(n - 1, axis=0)
        out[g["name"]] = (ok, ex.where(ok), gx.where(ok))
    return out


def breakaway_signals(frames, rules, quiet=None, news=None):
    """{session index: [(ticker, side, |z|)]}: fade 3-session excess moves of 3+ sigma."""
    b = rules["breakaway"]
    w = b["window"]
    sig = {}
    for ok, ex, gx in frames.values():
        move = ex.rolling(w, min_periods=w).sum()
        scale = ex.rolling(60, min_periods=50).std().shift(w) * np.sqrt(w)
        z = (move / scale).where(ok)
        hit = z.abs() >= b["threshold"]
        if quiet == "gap":
            g = gx.rolling(w, min_periods=w).sum()
            hit &= ~((np.sign(g) == np.sign(move)) & (g.abs() > 0.5 * move.abs()))
        elif quiet == "news":
            hit &= ~(news.reindex(columns=ex.columns).rolling(w, min_periods=1).sum() > 0)
        for d, t in zip(*np.nonzero(hit.to_numpy())):
            zz = z.iat[d, t]
            sig.setdefault(d, []).append((ex.columns[t], -int(np.sign(zz)), abs(zz)))
    return sig


def spillover_signals(frames, ret, gap, leaders, kind, earnings=None, rng=None):
    """{session index: [(ticker, side, catch-up gap)]}: peers that lag the bellwether's event
    move, traded in its direction. With `rng`, event sessions are moved at random within each
    group and year (the control)."""
    sig = {}
    sd_r = ret.rolling(60, min_periods=50).std().shift(1)
    sd_g = gap.rolling(60, min_periods=50).std().shift(1)
    days = ret.index
    for name, (ok, _, _) in frames.items():
        lead = leaders[name]
        events = []
        for d, b in enumerate(lead.to_numpy()):
            if not isinstance(b, str) or not ok.iat[d, ok.columns.get_loc(b)]:
                continue
            rb, gb = ret.at[days[d], b], gap.at[days[d], b]
            if not (np.isfinite(rb) and np.isfinite(sd_r.at[days[d], b])):
                continue
            if kind == "price":
                hit = (
                    np.isfinite(gb)
                    and abs(gb) >= 3 * sd_g.at[days[d], b]
                    and np.sign(rb) == np.sign(gb)
                    and abs(rb) >= 2 * sd_r.at[days[d], b]
                )
            else:
                hit = earnings.at[days[d], b] > 0 and abs(rb) >= sd_r.at[days[d], b]
            events.append((d, b, bool(hit)))  # fmt: skip
        chosen = [(d, b) for d, b, hit in events if hit]
        if rng is not None:
            years = pd.Series([days[d][:4] for d, _, _ in events])
            chosen = []
            for y, n in pd.Series([days[d][:4] for d, _, h in events if h]).value_counts().items():
                pool = np.flatnonzero((years == y).to_numpy())
                chosen += [events[i][:2] for i in rng.choice(pool, size=n, replace=False)]
        for d, b in chosen:
            rb = ret.at[days[d], b]
            s = int(np.sign(rb))
            for p in ok.columns[ok.iloc[d].to_numpy()]:
                rp = ret.at[days[d], p]
                if p != b and np.isfinite(rp) and s * rp < 0.5 * s * rb:
                    sig.setdefault(d, []).append((p, s, s * (rb - rp)))
    return sig


def long_leg(signals):
    return {d: [e for e in es if e[1] > 0] for d, es in signals.items()}


def shuffled_groups(groups, rng):
    """The same tickers dealt at random into groups of the same sizes."""
    tickers = [t for g in groups for t in g["tickers"]]
    order = list(rng.permutation(tickers))
    out, i = [], 0
    for g in groups:
        out.append({"name": g["name"], "tickers": order[i : i + len(g["tickers"])]})
        i += len(g["tickers"])
    return out


# Statistics


def nw_t(y, x=None, lags=5):
    """OLS of y on a constant (and x), Newey-West standard errors: (const, its t, slope)."""
    y = np.asarray(y, float)
    X = np.ones((len(y), 1)) if x is None else np.column_stack([np.ones(len(y)), x])
    b = np.linalg.lstsq(X, y, rcond=None)[0]
    e = y - X @ b
    XtXi = np.linalg.inv(X.T @ X)
    S = (X * e[:, None]).T @ (X * e[:, None])
    for L in range(1, lags + 1):
        G = (X[L:] * e[L:, None]).T @ (X[:-L] * e[:-L, None])
        S += (1 - L / (lags + 1)) * (G + G.T)
    V = XtXi @ S @ XtXi
    return float(b[0]), float(b[0] / np.sqrt(V[0, 0])), float(b[1]) if x is not None else None


def sharpe(r):
    r = r.dropna()
    return float(r.mean() / r.std() * np.sqrt(252)) if r.std() > 0 else 0.0


def summary(r, spy, halves=None):
    r = r.dropna()
    x = spy.reindex(r.index).fillna(0.0)
    eq = (1 + r).cumprod()
    a, t, beta = nw_t(r.to_numpy(), x.to_numpy())
    out = {"total_return": float(eq.iloc[-1] - 1), "sharpe": sharpe(r), "spy_sharpe": sharpe(x),
           "max_drawdown": float((eq / eq.cummax() - 1).min()), "alpha": a * 252,
           "alpha_t": t, "beta": beta, "sessions": len(r)}  # fmt: skip
    if halves:
        out["halves"] = {}
        for lo, hi in halves:
            part = r.loc[lo:hi]
            ah, th, _ = nw_t(part.to_numpy(), x.loc[lo:hi].to_numpy())
            out["halves"][f"{lo}..{hi}"] = {"alpha": ah * 252, "alpha_t": th}
    return out


def yearly(r):
    r = r.dropna()
    return {y: float((1 + g).prod() - 1) for y, g in r.groupby(r.index.str[:4])}


def gates(stat, reg, diff_t=None):
    g = reg["gates"]["heldout"]
    out = {"sharpe_above_spy": stat["sharpe"] >= stat["spy_sharpe"] + g["sharpe_above_spy"],
           "alpha_t": stat["alpha_t"] >= g["alpha_t_min"],
           "alpha_positive_each_half": all(h["alpha"] > 0 for h in stat["halves"].values())}  # fmt: skip
    if diff_t is not None:
        out["beats_plain"] = diff_t >= g["dip_beats_plain_t_min"]
    out["pass"] = all(out.values())
    return out


# Runs


class Study:
    """Everything a variant needs, loaded once."""

    def __init__(self, reg):
        self.reg = reg
        self.days, self.mask, self.px, self.switch, self.spy = load(reg)
        greg = json.loads(Path(reg["data"]["groups_registration"]).read_text())
        self.groups = stock_groups.load_groups(reg["data"]["groups"])
        tickers = [t for g in self.groups for t in g["tickers"]]
        gpx, gsw, self.on = compose(self.px, self.switch, self.mask, tickers, greg["successors"])
        self.gpx = gpx
        self.ret = stock_returns(gpx["close"], gsw)
        self.gap = (gpx["open"] / gpx["close"].shift(1) - 1).mask(gsw)
        self.dollar = gpx["close"] * gpx["volume"]
        self.successors = greg["successors"]
        self.events, self.valid = {}, {}

    def flags(self, kind, grouped=False):
        """Event counts by membership ticker, or by group ticker with renamed companies'
        counts taken from their new ticker."""
        if kind not in self.events:
            flags, valid, share = event_counts(self.reg, self.mask, kind)
            self.events[kind] = flags
            self.valid[kind] = (valid, share)
        flags = self.events[kind]
        if not grouped:
            return flags
        out = flags.reindex(columns=self.on.columns, fill_value=0).copy()
        for t in out.columns:
            for new in self.successors.get(t, []):
                if new in flags:
                    rows = self.mask[new].to_numpy()
                    out.loc[rows, t] = flags.loc[rows, new].to_numpy()
        return out

    def window(self, phase):
        return self.reg["periods"][phase]


def dip_run(study, variant, phase, scenarios, controls=False):
    spec = study.reg["dip"]["variants"][variant]
    px, mask = study.px, study.mask
    if spec["skip"] == "gap":
        loud = loud_gap(px)
    elif spec["skip"] == "volume":
        loud = loud_volume(px)
    else:
        loud = loud_events(study.flags("news"), study.flags("filings"))
    loud = loud.reindex(index=px["close"].index, columns=px["close"].columns, fill_value=False)
    ind = dip_indicators(px, mask)
    lo, hi = study.window(phase)
    fee = study.reg["costs"]["sell_fee_bps"]
    out = {"returns": {}, "plain": {}}
    for sc in scenarios:
        at = "open" if sc == "delay" or spec["fill"] == "open" else "close"
        slip = SCENARIOS["base" if sc == "delay" else sc]
        f = 0.0 if sc == "gross" else fee
        out["returns"][sc], out[f"entries_{sc}"] = dip_simulate(px, ind, lo, hi, at, slip, f, loud)
        out["plain"][sc], _ = dip_simulate(px, ind, lo, hi, at, slip, f, None)
    if controls:
        at = spec["fill"]
        out["controls"] = [dip_simulate(px, ind, lo, hi, at, 0.0, 0.0, loud,
                                        np.random.default_rng(s))[0] for s in range(SEEDS)]  # fmt: skip
    return out


def group_signals(study, variant, groups, rng=None):
    frames = group_frames(groups, study.on, study.ret, study.gap)
    if variant.startswith("B"):
        quiet = study.reg["breakaway"]["variants"][variant]["skip"]
        news = None
        if quiet == "news":
            news = study.flags("news", True) + study.flags("filings", True)
        return breakaway_signals(frames, study.reg, quiet, news)
    kind = "price" if variant == "C1-spillover-price" else "earnings"
    earnings = study.flags("earnings", True) if kind == "earnings" else None
    leaders = stock_groups.bellwethers(groups, study.on, study.dollar)
    return spillover_signals(frames, study.ret, study.gap, leaders, kind, earnings, rng)


def group_run(study, variant, phase, scenarios, controls=False):
    lo, hi = study.window(phase)
    days = study.days
    i0, i1 = days.index(lo), days.index(hi) + 1
    close, open_ = study.gpx["close"].iloc[:i1], study.gpx["open"].iloc[:i1]
    sig = group_signals(study, variant, study.groups)
    rules = {"positions": study.reg["positions"]["breakaway_and_spillover"],
             "costs": study.reg["costs"]}  # fmt: skip
    out = {"returns": {}, "long": {}}
    for sc in scenarios:
        fill = "open" if sc == "delay" else "close"
        for key, s in [("returns", sig), ("long", long_leg(sig))]:
            run = simulate(days[:i1], close, open_, s, rules, sc, fill)
            out[key][sc] = run["return"].iloc[i0:]
            if key == "returns":
                out.setdefault("turnover", {})[sc] = float(run.traded.iloc[i0:].sum()
                                                           / run.equity.iloc[i0:].mean()
                                                           / ((i1 - i0) / 252))  # fmt: skip
                out.setdefault("entries", {})[sc] = int(sum(len(v) for d, v in sig.items()
                                                            if i0 <= d < i1))  # fmt: skip
    if controls:
        out["controls"] = []
        for seed in range(SEEDS):
            rng = np.random.default_rng(seed)
            if variant.startswith("B"):
                s = group_signals(study, variant, shuffled_groups(study.groups, rng))
            else:
                s = group_signals(study, variant, study.groups, rng)
            out["controls"].append(simulate(days[:i1], close, open_, s, rules,
                                            "gross")["return"].iloc[i0:])  # fmt: skip
    return out


def event_years(study, variant, returns):
    """For event variants, keep only the years in which every source they use met its
    coverage bar; other variants are returned unchanged."""
    if variant not in EVENT_VARIANTS:
        return returns
    kinds = ["earnings"] if variant.startswith("C") else ["news", "filings"]
    years = set.intersection(*(study.valid[k][0] for k in kinds))

    def keep(r):
        return r[r.index.str[:4].isin(years)]

    return {k: keep(v) if isinstance(v, pd.Series) else [keep(c) for c in v]
            if isinstance(v, list) else {sc: keep(r) for sc, r in v.items()}
            for k, v in returns.items() if k in ("returns", "plain", "long", "controls")}  # fmt: skip


VARIANTS = ["A1-quiet-gap", "A2-quiet-volume", "A3-quiet-news", "B1-breakaway-gap",
            "B2-breakaway-news", "C1-spillover-price", "C2-spillover-earnings"]  # fmt: skip
EVENT_VARIANTS = {"A3-quiet-news", "B2-breakaway-news", "C2-spillover-earnings"}


def development(study, variants, out):
    results = {}
    for v in variants:
        runner = dip_run if v.startswith("A") else group_run
        res = runner(study, v, "development", ["gross", "base", "stress", "delay"], True)
        res = {**res, **event_years(study, v, res)}
        gross = res["returns"]["gross"]
        beaten = int(sum(gross.mean() > c.mean() for c in res["controls"]))
        entry = {"passes_development": beaten == SEEDS, "controls_beaten": beaten,
                 "gross_mean_bp": gross.mean() * 1e4,
                 "control_mean_bp": [round(c.mean() * 1e4, 3) for c in res["controls"]],
                 "summary": {sc: summary(r, study.spy) for sc, r in res["returns"].items()},
                 "yearly_base": yearly(res["returns"]["base"])}  # fmt: skip
        if v.startswith("A"):
            entry["plain"] = {sc: summary(r, study.spy) for sc, r in res["plain"].items()}
            entry["entries"] = res["entries_base"]
        else:
            entry["long_leg"] = {sc: summary(r, study.spy) for sc, r in res["long"].items()}
            entry["turnover"], entry["entries"] = res["turnover"], res["entries"]["base"]
        if v in EVENT_VARIANTS:
            entry["event_years_valid"] = {k: sorted(val[0]) for k, val in study.valid.items()}
        results[v] = entry
        print(f"{v}: beats {beaten}/{SEEDS} controls; gross {entry['gross_mean_bp']:.2f} bp/day",
              flush=True)  # fmt: skip
    path = out / "development.json"
    old = json.loads(path.read_text()) if path.exists() else {}
    write_json(path, {**old, **results})
    return results


def heldout(study, variants, out):
    dev = json.loads((out / "development.json").read_text())
    receipt_path = out / "heldout-receipt.json"
    receipt = json.loads(receipt_path.read_text()) if receipt_path.exists() else {}
    lo, hi = study.window("heldout")
    mid = "2023-06-30"
    halves = [(lo, mid), ("2023-07-01", hi)]
    results = {}
    for v in variants:
        if not dev.get(v, {}).get("passes_development"):
            raise ValueError(f"{v} did not pass development; it is not run on the held-out years")
        if v in receipt:
            raise ValueError(f"{v} was already run on the held-out years ({receipt[v]})")
        receipt[v] = pd.Timestamp.now(tz="UTC").isoformat()
        write_json(receipt_path, receipt)
        runner = dip_run if v.startswith("A") else group_run
        res = runner(study, v, "heldout", ["gross", "base", "stress", "harsh", "delay"])
        res = {**res, **event_years(study, v, res)}
        stress = res["returns"]["stress"]
        stat = summary(stress, study.spy, halves)
        entry = {"summary": {sc: summary(r, study.spy) for sc, r in res["returns"].items()},
                 "stress": stat, "yearly_stress": yearly(stress)}  # fmt: skip
        if v.startswith("A"):
            plain = res["plain"]["stress"]
            _, diff_t, _ = nw_t((stress - plain).dropna().to_numpy())
            entry["plain_stress"] = summary(plain, study.spy, halves)
            entry["difference_t"] = diff_t
            entry["gates"] = gates(stat, study.reg, diff_t=diff_t)
        else:
            entry["gates"] = gates(stat, study.reg)
            long_stat = summary(res["long"]["stress"], study.spy, halves)
            entry["long_leg"] = {"stress": long_stat, "gates": gates(long_stat, study.reg)}
        results[v] = entry
    path = out / "heldout.json"
    old = json.loads(path.read_text()) if path.exists() else {}
    write_json(path, {**old, **results, "variants_registered": len(VARIANTS)})
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("phase", choices=["development", "heldout"])
    parser.add_argument("--variants", nargs="+", default=None)
    parser.add_argument("--out", default=str(OUT))
    args = parser.parse_args()
    reg = json.loads(Path(REGISTRATION).read_text())
    variants = args.variants or [v for v in VARIANTS if v not in EVENT_VARIANTS]
    unknown = set(variants) - set(VARIANTS)
    if unknown:
        raise ValueError(f"Unknown variants {sorted(unknown)}")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    write_json(out / f"{args.phase}-run.json", {
        "registration_sha256": digest(REGISTRATION), "code_sha256": digest(__file__),
        "variants": variants, "started": pd.Timestamp.now(tz="UTC").isoformat()})  # fmt: skip
    study = Study(reg)
    (development if args.phase == "development" else heldout)(study, variants, out)


if __name__ == "__main__":
    main()
