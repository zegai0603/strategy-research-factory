"""Single-stock strategy factory, round 6: insider purchases on mid and small caps.

Open-market purchases (Form 4, code P) by a company's officers and directors, from SEC's
Insider Transactions Data Sets (`insider_trades`), on round 5's universe, companies,
account and costs (`stock_events5`). A purchase filing counts for the first session whose
15:40 New York decision is after EDGAR accepted it, and only when its company is a member.
Each line's price must be within 25% of the stock's raw close on the trade date, which
drops unit errors, and the trade must be at most 5 sessions before the filing. Positions
are long only and held 60 sessions. Controls move each entry to a random eligible session
of the same security in the same year, more than one holding period from the event
(round 3b's). The registration (`config/stock_events_round6.json`) fixes every rule before
any return is computed; development runs first, and a variant reaches the held-out years
only if it passed, once, behind a receipt written before the run.
"""

import argparse
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd

from intraday_research import listed_universe as lu
from intraday_research import stock_events as se
from intraday_research import stock_events3b as s3b
from intraday_research import stock_events4 as s4
from intraday_research import stock_events5 as s5
from intraday_research.event_flags import assign_sessions
from intraday_research.market_data import digest, write_json

REGISTRATION = "config/stock_events_round6.json"
OUT = Path("runs/stock-events-round6")
VARIANTS = ["I1-cluster-buys", "I2-chief-buys", "I3-buys-after-bad-news"]
CHIEF = re.compile(r"\b(?:ceo|cfo|chief\s+executive|chief\s+financial|president)\b",
                   re.IGNORECASE)  # fmt: skip
SAME_LINE = ["accession", "reporter_cik", "trans_date", "trans_code", "shares", "price",
             "direct_indirect", "shares_after", "security_title"]  # fmt: skip


# Purchase filings


def purchase_filings(tx, identity, member, raw_close, rules):
    """One row per member security and Form 4 with at least one valid open-market purchase
    by an officer or director: the session it counts for, the first-listed reporter, whether
    that reporter is a chief officer, and the value of its valid purchase lines."""
    days = list(member.index)
    p = tx[(tx.form.astype(str) == "4") & (tx.trans_code == "P") & (tx.acquired_disposed == "A")]
    p = p[p.director.astype(bool) | p.officer.astype(bool)]
    p = p.drop_duplicates([c for c in SAME_LINE if c in p]).dropna(subset=["accepted_at"])
    p = p.assign(session=assign_sessions(p.accepted_at, days).to_numpy()).dropna(subset=["session"])
    p = p.assign(trade_session=trade_sessions(p.trans_date, days))
    pos = {d: i for i, d in enumerate(days)}
    lag = p.session.map(pos) - p.trade_session.map(pos)
    p = p[p.trade_session.notna() & (lag >= 0) & (lag <= rules["max_lag_sessions"])]
    rows = []
    maps = s5.identity_mappings(identity)["mappings"]
    by_cik = {}
    for m in maps:
        by_cik.setdefault(m["cik"], []).append(m)
    for cik, g in p.groupby(p.issuer_cik.astype(int)):
        for m in by_cik.get(cik, []):
            if m["ticker"] not in member:
                continue
            w = g[(g.session >= m["from"]) & (g.session < m["to"])]
            rows.append(w.assign(ticker=m["ticker"]))
    cols = ["ticker", "session", "accession", "reporter_cik", "chief", "value"]
    if not rows:
        return pd.DataFrame(columns=cols)
    p = pd.concat(rows, ignore_index=True)
    M, R = member.to_numpy(), raw_close.to_numpy()
    c = [member.columns.get_loc(t) for t in p.ticker]
    p = p[M[p.session.map(pos).to_numpy(), c]]
    c = [member.columns.get_loc(t) for t in p.ticker]
    ref = R[p.trade_session.map(pos).to_numpy(), c]
    price = p.price.astype(float).to_numpy()
    ok = (price > 0) & np.isfinite(ref) & (np.abs(price / ref - 1) <= rules["max_price_gap"])
    p = p[ok].assign(value=p.shares.astype(float)[ok] * price[ok])
    p = p.assign(chief=p.officer_title.fillna("").astype(str).str.contains(CHIEF))
    out = p.groupby(["ticker", "session", "accession"], as_index=False).agg(
        reporter_cik=("reporter_cik", "first"), chief=("chief", "max"), value=("value", "sum"))  # fmt: skip
    return out[cols].sort_values(["session", "ticker"]).reset_index(drop=True)


def trade_sessions(dates, days):
    """The last session on or before each trade date."""
    d = np.asarray(days)
    t = pd.to_datetime(dates).dt.strftime("%Y-%m-%d").to_numpy()
    i = np.searchsorted(d, t, side="right") - 1
    return pd.Series(np.where(i >= 0, d[np.maximum(i, 0)], None), index=dates.index)


# Events


def cluster_events(filings, min_reporters, min_value, window_days):
    """A security's cluster starts on the session its distinct buyers over the trailing
    `window_days` calendar days first reach `min_reporters` with at least `min_value`
    bought between them; it ends when the buyers fall below `min_reporters`."""
    out = []
    for t, g in filings.groupby("ticker"):
        g = g.sort_values("session")
        when = pd.to_datetime(g.session).to_numpy()
        active = False
        for k, s in enumerate(g.session):
            recent = (when <= when[k]) & (when > when[k] - np.timedelta64(window_days, "D"))
            w = g[recent]
            n = w.reporter_cik.nunique()
            if n < min_reporters:
                active = False
            elif not active and w.value.sum() >= min_value:
                active = True
                out.append((t, s, float(w.value.sum())))
    return pd.DataFrame(out, columns=["ticker", "session", "score"])


def chief_events(filings, min_value):
    """A purchase filing by a chief officer worth at least `min_value`."""
    f = filings[filings.chief & (filings.value >= min_value)]
    return f.groupby(["ticker", "session"], as_index=False).value.sum().rename(
        columns={"value": "score"})  # fmt: skip


def bad_news_events(filings, shocks, days, min_value, within):
    """A purchase filing worth at least `min_value` 1 to `within` sessions after a session
    on which the company's 8-K drew a reaction at or below the shock threshold; the score
    is that reaction's size."""
    pos = {d: i for i, d in enumerate(days)}
    by = {t: g for t, g in shocks.groupby("ticker")}
    out = []
    for r in filings[filings.value >= min_value].itertuples(index=False):
        g = by.get(r.ticker)
        if g is None:
            continue
        gap = pos[r.session] - g.session.map(pos).to_numpy()
        hit = (gap >= 1) & (gap <= within)
        if hit.any():
            out.append((r.ticker, r.session, float(np.abs(g.z.to_numpy()[hit]).max())))
    ev = pd.DataFrame(out, columns=["ticker", "session", "score"])
    return ev.sort_values("score", ascending=False).drop_duplicates(["ticker", "session"])


def shocks(ev8k, z, threshold):
    """Member 8-K sessions whose reaction is at or below `threshold`."""
    e = ev8k[["ticker", "session"]].drop_duplicates()
    e = e[e.ticker.isin(z.columns)]
    pos = {d: i for i, d in enumerate(z.index)}
    zz = z.to_numpy()[e.session.map(pos).to_numpy(), [z.columns.get_loc(t) for t in e.ticker]]
    return e.assign(z=zz)[np.isfinite(zz) & (zz <= threshold)].reset_index(drop=True)


def to_signals(events, elig):
    """Entries by session index: (security, +1, score) on eligible sessions, one per
    security and session."""
    pos = {d: i for i, d in enumerate(elig.index)}
    out = {}
    for t, s, score in events.drop_duplicates(["ticker", "session"]).itertuples(index=False):
        d = pos[s]
        if t in elig and elig.iat[d, elig.columns.get_loc(t)]:
            out.setdefault(d, []).append((t, 1, score))
    return out


# Runs


class Study(s5.Study):
    """Round 5's universe, costs, 8-Ks and reactions, with member insider purchases."""

    def __init__(self, reg):
        super().__init__(reg)
        d = reg["data"]
        tx = pd.read_parquet(d["insider"])
        identity = pd.read_parquet(d["identity"])
        f = purchase_filings(tx, identity, self.member, self.px["raw_close"], reg["insider"])
        dollar = (self.px["raw_close"] * self.px["volume"]).rolling(60, min_periods=50)
        self.filings = s5.once_per_filing(f, dollar.median().shift(1))


def events(study, variant):
    spec = study.reg["variants"][variant]["rule"]
    if variant.startswith("I1"):
        return cluster_events(study.filings, spec["min_reporters"], spec["min_value"],
                              spec["window_days"])  # fmt: skip
    if variant.startswith("I2"):
        return chief_events(study.filings, spec["min_value"])
    sh = shocks(study.ev, study.z, spec["shock_z"])
    return bad_news_events(study.filings, sh, study.days, spec["min_value"], spec["within"])


def signals(study, variant, rng=None):
    sig = to_signals(events(study, variant), study.elig)
    hold = study.reg["variants"][variant]["positions"]["hold_sessions"]
    return sig if rng is None else s3b.moved_clear(sig, study.elig, rng, hold)


def run(study, variant, phase, scenarios, controls=False):
    lo, hi = study.reg["periods"][phase]
    days = study.days
    i0, i1 = days.index(lo), days.index(hi) + 1
    sig = signals(study, variant)
    close, open_ = study.px["close"].iloc[:i1], study.px["open"].iloc[:i1]
    rule = s4.rules(study.reg, variant)
    out = {"returns": {}, "turnover": {}, "exposure": {}, "delisted": {}}
    for sc in scenarios:
        fill = "open" if sc == "delay" else "close"
        slip = s4.slippage(study.h.iloc[:i1], sc, study.reg["costs"])
        r = s4.simulate(days[:i1], close, open_, sig, rule, sc, fill, slip, study.last_bar)
        part = r.iloc[i0:]
        out["returns"][sc] = part["return"]
        out["turnover"][sc] = float(part.traded.sum() / part.equity.mean() / ((i1 - i0) / 252))
        out["exposure"][sc] = float(((part.long + part.short) / part.equity).mean())
        out["delisted"][sc] = float(part.delisted.sum())
    out["signals"] = int(sum(len(v) for d, v in sig.items() if i0 <= d < i1))
    if controls:
        gross = s4.slippage(study.h.iloc[:i1], "gross", study.reg["costs"])
        out["controls"] = [s4.simulate(days[:i1], close, open_,
                                       signals(study, variant, np.random.default_rng(seed)),
                                       rule, "gross", "close", gross,
                                       study.last_bar)["return"].iloc[i0:]
                           for seed in range(se.SEEDS)]  # fmt: skip
    return out


def profile(study):
    """Inputs every variant shares, by year: member purchase filings, their median value,
    chief-officer filings, and each variant's events."""
    f = study.filings
    year = f.session.str[:4]
    ev = {v: events(study, v) for v in VARIANTS}
    out = {}
    for y in sorted(set(study.member.index.str[:4])):
        g = f[year == y]
        out[y] = {"purchase_filings": len(g), "securities": int(g.ticker.nunique()),
                  "median_value": float(g.value.median()) if len(g) else 0.0,
                  "chief_filings": int(g.chief.sum()),
                  **{v: int((e.session.str[:4] == y).sum()) for v, e in ev.items()}}  # fmt: skip
    return out


def development(study, variants, out):
    results = {"profile": profile(study)}
    for v in variants:
        res = run(study, v, "development", ["gross", "base", "stress", "delay"], True)
        gross = res["returns"]["gross"]
        beaten = int(sum(gross.mean() > c.mean() for c in res["controls"]))
        results[v] = {"passes_development": beaten == se.SEEDS, "controls_beaten": beaten,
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
        "universe_code_sha256": digest(lu.__file__), "round5_code_sha256": digest(s5.__file__),
        "round3b_code_sha256": digest(s3b.__file__), "round4_code_sha256": digest(s4.__file__),
        "variants": args.variants, "started": pd.Timestamp.now(tz="UTC").isoformat()})  # fmt: skip
    study = Study(reg)
    (development if args.phase == "development" else heldout)(study, args.variants, out)


if __name__ == "__main__":
    main()
