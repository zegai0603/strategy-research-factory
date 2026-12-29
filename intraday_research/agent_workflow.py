"""Local agent proposals -> frozen bounded trials. No model API or broker connection."""

import argparse
import fcntl
import html
import json
import re
import shutil
from contextlib import contextmanager
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from intraday_research.context_catalogue import apply_availability
from intraday_research.event_signals import EVENT_TEMPLATES, event_directions, validate_events
from intraday_research.gap_signals import FAMILY as GAP_FAMILY
from intraday_research.gap_signals import overnight_gap_directions, validate_gap_replay
from intraday_research.liquidity_execution import directions, session_positions, simulate_catalogue
from intraday_research.market_data import digest, load_sessions, write_json
from intraday_research.project import ROOT, snapshot_sources, source_hashes, verify_sources
from intraday_research.strategy_catalogue import bootstrap, concentration, journal, save_run

SOURCES = [
    "intraday_research/gap_signals.py",
    "tests/test_gap_pilot.py",
    "tests/test_gap_development.py",
    "docs/protocols/spy-gap-retrospective-pilot.md",
    "docs/protocols/spy-gap-development-screen.md",
    "docs/protocols/spy-gap-development-authorization.md",
    "intraday_research/agent_workflow.py",
    "intraday_research/event_signals.py",
    "intraday_research/context_catalogue.py",
    "tests/test_commodity_pilot.py",
    "docs/protocols/commodity-pilot.md",
    "tests/test_event_signals.py",
    "docs/protocols/event-pilot.md",
    "intraday_research/strategy_catalogue.py",
    "intraday_research/liquidity_execution.py",
    "intraday_research/baseline_execution.py",
    "intraday_research/market_data.py",
    "intraday_research/annual_data_import.py",
    "config/strategy_catalogue.json",
    "uv.lock",
]
RESEARCH_HISTORY = "config/research_history.json"


def read(path):
    return json.loads(Path(path).read_text())


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-z][a-z0-9_-]{0,60}", value):
        raise ValueError("IDs must be simple lowercase names, without paths")
    return value


def data_folder(period):
    folder = (ROOT / period["folder"]).resolve()
    if not folder.is_relative_to((ROOT / "data").resolve()):
        raise ValueError("Data must live inside this workspace's data directory")
    return folder


def validate_policy(policy):
    if GAP_FAMILY in policy.get("templates", {}) or "gap_replay" in policy:
        validate_gap_replay(policy)
    if any(
        type(v) not in {int, float} or not np.isfinite(v) or v <= 0
        for v in policy.get("execution_floor_bps", {}).values()
    ):
        raise ValueError("Execution floors must be finite positive basis points")
    # User released 2025; earlier frozen policies may retain their stricter boundary.
    if (
        policy["holdout_start"] not in {"2025-01-01", "2026-01-01"}
        or policy["data_purchase_budget_usd"] != 0
    ):
        raise ValueError("Holdout and zero-purchase boundary cannot be relaxed")
    periods = [policy["discovery"], *policy["evaluation"], policy["pilot"]]
    for period in periods:
        start, end = pd.Timestamp(period["start"]), pd.Timestamp(period["end"])
        if start > end or end >= pd.Timestamp(policy["holdout_start"]):
            raise ValueError("Invalid dates or reserved holdout requested")
        if policy.get("replay_order") == "newest_year_first" and start.year != end.year:
            raise ValueError("Yearly replay periods must not cross calendar years")
        meta = read(data_folder(period) / "manifest.json")
        # Reject entire files spanning holdout, even if a requested slice would be safe.
        if (
            meta["end"] >= policy["holdout_start"]
            or meta["start"] > period["start"]
            or meta["end"] < period["end"]
        ):
            raise ValueError("Snapshot must cover requested dates and exclude holdout")
    if any(p["start"] <= policy["discovery"]["end"] for p in policy["evaluation"]):
        raise ValueError("Discovery must precede evaluation")
    for i, p in enumerate(policy["evaluation"]):
        if any(p["start"] <= q["end"] and q["start"] <= p["end"] for q in policy["evaluation"][:i]):
            raise ValueError("Overlapping evaluation periods")
    if not 1 <= policy["total_variant_budget"] <= 18:
        raise ValueError("At most 18 variants in this research environment")
    validate_events(policy.get("events", []), policy["holdout_start"])
    if policy.get("events") and not policy.get("event_evidence"):
        raise ValueError("Event calendars require checksummed source evidence")
    if policy.get("stage") == "pilot_only":
        dates = policy.get("pilot_dates", [])
        if (
            policy["evaluation"]
            or not dates
            or dates != sorted(set(dates))
            or any(not policy["pilot"]["start"] <= day <= policy["pilot"]["end"] for day in dates)
        ):
            raise ValueError(
                "Pilot-only policy requires fixed unique dates and no evaluation periods"
            )


def fingerprints(policy):
    files = source_hashes(SOURCES)
    evidence = {
        **policy.get("event_evidence", {}),
        **policy.get("gap_replay", {}).get("evidence", {}),
    }
    for name, checksum in evidence.items():
        path = (ROOT / name).resolve()
        if not path.is_relative_to((ROOT / "data").resolve()) or digest(path) != checksum:
            raise ValueError("Source evidence changed or leaves data directory")
        files[str(path)] = checksum
    for period in [policy["discovery"], *policy["evaluation"], policy["pilot"]]:
        folder = data_folder(period)
        files[str(folder / "manifest.json")] = digest(folder / "manifest.json")
        for name, checksum in read(folder / "manifest.json")["files"].items():
            path = (folder / name).resolve()
            if not path.is_relative_to(folder) or digest(path) != checksum:
                raise ValueError("Invalid data path or changed snapshot")
            files[str(path)] = checksum
    return files


def verify(env):
    policy = read(env / "policy.json")
    frozen = read(env / "freeze.json")
    if digest(env / "policy.json") != frozen["policy_sha256"]:
        raise ValueError("Frozen policy changed")
    if "research_history_sha256" in frozen and (
        digest(env / "research-history.json") != frozen["research_history_sha256"]
    ):
        raise ValueError("Frozen research history changed")
    validate_policy(policy)
    verify_sources(frozen["files"], fingerprints(policy))
    return policy


@contextmanager
def locked(env):
    # One local writer; no daemon or distributed queue is needed.
    with (env / "writer.lock").open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def initialize(env, policy_path):
    policy = read(policy_path)
    validate_policy(policy)
    files = fingerprints(policy)
    history = research_history(policy)
    env.mkdir(parents=True, exist_ok=False)
    (env / "batches").mkdir()
    shutil.copyfile(policy_path, env / "policy.json")
    write_json(env / "research-history.json", history)
    write_json(
        env / "freeze.json",
        {
            "policy_sha256": digest(env / "policy.json"),
            "files": files,
            "research_history_sha256": digest(env / "research-history.json"),
        },
    )
    (env / "source").mkdir()
    snapshot_sources(env / "source", SOURCES)
    journal(env, status="initialized", budget=policy["total_variant_budget"])


def research_history(policy):
    """Snapshot reviewed findings; never crawl result directories or load price history."""
    history = read(ROOT / RESEARCH_HISTORY)
    reviewed = date.fromisoformat(history["reviewed_on"])
    entries, seen = [], set()
    for entry in history["entries"]:
        key = identifier(entry["id"])
        if key in seen:
            raise ValueError("Duplicate research history ID")
        seen.add(key)
        for field in ["stage", "finding", "remaining_question"]:
            if not isinstance(entry[field], str) or not entry[field].strip():
                raise ValueError(f"Research history requires {field}")
        # This includes dates underlying literature conclusions, not just local simulations.
        end = entry["evidence_end"]
        if end is None:
            if not entry["stage"].startswith("untested"):
                raise ValueError("Reviewed performance evidence requires an evidence_end date")
        else:
            end = date.fromisoformat(end)
            if end > reviewed:
                raise ValueError("Research evidence cannot postdate its review")
            if end >= date.fromisoformat(policy["holdout_start"]):
                continue
        if not entry["strategies"] or not entry["sources"]:
            raise ValueError("Research history requires strategies and sources")
        for spec in entry["strategies"]:
            identifier(spec["family"])
            if not isinstance(spec["symbols"], list) or not all(
                isinstance(s, str) and s.strip() for s in spec["symbols"]
            ):
                raise ValueError("Research history symbols must be a list of names")
            if not isinstance(spec["parameters"], list) or any(
                type(p) not in {int, float} or not np.isfinite(p) for p in spec["parameters"]
            ):
                raise ValueError("Research history parameters must be finite numbers")
        for source in entry["sources"]:
            path = (ROOT / source).resolve()
            if not path.is_relative_to((ROOT / "docs").resolve()) or not path.is_file():
                raise ValueError("Research history sources must be existing project documents")
        entries.append(entry)
    return {
        "reviewed_on": history["reviewed_on"],
        "interpretation": (
            "Reviewed retrospective development findings, separate from the liquidity as_of date. "
            "Not an exhaustive search or independent validation. Missing history is not proof of "
            "novelty. Blocked and insufficient evidence are not negative profitability labels. "
            "Entries using evidence on or after the policy holdout boundary are omitted."
        ),
        "entries": entries,
    }


def apply_verified_availability(raw, start, end, symbols, classified):
    if any(v not in {"no_trades", "price_ineligible"} for v in classified.values()):
        raise ValueError("Unknown verified absence classification")
    # Reuse the frozen mask/valuation mechanics, then report the actual evidence class.
    bars, quality = apply_availability(raw, start, end, symbols, dict.fromkeys(classified, 0), [])
    for row in quality["classified_missing_minutes"]:
        key = (pd.Timestamp(row["timestamp"]), row["symbol"])
        if key in classified:
            row["reason"] = classified[key]
            row.pop("observed_odd_lot_volume", None)
    return bars, quality


def load_period(period, symbols):
    if period.get("availability"):
        folder = data_folder(period)
        meta = read(folder / "manifest.json")
        for name in ["availability.json", *[f"{s}.parquet" for s in symbols]]:
            if digest(folder / name) != meta["files"][name]:
                raise ValueError("Availability snapshot changed")
        absent = read(folder / "availability.json")
        classified = {(pd.Timestamp(r["timestamp"]), r["symbol"]): r["reason"] for r in absent}
        raw = pd.concat([pd.read_parquet(folder / f"{s}.parquet") for s in symbols])
        bars, quality = apply_verified_availability(
            raw, period["start"], period["end"], symbols, classified
        )
        quality["complete_sessions"] = quality["resolved_sessions"]
        quality["policy"] = "Resolved availability calendar; not complete observed bars"
        return bars, quality
    return load_sessions(data_folder(period), symbols, period["start"], period["end"])


def daily_features(bars):
    days = bars["close"].index.tz_convert("America/New_York").strftime("%Y-%m-%d")
    dollar_volume = (bars["vwap"] * bars["volume"]).groupby(days).sum()
    daily_range = bars["high"].groupby(days).max() / bars["low"].groupby(days).min() - 1
    return dollar_volume, daily_range


def discover(env):
    with locked(env):
        policy = verify(env)
        packet = {
            "as_of": policy["discovery"]["end"],
            "universes": policy["universes"],
            "measurements": [],
            "templates": policy["templates"],
            "research_history": read(env / "research-history.json"),
            "interpretation": (
                "Liquidity is a capacity filter, not expected profit. Research history summarizes "
                "previously reviewed development findings; this batch has not been evaluated."
            ),
        }
        symbols = policy["universes"]["liquid_etfs"]["symbols"]
        bars, quality = load_period(policy["discovery"], symbols)
        volume, ranges = daily_features(bars)
        for symbol in symbols:
            med = float(volume[symbol].median())
            packet["measurements"].append(
                {
                    "symbol": symbol,
                    "sessions": len(volume),
                    "median_daily_dollar_volume": med,
                    "median_daily_range": float(ranges[symbol].median()),
                    "eligible": bool(
                        len(volume) >= policy["min_discovery_sessions"]
                        and med >= policy["selector"]["minimum_median_dollar_volume"]
                    ),
                    "spread_evidence": "unavailable in this packet; OHLC range is not a measured spread",
                }
            )
        packet["measurements"].sort(key=lambda x: (-x["median_daily_dollar_volume"], x["symbol"]))
        packet["quality"] = quality
        if (env / "discovery.json").exists():
            raise ValueError("Discovery packet already exists")
        write_json(env / "discovery.json", packet)
        write_json(env / "discovery-receipt.json", {"sha256": digest(env / "discovery.json")})
        (env / "agent-task.md").write_text(
            "Read docs/agent-workflow.md and discovery.json. Act first as universe researcher, then strategy researcher.\n"
            "Return a JSON proposal shaped like config/discovery_proposal.json. Record a decision for EVERY universe.\n"
            "Choose at most three universes, three strategies each, two variants each, eighteen total.\n"
            "Use mechanisms, prior liquidity and the packet's research_history; do not inspect new batch results or the holdout.\n"
            "History is retrospective research knowledge, not information available at the liquidity as_of date.\n"
            'For EACH strategy include research_context: {"references": ["history-entry-id"], "why_next": "Why this experiment is worth doing given prior findings; what remains to learn or resolve"}.\n'
            "Cite every history entry with the same family and overlapping symbols, plus relevant related mechanisms.\n"
            "An empty references list is allowed only when no direct match exists; explain the gap.\n"
            "Past losses never automatically ban a family. Separate economic failures, costs, insufficient evidence and data/implementation blockers.\n"
            "Repeated rules need an explicit reason for the next experiment; reproduction is not new evidence. The inventory is not exhaustive.\n"
            "Cite packet fields or external primary sources and record model/session provenance.\n"
            "Unsupported strategies/universes must remain recorded as blocked. Never edit policy/source/data,\n"
            "read the holdout, buy data, invoke arbitrary proposal code, or submit orders.\n"
            "Submit with: uv run python -m intraday_research.agent_workflow register --env ENV --proposal PROPOSAL.json\n"
            "Then run: uv run python -m intraday_research.agent_workflow run --env ENV --batch BATCH_ID\n"
        )
        journal(env, status="discovered", packet_sha256=digest(env / "discovery.json"))
        return packet


def validate_proposal(proposal, policy, packet):
    identifier(proposal["id"])
    if not proposal.get("agent") or not proposal.get("rationale"):
        raise ValueError("Agent provenance and rationale are required")
    choices = proposal["universe_decisions"]
    if set(choices) != set(policy["universes"]):
        raise ValueError("Record selected and rejected decisions for every seed universe")
    for choice in choices.values():
        if choice.get("decision") not in {"selected", "rejected"} or not choice.get("reason"):
            raise ValueError("Each universe decision needs a reason")
    selected = {k for k, v in choices.items() if v["decision"] == "selected"}
    if not selected or len(selected) > policy["max_universes"]:
        raise ValueError("Universe budget exceeded or empty")
    trials, seen, counts = [], set(), {}
    eligible = {r["symbol"] for r in packet["measurements"] if r["eligible"]}
    for spec in proposal["strategies"]:
        name = identifier(spec["id"])
        u = spec["universe"]
        if name in seen or u not in selected:
            raise ValueError("Duplicate strategy or unselected universe")
        seen.add(name)
        counts[u] = counts.get(u, 0) + 1
        if counts[u] > policy["max_strategies_per_universe"]:
            raise ValueError("Strategy budget exceeded")
        for field in ["mechanism", "rules", "failure_conditions", "evidence"]:
            if not spec.get(field):
                raise ValueError(f"Missing strategy {field}")
        params = spec["parameters"]
        if not 1 <= len(params) <= policy["max_variants_per_strategy"] or len(set(params)) != len(
            params
        ):
            raise ValueError("Variant budget exceeded or duplicate parameters")
        if any(type(p) not in {int, float} or not np.isfinite(p) for p in params):
            raise ValueError("Parameters must be finite numbers")
        symbols = spec["symbols"]
        if (
            not symbols
            or len(set(symbols)) != len(symbols)
            or not set(symbols).issubset(policy["universes"][u]["symbols"])
        ):
            raise ValueError("Invalid instrument pool")
        if "research_history" in packet:
            history = {e["id"]: e for e in packet["research_history"]["entries"]}
            context = spec.get("research_context")
            if not isinstance(context, dict):
                raise ValueError("Each strategy requires research_context")
            refs, why = context.get("references"), context.get("why_next")
            if (
                not isinstance(refs, list)
                or any(not isinstance(ref, str) or ref not in history for ref in refs)
                or len(set(refs)) != len(refs)
                or not isinstance(why, str)
                or not why.strip()
            ):
                raise ValueError("Research context requires unique known references and why_next")
            related = {
                key
                for key, entry in history.items()
                if any(
                    prior["family"] == spec["family"] and set(prior["symbols"]) & set(symbols)
                    for prior in entry["strategies"]
                )
            }
            if missing := related - set(refs):
                raise ValueError(
                    f"Research context must address matching history: {sorted(missing)}"
                )
        reason = None
        if policy["universes"][u]["status"] != "available":
            reason = policy["universes"][u]["requirements"]
        elif not set(symbols).issubset(eligible):
            raise ValueError("Instrument failed discovery liquidity/coverage eligibility")
        elif spec["family"] not in policy["templates"]:
            reason = "New strategy needs reviewed implementation and a new registered experiment"
        elif not set(params).issubset(policy["templates"][spec["family"]]):
            raise ValueError("Parameter outside frozen template budget")
        elif spec["family"] == GAP_FAMILY:
            validate_gap_replay(policy)
            if symbols != ["SPY"] or params != [30]:
                raise ValueError("Gap replay supports only the fixed SPY variant")
        elif spec["family"] in EVENT_TEMPLATES:
            kind = {
                "auction_concession_reversal": "auction",
                "cpi_opening_continuation": "cpi",
                "eia_closing_continuation": "eia",
            }[spec["family"]]
            if symbols != (["USO"] if kind == "eia" else ["TLT"]) or not set(params).issubset(
                EVENT_TEMPLATES[spec["family"]]
            ):
                raise ValueError(
                    "Event implementation supports only the registered instruments and variants"
                )
            if not any(e["kind"] == kind for e in policy.get("events", [])):
                reason = "Verified event calendar missing for this strategy"
        for p in params:
            trials.append({"id": f"{name}-{p:g}", "spec": spec, "parameter": p, "blocked": reason})
    if set(counts) != selected or not trials:
        raise ValueError("Every selected universe needs a strategy")
    if len(trials) > policy["total_variant_budget"]:
        raise ValueError("Total variant budget exceeded")
    return trials


def register(env, proposal_path):
    with locked(env):
        policy = verify(env)
        receipt = read(env / "discovery-receipt.json")
        if digest(env / "discovery.json") != receipt["sha256"]:
            raise ValueError("Discovery evidence changed")
        proposal = read(proposal_path)
        journal(env, status="proposal_submitted", proposal=proposal)
        try:
            trials = validate_proposal(proposal, policy, read(env / "discovery.json"))
            used = sum(
                len(read(p)["trials"]) for p in (env / "batches").glob("*/registration.json")
            )
            if used + len(trials) > policy["total_variant_budget"]:
                raise ValueError(
                    "Cumulative environment budget exhausted, including blocked trials"
                )
            batch = env / "batches" / proposal["id"]
            batch.mkdir(exist_ok=False)
            shutil.copyfile(proposal_path, batch / "proposal.json")
            write_json(
                batch / "registration.json",
                {
                    "trials": trials,
                    "proposal_sha256": digest(batch / "proposal.json"),
                    "multiplicity": policy["prior_comparison_floor"]
                    + policy["total_variant_budget"],
                    "discovery_sha256": receipt["sha256"],
                },
            )
            write_json(batch / "receipt.json", {"sha256": digest(batch / "registration.json")})
            journal(env, status="registered", batch=proposal["id"], variants=len(trials))
        except Exception as error:
            journal(env, status="proposal_rejected", error=str(error))
            raise


def route(bars, signal, symbols, selector):
    """Select up to K from agent's pool using only prior complete sessions in each block."""
    volume, _ = daily_features(bars)
    liquidity = (
        volume.rolling(selector["lookback_sessions"], min_periods=selector["lookback_sessions"])
        .median()
        .shift(1)
    )
    output = signal.copy() * 0
    selections = []
    for loc in session_positions(signal.index):
        day = signal.index[loc[0]].tz_convert("America/New_York").strftime("%Y-%m-%d")
        ranked = liquidity.loc[day, symbols].dropna()
        ranked = ranked[ranked >= selector["minimum_median_dollar_volume"]]
        chosen = sorted(ranked.index, key=lambda s: (-ranked[s], s))[
            : selector["maximum_selected_symbols"]
        ]
        output.loc[signal.index[loc], chosen] = signal.loc[signal.index[loc], chosen]
        selections.append(
            {
                "date": day,
                "selected": ",".join(chosen),
                "reason": "prior-session liquidity"
                if chosen
                else "insufficient prior liquidity/history",
            }
        )
    return output, selections


def run_batch(env, batch_id):
    with locked(env):
        policy = verify(env)
        batch = env / "batches" / identifier(batch_id)
        reg = read(batch / "registration.json")
        if (
            digest(batch / "registration.json") != read(batch / "receipt.json")["sha256"]
            or digest(batch / "proposal.json") != reg["proposal_sha256"]
        ):
            raise ValueError("Registered proposal changed")
        # Exclusive marker deliberately consumes the run before computation, including failures.
        with (batch / "started.json").open("x") as file:
            json.dump({"at": pd.Timestamp.now(tz="UTC").isoformat()}, file)
        try:
            _evaluate(batch, policy, reg)
        except Exception as error:
            journal(batch, status="batch_failed", error=str(error))
            raise


def _evaluate(batch, policy, reg):
    if policy.get("stage") == "pilot_only":
        return _evaluate_pilot(batch, policy, reg)
    if policy.get("replay_order") != "newest_year_first":
        return _evaluate_periods(batch, policy, reg)
    years = sorted({p["start"][:4] for p in policy["evaluation"]}, reverse=True)
    summaries, comparisons = [], []
    for year in years:
        folder = batch / year
        folder.mkdir()
        periods = sorted(
            [p for p in policy["evaluation"] if p["start"][:4] == year],
            key=lambda p: p["start"],
        )
        journal(batch, year=year, status="year_started")
        try:
            _evaluate_periods(folder, {**policy, "evaluation": periods}, reg)
            completion = read(folder / "completion.json")
            quality = read(folder / "data_quality.json")["evaluation"]
            expected = sum(q["expected_sessions"] for q in quality)
            observed = sum(q["complete_sessions"] for q in quality)
            warmup = policy["selector"]["lookback_sessions"]
            coverage = max(0, observed - warmup) / max(1, expected - warmup)
            try:
                frame = pd.read_csv(folder / "comparison.csv")
            except pd.errors.EmptyDataError:
                frame = pd.DataFrame()
            frame.insert(0, "year", year)
            frame.insert(1, "role", "primary_recent" if year == years[0] else "older_robustness")
            comparisons.append(frame)
            record = {
                "year": year,
                "status": completion["status"],
                "start": periods[0]["start"],
                "end": periods[-1]["end"],
                "expected_sessions": expected,
                "complete_sessions": observed,
                "scored_sessions": max(0, observed - warmup),
                "post_warmup_coverage": coverage,
                "coverage_gate": coverage >= 0.9,
                "coverage_label": "full year requested; inspect missing-session coverage"
                if periods[0]["start"] == year + "-01-01" and periods[-1]["end"] == year + "-12-31"
                else "selected development windows, not a full-year result",
            }
        except Exception as error:  # noqa: BLE001 -- retain failed years and finish fixed older checks
            record = {"year": year, "status": "INCOMPLETE", "error": str(error)}
        summaries.append(record)
        journal(batch, **record)
    combined = pd.concat(comparisons, ignore_index=True) if comparisons else pd.DataFrame()
    combined.to_csv(batch / "comparison.csv", index=False)
    write_json(batch / "year_order.json", summaries)
    write_json(
        batch / "completion.json",
        {
            "status": "COMPLETE"
            if all(s["status"] == "COMPLETE" for s in summaries)
            else "INCOMPLETE",
            "scope": "newest-year-first available-data replay",
            "data_basis": policy.get("gap_replay", {}).get("basis", "registered data"),
            "primary_year": years[0],
            "years": summaries,
            "qualified": [],
            "multiplicity_floor": reg["multiplicity"],
            "blocked_candidates": sum(bool(t["blocked"]) for t in reg["trials"]),
        },
    )
    links = "".join(f'<li><a href="{y}/report.html">{y} results</a></li>' for y in years)
    (batch / "report.html").write_text(
        '<!doctype html><html lang="en"><meta charset="utf-8"><title>Recent-first replay</title><body>'
        "<h1>Recent-first replay</h1><p>The newest year is the primary view; older years are "
        "robustness checks. Every year starts with $100,000 and trades forward in time. "
        "Full-year and partial-year requests are labelled separately; missing dates remain excluded. No candidate qualifies automatically from this exploratory replay.</p>"
        "<p>Older outcomes are retained regardless of the recent result; no retuning between years.</p>"
        + "<ul>"
        + links
        + "</ul>"
        + pd.DataFrame(summaries).to_html(index=False)
        + combined.to_html(index=False)
        + "</body></html>"
    )


def strategy_signal(bars, family, parameter, plan, policy):
    if family == GAP_FAMILY:
        validate_gap_replay(policy)
        return overnight_gap_directions(
            bars, parameter, policy["gap_replay"]["corporate_action_status"]
        )
    if family in EVENT_TEMPLATES:
        return event_directions(bars, family, parameter, policy["events"], plan)
    return directions(bars, family, parameter, plan)


def _evaluate_pilot(batch, policy, reg):
    """Run only the frozen pilot dates; no development results or profitability gates."""
    plan = read(ROOT / "config/strategy_catalogue.json")
    plan["execution_floor_bps"].update(policy.get("execution_floor_bps", {}))
    symbols = policy["universes"]["liquid_etfs"]["symbols"]
    bars, quality = load_period(policy["pilot"], symbols)
    days = bars["close"].index.tz_convert("America/New_York").strftime("%Y-%m-%d")
    missing = sorted(set(policy["pilot_dates"]) - set(days))
    write_json(batch / "data_quality.json", {"pilot": quality, "missing_pilot_dates": missing})
    mask = days.isin(policy["pilot_dates"])
    context_bars = bars
    bars = {k: v.loc[mask] for k, v in bars.items()}
    if bars["close"].empty:
        raise ValueError("No complete registered pilot dates")
    rows, failures, blocked = [], [], []
    for trial in reg["trials"]:
        name, spec = trial["id"], trial["spec"]
        if trial["blocked"]:
            blocked.append({"candidate": name, "reason": trial["blocked"]})
            journal(batch, candidate=name, status="blocked", reason=trial["blocked"])
            continue
        for scenario in plan["scenarios"]:
            journal(batch, candidate=name, scenario=scenario, stage="pilot", status="started")
            try:
                signal = strategy_signal(
                    context_bars if spec["family"] == GAP_FAMILY else bars,
                    spec["family"],
                    trial["parameter"],
                    plan,
                    policy,
                ).loc[bars["close"].index]
                signal.loc[:, ~signal.columns.isin(spec["symbols"])] = 0
                run = simulate_catalogue(bars, signal, plan, scenario)
                folder = name + "--" + scenario
                save_run(batch, folder, run)
                signal.to_parquet(batch / folder / "signals.parquet")
                run["target"].to_parquet(batch / folder / "targets.parquet")
                exercised = run["metrics"]["orders"] > 0
                status = (
                    "invalid"
                    if not run["metrics"]["valid"]
                    else "completed"
                    if exercised
                    else "no_trade_coverage"
                )
                rows.append(
                    {
                        "candidate": name,
                        "scenario": scenario,
                        "status": status,
                        "entry_exit_exercised": exercised,
                        **run["metrics"],
                    }
                )
                if status != "completed":
                    failures.append({"candidate": name, "scenario": scenario, "reason": status})
                journal(batch, candidate=name, scenario=scenario, status=status)
            except Exception as error:  # noqa: BLE001 -- preserve every failed pilot attempt
                failures.append({"candidate": name, "scenario": scenario, "reason": str(error)})
                journal(batch, candidate=name, scenario=scenario, status="failed", error=str(error))
    table = pd.DataFrame(rows)
    table.to_csv(batch / "scenarios.csv", index=False)
    write_json(batch / "blocked.json", blocked)
    completion = {
        "status": "COMPLETE" if not failures and not missing and not blocked else "INCOMPLETE",
        "scope": "fixed-date initial pilot only; accounting sanity, not profitability",
        "failed_or_unexercised": failures,
        "missing_pilot_dates": missing,
        "blocked_candidates": len(blocked),
        "qualified": [],
        "multiplicity_floor": reg["multiplicity"],
        "selector": "Pilot bypasses five-session selector warmup, as documented",
        "data_basis": policy.get("gap_replay", {}).get("basis", "registered event data"),
    }
    write_json(batch / "completion.json", completion)
    (batch / "report.html").write_text(
        '<!doctype html><html lang="en"><meta charset="utf-8"><title>Mechanics pilot</title><body>'
        "<h1>Initial mechanics pilot</h1><p>Fixed dates, four execution scenarios, no development "
        "screen. P&amp;L is descriptive only. No profitability or qualification claim. "
        "Spreads, fees and borrow remain the frozen assumptions. Each candidate uses a separate "
        "$100,000 account. The pilot bypasses selector warmup. No-trade results do not pass "
        "entry/exit coverage.</p><pre>"
        + html.escape(json.dumps(completion, indent=2))
        + "</pre>"
        + table.to_html(index=False)
        + "</body></html>"
    )


def _evaluate_periods(batch, policy, reg):
    plan = read(ROOT / "config/strategy_catalogue.json")
    plan["execution_floor_bps"].update(policy.get("execution_floor_bps", {}))
    plan["comparison_claims"] = reg["multiplicity"]
    symbols = policy["universes"]["liquid_etfs"]["symbols"]
    panels, quality = [], []
    for period in policy["evaluation"]:
        bars, q = load_period(period, symbols)
        q["period"] = period["start"][:7]
        panels.append(bars)
        quality.append(q)
    if policy.get("replay_order") == "newest_year_first":
        # One forward-moving account per year, with warmup carried across its adjacent months.
        panels = [{k: pd.concat([b[k] for b in panels]).sort_index() for k in panels[0]}]
        if not panels[0]["close"].index.is_unique:
            raise ValueError("Overlapping timestamps in yearly replay")
    pilot, pilot_quality = load_period(policy["pilot"], symbols)
    write_json(batch / "data_quality.json", {"evaluation": quality, "pilot": pilot_quality})
    metrics, returns, pnls, monthly, attribution = [], {}, {}, [], []
    for trial in reg["trials"]:
        spec, p, name = trial["spec"], trial["parameter"], trial["id"]
        if trial["blocked"]:
            journal(batch, candidate=name, status="blocked", reason=trial["blocked"])
            continue
        for scenario in ["pilot_sanity", *plan["scenarios"]]:
            journal(batch, candidate=name, scenario=scenario, status="started")
            try:
                active = [pilot] if scenario == "pilot_sanity" else panels
                selected_bars, selected_signals, selections = [], [], []
                for bars in active:
                    signal = strategy_signal(bars, spec["family"], p, plan, policy)
                    if scenario == "pilot_sanity":
                        # Pilot checks each proposed symbol; no five-day liquidity warmup in a three-day fixture.
                        signal.loc[:, ~signal.columns.isin(spec["symbols"])] = 0
                        mask = np.ones(len(signal), dtype=bool)
                        if spec["family"] == GAP_FAMILY:
                            days = signal.index.tz_convert("America/New_York").strftime("%Y-%m-%d")
                            mask = days.isin(policy["pilot_dates"])
                    else:
                        signal, choices = route(bars, signal, spec["symbols"], policy["selector"])
                        selections.extend(choices)
                        days = signal.index.tz_convert("America/New_York").strftime("%Y-%m-%d")
                        mask = days.isin(days.unique()[policy["selector"]["lookback_sessions"] :])
                    if not mask.any():
                        raise ValueError("No evaluation dates after common warmup")
                    selected_signals.append(signal.loc[mask])
                    selected_bars.append({k: v.loc[mask] for k, v in bars.items()})
                bars = {k: pd.concat([b[k] for b in selected_bars]) for k in selected_bars[0]}
                signal = pd.concat(selected_signals)
                run = simulate_catalogue(
                    bars, signal, plan, "base" if scenario == "pilot_sanity" else scenario
                )
                save_run(batch, name + "--" + scenario, run)
                if spec["family"] == GAP_FAMILY:
                    folder = batch / (name + "--" + scenario)
                    signal.to_parquet(folder / "signals.parquet")
                    run["target"].to_parquet(folder / "targets.parquet")
                if selections:
                    pd.DataFrame(selections).to_csv(
                        batch / (name + "--" + scenario) / "selection.csv", index=False
                    )
                metrics.append({"candidate": name, "scenario": scenario, **run["metrics"]})
                if scenario == "base":
                    returns[name] = run["daily"]["return"]
                    pnls[name] = run["daily"]["pnl"]
                    for period, pnl in (
                        run["daily"].pnl.groupby(run["daily"].index.str[:7]).sum().items()
                    ):
                        monthly.append({"candidate": name, "period": period, "pnl": pnl})
                    for symbol, pnl in run["orders"].groupby("symbol").net_realized.sum().items():
                        attribution.append({"candidate": name, "symbol": symbol, "pnl": pnl})
                journal(
                    batch,
                    candidate=name,
                    scenario=scenario,
                    status="completed" if run["metrics"]["valid"] else "invalid",
                )
            except Exception as error:  # noqa: BLE001 -- record failures and finish independent trials
                journal(batch, candidate=name, scenario=scenario, status="failed", error=str(error))
    table = pd.DataFrame(metrics)
    table.to_csv(batch / "scenarios.csv", index=False)
    pd.DataFrame(monthly).to_csv(batch / "period_pnl.csv", index=False)
    pd.DataFrame(attribution).to_csv(batch / "symbol_pnl.csv", index=False)
    summary = []
    if returns:
        daily = pd.DataFrame(returns)
        daily.to_csv(batch / "daily_returns.csv")
        daily.corr().to_csv(batch / "correlations.csv")
        stats = bootstrap(daily, plan)
        for name in returns:
            base = table[(table.candidate == name) & (table.scenario == "base")].iloc[0].to_dict()
            family_name = next(t["spec"]["id"] for t in reg["trials"] if t["id"] == name)
            siblings = [t["id"] for t in reg["trials"] if t["spec"]["id"] == family_name]
            sibling_rows = table[(table.candidate.isin(siblings)) & (table.scenario == "base")]
            stress = table[(table.candidate == name) & (table.scenario != "pilot_sanity")]
            complete = len(stress) == len(plan["scenarios"]) and bool(stress.valid.all())
            summary.append(
                {
                    **base,
                    **stats.loc[name].to_dict(),
                    "active_days": int((pnls[name].abs() > 1e-9).sum()),
                    "top5_positive_day_share": concentration(pnls[name], 5),
                    "family_positive_fraction": float(
                        (sibling_rows.net_pnl > 0).sum() / len(siblings)
                    ),
                    "all_scenarios_valid": complete,
                    "worst_scenario_pnl": float(stress.net_pnl.min()),
                    "qualifies": False,
                    "decision": "exploratory development; not independent validation",
                }
            )
    comparison = pd.DataFrame(summary)
    comparison.to_csv(batch / "comparison.csv", index=False)
    blocked = [
        {"candidate": t["id"], "reason": t["blocked"]} for t in reg["trials"] if t["blocked"]
    ]
    write_json(batch / "blocked.json", blocked)
    attempts = [json.loads(line) for line in (batch / "attempts.jsonl").read_text().splitlines()]
    failures = [a for a in attempts if a["status"] in {"failed", "invalid"}]
    write_json(
        batch / "completion.json",
        {
            "status": "COMPLETE" if not failures else "INCOMPLETE",
            "scope": "bounded available-data workflow replay",
            "data_basis": policy.get("gap_replay", {}).get("basis", "registered data"),
            "failed_or_invalid": failures,
            "blocked_candidates": len(blocked),
            "qualified": [],
            "multiplicity_floor": reg["multiplicity"],
        },
    )
    body = "<h1>Local agent research replay</h1><p>Exploratory development, not independent validation. No automatic qualification and no orders submitted.</p>"
    if "gap_replay" in policy:
        body += (
            "<p>Data basis: "
            + html.escape(policy["gap_replay"]["basis"])
            + ". Retrospective action coverage is not point-in-time verification; see the frozen readiness gates.</p>"
        )
    body += "<p>Agent chooses a pool and template; prior five complete sessions determine daily liquidity selection. Each candidate has its own shared $100,000 account. Candidate accounts are not additive.</p>"
    body += "<p>Historical spread, impact, fees and borrow are assumptions reused from the frozen catalogue. Bar volume is measured; fills and capacity are simulated. Missing minutes exclude the whole shared session. Selection warmup resets each block.</p>"
    body += comparison.to_html(index=False) + "<h2>All scenarios</h2>" + table.to_html(index=False)
    body += (
        "<h2>Blocked candidates</h2><pre>" + html.escape(json.dumps(blocked, indent=2)) + "</pre>"
    )
    body += (
        "<h2>Failures and invalid runs</h2><pre>"
        + html.escape(json.dumps(failures, indent=2))
        + "</pre>"
    )
    (batch / "report.html").write_text(
        '<!doctype html><html lang="en"><meta charset="utf-8"><title>Agent research replay</title><body>'
        + body
        + "</body></html>"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["init", "discover", "register", "run"])
    parser.add_argument("--env", type=Path, required=True)
    parser.add_argument("--policy", type=Path, default=ROOT / "config/discovery_policy.json")
    parser.add_argument("--proposal", type=Path)
    parser.add_argument("--batch")
    args = parser.parse_args()
    if args.command == "init":
        initialize(args.env, args.policy)
    elif args.command == "discover":
        discover(args.env)
    elif args.command == "register":
        register(args.env, args.proposal)
    else:
        run_batch(args.env, args.batch)
    print(args.env.resolve())


if __name__ == "__main__":
    main()
