"""Mass-generated rule families for the strategy factory.

Every rule decides at a bar close using only that bar and earlier bars of the same session
(plus earlier sessions for volatility scale and gaps). Intraday positions are in {-1, 0, 1}
per leg and are flat at the session close; overnight rules hold from close to next open.
"""

import itertools
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

PAIRS = [("SPY", "QQQ"), ("SPY", "IWM"), ("QQQ", "IWM"), ("GLD", "TLT"), ("SPY", "TLT"),
         ("SPY", "GLD"), ("SPY", "DIA"), ("EFA", "EEM"), ("SPY", "EFA"), ("TLT", "IEF"),
         ("HYG", "LQD"), ("SPY", "HYG"), ("GLD", "SLV"), ("USO", "XLE")]  # fmt: skip
MARKET = {"SPY": "equity", "QQQ": "equity", "IWM": "equity", "DIA": "equity",
          "EFA": "intl-equity", "EEM": "intl-equity", "TLT": "bonds", "IEF": "bonds",
          "HYG": "credit", "LQD": "credit", "GLD": "gold", "SLV": "metals", "USO": "energy",
          "UNG": "energy", "XLE": "energy", "UUP": "fx"}  # fmt: skip


@dataclass(frozen=True)
class Spec:
    family: str
    symbols: tuple
    minutes: int
    params: tuple = field(default_factory=tuple)
    horizon: str = "intraday"

    @property
    def name(self):
        args = "-".join(f"{k}={v:g}" if isinstance(v, float) else f"{k}={v}" for k, v in
                        self.params)  # fmt: skip
        where = "all" if len(self.symbols) > 2 else "/".join(self.symbols)
        size = "1d" if self.horizon == "daily" else f"{self.minutes}m"
        return f"{self.family}:{where}:{size}:{args}"

    @property
    def sleeve(self):
        if len(self.symbols) > 2:
            market = "cross-asset"
        elif len(self.symbols) > 1:
            market = "relative-value"
        else:
            market = MARKET[self.symbols[0]]
        return f"{market}-{self.horizon}"

    def get(self, key):
        return dict(self.params)[key]


def grid(**axes):
    keys = list(axes)
    return [tuple(zip(keys, values)) for values in itertools.product(*axes.values())]


def generate(symbols, bar_minutes):
    """The full fixed catalogue. Lookbacks are in minutes and must span >= 2 bars."""
    specs = []
    for m, s in itertools.product(bar_minutes, symbols):
        one = (s,)
        for p in grid(lookback=[30, 60, 120], k=[0.5, 1.0, 1.5], side=[1, -1]):
            specs.append(Spec("trend", one, m, p))
        for p in grid(lookback=[30, 60, 120], k=[1.5, 2.0, 2.5], side=[1, -1]):
            specs.append(Spec("band", one, m, p))
        for p in grid(k=[0.25, 0.5, 0.75, 1.0], side=[1, -1]):
            specs.append(Spec("vwap", one, m, p))
        for p in grid(window=[15, 30, 60], stop=[0, 1], side=[1, -1]):
            specs.append(Spec("opening_range", one, m, p))
        for p in grid(k=[0.25, 0.5, 1.0], side=[1, -1], exit=[30, 60, 120, 390]):
            specs.append(Spec("gap", one, m, p))
        for p in grid(base=["overnight", "open"], final=[30, 60], side=[1, -1]):
            specs.append(Spec("intraday_momentum", one, m, p))
        for p in grid(lookback=[30, 60], level=[20, 30], side=[1, -1]):
            specs.append(Spec("rsi", one, m, p))
        for p in grid(lookback=[30, 60, 120], side=[1, -1]):
            specs.append(Spec("channel", one, m, p))
    for s in symbols:
        for p in grid(start=list(range(30, 390, 30)), side=[1, -1]):
            specs.append(Spec("clock", (s,), 30, p))
        for p in grid(when=["always", "up", "down", "big_up", "big_down"], side=[1, -1]):
            specs.append(Spec("overnight", (s,), 5, p, "overnight"))
    for m, pair in itertools.product(bar_minutes, PAIRS):
        if set(pair) <= set(symbols):
            for p in grid(lookback=[30, 60, 120], k=[1.5, 2.0], side=[1, -1]):
                specs.append(Spec("pair", pair, m, p))
    return [s for s in specs if valid(s)]


def valid(spec):
    d = dict(spec.params)
    for key in ["lookback", "window", "final"]:
        if key in d and (d[key] % spec.minutes or d[key] // spec.minutes < (1 if key != "lookback"
                                                                             else 2)):  # fmt: skip
            return False
    if spec.family == "gap" and d["exit"] != 390 and d["exit"] % spec.minutes:
        return False
    if spec.family in ("band", "pair") and d["lookback"] // spec.minutes < 4:
        return False
    return not (spec.family == "intraday_momentum" and spec.minutes != 30)


class Features:
    """Session-aware rolling features with a per-(bar size, key) cache."""

    def __init__(self, panel):
        self.panel = panel
        self.cache = {}

    def get(self, key, make):
        if key not in self.cache:
            self.cache[key] = make()
        return self.cache[key]

    def bars(self, m):
        return self.panel.bars[m]

    def rolling(self, m, frame, n, how):
        b = self.bars(m)
        out = getattr(frame.rolling(n), how)()
        out[b.pos < n - 1] = np.nan
        return out

    def lag(self, m, frame, n):
        out = frame.shift(n)
        out[self.bars(m).pos < n] = np.nan
        return out

    def bar_vol(self, m):
        """Typical bar return volatility from the previous five sessions of the segment."""

        def make():
            b = self.bars(m)
            ret = np.log(b.close).diff()
            ret[b.pos == 0] = np.nan
            daily = ret.groupby(b.session).std()
            seg = self.panel.sessions.segment.reindex(daily.index)
            prior = daily.groupby(seg).transform(lambda x: x.shift(1).rolling(5, 3).mean())
            return prior.reindex(b.session).set_axis(b.close.index)

        return self.get(("bar_vol", m), make)

    def day_vol(self, m):
        per_day = 390 // m
        return self.get(("day_vol", m), lambda: self.bar_vol(m) * np.sqrt(per_day))

    def session_vwap(self, m):
        def make():
            b = self.bars(m)
            notional = (b.vwap * b.volume).groupby(b.code).cumsum()
            volume = b.volume.groupby(b.code).cumsum()
            return (notional / volume.where(volume > 0)).fillna(b.close)

        return self.get(("svwap", m), make)

    def prev_close(self, m):
        """Previous consecutive session close aligned to every bar (NaN after a data gap)."""

        def make():
            p = self.panel
            prev = p.day_close.shift(1)
            prev.loc[~p.sessions.consecutive.to_numpy()] = np.nan
            return prev.reindex(self.bars(m).session).set_axis(self.bars(m).close.index)

        return self.get(("prev_close", m), make)

    def day_open(self, m):
        b = self.bars(m)
        return self.panel.day_open.reindex(b.session).set_axis(b.close.index)


def hold(raw, b):
    """Forward-fill entry/exit marks within each session; unmarked starts are flat."""
    return raw.groupby(b.code).ffill().fillna(0.0)


def positions(spec, f):
    """Return {symbol: position Series on the spec's own bar index}."""
    m, b, d = spec.minutes, f.bars(spec.minutes), dict(spec.params)
    sym = spec.symbols[0]
    close = b.close[sym]
    side = d.get("side", 1)
    nan = pd.Series(np.nan, index=close.index)
    family = spec.family
    if family == "trend":
        n = d["lookback"] // m
        move = np.log(close / f.lag(m, b.close, n)[sym])
        z = move / (f.bar_vol(m)[sym] * np.sqrt(n))
        out = side * np.sign(z).where(z.abs() > d["k"], 0.0).fillna(0.0)
    elif family == "band":
        n = d["lookback"] // m
        mean = f.get(("mean", m, n), lambda: f.rolling(m, b.close, n, "mean"))[sym]
        std = f.get(("std", m, n), lambda: f.rolling(m, b.close, n, "std"))[sym]
        z = (close - mean) / std.where(std > 0)
        raw = nan.copy()
        raw[z > d["k"]] = -side
        raw[z < -d["k"]] = side
        raw[z.abs() < 0.2] = 0.0
        out = hold(raw, b)
    elif family == "vwap":
        dev = (close / f.session_vwap(m)[sym] - 1) / f.day_vol(m)[sym]
        raw = nan.copy()
        raw[dev > d["k"]] = -side
        raw[dev < -d["k"]] = side
        raw[dev.abs() < 0.05] = 0.0
        raw[b.minutes_from_open < 15] = 0.0
        out = hold(raw, b)
    elif family == "opening_range":
        inside = b.pos < d["window"] // m
        hi = b.high[sym].where(inside).groupby(b.code).cummax().groupby(b.code).ffill()
        lo = b.low[sym].where(inside).groupby(b.code).cummin().groupby(b.code).ffill()
        broke = pd.Series(0.0, index=close.index)
        broke[~inside & (close > hi)] = 1.0
        broke[~inside & (close < lo)] = -1.0
        count = (broke != 0).groupby(b.code).cumsum()
        direction = broke.where((broke != 0) & (count == 1)).groupby(b.code).ffill().fillna(0.0)
        if d["stop"]:
            mid = (hi + lo) / 2
            hit = ((direction > 0) & (close < mid)) | ((direction < 0) & (close > mid))
            direction = direction.where(~hit.groupby(b.code).cummax(), 0.0)
        out = side * direction
    elif family == "gap":
        gap = np.log(f.day_open(m)[sym] / f.prev_close(m)[sym]) / f.day_vol(m)[sym]
        raw = nan.copy()
        start = b.pos == 0
        raw[start & (gap > d["k"])] = side
        raw[start & (gap < -d["k"])] = -side
        raw[start & (gap.abs() <= d["k"])] = 0.0
        raw[b.minutes_from_open >= d["exit"]] = 0.0
        out = hold(raw, b)
    elif family == "intraday_momentum":
        at = b.minutes_from_open + m == 30
        ref = f.prev_close(m)[sym] if d["base"] == "overnight" else f.day_open(m)[sym]
        signal = np.sign(np.log(close / ref)).where(at).groupby(b.code).ffill()
        bars_left = session_bars(b) - b.pos - 1
        raw = nan.copy()
        raw[b.pos == 0] = 0.0
        enter = bars_left == d["final"] // m
        raw[enter] = side * signal[enter]
        out = hold(raw, b).fillna(0.0)
    elif family == "rsi":
        n = d["lookback"] // m
        delta = close.diff().where(b.pos > 0)
        frame = pd.DataFrame({"g": delta.clip(lower=0), "l": -delta.clip(upper=0)})
        gain = f.rolling(m, frame, n, "mean")
        rsi = 100 * gain.g / (gain.g + gain.l).where(lambda x: x > 0)
        raw = nan.copy()
        raw[rsi < d["level"]] = side
        raw[rsi > 100 - d["level"]] = -side
        raw[(rsi - 50).abs() < 5] = 0.0
        out = hold(raw, b)
    elif family == "channel":
        n = d["lookback"] // m
        hi = f.lag(m, f.get(("max", m, n), lambda: f.rolling(m, b.high, n, "max")), 1)[sym]
        lo = f.lag(m, f.get(("min", m, n), lambda: f.rolling(m, b.low, n, "min")), 1)[sym]
        raw = nan.copy()
        raw[close > hi] = side
        raw[close < lo] = -side
        mid = (hi + lo) / 2
        crossed = np.sign(close - mid) != np.sign(close.shift(1) - mid.shift(1))
        raw[crossed & raw.isna()] = 0.0
        out = hold(raw, b)
    elif family == "clock":
        start = b.minutes_from_open + m == d["start"]
        stop = b.minutes_from_open + m == d["start"] + 30
        raw = nan.copy()
        raw[b.pos == 0] = 0.0
        raw[stop] = 0.0
        raw[start] = side
        out = hold(raw, b)
    elif family == "pair":
        a, c = spec.symbols
        n = d["lookback"] // m
        spread = np.log(b.close[a] / b.close[c])
        mean = f.rolling(m, spread, n, "mean")
        std = f.rolling(m, spread, n, "std")
        z = (spread - mean) / std.where(std > 0)
        raw = nan.copy()
        raw[z > d["k"]] = -side
        raw[z < -d["k"]] = side
        raw[z.abs() < 0.2] = 0.0
        legs = hold(raw, b)
        legs[b.last] = 0.0
        return {a: 0.5 * legs, c: -0.5 * legs}
    else:
        raise ValueError(f"Unknown intraday family {family}")
    out = out.astype(float)
    out[b.last] = 0.0
    return {sym: out}


def session_bars(b):
    return pd.Series(b.pos).groupby(b.code).transform("max").to_numpy() + 1


def overnight(spec, panel):
    """Close-to-next-open exposure per session (0 when the next session is not consecutive)."""
    sym, d = spec.symbols[0], dict(spec.params)
    s = panel.sessions
    o, c = panel.day_open[sym], panel.day_close[sym]
    nxt = s.consecutive.shift(-1, fill_value=False).to_numpy()
    day = np.log(c / o)
    scale = day.groupby(s.segment).transform(lambda x: x.shift(1).rolling(10, 5).std())
    rule = {
        "always": pd.Series(True, index=s.index),
        "up": day > 0,
        "down": day < 0,
        "big_up": day > scale,
        "big_down": day < -scale,
    }[d["when"]]
    return (d["side"] * rule.astype(float)).where(nxt, 0.0).fillna(0.0)


def generate_daily(symbols):
    """The fixed daily catalogue. Every rule decides at a session close (see daily_positions)."""
    specs = []
    for s in symbols:
        one = (s,)
        for p in grid(lookback=[20, 60, 120, 250], mode=["long_short", "long_flat"],
                      side=[1, -1], rebalance=[1, 5, 21]):  # fmt: skip
            specs.append(Spec("tsmom", one, 0, p, "daily"))
        for p in grid(fast=[1, 20, 50], slow=[50, 100, 200], mode=["long_short", "long_flat"],
                      side=[1, -1], rebalance=[1, 5]):  # fmt: skip
            specs.append(Spec("ma", one, 0, p, "daily"))
        for p in grid(lookback=[20, 55, 120], side=[1, -1]):
            specs.append(Spec("breakout", one, 0, p, "daily"))
        for p in grid(lookback=[2, 5, 10], k=[1.0, 1.5, 2.0], hold=[2, 5], side=[1, -1]):
            specs.append(Spec("reversal", one, 0, p, "daily"))
        for p in grid(before=[1, 2, 3], after=[2, 3, 5], side=[1, -1]):
            specs.append(Spec("turn_of_month", one, 0, p, "daily"))
    for pair in PAIRS:
        if set(pair) <= set(symbols):
            for p in grid(lookback=[20, 60], k=[1.5, 2.0], side=[1, -1]):
                specs.append(Spec("pair", pair, 0, p, "daily"))
    universe = tuple(symbols)
    for p in grid(lookback=[20, 60, 120, 250], top=[1, 3, 5], short=[0, 1], rebalance=[5, 21],
                  side=[1, -1]):  # fmt: skip
        specs.append(Spec("rotation", universe, 0, p, "daily"))
    for p in grid(top=[3, 5], short=[0, 1], trend=[0, 120], side=[1, -1]):
        specs.append(Spec("carry", universe, 0, p, "daily"))
    return [s for s in specs if valid_daily(s)]


def valid_daily(spec):
    d = dict(spec.params)
    if spec.family == "ma" and d["fast"] >= d["slow"]:
        return False
    return not (spec.family in ("rotation", "carry") and d["top"] * 2 > len(spec.symbols))


def rebalance_days(sessions, every):
    """True on the sessions where a rule may change position: all, last of week or month."""
    dates = pd.to_datetime(sessions.index)
    if every == 1:
        return pd.Series(True, index=sessions.index)
    key = dates.to_period("W" if every == 5 else "M")
    return pd.Series(np.r_[key[1:] != key[:-1], True], index=sessions.index)


def on_schedule(target, sessions, every):
    """Hold a target from each rebalance session until the next one."""
    return target.where(rebalance_days(sessions, every)).ffill().fillna(0.0)


def ranked(score, top, short):
    """Equal unit weights: long the `top` best, optionally short the `top` worst (gross 1)."""
    rank = score.rank(axis=1, ascending=False, method="first")
    worst = score.rank(axis=1, ascending=True, method="first")
    ok = score.notna().sum(axis=1) >= top * (1 + short)
    long_w = (rank <= top).astype(float) / top
    if not short:
        return long_w.where(ok, 0.0).where(score.notna(), 0.0)
    out = 0.5 * long_w - 0.5 * (worst <= top).astype(float) / top
    return out.where(ok, 0.0).where(score.notna(), 0.0)


def daily_positions(spec, panel):
    """Return {symbol: target Series by session}, decided with closes up to that session."""
    d, s = dict(spec.params), panel.sessions
    close, side, family = panel.close, d.get("side", 1), spec.family
    logc = np.log(close)
    vol = logc.diff().rolling(60, 40).std()
    if family in ("rotation", "carry"):
        if family == "rotation":
            score = logc - logc.shift(d["lookback"])
            every = d["rebalance"]
        else:
            price = np.log(panel.price)
            score = (logc - logc.shift(250)) - (price - price.shift(250))
            if d["trend"]:
                score = score.where(logc - logc.shift(d["trend"]) > 0)
            every = 21
        weights = side * on_schedule(ranked(score, d["top"], d["short"]), s, every)
        return {sym: weights[sym] for sym in spec.symbols}
    if family == "pair":
        a, b = spec.symbols
        spread = logc[a] - logc[b]
        mean = spread.rolling(d["lookback"]).mean()
        std = spread.rolling(d["lookback"]).std()
        z = (spread - mean) / std.where(std > 0)
        raw = pd.Series(np.nan, index=s.index)
        raw[z > d["k"]] = -side
        raw[z < -d["k"]] = side
        raw[z.abs() < 0.2] = 0.0
        legs = raw.ffill().fillna(0.0)
        return {a: 0.5 * legs, b: -0.5 * legs}
    sym = spec.symbols[0]
    c, lc = close[sym], logc[sym]
    if family == "tsmom":
        signal = np.sign(lc - lc.shift(d["lookback"]))
    elif family == "ma":
        fast = c.rolling(d["fast"]).mean()
        signal = np.sign(fast - c.rolling(d["slow"]).mean())
    elif family == "breakout":
        n = d["lookback"]
        hi, lo = panel.high[sym].rolling(n).max().shift(1), panel.low[sym].rolling(n).min().shift(1)
        mid_hi = panel.high[sym].rolling(n // 2).max().shift(1)
        mid_lo = panel.low[sym].rolling(n // 2).min().shift(1)
        raw = pd.Series(np.nan, index=s.index)
        raw[c > hi] = 1.0
        raw[c < lo] = -1.0
        state, out = 0.0, []
        for value, px, up, down in zip(raw.to_numpy(), c.to_numpy(), mid_hi.to_numpy(),
                                       mid_lo.to_numpy()):  # fmt: skip
            if not np.isnan(value):
                state = value
            elif (state > 0 and px < down) or (state < 0 and px > up):
                state = 0.0
            out.append(state)
        return {sym: side * pd.Series(out, index=s.index)}
    elif family == "reversal":
        z = (lc - lc.shift(d["lookback"])) / (vol[sym] * np.sqrt(d["lookback"]))
        entry = pd.Series(0.0, index=s.index)
        entry[z < -d["k"]] = 1.0
        entry[z > d["k"]] = -1.0
        held = entry.replace(0.0, np.nan).ffill(limit=d["hold"] - 1).fillna(0.0)
        return {sym: side * held}
    elif family == "turn_of_month":
        dates = pd.to_datetime(s.index)
        month = dates.to_period("M")
        left = pd.Series(1, index=s.index).groupby(month).cumsum()
        size = left.groupby(month).transform("max")
        to_end = (size - left).to_numpy()
        day = left.to_numpy()
        # Decided at the close: hold from `before` sessions before month end through `after`.
        hold_ = (to_end < d["before"]) | (day < d["after"])
        return {sym: side * pd.Series(hold_.astype(float), index=s.index)}
    else:
        raise ValueError(f"Unknown daily family {family}")
    signal = signal.fillna(0.0)
    if d["mode"] == "long_flat":
        signal = signal.clip(lower=0)
    return {sym: side * on_schedule(signal, s, d["rebalance"])}
