# Discovery and initial pilot results — 11 September 2026

**COMPLETE — the discovery review and initial pilot of the four executable TLT variants.**
All four now have real-data entry/exit coverage under the four registered execution scenarios.
No candidate is qualified for deployment or extensive backtesting by this pilot. The eight
MNQ/MES variants in the discovery shortlist remain blocked on futures data and implementation.

## What ran

The workflow now follows discovery → proposal → registration → pilot simulation → review.
`event_signals.py` implements the exact auction-reversal and CPI opening-continuation rules.
`agent_workflow.py` supports a frozen `pilot_only` stage that cannot launch development
periods; it preserves one-shot execution, evidence hashes, failures and no-trade coverage.
The existing stock execution engine and cost assumptions were reused unchanged.

The [initial registration](../runs/tlt-event-pilot-20260911/batches/tlt-event-pilot/registration.json)
ran four variants × four scenarios on seven fixed dates: the first three actual 2025
20/30-year auctions, first three CPI releases, and January 16 as a non-event control.
All seven dates were complete on the common five-ETF calendar. The loaded surrounding window
had one excluded date, February 14, which was not a pilot date. No pilot dates were replaced.

Both CPI variants traded. The auction variants did not: their pre-auction TLT moves were
−0.58 bp on January 8, −6.29 bp on January 22 and +14.70 bp on February 13. None satisfied
the unchanged condition of at least a 10-bp decline. The original run correctly remains
**INCOMPLETE for auction trade coverage**, with eight `no_trade_coverage` records.
See its [report](../runs/tlt-event-pilot-20260911/batches/tlt-event-pilot/report.html) and
[trigger audit](../runs/tlt-event-pilot-20260911/trigger-audit.csv).

A separate [coverage registration](../data/auction-coverage-pilot-20260911/coverage-registration.md)
then fixed the next three auctions in calendar order: February 19, March 13 and March 18,
plus the same non-event control. It ran two unchanged auction variants × four scenarios.
This follow-up was motivated by the first pilot's missing trade coverage and is explicitly
adaptive, not independent evidence. It did not replace the initial results, tune parameters,
or select dates for profitable returns. There was no further extension.

Both auction variants traded on February 19. The 5-minute variant entered in two partial
fills at 13:06 and 13:07 New York; the 10-minute variant entered at 13:11. Both base runs
exited at 14:01 under the fixed time exit. Their
[coverage report](../runs/auction-coverage-pilot-20260911/batches/auction-coverage-pilot/report.html)
records valid entries, exits and flattening in every scenario. Recovery exits are additionally
covered by the synthetic timing test; they were not exercised by these real auction trades.

## Descriptive results, not strategy selection

Each row is a separate $100,000 simulated account. Returns are not additive as a portfolio.
Auction numbers below come from the additional fixed coverage sample; CPI numbers come
from the original pilot. Their sample sizes and event types differ, so this is not a
performance ranking.

| Configuration | Base net P&L | Worst scenario net P&L | Base trade days | Pilot result |
|---|---:|---:|---:|---|
| TLT auction reversal, 5-minute delay | $21.54 | $11.19 | 1 | Entry/exit coverage passed |
| TLT auction reversal, 10-minute delay | $14.43 | $5.03 | 1 | Entry/exit coverage passed |
| TLT CPI continuation, 15-minute formation | −$30.03 | −$47.20 | 1 | Entry/exit coverage passed |
| TLT CPI continuation, 30-minute formation | −$106.29 | −$126.77 | 2 | Entry/exit coverage passed |

Small gains do not promote the auction rule, and small losses do not establish that CPI
continuation lacks an edge. The point of this pilot is to verify the configuration and
execution workflow before committing to more extensive research. No Sharpe ratio,
bootstrap significance or profitability gate was applied to these samples.

## Evidence and verification

- **64 automated tests passed**, including new causal signal, future-data perturbation,
  auction recovery/timeout, CPI long/short, DST, early-close, missing-observation and
  pilot-only/no-trade checks. Existing execution tests cover liquidity and account constraints.
- Dependency lock, Ruff lint, formatting and diff checks passed. No new dependency was added.
- **24 simulations and all 47 fills independently audited** by reconstructing cash,
  position and minute equity, and checking frozen fees, borrow, adverse prices, signal latency,
  prior-minute volume capacity, event-only trading, one entry per day and daily flattening.
  The original eight flat auction scenarios are included in reconciliation, but do not count
  as exercised trades. The non-event control stayed flat throughout.
- Frozen policy, source, proposal, registration and source-evidence checksums verified.
  The original and follow-up registrations reserve conservative cumulative comparison floors
  of 211 and 213 respectively. Previously seen history and adaptive pilot coverage remain
  explicit limitations.
- The initial generated HTML report was inspected in the in-app browser: all 16 scenario
  rows and the incomplete auction-coverage status were visible. The follow-up uses the same
  renderer; its calculations and saved files were audited separately.

Audit files: [initial accounting audit](../runs/tlt-event-pilot-20260911/accounting-audit.json),
[auction accounting audit](../runs/auction-coverage-pilot-20260911/accounting-audit.json),
and [verification](../runs/tlt-event-pilot-20260911/verification.json).

The calendar uses official [Treasury announcements](https://www.treasurydirect.gov/auctions/announcements-data-results/)
and [BLS archived releases](https://www.bls.gov/bls/news-release/cpi.htm). The January auction
uses the [official schedule amendment](https://www.treasurydirect.gov/instit/annceresult/press/preanre/2025/SPL_20250102_2.pdf).
The original three auction dates and the additional three were each checked against their
offering announcements. Direct BLS HTTP downloads returned 403 and are retained as failures;
successful official web excerpts supply timestamp evidence, not revised economic values.

Not verified: actual historical spreads and fills, short availability, economic viability,
full-year event coverage, historical daily-selector performance, or any futures execution.
The documented pilot bypasses selector warmup. Costs are the existing explicit assumptions,
including conservative child-order fees. No market data purchase, order submission, new
2026 local price access, or broader development simulation occurred.

## Next decision

The configuration-sanity step is now done for the TLT candidates. The next substantive
step is an execution-cost/data-readiness review: assemble the complete development event
calendar, obtain representative historical event-window quotes within the existing free-data
authorization, and freeze meaningful evaluation and promotion criteria before a bounded
development screen. That screen should retain both parameter siblings and all costs and
failures. An extensive walk-forward study still needs stronger evidence; this pilot alone
does not justify it. MNQ/MES need their separately documented data and futures-engine work.
