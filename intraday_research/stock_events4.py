"""Single-stock strategy factory, round 4: mid and small caps from the listed universe.

The universe is `listed_universe`: on each session, the US common stocks ranked 501 to
1,500 by trailing dollar volume, delisted names included. Each security's peers are the 10
other members whose daily returns were most correlated with its own over the 252 sessions
before the month, fixed for the month. Costs are per stock: half the bid-ask spread
estimated from daily high, low and close (Abdi and Ranaldo, 2017), with a floor. A position
in a security whose bars end is closed at its last close, less a haircut on longs in the
stress and harsh scenarios. The statistics and gates are round 1's (`stock_events`). The
registration (`config/stock_events_round4.json`) fixes every rule before any return is
computed; development runs first, and a variant reaches the held-out years only if it
passed, once, behind a receipt written before the run.
"""

import argparse
import itertools
import json
from pathlib import Path

import numpy as np
import pandas as pd

from intraday_research import listed_universe as lu
from intraday_research import stock_events as se
from intraday_research import stock_events2 as s2
from intraday_research.market_data import digest, write_json
from intraday_research.stock_groups import sessions

REGISTRATION = "config/stock_events_round4.json"
OUT = Path("runs/stock-events-round4")
VARIANTS = ["K1-peer-breakaway", "K2-peer-breakaway-shorts", "K3-learned-ranker"]
FIELDS = ["open", "high", "low", "close", "raw_close", "volume"]


# Universe


def check(reg):
    """Every input file against its registered hash."""
    for key, path in reg["data"]["hashes"].items():
        if digest(path) != reg["data"]["sha256"][key]:
            raise ValueError(f"{path} does not match the registered hash")


def load_universe(reg):
    """Sessions, the member mask and price panels for every security that is ever a member,
    and SPY's returns."""
    d = reg["data"]
    days = sessions(reg["periods"]["first_session"], reg["periods"]["heldout"][1])
    table = lu.symbol_table(d["snapshots"])
    changes, splits = lu.read_changes([d["changes"]])
    raw = pd.read_parquet(Path(d["bars"]) / "bars.parquet")
    bars, span, history, _ = lu.securities(raw, table, days, changes, splits)
    u = reg["universe"]
    member = lu.universe(bars, span, history, days, u["first_rank"], u["last_rank"])[0]
    member = member.loc[:, member.any()]
    px = {f: lu.panel(bars, member.columns, days, f) for f in FIELDS}
    spy = pd.read_parquet(d["spy"])
    spy.index = spy.timestamp.dt.tz_convert("America/New_York").dt.date.astype(str)
    return days, member, px, spy.close.reindex(days).pct_change(), span.loc[member.columns]


# Costs


def half_spread(px, window=60, cap=0.05):
    """Sessions x securities: half the effective spread from the close-high-low estimator
    of Abdi and Ranaldo (2017), over the `window` sessions through each close. Each term
    pairs a session's close and mid-range with the next session's mid-range."""
    c = np.log(px["close"])
    eta = (np.log(px["high"]) + np.log(px["low"])) / 2
    term = (c.shift(1) - eta.shift(1)) * (c.shift(1) - eta)
    s2_ = 4 * term.rolling(window, min_periods=int(window * 0.8)).mean()
    return (np.sqrt(s2_.clip(lower=0)) / 2).clip(upper=cap)


def slippage(h, scenario, costs):
    """Per side, as a fraction: the larger of a floor and a multiple of the half-spread."""
    if scenario == "gross":
        return h * 0.0
    sc = "base" if scenario == "delay" else scenario
    rule = costs["slippage"][sc]
    return np.maximum(rule["floor_bps"] / 1e4, rule["half_spread_multiple"] * h.fillna(0.0))


# Peers


def month_starts(days):
    return [i for i in range(len(days)) if i == 0 or days[i][:7] != days[i - 1][:7]]


def peer_sets(ret, member, start, k=10, lookback=252, min_obs=200, rng=None):
    """Members on session `start` and, for each, the column indices of its `k` peers: the
    other members whose daily returns over the `lookback` sessions before `start` were most
    correlated with its own. A member with fewer than `min_obs` returns gets none. With
    `rng`, peers are drawn at random from the other members (the control)."""
    cols = np.flatnonzero(member.iloc[start].to_numpy())
    window = ret.iloc[max(0, start - lookback) : start, cols].to_numpy()
    ok = np.isfinite(window).sum(axis=0) >= min_obs
    cols = cols[ok]
    if len(cols) <= k:
        return cols, np.empty((len(cols), 0), int)
    if rng is not None:
        peers = np.array([rng.choice(np.delete(np.arange(len(cols)), i), k, replace=False)
                          for i in range(len(cols))])  # fmt: skip
        return cols, cols[peers]
    x = window[:, ok]
    x = np.where(np.isfinite(x), x - np.nanmean(x, axis=0), 0.0)
    x = x / np.linalg.norm(x, axis=0)
    corr = x.T @ x
    np.fill_diagonal(corr, -np.inf)
    top = np.argpartition(-corr, k, axis=1)[:, :k]
    return cols, cols[top]


def peer_frames(ret, gap, member, days, rules, rng=None):
    """Sessions x securities: each member's return and overnight gap less the mean of its
    month's peers that have one (at least `min_peers`), and the breakaway z: the sum of the
    last `window` excess returns over the standard deviation of excess returns in the 60
    sessions ending `window` sessions earlier, times the square root of `window`. Each month
    uses its own peers for every session it needs, so z never mixes two peer sets."""
    p, b = rules["peers"], rules["breakaway"]
    w = b["window"]
    R, G = ret.to_numpy(), gap.to_numpy()
    shape = R.shape
    ex, gx, zz = np.full(shape, np.nan), np.full(shape, np.nan), np.full(shape, np.nan)
    starts = month_starts(days) + [len(days)]
    for s, e in itertools.pairwise(starts):
        cols, peers = peer_sets(ret, member, s, p["k"], p["lookback"], p["min_obs"], rng)
        if peers.shape[1] == 0:
            continue
        lo = max(0, s - 60 - w - 1)
        pos = {c: i for i, c in enumerate(cols)}
        A = np.zeros((len(cols), len(cols)))
        for i, row in enumerate(peers):
            A[i, [pos[c] for c in row]] = 1.0
        out = []
        for X in (R, G):
            x = X[lo:e][:, cols]
            have = np.isfinite(x)
            n = have.astype(float) @ A.T
            mean = np.where(have, x, 0.0) @ A.T / np.where(n > 0, n, np.nan)
            out.append(np.where(have & (n >= p["min_peers"]), x - mean, np.nan))
        exw = pd.DataFrame(out[0])
        move = exw.rolling(w, min_periods=w).sum()
        scale = exw.rolling(60, min_periods=50).std().shift(w) * np.sqrt(w)
        z = (move / scale).to_numpy()
        k0 = s - lo
        ex[s:e, cols] = out[0][k0:]
        gx[s:e, cols] = out[1][k0:]
        zz[s:e, cols] = z[k0:]
    return tuple(pd.DataFrame(a, index=ret.index, columns=ret.columns) for a in (ex, gx, zz))


def breakaway_signals(ex, gx, z, elig, rules, side=None):
    """{session index: [(security, side, |z|)]}: fade excess moves of `threshold` or more
    against the peers, skipping moves made mostly by overnight gaps (round 1's B1). With
    `side`, only that side is kept."""
    b = rules["breakaway"]
    w = b["window"]
    move = ex.rolling(w, min_periods=w).sum()
    g = gx.rolling(w, min_periods=w).sum()
    gap_led = (np.sign(g) == np.sign(move)) & (g.abs() > 0.5 * move.abs())
    hit = (z.abs() >= b["threshold"]) & ~gap_led & elig
    Z = z.to_numpy()
    sig = {}
    for d, t in zip(*np.nonzero(hit.to_numpy())):
        s = -int(np.sign(Z[d, t]))
        if side is None or s == side:
            sig.setdefault(int(d), []).append((z.columns[t], s, abs(float(Z[d, t]))))
    return sig


# Learned ranker


def ranker_features(px, ret, spy, ex, h):
    """Round 2's price and volume inputs, with the peer-relative returns from correlation
    peers and the estimated half-spread; no news, filing or short-sale inputs."""
    C, O, H, L, V = (px[k] for k in ["close", "open", "high", "low", "volume"])
    lr = np.log1p(ret)
    Cf = C.ffill()
    rng1 = (H - L) / C
    dollar = (px["raw_close"] * V).rolling(60, min_periods=40).mean().shift(1)
    vprev = V.shift(1)
    vmed = V.rolling(50, min_periods=40).median().shift(2)
    s = spy.reindex(ret.index)
    mean_rs = ret.mul(s, axis=0).rolling(120, min_periods=100).mean()
    mean_r = ret.rolling(120, min_periods=100).mean()
    cov = mean_rs - mean_r.mul(s.rolling(120, min_periods=100).mean(), axis=0)
    var = s.rolling(120, min_periods=100).var(ddof=0)
    up = Cf.diff().clip(lower=0).ewm(alpha=0.5, min_periods=2).mean()
    dn = (-Cf.diff().clip(upper=0)).ewm(alpha=0.5, min_periods=2).mean()
    return {
        "r1": ret, "r5": lr.rolling(5, min_periods=4).sum(),
        "r20": lr.rolling(20, min_periods=16).sum(), "r60": lr.rolling(60, min_periods=50).sum(),
        "momentum_120_ex_20": lr.rolling(120, min_periods=100).sum()
        - lr.rolling(20, min_periods=16).sum(),
        "gap": O / C.shift(1) - 1, "range1": rng1, "range5": rng1.rolling(5, min_periods=4).mean(),
        "vol20": ret.rolling(20, min_periods=16).std(),
        "vol60": ret.rolling(60, min_periods=50).std(),
        "dist200": Cf / Cf.rolling(200, min_periods=190).mean() - 1,
        "rsi2": 100 - 100 / (1 + up / dn.replace(0, np.nan)),
        "volume_z_prev": (np.log(vprev) - np.log(vmed)).replace([np.inf, -np.inf], np.nan),
        "log_dollar_volume_60": np.log(dollar),
        "beta120": cov.div(var, axis=0),
        "peer_r1": ex, "peer_r5": ex.rolling(5, min_periods=4).sum(),
        "half_spread": h,
    }  # fmt: skip


# Account


def simulate(days, close, open_, signals, rules, scenario, fill, slip, last_bar):
    """Daily account from `signals[d]`, a list of (security, side, score) decided at close
    d, best score first, at most `entries_per_side` new positions of each side a session.
    Costs per side are `slip` (sessions x securities) plus the sell fee; shorts pay borrow.
    A position whose security has no bar after `last_bar` is closed at its last close on
    the next session, longs less the scenario's delisting haircut."""
    pos, costs = rules["positions"], rules["costs"]
    sc = "base" if scenario == "delay" else scenario
    sell_fee = 0.0 if scenario == "gross" else costs["sell_fee_bps"] / 1e4
    borrow = 0.0 if scenario == "gross" else costs["borrow"][sc]
    haircut = 0.0 if scenario == "gross" else costs["delisting_haircut"][sc]
    per_side = pos.get("entries_per_side")
    C, O, S = close.to_numpy(), open_.to_numpy(), slip.to_numpy()
    col = {t: i for i, t in enumerate(close.columns)}
    stamps = pd.to_datetime(pd.Index(days))
    nights = np.r_[1, (stamps[1:] - stamps[:-1]).days.to_numpy()]
    equity, book, pending = 1.0, se.Book(), None
    last = np.full(C.shape[1], np.nan)
    rows = []

    def trade(orders, px, at):
        exits, entries = orders
        traded = cost = 0.0
        for t in exits:
            if t in book:
                v = book.value.pop(t)
                book.age.pop(t)
                traded += abs(v)
                cost += abs(v) * S[at, col[t]] + (v * sell_fee if v > 0 else 0.0)
        taken = {1: 0, -1: 0}
        for t, side, _ in entries:
            if len(book) >= pos["max_positions"]:
                break
            if per_side is not None and taken[side] >= per_side:
                continue
            if t in book or not np.isfinite(px[col[t]]):
                continue
            v = side * pos["weight"] * equity
            book.value[t], book.age[t] = v, 0
            taken[side] += 1
            traded += abs(v)
            cost += abs(v) * S[at, col[t]] + (-v * sell_fee if v < 0 else 0.0)
        return traded, cost

    for d in range(len(days)):
        start, traded, cost, lost = equity, 0.0, 0.0, 0.0
        for t in [t for t in book.value if last_bar[col[t]] < d]:
            v = book.value.pop(t)
            book.age.pop(t)
            loss = haircut * v if v > 0 else 0.0
            equity -= loss
            lost += loss
        mark_from = last
        if pending is not None:
            opened = np.where(np.isfinite(O[d]), O[d], last)
            equity += se.mark(book, last, opened, col)
            t1, c1 = trade(pending, O[d], d)
            traded, cost = t1, c1
            equity -= c1
            mark_from = opened
        pnl = se.mark(book, mark_from, C[d], col)
        carry = borrow / 360 * nights[d] * sum(-v for v in book.value.values() if v < 0)
        equity += pnl - carry
        last = np.where(np.isfinite(C[d]), C[d], last)
        for t in book.age:
            book.age[t] += 1
        exits = [t for t, a in book.age.items() if a >= pos["hold_sessions"]]
        orders = (exits, sorted(signals.get(d, []), key=lambda e: -e[2]))
        pending = None
        if fill == "close":
            t2, c2 = trade(orders, C[d], d)
            traded, cost = traded + t2, cost + c2
            equity -= c2
        else:
            pending = orders
        rows.append({"date": days[d], "equity_start": start, "equity": equity,
                     "traded": traded, "costs": cost, "borrow": carry, "delisted": lost,
                     "long": sum(v for v in book.value.values() if v > 0),
                     "short": -sum(v for v in book.value.values() if v < 0),
                     "positions": len(book)})  # fmt: skip
    out = pd.DataFrame(rows).set_index("date")
    out["return"] = out.equity / out.equity_start - 1
    return out


# Runs


class Study:
    """The universe, returns, eligibility, half-spreads and peer frames, loaded once."""

    def __init__(self, reg):
        check(reg)
        self.reg = reg
        self.days, self.member, self.px, self.spy, self.span = load_universe(reg)
        close = self.px["close"]
        self.ret = close.pct_change(fill_method=None)
        self.gap = self.px["open"] / close.shift(1) - 1
        self.h = half_spread(self.px)
        self.elig = self.member & close.notna() & self.h.notna()
        idx = np.arange(len(self.days))[:, None]
        self.last_bar = np.where(close.notna().to_numpy(), idx, -1).max(axis=0)
        self.frames = peer_frames(self.ret, self.gap, self.member, self.days, reg)

    def window(self, phase):
        return self.reg["periods"][phase]


def rules(reg, variant):
    spec = reg["variants"][variant]
    return {"positions": {**reg["positions"], **spec["positions"]}, "costs": reg["costs"]}


def signals(study, variant, years, rng=None):
    reg = study.reg
    if variant.startswith(("K1", "K2")):
        frames = (study.frames if rng is None
                  else peer_frames(study.ret, study.gap, study.member, study.days, reg, rng))  # fmt: skip
        side = reg["variants"][variant].get("side")
        return breakaway_signals(*frames, study.elig, reg, side)
    spec = reg["learned"]
    if not hasattr(study, "ranked"):
        feats = ranker_features(study.px, study.ret, study.spy, study.frames[0], study.h)
        study.ranked, study.first = s2.ranked_features(feats, study.elig)
        study.target = s2.forward_target(study.ret, study.elig, spec["numbers"]["horizon"])
    model = {k: v for k, v in spec["model"].items() if k != "kind"}
    return s2.learned_signals(study.ranked, study.first, study.target, study.elig, study.days,
                              years, model, spec["numbers"], rng)  # fmt: skip


def run(study, variant, phase, scenarios, controls=False):
    lo, hi = study.reg["variants"][variant]["windows"][phase]
    days = study.days
    i0, i1 = days.index(lo), days.index(hi) + 1
    years = sorted({d[:4] for d in days[i0:i1]})
    sig = signals(study, variant, years)
    close, open_ = study.px["close"].iloc[:i1], study.px["open"].iloc[:i1]
    rule = rules(study.reg, variant)
    out = {"returns": {}, "turnover": {}, "exposure": {}, "delisted": {}}
    for sc in scenarios:
        fill = "open" if sc == "delay" else "close"
        slip = slippage(study.h.iloc[:i1], sc, study.reg["costs"])
        r = simulate(days[:i1], close, open_, sig, rule, sc, fill, slip, study.last_bar)
        part = r.iloc[i0:]
        out["returns"][sc] = part["return"]
        out["turnover"][sc] = float(part.traded.sum() / part.equity.mean() / ((i1 - i0) / 252))
        out["exposure"][sc] = float(((part.long + part.short) / part.equity).mean())
        out["delisted"][sc] = float(part.delisted.sum())
    out["signals"] = int(sum(len(v) for d, v in sig.items() if i0 <= d < i1))
    if controls:
        out["controls"] = []
        gross = slippage(study.h.iloc[:i1], "gross", study.reg["costs"])
        for seed in range(se.SEEDS):
            s = signals(study, variant, years, np.random.default_rng(seed))
            out["controls"].append(simulate(days[:i1], close, open_, s, rule, "gross", "close",
                                            gross, study.last_bar)["return"].iloc[i0:])  # fmt: skip
    return out


def profile(study):
    """Inputs every variant shares, by year: members, eligible members, the median
    half-spread among them, and exits of members."""
    year = study.member.index.str[:4]
    h = study.h.where(study.elig)
    out = {}
    for y in sorted(set(year)):
        rows = year == y
        out[y] = {"members_per_session": float(study.member[rows].sum(axis=1).median()),
                  "eligible_per_session": float(study.elig[rows].sum(axis=1).median()),
                  "median_half_spread_bps": float(np.nanmedian(h[rows].to_numpy()) * 1e4)
                  if study.elig[rows].any().any() else None,
                  "peer_z_per_session": float(study.frames[2][rows].notna().sum(axis=1).median())}  # fmt: skip
    return out


def development(study, variants, out):
    results = {"profile": profile(study)}
    for v in variants:
        res = run(study, v, "development", ["gross", "base", "stress", "delay"], True)
        gross = res["returns"]["gross"]
        beaten = int(sum(gross.mean() > c.mean() for c in res["controls"]))
        results[v] = {"passes_development": beaten == se.SEEDS, "controls_beaten": beaten,
                      "window": study.reg["variants"][v]["windows"]["development"],
                      "gross_mean_bp": gross.mean() * 1e4,
                      "control_mean_bp": [round(c.mean() * 1e4, 3) for c in res["controls"]],
                      "summary": {sc: se.summary(r, study.spy) for sc, r in res["returns"].items()},
                      "yearly_base": se.yearly(res["returns"]["base"]),
                      "turnover": res["turnover"], "exposure": res["exposure"],
                      "delisted": res["delisted"], "signals": res["signals"]}  # fmt: skip
        print(f"{v}: beats {beaten}/{se.SEEDS} controls; gross "
              f"{results[v]['gross_mean_bp']:.2f} bp/day", flush=True)  # fmt: skip
    path = out / "development.json"
    old = json.loads(path.read_text()) if path.exists() else {}
    write_json(path, {**old, **results})
    return results


def heldout(study, variants, out):
    dev = json.loads((out / "development.json").read_text())
    receipt_path = out / "heldout-receipt.json"
    receipt = json.loads(receipt_path.read_text()) if receipt_path.exists() else {}
    results = {}
    for v in variants:
        if not dev.get(v, {}).get("passes_development"):
            raise ValueError(f"{v} did not pass development; it is not run on the held-out years")
        if v in receipt:
            raise ValueError(f"{v} was already run on the held-out years ({receipt[v]})")
        receipt[v] = pd.Timestamp.now(tz="UTC").isoformat()
        write_json(receipt_path, receipt)
        lo, hi = study.reg["variants"][v]["windows"]["heldout"]
        halves = [(lo, "2023-06-30"), ("2023-07-01", hi)]
        res = run(study, v, "heldout", ["gross", "base", "stress", "harsh", "delay"])
        stress = res["returns"]["stress"]
        stat = se.summary(stress, study.spy, halves)
        results[v] = {"summary": {sc: se.summary(r, study.spy) for sc, r in res["returns"].items()},
                      "stress": stat, "yearly_stress": se.yearly(stress),
                      "gates": se.gates(stat, study.reg), "turnover": res["turnover"],
                      "delisted": res["delisted"], "signals": res["signals"]}  # fmt: skip
    path = out / "heldout.json"
    old = json.loads(path.read_text()) if path.exists() else {}
    write_json(path, {**old, **results, "variants_registered": len(VARIANTS)})
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("phase", choices=["development", "heldout"])
    parser.add_argument("--variants", nargs="+", required=True)
    parser.add_argument("--out", default=str(OUT))
    args = parser.parse_args()
    unknown = set(args.variants) - set(VARIANTS)
    if unknown:
        raise ValueError(f"Unknown variants {sorted(unknown)}")
    reg = json.loads(Path(REGISTRATION).read_text())
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    write_json(out / f"{args.phase}-run.json", {
        "registration_sha256": digest(REGISTRATION), "code_sha256": digest(__file__),
        "universe_code_sha256": digest(lu.__file__), "round1_code_sha256": digest(se.__file__),
        "round2_code_sha256": digest(s2.__file__), "variants": args.variants,
        "started": pd.Timestamp.now(tz="UTC").isoformat()})  # fmt: skip
    study = Study(reg)
    (development if args.phase == "development" else heldout)(study, args.variants, out)


if __name__ == "__main__":
    main()
