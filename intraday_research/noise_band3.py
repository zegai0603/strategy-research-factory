"""Noise-band round 3 (post hoc): round 2's X3 and X1 with the band widened by a fixed
multiple k of sigma, registered in `config/noise_band_round3.json` before any return.

The bounds become max(open, previous close) x (1 + k sigma) and min(open, previous close) x
(1 - k sigma); entries and exits still use max(upper, VWAP) and min(lower, VWAP), now with the
wider bounds. Everything else, from sessions and sizing to costs, controls and gates, is
round 2's (`noise_band2.py`, unchanged). Development runs first; gate 2 (2024-2025) and gate 2b
(the sector SPDRs, W3 and W4 only) each run once behind their own receipt.
"""

import argparse
import json
from pathlib import Path

import pandas as pd

from intraday_research import noise_band as nb
from intraday_research import noise_band2 as n2
from intraday_research import stock_events as se
from intraday_research.market_data import digest, write_json

REGISTRATION = "config/noise_band_round3.json"
OUT = Path("runs/noise-band-round3")
VARIANTS = ["W1-x3-k1.5", "W2-x3-k2", "W3-basket-k1.5", "W4-basket-k2"]


def widen(inp, k):
    """Round 2's inputs with sigma scaled by k, which is the only place sigma enters the rule."""
    return {
        d: {**x, "sigma": None if x["sigma"] is None else k * x["sigma"]} for d, x in inp.items()
    }


class Study(n2.Study):
    def __init__(self, reg, variant, phase):
        super().__init__(reg, variant, phase)
        for sl in self.book.values():
            sl["inp"] = widen(sl["inp"], reg["variants"][variant]["k"])
        self.plan = n2.plan(self.kind, self.book)  # no round-3 variant uses the VIX


def development(reg, variants, out):
    results = {}
    lo, hi = reg["periods"]["development"]
    for v in variants:
        study = Study(reg, v, "development")
        res = n2.run(study, "development", n2.SCENARIOS, True)
        gross = res["frames"]["gross"]["return"]
        means = [c.mean() for c in res["controls"]]
        beaten = int(sum(gross.mean() > m for m in means))
        summary = {sc: n2.stats(study, f, "development") for sc, f in res["frames"].items()}
        above = summary["stress"]["sharpe"] > summary["stress"]["spy_sharpe"]
        results[v] = {"passes_development": beaten == nb.SEEDS and above, "controls_beaten": beaten,
                      "stress_sharpe_above_spy": above, "gross_mean_bp": gross.mean() * 1e4,
                      "control_mean_bp": [round(m * 1e4, 3) for m in means],
                      "members": list(study.book), "fills_moved": res["fills_moved"],
                      "summary": summary,
                      "yearly": {sc: se.yearly(res["frames"][sc]["return"]) for sc in ["gross", "base"]},
                      "sessions_counted": {s: sum(1 for d in sl["days"] if lo <= d <= hi)
                                           for s, sl in study.book.items()}}  # fmt: skip
        print(f"{v}: beats {beaten}/{nb.SEEDS} controls; stress Sharpe {summary['stress']['sharpe']:.2f} "
              f"vs SPY {summary['stress']['spy_sharpe']:.2f}", flush=True)  # fmt: skip
    path = out / "development.json"
    old = json.loads(path.read_text()) if path.exists() else {}
    write_json(path, {**old, **results})
    return results


def gate(reg, variants, out, phase):
    """Gate 2 (`heldout`) or gate 2b (`new_markets`, W3 and W4 only), each run once per variant
    behind its receipt, only for variants that passed development."""
    dev = json.loads((out / "development.json").read_text())
    receipt_path = out / f"{phase}-receipt.json"
    receipt = json.loads(receipt_path.read_text()) if receipt_path.exists() else {}
    halves = [tuple(h) for h in reg["periods"][f"{phase}_halves"]]
    results = {}
    for v in variants:
        if not dev.get(v, {}).get("passes_development"):
            raise ValueError(f"{v} did not pass development; it is not run on {phase}")
        if phase == "new_markets" and reg["variants"][v].get("members"):
            raise ValueError(f"{v} has no new-market basket")
        if v in receipt:
            raise ValueError(f"{v} was already run on {phase} ({receipt[v]})")
        receipt[v] = pd.Timestamp.now(tz="UTC").isoformat()
        write_json(receipt_path, receipt)
        study = Study(reg, v, phase)
        res = n2.run(study, phase, n2.SCENARIOS)
        stress = n2.stats(study, res["frames"]["stress"], phase, halves)
        results[v] = {"members": list(study.book), "fills_moved": res["fills_moved"],
                      "summary": {sc: n2.stats(study, f, phase) for sc, f in res["frames"].items()},
                      "stress": stress, "gates": se.gates(stress, {"gates": {"heldout": reg["gates"]["heldout"]}}),
                      "yearly": {sc: se.yearly(res["frames"][sc]["return"]) for sc in ["gross", "base", "stress"]},
                      "monthly": {sc: nb.monthly(res["frames"][sc]["return"]) for sc in ["gross", "base"]}}  # fmt: skip
    path = out / f"{phase}.json"
    old = json.loads(path.read_text()) if path.exists() else {}
    write_json(path, {**old, **results, "variants_registered": len(VARIANTS)})
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["development", "gate2", "gate2b"])
    parser.add_argument("--variants", nargs="+")
    parser.add_argument("--out")
    args = parser.parse_args()
    reg = json.loads(Path(REGISTRATION).read_text())
    unknown = set(args.variants or []) - set(VARIANTS)
    if unknown or not args.variants:
        raise ValueError(f"Choose variants from {VARIANTS}")
    out = Path(args.out or OUT)
    out.mkdir(parents=True, exist_ok=True)
    phase = {"development": "development", "gate2": "heldout", "gate2b": "new_markets"}[
        args.command
    ]
    write_json(out / f"{phase}-run.json", {
        "registration_sha256": digest(REGISTRATION), "code_sha256": digest(__file__),
        "round2_code_sha256": digest(n2.__file__), "round1_code_sha256": digest(nb.__file__),
        "variants": args.variants, "started": pd.Timestamp.now(tz="UTC").isoformat()})  # fmt: skip
    if phase == "development":
        development(reg, args.variants, out)
    else:
        gate(reg, args.variants, out, phase)


if __name__ == "__main__":
    main()
