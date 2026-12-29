# Initial TLT event pilot — 11 September 2026

This is the implementation pilot for the four TLT variants already proposed in
`runs/candidate-discovery-20260911/batches/mechanism-shortlist/proposal.json`.
It does not change their rules or search for profitable parameters. It precedes any
larger development screen. The original discovery evidence and blocked futures proposals
remain preserved. No futures execution or data purchase is part of this pilot.

## Fixed configuration and dates

`config/event_pilot.json` freezes a `pilot_only` environment with no evaluation periods.
The auction variants use 5/10-minute entry delays; CPI uses 15/30-minute opening formation.
The first three actual 2025 nominal 20/30-year auctions are January 8, January 22 and
February 13, all with competitive bidding closing at 13:00 America/New_York. The January
date uses the actual Carter day-of-mourning schedule change. The first three CPI releases
are January 15, February 12 and March 12, at 08:30 America/New_York. March exercises DST.
January 16 is the fixed non-event control. All four candidates use the union of these seven
dates. Dates are fixed before computing new strategy returns; missing dates remain excluded
and prevent a complete pilot, with no replacement or search for a trade-producing day.

The event evidence is in `data/event-pilot-20260911/`: official Treasury API records,
offering announcements and schedule amendment, plus official BLS release excerpts captured
through web retrieval. Direct BLS HTTP returned 403; those responses are retained separately
and are not treated as successful release downloads. Only verified calendar facts enter
signals. Neither auction yield/demand fields nor CPI values/consensus enter signals.

Use the existing checksummed 2025 SIP bars, with the original complete common five-ETF
session calendar. The pilot bypasses the five-session liquidity selector warmup, matching
the documented pilot convention; it does not establish historical selector performance.
Each variant has its own $100,000 account, TLT-only 20% targets, integer shares, original
fees, prior-minute volume limits, one-minute signal latency and scheduled flattening.
Run the four existing scenarios: base, doubled costs/borrow, three-minute delay and half
liquidity. This is 16 small pilot simulations, not a full-year strategy comparison.

## Exact signal behavior

Auction: freeze the TLT return from the open 60 minutes before competitive close A to the
last completed close before A. Require a decline of at least 10 bp. At A+5/A+10, rounded up
to a five-minute decision, enter long only if the latest completed close remains below the
reference open. Leave at the first later completed five-minute close at/above the reference,
or at A+60, whichever comes first. No re-entry. Require the necessary window through A+65
to lie before scheduled liquidation. Missing required observations prevent entry. Scheduled
liquidation always overrides. The source rule's A+60 decision is rounded up if a future
verified auction timestamp is not aligned to the regular-session five-minute grid.

CPI: only on a verified 08:30 publication date, calculate TLT's regular-session opening
return at minute 15/30 using the last completed close and today's open. Follow its sign
once if its magnitude is at least 10 bp. Exit on the minute-120 decision, or earlier common
liquidation. No prior-close gap, revised value, news text or substitute event type is used.

`event_signals.py` returns directions at decision time. The existing liquidity execution
module applies the additional one/three-minute latency; signals do not pre-apply that delay.
Exits are next-open executions subject to liquidity, not guaranteed threshold-price fills.

## Pilot acceptance and limits

Every candidate/scenario must execute at least one entry and exit, preserve account
arithmetic, trade only TLT, respect signal latency and known event dates, and flatten every
session. No-event control dates must remain flat. No-trade coverage is reported as
incomplete, not promoted or repaired through tuning. Synthetic tests separately exercise
both CPI directions, auction recovery/timeout, missing observations, early closes, DST,
future-data perturbation, and the no-trade pilot outcome. Partial-fill and exhaustion
behavior remains covered by the existing execution tests.

P&L is reported for reconciliation only. There is no profitability, Sharpe or statistical
significance gate for seven pilot dates. Historical spreads, impact and short availability
remain unverified assumptions; the pilot cannot establish economic viability. Event-window
quote evidence and a full calendar are necessary before a broader economic assessment.
2026 remains excluded from local data use. Current research knowledge and previously seen
2025 development data mean these results are not independent validation.

The prior comparison reservation was 207. Conservatively reserve four more comparisons
for this executable registration (211), although these are the same four TLT variants.
No more candidate slots, parameters or date substitutions are included.

## Run and reproduce

Use a new environment. The first execution consumes the one-shot marker before simulation.
Failures, missing dates and no-trade outcomes remain visible. Do not retry a consumed run.

```sh
uv run python -m intraday_research.agent_workflow init --env runs/tlt-event-pilot-20260911 --policy config/event_pilot.json
uv run python -m intraday_research.agent_workflow discover --env runs/tlt-event-pilot-20260911
uv run python -m intraday_research.agent_workflow register --env runs/tlt-event-pilot-20260911 --proposal data/event-pilot-20260911/pilot-proposal.json
uv run python -m intraday_research.agent_workflow run --env runs/tlt-event-pilot-20260911 --batch tlt-event-pilot
```

An exact reproduction must use a fresh directory and the frozen source snapshot, policy,
proposal and evidence, and be labelled a reproduction rather than new independent evidence.
The current implementation changes invalidate earlier discovery environments against current
source; use their archived implementation to reproduce them. Do not amend the layout
migration receipt or old source hashes to accept these behavioral changes.
