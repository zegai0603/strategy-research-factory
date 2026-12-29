"""Registered stock relationships study: residual mean reversion and pairs on S&P 500 members.

Residual variants follow Avellaneda and Lee (2010): at each close, principal components of
the last 252 sessions' returns of eligible members give factor returns; each stock's last 60
returns are regressed on them, the cumulative residual is fitted as a mean-reverting AR(1),
and its s-score opens and closes long and short positions at fixed bands. The pairs variant
follows Gatev, Goetzmann and Rouwenhorst (2006): each month end, the 20 member pairs with the
closest normalized price paths over 252 sessions (excluding share classes of one company,
whose returns correlate above 0.95) are traded until the sixth following month end, opening
at a two-sigma spread and closing when the prices cross; six monthly portfolios overlap.

Targets decided at close t are traded at open t+1 in the daily factory account. One run
covers development (2017-2022) and validation (2023-2025) and requires the registration and
sources to be committed first; nothing after 2025 is read.
"""

import argparse
import json
from pathlib import Path
from types import SimpleNamespace

import exchange_calendars as xc
import numpy as np
import pandas as pd

from intraday_research.factory_data import read_daily
from intraday_research.factory_strategies import rebalance_days
from intraday_research.fixed_portfolio import committed
from intraday_research.market_data import digest, write_json
from intraday_research.project import source_hashes
from intraday_research.stock_universe import (
    LAST_DAY,
    members,
    read_membership,
    read_stocks,
    splice,
    stock_returns,
)
from intraday_research.strategy_factory import sharpe, simulate_daily_account, summarize

REGISTRATION = "config/stock_relationships.json"
SOURCES = [
    "intraday_research/stock_relationships.py",
    "intraday_research/stock_universe.py",
    "intraday_research/strategy_factory.py",
    REGISTRATION,
    "uv.lock",
]
SCENARIOS = ["base", "stress", "delay"]


def load_study(reg):
    """Member mask, close-to-close returns, next-open returns and an account panel."""
    periods = reg["periods"]
    end = periods["validation"][1]
    if end > LAST_DAY:
        raise ValueError(f"Stock data after {LAST_DAY} are reserved")
    if digest(reg["membership"]["path"]) != reg["membership"]["sha256"]:
        raise ValueError("Membership file does not match the registered hash")
    days = [str(d.date()) for d in xc.get_calendar("XNYS").sessions_in_range(
        periods["first_session"], end)]  # fmt: skip
    mask = members(read_membership(reg["membership"]["path"]), days)
    total, switch = splice(read_stocks(reg["data"]["total_return"], "all"), mask)
    price, _ = splice(read_stocks(reg["data"]["price"], "split"), mask)
    cc = stock_returns(total["close"], switch)
    oo = stock_returns(total["open"], switch).shift(-1)
    split = pd.Series("warmup", index=days)
    for name in ["development", "validation"]:
        lo, hi = periods[name]
        split[(split.index >= lo) & (split.index <= hi)] = name
    sessions = pd.DataFrame({"split": split})
    opens = price["open"].ffill().fillna(1.0)
    panel = SimpleNamespace(sessions=sessions, open=opens, symbols=list(mask.columns))
    engine = SimpleNamespace(panel=panel, ret=np.nan_to_num(oo.to_numpy()))
    return SimpleNamespace(mask=mask, cc=cc, engine=engine, sessions=sessions)


def residual_scores(cc, mask, factors, rules, eligibility):
    """s-scores at each close from returns through that close; NaN where not eligible."""
    R, M = cc.to_numpy(), mask.to_numpy()
    T, N = R.shape
    H, W = eligibility["history"], rules["window"]
    missing = np.vstack([np.zeros(N), np.cumsum(np.isnan(R), 0)])
    b_max = np.exp(-1 / rules["max_reversion_days"])
    S = np.full((T, N), np.nan)
    for t in range(H - 1, T):
        gaps = missing[t + 1] - missing[t + 1 - H]
        idx = np.flatnonzero(
            M[t] & ~np.isnan(R[t]) & (gaps <= eligibility["max_missing_share"] * H)
        )
        X = np.nan_to_num(R[t + 1 - H : t + 1, idx])
        sd = X.std(0, ddof=1)
        idx, X, sd = idx[sd > 0], X[:, sd > 0], sd[sd > 0]
        if len(idx) < 4 * factors + 20:
            continue
        Z = (X - X.mean(0)) / sd
        vecs = np.linalg.eigh(Z.T @ Z / (H - 1))[1][:, -factors:]
        F = X @ (vecs / sd[:, None])
        A = np.column_stack([np.ones(W), F[-W:]])
        Y = X[-W:]
        eps = Y - A @ np.linalg.lstsq(A, Y, rcond=None)[0]
        cum = np.cumsum(eps, 0)
        x0, x1 = cum[:-1], cum[1:]
        d0 = x0 - x0.mean(0)
        b = (d0 * (x1 - x1.mean(0))).sum(0) / (d0**2).sum(0)
        a = x1.mean(0) - b * x0.mean(0)
        ok = (b > 0) & (b < b_max)
        if ok.sum() < 20:
            continue
        noise = (x1 - a - b * x0).var(0, ddof=1)
        m = a / (1 - b)
        sigma = np.sqrt(noise[ok] / (1 - b[ok] ** 2))
        S[t, idx[ok]] = -(m[ok] - m[ok].mean()) / sigma
    return S


def band_weights(S, rules):
    """Open and close long/short states at the registered bands; equal weight per side."""
    T, N = S.shape
    state = np.zeros(N)
    out = np.zeros((T, N))
    for t in range(T):
        s = S[t]
        valid = ~np.isnan(s)
        state[~valid] = 0
        flat = (state == 0) & valid
        state[flat & (s < rules["open_long"])] = 1
        state[flat & (s > rules["open_short"])] = -1
        state[(state == 1) & (s > rules["close_long"])] = 0
        state[(state == -1) & (s < rules["close_short"])] = 0
        longs, shorts = (state == 1).sum(), (state == -1).sum()
        if min(longs, shorts) >= rules["min_positions_per_side"]:
            out[t] = np.where(state == 1, rules["side_weight"] / longs, 0.0) + np.where(
                state == -1, -rules["side_weight"] / shorts, 0.0)  # fmt: skip
    return out


def relabelled(S, seed):
    """Control scores: each stock takes another stock's scores, only while itself eligible."""
    perm = np.random.default_rng(seed).permutation(S.shape[1])
    return np.where(np.isnan(S), np.nan, S[:, perm])


def closest_pairs(P, count, max_corr, rng=None):
    """The `count` pairs with the smallest summed squared distance, or random pairs; pairs
    whose daily returns correlate above `max_corr` (share classes of one company) are skipped."""
    i, j = np.triu_indices(P.shape[1], 1)
    if rng is not None:
        order = rng.permutation(len(i))
    else:
        sq = (P**2).sum(0)
        ssd = sq[i] + sq[j] - 2 * (P.T @ P)[i, j]
        near = np.argpartition(ssd, 10 * count)[: 10 * count]
        order = near[np.argsort(ssd[near])]
    r = np.diff(np.log(P), axis=0)
    keep = []
    for k in order:
        if np.corrcoef(r[:, i[k]], r[:, j[k]])[0, 1] <= max_corr:
            keep.append(k)
        if len(keep) == count:
            break
    keep = np.array(keep)
    return i[keep], j[keep]


def pair_weights(cc, mask, rules, count, seed=None):
    """Overlapping monthly pair portfolios; each leg is 1/(count x portfolios) of equity."""
    R, M = cc.to_numpy(), mask.to_numpy()
    T, N = R.shape
    H, months = rules["formation"], rules["trading_months"]
    leg = 1 / (count * months)
    rng = np.random.default_rng(seed) if seed is not None else None
    month_end = rebalance_days(pd.DataFrame(index=cc.index), 21).to_numpy()
    month_end[-1] = False
    ends = np.r_[np.flatnonzero(month_end), [T - 1] * months]
    books, out = [], np.zeros((T, N))
    for t in range(T):
        for book in books:
            r = R[t, book["i"]], R[t, book["j"]]
            alive = ~np.isnan(r[0]) & ~np.isnan(r[1]) & M[t, book["i"]] & M[t, book["j"]]
            book["alive"] &= alive
            book["pi"] *= 1 + np.nan_to_num(r[0])
            book["pj"] *= 1 + np.nan_to_num(r[1])
            d = book["pi"] - book["pj"]
            s = book["state"]
            s[(s == -1) & (d <= 0)] = 0
            s[(s == 1) & (d >= 0)] = 0
            s[(s == 0) & (d > rules["open_sigma"] * book["sigma"])] = -1
            s[(s == 0) & (d < -rules["open_sigma"] * book["sigma"])] = 1
            s[~book["alive"] | (t == book["stop"])] = 0
            np.add.at(out[t], book["i"], s * leg)
            np.add.at(out[t], book["j"], -s * leg)
        books = [b for b in books if t < b["stop"]]
        if month_end[t] and t >= H:
            ok = M[t] & ~np.isnan(R[t + 1 - H : t + 1]).any(0)
            idx = np.flatnonzero(ok)
            P = np.cumprod(1 + R[t + 1 - H : t + 1, idx], 0)
            a, b = closest_pairs(P, count, rules["max_return_correlation"], rng)
            stop = ends[np.searchsorted(ends, t) + months]
            books.append({"start": t, "stop": stop, "i": idx[a], "j": idx[b], "pi": P[-1, a].copy(),
                          "pj": P[-1, b].copy(), "sigma": (P[:, a] - P[:, b]).std(0, ddof=1),
                          "state": np.zeros(len(a)), "alive": np.ones(len(a), bool)})  # fmt: skip
    return out


def gross_sharpe(weights, engine, sessions, split):
    held = np.vstack([np.zeros((1, weights.shape[1])), weights[:-1]])
    r = pd.Series((held * engine.ret).sum(1), index=sessions.index)
    return sharpe(r[sessions.split == split])


def spy_returns(reg, sessions):
    spy = read_daily(reg["data"]["benchmark"], ["SPY"], "all", reg["holdout"]["window"])["open"]
    o = spy.SPY.reindex(sessions.index)
    return o.shift(-1) / o - 1


def evaluate(name, variant, study, reg):
    if variant["family"] == "residual":
        S = residual_scores(study.cc, study.mask, variant["factors"], reg["residual"],
                            reg["eligibility"])  # fmt: skip
        weights = band_weights(S, reg["residual"])
        control = lambda k: band_weights(relabelled(S, k), reg["residual"])
    else:
        weights = pair_weights(study.cc, study.mask, reg["pairs"], variant["pairs"])
        control = lambda k: pair_weights(study.cc, study.mask, reg["pairs"],
                                         variant["pairs"], k)  # fmt: skip
    if np.abs(weights).sum(1).max() > reg["portfolio"]["max_gross"] + 1e-9:
        raise ValueError(f"{name} exceeds the registered gross cap")
    plan = {"costs": reg["costs"], "portfolio": reg["portfolio"]}
    daily = {k: simulate_daily_account(study.engine, weights, plan, k) for k in SCENARIOS}
    gross = {s: round(gross_sharpe(weights, study.engine, study.sessions, s), 3)
             for s in ["development", "validation"]}  # fmt: skip
    null = [round(gross_sharpe(control(k), study.engine, study.sessions, "validation"), 3)
            for k in range(reg["controls"]["seeds"])]  # fmt: skip
    return weights, daily, {"accounts": {k: summarize(v) for k, v in daily.items()},
                            "gross_sharpe": gross, "control_gross_sharpe": null}  # fmt: skip


def checks(result, spy, rules):
    stress = result["accounts"]["stress"]["validation"]
    base = result["daily"]["base"]
    v = base.split == "validation"
    corr = float(np.corrcoef(base["return"][v], spy[v].fillna(0))[0, 1])
    return {
        "validation_stress_sharpe": stress["sharpe"] >= rules["min_validation_stress_sharpe"],
        "validation_stress_net_pnl_positive": stress["net_pnl"] > 0,
        "spy_correlation": abs(corr) <= rules["max_abs_spy_correlation"],
        "beats_every_control": result["gross_sharpe"]["validation"]
        > max(result["control_gross_sharpe"]),
    }, round(corr, 3)


def run(out, registration=REGISTRATION):
    out = Path(out)
    if out.exists():
        raise ValueError(f"Output directory already exists: {out}")
    if not committed(SOURCES[:-1]):
        raise ValueError("Commit the registration and sources before the run")
    reg = json.loads(Path(registration).read_text())
    study = load_study(reg)
    spy = spy_returns(reg, study.sessions)
    out.mkdir(parents=True)
    write_json(out / "sources.json", source_hashes(SOURCES))
    summary = {"universe": {"tickers": len(study.mask.columns),
                            "member_sessions": int(study.mask.to_numpy().sum())},
               "variants": {}}  # fmt: skip
    for name, variant in reg["variants"].items():
        _, daily, result = evaluate(name, variant, study, reg)
        for k, frame in daily.items():
            frame.to_csv(out / f"{name}_{k}.csv")
        result["checks"], result["spy_correlation"] = checks({**result, "daily": daily}, spy,
                                                             reg["pass"])  # fmt: skip
        result["passes"] = all(result["checks"].values())
        summary["variants"][name] = result
        write_json(out / "summary.json", summary)
        print(name, json.dumps({k: result[k] for k in ["gross_sharpe", "checks", "passes"]}),
              flush=True)  # fmt: skip
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", required=True)
    run(parser.parse_args().out)


if __name__ == "__main__":
    main()
