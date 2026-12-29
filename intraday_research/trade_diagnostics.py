"""Attribute a completed development screen's P&L without changing its strategies."""

import argparse
import html
import json
from itertools import pairwise
from pathlib import Path

import numpy as np
import pandas as pd

from intraday_research.backtest import SOURCES, combined_target
from intraday_research.baseline_execution import signals, simulate, weights
from intraday_research.market_data import digest, load_sessions, write_json
from intraday_research.project import snapshot_sources, source_hashes, verify_sources


def ledger(run, bars, config):
    """Independently reconstruct every fill, fee, position and minute of equity."""
    orders = run["orders"].copy()
    positions = dict.fromkeys(bars["open"].columns, 0.0)
    rows = []
    for order in orders.to_dict("records"):
        t, symbol, size = order["Timestamp"], order["Column"], order["Size"]
        sign = 1 if order["Side"] == "Buy" else -1
        price = float(bars["open"].loc[t, symbol])
        before = positions[symbol]
        after = before + sign * size
        commission = max(size * config["commission_per_share"], config["minimum_commission"])
        tax = commission * config["service_tax_rate"]
        other = size * config["other_fees_per_share"]
        borrow = (
            min(max(-before, 0), max(sign * size, 0))
            * price
            * config["annual_short_borrow_rate"]
            / 360
        )
        np.testing.assert_allclose(
            order["Price"],
            price * (1 + sign * config["execution_bps_per_side"] / 10000),
            rtol=0,
            atol=1e-8,
        )
        np.testing.assert_allclose(order["Fees"], commission + tax + other + borrow, atol=1e-8)
        assert size > 0 and size == int(size), "Invalid whole-share order"
        rows.append(
            order
            | {
                "reference_open": price,
                "position_before": before,
                "position_after": after,
                "signed_size": sign * size,
                "gross_cashflow": -sign * size * price,
                "slippage": sign * size * (order["Price"] - price),
                "commission": commission,
                "tax": tax,
                "other": other,
                "borrow": borrow,
                "net_cashflow": -sign * size * order["Price"] - order["Fees"],
                "reversal": before * after < 0,
            }
        )
        positions[symbol] = after
    detail = pd.DataFrame(rows)
    if detail.empty:
        raise ValueError("Diagnostic requires at least one executed order")
    quantities = (
        detail.pivot_table(index="Timestamp", columns="Column", values="signed_size", aggfunc="sum")
        .reindex(index=bars["open"].index, columns=bars["open"].columns)
        .fillna(0)
        .cumsum()
    )
    cash = (
        config["initial_cash"]
        + detail.groupby("Timestamp")
        .net_cashflow.sum()
        .reindex(bars["open"].index, fill_value=0)
        .cumsum()
    )
    reconstructed = cash + (quantities * bars["close"]).sum(axis=1)
    np.testing.assert_allclose(reconstructed, run["equity"], rtol=0, atol=1e-6)
    days = quantities.index.tz_convert("America/New_York").date
    np.testing.assert_allclose(quantities.groupby(days).last(), 0, atol=1e-8)
    np.testing.assert_allclose(detail.borrow.sum(), run["borrow"], atol=1e-8)
    np.testing.assert_allclose(
        detail[["commission", "tax", "other"]].to_numpy().sum(), run["fees"], atol=1e-8
    )
    detail["date"] = pd.to_datetime(detail.Timestamp).dt.tz_convert("America/New_York").dt.date
    return detail


def totals(detail):
    gross, slip = detail.gross_cashflow.sum(), detail.slippage.sum()
    fees = detail[["commission", "tax", "other"]].to_numpy().sum()
    borrow, net = detail.borrow.sum(), detail.net_cashflow.sum()
    np.testing.assert_allclose(gross - slip - fees - borrow, net, atol=1e-6)
    notional = (detail.Size * detail.reference_open).sum()
    return {
        "gross_before_costs": float(gross),
        "slippage": float(slip),
        "fees": float(fees),
        "borrow": float(borrow),
        "net": float(net),
        "orders": len(detail),
        "reversals": int(detail.reversal.sum()),
        "traded_notional": float(notional),
        "gross_bps_per_traded_dollar": float(gross / notional * 10000),
        "breakeven_slippage_bps_per_side": float((gross - fees - borrow) / notional * 10000),
    }


def examples(detail, bars, selection, config):
    """First simple two-order round trip in each direction, chosen without P&L ranking."""
    found = {}
    for symbol, group in detail.groupby("Column", sort=False):
        records = group.to_dict("records")
        for entry, closing in pairwise(records):
            if entry["position_before"] != 0 or closing["position_after"] != 0:
                continue
            direction = "Long" if entry["position_after"] > 0 else "Short"
            if direction in found and found[direction]["entry_utc"] < entry["Timestamp"]:
                continue
            t = entry["Timestamp"]
            session = (
                bars["close"].index.tz_convert("America/New_York").date
                == t.tz_convert("America/New_York").date()
            )
            history = {k: v.loc[session & (v.index < t)] for k, v in bars.items()}
            vwap = (history["vwap"][symbol] * history["volume"][symbol]).sum() / history["volume"][
                symbol
            ].sum()
            last = history["close"][symbol].iloc[-1]
            components = {
                f: float(signals(bars, f, p, config).loc[t, symbol]) for f, p in selection.items()
            }
            found[direction] = {
                "symbol": symbol,
                "direction": direction,
                "shares": entry["Size"],
                "entry_utc": t,
                "exit_utc": closing["Timestamp"],
                "entry_open": entry["reference_open"],
                "exit_open": closing["reference_open"],
                "entry_fill": entry["Price"],
                "exit_fill": closing["Price"],
                "gross": entry["gross_cashflow"] + closing["gross_cashflow"],
                "slippage": entry["slippage"] + closing["slippage"],
                "fees_including_borrow": entry["Fees"] + closing["Fees"],
                "net": entry["net_cashflow"] + closing["net_cashflow"],
                "last_completed_bar_utc": history["close"].index[-1],
                "last_completed_close": float(last),
                "completed_session_vwap": float(vwap),
                "vwap_deviation_bps": float((last / vwap - 1) * 10000),
                "component_directions": components,
            }
    return list(found.values())


def diagnose(source, out):
    source, out = Path(source), Path(out)
    meta = json.loads((source / "run.json").read_text())
    result = json.loads((source / "results.json").read_text())
    quality = json.loads((source / "data_quality.json").read_text())
    config = meta["config"]
    if meta["status"] != "COMPLETE" or meta["mode"] != "screen":
        raise ValueError("Use a completed development screen; holdouts are excluded")
    if quality["end"] > config["development_end"]:
        raise ValueError("Cannot diagnose reserved holdout data")
    current_sources = verify_sources(meta["source_sha256"], source_hashes(SOURCES))
    for name, expected in meta["source_sha256"].items():
        if digest(source / name) != expected:
            raise ValueError(f"Source differs from the original run: {name}")
    bars, loaded_quality = load_sessions(
        meta["data"], config["symbols"], quality["start"], quality["end"]
    )
    if loaded_quality != quality:
        raise ValueError("Data provenance differs from the original run")
    out.mkdir(parents=True, exist_ok=False)
    snapshot_sources(out, ["intraday_research/trade_diagnostics.py", *current_sources])
    write_json(
        out / "provenance.json",
        {
            "status": "IN PROGRESS",
            "source_run": str(source.resolve()),
            "source_results_sha256": digest(source / "results.json"),
            "diagnostic_sha256": digest(__file__),
            "source_sha256": meta["source_sha256"],
            "current_source_sha256": current_sources,
            "data": quality["source"],
        },
    )
    selection = result["selection"]
    target = combined_target(bars, selection, config)
    run = simulate(bars, target, config)
    saved_orders = pd.read_csv(source / "orders.csv", parse_dates=["Timestamp"])
    pd.testing.assert_frame_equal(saved_orders, run["orders"], check_dtype=False, atol=1e-8)
    saved_equity = pd.read_csv(source / "equity.csv").equity.to_numpy()
    np.testing.assert_allclose(saved_equity, run["equity"], rtol=0, atol=1e-6)
    detail = ledger(run, bars, config)
    combined = totals(detail)
    zero = simulate(bars, target, config, cost_multiplier=0)
    combined["zero_cost_resimulation_net"] = float(zero["equity"].iloc[-1] - config["initial_cash"])
    rows = []
    saved_candidates = pd.read_csv(source / "candidates.csv").set_index("candidate")
    for family, parameters in config["families"].items():
        for parameter in parameters:
            name = f"{family}:{parameter}"
            trial = simulate(
                bars, weights(signals(bars, family, parameter, config), config), config
            )
            attribution = ledger(trial, bars, config)
            row = {
                "candidate": name,
                "selected_in_original": selection.get(family) == parameter,
                **totals(attribution),
            }
            np.testing.assert_allclose(
                row["net"],
                saved_candidates.loc[name, "net_return"] * config["initial_cash"],
                rtol=0,
                atol=1e-6,
            )
            rows.append(row)
    candidates = pd.DataFrame(rows)
    by_symbol = pd.DataFrame([{"symbol": s, **totals(d)} for s, d in detail.groupby("Column")])
    by_day = pd.DataFrame([{"date": s, **totals(d)} for s, d in detail.groupby("date")])
    checks = examples(detail, bars, selection, config)
    detail.to_csv(out / "order_audit.csv", index=False)
    candidates.to_csv(out / "candidate_attribution.csv", index=False)
    by_symbol.to_csv(out / "combined_by_symbol.csv", index=False)
    by_day.to_csv(out / "combined_by_day.csv", index=False)
    write_json(out / "trade_examples.json", checks)
    write_json(
        out / "summary.json",
        {
            "combined": combined,
            "sessions": len(run["daily"]),
            "selection": selection,
            "checks": "Original orders/equity and all candidates reproduced; "
            "every base-run fill/fee and minute equity independently reconciled; flat every session.",
        },
    )

    def table(frame):
        return frame.to_html(index=False, float_format=lambda x: f"{x:,.2f}", escape=True)

    body = f"""<!doctype html><html lang="en"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Pilot loss attribution</title><style>
    body{{font:16px system-ui;color:#19252d;max-width:1200px;margin:40px auto;padding:0 24px}}
    table{{border-collapse:collapse;font-size:13px}}td,th{{padding:9px;border-bottom:1px solid #ddd}}
    .scroll{{overflow-x:auto}}pre{{white-space:pre-wrap}}.notice{{padding:18px;background:#fff3d6}}
    </style><h1>Pilot loss attribution</h1>
    <p class="notice">Three-session development diagnostic. No strategy is approved for paper trading.
    Original parameters are unchanged and were selected on these same days. No additional market data used.</p>
    <h2>Decision for this pilot</h2>
    <p>The combined account earned ${combined["gross_before_costs"]:,.2f} before costs and
    ${combined["net"]:,.2f} after costs, on ${combined["traded_notional"]:,.0f} of traded notional.
    {int((candidates.net > 0).sum())} of {len(candidates)} original variants were profitable after costs.
    {int((candidates.gross_before_costs > 0).sum())} had positive gross P&amp;L. Positive gross P&amp;L
    is a reason to inspect execution economics, not evidence of a durable edge.</p>
    <p>For this combined trade list to break even, execution friction would have to be at most
    {combined["breakeven_slippage_bps_per_side"]:.3f} basis points per side with other charges fixed,
    versus the configured {config["execution_bps_per_side"]:.1f}. A negative break-even value means
    the trade list loses even with zero slippage. Do not lower cost assumptions just to make it pass.</p>
    <p>Current recommendation: keep the combined portfolio out of paper execution and defer a broad
    historical sweep. Check defensible execution costs for the gross-positive trend and VWAP hypotheses
    first. Opening-range and relative-value variants offer no positive gross evidence in this sample.
    Any later rule change is a new experiment; these three days cannot serve as its independent test.</p>
    <h2>Combined account: exact original-trade decomposition (USD)</h2>
    {table(pd.DataFrame([combined]).T.reset_index().rename(columns={"index": "Measure", 0: "Value"}))}
    <p>Gross P&amp;L reprices the original quantities at their minute opens. Subtract adverse execution
    slippage, fees (commission, tax and other charges), and borrow to reproduce net P&amp;L exactly.
    Zero-cost resimulation is a separate counterfactual: equity-dependent sizes may change.
    Break-even slippage holds original quantities and explicit fees fixed; it is not a broker quote.</p>
    <h2>All 12 original variants, each simulated alone on $100,000</h2>
    <div class="scroll">{table(candidates)}</div>
    <p>Standalone results are not additive contributions to the combined portfolio. The combined
    account averages directions, nets opposing signals and shares capital. Every original variant
    is retained here; this diagnostic does not select new parameters.</p>
    <h2>Actual combined account by instrument</h2><div class="scroll">{table(by_symbol)}</div>
    <h2>Actual combined account by session</h2><div class="scroll">{table(by_day)}</div>
    <h2>Representative long and short round trips</h2>
    <p>First simple two-order round trip in each direction, chosen by entry time. Timestamps are UTC;
    source bars denote minute starts. The last completed minute precedes the entry minute.</p>
    <pre>{html.escape(json.dumps(checks, indent=2, default=str))}</pre>
    <h2>Verification and limits</h2><p>Original orders, equity and all 12 candidate P&amp;Ls reproduced.
    Independent arithmetic checked every base-run fill, fee, borrow charge, whole-share quantity,
    minute equity and session-end flat position. This verifies consistency with the stated model;
    executable market prices, historical borrow availability and actual broker costs remain unverified.
    January 4 was excluded for a missing GLD minute. The sample benchmark is price-only.</p>
    <p>Require a plausible mechanism, correct implementation and defensible cost economics to justify
    another research stage. A positive three-day result alone does not establish an edge. Repeatedly
    modifying strategies until they pass these days creates selection bias.
    <a href="https://www.davidhbailey.com/dhbpapers/backtest-prob.pdf">Backtest overfitting research</a>.</p>
    </html>"""
    (out / "report.html").write_text(body)
    provenance = json.loads((out / "provenance.json").read_text())
    write_json(out / "provenance.json", provenance | {"status": "COMPLETE"})
    print(json.dumps(combined, indent=2))
    print(candidates.to_string(index=False))
    print(f"Report: {out.resolve() / 'report.html'}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    diagnose(args.run, args.out)
