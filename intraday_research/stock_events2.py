"""Single-stock strategy factory, round 2: short-sale pressure, group capitulation and one
learned ranker.

The data, decision times, account, costs, statistics and gates are round 1's
(`stock_events`); this module adds the round's signals. FINRA short-sale figures for a
session are first used at the next session's close decision. The learned ranker is refit
before each calendar year on earlier sessions only, with fixed settings and no tuning, and
its controls are the same refits on targets shuffled within each session. The registration
(`config/stock_events_round2.json`) fixes every rule before any return is computed;
development runs first, and a variant reaches the held-out years only if it passed, once,
behind a receipt written before the run.
"""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from intraday_research import short_volume
from intraday_research import stock_events as se
from intraday_research.market_data import digest, write_json
from intraday_research.stock_universe import stock_returns

REGISTRATION = "config/stock_events_round2.json"
OUT = Path("runs/stock-events-round2")
VARIANTS = ["D1-short-pressure", "D2-quiet-dip-shorts", "E1-capitulation-group",
            "E2-capitulation-laggards", "M1-learned-ranker"]  # fmt: skip
USES_SHORT = {"D1-short-pressure", "D2-quiet-dip-shorts", "M1-learned-ranker"}
USES_EVENTS = {"M1-learned-ranker"}


# Short-sale pressure


def pressure(ratio):
    """p_t: the mean over t-5..t-1 of each session's short ratio less the mean of the 60
    sessions before it, in their standard deviations."""
    mu = ratio.rolling(60, min_periods=50).mean().shift(1)
    sd = ratio.rolling(60, min_periods=50).std().shift(1)
    abnormal = (ratio - mu) / sd
    return abnormal.rolling(5, min_periods=4).mean().shift(1)


def pressure_signals(p, elig, threshold=2.0, rng=None):
    """{session index: [(ticker, side, |p|)]}: short high pressure, buy low. With `rng`, p is
    shuffled among the eligible members that have it on each session (the control)."""
    P = p.where(elig).to_numpy(copy=True)
    if rng is not None:
        for d in range(len(P)):
            have = np.flatnonzero(np.isfinite(P[d]))
            P[d, have] = P[d, rng.permutation(have)]
    sig = {}
    cols = p.columns
    for d, j in zip(*np.nonzero(np.abs(np.nan_to_num(P)) >= threshold)):
        sig.setdefault(d, []).append((cols[j], -int(np.sign(P[d, j])), float(abs(P[d, j]))))
    return sig


# Group capitulation


def capitulation_events(groups, on, ret, c):
    """Per group: (event session indices, sessions that could hold an event, 3-session member
    returns, active mask), with the registered numbers `c`."""
    out = {}
    for g in groups:
        cols = g["tickers"]
        act = on[cols] & ret[cols].notna()
        n = act.sum(axis=1)
        r = ret[cols].where(act)
        m = r.mean(axis=1).where(n >= 5)
        scale = m.rolling(60, min_periods=50).std().shift(3) * np.sqrt(3)
        z = m.rolling(3, min_periods=3).sum() / scale
        r3 = ret[cols].rolling(3, min_periods=3).sum().where(act)
        breadth = (r3 < 0).sum(axis=1) / r3.notna().sum(axis=1).replace(0, np.nan)
        hit = ((z <= c["z"]) & (breadth >= c["breadth"])).to_numpy()
        events = []
        for d in np.flatnonzero(hit):
            if not events or d - events[-1] > c["gap_sessions"]:
                events.append(int(d))
        valid = np.flatnonzero(((n >= 5) & z.notna()).to_numpy())
        out[g["name"]] = (events, valid, r3, act)
    return out


def capitulation_signals(found, days, laggards=None, rng=None):
    """{session index: [(ticker, +1, score)]}: buy a capitulating group's members, or only
    the `laggards` furthest below its mean. With `rng`, each group's events move to random
    valid sessions of the same calendar year (the control)."""
    sig = {}
    years = np.array([d[:4] for d in days])
    for events, valid, r3, _ in found.values():
        chosen = events
        if rng is not None:
            chosen = []
            for y in sorted({years[d] for d in events}):
                pool = valid[years[valid] == y]
                k = sum(years[d] == y for d in events)
                chosen += [int(d) for d in rng.choice(pool, size=k, replace=False)]
        for d in chosen:
            row = r3.iloc[d].dropna()
            if row.empty:
                continue
            if laggards:
                rel = (row - row.mean()).sort_values()[:laggards]
                picks = [(t, 1, float(-v)) for t, v in rel.items()]
            else:
                picks = [(t, 1, float(-v)) for t, v in row.items()]
            sig.setdefault(d, []).extend(picks)
    return sig


# Learned ranker


def cross_rank(frame, elig):
    """Each session's values ranked across eligible members to [0, 1]; missing as 0.5."""
    return frame.where(elig).rank(axis=1, pct=True).where(elig).fillna(0.5)


def learned_features(px, ret, spy, groups_of, group_ret, events, ratio, p):
    """Sessions x tickers per feature, from data available at the close decision."""
    C, O, H, L, V = (px[k] for k in ["close", "open", "high", "low", "volume"])
    lr = np.log1p(ret)
    Cf = C.ffill()
    rng1 = (H - L) / C
    dollar = (C * V).rolling(60, min_periods=40).mean().shift(1)
    vprev = V.shift(1)
    vmed = V.rolling(50, min_periods=40).median().shift(2)
    s = spy.reindex(ret.index)
    mean_rs = ret.mul(s, axis=0).rolling(120, min_periods=100).mean()
    mean_r = ret.rolling(120, min_periods=100).mean()
    cov = mean_rs - mean_r.mul(s.rolling(120, min_periods=100).mean(), axis=0)
    var = s.rolling(120, min_periods=100).var(ddof=0)
    g1 = pd.DataFrame({t: group_ret[g] for t, g in groups_of.items() if t in ret}, index=ret.index)
    g1 = g1.reindex(columns=ret.columns)
    up = Cf.diff().clip(lower=0).ewm(alpha=0.5, min_periods=2).mean()
    dn = (-Cf.diff().clip(upper=0)).ewm(alpha=0.5, min_periods=2).mean()
    news, filings, results = events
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
        "group_r1": ret - g1, "group_r5": lr.rolling(5, min_periods=4).sum()
        - np.log1p(g1).rolling(5, min_periods=4).sum(),
        "news2": news.rolling(2, min_periods=1).sum(),
        "news20": news.rolling(20, min_periods=1).sum(),
        "filings5": filings.rolling(5, min_periods=1).sum(),
        "results5": (results.rolling(5, min_periods=1).sum() > 0).astype(float),
        "pressure": p, "ratio_prev": ratio.shift(1),
    }  # fmt: skip


def forward_target(ret, elig, horizon=5):
    """Return from close t to close t+horizon less the eligible mean, ranked to [0, 1]."""
    lr = np.log1p(ret)
    fwd = lr[::-1].rolling(horizon, min_periods=horizon).sum()[::-1].shift(-1)
    fwd = np.expm1(fwd).where(elig)
    return (fwd.sub(fwd.mean(axis=1), axis=0)).rank(axis=1, pct=True).where(fwd.notna())


def ranked_features(features, elig):
    """Each feature ranked per session, as arrays, and the first session with all of them."""
    ranked = {k: cross_rank(f, elig).to_numpy() for k, f in features.items()}
    E = elig.to_numpy()
    have = np.ones(len(E), bool)
    for f in features.values():
        have &= np.isfinite(f.where(elig).to_numpy()).any(axis=1)
    return ranked, int(np.argmax(have))


def stack(ranked, rows, elig):
    """Feature matrix for the given session indices, eligible members only, and the
    (session, member) index of each row."""
    E = elig.to_numpy()
    blocks, keys = [], []
    for d in rows:
        js = np.flatnonzero(E[d])
        if len(js):
            blocks.append(np.column_stack([ranked[k][d, js] for k in ranked]))
            keys.append(np.column_stack([np.full(len(js), d), js]))
    if not blocks:
        return np.empty((0, len(ranked))), np.empty((0, 2), int)
    return np.vstack(blocks), np.vstack(keys).astype(int)


def learned_signals(ranked, first, target, elig, days, years, model, numbers, rng=None):
    """{session index: [(ticker, side, score)]} for sessions of `years`, from a model refit
    before each year on every `every`-th session whose target ends before the year. With
    `rng`, training targets are shuffled among members within each session."""
    from sklearn.ensemble import HistGradientBoostingRegressor

    every, n_side, horizon = numbers["every"], numbers["per_side"], numbers["horizon"]
    Y = target.to_numpy()
    cols = elig.columns
    sig = {}
    for year in years:
        start = next(i for i, d in enumerate(days) if d[:4] == year)
        end = max(i for i, d in enumerate(days) if d[:4] == year) + 1
        train = [d for d in range(first, start - horizon) if (d - first) % every == 0]
        X, keys = stack(ranked, train, elig)
        y = Y[keys[:, 0], keys[:, 1]]
        ok = np.isfinite(y)
        X, y, keys = X[ok], y[ok], keys[ok]
        if rng is not None:
            for d in np.unique(keys[:, 0]):
                at = np.flatnonzero(keys[:, 0] == d)
                y[at] = y[rng.permutation(at)]
        fit = HistGradientBoostingRegressor(**model).fit(X, y)
        Xp, kp = stack(ranked, range(start, end), elig)
        pred = fit.predict(Xp) if len(Xp) else np.empty(0)
        for d in np.unique(kp[:, 0]):
            at = np.flatnonzero(kp[:, 0] == d)
            order = at[np.argsort(pred[at])]
            mid = float(np.median(pred[at]))
            for i in order[-n_side:]:
                sig.setdefault(int(d), []).append((cols[kp[i, 1]], 1, float(pred[i] - mid)))
            for i in order[:n_side]:
                sig.setdefault(int(d), []).append((cols[kp[i, 1]], -1, float(mid - pred[i])))
    return sig


# Runs


class Study(se.Study):
    """Round 1's loaded data plus short-sale figures, eligibility and returns by membership
    ticker."""

    def __init__(self, reg):
        super().__init__(reg)
        self.elig = se.dip_indicators(self.px, self.mask)[0]
        self.mret = stock_returns(self.px["close"], self.switch)
        self.short, self.short_valid, self.learned = None, None, None

    def short_figures(self):
        if self.short is None:
            folder = Path(self.reg["data"]["short_volume"])
            if not (folder / "manifest.json").exists():
                raise ValueError(f"{folder} has no manifest; the download did not finish")
            frame = pd.read_parquet(folder / "short_volume.parquet")
            ratio, volume = short_volume.short_ratio(frame, self.mask)
            cover = short_volume.coverage(ratio, volume, self.mask)
            share = {y: c["share_with_volume"] for y, c in cover.items()}
            median = np.median([share[y] for y in share if "2021" <= y <= "2025"])
            self.short = (ratio, pressure(ratio))
            self.short_valid = ({y for y, s in share.items() if s >= 0.5 * median}, share)
        return self.short

    def learned_inputs(self):
        return learned_inputs(self)

    def window(self, phase, variant=None):
        if phase == "development" and variant == "M1-learned-ranker":
            return self.reg["periods"]["development_learned"]
        return self.reg["periods"][phase]


def rules(reg):
    return {"positions": reg["positions"], "costs": reg["costs"]}


def signals(study, variant, window, rng=None):
    """A variant's entries by session index, and whether they name membership or group
    tickers."""
    reg = study.reg
    if variant == "D1-short-pressure":
        _, p = study.short_figures()
        return pressure_signals(p, study.elig, reg["short_pressure"]["numbers"]["trade_at"],
                                rng), "member"  # fmt: skip
    if variant.startswith("E"):
        c = reg["capitulation"]["numbers"]
        found = capitulation_events(study.groups, study.on, study.ret, c)
        lag = c["laggards"] if variant == "E2-capitulation-laggards" else None
        return capitulation_signals(found, study.days, lag, rng), "group"
    ranked, first, target = study.learned_inputs()
    years = [str(y) for y in range(int(window[0][:4]), int(window[1][:4]) + 1)]
    model = {k: v for k, v in reg["learned"]["model"].items() if k != "kind"}
    return learned_signals(ranked, first, target, study.elig, study.days, years, model,
                           reg["learned"]["numbers"], rng), "member"  # fmt: skip


def learned_inputs(study):
    """Ranked features, the first session with all of them, and the target; built once."""
    if study.learned is not None:
        return study.learned
    ratio, p = study.short_figures()
    groups_of = {}
    for g in study.groups:
        for t in g["tickers"]:
            groups_of[t] = g["name"]
            for new in study.successors.get(t, []):
                groups_of[new] = g["name"]
    group_ret = {g["name"]: study.ret[g["tickers"]].where(study.on[g["tickers"]]).mean(axis=1)
                 for g in study.groups}  # fmt: skip
    events = (study.flags("news"), study.flags("filings"), study.flags("earnings"))
    events = tuple(e.reindex(index=study.mret.index, columns=study.mret.columns, fill_value=0)
                   for e in events)  # fmt: skip
    feats = learned_features(study.px, study.mret, study.spy, groups_of, group_ret, events,
                             ratio, p)  # fmt: skip
    ranked, first = ranked_features(feats, study.elig)
    horizon = study.reg["learned"]["numbers"]["horizon"]
    study.learned = (ranked, first, forward_target(study.mret, study.elig, horizon))
    return study.learned


def frames_for(study, kind):
    if kind == "group":
        return study.gpx["close"], study.gpx["open"]
    return study.px["close"], study.px["open"]


def book_run(study, variant, phase, scenarios, controls=False):
    lo, hi = study.window(phase, variant)
    days = study.days
    i0, i1 = days.index(lo), days.index(hi) + 1
    sig, kind = signals(study, variant, (lo, hi))
    close, open_ = (f.iloc[:i1] for f in frames_for(study, kind))
    out = {"returns": {}}
    for sc in scenarios:
        run = se.simulate(days[:i1], close, open_, sig, rules(study.reg), sc,
                          "open" if sc == "delay" else "close")  # fmt: skip
        out["returns"][sc] = run["return"].iloc[i0:]
        out.setdefault("turnover", {})[sc] = float(run.traded.iloc[i0:].sum()
                                                   / run.equity.iloc[i0:].mean()
                                                   / ((i1 - i0) / 252))  # fmt: skip
    out["entries"] = int(sum(len(v) for d, v in sig.items() if i0 <= d < i1))
    if controls:
        out["controls"] = []
        for seed in range(se.SEEDS):
            s, _ = signals(study, variant, (lo, hi), np.random.default_rng(seed))
            out["controls"].append(se.simulate(days[:i1], close, open_, s, rules(study.reg),
                                               "gross")["return"].iloc[i0:])  # fmt: skip
    return out


def dip_run(study, phase, scenarios, controls=False):
    _, p = study.short_figures()
    close = study.px["close"]
    skip_at = study.reg["short_pressure"]["numbers"]["dip_skip_at"]
    loud = (p >= skip_at).reindex(index=close.index, columns=close.columns, fill_value=False)
    ind = se.dip_indicators(study.px, study.mask)
    lo, hi = study.window(phase)
    fee = study.reg["costs"]["sell_fee_bps"]
    out = {"returns": {}, "plain": {}}
    for sc in scenarios:
        at = "open" if sc == "delay" else "close"
        slip = se.SCENARIOS["base" if sc == "delay" else sc]
        f = 0.0 if sc == "gross" else fee
        out["returns"][sc], out[f"entries_{sc}"] = se.dip_simulate(study.px, ind, lo, hi, at,
                                                                   slip, f, loud)  # fmt: skip
        out["plain"][sc], _ = se.dip_simulate(study.px, ind, lo, hi, at, slip, f, None)
    if controls:
        out["controls"] = [
            se.dip_simulate(study.px, ind, lo, hi, "close", 0.0, 0.0, loud,
                            np.random.default_rng(s))[0]
            for s in range(se.SEEDS)
        ]  # fmt: skip
    return out


def run(study, variant, phase, scenarios, controls=False):
    if variant == "D2-quiet-dip-shorts":
        res = dip_run(study, phase, scenarios, controls)
    else:
        res = book_run(study, variant, phase, scenarios, controls)
    return {**res, **covered(study, variant, res)}


def covered(study, variant, res):
    """Keep only the years in which every source the variant uses met its coverage bar."""
    sets = []
    if variant in USES_SHORT:
        study.short_figures()
        sets.append(study.short_valid[0])
    if variant in USES_EVENTS:
        for kind in ["news", "filings", "earnings"]:
            study.flags(kind)
            sets.append(study.valid[kind][0])
    if not sets:
        return {}
    years = set.intersection(*sets)

    def keep(r):
        return r[r.index.str[:4].isin(years)]

    return {k: [keep(c) for c in v] if isinstance(v, list) else {sc: keep(r) for sc, r in v.items()}
            for k, v in res.items() if k in ("returns", "plain", "controls")}  # fmt: skip


def development(study, variants, out):
    results = {}
    for v in variants:
        res = run(study, v, "development", ["gross", "base", "stress", "delay"], True)
        gross = res["returns"]["gross"]
        beaten = int(sum(gross.mean() > c.mean() for c in res["controls"]))
        entry = {"passes_development": beaten == se.SEEDS, "controls_beaten": beaten,
                 "window": list(study.window("development", v)),
                 "gross_mean_bp": gross.mean() * 1e4,
                 "control_mean_bp": [round(c.mean() * 1e4, 3) for c in res["controls"]],
                 "summary": {sc: se.summary(r, study.spy) for sc, r in res["returns"].items()},
                 "yearly_base": se.yearly(res["returns"]["base"])}  # fmt: skip
        if "plain" in res:
            entry["plain"] = {sc: se.summary(r, study.spy) for sc, r in res["plain"].items()}
            entry["entries"] = res["entries_base"]
        else:
            entry["turnover"], entry["entries"] = res["turnover"], res["entries"]
        if v in USES_SHORT:
            entry["short_years_valid"] = sorted(study.short_valid[0])
        results[v] = entry
        print(f"{v}: beats {beaten}/{se.SEEDS} controls; gross {entry['gross_mean_bp']:.2f} "
              "bp/day", flush=True)  # fmt: skip
    path = out / "development.json"
    old = json.loads(path.read_text()) if path.exists() else {}
    write_json(path, {**old, **results})
    return results


def heldout(study, variants, out):
    dev = json.loads((out / "development.json").read_text())
    receipt_path = out / "heldout-receipt.json"
    receipt = json.loads(receipt_path.read_text()) if receipt_path.exists() else {}
    lo, hi = study.window("heldout")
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
        stress = res["returns"]["stress"]
        stat = se.summary(stress, study.spy, halves)
        entry = {"summary": {sc: se.summary(r, study.spy) for sc, r in res["returns"].items()},
                 "stress": stat, "yearly_stress": se.yearly(stress)}  # fmt: skip
        if "plain" in res:
            plain = res["plain"]["stress"]
            _, diff_t, _ = se.nw_t((stress - plain).dropna().to_numpy())
            entry["plain_stress"] = se.summary(plain, study.spy, halves)
            entry["difference_t"] = diff_t
            entry["gates"] = se.gates(stat, study.reg, diff_t=diff_t)
        else:
            entry["gates"] = se.gates(stat, study.reg)
        results[v] = entry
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
        "round1_code_sha256": digest(se.__file__), "variants": args.variants,
        "started": pd.Timestamp.now(tz="UTC").isoformat()})  # fmt: skip
    study = Study(reg)
    (development if args.phase == "development" else heldout)(study, args.variants, out)


if __name__ == "__main__":
    main()
