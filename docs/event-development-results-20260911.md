# TLT event development screen — 11 September 2026

**12 September update:** the [fixed 24-window quote follow-up](discovery-review-20260912.md)
is complete and passes the sampled spread-readiness gate. None of the economic decisions
below changes. Actual fills, impact, historical fees and short availability remain unverified.
The following report preserves the original completion-time status and evidence.

**BLOCKED for historical cost verification; the registered 2025 diagnostic screen has
finished and none of the four configurations should advance to extensive backtesting.**
All four lost money under the unchanged base assumptions and failed the frozen economic
screening gates. Restoring quotes would resolve an evidence gap, not reverse these results.

## Results

Each row is a separate $100,000 simulated account with a 20% TLT target. These are
retrospective development results, not independent validation or a combined portfolio.

| Configuration | Base net P&L | Worst scenario P&L | Active days | Positive quarters |
|---|---:|---:|---:|---:|
| Auction reversal, 5 minutes | −$45.35 | −$112.16 | 7 | 1 of 4 |
| Auction reversal, 10 minutes | −$69.42 | −$128.74 | 6 | 2 of 4 |
| CPI continuation, 15 minutes | −$124.68 | −$185.97 | 6 | 1 of 4 |
| CPI continuation, 30 minutes | −$200.39 | −$283.72 | 8 | 1 of 4 |

The auction pilot's positive first quarter did not persist. The 5-minute variant had
only $21.45 before subtracting its modeled fees, borrow and adverse-fill cost; these
costs exceeded that amount. The other three were already negative on that same
before-cost arithmetic. This is a cost attribution on the saved fills, not a new
frictionless simulation or a reason to reduce the cost assumptions.

Both siblings in each family lost in base, every worst-scenario result was negative,
and none had three positive quarters. Five or fewer positive days accounted for all
positive-day P&L in each configuration. All adjusted bootstrap p-values were 1.0 under
the conservative 217-comparison floor. Low drawdown and valid accounting passed;
economic, concentration and significance gates failed. With only 6–8 active days per
variant, the year also provides little information about event-strategy robustness.

The [protocol](protocols/event-development-screen.md) was copied into checksummed evidence
before registration and simulation. It retains all four rules, all four scenarios and
the original five-session liquidity selector. No parameter, threshold, event-date or cost
tuning followed the results. The older robustness windows were outside this bounded
registration; no extensive study was launched.

## Calendar and coverage

The calendar has 24 nominal 20/30-year auctions and 11 actual CPI releases. All 24
[Treasury API records](https://www.treasurydirect.gov/TA_WS/securities/search?auctionDate=2025-01-01,2025-12-31&format=json&type=Bond)
were reconciled against their original offering PDFs for auction date, CUSIP and
competitive closing time. The prior January schedule amendment is retained.

BLS archive embargo timestamps determine CPI event dates. The September release
actually occurred on [October 24](https://www.bls.gov/news.release/archives/cpi_10242025.htm),
the October report was [not published](https://www.bls.gov/bls/news-release/cpi.htm),
and the November report was released on [December 18](https://www.bls.gov/news.release/archives/cpi_12182025.htm).
Superseded dates were not traded. No January 2026 release or local 2026 price data was used.

Of 250 scheduled sessions, 248 were complete across all five ETFs and 243 remained after
the fixed five-session warmup: **99.18% post-warmup coverage**. February 14 and August 25
were excluded because GLD lacked a minute; neither was a registered event date. Warmup
consumed the January 8 auction, leaving 23 of 24 auctions and all 11 CPI releases scored.
Two dates contained both event types, giving 32 distinct scored event dates and 211
non-event sessions. All no-trigger dates and exclusions are retained in the event audit.

## Execution readiness and verification

Historical SIP quote retrieval failed twice with connector internal errors. The project's
explicit local API credentials are absent, so the direct route is unavailable. Both
failures are retained. A fixed 24-window quote request list chooses the first event of
each type per quarter and each variant's base entry/time-exit timestamps; it is independent
of which events triggered trades. No current quote, IEX quote or bar-range proxy was
substituted for observed historical spreads. Quote readiness remains **BLOCKED**.
Historical short availability, actual fills, market impact and broker-specific historical
fee applicability are also unverified. The diagnostic P&L uses the existing assumptions.

- All 16 development simulations completed, plus four overlapping base accounting checks.
- Independent audit reconciled all **259 fills** (248 development, 11 accounting-check fills)
  to cash, positions and every minute of equity; maximum discrepancy was $5.83 × 10⁻¹¹.
- Frozen source, policy, proposal, registration and evidence hashes verified. Fill checks
  covered original fees/borrow, adverse prices, prior-minute capacity, signal timing,
  event-only trading, one entry per session and daily flattening. No execution failures.
- **64 automated tests passed**. Dependency lock, Ruff lint, formatting and diff checks passed.
  The existing engine was reused without new behavioral changes in this screen.
- The CLI ran discovery → registration → simulations → report. The HTML was generated and
  its contents checked; no fresh visual browser inspection was performed for this report.

## Evidence and disposition

- [Saved simulation report](../runs/tlt-event-screen-20260911/batches/tlt-event-screen/report.html)
- [All scenario results](../runs/tlt-event-screen-20260911/batches/tlt-event-screen/scenarios.csv)
- [Gate review](../runs/tlt-event-screen-20260911/screen-review.json)
- [Event coverage](../runs/tlt-event-screen-20260911/event-coverage.csv) and
  [trigger/fill audit](../runs/tlt-event-screen-20260911/event-triggers.csv)
- [Independent accounting audit](../runs/tlt-event-screen-20260911/accounting-audit.json)
- [Frozen policy](../data/tlt-event-screen-20260911/policy.json) and
  [pending quote requests](../data/tlt-event-screen-20260911/quote-requests.json)

Retire these four unchanged configurations from the advancement queue. Preserve the
negative results and comparison history for the next discovery cycle. Do not expand
their backtest merely to search for a favorable period. The existing eight MNQ/MES
variants remain blocked on their separate data and implementation requirements.

To finish the requested cost verification, restore the Alpaca historical-quote connector
or configure the existing project API credentials, then retrieve the fixed 24 windows
and apply the frozen spread checks. Even a successful cost review would not clear the
failed economic gates from this screen. No data purchase or trading was performed.
