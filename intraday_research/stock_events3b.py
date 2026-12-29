"""Single-stock strategy factory, round 3b: round 3's 8-K rules rerun on corrected data.

Round 3 (`stock_events3`) unchanged in its rules, account, costs and gates, with three
corrections found after it ran:

- 8-K acceptance times come from `data/sec-filings-2015-2025c`, rebuilt from EDGAR. The
  table round 3 used was 4 or 5 hours late on 65% of its rows, which put 6% of member 8-Ks
  a session late and changed about a third of H3's entries.
- The hand map is `config/sec_identity_2026b.json`, with two companies corrected (BBT and
  PARA); DD's and BG's splits were already right.
- A control entry moves to a random eligible session of the same ticker in the same year
  that is more than one holding period away from the event. Round 3's controls could land
  just before the filing and hold through its own reaction, which the rule only trades
  after.

The registration (`config/stock_events_round3b.json`) is committed before any return is
computed; development runs first, and a variant reaches the held-out years only if it
passed, once, behind a receipt written before the run.
"""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from intraday_research import stock_events as se
from intraday_research import stock_events3 as s3
from intraday_research.market_data import digest, write_json

REGISTRATION = "config/stock_events_round3b.json"
OUT = Path("runs/stock-events-round3b")
VARIANTS = s3.VARIANTS


def moved_clear(signals, elig, rng, hold):
    """Each entry on a random eligible session of the same ticker in the same calendar year,
    more than `hold` sessions from the event, with the same side and score. An entry with
    no such session stays where it is."""
    days = list(elig.index)
    year = np.asarray([d[:4] for d in days])
    idx = np.arange(len(days))
    E = elig.to_numpy()
    out = {}
    for d, entries in signals.items():
        for t, side, score in entries:
            c = elig.columns.get_loc(t)
            choices = np.flatnonzero((year == year[d]) & E[:, c] & (np.abs(idx - d) > hold))
            dd = int(rng.choice(choices)) if len(choices) else d
            out.setdefault(dd, []).append((t, side, score))
    return out


# Runs


class Study(s3.Study):
    """Round 3's study, after checking the corrected filings and hand map against their
    registered hashes."""

    def __init__(self, reg):
        d = reg["data"]
        for key, path in d["hashes"].items():
            if digest(path) != d["sha256"][key]:
                raise ValueError(f"{path} does not match the registered hash")
        super().__init__(reg)


def signals(study, variant, rng=None):
    spec = study.reg["variants"][variant]
    sig = s3.event_signals(study.ev, study.z, study.elig, spec["rule"])
    return sig if rng is None else moved_clear(sig, study.elig, rng, spec["hold_sessions"])


def run(study, variant, phase, scenarios, controls=False):
    lo, hi = study.window(phase)
    days = study.days
    i0, i1 = days.index(lo), days.index(hi) + 1
    sig = signals(study, variant)
    close, open_ = study.px["close"].iloc[:i1], study.px["open"].iloc[:i1]
    rule = s3.rules(study.reg, variant)
    out = {"returns": {}, "turnover": {}, "exposure": {}}
    for sc in scenarios:
        fill = "open" if sc == "delay" else "close"
        r = se.simulate(days[:i1], close, open_, sig, rule, sc, fill)
        out["returns"][sc] = r["return"].iloc[i0:]
        out["turnover"][sc] = float(r.traded.iloc[i0:].sum() / r.equity.iloc[i0:].mean()
                                    / ((i1 - i0) / 252))  # fmt: skip
        out["exposure"][sc] = float(((r.long + r.short) / r.equity).iloc[i0:].mean())
    out["signals"] = int(sum(len(v) for d, v in sig.items() if i0 <= d < i1))
    if controls:
        out["controls"] = [se.simulate(days[:i1], close, open_,
                                       signals(study, variant, np.random.default_rng(seed)),
                                       rule, "gross")["return"].iloc[i0:]
                           for seed in range(se.SEEDS)]  # fmt: skip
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
        "round3_code_sha256": digest(s3.__file__), "round1_code_sha256": digest(se.__file__),
        "variants": args.variants, "started": pd.Timestamp.now(tz="UTC").isoformat()})  # fmt: skip
    study = Study(reg)
    (development if args.phase == "development" else heldout)(study, args.variants, out)


if __name__ == "__main__":
    main()
