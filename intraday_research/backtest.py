"""Local research CLI. This module has no trading/order submission API."""

import argparse
import html
import json
import platform
import subprocess
import uuid
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from vectorbt.portfolio.enums import RejectedOrderError

from intraday_research.baseline_execution import metrics, signals, simulate, weights
from intraday_research.market_data import (
    benchmark_returns,
    digest,
    download,
    import_connector,
    load_sessions,
    write_json,
)
from intraday_research.project import snapshot_sources, source_hashes, verify_sources

SOURCES = [
    "intraday_research/backtest.py",
    "intraday_research/baseline_execution.py",
    "intraday_research/market_data.py",
    "pyproject.toml",
    "uv.lock",
]


def config_read(path):
    c = json.loads(Path(path).read_text())
    if len(set(c["symbols"])) != len(c["symbols"]) or not {"SPY", "QQQ"}.issubset(c["symbols"]):
        raise ValueError("Unique symbols including SPY and QQQ are required")
    if not 0 < c["gross_limit"] <= 0.95 or not 0 < c["per_symbol_limit"] <= c["gross_limit"]:
        raise ValueError("Use gross_limit <= 0.95 and a positive per-symbol cap")
    if c["initial_cash"] <= 0 or c["bar_minutes"] not in (1, 5, 10, 15, 30):
        raise ValueError("Invalid cash or bar_minutes")
    for key in (
        "commission_per_share",
        "minimum_commission",
        "service_tax_rate",
        "execution_bps_per_side",
        "other_fees_per_share",
        "annual_short_borrow_rate",
    ):
        if not np.isfinite(c[key]) or c[key] < 0:
            raise ValueError(f"Invalid nonnegative cost: {key}")
    if not c["development_end"] < c["holdout_start"] <= c["holdout_end"]:
        raise ValueError("Development and holdout periods must not overlap")
    if c["train_years"] < 1 or c["evaluation_years"] < 1:
        raise ValueError("Walk-forward windows must span at least one year")
    required = {"opening_range", "trend", "vwap_reversion", "relative_value"}
    if set(c["families"]) != required:
        raise ValueError("Configure exactly the four documented families")
    for family, parameters in c["families"].items():
        if not parameters or any(not np.isfinite(p) or p <= 0 for p in parameters):
            raise ValueError(f"Invalid parameter search: {family}")
    return c


def candidates(config):
    return [(family, p) for family, params in config["families"].items() for p in params]


def new_run(root, mode, config, folder):
    path = Path(root) / (datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8])
    path.mkdir(parents=True)
    git = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=False)
    write_json(
        path / "run.json",
        {
            "status": "IN PROGRESS",
            "mode": mode,
            "config": config,
            "data": str(Path(folder).resolve()),
            "python": platform.python_version(),
            "source_sha256": source_hashes(SOURCES),
            "git_revision": git.stdout.strip() if git.returncode == 0 else None,
            "started_at": datetime.now(UTC).isoformat(),
        },
    )
    snapshot_sources(path, SOURCES)
    write_json(path / "config/baseline.json", config)
    return path


def journal(path, item):
    with (path / "experiments.jsonl").open("a") as f:
        f.write(json.dumps(item, allow_nan=False, default=str) + "\n")


def block_test(returns, trials, repeats=10000):
    """One-sided centered moving-block bootstrap; a diagnostic, not a promise of an edge."""
    r = returns.to_numpy(float)
    if len(r) < 252:
        return {"status": "insufficient history", "sessions": len(r), "trials": trials}
    rng = np.random.default_rng(42)
    centered = r - r.mean()
    blocks = (len(r) + 4) // 5
    exceed, means = 0, []
    for _ in range((repeats + 99) // 100):
        starts = rng.integers(0, len(r), size=(100, blocks, 1))
        ix = ((starts + np.arange(5)) % len(r)).reshape(100, -1)[:, : len(r)]
        m = centered[ix].mean(axis=1)
        exceed += int((m >= r.mean()).sum())
        means.extend(m + r.mean())
    p = (exceed + 1) / (repeats + 1)
    return {
        "status": "diagnostic only",
        "block_sessions": 5,
        "one_sided_p": p,
        "bonferroni_p": min(1.0, p * trials),
        "trials": trials,
        "mean_daily_return_95pct_interval": np.quantile(means, [0.025, 0.975]).tolist(),
        "note": "Assumes blocks approximate dependence; does not correct unrecorded human research.",
    }


def summarize(path, run, name, config):
    m = metrics(run, config["initial_cash"])
    journal(path, {"candidate": name, "status": "evaluated", "metrics": m})
    return {"candidate": name, **m}


def evaluate_candidates(path, bars, config):
    rows, best = [], {}
    for family, p in candidates(config):
        name = f"{family}:{p}"
        journal(path, {"candidate": name, "status": "started"})
        target = weights(signals(bars, family, p, config), config)
        try:
            run = simulate(bars, target, config)
        except (ValueError, RejectedOrderError) as exc:
            rejected = {"candidate": name, "status": "rejected", "error": str(exc)}
            journal(path, rejected)
            rows.append(rejected)
            print(f"{name}: rejected — {exc}", flush=True)
            continue
        row = summarize(path, run, name, config)
        row["status"] = "evaluated"
        rows.append(row)
        # A fixed, documented selection rule: best daily Sharpe, then net return.
        score = row["daily_sharpe"] if row["daily_sharpe"] is not None else row["net_return"]
        if family not in best or score > best[family][0]:
            best[family] = (score, p)
        print(f"{name}: net {row['net_return']:.2%}, orders {row['orders']}", flush=True)
    if not best:
        raise ValueError("All candidates were rejected; inspect experiments.jsonl")
    return pd.DataFrame(rows), {f: x[1] for f, x in best.items()}


def combined_target(bars, selection, config):
    directions = sum(signals(bars, family, p, config) for family, p in selection.items())
    # A family with no valid candidate leaves its allocation in cash.
    return weights(directions / len(config["families"]), config)


def all_trial_count(root):
    count = 0
    for p in Path(root).glob("*/experiments.jsonl"):
        count += sum(
            json.loads(line).get("status") == "started" for line in p.read_text().splitlines()
        )
    return max(count + 1, 1)  # Include the combined selection.


def report(path, table, run, stress, delay, bars, quality, selection, config, mode, folder, trials):
    base = metrics(run, config["initial_cash"])
    b_returns, benchmark_name = benchmark_returns(folder, bars)
    benchmark = config["initial_cash"] * (1 + b_returns).cumprod()
    daily = run["daily"].copy()
    analysis = pd.DataFrame({"strategy": daily, "benchmark": b_returns}).fillna({"strategy": 0})
    # Missing strategy sessions remain cash days; excluded data is explicitly a validation failure.
    falling = analysis.benchmark < 0
    comparison = {
        "benchmark": benchmark_name,
        "benchmark_return": float(benchmark.iloc[-1] / config["initial_cash"] - 1),
        "strategy_return_on_benchmark_down_days": float(
            (1 + analysis.loc[falling, "strategy"]).prod() - 1
        ),
        "benchmark_down_days": int(falling.sum()),
        "note": "Down days are descriptive, not proof of profitability throughout a bear market.",
    }
    stat = block_test(analysis.strategy, trials)
    gates = {
        "positive_net_return": base["net_return"] > 0,
        "positive_with_double_costs": metrics(stress, config["initial_cash"])["net_return"] > 0,
        "positive_with_two_minute_delay": metrics(delay, config["initial_cash"])["net_return"] > 0,
        "drawdown_within_limit": base["max_drawdown"] <= config["max_drawdown_gate"],
        "at_least_252_sessions": len(daily) >= 252,
        "no_missing_sessions": not quality["dropped_sessions"],
        "total_return_benchmark_available": "total-return proxy" in benchmark_name,
        "multiple_testing_diagnostic": stat.get("bonferroni_p", 1) < 0.05,
    }
    posture = "INCONCLUSIVE — research only; no strategy approved for paper deployment"
    if mode == "screen":
        posture = "DEVELOPMENT SCREEN — selected on these data; not independent evidence"
    if len(daily) < 60:
        posture = "SETUP SMOKE TEST — too little data for profitability claims"
    results = {
        "posture": posture,
        "mode": mode,
        "combined": base,
        "comparison": comparison,
        "double_costs": metrics(stress, config["initial_cash"]),
        "delayed_execution": metrics(delay, config["initial_cash"]),
        "gates": gates,
        "statistics": stat,
        "selection": selection,
        "limits": [
            "Historical short availability is unverified.",
            "Fees, spreads and borrow are stated scenarios, not actual broker fills.",
            "Minute bars cannot verify executable quotes, halts or queue position.",
            "Cash earns zero interest; no leverage; quantities are whole shares.",
            "VWAP uses reported per-minute VWAP, not chart-image recognition.",
            "Fixed ETF universe; conclusions do not cover individual-stock selection.",
        ],
    }
    write_json(path / "results.json", results)
    write_json(path / "data_quality.json", quality)
    table.to_csv(path / "candidates.csv", index=False)
    run["orders"].to_csv(path / "orders.csv", index=False)
    run["trades"].to_csv(path / "trades.csv", index=False)
    run["equity"].to_csv(path / "equity.csv", header=["equity"])
    analysis.to_csv(path / "daily_returns.csv", index_label="date")
    yearly = analysis.groupby(pd.to_datetime(analysis.index).year).agg(lambda x: (1 + x).prod() - 1)
    yearly.to_csv(path / "yearly_returns.csv", index_label="year")
    fig = go.Figure()
    fig.add_scatter(x=run["equity"].index, y=run["equity"], name="Combined strategy")
    fig.add_scatter(x=pd.to_datetime(benchmark.index), y=benchmark, name=benchmark_name)
    fig.update_layout(template="plotly_white", title="Account equity (USD)", height=430)
    body = f"""<!doctype html><html lang="en"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1"><title>Local intraday research</title>
    <style>body{{font:16px system-ui;max-width:1150px;margin:40px auto;padding:0 24px;color:#19252d}}
    table{{border-collapse:collapse;width:100%;font-size:13px}}td,th{{padding:9px;border-bottom:1px solid #ddd;text-align:left}}
    .notice{{padding:18px;background:#fff3d6;border-left:4px solid #bc8300}}pre{{white-space:pre-wrap}}h2{{margin-top:36px}}</style>
    <h1>Local intraday research</h1><p class="notice">{html.escape(posture)}</p>
    <p>One US$100,000 account · {len(daily)} observed sessions · {html.escape(mode)} · historical simulation</p>
    {fig.to_html(full_html=False, include_plotlyjs=True)}
    <h2>Candidate experiments</h2><p>Every configured variant is shown. Development rankings are not forecasts.</p>
    {table.to_html(index=False, float_format=lambda x: f"{x:.5f}", escape=True)}
    <h2>Validation gates</h2>{pd.DataFrame.from_dict(gates, orient="index", columns=["Passed"]).to_html()}
    <h2>Calendar-year returns</h2>{yearly.to_html(float_format=lambda x: f"{x:.2%}")}
    <h2>Assumptions and evidence limits</h2><pre>{html.escape(json.dumps(results, indent=2))}</pre>
    <h2>Data quality</h2><pre>{html.escape(json.dumps(quality, indent=2))}</pre></html>"""
    (path / "report.html").write_text(body)
    return results


def research(args, config):
    mode = args.command
    frozen = None
    if mode == "holdout":
        frozen = json.loads(Path(args.frozen).read_text())
        verify_sources(frozen["source_sha256"], source_hashes(SOURCES))
        if frozen["config"] != config:
            raise ValueError("Frozen configuration/code changed; do not retune against the holdout")
        receipt = (
            Path(args.runs)
            / f"holdout-{config['holdout_start']}-{config['holdout_end']}.consumed.json"
        )
        if receipt.exists():
            raise ValueError(
                "This holdout period has already been consumed; inspect its recorded run"
            )
        start, end = config["holdout_start"], config["holdout_end"]
    else:
        if args.end and args.end > config["development_end"]:
            raise ValueError(
                "Holdout data cannot be screened; use an explicit frozen holdout evaluation"
            )
        start, end = (
            args.start,
            min(args.end or config["development_end"], config["development_end"]),
        )
        if start and start > config["development_end"]:
            raise ValueError("Holdout data cannot be screened")
    path = new_run(args.runs, mode, config, args.data)
    try:
        bars, quality = load_sessions(args.data, config["symbols"], start, end)
        if mode == "holdout":
            if quality["start"] != start or quality["end"] != end:
                raise ValueError("Holdout dataset does not cover the entire frozen period")
            write_json(receipt, {"run": str(path.resolve()), "consumed_at": datetime.now(UTC)})
            selection = frozen["selection"]
            table = pd.DataFrame([{"candidate": f"{f}:{p}"} for f, p in selection.items()])
            target = combined_target(bars, selection, config)
        elif mode == "walkforward":
            dates = bars["close"].index.tz_convert("America/New_York")
            first_year, last_year = dates[0].year, dates[-1].year
            selections, tables = [], []
            target = pd.DataFrame(0.0, index=dates, columns=config["symbols"])
            target.index = bars["close"].index
            evaluated = np.zeros(len(dates), dtype=bool)
            for year in range(
                first_year + config["train_years"], last_year + 1, config["evaluation_years"]
            ):
                train = (dates.year >= year - config["train_years"]) & (dates.year < year)
                test = (dates.year >= year) & (dates.year < year + config["evaluation_years"])
                if not test.any() or len(set(dates[train].date)) < config["train_years"] * 200:
                    continue
                train_bars = {k: b.loc[train] for k, b in bars.items()}
                fold_table, chosen = evaluate_candidates(path, train_bars, config)
                tables.append(fold_table.assign(training_ends=year - 1))
                test_bars = {k: b.loc[test] for k, b in bars.items()}
                target.loc[test] = combined_target(test_bars, chosen, config)
                selections.append({"evaluation_year": year, "chosen": chosen})
                evaluated |= test
            if not evaluated.any():
                raise ValueError(
                    "Walk-forward needs at least three training years and one evaluation year"
                )
            bars = {k: b.loc[evaluated] for k, b in bars.items()}
            target = target.loc[evaluated]
            table = pd.concat(tables, ignore_index=True)
            selection = selections
            write_json(path / "folds.json", selections)
        else:
            table, selection = evaluate_candidates(path, bars, config)
            target = combined_target(bars, selection, config)
        journal(path, {"candidate": "combined", "status": "started"})
        run = simulate(bars, target, config)
        stress = simulate(bars, target, config, cost_multiplier=2)
        delayed = simulate(bars, target, config, delay_minutes=2)
        results = report(
            path,
            table,
            run,
            stress,
            delayed,
            bars,
            quality,
            selection,
            config,
            mode,
            args.data,
            all_trial_count(args.runs),
        )
        manifest = json.loads((path / "run.json").read_text())
        manifest["status"] = "COMPLETE"
        manifest["posture"] = results["posture"]
        write_json(path / "run.json", manifest)
        print(f"Report: {path / 'report.html'}", flush=True)
    except Exception as exc:
        manifest = json.loads((path / "run.json").read_text())
        manifest.update(status="FAILED", error=str(exc))
        write_json(path / "run.json", manifest)
        journal(path, {"status": "failed", "error": str(exc)})
        raise


def freeze(run_path):
    run_path = Path(run_path)
    run = json.loads((run_path / "run.json").read_text())
    result = json.loads((run_path / "results.json").read_text())
    quality = json.loads((run_path / "data_quality.json").read_text())
    if (
        run["status"] != "COMPLETE"
        or run["mode"] != "screen"
        or result["combined"]["sessions"] < 756
        or quality["dropped_sessions"]
    ):
        raise ValueError("Freeze requires a completed development screen with >=756 clean sessions")
    if quality["end"] != run["config"]["development_end"]:
        raise ValueError("Development screen must end at the configured development boundary")
    if not result["gates"]["total_return_benchmark_available"]:
        raise ValueError("A verified total-return benchmark is required before freezing")
    out = run_path / "frozen.json"
    if out.exists():
        raise ValueError("Selection is already frozen")
    write_json(
        out,
        {
            "config": run["config"],
            "selection": result["selection"],
            "source_sha256": run["source_sha256"],
            "development_run": str(run_path.resolve()),
            "results_sha256": digest(run_path / "results.json"),
        },
    )
    print(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="config/baseline.json")
    sub = parser.add_subparsers(dest="command", required=True)
    for cmd in ("download", "import", "validate", "screen", "walkforward", "holdout", "freeze"):
        p = sub.add_parser(cmd)
        if cmd == "freeze":
            p.add_argument("run")
            continue
        if cmd == "import":
            p.add_argument("--source", required=True)
            p.add_argument("--out", required=True)
        elif cmd == "download":
            p.add_argument("--out", required=True)
            p.add_argument("--start", default="2016-01-01")
            p.add_argument("--end", default="2024-12-31")
            p.add_argument("--symbols", help="Comma-separated; defaults to the config symbols")
            p.add_argument("--adjustment", default="raw", choices=["raw", "split", "all"])
            p.add_argument("--timeframe", default="1Min", choices=["1Min", "1Day"])
        else:
            p.add_argument("--data", default="data/sample")
            if cmd in ("screen", "walkforward", "holdout"):
                p.add_argument("--runs", default="runs")
            if cmd == "holdout":
                p.add_argument("--frozen", required=True)
            else:
                p.add_argument("--start")
                p.add_argument("--end")
    args = parser.parse_args()
    config = config_read(args.config)
    try:
        if args.command == "download":
            symbols = args.symbols.split(",") if args.symbols else config["symbols"]
            download(args.out, symbols, args.start, args.end, args.adjustment, args.timeframe)
        elif args.command == "import":
            import_connector(args.source, args.out, config["symbols"])
        elif args.command == "validate":
            _, quality = load_sessions(
                args.data,
                config["symbols"],
                args.start,
                min(args.end or config["development_end"], config["development_end"]),
            )
            print(json.dumps(quality, indent=2))
        elif args.command == "freeze":
            freeze(args.run)
        else:
            research(args, config)
    except (ValueError, FileNotFoundError, KeyError) as exc:
        parser.exit(2, f"Error: {exc}\n")


if __name__ == "__main__":
    main()
