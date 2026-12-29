"""Single-stock strategy factory, round 5: 8-K filing events on mid and small caps.

Round 3's four filing rules (`stock_events3`) run on round 4's universe and account
(`stock_events4`): the listed universe's ranks 501 to 1,500, per-stock costs from the spread
estimate, and delisted positions closed at their last close. Companies come from
`listed_identity`: each part of a security maps to at most one SEC CIK over the span its
filings cover, and a part with no single match has no filings here. An 8-K that reaches two
members on one session (dual share classes under one CIK) counts once, for the member with
the higher dollar volume. The registration (`config/stock_events_round5.json`) fixes every
rule before any return is computed; development runs first, and a variant reaches the
held-out years only if it passed, once, behind a receipt written before the run.
"""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from intraday_research import listed_universe as lu
from intraday_research import stock_events as se
from intraday_research import stock_events3 as s3
from intraday_research import stock_events4 as s4
from intraday_research.market_data import digest, write_json

REGISTRATION = "config/stock_events_round5.json"
OUT = Path("runs/stock-events-round5")
VARIANTS = ["P1-unscheduled-drift", "P2-earnings-drift", "P3-weekend-drift",
            "P4-equity-issue-shorts"]  # fmt: skip


# Filing events


def identity_mappings(identity):
    """listed_identity rows as round 3's mapping records, by security: `to` becomes the next
    day so that round 3's exclusive bound keeps the last session."""
    lo = pd.to_datetime(identity["from"]).dt.strftime("%Y-%m-%d")
    hi = (pd.to_datetime(identity["to"]) + pd.Timedelta(days=1)).dt.strftime("%Y-%m-%d")
    return {"mappings": [{"ticker": s, "cik": int(c), "periodic_years_ok": True,
                          "from": f, "to": t}
                         for s, c, f, t in zip(identity.security, identity.cik, lo, hi)]}  # fmt: skip


def once_per_filing(ev, dollar):
    """One row per accession and session: the member with the higher 60-session median
    dollar volume through the previous close."""
    if ev.empty:
        return ev
    d = dollar.stack()
    key = list(zip(ev.session, ev.ticker))
    ev = ev.assign(_dv=[d.get(k, np.nan) for k in key])
    ev = ev.sort_values(["session", "accession", "_dv"], ascending=[True, True, False])
    ev = ev.drop_duplicates(["session", "accession"]).drop(columns="_dv")
    return ev.sort_values(["session", "ticker"]).reset_index(drop=True)


def filing_share(ev, member):
    """Per year, the share of member-days with at least one 8-K counted."""
    hit = pd.DataFrame(False, index=member.index, columns=member.columns)
    pos = {d: i for i, d in enumerate(member.index)}
    col = {c: j for j, c in enumerate(member.columns)}
    H = hit.to_numpy()
    for t, s in zip(ev.ticker, ev.session):
        H[pos[s], col[t]] = True
    hit = pd.DataFrame(H, index=member.index, columns=member.columns) & member
    year = member.index.str[:4]
    days = member.sum(axis=1).groupby(year).sum()
    return (hit.sum(axis=1).groupby(year).sum() / days.where(days > 0)).dropna().to_dict()


def valid_years(share, reference):
    """Years whose share is at least half the median of the reference years' shares
    (round 1's rule)."""
    ref = np.median([share[y] for y in reference if y in share])
    return sorted(y for y, v in share.items() if v >= 0.5 * ref)


# Runs


class Study(s4.Study):
    """Round 4's universe, costs and delisting data, with reactions and member 8-Ks."""

    def __init__(self, reg):
        s4.check(reg)
        self.reg = reg
        self.days, self.member, self.px, self.spy, self.span = s4.load_universe(reg)
        close = self.px["close"]
        self.ret = close.pct_change(fill_method=None)
        self.h = s4.half_spread(self.px)
        self.elig = self.member & close.notna() & self.h.notna()
        idx = np.arange(len(self.days))[:, None]
        self.last_bar = np.where(close.notna().to_numpy(), idx, -1).max(axis=0)
        self.z = s3.reaction(self.ret, self.spy.reindex(self.ret.index))
        d = reg["data"]
        folder = Path(d["filings"])
        if not (folder / "manifest.json").exists():
            raise ValueError(f"{folder} has no manifest; the download did not finish")
        identity = pd.read_parquet(d["identity"])
        filings = pd.read_parquet(folder / "filings.parquet")
        ev = s3.filing_events(filings, identity_mappings(identity), self.member)
        dollar = (self.px["raw_close"] * self.px["volume"]).rolling(60, min_periods=50)
        self.ev = once_per_filing(ev, dollar.median().shift(1))
        self.share = filing_share(self.ev, self.member)
        self.years = valid_years(self.share, [str(y) for y in range(2021, 2026)])


def signals(study, variant, rng=None):
    rule = study.reg["variants"][variant]["rule"]
    sig = s3.event_signals(study.ev, study.z, study.elig, rule)
    return sig if rng is None else s3.moved(sig, study.elig, rng)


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

    def keep(r):
        return r[r.index.str[:4].isin(study.years)]

    out["returns"] = {sc: keep(r) for sc, r in out["returns"].items()}
    if controls:
        out["controls"] = [keep(c) for c in out["controls"]]
    return out


def profile(study):
    """Inputs every variant shares, by year: members, member-days with an 8-K, 8-Ks by
    item group, and whether the year is kept."""
    ev = study.ev
    year = ev.session.str[:4]
    items = ev["items"]
    out = {}
    for y in sorted(set(study.member.index.str[:4])):
        e = items[year == y]
        out[y] = {"members_per_session": float(study.member[study.member.index.str[:4] == y]
                                               .sum(axis=1).median()),
                  "member_8ks": len(e),
                  "share_member_days_with_8k": round(study.share.get(y, 0.0), 4),
                  "results_2_02": int(e.apply(lambda s: "2.02" in s).sum()),
                  "equity_sales_3_02": int(e.apply(lambda s: "3.02" in s).sum()),
                  "kept": y in study.years}  # fmt: skip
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
                      "delisted": res["delisted"], "signals": res["signals"],
                      "years_kept": study.years}  # fmt: skip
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
        "universe_code_sha256": digest(lu.__file__), "round3_code_sha256": digest(s3.__file__),
        "round4_code_sha256": digest(s4.__file__), "variants": args.variants,
        "started": pd.Timestamp.now(tz="UTC").isoformat()})  # fmt: skip
    study = Study(reg)
    (development if args.phase == "development" else heldout)(study, args.variants, out)


if __name__ == "__main__":
    main()
