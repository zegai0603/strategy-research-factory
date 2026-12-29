"""Frozen, local relative-volume extension. No order or data-purchase APIs."""

import argparse
import html
import json
import shutil
from pathlib import Path

import exchange_calendars as xc
import numpy as np
import pandas as pd
import plotly.graph_objects as go

from intraday_research.context_catalogue import (
    apply_availability,
    attempt,
    context_directions,
    load_development,
)
from intraday_research.market_data import digest, write_json
from intraday_research.project import snapshot_sources, source_hashes, verify_sources
from intraday_research.strategy_catalogue import bootstrap, concentration, ingest, journal

DATA = Path("data/volume-extension")
REG = Path("runs/volume-extension-registration")
FAMILY = "relative_volume_selection"


def read_plan():
    reg = json.loads((REG / "preregistration.json").read_text())
    for name, current, key in [
        ("volume_extension_plan.json", "config/relative_volume.json", "plan_sha256"),
        ("VOLUME_EXTENSION.md", "docs/protocols/relative-volume.md", "protocol_sha256"),
    ]:
        if digest(current) != reg[key] or digest(REG / name) != reg[key]:
            raise ValueError("Registration mismatch")
    verify_sources(
        reg["reused_code_hashes"],
        source_hashes(
            [
                "intraday_research/context_catalogue.py",
                "intraday_research/liquidity_execution.py",
                "intraday_research/strategy_catalogue.py",
                "intraday_research/market_data.py",
                "intraday_research/baseline_execution.py",
                "uv.lock",
            ]
        ),
    )
    if digest(DATA / "requests.json") != reg["requests_sha256"]:
        raise ValueError("Registered data requests changed")
    amendment = json.loads((REG / "acquisition-amendment.json").read_text())
    recovery = json.loads((DATA / "recovery_requests.json").read_text())
    if (
        digest(DATA / "recovery_requests.json") != amendment["requests_sha256"]
        or len(recovery) != amendment["recovery_requests"]
        or amendment["performance_examined"]
    ):
        raise ValueError("Pre-result acquisition amendment mismatch")
    plan = json.loads(Path("config/relative_volume.json").read_text())
    if plan["families"] != {FAMILY: {"parameters": [1.5, 2.0], "primary": 1.5}}:
        raise ValueError("Unregistered variants")
    if any(b["end"] >= "2025-01-01" for b in plan["blocks"]):
        raise ValueError("Holdout forbidden")
    return plan


def raw_block(block, plan):
    frames = []
    for period in plan["periods"]:
        if block["start"] <= period["start"] <= block["end"]:
            folder = DATA / period["name"]
            meta = json.loads((folder / "manifest.json").read_text())
            for name, sha in meta["files"].items():
                if digest(folder / name) != sha:
                    raise ValueError("Raw snapshot changed")
            frames.extend(pd.read_parquet(folder / f"{s}.parquet") for s in plan["symbols"])
    return pd.concat(frames, ignore_index=True)


def prepare():
    """Inspect missingness only, before running strategies; select repair queries by date."""
    plan = read_plan()
    acquisition = ingest(DATA, plan)
    write_json(DATA / "acquisition.json", acquisition)
    gaps = []
    for block in plan["blocks"]:
        raw = raw_block(block, plan)
        frame = raw.pivot(index="timestamp", columns="symbol", values="close")
        schedule = xc.get_calendar("XNYS", start=block["start"], end=block["end"]).schedule.loc[
            block["start"] : block["end"]
        ]
        for _, day in schedule.iterrows():
            index = pd.date_range(day.open, day.close, freq="min", inclusive="left")
            missing = frame.reindex(index=index, columns=plan["symbols"]).isna()
            for symbol in plan["symbols"]:
                loc = np.flatnonzero(missing[symbol])
                for group in np.split(loc, np.flatnonzero(np.diff(loc) > 1) + 1):
                    for i in group:
                        gaps.append(
                            {
                                "start": index[i].isoformat(),
                                "end": (index[i] + pd.Timedelta(minutes=1)).isoformat(),
                                "symbol": symbol,
                                "consecutive_missing": len(group),
                            }
                        )
    gaps.sort(key=lambda x: (x["start"], x["symbol"]))
    selected = [g for g in gaps if g["consecutive_missing"] <= 2][: plan["gap_repair_limit"]]
    jobs = [{"key": str(i), **g} for i, g in enumerate(selected)]
    for name, body in [("missingness.json", gaps), ("gap_requests.json", jobs)]:
        path = DATA / name
        if path.exists() and json.loads(path.read_text()) != body:
            raise ValueError("Previously registered repair selection changed")
        write_json(path, body)
    print(
        json.dumps(
            {
                "missing_symbol_minutes": len(gaps),
                "selected_repairs": len(jobs),
                "missing_downloads": acquisition["missing_download_sessions"],
            }
        )
    )


def resolved_gaps():
    """Invalid or absent repair evidence remains an exclusion, never an invented observation."""
    evidence, audit = {}, []
    for job in json.loads((DATA / "gap_requests.json").read_text()):
        reason = "odd_lot_only"
        volume = 0
        try:
            rows = {}
            for kind in ["bars", "trades"]:
                b = json.loads((DATA / f"{kind}-{job['key']}.json").read_text())["data"]
                req = b["request"]
                if (
                    req["symbols"] != [job["symbol"]]
                    or req["feed"] != "sip"
                    or req["sort"] != "asc"
                    or (kind == "bars" and req.get("timeframe") != "1Min")
                    or pd.Timestamp(req["start"]) != pd.Timestamp(job["start"])
                    or pd.Timestamp(req["end"]) != pd.Timestamp(job["end"])
                    or b["counts"]["records"] >= req["limit"]
                ):
                    raise ValueError("Unverified request or capped response")
                actual = b[kind].get(job["symbol"], [])
                if len(actual) != b["counts"]["records"]:
                    raise ValueError("Record count mismatch")
                rows[kind] = [
                    r
                    for r in actual
                    if pd.Timestamp(job["start"])
                    <= pd.Timestamp(r["timestamp"])
                    < pd.Timestamp(job["end"])
                ]
            if (
                rows["bars"]
                or not rows["trades"]
                or not all(
                    "I" in t["conditions"] and t["size"] > 0 and t["price"] > 0
                    for t in rows["trades"]
                )
            ):
                raise ValueError("Gap not established as odd-lot-only")
            volume = sum(t["size"] for t in rows["trades"])
            evidence[(pd.Timestamp(job["start"]), job["symbol"])] = volume
        except (FileNotFoundError, ValueError, KeyError) as error:
            reason = f"unresolved: {error}"
        audit.append({**job, "classification": reason, "observed_odd_lot_volume": volume})
    return evidence, audit


def load_extension(plan):
    odd, audit = resolved_gaps()
    panels, quality, scoring = [], [], []
    for block in plan["blocks"]:
        bars, q = apply_availability(
            raw_block(block, plan), block["start"], block["end"], plan["symbols"], odd, []
        )
        q.update(period=block["name"], warmup_dates=q["dates"][:5], scored_dates=q["dates"][5:])
        q["scored_sessions"] = len(q["scored_dates"])
        q["coverage"] = q["scored_sessions"] / (q["expected_sessions"] - 5)
        panels.append(bars)
        scoring.extend(q["scored_dates"])
        quality.append(q)
    combined = {k: pd.concat([b[k] for b in panels]) for k in panels[0]}
    mask = combined["close"].index.strftime("%Y-%m-%d").isin(scoring)
    return panels, {k: v.loc[mask] for k, v in combined.items()}, quality, audit


def gate_checks(row, scenarios, period_pnl, quality, plan):
    g = plan["gates"]
    return {
        "history_coverage": row.sessions >= g["min_sessions"]
        and all(q["coverage"] >= g["min_coverage_each_period"] for q in quality),
        "active_sessions": row.active_sessions >= plan["min_active_sessions"],
        "valid_execution": bool(scenarios.valid.all()),
        "positive_all_scenarios": bool((scenarios.net_pnl > 0).all()),
        "drawdown": bool((scenarios.max_drawdown <= g["max_drawdown"]).all()),
        "positive_regimes": int((period_pnl > 0).sum()) >= g["min_positive_periods"],
        "day_concentration": row.top5_day_share <= g["max_top5_positive_day_share"],
        "period_concentration": row.top_period_share <= g["max_positive_period_share"],
        "parameter_stability": row.family_positive_fraction >= g["min_family_positive_fraction"],
        "multiple_testing": row.p_bonferroni <= g["familywise_alpha"],
    }


def run_study(out):
    plan = read_plan()
    ingest(DATA, plan)  # Verify exported bars still match the prepared raw snapshots.
    out = Path(out)
    if out.exists():
        raise ValueError("Use a fresh output directory")
    out.mkdir(parents=True)
    sources = [
        "intraday_research/relative_volume_study.py",
        "config/relative_volume.json",
        "docs/protocols/relative-volume.md",
        "tests/test_relative_volume_study.py",
        "intraday_research/context_catalogue.py",
        "intraday_research/liquidity_execution.py",
        "intraday_research/strategy_catalogue.py",
        "intraday_research/baseline_execution.py",
        "intraday_research/market_data.py",
        "tests/test_strategy_catalogue.py",
        "tests/test_context_catalogue.py",
        "config/context_catalogue.json",
        "config/strategy_catalogue.json",
        "uv.lock",
    ]
    current_sources = snapshot_sources(out, sources)
    shutil.copy2(REG / "preregistration.json", out / "preregistration.json")
    shutil.copy2(REG / "acquisition-amendment.json", out / "acquisition-amendment.json")
    write_json(out / "source_hashes.json", current_sources)
    write_json(
        out / "input_hashes.json", {str(p): digest(p) for p in DATA.rglob("*") if p.is_file()}
    )
    journal(out, stage="study", status="started")
    panels, bars, quality, repairs = load_extension(plan)
    write_json(out / "data_quality.json", quality)
    write_json(out / "gap_evidence.json", repairs)
    for k in ["observed", "tradable"]:
        bars[k].to_parquet(out / f"{k}.parquet")
    old_plan = json.loads(Path("config/context_catalogue.json").read_text())
    old_panels, old_bars, _, _ = load_development(
        "data/catalogue-20260910", "data/catalogue2-evidence", old_plan
    )
    results, metrics, failed = {}, [], []
    for parameter in plan["families"][FAMILY]["parameters"]:
        name = f"{FAMILY}-{parameter:g}"
        old_signal = pd.concat(
            [context_directions(p, FAMILY, parameter, old_plan) for p in old_panels]
        ).loc[old_bars["close"].index]
        regression = attempt(
            out, name, FAMILY, parameter, "base", old_bars, old_signal, old_plan, "regression"
        )
        if regression is None:
            failed.append(f"regression:{name}")
        else:
            original = Path("runs/catalogue2-screen") / f"development--{name}--base"
            pd.testing.assert_frame_equal(
                regression["orders"], pd.read_parquet(original / "orders.parquet")
            )
            pd.testing.assert_series_equal(
                regression["equity"], pd.read_parquet(original / "equity.parquet").equity
            )
        signal = pd.concat([context_directions(p, FAMILY, parameter, plan) for p in panels]).loc[
            bars["close"].index
        ]
        signal.to_parquet(out / f"signals-{parameter:g}.parquet")
        for scenario in plan["scenarios"]:
            run = attempt(out, name, FAMILY, parameter, scenario, bars, signal, plan, "extension")
            if run is None:
                failed.append(f"{name}:{scenario}")
                continue
            metrics.append(
                {"candidate": name, "parameter": parameter, "scenario": scenario, **run["metrics"]}
            )
            if scenario == "base":
                results[name] = run
        print(f"Finished {name}", flush=True)
    scenarios = pd.DataFrame(metrics)
    scenarios.to_csv(out / "scenarios.csv", index=False)
    if failed:
        write_json(out / "failures.json", failed)
        raise ValueError("Independent runs finished; see recorded failures")
    daily = pd.DataFrame({n: r["daily"]["return"] for n, r in results.items()})
    pnl = pd.DataFrame({n: r["daily"].pnl for n, r in results.items()})
    monthly = pnl.groupby(pnl.index.str[:7]).sum()
    periods = pd.DataFrame(
        {b["name"]: pnl.loc[b["start"] : b["end"]].sum() for b in plan["blocks"]}
    ).T
    summary = (
        scenarios[scenarios.scenario == "base"].set_index("candidate").join(bootstrap(daily, plan))
    )
    summary["p_all_recorded"] = np.minimum(1, summary.p_raw * plan["cumulative_comparison_claims"])
    summary["family_positive_fraction"] = float((summary.net_pnl > 0).mean())
    attribution = []
    for name, run in results.items():
        summary.loc[name, "active_sessions"] = (
            run["orders"].timestamp.dt.strftime("%Y-%m-%d").nunique()
        )
        summary.loc[name, "top5_day_share"] = concentration(run["daily"].pnl, 5)
        summary.loc[name, "top_period_share"] = concentration(periods[name], 1)
        row = summary.loc[name]
        checks = gate_checks(
            row, scenarios[scenarios.candidate == name], periods[name], quality, plan
        )
        summary.loc[name, "qualifies"] = all(checks.values())
        summary.loc[name, "failed_gates"] = ", ".join(k for k, v in checks.items() if not v)
        summary.loc[name, "gross_same_quantities"] = (
            row.net_pnl + row.fees + row.impact + row.borrow
        )
        for dimension in ["symbol", "direction"]:
            a = run["orders"].groupby(dimension).net_realized.sum()
            for bucket, value in a.items():
                attribution.append(
                    {
                        "candidate": name,
                        "dimension": dimension,
                        "bucket": bucket,
                        "net_pnl": value,
                        "positive_profit_share": max(0, value) / a.clip(lower=0).sum()
                        if a.clip(lower=0).sum()
                        else 0,
                    }
                )
    for filename, frame in [
        ("comparison.csv", summary),
        ("daily_returns.csv", daily),
        ("daily_pnl.csv", pnl),
        ("monthly_pnl.csv", monthly),
        ("period_pnl.csv", periods),
        ("correlations.csv", daily.corr()),
    ]:
        frame.to_csv(out / filename)
    attrib = pd.DataFrame(attribution)
    attrib.to_csv(out / "attribution.csv", index=False)
    render(out, summary, scenarios, daily, monthly, periods, quality, attrib, plan)
    shortlist = summary.index[summary.qualifies.astype(bool)].tolist()
    journal(out, stage="study", status="completed", shortlist=shortlist)
    write_json(
        out / "completion.json",
        {
            "research_status": "simulations_finished_pending_independent_audit",
            "extension_runs": 8,
            "regression_runs": 2,
            "scored_sessions": len(daily),
            "shortlist": shortlist,
            "holdout_accessed": False,
        },
    )
    print(out.resolve() / "report.html")


def render(out, summary, scenarios, daily, monthly, periods, quality, attribution, plan):
    shortlist = summary.index[summary.qualifies.astype(bool)].tolist()
    coverage_ok = len(daily) >= plan["gates"]["min_sessions"] and all(
        q["coverage"] >= plan["gates"]["min_coverage_each_period"] for q in quality
    )
    verdict = (
        "Qualifies for a separately registered walk-forward study: " + ", ".join(shortlist)
        if shortlist
        else "No variant qualifies for a walk-forward study."
    )
    if not coverage_ok:
        verdict = (
            "Inconclusive: registered data-coverage requirements failed. No variant qualifies."
        )

    def table(frame):
        return (
            '<div class="scroll">'
            + frame.to_html(float_format=lambda x: f"{x:,.4f}", border=0)
            + "</div>"
        )

    chart = go.Figure()
    for name in daily:
        chart.add_scatter(
            x=list(range(1, len(daily) + 1)),
            y=plan["initial_cash"] * ((1 + daily[name]).cumprod() - 1),
            name=name,
        )
    chart.update_layout(
        title="Net P&L on fixed extension sessions",
        xaxis_title="Scored session (calendar gaps omitted)",
        yaxis_title="USD",
    )
    text = f"# Relative-volume extension\n\n{verdict}\n\n{len(daily)} scored sessions in four previously unused blocks. The strategy and execution code were frozen before data retrieval.\n\n"
    for name, r in summary.iterrows():
        text += f"- {name}: ${r.net_pnl:,.2f} net; {int(r.active_sessions)} active days; {r.max_drawdown:.2%} maximum drawdown; failed gates: {r.failed_gates}.\n"
    text += "\nNo threshold changes or automatic endpoint extensions. Previous studies are preserved; the 2025–2026 holdout remains untouched. Fills, borrowing and costs remain assumed.\n"
    (out / "findings.md").write_text(text)
    quality_table = pd.DataFrame(
        [
            {
                k: q[k]
                for k in [
                    "period",
                    "expected_sessions",
                    "resolved_sessions",
                    "scored_sessions",
                    "coverage",
                ]
            }
            for q in quality
        ]
    )
    view = summary[
        [
            "net_pnl",
            "net_return",
            "gross_same_quantities",
            "max_drawdown",
            "turnover",
            "fees",
            "impact",
            "active_sessions",
        ]
    ]
    sections = [
        f"<h1>Relative-volume historical extension</h1><p class='verdict'>{html.escape(verdict)}</p><p>{len(daily)} scored sessions · $100,000 initial capital · two unchanged variants · eight execution scenarios.</p>",
        "<p><a href='docs/protocols/relative-volume.md'>Frozen protocol</a> · <a href='preregistration.json'>Registration</a> · <a href='acquisition-amendment.json'>Pre-result acquisition amendment</a> · <a href='attempts.jsonl'>Attempt journal</a> · <a href='comparison.csv'>Comparison CSV</a></p>",
        "<p>Repeated connector errors exhausted the initial retry limit for 16 daily requests. Before examining strategy performance, an explicit amendment allowed one recovery request per ETF for those same dates (80 requests). Original endpoints, strategy parameters, costs and gates were unchanged; errors and the original registration remain preserved.</p>",
        "<h2>What was tested</h2><p>At minute 30, select the ETF with the highest opening relative volume among instruments meeting the unchanged 1.5×/2× threshold and 20 bps opening-move filter. Follow its direction until minute 150, with processing latency and shared-account execution limits. The same five ETFs, costs and four stress scenarios are retained. Each candidate is its own $100,000 account; their P&Ls are not additive portfolio contributions.</p>",
        "<h2>Data coverage</h2>"
        + table(quality_table)
        + "<p>First five resolved days per quarter are warm-up. History continues across months within a quarter. Unknown gaps exclude the common date; verified odd-lot gaps carry valuation marks only, and cannot supply signals or fills. <a href='data_quality.json'>Full exclusions</a> · <a href='gap_evidence.json'>Repair evidence</a>.</p>",
        "<h2>Net performance</h2>"
        + table(view)
        + "<p>Returns and drawdowns are fractions; turnover is total traded notional divided by $100,000. Gross adds modeled execution costs back on the same executed quantities; it is not a zero-cost resimulation. No CAGR or S&P 500 outperformance claim.</p>",
        chart.to_html(full_html=False, include_plotlyjs=True),
        "<h2>Cost sensitivity</h2>"
        + table(scenarios.pivot(index="candidate", columns="scenario", values="net_pnl"))
        + "<p>Double costs include the one-day-per-short-cover borrow proxy. Additional delay and half-volume capacity are separate stresses. Earlier measured quotes are on different dates and do not certify extension fills. Minimum fees per simulated child order, impact and historical short availability remain assumptions.</p>",
        "<h2>Gate decisions and parameter stability</h2>"
        + table(
            summary[
                [
                    "qualifies",
                    "failed_gates",
                    "family_positive_fraction",
                    "top5_day_share",
                    "top_period_share",
                ]
            ]
        ),
        "<h2>Net P&L by registered block</h2>"
        + table(periods)
        + "<p>The three-positive-period requirement applies to three of these four preregistered quarters. This is explicitly a different aggregation length from the earlier four-month screen.</p><h2>Monthly results</h2>"
        + table(monthly),
        "<h2>Profit concentration by instrument and direction</h2>"
        + table(attribution)
        + "<p>Positive-profit shares use positive contributions, not net profit. Top-day/block shares equal one if there are no positive contributions.</p>",
        "<h2>Daily return correlation</h2>" + table(daily.corr()),
        "<h2>Statistical evidence</h2>"
        + table(
            summary[["daily_mean", "ci_low", "ci_high", "p_raw", "p_bonferroni", "p_all_recorded"]]
        )
        + "<p>Shared 9,999 five-day circular bootstrap draws within months; fixed seed. Bonferroni corrections count 42 and 153 recorded comparisons. Intervals are descriptive, not simultaneous confidence bounds. Post-selection follow-up and human-selected historical regimes do not establish independent prospective performance.</p>",
        "<h2>Decision and limits</h2><p>"
        + html.escape(verdict)
        + " No variant is automatically promoted to paper execution. Weak or negative performance is unsuccessful; insufficient coverage/activity/statistical evidence is inconclusive. Neither authorizes further data extensions or tuning. Original results and the reserved 2025–2026 holdout are preserved. Corporate-action adjustments, historical borrow and actual fill availability remain unverified.</p>",
    ]
    (out / "report.html").write_text(
        "<!doctype html><html lang='en'><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>Relative-volume extension</title><style>body{font:15px/1.6 system-ui;max-width:1300px;margin:32px auto;padding:0 24px;background:#f7f9fc;color:#182a3e}.verdict{font-size:24px;font-weight:600}h2{margin-top:36px}.scroll{overflow:auto;background:white}table{border-collapse:collapse;font-size:12px}td,th{padding:8px;border:1px solid #dde3ec}a{color:#185bbb}</style><body>"
        + "\n".join(sections)
        + "</body></html>"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["prepare", "run"])
    parser.add_argument("--out")
    args = parser.parse_args()
    if args.command == "prepare":
        prepare()
    elif not args.out:
        parser.error("run requires a fresh --out directory")
    else:
        run_study(args.out)
