"""Reprice the unchanged pilot orders against archived SIP quotes and stated fee scenarios."""

import argparse
import html
import json
from pathlib import Path

import numpy as np
import pandas as pd

from intraday_research.market_data import digest, write_json
from intraday_research.project import snapshot_sources


def regulatory_fees(orders, prices):
    """Published September 2026 rates, daily rounding by fee type; not 2024 billing."""
    sells = orders.Side.eq("Sell")
    fees = pd.DataFrame(
        {
            "SEC": np.where(sells, orders.Size * prices * 0.0000206, 0),
            "TAF": np.where(sells, np.minimum(orders.Size * 0.000195, 9.79), 0),
            "CAT": orders.Size * 0.000003,
        },
        index=orders.index,
    )
    days = orders.Timestamp.dt.tz_convert("America/New_York").dt.date
    # Rounding after each daily fee-type sum matches Alpaca's published convention.
    # Used as an explicit approximation for IBKR, whose invoice details may differ.
    return float((np.ceil(fees.groupby(days).sum() * 100 - 1e-9) / 100).to_numpy().sum())


def broker_fees(orders, prices, broker):
    regulatory = regulatory_fees(orders, prices)
    if broker == "Alpaca retail ETB":
        return regulatory
    if broker == "IBKR Pro fixed":
        commission = np.minimum(np.maximum(orders.Size * 0.005, 1), orders.Size * prices * 0.01)
        extra = 0
    elif broker == "IBKR Pro tiered taker":
        commission = np.minimum(np.maximum(orders.Size * 0.0035, 0.35), orders.Size * prices * 0.01)
        # NASDAQ removal schedule as a routing scenario; actual smart routes are unknown.
        extra = float((orders.Size * (0.003 + 0.0002) + commission * 0.000735).sum())
    else:
        raise ValueError(f"Unknown fee scenario: {broker}")
    # Tax on all modeled charges is deliberately conservative; account invoices may differ.
    return float((commission.sum() + extra + regulatory) * 1.09)


def quote_table(folder):
    requests = json.loads((folder / "requests.json").read_text())
    expected = {q["key"]: q for q in requests}
    retry_path = folder / "retries.json"
    retries = (
        {r["key"]: r for r in json.loads(retry_path.read_text())} if retry_path.exists() else {}
    )
    rows = []
    for path in sorted(folder.glob("part-*.json")):
        for record in json.loads(path.read_text()):
            if "error" in record or "request" not in record.get("data", {}):
                record = retries.get(record["key"], record)
            if "error" in record or "request" not in record.get("data", {}):
                raise ValueError(f"Failed quote request: {record['key']}")
            q = expected[record["key"]]
            if pd.Timestamp(q["event"]).year != 2024:
                raise ValueError("This pilot review expects 2024 quotes in round-lot size units")
            response = record["data"]
            req = response["request"]
            if req["feed"] != "sip" or req["sort"] != "desc" or req["limit"] != 1:
                raise ValueError("Quote provenance is not latest historical SIP")
            if req["symbols"] != [q["symbol"]] or pd.Timestamp(req["end"]) != pd.Timestamp(
                q["end"]
            ):
                raise ValueError("Quote request does not match the frozen event")
            quotes = response["quotes"].get(q["symbol"], [])
            if len(quotes) != 1:
                raise ValueError(f"Missing quote: {record['key']}")
            quote = quotes[0]
            age = (pd.Timestamp(q["end"]) - pd.Timestamp(quote["timestamp"])).total_seconds()
            bid, ask = quote["bid_price"], quote["ask_price"]
            if not 0 <= age <= 30 or not 0 < bid <= ask or not np.isfinite([bid, ask]).all():
                raise ValueError(f"Stale, future or invalid quote: {record['key']}")
            if quote["bid_size"] <= 0 or quote["ask_size"] <= 0:
                raise ValueError(f"Empty displayed quote: {record['key']}")
            rows.append(
                {
                    "key": record["key"],
                    "Timestamp": pd.Timestamp(q["event"]),
                    "Column": q["symbol"],
                    "delay_seconds": q["delay_seconds"],
                    "quote_timestamp": quote["timestamp"],
                    "age_seconds": age,
                    "bid": bid,
                    "ask": ask,
                    "mid": (bid + ask) / 2,
                    # January 2024 quote sizes are round lots, predating November 2025 change.
                    "bid_shares": quote["bid_size"] * 100,
                    "ask_shares": quote["ask_size"] * 100,
                    "conditions": ",".join(quote["conditions"]),
                }
            )
    frame = pd.DataFrame(rows)
    if (
        len(frame) != len(expected)
        or frame.key.duplicated().any()
        or set(frame.key) != set(expected)
    ):
        raise ValueError(f"Incomplete or duplicated quote collection: {len(frame)}/{len(expected)}")
    return frame


def replay(orders, quotes, delay, broker, extra_bps):
    matched = orders.merge(
        quotes.loc[quotes.delay_seconds == delay],
        on=["Timestamp", "Column"],
        validate="many_to_one",
        how="left",
    )
    if matched.bid.isna().any():
        raise ValueError("Every order needs a quote")
    sign = np.where(matched.Side.eq("Buy"), 1, -1)
    touch = np.where(sign > 0, matched.ask, matched.bid)
    prices = touch * (1 + sign * extra_bps / 10000)
    fee = broker_fees(matched, prices, broker)
    gross = float(matched.gross_cashflow.sum())
    execution = float((sign * matched.Size * (prices - matched.reference_open)).sum())
    cashflow = float((-sign * matched.Size * prices).sum())
    np.testing.assert_allclose(cashflow, gross - execution, rtol=0, atol=1e-6)
    notional = float((matched.Size * matched.reference_open).sum())
    displayed = np.where(sign > 0, matched.ask_shares, matched.bid_shares)
    return {
        "broker": broker,
        "delay_seconds": delay,
        "extra_bps": extra_bps,
        "orders": len(matched),
        "gross_at_original_opens": gross,
        "quote_execution_cost": execution,
        "fees": fee,
        "borrow": 0.0,
        "net": cashflow - fee,
        "execution_bps_vs_open": execution / notional * 10000,
        "half_spread_bps": float(
            ((matched.ask - matched.bid) / 2 * matched.Size).sum() / notional * 10000
        ),
        "older_than_1s": int((matched.age_seconds > 1).sum()),
        "exceed_displayed_size": int((matched.Size > displayed).sum()),
        "notional_beyond_displayed_pct": float(
            (np.maximum(matched.Size - displayed, 0) * touch).sum()
            / (matched.Size * touch).sum()
            * 100
        ),
        "locked_quotes": int((matched.bid == matched.ask).sum()),
        "nonregular_quotes": int((matched.conditions != "R").sum()),
    }


def review(root, quote_folder):
    orders = pd.read_csv(root / "original_orders.csv", parse_dates=["Timestamp"])
    quotes = quote_table(quote_folder)
    rows, daily = [], []
    for candidate, group in orders.groupby("candidate", sort=False):
        # Frozen quantities must close flat each day, so cashflow is terminal P&L.
        signed = group.Size * np.where(group.Side.eq("Buy"), 1, -1)
        np.testing.assert_allclose(
            signed.groupby([group["date"], group.Column]).sum(), 0, atol=1e-8
        )
        for broker in ["IBKR Pro tiered taker", "IBKR Pro fixed", "Alpaca retail ETB"]:
            for delay in [0, 1]:
                for buffer in [0, 0.5, 1, 2]:
                    rows.append(
                        {"candidate": candidate, **replay(group, quotes, delay, broker, buffer)}
                    )
            for date, day in group.groupby("date"):
                daily.append(
                    {"candidate": candidate, "date": date, **replay(day, quotes, 1, broker, 1)}
                )
    scenarios = pd.DataFrame(rows)
    scenarios.to_csv(root / "scenarios.csv", index=False)
    pd.DataFrame(daily).to_csv(root / "daily_1s_1bps.csv", index=False)
    quotes.to_csv(root / "quotes.csv", index=False)
    # Preserve the original 2-bps results; isolate removal of the stress borrow charge.
    baseline = []
    for candidate, group in orders.groupby("candidate", sort=False):
        old_net = float(group.net_cashflow.sum())
        baseline.append(
            {
                "candidate": candidate,
                "original_net": old_net,
                "same_trades_no_borrow_net": old_net + float(group.borrow.sum()),
            }
        )
    pd.DataFrame(baseline).to_csv(root / "borrow_sensitivity.csv", index=False)
    comparison = scenarios.loc[(scenarios.delay_seconds == 1) & (scenarios.extra_bps == 1)]
    headline = comparison.pivot(index="candidate", columns="broker", values="net").reset_index()
    quality = scenarios.loc[
        (scenarios.delay_seconds == 1)
        & (scenarios.extra_bps == 0)
        & (scenarios.broker == "IBKR Pro tiered taker"),
        [
            "candidate",
            "orders",
            "half_spread_bps",
            "execution_bps_vs_open",
            "older_than_1s",
            "exceed_displayed_size",
            "notional_beyond_displayed_pct",
            "locked_quotes",
            "nonregular_quotes",
        ],
    ]

    def table(frame):
        return (
            '<div class="scroll">'
            + frame.to_html(index=False, float_format=lambda x: f"{x:,.2f}", escape=True)
            + "</div>"
        )

    body = f"""<!doctype html><html lang="en"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Pilot execution costs</title><style>
    body{{font:16px system-ui;max-width:1200px;margin:40px auto;padding:0 24px;color:#19252d}}
    table{{border-collapse:collapse;font-size:13px}}td,th{{padding:9px;border-bottom:1px solid #ddd}}
    .scroll{{overflow-x:auto}}pre{{white-space:pre-wrap;line-height:1.5}}.notice{{background:#fff3d6;padding:18px}}
    </style><h1>Pilot execution-cost review</h1>
    <p class="notice">Fixed-order sensitivity, not a new backtest or broker execution.
    Current fee scenarios applied to January 2, 3 and 5, 2024.
    Three unchanged hypotheses, 504 original orders, {len(quotes)} historical quote observations.
    No strategy is approved for paper or live trading.</p>
    <h2>Common comparison: one-second delay plus one extra basis point per side</h2>
    <p>Net USD on each original standalone $100,000 strategy's trade list. Buy at ask, sell at bid,
    then apply the extra adverse execution buffer. Original quantities are frozen.
    This buffer is a sensitivity assumption; it is not observed market impact.</p>{table(headline)}
    <h2>Quoted liquidity and data limitations</h2>{table(quality)}
    <p>Half-spread is not added again: the execution-cost calculation already includes crossing
    the spread and the price difference from the original minute open. Orders exceeding displayed
    size are repriced optimistically at the top of book, so their full fills are not validated.
    An older quote may still have been in force; its age is flagged rather than hidden.</p>
    <h2>Borrow alone does not explain the original losses</h2>{table(pd.DataFrame(baseline))}
    <p>The original results remain intact. Removing the original stress borrow charge alone
    is shown separately from changing quotes, commissions and other fees.</p>
    <h2>Every cost scenario</h2>{table(scenarios)}
    <h2>Daily results at one second plus one basis point</h2>{table(pd.DataFrame(daily))}
    <h2>What these results can support</h2>
    <p><strong><a href="findings.md">Read the assessment and research recommendation</a></strong>:
    the 15 bps VWAP hypothesis is the provisional research priority. The slower trend result has
    little IBKR cost margin; the 30 bps VWAP hypothesis fails the common IBKR scenarios.
    All three lose when the extra execution buffer reaches 2 bps per side.</p>
    <p>A surviving scenario can justify further research if its fees, short availability and execution
    assumptions are defensible. It cannot establish a durable edge from three already-inspected days.
    Limited displayed depth needs explicit treatment before treating quote-repriced profits as a
    complete executable backtest. The original signal rules and research configuration are unchanged.</p>
    <h2>Sources and reproducibility</h2>
    <p><a href="method.md">Full protocol and source links</a> ·
    <a href="scenarios.csv">All scenario results</a> · <a href="quotes.csv">Quote audit</a> ·
    <a href="provenance.json">Checksums and provenance</a></p>
    <p><a href="https://www.interactivebrokers.com/en/pricing/commissions-stocks.php">IBKR fee schedule</a> ·
    <a href="https://www.interactivebrokers.com/en/pricing/short-sale-cost.php">IBKR borrow rule</a> ·
    <a href="https://files.alpaca.markets/disclosures/library/BrokFeeSched.pdf">Alpaca fee schedule</a> ·
    <a href="https://docs.alpaca.markets/us/docs/margin-and-short-selling">Alpaca ETB rules</a></p>
    <details><summary>Full methodology</summary><pre>{html.escape((root / "method.md").read_text())}</pre></details>
    </html>"""
    (root / "report.html").write_text(body)
    write_json(
        root / "provenance.json",
        {
            "status": "COMPLETE",
            "kind": "fixed-order execution-cost sensitivity; not a fresh backtest",
            "fee_schedule_as_of": "2026-09-10",
            "price_dates": sorted(orders["date"].unique()),
            "source_run": "runs/20260910T094542Z-6a429919",
            "orders_sha256": digest(root / "original_orders.csv"),
            "code_sha256": digest(__file__),
            "source_sha256": snapshot_sources(
                root,
                [
                    "intraday_research/execution_cost_review.py",
                    "intraday_research/market_data.py",
                    "pyproject.toml",
                    "uv.lock",
                ],
            ),
            "quote_files": {p.name: digest(p) for p in sorted(quote_folder.glob("*.json"))},
            "quote_records": len(quotes),
            "orders": len(orders),
            "limitations": [
                "Frozen quantities: no dynamic resizing or partial fills modeled.",
                "Zero borrow is conditional on ordinary intraday IBKR settlement or Alpaca ETB eligibility.",
                "Broker eligibility, historical locates and tradeable displayed depth unverified.",
                "Additional execution buffers are sensitivities, not measured market impact.",
                "2026 fees applied to 2024 tape; not historical broker billing.",
            ],
        },
    )

    print(comparison.to_string(index=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, default=Path("runs/execution-cost-review-20260910"))
    parser.add_argument("--quotes", type=Path, default=Path("data/pilot-quotes-20260910"))
    args = parser.parse_args()
    review(args.run, args.quotes)
