"""Second bounded local study: evidence-backed unavailable intervals and five new hypotheses."""

import argparse
import html
import json
import shutil
from pathlib import Path

import exchange_calendars as xc
import numpy as np
import pandas as pd
import plotly.graph_objects as go

from intraday_research.liquidity_execution import (
    PAIRED,
    directions,
    session_positions,
    simulate_catalogue,
)
from intraday_research.market_data import digest, load_sessions, validate_frame, write_json
from intraday_research.project import snapshot_sources
from intraday_research.strategy_catalogue import bootstrap, concentration, ingest, journal, save_run


def read_plan():
    plan = json.loads(Path("config/context_catalogue.json").read_text())
    registration = Path("runs/catalogue2-registration")
    reg = json.loads((registration / "preregistration.json").read_text())
    if (
        digest("config/context_catalogue.json") != reg["plan_sha256"]
        or digest("docs/protocols/context-catalogue.md") != reg["protocol_sha256"]
    ):
        raise ValueError("Second catalogue differs from its preregistration")
    if sum(len(s["parameters"]) for s in plan["families"].values()) != 10:
        raise ValueError("Unregistered parameter budget")
    if any(p["end"] >= "2025-01-01" for p in plan["periods"]):
        raise ValueError("Reserved holdout access forbidden")
    return plan


def gap_evidence(folder):
    """Only uncapped independent exports with all odd-lot trades explain an isolated gap."""
    folder = Path(folder)
    evidence = {}
    for job in json.loads((folder / "gap_requests.json").read_text()):
        if job["start"][:10] >= "2025-01-01":
            raise ValueError("Holdout evidence forbidden")
        bodies = []
        for kind in ("bars", "trades"):
            b = json.loads((folder / f"{kind}-{job['key']}.json").read_text())["data"]
            req = b["request"]
            if (
                req["symbols"] != [job["symbol"]]
                or req["feed"] != "sip"
                or pd.Timestamp(req["start"]) != pd.Timestamp(job["start"])
                or pd.Timestamp(req["end"]) != pd.Timestamp(job["end"])
                or req["sort"] != "asc"
                or b["counts"]["records"] >= req["limit"]
            ):
                raise ValueError("Invalid gap evidence request or cap")
            rows = b[kind].get(job["symbol"], [])
            if len(rows) != b["counts"]["records"]:
                raise ValueError("Gap evidence count mismatch")
            bodies.append(
                [
                    r
                    for r in rows
                    if pd.Timestamp(job["start"])
                    <= pd.Timestamp(r["timestamp"])
                    < pd.Timestamp(job["end"])
                ]
            )
        bars, trades = bodies
        if (
            bars
            or not trades
            or not all("I" in t["conditions"] and t["size"] > 0 and t["price"] > 0 for t in trades)
        ):
            raise ValueError("Gap has not been verified as odd-lot-only")
        evidence[(pd.Timestamp(job["start"]), job["symbol"])] = sum(t["size"] for t in trades)
    return evidence


def apply_availability(raw, start, end, symbols, odd_lots, halts):
    """Calendar grid with carried valuation only; missing observations never become fills."""
    validate_frame(raw)
    schedule = xc.get_calendar(
        "XNYS",
        start=pd.Timestamp(start) - pd.Timedelta(days=1),
        end=pd.Timestamp(end) + pd.Timedelta(days=1),
    ).schedule.loc[start:end]
    fields = {
        k: raw.pivot(index="timestamp", columns="symbol", values=k).reindex(columns=symbols)
        for k in ["open", "high", "low", "close", "volume", "vwap"]
    }
    panels, dropped, classified, good = [], [], [], []
    for day, session in schedule.iterrows():
        index = pd.date_range(session.open, session.close, freq="min", inclusive="left")
        p = {k: f.reindex(index).copy() for k, f in fields.items()}
        observed = p["open"].notna()
        missing = ~observed
        halted = np.zeros(len(index), dtype=bool)
        for halt in halts:
            if halt["date"] == str(day.date()):
                a = pd.Timestamp(f"{halt['date']} {halt['start']}", tz="America/New_York")
                b = pd.Timestamp(f"{halt['date']} {halt['resume']}", tz="America/New_York")
                halted |= (index >= a.floor("min")) & (index <= b.floor("min"))
        unknown = []
        for i, j in zip(*np.where(missing.to_numpy())):
            key = (index[i], symbols[j])
            reason = (
                "official_halt" if halted[i] else "odd_lot_only" if key in odd_lots else "unknown"
            )
            classified.append(
                {
                    "timestamp": index[i],
                    "symbol": symbols[j],
                    "reason": reason,
                    "observed_odd_lot_volume": odd_lots.get(key, 0),
                }
            )
            if reason == "unknown" or i == 0:
                unknown.append({"timestamp": str(index[i]), "symbol": symbols[j]})
        if unknown:
            dropped.append({"date": str(day.date()), "unknown_or_unmarked_open": unknown})
            continue
        marks = p["close"].ffill()  # Session-local last known valuation; never future prices.
        for k in ["open", "high", "low", "close", "vwap"]:
            p[k] = p[k].where(~missing, marks)
        p["volume"] = p["volume"].fillna(0)  # Usable bar volume, not actual market volume.
        observed.iloc[halted] = False
        p["observed"], p["tradable"] = observed, observed.copy()
        panels.append(p)
        good.append(str(day.date()))
    if not panels:
        raise ValueError("No resolved common sessions")
    return {k: pd.concat([p[k] for p in panels]) for k in panels[0]}, {
        "expected_sessions": len(schedule),
        "resolved_sessions": len(good),
        "dates": good,
        "dropped_sessions": dropped,
        "classified_missing_minutes": classified,
        "unavailable_policy": "Valuation-only marks; no fills at unavailable current or prior minute",
    }


def load_development(source, evidence, plan):
    source = Path(source)
    acquisition = ingest(source, plan)
    odd = gap_evidence(evidence)
    panels, quality, scored = [], [], []
    for period in plan["periods"]:
        folder = source / period["name"]
        manifest = json.loads((folder / "manifest.json").read_text())
        for name, sha in manifest["files"].items():
            if digest(folder / name) != sha:
                raise ValueError("Original data snapshot changed")
        raw = pd.concat([pd.read_parquet(folder / f"{s}.parquet") for s in plan["symbols"]])
        raw.timestamp = pd.to_datetime(raw.timestamp, utc=True)
        bars, q = apply_availability(
            raw, period["start"], period["end"], plan["symbols"], odd, plan["halts"]
        )
        q.update(period=period["name"], warmup_dates=q["dates"][:5], scored_dates=q["dates"][5:])
        q["scored_sessions"] = len(q["scored_dates"])
        q["coverage"] = q["scored_sessions"] / (q["expected_sessions"] - 5)
        panels.append(bars)
        quality.append(q)
        scored.extend(q["scored_dates"])
    combined = {k: pd.concat([b[k] for b in panels]) for k in panels[0]}
    mask = combined["close"].index.strftime("%Y-%m-%d").isin(scored)
    return panels, {k: v.loc[mask] for k, v in combined.items()}, quality, acquisition


def control_directions(bars, family, parameter, plan):
    original = json.loads(Path("config/strategy_catalogue.json").read_text())
    candidate = directions(bars, family, parameter, original)
    observed = bars.get(
        "observed", pd.DataFrame(True, index=candidate.index, columns=candidate.columns)
    )
    for loc in session_positions(candidate.index):
        mask = observed.iloc[loc].to_numpy()
        proposed = candidate.iloc[loc].to_numpy(copy=True)
        previous = np.zeros(candidate.shape[1])
        for m in range(5, len(loc), 5):
            if family == "trend":
                valid = mask[max(0, m - int(parameter) * 5) : m].all(0)
            elif family == "opening_range":
                # The original rule cannot signal until its opening range is complete.
                valid = mask[: min(m, int(parameter))].all(0) & mask[m - 1]
            elif family == "relative_value":
                valid = mask[0] & mask[m - 1]
                pair = [candidate.columns.get_loc(s) for s in ("SPY", "QQQ")]
                valid[pair] = valid[pair].all()
            else:
                valid = mask[:m].all(0)
            previous = np.where(valid, proposed[m], previous)
            candidate.iloc[loc[m : m + 5]] = previous
    return candidate


def context_directions(bars, family, parameter, plan):
    index, columns = bars["close"].index, bars["close"].columns
    result = pd.DataFrame(0.0, index=index, columns=columns)
    arrays = {k: v.to_numpy() for k, v in bars.items()}
    history = []
    equities = [columns.get_loc(s) for s in ("SPY", "QQQ", "IWM")]
    for loc in session_positions(index):
        p = {k: a[loc] for k, a in arrays.items()}
        o, c, v = p["open"], p["close"], p["volume"]
        seen = p.get("observed", np.ones(o.shape, dtype=bool))
        day = index[loc[0]].strftime("%Y-%m-%d")
        target, entry, exit_at = np.zeros(len(columns)), None, None
        if family in {"prior_close_reversal", "prior_day_continuation"} and history:
            prev, previous_day = history[-1]
            calendar = xc.get_calendar("XNYS", start=previous_day, end=day)
            adjacent = len(calendar.sessions_in_range(previous_day, day)) == 2
            if adjacent:
                m = 15 if family == "prior_close_reversal" else 30
                begin = len(prev["close"]) - 60 if family == "prior_close_reversal" else 0
                prior = prev["close"][-1] / prev["open"][begin] - 1
                now = c[m - 1] / o[0] - 1
                valid = prev["observed"][begin:].all(0) & seen[:m].all(0)
                sign = -np.sign(prior) if family == "prior_close_reversal" else np.sign(prior)
                for j in equities:
                    if valid[j] and abs(prior[j]) >= parameter and np.sign(now[j]) == sign[j]:
                        target[j] = sign[j]
                entry, exit_at = m, 90 if family == "prior_close_reversal" else 180
        elif family == "relative_volume_selection" and len(history) >= 5:
            valid = seen[:30].all(0)
            for prev, _ in history[-5:]:
                valid &= prev["observed"][:30].all(0)
            average = np.mean([prev["volume"][:30].sum(0) for prev, _ in history[-5:]], axis=0)
            ratio = np.divide(v[:30].sum(0), average, out=np.zeros(len(columns)), where=average > 0)
            move = c[29] / o[0] - 1
            eligible = valid & (average > 0) & (ratio >= parameter) & (abs(move) >= 0.002)
            if eligible.any():
                j = np.argmax(np.where(eligible, ratio, -np.inf))
                target[j] = np.sign(move[j])
            entry, exit_at = 30, 150
        elif family == "stock_bond_rotation":
            pair = [columns.get_loc(s) for s in ("SPY", "TLT")]
            r = c[59, pair] / o[0, pair] - 1
            if seen[:60, pair].all() and r[0] * r[1] < 0 and (abs(r) >= parameter).all():
                target[pair] = np.sign(r)
            entry, exit_at = 60, 180
        elif family == "post_fomc_drift":
            event = next((e for e in plan["events"] if e["date"] == day), None)
            if event:
                release = pd.Timestamp(f"{day} {event['release']}", tz="America/New_York")
                m = int((release - index[loc[0]]).total_seconds() / 60)
                if 0 <= m and m + 10 < len(loc):
                    move = c[m + 9] / o[m] - 1
                    valid = seen[m : m + 10].all(0)
                    target = np.where(valid & (abs(move) >= parameter), np.sign(move), 0)
                    entry, exit_at = m + 10, min(m + 60, len(loc))
        if entry is not None:
            result.iloc[loc[entry:exit_at]] = target
        history.append(({**p, "observed": seen}, day))
    return result


def diagnostic(evidence, out):
    """Complete the preregistered quote diagnostic; never use it to fit cost parameters."""
    evidence, out = Path(evidence), Path(out)
    rows = []
    for job in json.loads((evidence / "quote_requests.json").read_text()):
        path = evidence / f"quotes-{job['key']}.json"
        if not path.exists():
            rows.append({**job, "valid": False, "problem": "request failed"})
            continue
        b = json.loads(path.read_text())["data"]
        req = b["request"]
        if (
            req["symbols"] != [job["symbol"]]
            or req["feed"] != "sip"
            or req["sort"] != "desc"
            or req["limit"] != 1
            or pd.Timestamp(req["end"]) != pd.Timestamp(job["end"])
        ):
            raise ValueError("Quote sample provenance mismatch")
        quotes = b["quotes"].get(job["symbol"], [])
        if len(quotes) != 1:
            rows.append({**job, "valid": False, "problem": "no quote"})
            continue
        q = quotes[0]
        bid, ask = q["bid_price"], q["ask_price"]
        age = (pd.Timestamp(job["event"]) - pd.Timestamp(q["timestamp"])).total_seconds()
        valid = 0 <= age <= 30 and 0 < bid <= ask and q["bid_size"] > 0 and q["ask_size"] > 0
        rows.append(
            {
                **job,
                "valid": valid,
                "age_seconds": age,
                "half_spread_bps": (ask - bid) / (ask + bid) * 10000 if valid else None,
                "bid": bid,
                "ask": ask,
                "bid_size_lots": q["bid_size"],
                "ask_size_lots": q["ask_size"],
                "conditions": str(q["conditions"]),
            }
        )
    quotes = pd.DataFrame(rows)
    quotes["period"] = quotes.event.str[:7]
    quotes.to_csv(out / "quote_observations.csv", index=False)
    summary = (
        quotes[quotes.valid]
        .groupby(["period", "symbol"])
        .half_spread_bps.agg(["count", "median", "max"])
    )
    summary.to_csv(out / "quote_summary.csv")
    costs = pd.read_csv(out / "loss_attribution.csv")
    positive = int((costs.gross_same_quantities > 0).sum())
    body = f"""# Focused loss and data diagnostic

{positive} of 25 first-catalogue rows had positive gross contributions on their saved quantities; the rest were already negative before modeled costs. This includes the fixed mixture control. Dollar attributions below do not resimulate sizing, fills or cash feedback after removing costs.

Trend-12 generated $1,652.71 gross on roughly $95 million turnover: about 0.17 bps per dollar traded, versus 2.71 bps modeled all-in cost. VWAP-15 generated $8,045.65 gross but incurred $17,936.09 modeled costs, leaving -$9,890.44. The fixed mixture lost $992.01 before costs and incurred $8,456.49 of minimum-commission premium above the linear per-share component. Frequent small orders were expensive; the mixture did not create a gross edge.

All 12 isolated gaps have independent uncapped trade evidence containing only odd-lot condition I. [Alpaca's condition rules](https://docs.alpaca.markets/us/docs/market-data-faq) exclude those trades from OHLC updates. Four remaining gaps align with [official halt intervals](https://www.nyse.com/publicdocs/nyse/markets/nyse/Report_of_the_Market-Wide_Circuit_Breaker_Working_Group.pdf). The second study explicitly models unavailable observations instead of claiming those intervals traded at a carried price. The first study remains unchanged.

The preregistered quote diagnostic retrieved {int(quotes.valid.sum())} usable observations out of 40. Each asset/month has at most two observations, selected before quotes were queried. Half-spreads are measured; queue priority, impact, borrowing availability and fills are not. Quote condition codes are retained and are not interpreted as a complete trading-status feed. We do not lower the original cost floors or range proxy from this small sample. [IBKR](https://www.interactivebrokers.com/en/pricing/commissions-stocks.php) quotes minimums per order; treating partial fills as new child orders remains a conservative assumption, not a historical invoice reconstruction.

Recommendation: stop expanding high-turnover generic indicator variants. The next bounded catalogue uses explicit prior-session context, selective volume signals, stock/bond rotation and event timing. Its lower decision frequency is fixed in advance. Economic mechanisms remain hypotheses, and no winner is required.
"""
    (out / "findings.md").write_text(body)
    (out / "report.html").write_text(
        "<!doctype html><meta charset='utf-8'><title>Loss and data diagnostic</title><style>body{font:15px/1.5 system-ui;padding:32px}table{border-collapse:collapse}td,th{padding:6px;border:1px solid #ddd}</style><h1>Loss and data diagnostic</h1><pre style='white-space:pre-wrap'>"
        + html.escape(body)
        + "</pre><h2>All-candidate cost attribution</h2>"
        + costs.to_html(index=False, float_format=lambda x: f"{x:,.3f}")
        + "<h2>Measured half-spreads (bps)</h2>"
        + summary.to_html(float_format=lambda x: f"{x:.3f}")
    )
    return quotes


def attempt(out, name, family, parameter, scenario, bars, signal, plan, stage):
    meta = {
        "stage": stage,
        "candidate": name,
        "family": family,
        "parameter": parameter,
        "scenario": scenario,
    }
    journal(out, **meta, status="started")
    try:
        run = simulate_catalogue(
            bars, signal, plan, scenario, paired=family in PAIRED or family == "stock_bond_rotation"
        )
        save_run(out, f"{stage}--{name}--{scenario}", run)
        run["orders"][["timestamp", "symbol", "delta"]].to_csv(
            Path(out) / f"{stage}--{name}--{scenario}" / "fills.csv", index=False
        )
    except Exception as error:  # noqa: BLE001 -- independent experiments must be journaled before continuing
        journal(out, **meta, status="failed", error=str(error))
        return None
    journal(
        out,
        **meta,
        status="completed" if run["metrics"]["valid"] else "invalid",
        problems=run["metrics"]["problems"],
    )
    return run


def run_study(args):
    plan = read_plan()
    out = Path(args.out)
    if out.exists():
        raise ValueError("Use a fresh output directory; previous attempts are immutable")
    out.mkdir(parents=True)
    source_files = [
        "intraday_research/context_catalogue.py",
        "config/context_catalogue.json",
        "docs/protocols/context-catalogue.md",
        "intraday_research/strategy_catalogue.py",
        "intraday_research/liquidity_execution.py",
        "intraday_research/baseline_execution.py",
        "intraday_research/market_data.py",
        "tests/test_context_catalogue.py",
        "tests/test_strategy_catalogue.py",
        "config/strategy_catalogue.json",
        "uv.lock",
    ]
    current_sources = snapshot_sources(out, source_files)
    shutil.copy2("runs/catalogue2-registration/preregistration.json", out / "preregistration.json")
    write_json(out / "source_hashes.json", current_sources)
    write_json(
        out / "evidence_hashes.json",
        {p.name: digest(p) for p in Path(args.evidence).glob("*.json")},
    )
    journal(out, stage="study", status="started")
    diagnostic_out = out / "diagnostic"
    diagnostic_out.mkdir()
    shutil.copy2(
        "runs/catalogue2-diagnostic/loss_attribution.csv", diagnostic_out / "loss_attribution.csv"
    )
    diagnostic(args.evidence, diagnostic_out)
    panels, bars, quality, acquisition = load_development(args.data, args.evidence, plan)
    write_json(out / "data_quality.json", quality)
    write_json(out / "acquisition.json", acquisition)
    for field in ["observed", "tradable"]:
        bars[field].to_parquet(out / f"{field}.parquet")
    specs = [
        (f"{f}-{p:g}", f, p, False) for f, s in plan["families"].items() for p in s["parameters"]
    ]
    specs += [(f"control-{f}-{p:g}", f, p, True) for f, p in plan["controls"]]
    all_signals = {}
    for name, family, parameter, control in specs:
        maker = control_directions if control else context_directions
        all_signals[name] = pd.concat([maker(p, family, parameter, plan) for p in panels]).loc[
            bars["close"].index
        ]
    pilot, _ = load_sessions("data/sample", plan["symbols"])
    pilot["observed"] = pd.DataFrame(True, index=pilot["close"].index, columns=plan["symbols"])
    pilot["tradable"] = pilot["observed"].copy()
    metrics, failures, base_runs, pilot_rows, bridge_rows = [], [], {}, [], []
    old_dates = pd.read_csv(
        "runs/catalogue-screen-20260910-final/daily_returns.csv", index_col=0
    ).index
    bridge_mask = bars["close"].index.strftime("%Y-%m-%d").isin(old_dates)
    bridge_bars = {k: v.loc[bridge_mask] for k, v in bars.items()}
    for name, family, parameter, control in specs:
        maker = control_directions if control else context_directions
        p = attempt(
            out,
            name,
            family,
            parameter,
            "base",
            pilot,
            maker(pilot, family, parameter, plan),
            plan,
            "pilot",
        )
        if p is None:
            failures.append(f"pilot:{name}")
        else:
            pilot_rows.append({"candidate": name, **p["metrics"]})
        if control:
            b = attempt(
                out,
                name,
                family,
                parameter,
                "base",
                bridge_bars,
                all_signals[name].loc[bridge_bars["close"].index],
                plan,
                "bridge",
            )
            if b is None:
                failures.append(f"bridge:{name}")
            else:
                bridge_rows.append({"candidate": name, **b["metrics"]})
        for scenario in plan["scenarios"]:
            result = attempt(
                out, name, family, parameter, scenario, bars, all_signals[name], plan, "development"
            )
            if result is None:
                failures.append(f"{name}:{scenario}")
                continue
            metrics.append(
                {
                    "candidate": name,
                    "family": family,
                    "parameter": parameter,
                    "control": control,
                    "scenario": scenario,
                    **result["metrics"],
                }
            )
            if scenario == "base":
                base_runs[name] = result
        print(f"Screened {name}", flush=True)
    table = pd.DataFrame(metrics)
    table.to_csv(out / "scenarios.csv", index=False)
    pd.DataFrame(pilot_rows).to_csv(out / "pilot.csv", index=False)
    if failures:
        write_json(out / "failures.json", failures)
        raise ValueError(
            "All independent attempts finished; resolve logged implementation failures"
        )
    summary = table[table.scenario == "base"].set_index("candidate").copy()
    returns = pd.DataFrame({n: r["daily"]["return"] for n, r in base_runs.items()})
    stats = bootstrap(returns, plan)
    stats["p_all_recorded"] = np.minimum(1, stats.p_raw * plan["cumulative_comparison_claims"])
    summary = summary.join(stats)
    monthly = pd.DataFrame(
        {n: r["daily"].pnl.groupby(r["daily"].index.str[:7]).sum() for n, r in base_runs.items()}
    ).T
    attrib = []
    g = plan["gates"]
    for name, row in summary.iterrows():
        run = base_runs[name]
        scenarios = table[table.candidate == name]
        stable = float((summary[summary.family == row.family].net_pnl > 0).mean())
        active = run["orders"].timestamp.dt.strftime("%Y-%m-%d").nunique()
        day_share, month_share = (
            concentration(run["daily"].pnl, 5),
            concentration(monthly.loc[name], 1),
        )
        checks = {
            "new_candidate": not row.control,
            "history_coverage": len(returns) >= g["min_sessions"]
            and all(q["coverage"] >= g["min_coverage_each_period"] for q in quality),
            "active_sessions": active >= plan["min_active_sessions"],
            "valid_execution": bool(scenarios.valid.all()),
            "positive_all_scenarios": bool((scenarios.net_pnl > 0).all()),
            "drawdown": bool((scenarios.max_drawdown <= g["max_drawdown"]).all()),
            "positive_regimes": int((monthly.loc[name] > 0).sum()) >= g["min_positive_periods"],
            "day_concentration": day_share <= g["max_top5_positive_day_share"],
            "month_concentration": month_share <= g["max_positive_period_share"],
            "parameter_stability": stable >= g["min_family_positive_fraction"],
            "multiple_testing": row.p_bonferroni <= g["familywise_alpha"],
        }
        for k, value in {
            "active_sessions": active,
            "family_positive_fraction": stable,
            "top5_day_share": day_share,
            "top_month_share": month_share,
            "qualifies": all(checks.values()),
            "failed_gates": ", ".join(k for k, v in checks.items() if not v),
            "gross_same_quantities": row.net_pnl + row.fees + row.impact + row.borrow,
        }.items():
            summary.loc[name, k] = value
        for dimension in ["symbol", "direction"]:
            a = run["orders"].groupby(dimension).net_realized.sum()
            for bucket, pnl in a.items():
                attrib.append(
                    {
                        "candidate": name,
                        "dimension": dimension,
                        "bucket": bucket,
                        "net_pnl": pnl,
                        "positive_profit_share": max(0, pnl) / a.clip(lower=0).sum()
                        if a.clip(lower=0).sum()
                        else 0,
                    }
                )
    bridge = pd.DataFrame(bridge_rows).set_index("candidate")
    old = pd.read_csv("runs/catalogue-screen-20260910-final/comparison.csv", index_col=0)
    bridge["original_net"] = [old.loc[n.removeprefix("control-"), "net_pnl"] for n in bridge.index]
    bridge["new_guard_net_same_dates"] = bridge.net_pnl
    bridge["expanded_sample_net"] = summary.loc[bridge.index, "net_pnl"]
    bridge["guard_effect"] = bridge.new_guard_net_same_dates - bridge.original_net
    bridge["expanded_sample_effect"] = bridge.expanded_sample_net - bridge.new_guard_net_same_dates
    summary.to_csv(out / "comparison.csv")
    returns.to_csv(out / "daily_returns.csv")
    monthly.to_csv(out / "period_pnl.csv")
    returns.corr().to_csv(out / "correlations.csv")
    pd.DataFrame(attrib).to_csv(out / "attribution.csv", index=False)
    bridge.to_csv(out / "baseline_bridge.csv")
    render(out, summary, table, monthly, returns, quality, bridge, pd.DataFrame(attrib), plan)
    journal(
        out, stage="study", status="completed", shortlist=summary.index[summary.qualifies].tolist()
    )
    write_json(
        out / "completion.json",
        {
            "status": "COMPLETE",
            "new_variants": 10,
            "controls": 5,
            "development_runs": len(metrics),
            "pilot_runs": len(pilot_rows),
            "bridge_runs": len(bridge_rows),
            "scored_sessions": len(returns),
            "shortlist": summary.index[summary.qualifies].tolist(),
            "holdout_accessed": False,
        },
    )
    print(out.resolve() / "report.html")


def render(out, summary, scenarios, monthly, returns, quality, bridge, attrib, plan):
    new = summary[~summary.control].sort_values("net_pnl", ascending=False)
    shortlist = new.index[new.qualifies].tolist()
    verdict = (
        "Qualifies for a separately specified walk-forward study: " + ", ".join(shortlist)
        if shortlist
        else "No new candidate qualifies for a longer walk-forward study."
    )

    def table(x):
        return (
            '<div class="scroll">'
            + x.to_html(float_format=lambda v: f"{v:,.4f}", border=0)
            + "</div>"
        )

    compact = summary[
        [
            "net_pnl",
            "gross_same_quantities",
            "max_drawdown",
            "turnover",
            "fees",
            "impact",
            "active_sessions",
            "p_bonferroni",
        ]
    ].copy()
    compact.max_drawdown *= 100
    compact = compact.rename(columns={"max_drawdown": "drawdown_pct"})
    figure = go.Figure()
    for n in returns:
        figure.add_scatter(
            x=list(range(1, len(returns) + 1)),
            y=plan["initial_cash"] * ((1 + returns[n]).cumprod() - 1),
            name=n,
            visible="legendonly" if summary.loc[n, "control"] else True,
        )
    figure.update_layout(
        title="Net P&L over selected development sessions",
        xaxis_title="Session (gaps between months omitted)",
        yaxis_title="USD",
    )
    heat = go.Figure(
        go.Heatmap(
            z=returns.corr().to_numpy(),
            x=returns.columns,
            y=returns.columns,
            zmin=-1,
            zmax=1,
            colorscale="RdBu",
        )
    )
    heat.update_layout(
        height=700,
        margin={"l": 260, "b": 230},
        title="Daily net-return correlations; sparse events limit interpretation",
    )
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
    stability = new.groupby("family").agg(
        variants=("net_pnl", "count"),
        minimum=("net_pnl", "min"),
        maximum=("net_pnl", "max"),
        positive_fraction=("family_positive_fraction", "first"),
    )
    stability.to_csv(out / "parameter_stability.csv")
    facts = f"{len(new)} new variants and five controls; {len(returns)} scored common sessions; {(new.net_pnl > 0).sum()} new variants positive under base costs. All periods were previously seen, so these results are exploratory development."
    text = f"# Second catalogue result\n\n{verdict}\n\n{facts}\n\n"
    for n, r in new.iterrows():
        text += f"- {n}: ${r.net_pnl:,.2f}; {int(r.active_sessions)} active sessions; failed gates: {r.failed_gates}.\n"
    text += "\nThe FOMC family has only two scored announcement dates after common warm-up. No event strategy can be validated from that sample. Do not optimize its thresholds against those events. The 2025–2026 holdout remains untouched.\n"
    (out / "findings.md").write_text(text)
    sections = [
        f"<h1>Second bounded catalogue</h1><p class='verdict'>{html.escape(verdict)}</p><p>{html.escape(facts)}</p>",
        "<p><a href='docs/protocols/context-catalogue.md'>Frozen hypotheses, economic mechanisms, rules and sources</a> · <a href='preregistration.json'>Registration</a> · <a href='attempts.jsonl'>All attempts</a> · <a href='diagnostic/report.html'>Focused loss/data diagnostic</a> · <a href='comparison.csv'>Comparison CSV</a></p>",
        "<h2>What changed</h2><p>The first catalogue remains unchanged. The new study treats verified odd-lot-only gaps and official halt intervals as unavailable observations. Last known prices serve only as valuation marks; no fills occur there or without a usable preceding-volume minute. Unknown gaps still exclude a session. Signal lookbacks require observed prices. This restores explainable sessions without inventing tradable bars.</p>",
        "<p>Inputs remain five ETFs; this does not establish results for individual stocks, futures or options. Intraday price references avoid cross-date split/dividend gaps, but corporate-action adjustment and historical short availability remain unverified. Post-FOMC timestamps come from official releases; no announcement content or surprise prediction is assumed.</p>",
        "<h2>Common data coverage</h2>"
        + table(quality_table)
        + "<p><a href='data_quality.json'>Classifications and exclusions</a>. First five resolved sessions in each month are warm-up; the rest are shared scoring dates. Halt/reopening minute blocks are conservative and do not certify each security's exact reopening time.</p>",
        "<h2>Performance and cost attribution</h2>"
        + table(compact)
        + "<p>Gross is reconstructed on the same executed quantities before assumed fees/impact; it is not a no-cost simulation. Return and drawdown cover discontinuous windows; no CAGR or S&P 500 outperformance claim.</p>",
        figure.to_html(full_html=False, include_plotlyjs=True),
        "<h2>Gate decisions</h2>" + table(summary[["control", "qualifies", "failed_gates"]]),
        "<h2>Execution stress: net dollars</h2>"
        + table(scenarios.pivot(index="candidate", columns="scenario", values="net_pnl")),
        "<p>Costs are unchanged: per-side floors 1.2/1.3/1.6/1.6/1.3 bps for SPY/QQQ/IWM/TLT/GLD, or 10% of the prior-minute range if larger; fixed per-child-order fees plus regulatory charges and modeled GST. Double-cost stress includes the one-day-per-cover borrow proxy. Delay is three minutes; half liquidity caps fills at 0.5% of preceding usable volume. Quote samples measure spreads only; impact and fills remain assumed. <a href='scenarios.csv'>Full fees, turnover, liquidity and residual diagnostics</a>.</p>",
        "<h2>Old controls: isolate model and sample effects</h2>"
        + table(
            bridge[
                [
                    "original_net",
                    "new_guard_net_same_dates",
                    "expanded_sample_net",
                    "guard_effect",
                    "expanded_sample_effect",
                ]
            ]
        )
        + "<p>The bridge holds scoring dates fixed before adding resolved sessions. It is an accounting comparison of model/sample changes, not validation on new dates. Failed-breakout-15 was selected after the first screen and is explicitly a control.</p>",
        "<h2>Monthly net P&L</h2>" + table(monthly),
        "<h2>Parameter stability</h2>" + table(stability),
        "<h2>Profit concentration</h2>"
        + table(summary[["top5_day_share", "top_month_share"]])
        + "<p>Shares use sums of positive profits, not net P&L. A value of one also covers no positive observations.</p><details><summary>Symbol and direction attribution</summary>"
        + table(attrib)
        + "</details>",
        "<h2>Correlations</h2>" + heat.to_html(full_html=False, include_plotlyjs=False),
        "<h2>False-discovery control and limits</h2><p>Seeded 9,999 five-session circular block draws within each month, shared across candidates. P-values are corrected for 40 comparisons, with a 151-comparison sensitivity including earlier recorded studies. Intervals are descriptive mean daily-return bounds, not simultaneous confidence intervals. Human-selected mechanisms and reused development windows prevent independent validation claims. Sparse FOMC observations fail the 20-active-session gate regardless of P&L. No shortlist is forced.</p>"
        + table(
            summary[["daily_mean", "ci_low", "ci_high", "p_raw", "p_bonferroni", "p_all_recorded"]]
        ),
        "<h2>What additional evidence would be needed</h2><p>No paid data is required to reproduce this comparison. A FOMC study needs at least 18 additional distinct announcement sessions beyond the two scored here merely to reach the active-day floor, before regime and independent-validation requirements. A candidate with repeatable gains would need frozen unused pre-2025 walk-forward windows, historical quotes at actual execution events, and short-availability evidence. None of those claims can be inferred from this screen. See the diagnostic and frozen protocol for exact sources and constraints.</p>",
    ]
    (out / "report.html").write_text(
        "<!doctype html><html lang='en'><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>Second intraday catalogue</title><style>body{font:15px/1.6 system-ui;max-width:1400px;margin:35px auto;padding:0 24px;color:#182a3e;background:#f7f9fc}.verdict{font-size:23px;font-weight:600}h2{margin-top:40px}.scroll{overflow:auto;max-height:650px;background:white}table{border-collapse:collapse;font-size:12px}td,th{padding:7px;border:1px solid #e1e6ec}th{background:#edf2f7}a{color:#185bbb}</style><body>"
        + "\n".join(sections)
        + "</body></html>"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", default="data/catalogue-20260910")
    parser.add_argument("--evidence", default="data/catalogue2-evidence")
    parser.add_argument("--out", required=True)
    run_study(parser.parse_args())
