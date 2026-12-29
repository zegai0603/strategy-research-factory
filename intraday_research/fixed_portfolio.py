"""Registered fixed portfolio: a risk-balanced core with a trend overlay, tested once.

Every symbol gets weight inverse to its 60-session volatility. Half of each weight is always
held; the other half only while the symbol's 250-session total return is positive. Targets
are set at the last session of each month and traded at the next open in the daily factory
account. The passive comparison holds the full inverse-volatility weights. `history` runs on
2016-2025 and refuses the holdout; `holdout` runs once, only when the registration and this
module are committed and unchanged, and never reads past the registered window.
"""

import argparse
import json
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd

from intraday_research.factory_data import load_daily_panel
from intraday_research.factory_strategies import on_schedule
from intraday_research.market_data import write_json
from intraday_research.project import source_hashes
from intraday_research.strategy_factory import DailyEngine, simulate_daily_account, summarize

REGISTRATION = "config/fixed_portfolio_2026.json"
SOURCES = [
    "intraday_research/fixed_portfolio.py",
    "intraday_research/factory_data.py",
    "intraday_research/factory_strategies.py",
    "intraday_research/strategy_factory.py",
    REGISTRATION,
    "uv.lock",
]
SCENARIOS = ["base", "stress", "delay"]


def targets(panel, rules, overlay=True):
    """Account fractions decided at each close: inverse-vol core, optional trend overlay."""
    logc = np.log(panel.close)
    vol = logc.diff().rolling(rules["vol_lookback"]).std()
    inv = 1 / vol
    weight = inv.div(inv.sum(axis=1), axis=0)
    if overlay:
        up = (logc - logc.shift(rules["trend_lookback"]) > 0).astype(float)
        weight = weight * (rules["core_share"] + (1 - rules["core_share"]) * up)
    ready = vol.notna().all(axis=1) & logc.shift(rules["trend_lookback"]).notna().all(axis=1)
    weight = weight.where(ready, 0.0).fillna(0.0)
    return on_schedule(weight, panel.sessions, 21)


def evaluate(panel, reg):
    plan = {"costs": reg["costs"], "portfolio": reg["portfolio"]}
    engine = DailyEngine(panel, plan)
    spy = pd.DataFrame(0.0, index=panel.sessions.index, columns=panel.symbols)
    spy["SPY"] = 1.0
    books = {
        "overlay": targets(panel, reg["rules"]),
        "passive": targets(panel, reg["rules"], overlay=False),
        "spy": spy,
    }
    daily = {(name, k): simulate_daily_account(engine, book.to_numpy(), plan, k)
             for name, book in books.items() for k in SCENARIOS}  # fmt: skip
    return books, daily, {f"{n}/{k}": summarize(v) for (n, k), v in daily.items()}


def committed(paths):
    """True when every path is tracked by git and has no uncommitted change."""
    tracked = subprocess.run(["git", "ls-files", "--error-unmatch", *paths], capture_output=True,
                             check=False)  # fmt: skip
    dirty = subprocess.run(["git", "status", "--porcelain", "--", *paths], capture_output=True,
                           text=True, check=False)  # fmt: skip
    return tracked.returncode == 0 and not dirty.stdout.strip()


def checks(results, rules):
    base, stress = results["overlay/base"]["holdout"], results["overlay/stress"]["holdout"]
    passive = results["passive/base"]["holdout"]
    return {
        "base_sharpe": base["sharpe"] >= rules["min_base_sharpe"],
        "stress_net_pnl_positive": stress["net_pnl"] > 0,
        "beats_passive_sharpe": base["sharpe"] >= passive["sharpe"],
    }


def run(mode, out, registration=REGISTRATION):
    out = Path(out)
    if out.exists():
        raise ValueError(f"Output directory already exists: {out}")
    reg = json.loads(Path(registration).read_text())
    if mode == "history":
        data, splits, reserved = reg["history"], reg["history"]["splits"], reg["holdout"]["window"]
    else:
        if not committed(SOURCES[:-1]):
            raise ValueError("Commit the registration and sources before the holdout run")
        data, splits, reserved = reg["holdout"], {"holdout": reg["holdout"]["window"]}, None
    plan = {"symbols": reg["symbols"], "reserved_holdout": reserved, "splits": splits,
            "data": {"total_return": data["total_return"], "price": data["price"]}}  # fmt: skip
    panel = load_daily_panel(plan)
    books, daily, results = evaluate(panel, reg)
    out.mkdir(parents=True)
    write_json(out / "sources.json", source_hashes(SOURCES))
    for (name, k), frame in daily.items():
        frame.to_csv(out / f"{name}_{k}.csv")
    books["overlay"].to_csv(out / "overlay_targets.csv")
    summary = {"mode": mode, "data": {k: v for k, v in panel.report.items()
                                      if k != "dropped_sessions"}, "results": results}  # fmt: skip
    if mode == "holdout":
        summary["checks"] = checks(results, reg["pass"])
        summary["passes"] = all(summary["checks"].values())
    write_json(out / "summary.json", summary)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("mode", choices=["history", "holdout"])
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    summary = run(args.mode, args.out)
    rows = {k: {s: v["sharpe"] for s, v in by.items()} for k, by in summary["results"].items()}
    print(json.dumps({"sharpe": rows, "checks": summary.get("checks")}, indent=1))


if __name__ == "__main__":
    main()
