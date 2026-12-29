"""Single-stock strategy factory, round 3: 8-K filing events held for weeks.

The data, decision times, account, costs, statistics and gates are round 1's
(`stock_events`). Each 8-K counts for the first session whose 15:40 New York decision is
after EDGAR accepted it, from a CIK only within its identity mapping and on sessions when
its ticker is a member. A filing's reaction is the counting session's return less beta
times SPY's, in standard deviations of the 60 earlier residuals; beta is from the 120
sessions before. Controls move each entry to a random eligible session of the same ticker
in the same year, keeping its side. The registration (`config/stock_events_round3.json`)
fixes every rule before any return is computed; development runs first, and a variant
reaches the held-out years only if it passed, once, behind a receipt written before the run.
"""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from intraday_research import stock_events as se
from intraday_research.event_flags import TZ, assign_sessions
from intraday_research.market_data import digest, write_json
from intraday_research.stock_universe import stock_returns

REGISTRATION = "config/stock_events_round3.json"
OUT = Path("runs/stock-events-round3")
VARIANTS = ["H1-unscheduled-drift", "H2-earnings-drift", "H3-weekend-drift",
            "H4-equity-issue-shorts"]  # fmt: skip


# Filing events


def filing_events(filings, identity, mask):
    """One row per member ticker and 8-K (not 8-K/A): the session it counts for, its
    acceptance time and its item numbers."""
    days = list(mask.index)
    rows = filings[filings.form == "8-K"]
    rows = rows.assign(session=assign_sessions(rows.accepted_at, days).to_numpy())
    rows = rows.dropna(subset=["session"])
    by_cik = {c: g for c, g in rows.groupby("cik")}
    parts = []
    for m in identity["mappings"]:
        if not m["periodic_years_ok"] or m["ticker"] not in mask or m["cik"] not in by_cik:
            continue
        g = by_cik[m["cik"]]
        within = (g.session >= (m.get("from") or days[0])) & (g.session < (m.get("to") or "9999"))
        parts.append(g[within].assign(ticker=m["ticker"]))
    cols = ["ticker", "session", "accepted_at", "accession", "items"]
    if not parts:
        return pd.DataFrame(columns=cols)
    ev = pd.concat(parts, ignore_index=True)
    pos = {d: i for i, d in enumerate(days)}
    member = mask.to_numpy()[[pos[s] for s in ev.session],
                             [mask.columns.get_loc(t) for t in ev.ticker]]  # fmt: skip
    ev = ev[member].drop_duplicates(["ticker", "accession"])
    ev = ev.assign(items=ev["items"].fillna("").str.split(",").apply(
        lambda xs: frozenset(x.strip() for x in xs if x.strip())))  # fmt: skip
    return ev[cols].sort_values(["session", "ticker"]).reset_index(drop=True)


def after_weekend(ev, days):
    """Accepted after the close of a session followed by two or more days without one, and
    before the next session's open."""
    pos = {d: i for i, d in enumerate(days)}
    i = ev.session.map(pos).to_numpy()
    ok = i > 0
    prev = np.where(ok, np.asarray(days)[np.maximum(i - 1, 0)], days[0])
    gap = (pd.to_datetime(ev.session.to_numpy()) - pd.to_datetime(prev)).days
    close = pd.to_datetime([f"{p} 16:00" for p in prev]).tz_localize(TZ)
    open_ = pd.to_datetime([f"{s} 09:30" for s in ev.session]).tz_localize(TZ)
    t = pd.DatetimeIndex(ev.accepted_at).tz_convert(TZ)
    return pd.Series(ok & (gap >= 3) & (t >= close) & (t < open_), index=ev.index)


def reaction(ret, spy, beta_sessions=120, vol_sessions=60):
    """Sessions x tickers: the session's return less beta times SPY's, over the standard
    deviation of the earlier residuals; beta and deviation use earlier sessions only."""
    beta = (ret.rolling(beta_sessions, min_periods=100).cov(spy)
            .div(spy.rolling(beta_sessions, min_periods=100).var(), axis=0).shift(1))  # fmt: skip
    resid = ret - beta.mul(spy, axis=0)
    sd = resid.shift(1).rolling(vol_sessions, min_periods=50).std()
    return resid / sd


def event_signals(ev, z, elig, rule):
    """Entries by session index from the filings that meet `rule`: (ticker, side, score),
    one per ticker and session."""
    days = list(z.index)
    pos = {d: i for i, d in enumerate(days)}
    keep = ev["items"].apply(lambda xs: rule_items(xs, rule))
    if rule.get("weekend"):
        keep &= after_weekend(ev, days)
    out = {}
    for t, s in ev.loc[keep, ["ticker", "session"]].drop_duplicates().itertuples(index=False):
        d = pos[s]
        if t not in elig or t not in z or not elig.iat[d, elig.columns.get_loc(t)]:
            continue
        if rule.get("side"):
            side, score = rule["side"], 1.0
        else:
            zz = z.iat[d, z.columns.get_loc(t)]
            if not np.isfinite(zz) or abs(zz) < rule["z"]:
                continue
            side, score = (1 if zz > 0 else -1), abs(float(zz))
        out.setdefault(d, []).append((t, side, score))
    return out


def rule_items(items, rule):
    if rule.get("exclude") and items & set(rule["exclude"]):
        return False
    return bool(items & set(rule["any"]))


def moved(signals, elig, rng):
    """Each entry on a random eligible session of the same ticker in the same calendar year,
    with the same side and score."""
    days = list(elig.index)
    year = np.asarray([d[:4] for d in days])
    E = elig.to_numpy()
    out = {}
    for d, entries in signals.items():
        for t, side, score in entries:
            c = elig.columns.get_loc(t)
            choices = np.flatnonzero((year == year[d]) & E[:, c])
            dd = int(rng.choice(choices)) if len(choices) else d
            out.setdefault(dd, []).append((t, side, score))
    return out


# Runs


class Study(se.Study):
    """Round 1's loaded data plus eligibility, returns by membership ticker, reactions and
    member 8-Ks."""

    def __init__(self, reg):
        super().__init__(reg)
        self.elig = se.dip_indicators(self.px, self.mask)[0]
        self.mret = stock_returns(self.px["close"], self.switch)
        self.z = reaction(self.mret, self.spy.reindex(self.mret.index))
        folder = Path(reg["data"]["filings"])
        if not (folder / "manifest.json").exists():
            raise ValueError(f"{folder} has no manifest; the download did not finish")
        identity = json.loads(Path(reg["data"]["identity"]).read_text())
        self.ev = filing_events(pd.read_parquet(folder / "filings.parquet"), identity, self.mask)


def rules(reg, variant):
    pos = {**reg["positions"], "hold_sessions": reg["variants"][variant]["hold_sessions"]}
    return {"positions": pos, "costs": reg["costs"]}


def signals(study, variant, rng=None):
    sig = event_signals(study.ev, study.z, study.elig, study.reg["variants"][variant]["rule"])
    return sig if rng is None else moved(sig, study.elig, rng)


def run(study, variant, phase, scenarios, controls=False):
    lo, hi = study.window(phase)
    days = study.days
    i0, i1 = days.index(lo), days.index(hi) + 1
    sig = signals(study, variant)
    close, open_ = study.px["close"].iloc[:i1], study.px["open"].iloc[:i1]
    rule = rules(study.reg, variant)
    out = {"returns": {}, "turnover": {}}
    for sc in scenarios:
        fill = "open" if sc == "delay" else "close"
        r = se.simulate(days[:i1], close, open_, sig, rule, sc, fill)
        out["returns"][sc] = r["return"].iloc[i0:]
        out["turnover"][sc] = float(r.traded.iloc[i0:].sum() / r.equity.iloc[i0:].mean()
                                    / ((i1 - i0) / 252))  # fmt: skip
        out.setdefault("exposure", {})[sc] = float(((r.long + r.short) / r.equity).iloc[i0:].mean())
    out["signals"] = int(sum(len(v) for d, v in sig.items() if i0 <= d < i1))
    if controls:
        out["controls"] = []
        for seed in range(se.SEEDS):
            s = signals(study, variant, np.random.default_rng(seed))
            out["controls"].append(se.simulate(days[:i1], close, open_, s, rule,
                                               "gross")["return"].iloc[i0:])  # fmt: skip
    study.flags("filings")
    years = study.valid["filings"][0]

    def keep(r):
        return r[r.index.str[:4].isin(years)]

    out["returns"] = {sc: keep(r) for sc, r in out["returns"].items()}
    if controls:
        out["controls"] = [keep(c) for c in out["controls"]]
    out["filing_years_valid"] = sorted(years)
    return out


def development(study, variants, out):
    results = {}
    for v in variants:
        res = run(study, v, "development", ["gross", "base", "stress", "delay"], True)
        gross = res["returns"]["gross"]
        beaten = int(sum(gross.mean() > c.mean() for c in res["controls"]))
        results[v] = {"passes_development": beaten == se.SEEDS, "controls_beaten": beaten,
                      "window": list(study.window("development")),
                      "gross_mean_bp": gross.mean() * 1e4,
                      "control_mean_bp": [round(c.mean() * 1e4, 3) for c in res["controls"]],
                      "summary": {sc: se.summary(r, study.spy) for sc, r in res["returns"].items()},
                      "yearly_base": se.yearly(res["returns"]["base"]),
                      "turnover": res["turnover"], "exposure": res["exposure"],
                      "signals": res["signals"],
                      "filing_years_valid": res["filing_years_valid"]}  # fmt: skip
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
        results[v] = {"summary": {sc: se.summary(r, study.spy) for sc, r in res["returns"].items()},
                      "stress": stat, "yearly_stress": se.yearly(stress),
                      "gates": se.gates(stat, study.reg), "turnover": res["turnover"],
                      "signals": res["signals"]}  # fmt: skip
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
