"""Single-stock strategy factory, round 7: momentum and down-day strength, rebalanced monthly.

At the 15:40 decision on the last session of each month, each variant scores its eligible
members and holds the top 10% (at most 50), 2% of equity each, long only, filled at the
close. Names that stay on the list are not traded; names that leave it are sold. Momentum is
the return from 252 sessions to 21 sessions before the decision. Down-day strength is the
mean, over the sessions in the previous 126 when SPY fell, of the stock's return less its
252-session beta times SPY's: how much better it held up than its beta predicts.

Two universes: the S&P 500 as in rounds 1-3 (`stock_events.load`, round 1's eligibility) and
ranks 501-1,500 of the listed universe as in rounds 4-6 (`stock_events4.load_universe`,
round 4's eligibility). Costs and delistings are round 5's. Controls shuffle the scores among
the eligible members at each rebalance. The registration (`config/stock_events_round7.json`)
fixes every rule before any return is computed; development runs first, and a variant
reaches the held-out years only if it passed, once, behind a receipt written before the run.
"""

import argparse
import json
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

from intraday_research import listed_universe as lu
from intraday_research import stock_events as se
from intraday_research import stock_events4 as s4
from intraday_research.market_data import digest, write_json
from intraday_research.stock_universe import stock_returns

REGISTRATION = "config/stock_events_round7.json"
OUT = Path("runs/stock-events-round7")
VARIANTS = ["M1-momentum-sp500", "M2-momentum-smaller", "M3-down-day-strength-sp500",
            "M4-down-day-strength-smaller"]  # fmt: skip


# Scores, on the decision session d from data through the close before it


def month_ends(days):
    return [i for i in range(len(days)) if i == len(days) - 1 or days[i][:7] != days[i + 1][:7]]


def momentum(ret, look, skip, min_obs):
    """The compounded return from the close `look` sessions before d to the close `skip`
    sessions before d, with at least `min_obs` of its daily returns present."""
    lr = np.log1p(ret).rolling(look - skip, min_periods=min_obs).sum()
    return np.expm1(lr.shift(skip))


def down_day_strength(ret, spy, rows, rule):
    """Per decision row: the mean over the previous `down_sessions` sessions when SPY's
    return was below 0 of (return - beta x SPY's return), with beta from OLS over the
    previous `beta_sessions`; also the betas. NaN without `min_obs` beta returns or
    `min_down_days` down days with a return."""
    R, S = ret.to_numpy(), spy.reindex(ret.index).to_numpy()
    nb, nd = rule["beta_sessions"], rule["down_sessions"]
    score, beta = np.full(R.shape, np.nan), np.full(R.shape, np.nan)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)  # columns with no returns
        for d in rows:
            if d < nb:
                continue
            r, s = R[d - nb : d], S[d - nb : d, None]
            ok = np.isfinite(r) & np.isfinite(s)
            n = ok.sum(axis=0)
            sbar = np.where(ok, s, 0).sum(axis=0) / n
            rbar = np.where(ok, r, 0).sum(axis=0) / n
            cov = np.where(ok, (s - sbar) * (r - rbar), 0).sum(axis=0)
            b = cov / np.where(ok, (s - sbar) ** 2, 0).sum(axis=0)
            b[n < rule["min_obs"]] = np.nan
            r2, s2 = R[d - nd : d], S[d - nd : d, None]
            down = (s2 < 0) & np.isfinite(r2)
            k = down.sum(axis=0)
            m = np.where(down, r2 - b * s2, 0).sum(axis=0) / k
            m[(k < rule["min_down_days"]) | ~np.isfinite(b)] = np.nan
            score[d], beta[d] = m, b
    frame = lambda x: pd.DataFrame(x, index=ret.index, columns=ret.columns)
    return frame(score), frame(beta)


def targets(score, elig, rows, rule, rng=None):
    """{decision row: [(security, score), ...]}, best first: the top `top_share` of eligible
    members with a score (rounded), at most `max_positions`. With `rng`, the scores are
    first shuffled among those members (the control)."""
    S, E = score.to_numpy(), elig.to_numpy()
    cols = np.asarray(score.columns)
    out = {}
    for d in rows:
        ok = E[d] & np.isfinite(S[d])
        names, vals = cols[ok], S[d][ok]
        if rng is not None:
            vals = rng.permutation(vals)
        n = min(rule["max_positions"], round(rule["top_share"] * len(vals)))
        if n:
            top = np.argsort(-vals, kind="stable")[:n]
            out[d] = [(names[i], float(vals[i])) for i in top]
    return out


# Account


def simulate(days, close, open_, targets_, rules, scenario, fill, slip, last_bar):
    """Daily long-only account rebalanced to `targets_[d]` at close d (or the next open):
    held names off the list are sold, and new names are bought at `weight` of equity, best
    first, up to `max_positions`; names that stay are not traded. Costs, fees and
    delistings are `stock_events4.simulate`'s."""
    pos, costs = rules["positions"], rules["costs"]
    sc = "base" if scenario == "delay" else scenario
    sell_fee = 0.0 if scenario == "gross" else costs["sell_fee_bps"] / 1e4
    haircut = 0.0 if scenario == "gross" else costs["delisting_haircut"][sc]
    C, O, S = close.to_numpy(), open_.to_numpy(), slip.to_numpy()
    col = {t: i for i, t in enumerate(close.columns)}
    equity, book, pending = 1.0, se.Book(), None
    last = np.full(C.shape[1], np.nan)
    rows = []

    def trade(target, px, at):
        keep = {t for t, _ in target}
        traded = cost = 0.0
        for t in [t for t in book.value if t not in keep]:
            v = book.value.pop(t)
            book.age.pop(t)
            traded += v
            cost += v * S[at, col[t]] + v * sell_fee
        for t, _ in target:
            if len(book) >= pos["max_positions"]:
                break
            if t in book or not np.isfinite(px[col[t]]):
                continue
            v = pos["weight"] * equity
            book.value[t], book.age[t] = v, 0
            traded += v
            cost += v * S[at, col[t]]
        return traded, cost

    for d in range(len(days)):
        start, traded, cost, lost = equity, 0.0, 0.0, 0.0
        for t in [t for t in book.value if last_bar[col[t]] < d]:
            v = book.value.pop(t)
            book.age.pop(t)
            equity -= haircut * v
            lost += haircut * v
        mark_from = last
        if pending is not None:
            opened = np.where(np.isfinite(O[d]), O[d], last)
            equity += se.mark(book, last, opened, col)
            traded, cost = trade(pending, O[d], d)
            equity -= cost
            mark_from = opened
        equity += se.mark(book, mark_from, C[d], col)
        last = np.where(np.isfinite(C[d]), C[d], last)
        pending = None
        if d in targets_:
            if fill == "close":
                t2, c2 = trade(targets_[d], C[d], d)
                traded, cost = traded + t2, cost + c2
                equity -= c2
            else:
                pending = targets_[d]
        rows.append({"date": days[d], "equity_start": start, "equity": equity,
                     "traded": traded, "costs": cost, "delisted": lost,
                     "long": sum(book.value.values()), "positions": len(book)})  # fmt: skip
    out = pd.DataFrame(rows).set_index("date")
    out["return"] = out.equity / out.equity_start - 1
    return out


# Universes


class Universe:
    """One universe's sessions, members, eligibility, adjusted prices, returns, half-spreads
    and SPY's returns, after checking every input against its registered hash."""

    def __init__(self, name, spec, periods):
        reg = {**spec, "periods": periods}
        s4.check(reg)
        if name == "sp500":  # rounds 1-3: spliced membership tickers, round 1's eligibility
            self.days, self.member, self.px, switch, self.spy = se.load(reg)
            self.ret = stock_returns(self.px["close"], switch)
            self.elig = se.dip_indicators(self.px, self.member)[0]
        else:  # rounds 4-6: listed ranks 501-1,500, round 4's eligibility
            self.days, self.member, self.px, self.spy, _ = s4.load_universe(reg)
            self.ret = self.px["close"].pct_change(fill_method=None)
            self.elig = self.member & self.px["close"].notna() & s4.half_spread(self.px).notna()
        self.h = s4.half_spread(self.px)
        idx = np.arange(len(self.days))[:, None]
        self.last_bar = np.where(self.px["close"].notna().to_numpy(), idx, -1).max(axis=0)
        self.rows = month_ends(self.days)
        self._scores = {}

    def score(self, kind, reg):
        if kind not in self._scores:
            s = reg["scores"][kind]
            if kind == "momentum":
                self._scores[kind] = (momentum(self.ret, s["look"], s["skip"], s["min_obs"]), None)
            else:
                self._scores[kind] = down_day_strength(self.ret, self.spy, self.rows, s)
        return self._scores[kind]


class Study:
    def __init__(self, reg):
        self.reg, self.universes = reg, {}

    def universe(self, variant):
        name = self.reg["variants"][variant]["universe"]
        if name not in self.universes:
            self.universes[name] = Universe(name, self.reg["universes"][name], self.reg["periods"])
        return self.universes[name]


def rules(reg):
    return {"positions": reg["positions"], "costs": reg["costs"]}


def run(study, variant, phase, scenarios, controls=False):
    reg = study.reg
    u = study.universe(variant)
    lo, hi = reg["periods"][phase]
    days = u.days
    i0, i1 = days.index(lo), days.index(hi) + 1
    score = u.score(reg["variants"][variant]["score"], reg)[0]
    rows = [d for d in u.rows if d < i1]
    tg = targets(score, u.elig, rows, reg["positions"])
    close, open_ = u.px["close"].iloc[:i1], u.px["open"].iloc[:i1]
    out = {"returns": {}, "turnover": {}, "names": {}, "delisted": {}}
    for sc in scenarios:
        fill = "open" if sc == "delay" else "close"
        slip = s4.slippage(u.h.iloc[:i1], sc, reg["costs"]).fillna(0.0)  # gross is h x 0
        r = simulate(days[:i1], close, open_, tg, rules(reg), sc, fill, slip, u.last_bar)
        part = r.iloc[i0:]
        out["returns"][sc] = part["return"]
        out["turnover"][sc] = float(part.traded.sum() / part.equity.mean() / ((i1 - i0) / 252))
        out["names"][sc] = float(part.positions.mean())
        out["delisted"][sc] = float(part.delisted.sum())
    if controls:
        gross = s4.slippage(u.h.iloc[:i1], "gross", reg["costs"]).fillna(0.0)
        out["controls"] = [simulate(days[:i1], close, open_,
                                    targets(score, u.elig, rows, reg["positions"],
                                            np.random.default_rng(seed)),
                                    rules(reg), "gross", "close", gross,
                                    u.last_bar)["return"].iloc[i0:]
                           for seed in range(se.SEEDS)]  # fmt: skip
    out["targets"] = {u.days[d]: [t for t, _ in v] for d, v in tg.items() if i0 - 1 <= d < i1}
    return out


def profile(study, phase):
    """Per universe over the phase's rebalances: eligible members with each score, the
    Spearman correlation of the two scores across them, and the mean beta of the
    down-day-strength list against all eligible members'."""
    reg = study.reg
    lo, hi = reg["periods"][phase]
    out = {}
    for name in sorted({reg["variants"][v]["universe"] for v in VARIANTS}):
        v = next(v for v in VARIANTS if reg["variants"][v]["universe"] == name)
        u = study.universe(v)
        mom = u.score("momentum", reg)[0]
        dds, beta = u.score("down_day_strength", reg)
        rows = [d for d in u.rows if lo <= u.days[d] <= hi]
        tg = targets(dds, u.elig, rows, reg["positions"])
        corr, b_list, b_all, n_mom, n_dds = [], [], [], [], []
        for d in rows:
            e = u.elig.iloc[d]
            m, s, b = mom.iloc[d][e], dds.iloc[d][e], beta.iloc[d][e]
            both = m.notna() & s.notna()
            n_mom.append(int(m.notna().sum()))
            n_dds.append(int(s.notna().sum()))
            if both.sum() > 2:
                corr.append(float(m[both].rank().corr(s[both].rank())))
            if d in tg:
                b_list.append(float(b[[t for t, _ in tg[d]]].mean()))
                b_all.append(float(b[s.notna()].mean()))
        out[name] = {"rebalances": len(rows), "scored_momentum_median": float(np.median(n_mom)),
                     "scored_down_day_median": float(np.median(n_dds)),
                     "score_rank_correlation_mean": float(np.mean(corr)),
                     "down_day_list_beta_mean": float(np.mean(b_list)),
                     "eligible_beta_mean": float(np.mean(b_all))}  # fmt: skip
    return out


def development(study, variants, out):
    results = {}
    for v in variants:
        res = run(study, v, "development", ["gross", "base", "stress", "delay"], True)
        gross = res["returns"]["gross"]
        beaten = int(sum(gross.mean() > c.mean() for c in res["controls"]))
        results[v] = {"passes_development": beaten == se.SEEDS, "controls_beaten": beaten,
                      "gross_mean_bp": gross.mean() * 1e4,
                      "control_mean_bp": [round(c.mean() * 1e4, 3) for c in res["controls"]],
                      "summary": {sc: se.summary(r, study.universe(v).spy)
                                  for sc, r in res["returns"].items()},
                      "yearly_base": se.yearly(res["returns"]["base"]),
                      "turnover": res["turnover"], "names": res["names"],
                      "delisted": res["delisted"], "targets": res["targets"]}  # fmt: skip
        print(f"{v}: beats {beaten}/{se.SEEDS} controls; gross "
              f"{results[v]['gross_mean_bp']:.2f} bp/day", flush=True)  # fmt: skip
    results["profile"] = profile(study, "development")
    path = out / "development.json"
    old = json.loads(path.read_text()) if path.exists() else {}
    write_json(path, {**old, **results})
    return results


def heldout(study, variants, out):
    dev = json.loads((out / "development.json").read_text())
    receipt_path = out / "heldout-receipt.json"
    receipt = json.loads(receipt_path.read_text()) if receipt_path.exists() else {}
    lo, hi = study.reg["periods"]["heldout"]
    halves = [(lo, "2023-06-30"), ("2023-07-01", hi)]
    results = {}
    for v in variants:
        if not dev.get(v, {}).get("passes_development"):
            raise ValueError(f"{v} did not pass development; it is not run on the held-out years")
        if v in receipt:
            raise ValueError(f"{v} was already run on the held-out years ({receipt[v]})")
        receipt[v] = pd.Timestamp.now(tz="UTC").isoformat()
        write_json(receipt_path, receipt)
        res = run(study, v, "heldout", ["gross", "base", "stress", "harsh", "delay"])
        spy = study.universe(v).spy
        stat = se.summary(res["returns"]["stress"], spy, halves)
        results[v] = {"summary": {sc: se.summary(r, spy) for sc, r in res["returns"].items()},
                      "stress": stat, "yearly_stress": se.yearly(res["returns"]["stress"]),
                      "gates": se.gates(stat, study.reg), "turnover": res["turnover"],
                      "names": res["names"], "delisted": res["delisted"]}  # fmt: skip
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
        "round4_code_sha256": digest(s4.__file__), "variants": args.variants,
        "started": pd.Timestamp.now(tz="UTC").isoformat()})  # fmt: skip
    study = Study(reg)
    (development if args.phase == "development" else heldout)(study, args.variants, out)


if __name__ == "__main__":
    main()
