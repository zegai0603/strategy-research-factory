"""Reproducible local catalogue study. No broker or network execution code."""

import argparse
import html
import json
import os
import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from intraday_research.liquidity_execution import PAIRED, directions, simulate_catalogue
from intraday_research.market_data import (
    digest,
    load_sessions,
    normalize,
    validate_frame,
    write_json,
)
from intraday_research.project import ROOT, snapshot_sources


def variants(plan):
    rows = [
        (f"{family}-{p:g}", family, p)
        for family, spec in plan["families"].items()
        for p in spec["parameters"]
    ]
    if len(rows) != plan["hypothesis_budget"] or len(rows) + 1 != plan["comparison_claims"]:
        raise ValueError("Parameter budget mismatch")
    return rows


def verify_plan(plan_path, registration):
    plan = json.loads(Path(plan_path).read_text())
    registered = json.loads((Path(registration) / "preregistration.json").read_text())
    if digest(plan_path) != registered["plan_sha256"]:
        raise ValueError("Plan changed after preregistration")
    if digest(Path(registration) / "CATALOGUE.md") != registered["protocol_sha256"]:
        raise ValueError("Protocol snapshot changed")
    if any(p["end"] >= plan["holdout_start"] for p in plan["periods"]):
        raise ValueError("Reserved holdout access forbidden")
    variants(plan)
    return plan, registered


def ingest(source, plan):
    """Verify exported request bounds/caps before reusing strict session validation."""
    source = Path(source)
    jobs = json.loads((source / "requests.json").read_text())
    all_rows, provenance, missing = [], {}, []
    for job in jobs:
        if (
            not any(
                job["period"] == p["name"] and p["start"] <= job["key"] <= p["end"]
                for p in plan["periods"]
            )
            or job["key"] >= plan["holdout_start"]
        ):
            raise ValueError("Download request outside registered development periods")
        paths = [source / (job["key"] + ".json")]
        if not paths[0].exists():
            paths = sorted(source.glob(job["key"] + "-part*.json"))
        if not paths:
            missing.append(job["key"])
            continue
        seen = set()
        for path in paths:
            body = json.loads(path.read_text())
            request = body["request"]
            if request.get("timeframe") != "1Min" or request.get("feed") != "sip":
                raise ValueError(f"Wrong feed/timeframe in {path}")
            if pd.Timestamp(request["start"]) != pd.Timestamp(job["start"]) or pd.Timestamp(
                request["end"]
            ) != pd.Timestamp(job["end"]):
                raise ValueError(f"Mismatched request bounds: {path}")
            count = sum(len(rows) for rows in body["bars"].values())
            if count >= request["limit"] or count != body["counts"]["records"]:
                raise ValueError(f"Truncated or mismatched count: {path}")
            if set(body["bars"]) != set(request["symbols"]):
                raise ValueError(f"Missing response symbols: {path}")
            for symbol, rows in body["bars"].items():
                if symbol not in plan["symbols"] or symbol in seen:
                    raise ValueError(f"Unexpected/duplicate symbol: {path}")
                seen.add(symbol)
                records = [
                    dict(zip(["timestamp", "open", "high", "low", "close", "volume", "vwap"], r))
                    for r in rows
                ]
                frame = normalize(records, symbol)
                if (
                    (frame.timestamp < pd.Timestamp(job["start"]))
                    | (frame.timestamp > pd.Timestamp(job["end"]))
                ).any():
                    raise ValueError(f"Out-of-request bars: {path}")
                frame = frame[frame.timestamp < pd.Timestamp(job["end"])]
                validate_frame(frame)
                all_rows.append(frame)
            provenance[path.name] = digest(path)
        if seen != set(plan["symbols"]):
            missing.append(job["key"])
    if not all_rows:
        raise ValueError("No development data available")
    frame = pd.concat(all_rows, ignore_index=True)
    validate_frame(frame)
    for period in plan["periods"]:
        folder = source / period["name"]
        selected = frame[frame.timestamp.dt.strftime("%Y-%m") == period["name"]]
        if folder.exists():
            meta = json.loads((folder / "manifest.json").read_text())
            if meta.get("raw_checksums") != provenance:
                raise ValueError("Input exports changed; choose a fresh data directory")
            continue
        folder.mkdir()
        for symbol in plan["symbols"]:
            selected[selected.symbol == symbol].sort_values("timestamp").to_parquet(
                folder / f"{symbol}.parquet", index=False
            )
        write_json(
            folder / "manifest.json",
            {
                "source": "Connected Alpaca SIP 1-minute exports",
                "symbols": plan["symbols"],
                "start": period["start"],
                "end": period["end"],
                "adjustment": "Connector default, not independently verified",
                "files": {p.name: digest(p) for p in folder.glob("*.parquet")},
                "raw_checksums": provenance,
                "missing_download_sessions": missing,
            },
        )
    return {
        "missing_download_sessions": missing,
        "raw_checksums": provenance,
        "failed_request_files": sorted(p.name for p in source.glob("error-*.json")),
    }


def development_data(source, plan):
    panels, score_dates, quality = [], [], []
    for period in plan["periods"]:
        bars, q = load_sessions(Path(source) / period["name"], plan["symbols"])
        days = bars["close"].index.tz_convert("America/New_York").strftime("%Y-%m-%d")
        dates = days.unique().tolist()
        score = dates[plan["warmup_complete_sessions"] :]
        if not score:
            raise ValueError(f"No scored sessions after warm-up in {period['name']}")
        q.update(
            period=period["name"],
            warmup_dates=dates[: plan["warmup_complete_sessions"]],
            scored_dates=score,
            scored_sessions=len(score),
            coverage=len(score) / (q["expected_sessions"] - plan["warmup_complete_sessions"]),
        )
        panels.append(bars)
        score_dates.extend(score)
        quality.append(q)
    combined = {k: pd.concat([b[k] for b in panels]) for k in panels[0]}
    mask = (
        combined["close"]
        .index.tz_convert("America/New_York")
        .strftime("%Y-%m-%d")
        .isin(score_dates)
    )
    return panels, {k: v.loc[mask] for k, v in combined.items()}, quality


def bootstrap(daily_returns, plan):
    """Common circular block draws preserve cross-candidate dependence and month strata."""
    values = daily_returns.to_numpy()
    if not np.isfinite(values).all():
        raise ValueError("Bootstrap requires identical observed dates, without missing candidates")
    spec = plan["bootstrap"]
    rng = np.random.default_rng(spec["seed"])
    samples = np.zeros((spec["repeats"], values.shape[1]))
    periods = daily_returns.index.str[:7]
    for period in periods.unique():
        month = values[periods == period]
        n = len(month)
        starts = rng.integers(
            0, n, size=(spec["repeats"], int(np.ceil(n / spec["block_sessions"])))
        )
        indices = (starts[..., None] + np.arange(spec["block_sessions"])) % n
        indices = indices.reshape(spec["repeats"], -1)[:, :n]
        samples += month[indices].sum(axis=1)
    samples /= len(values)
    observed = values.mean(axis=0)
    centered_null = samples - observed
    p = (1 + (centered_null >= observed).sum(axis=0)) / (spec["repeats"] + 1)
    ci = np.quantile(samples, [0.025, 0.975], axis=0)
    return pd.DataFrame(
        {
            "daily_mean": observed,
            "ci_low": ci[0],
            "ci_high": ci[1],
            "p_raw": p,
            "p_bonferroni": np.minimum(1, p * plan["comparison_claims"]),
        },
        index=daily_returns.columns,
    )


def concentration(values, top_n):
    positive = values.clip(lower=0)
    return float(positive.nlargest(top_n).sum() / positive.sum()) if positive.sum() > 0 else 1.0


def data_requirements(source, quality, out):
    source, out = Path(source), Path(out)
    requests = {j["key"]: j for j in json.loads((source / "requests.json").read_text())}
    gaps = []
    for q in quality:
        observed = {
            s: pd.DatetimeIndex(pd.read_parquet(source / q["period"] / f"{s}.parquet").timestamp)
            for s in q["source"]["symbols"]
        }
        for day in q["dropped_sessions"]:
            request = requests[day["date"]]
            expected = pd.date_range(request["start"], request["end"], freq="min", inclusive="left")
            for symbol, count in day["missing_minutes"].items():
                missing = expected.difference(observed[symbol])
                if len(missing) != count:
                    raise ValueError("Gap evidence does not reconcile with session validation")
                for timestamp in missing:
                    gaps.append(
                        {
                            "date": day["date"],
                            "symbol": symbol,
                            "timestamp_utc": timestamp,
                            "timestamp_ny": timestamp.tz_convert("America/New_York"),
                        }
                    )
    pd.DataFrame(gaps, columns=["date", "symbol", "timestamp_utc", "timestamp_ny"]).to_csv(
        out / "missing_minutes.csv", index=False
    )
    (out / "data_requirements.md").write_text(
        "# Exact additional evidence requirements\n\n"
        "The available-data catalogue screen is finished. No purchase is needed to reproduce it. "
        "Its strict common-session policy falls short of the preregistered history/coverage gates; "
        "buying more ordinary bars cannot resolve a genuine trading halt. Do not relax the gate or fabricate tradable bars to promote a candidate.\n\n"
        "1. `missing_minutes.csv` lists every missing symbol/minute in UTC and New York time. "
        "For these intervals, consolidated SIP trades and quotes with trade conditions, exchange timestamps, "
        "sequence/correction flags and the vendor's bar-eligibility definition are needed to distinguish absent eligible trades "
        "from a feed gap. A verified no-trade interval needs explicit non-tradable handling, not a fabricated fill.\n"
        "2. Official halt/resumption timestamps are needed for SPY, QQQ, IWM, TLT and GLD on March 9, 12, 16 and 18, 2020. "
        "The gap dates coincide with the four market-wide circuit-breaker events confirmed by "
        "[NYSE](https://www.nyse.com/article/assessing-nyse-model-performance). A future, separately registered study must model "
        "halted intervals as unavailable for orders while maintaining valuation, then resume on actual eligible observations. "
        "The present screen keeps its original exclusion rule, so it cannot demonstrate survival of those events.\n"
        "3. To replace assumed historical costs, obtain consolidated bid/ask prices and displayed sizes immediately before and "
        "at the unique timestamps in `execution_events.csv`, with halt/locked/crossed-market flags. These cover the five ETFs "
        "in October 2019, March 2020, June 2022 and November 2023. Quotes alone still do not establish queue priority or market impact.\n"
        "4. Any later executable short-strategy study needs historical short availability/locate status and applicable charges "
        "for each symbol/session, plus verified corporate-action adjustment metadata. These are not established by the current exports.\n\n"
        "These requirements describe evidence needed for stronger execution and crisis claims, not a recommendation to purchase data "
        "or automatically extend a losing strategy. No additional data was purchased and no holdout dates were requested.\n"
    )


def journal(out, **record):
    with (Path(out) / "attempts.jsonl").open("a") as file:
        file.write(json.dumps({"time": pd.Timestamp.now(tz="UTC").isoformat(), **record}) + "\n")


def save_run(out, name, run):
    folder = Path(out) / name
    folder.mkdir()
    run["orders"].to_parquet(folder / "orders.parquet", index=False)
    run["daily"].to_csv(folder / "daily.csv")
    pd.DataFrame({"equity": run["equity"], "residual_notional": run["residual"]}).to_parquet(
        folder / "equity.parquet"
    )
    write_json(folder / "metrics.json", run["metrics"])


def execute_attempt(out, stage, name, family, parameter, scenario, bars, signal, plan):
    metadata = {
        "stage": stage,
        "candidate": name,
        "family": family,
        "parameter": parameter,
        "scenario": scenario,
    }
    journal(out, **metadata, status="started")
    try:
        run = simulate_catalogue(bars, signal, plan, scenario, paired=family in PAIRED)
        save_run(out, ("pilot-" + name if stage == "pilot_sanity" else name + "--" + scenario), run)
    except Exception as error:  # noqa: BLE001 -- retain failures and finish independent trials
        journal(out, **metadata, status="failed", error=str(error))
        return None
    journal(
        out,
        **metadata,
        status="completed" if run["metrics"]["valid"] else "invalid",
        problems=run["metrics"]["problems"],
    )
    return run


def report(out, summary, all_metrics, periods, attribution, returns, quality, plan, pilot):
    out = Path(out)
    base = summary.sort_values("net_pnl", ascending=False)
    shortlist = base.index[base.qualifies].tolist()
    verdict = (
        "Candidates meeting all preregistered gates: " + ", ".join(shortlist)
        if shortlist
        else "No candidate meets all preregistered gates for a longer walk-forward study."
    )
    coverage = pd.DataFrame(
        [
            {
                k: q[k]
                for k in [
                    "period",
                    "expected_sessions",
                    "complete_sessions",
                    "scored_sessions",
                    "coverage",
                ]
            }
            for q in quality
        ]
    )
    base.to_csv(out / "comparison.csv")
    all_metrics.to_csv(out / "scenarios.csv", index=False)
    periods.to_csv(out / "period_pnl.csv")
    attribution.to_csv(out / "attribution.csv", index=False)
    returns.to_csv(out / "daily_returns.csv")
    correlation = returns.corr()
    correlation.to_csv(out / "correlations.csv")
    cross_family = pd.DataFrame(
        [
            {"first": a, "second": b, "correlation": correlation.loc[a, b]}
            for i, a in enumerate(correlation.index)
            for b in correlation.index[i + 1 :]
            if base.loc[a, "family"] != base.loc[b, "family"] and "fixed_mixture" not in (a, b)
        ]
    ).sort_values("correlation", key=abs, ascending=False)
    cross_family.to_csv(out / "cross_family_correlations.csv", index=False)
    concise = base[
        ["net_pnl", "net_return", "max_drawdown", "turnover", "positive_periods", "p_bonferroni"]
    ].copy()
    concise[["net_return", "max_drawdown"]] *= 100
    concise.columns = [
        "Net P&L ($)",
        "Return (%)",
        "Max DD (%)",
        "Turnover (x)",
        "Positive months",
        "Adjusted p",
    ]
    stress_pnl = all_metrics.pivot(index="candidate", columns="scenario", values="net_pnl").reindex(
        base.index
    )
    n_strategies = int((base.family != "fixed_mixture").sum())
    n_losing = int(((base.family != "fixed_mixture") & (base.net_pnl < 0)).sum())
    top_name, top = base.index[0], base.iloc[0]
    top_stress = float(stress_pnl.loc[top_name, "double_costs_borrow"])
    headline = (
        f"{n_losing} of {n_strategies} strategy variants lost money in base costs. "
        f"Best observed: {top_name}, ${top.net_pnl:,.2f}; double-cost/borrow stress ${top_stress:,.2f}. "
        f"Only {len(returns)} sessions were scored, against the {plan['gates']['min_sessions']}-session minimum. "
        "No profitability filter was applied to the three-day pilot."
    )
    statistics = base[
        ["daily_mean", "ci_low", "ci_high", "p_raw", "p_bonferroni", "p_all_recorded_trials"]
    ].copy()
    statistics[["daily_mean", "ci_low", "ci_high"]] *= 100
    statistics = statistics.rename(
        columns={
            "daily_mean": "Mean daily return (%)",
            "ci_low": "CI low (%)",
            "ci_high": "CI high (%)",
        }
    )
    stability = (
        base[base.family != "fixed_mixture"]
        .groupby("family")
        .agg(
            variants=("net_pnl", "count"),
            min_pnl=("net_pnl", "min"),
            max_pnl=("net_pnl", "max"),
            median_pnl=("net_pnl", "median"),
            positive_fraction=("family_positive_fraction", "first"),
        )
    )
    stability.to_csv(out / "parameter_stability.csv")
    with (out / "findings.md").open("w") as f:
        f.write(f"# Catalogue comparison\n\n{verdict}\n\n")
        f.write(headline + "\n\n")
        f.write(
            f"{len(base)} comparisons across {len(returns)} scored sessions, following five warm-up sessions in each selected month. "
            "These are development results under assumed execution, not out-of-sample evidence or an S&P 500 outperformance claim.\n\n"
        )
        for name, row in base.iterrows():
            f.write(
                f"- {name}: ${row.net_pnl:,.2f}, drawdown {row.max_drawdown:.2%}; "
                f"adjusted p={row.p_bonferroni:.4f}; failed gates: {row.failed_gates or 'none'}.\n"
            )
        f.write(
            "\nDo not tune losing variants against these same periods. A gate-passing candidate would justify a separately frozen "
            "longer walk-forward protocol, not paper or live deployment. With no qualifier, preserve the negative findings; "
            "reopening research needs an independent economic hypothesis or better execution evidence, not a threshold rescue.\n"
        )

    def table(frame):
        return (
            '<div class="scroll">'
            + frame.to_html(float_format=lambda x: f"{x:,.3f}", border=0, na_rep="N/A")
            + "</div>"
        )

    curve = go.Figure()
    for name in returns:
        curve.add_scatter(
            x=list(range(1, len(returns) + 1)),
            y=100000 * ((1 + returns[name]).cumprod() - 1),
            name=name,
            mode="lines",
            visible=True if name in base.head(5).index else "legendonly",
        )
    curve.update_layout(
        title="Selected-window cumulative net P&L — top five shown, click others",
        xaxis_title="Scored session (gaps between months omitted)",
        yaxis_title="USD",
    )
    heat = go.Figure(
        go.Heatmap(
            z=correlation.to_numpy(),
            x=correlation.columns,
            y=correlation.index,
            zmin=-1,
            zmax=1,
            colorscale="RdBu",
            reversescale=True,
        )
    )
    heat.update_layout(
        title="Daily net-return correlations (undefined for constant series)",
        height=850,
        margin={"l": 250, "b": 250},
    )
    sections = [
        f"<h1>Bounded intraday catalogue</h1><p class='verdict'>{html.escape(verdict)}</p>",
        "<p>Ten hypotheses · 24 variants + one fixed mixture · $100,000 per shared account · local simulation only</p>",
        "<p class='highlight'>" + html.escape(headline) + "</p>",
        (
            f"<p>The retained VWAP 15-bps baseline returned <strong>${base.loc['vwap_reversion-0.0015', 'net_pnl']:,.2f}</strong>. "
            f"The fixed mixture returned <strong>${base.loc['fixed_mixture', 'net_pnl']:,.2f}</strong>. "
            "These are selected-window results under the stated cost assumptions.</p>"
        ),
        (
            "<p><a href='CATALOGUE.md'>Frozen hypotheses, exact rules, mechanisms, failure conditions and research sources</a> · "
            "<a href='catalogue_plan.json'>Frozen parameter budget</a> · <a href='attempts.jsonl'>Every attempt</a> · "
            "<a href='comparison.csv'>Comparison CSV</a> · <a href='scenarios.csv'>All execution scenarios</a> · "
            "<a href='implementation_clarifications.md'>Pre-result implementation clarifications</a></p>"
        ),
        (
            "<h2>Interpretation and limits</h2><p>Four deliberately selected historical months are development data. "
            "The three-day January 2024 pilot is a software/execution sanity check, never a profitability gate. "
            "No 2025–2026 holdout was read. No annualized return, guaranteed profitability, or S&amp;P 500 outperformance claim is supported.</p>"
        ),
        (
            "<p>Signal decisions use completed bars; fills begin one minute later (three in the latency stress). "
            "Integer positions share capital, with 95% gross targets, 20% per symbol and paired entry scaling. "
            "The fixed mixture averages primary directions before trading one account; it is not a sum of independently funded returns.</p>"
        ),
        "<h2>Common data and missing sessions</h2>" + table(coverage),
        (
            "<p>All symbols require every scheduled minute. Missing sessions are excluded for every candidate; the first five "
            "complete sessions per month warm up every rule. The quality log distinguishes missing bars from missing downloads. "
            "The excluded March 9, 12, 16 and 18 sessions coincide with the four market-wide circuit breakers "
            "<a href='https://www.nyse.com/article/assessing-nyse-model-performance'>confirmed by NYSE</a>. "
            "Excluding these extreme days limits crisis conclusions; missing halt bars are not simply bad vendor data. "
            "<a href='data_quality.json'>Full exclusions and dates</a> · <a href='acquisition.json'>Acquisition evidence</a> · "
            "<a href='missing_minutes.csv'>Exact missing minutes</a> · <a href='data_requirements.md'>Additional evidence requirements</a>.</p>"
        ),
        "<h2>Net performance</h2>" + table(concise),
        "<h2>Why candidates did not qualify</h2>"
        + table(base[["qualifies", "failed_gates"]]).replace(
            'class="dataframe"', 'class="dataframe gates"'
        ),
        curve.to_html(full_html=False, include_plotlyjs=True),
        "<h2>Regime attribution: net USD</h2>" + table(periods),
        (
            "<h2>Cost and execution sensitivity</h2><p>Measured evidence consists only of 411 January 2024 one-second quote observations. "
            "They do not measure historical fills or depth. Assumptions: asset floors SPY 1.2, QQQ 1.3, IWM 1.6, TLT 1.6, GLD 1.3 bps per side, "
            "or 10% of the preceding minute range, whichever is larger; IBKR Pro fixed fees plus regulatory charges and 9% GST. "
            "Fees are prospective current schedules, not historical invoices. Intraday borrow is conditionally zero and availability is unverified. "
            "The double-cost scenario also charges a 3% annual full-day-per-cover borrow proxy. Delay and half-liquidity stresses change fills.</p>"
        ),
        (
            f"<p><a href='{html.escape(os.path.relpath(ROOT / 'runs/execution-cost-review-20260910/report.html', out), quote=True)}'>Preserved measured-quote review</a>. "
            "The range-based impact estimate and per-partial-fill minimums are conservative modeling choices, not calibrated historical execution measurements. "
            "Cost-dominated losses can reject an implementation under these assumptions without proving that its underlying mechanism never exists.</p>"
        ),
        "<p>Net P&amp;L in USD in each execution scenario:</p>" + table(stress_pnl),
        "<details><summary>Full turnover, costs and liquidity diagnostics</summary>"
        + table(all_metrics)
        + "</details>",
        (
            "<p>Capacity is floor(1% of preceding minute volume), halved under liquidity stress, not measured order-book depth. "
            "Each partial fill incurs a child-order minimum fee. Fill ratio divides fills by minute-level requested shares including retries; "
            "it is not a broker fill probability. Exits begin ten minutes before the scheduled close. Residual positions invalidate a run; "
            "no unlimited closing fills are supplied. P&L and equity audits for invalid runs are diagnostic only.</p>"
        ),
        "<h2>Parameter stability</h2>" + table(stability),
        "<h2>Profit concentration</h2><p>Day/month shares divide by the sum of positive P&L, not net P&L. "
        "A value of 1 means all gains are concentrated there or no positive observations exist. Symbol/direction attribution uses "
        "realized fill-price P&L less fees; invalid runs may retain unrealized exposure.</p>"
        + table(base[["top5_positive_day_share", "top_positive_period_share"]])
        + "<details><summary>Symbol and long/short attribution</summary>"
        + table(attribution)
        + "</details>",
        "<h2>Candidate correlations</h2>" + heat.to_html(full_html=False, include_plotlyjs=False),
        "<p>Largest absolute correlations between distinct strategy families:</p>"
        + table(cross_family.head(10)),
        (
            "<p><a href='correlations.csv'>Full matrix</a>. Shared dates and common random bootstrap draws preserve cross-candidate dependence. "
            "Correlation is descriptive and is not used to optimize the mixture.</p>"
        ),
        (
            "<h2>False-discovery control</h2><p>9,999 seeded five-session circular block draws within each month estimate the null "
            "distribution of centered mean daily returns. The screening p-value uses Bonferroni ×25; a sensitivity column also counts "
            "39 prior strategy trials and 72 earlier cost scenarios (×136). Intervals are descriptive mean daily-return intervals, not "
            "simultaneous confidence bounds. Small samples, chosen regimes, previous human research, five-day dependence assumptions, "
            "and unknown historical borrowing/price adjustments limit the inference. Passing these diagnostics would still need fresh walk-forward evidence.</p>"
        ),
        table(statistics),
        "<h2>Pilot sanity checks</h2><p>Profitability is not a test condition. Same-slot history cannot be exercised on three sessions; "
        "synthetic multi-session causal tests cover it. Each run retains orders, daily results and equity.</p>"
        + table(
            pilot[
                [
                    "candidate",
                    "valid",
                    "problems",
                    "orders",
                    "max_residual_notional",
                    "profitability_gate",
                ]
            ]
        ),
        "<h2>Research decision</h2><p>"
        + html.escape(verdict)
        + " Do not rescue failed strategies by tuning these windows. "
        "A candidate passing every gate merits a separately specified longer walk-forward study. Additional history or execution data "
        "does not by itself validate a losing rule. No data purchase or broker infrastructure is needed to reproduce this comparison.</p>",
    ]
    page = (
        "<!doctype html><html lang='en'><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>Intraday catalogue comparison</title><style>body{font:15px/1.6 system-ui;margin:40px auto;max-width:1440px;padding:0 24px;color:#172333;background:#f7f9fc}"
        "h1{font-size:36px}h2{margin-top:45px}.highlight{padding:20px;background:#e9eff8;border-left:4px solid #356196}.verdict{font-size:22px;font-weight:600}.scroll{overflow:auto;max-height:700px;background:white;border:1px solid #dae0e8}.gates td:last-child{white-space:normal;text-align:left;min-width:300px}"
        "table{border-collapse:collapse;font-size:12px;white-space:nowrap}th,td{padding:8px;border-bottom:1px solid #e5e9ef;text-align:right}th{position:sticky;top:0;background:#edf2f9}"
        "a{color:#185abb}p{max-width:1050px}</style><body>" + "\n".join(sections) + "</body></html>"
    )
    (out / "report.html").write_text(page)
    return shortlist


def screen(args):
    plan, registered = verify_plan(args.plan, args.registration)
    out = Path(args.out)
    if out.exists():
        raise ValueError("Choose a new results directory; every attempt must be preserved")
    out.mkdir(parents=True)
    for name in [
        "CATALOGUE.md",
        "catalogue_plan.json",
        "preregistration.json",
        "implementation_clarifications.md",
    ]:
        shutil.copy2(Path(args.registration) / name, out / name)
    source_files = [
        "intraday_research/strategy_catalogue.py",
        "intraday_research/liquidity_execution.py",
        "intraday_research/baseline_execution.py",
        "intraday_research/market_data.py",
        "tests/test_strategy_catalogue.py",
        "config/strategy_catalogue.json",
        "uv.lock",
    ]
    write_json(out / "code_checksums.json", snapshot_sources(out, source_files))
    journal(out, stage="study", status="started", budget=plan["hypothesis_budget"])
    acquisition = ingest(args.data, plan)
    write_json(out / "acquisition.json", acquisition)
    panels, bars, quality = development_data(args.data, plan)
    write_json(out / "data_quality.json", quality)
    data_requirements(args.data, quality, out)
    catalogue = variants(plan)
    all_signals = {}
    for name, family, parameter in catalogue:
        # Separate panels ensure same-slot warm-up cannot leak across distant months.
        all_signals[name] = pd.concat([directions(p, family, parameter, plan) for p in panels]).loc[
            bars["close"].index
        ]
    primary = [f"{f}-{s['primary']:g}" for f, s in plan["families"].items()]
    all_signals["fixed_mixture"] = sum(all_signals[n] for n in primary) / len(primary)
    pilot_meta = json.loads((Path(args.pilot) / "manifest.json").read_text())
    if pilot_meta["end"] >= plan["holdout_start"]:
        raise ValueError("Pilot overlaps reserved holdout; refusing to read bars")
    pilot_bars, pilot_quality = load_sessions(args.pilot, plan["symbols"])
    write_json(out / "pilot_quality.json", pilot_quality)
    pilot_rows, rows, base_runs, failures, execution_events = [], [], {}, [], []
    for name, family, parameter in catalogue:
        run = execute_attempt(
            out,
            "pilot_sanity",
            name,
            family,
            parameter,
            "base",
            pilot_bars,
            directions(pilot_bars, family, parameter, plan),
            plan,
        )
        if run is None:
            failures.append({"stage": "pilot_sanity", "candidate": name})
            continue
        pilot_rows.append({"candidate": name, **run["metrics"], "profitability_gate": False})
    for name, family, parameter in catalogue + [("fixed_mixture", "fixed_mixture", 0)]:
        for scenario in plan["scenarios"]:
            run = execute_attempt(
                out, "development", name, family, parameter, scenario, bars, all_signals[name], plan
            )
            if run is None:
                failures.append({"stage": "development", "candidate": name, "scenario": scenario})
                continue
            rows.append(
                {
                    "candidate": name,
                    "family": family,
                    "parameter": parameter,
                    "scenario": scenario,
                    **run["metrics"],
                }
            )
            execution_events.append(run["orders"][["timestamp", "symbol"]])
            if scenario == "base":
                base_runs[name] = run
        print(f"Attempted {name} in all four scenarios", flush=True)
    all_metrics = pd.DataFrame(rows)
    all_metrics.to_csv(out / "scenarios.csv", index=False)
    pd.concat(execution_events).drop_duplicates().sort_values(["timestamp", "symbol"]).to_csv(
        out / "execution_events.csv", index=False
    )
    if failures:
        write_json(out / "failures.json", failures)
        raise ValueError(
            "Batch attempted every candidate; implementation failures require review before comparison"
        )
    summary = all_metrics[all_metrics.scenario == "base"].set_index("candidate").copy()
    returns = pd.DataFrame({name: run["daily"]["return"] for name, run in base_runs.items()})
    stats = bootstrap(returns, plan)
    stats["p_all_recorded_trials"] = np.minimum(
        1,
        stats.p_raw
        * (
            plan["comparison_claims"]
            + registered["previous_recorded_strategy_attempts"]
            + registered["previous_cost_scenarios"]
        ),
    )
    summary = summary.join(stats)
    monthly = pd.DataFrame(
        {
            name: run["daily"].pnl.groupby(run["daily"].index.str[:7]).sum()
            for name, run in base_runs.items()
        }
    ).T
    attribution = []
    gates = plan["gates"]
    for name, row in summary.iterrows():
        daily = base_runs[name]["daily"]
        family_rows = summary[summary.family == row.family]
        stable = float((family_rows.net_pnl > 0).mean())
        # No parameter-stability claim or shortlist for the fixed account control.
        if row.family == "fixed_mixture":
            stable = 1.0
        top_days, top_month = concentration(daily.pnl, 5), concentration(monthly.loc[name], 1)
        candidate_scenarios = all_metrics[all_metrics.candidate == name]
        checks = {
            "strategy_not_control": row.family != "fixed_mixture",
            "history_coverage": len(returns) >= gates["min_sessions"]
            and all(q["coverage"] >= gates["min_coverage_each_period"] for q in quality),
            "valid_execution": bool(candidate_scenarios.valid.all()),
            "positive_all_cost_scenarios": bool((candidate_scenarios.net_pnl > 0).all()),
            "drawdown": bool((candidate_scenarios.max_drawdown <= gates["max_drawdown"]).all()),
            "positive_regimes": int((monthly.loc[name] > 0).sum()) >= gates["min_positive_periods"],
            "day_concentration": top_days <= gates["max_top5_positive_day_share"],
            "period_concentration": top_month <= gates["max_positive_period_share"],
            "parameter_stability": stable >= gates["min_family_positive_fraction"],
            "multiple_testing": row.p_bonferroni <= gates["familywise_alpha"],
        }
        summary.loc[name, "family_positive_fraction"] = stable
        summary.loc[name, "top5_positive_day_share"] = top_days
        summary.loc[name, "top_positive_period_share"] = top_month
        summary.loc[name, "positive_periods"] = int((monthly.loc[name] > 0).sum())
        summary.loc[name, "qualifies"] = all(checks.values())
        summary.loc[name, "failed_gates"] = ", ".join(k for k, v in checks.items() if not v)
        orders = base_runs[name]["orders"]
        for field in ["symbol", "direction"]:
            grouped = orders.groupby(field).net_realized.sum()
            for bucket, pnl in grouped.items():
                attribution.append(
                    {
                        "candidate": name,
                        "dimension": field,
                        "bucket": bucket,
                        "net_pnl": pnl,
                        "positive_profit_share": max(0, pnl) / grouped.clip(lower=0).sum()
                        if grouped.clip(lower=0).sum()
                        else 0.0,
                    }
                )
    shortlist = report(
        out,
        summary,
        all_metrics,
        monthly,
        pd.DataFrame(attribution),
        returns,
        quality,
        plan,
        pd.DataFrame(pilot_rows),
    )
    write_json(
        out / "completion.json",
        {
            "status": "COMPLETE",
            "pilot_runs": len(pilot_rows),
            "development_runs": len(rows),
            "shortlist": shortlist,
            "scored_sessions": len(returns),
            "holdout_accessed": False,
        },
    )
    journal(out, stage="study", status="completed", shortlist=shortlist)
    print(f"Report: {out.resolve() / 'report.html'}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", default="config/strategy_catalogue.json")
    parser.add_argument("--registration", default="runs/catalogue-20260910")
    parser.add_argument("--data", default="data/catalogue-20260910")
    parser.add_argument("--pilot", default="data/sample")
    parser.add_argument("--out", required=True)
    screen(parser.parse_args())
