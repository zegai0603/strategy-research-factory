"""Registered slow factor study: monthly momentum and low-volatility baskets of S&P 500 members.

At each month-end close, eligible members are ranked by 12-1 momentum (total return over the
last 252 sessions excluding the latest 21; Jegadeesh and Titman 1993) and by low volatility
(standard deviation of the last 252 daily returns; Blitz and van Vliet 2007), or by the
average of both percentile ranks. The 50 best are bought in equal weight at the next open and
held without trading until the next month end; the long-short variant also sells the 50 worst
short. Long-only baskets are judged against an equal-weight basket of every eligible member on
the same schedule and costs, and the long-short basket on its own, in the daily factory
account. One run covers development (2017-2022) and validation (2023-2025) and requires the
registration and sources to be committed first; nothing after 2025 is read.
"""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from intraday_research.factory_strategies import rebalance_days
from intraday_research.fixed_portfolio import committed
from intraday_research.market_data import write_json
from intraday_research.project import source_hashes
from intraday_research.stock_relationships import load_study, spy_returns
from intraday_research.strategy_factory import sharpe, simulate_daily_account, summarize

REGISTRATION = "config/stock_factors.json"
SOURCES = [
    "intraday_research/stock_factors.py",
    "intraday_research/stock_relationships.py",
    "intraday_research/stock_universe.py",
    "intraday_research/strategy_factory.py",
    REGISTRATION,
    "uv.lock",
]
SCENARIOS = ["base", "stress", "delay"]


def month_ends(index):
    """Month-end sessions that have a next open inside the data."""
    out = rebalance_days(pd.DataFrame(index=index), 21).to_numpy()
    out[-1] = False
    return out


def factor_scores(cc, mask, factors, eligibility):
    """Momentum and low-volatility scores at each month-end close from returns through that
    close (higher is better); NaN on other sessions and for ineligible stocks."""
    R, M = cc.to_numpy(), mask.to_numpy()
    T, N = R.shape
    H, skip = eligibility["history"], factors["momentum"]["skip"]
    if {factors["momentum"]["lookback"], factors["low_volatility"]["lookback"]} != {H}:
        raise ValueError("Factor lookbacks must equal the eligibility history")
    missing = np.vstack([np.zeros(N), np.cumsum(np.isnan(R), 0)])
    mom, low = np.full((T, N), np.nan), np.full((T, N), np.nan)
    for t in np.flatnonzero(month_ends(cc.index)):
        if t < H - 1:
            continue
        gaps = missing[t + 1] - missing[t + 1 - H]
        ok = M[t] & ~np.isnan(R[t]) & (gaps <= eligibility["max_missing_share"] * H)
        if ok.sum() < eligibility["min_eligible"]:
            continue
        X = R[t + 1 - H : t + 1, ok]
        mom[t, ok] = np.prod(1 + np.nan_to_num(X[: H - skip]), 0) - 1
        low[t, ok] = -np.nanstd(X, 0, ddof=1)
    ranks = [pd.DataFrame(s).rank(axis=1, pct=True).to_numpy() for s in (mom, low)]
    return {"momentum": mom, "low_volatility": low, "combined": (ranks[0] + ranks[1]) / 2}


def select(score, count, long_short, side_weight, rng=None):
    """Month-end targets: equal weight in the `count` best (and short the `count` worst), or
    in random eligible stocks when `rng` is given; zero rows where nothing is eligible."""
    out = np.zeros(score.shape)
    for t in np.flatnonzero(~np.isnan(score).all(1)):
        idx = np.flatnonzero(~np.isnan(score[t]))
        order = rng.permutation(idx) if rng is not None else idx[np.argsort(-score[t, idx],
                                                                            kind="stable")]  # fmt: skip
        out[t, order[:count]] = side_weight / count
        if long_short:
            out[t, order[-count:]] = -side_weight / count
    return out


def equal_weight(score):
    """Month-end targets holding every eligible stock in equal weight."""
    live = ~np.isnan(score)
    n = live.sum(1, keepdims=True)
    return np.where(live, 1 / np.maximum(n, 1), 0.0)


def hold(targets, decided, ret):
    """Daily targets: new at each decision close, otherwise the held fractions after the
    session's open-to-open return, so the account does not trade between decisions."""
    out = np.zeros(targets.shape)
    for d in range(len(out)):
        if decided[d]:
            out[d] = targets[d]
        elif d > 0:
            grown = out[d - 1] * (1 + ret[d])
            out[d] = grown / (1 + out[d - 1] @ ret[d])
    return out


def gross_returns(weights, ret, index):
    held = np.vstack([np.zeros((1, weights.shape[1])), weights[:-1]])
    return pd.Series((held * ret).sum(1), index=index)


def split_sharpe(r, sessions, split):
    return round(sharpe(r[sessions.split == split]), 3)


def evaluate(variant, scores, study, reg, bench):
    """Accounts, gross Sharpes and random-stock controls for one registered variant."""
    ret, sessions = study.engine.ret, study.sessions
    score = scores[variant["score"]]
    decided = ~np.isnan(score).all(1)
    count = reg["selection"]["count"]

    def weights(rng=None):
        picks = select(score, count, variant["long_short"], variant["side_weight"], rng)
        return hold(picks, decided, ret)

    def gross(w):
        r = gross_returns(w, ret, sessions.index)
        return r if variant["long_short"] else r - bench["gross"]

    w = weights()
    if np.abs(w).sum(1).max() > reg["portfolio"]["max_gross"] + 1e-9:
        raise ValueError("Targets exceed the registered gross cap")
    plan = {"costs": reg["costs"], "portfolio": reg["portfolio"]}
    daily = {k: simulate_daily_account(study.engine, w, plan, k) for k in SCENARIOS}
    seeds = range(reg["controls"]["seeds"])
    return daily, {
        "accounts": {k: summarize(v) for k, v in daily.items()},
        "gross_sharpe": {
            s: split_sharpe(gross(w), sessions, s) for s in ["development", "validation"]
        },
        "control_gross_sharpe": [
            split_sharpe(gross(weights(np.random.default_rng(k))), sessions, "validation")
            for k in seeds
        ],
    }


def checks(variant, daily, result, bench, spy, rules):
    """Registered pass checks; long-only variants are judged on returns above the benchmark."""
    s = daily["base"].split
    dev, val = s == "development", s == "validation"
    base = daily["base"]["return"]
    corr = float(np.corrcoef(base[val], spy[val].fillna(0))[0, 1])
    stress = result["accounts"]["stress"]["validation"]
    beats = result["gross_sharpe"]["validation"] > max(result["control_gross_sharpe"])
    if variant["long_short"]:
        r = rules["long_short"]
        out = {
            "validation_stress_sharpe": stress["sharpe"] >= r["min_validation_stress_sharpe"],
            "validation_stress_net_pnl_positive": stress["net_pnl"] > 0,
            "development_base_sharpe_positive": sharpe(base[dev]) > 0,
            "spy_correlation": abs(corr) <= r["max_abs_spy_correlation"],
            "beats_every_control": beats,
        }
        return out, {"spy_correlation": round(corr, 3)}
    r = rules["long_only"]
    active = {k: daily[k]["return"] - bench["daily"][k]["return"] for k in ["base", "stress"]}
    above = stress["total_return"] - bench["accounts"]["stress"]["validation"]["total_return"]
    info = {
        "spy_correlation": round(corr, 3),
        "active_ir": {"development_base": round(sharpe(active["base"][dev]), 3),
                      "validation_stress": round(sharpe(active["stress"][val]), 3)},
        "validation_stress_return_above_benchmark": round(float(above), 5),
    }  # fmt: skip
    out = {
        "validation_stress_active_ir": info["active_ir"]["validation_stress"]
        >= r["min_validation_stress_active_ir"],
        "validation_stress_beats_benchmark": above > 0,
        "development_base_active_ir_positive": info["active_ir"]["development_base"] > 0,
        "beats_every_control": beats,
    }
    return out, info


def benchmark(scores, study, reg):
    """Equal weight of every eligible member on the same schedule, account and costs."""
    score, ret = scores["momentum"], study.engine.ret
    w = hold(equal_weight(score), ~np.isnan(score).all(1), ret)
    plan = {"costs": reg["costs"], "portfolio": reg["portfolio"]}
    daily = {k: simulate_daily_account(study.engine, w, plan, k) for k in ["base", "stress"]}
    return {"gross": gross_returns(w, ret, study.sessions.index), "daily": daily,
            "accounts": {k: summarize(v) for k, v in daily.items()}}  # fmt: skip


def spy_summary(spy, sessions):
    """SPY held from open to open, before costs, for context only."""
    out = {}
    for split in ["development", "validation"]:
        r = spy[sessions.split == split].fillna(0)
        out[split] = {"total_return": round(float((1 + r).prod() - 1), 5),
                      "sharpe": round(sharpe(r), 3)}  # fmt: skip
    return out


def run(out, registration=REGISTRATION):
    out = Path(out)
    if out.exists():
        raise ValueError(f"Output directory already exists: {out}")
    if not committed(SOURCES[:-1]):
        raise ValueError("Commit the registration and sources before the run")
    reg = json.loads(Path(registration).read_text())
    study = load_study(reg)
    spy = spy_returns(reg, study.sessions)
    scores = factor_scores(study.cc, study.mask, reg["factors"], reg["eligibility"])
    out.mkdir(parents=True)
    write_json(out / "sources.json", source_hashes(SOURCES))
    bench = benchmark(scores, study, reg)
    for k, frame in bench["daily"].items():
        frame.to_csv(out / f"benchmark_{k}.csv")
    summary = {"universe": {"tickers": len(study.mask.columns),
                            "member_sessions": int(study.mask.to_numpy().sum())},
               "spy": spy_summary(spy, study.sessions),
               "benchmark": bench["accounts"], "variants": {}}  # fmt: skip
    for name, variant in reg["variants"].items():
        daily, result = evaluate(variant, scores, study, reg, bench)
        for k, frame in daily.items():
            frame.to_csv(out / f"{name}_{k}.csv")
        result["checks"], result["context"] = checks(variant, daily, result, bench, spy,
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
