"""Check 4: lookahead and alignment for round 5 P1 and P2 and round 3b H1.

For 10 random signals of each (seed 4): the 8-K's acceptance time, the session it was
assigned and the decision cut-offs around it, the z the engine used and an independent z
from the stored bars and SPY (beta from the 120 sessions before, at least 100; residual
deviation from the 60 before, at least 50). Then perturbation tests: every price and volume
after a cut-off session is replaced with noise and the half-spread, reactions, member mask
and signals are rebuilt; nothing on or before the cut-off may change."""

import json
from pathlib import Path

import numpy as np
import pandas as pd

from intraday_research import listed_universe as lu
from intraday_research import stock_events3 as s3
from intraday_research import stock_events3b as s3b
from intraday_research import stock_events4 as s4
from intraday_research import stock_events5 as s5
from intraday_research.market_data import write_json

OUT = Path("runs/audit")
TZ = "America/New_York"
SPY = pd.read_parquet("data/daily-2016-2025/SPY.parquet")
SPY.index = SPY.timestamp.dt.tz_convert(TZ).dt.date.astype(str)


def own_z(close, s, spy_close, days):
    """z on session s from a close series and SPY's, using sessions before s only for beta
    and the residual deviation."""
    c = close.reindex(days)
    r = (c / c.shift(1) - 1).to_numpy()
    m = (spy_close.reindex(days) / spy_close.reindex(days).shift(1) - 1).to_numpy()
    i = days.index(s)

    def beta(k):  # from sessions k-120 .. k-1
        w = slice(k - 120, k)
        rr, mm = r[w], m[w]
        ok = np.isfinite(rr) & np.isfinite(mm)
        if ok.sum() < 100 or np.isfinite(mm).sum() < 100:
            return np.nan
        cov = np.cov(rr[ok], mm[ok], ddof=1)[0, 1]
        return cov / np.nanvar(mm, ddof=1)

    res = [r[k] - beta(k) * m[k] for k in range(i - 60, i)]
    res = np.array(res)
    sd = np.nanstd(res, ddof=1) if np.isfinite(res).sum() >= 50 else np.nan
    return (r[i] - beta(i) * m[i]) / sd, {
        "close_prev": (days[i - 1], c.iloc[i - 1]),
        "close": (days[i], c.iloc[i]),
        "spy_ret": m[i],
        "beta_window": (days[i - 120], days[i - 1]),
        "sd_window": (days[i - 60], days[i - 1]),
    }


def cutoffs(s, days):
    i = days.index(s)
    return (f"{days[i - 1]} 15:40", f"{s} 15:40")


def sample(study, sig, ev, name, symbol_of, bars, raw):
    days = study.days
    flat = sorted((d, t, side, score) for d, v in sig.items() for t, side, score in v)
    rng = np.random.default_rng(4)
    rows = []
    for k in rng.choice(len(flat), 10, replace=False):
        d, t, side, score = flat[k]
        s = days[d]
        e = ev[(ev.ticker == t) & (ev.session == s)].iloc[0]
        acc = pd.Timestamp(e.accepted_at).tz_convert(TZ)
        lo, hi = cutoffs(s, days)
        sym = symbol_of(t)
        z_mine, used = own_z(bars(sym), s, SPY.close, days)
        z_eng = study.z.iat[d, study.z.columns.get_loc(t)]
        rows.append(
            {
                "variant": name,
                "security": t,
                "accession": e.accession,
                "accepted_ny": str(acc)[:19],
                "after_cutoff": lo,
                "by_cutoff": hi,
                "in_window": pd.Timestamp(lo, tz=TZ) < acc <= pd.Timestamp(hi, tz=TZ),
                "session": s,
                "entry_fill": f"close {s}",
                "side": side,
                "z_engine": float(z_eng),
                "z_own": float(z_mine),
                "z_diff": float(z_eng - z_mine),
                "score": score,
                "latest_bar_used": used["close"][0],
                **{k: str(v) for k, v in used.items()},
                "raw_check": raw(sym, s),
            }
        )
    return rows


def perturb_tests(study, reg):
    """Replace every bar after a cut-off with noise; rebuild what the rules read."""
    out = {}
    rng = np.random.default_rng(5)
    days = study.days
    for cut in ["2018-06-15", "2020-03-16"]:
        i = days.index(cut)
        px = {k: v.copy() for k, v in study.px.items()}
        for frame in px.values():
            tail = frame.iloc[i + 1 :]
            frame.iloc[i + 1 :] = tail * rng.uniform(0.5, 1.5, tail.shape)
        h0, h1 = study.h.iloc[: i + 1], s4.half_spread(px).iloc[: i + 1]
        r1 = px["close"].pct_change(fill_method=None)
        z1 = s3.reaction(r1, study.spy.reindex(r1.index)).iloc[: i + 1]
        same = lambda a, b: bool(((a == b) | (a.isna() & b.isna())).all().all())
        elig1 = study.member & px["close"].notna() & s4.half_spread(px).notna()
        sig0 = {
            d: v
            for d, v in s3.event_signals(
                study.ev, study.z, study.elig, reg["variants"]["P1-unscheduled-drift"]["rule"]
            ).items()
            if d <= i
        }
        sig1 = {
            d: v
            for d, v in s3.event_signals(
                study.ev,
                s3.reaction(r1, study.spy.reindex(r1.index)),
                elig1,
                reg["variants"]["P1-unscheduled-drift"]["rule"],
            ).items()
            if d <= i
        }
        out[cut] = {
            "half_spread_unchanged_through_cut": same(h0, h1),
            "z_unchanged_through_cut": same(study.z.iloc[: i + 1], z1),
            "eligibility_unchanged_through_cut": bool(
                (study.elig.iloc[: i + 1] == elig1.iloc[: i + 1]).all().all()
            ),
            "P1_signals_unchanged_through_cut": sig0 == sig1,
            "half_spread_changed_after_cut": not same(
                study.h.iloc[i + 61 :], s4.half_spread(px).iloc[i + 61 :]
            ),
        }
    return out


def member_test(reg):
    """The liquidity universe rebuilt from bars with everything after a cut-off replaced by
    noise; membership through the cut-off must not change."""
    d = reg["data"]
    days = s4.sessions(reg["periods"]["first_session"], reg["periods"]["heldout"][1])
    table = lu.symbol_table(d["snapshots"])
    changes, splits = lu.read_changes([d["changes"]])
    raw = pd.read_parquet(Path(d["bars"]) / "bars.parquet")
    bars, span, history, _ = lu.securities(raw, table, days, changes, splits)
    u = reg["universe"]
    m0 = lu.universe(bars, span, history, days, u["first_rank"], u["last_rank"])[0]
    cut = "2019-06-14"
    after = bars.date > cut
    noisy = bars.copy()
    rng = np.random.default_rng(6)
    for k in ["close", "raw_close", "volume", "high", "low", "open"]:
        noisy.loc[after, k] = noisy.loc[after, k] * rng.uniform(0.2, 5.0, after.sum())
    m1 = lu.universe(noisy, span, history, days, u["first_rank"], u["last_rank"])[0]
    i = days.index(cut)
    a, b = m0.iloc[: i + 1], m1.reindex(columns=m0.columns, fill_value=False).iloc[: i + 1]
    return {
        "cut": cut,
        "member_unchanged_through_cut": bool((a == b).all().all()),
        "member_changed_after_cut": bool(
            (m0.iloc[i + 1 :] != m1.reindex(columns=m0.columns, fill_value=False).iloc[i + 1 :])
            .any()
            .any()
        ),
    }


if __name__ == "__main__":
    report = {}
    reg5 = json.loads(Path(s5.REGISTRATION).read_text())
    st5 = s5.Study(reg5)
    ls = pd.read_parquet("data/listed-daily-2016-2025b/bars.parquet")
    by = {s: g.set_index("date") for s, g in ls.groupby("symbol")}
    rows = []
    for v in ["P1-unscheduled-drift", "P2-earnings-drift"]:
        sig = s5.signals(st5, v)
        lo, hi = reg5["periods"]["development"]
        sig = {d: x for d, x in sig.items() if lo <= st5.days[d] <= hi}
        rows += sample(
            st5,
            sig,
            st5.ev,
            v,
            lambda t: t.split("#")[0],
            lambda s: by[s].close,
            lambda s, day: f"raw close {by[s].raw_close.get(day)}",
        )
    report["perturbation_round5"] = perturb_tests(st5, reg5)
    print(json.dumps(report["perturbation_round5"], indent=1), flush=True)
    report["member_round5"] = member_test(reg5)
    print(report["member_round5"], flush=True)
    del st5
    reg3 = json.loads(Path(s3b.REGISTRATION).read_text())
    st3 = s3b.Study(reg3)
    sp = pd.read_parquet("data/sp500-daily-2015-2025-all/bars.parquet")
    sp["date"] = sp.timestamp.dt.tz_convert(TZ).dt.date.astype(str)
    bys = {s: g.set_index("date") for s, g in sp.groupby("symbol")}
    sig = s3b.signals(st3, "H1-unscheduled-drift")
    lo, hi = reg3["periods"]["development"]
    sig = {d: x for d, x in sig.items() if lo <= st3.days[d] <= hi}
    rows += sample(
        st3,
        sig,
        st3.ev,
        "H1-unscheduled-drift",
        lambda t: t,
        lambda s: bys[s].close if s in bys else pd.Series(dtype=float),
        lambda s, day: "adjusted file only",
    )
    t = pd.DataFrame(rows)
    t.to_csv(OUT / "c4_signals.csv", index=False)
    print(
        t[
            [
                "variant",
                "security",
                "accepted_ny",
                "session",
                "in_window",
                "z_engine",
                "z_own",
                "z_diff",
                "latest_bar_used",
                "close_prev",
                "close",
                "beta_window",
            ]
        ].to_string()
    )
    report["signals_in_window"] = int(t.in_window.sum())
    report["max_abs_z_diff"] = float(t.z_diff.abs().max())
    write_json(OUT / "c4.json", report)
    print(json.dumps({k: v for k, v in report.items() if k.startswith(("signals", "max"))}))
