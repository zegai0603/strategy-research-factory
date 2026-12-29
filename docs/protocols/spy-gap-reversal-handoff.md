# SPY overnight-gap reversal — readiness handoff

Status: research nomination only; **not executable yet**. This brief accompanies the
[completed discovery review](../discovery-review-post-uso-20260914.md), not a completed
signal implementation or pilot. No full-year test is authorized by this discovery pass.

## One fixed hypothesis

Universe: SPY only. Family: `overnight_gap_reversal`. Sole parameter: 30, meaning
exit-decision minutes after the 09:30 ET open. No magnitude threshold, fitted regression,
volatility/news filter, second instrument or sibling parameter is nominated.

On a complete, full-length XNYS session, at the 09:35 ET decision:

1. Use the observed 09:30 minute open and the immediately preceding exchange session's
   observed final-minute close. These are eligible minute-bar prices, not guaranteed
   auction prices. Verify consistent raw/comparable price units first.
2. Calculate `gap = current_open / previous_close - 1` and target `-sign(gap)`.
   Zero gap means cash. Require all opening five minutes observed; no additional direction
   confirmation or gap-size filter. Only completed bars may be consumed.
3. Set the target to zero at 10:00. Apply the existing latency and partial-fill rules:
   nominal base entry/exit starts 09:36/10:01; three-minute stress starts 09:38/10:03.
   Actual completion can be later under volume caps. Record it rather than asserting all
   exposure ends at 10:00. No re-entry; retain emergency daily forced liquidation.

Skip if the adjacent session is missing, the required prices are unobserved, either
session is shortened, or corporate-action status is unverified. Exclude distribution,
split and other price-basis-changing sessions based on verified information available
by the decision, not future revised fields. Do not interpret a dividend drop as sentiment.
Calendar adjacency includes weekends/holidays but never bridges an unexplained missing day.

The information input and decision window differ from tested prior-close reversal;
this is a sign-only, delayed adaptation of published predictive evidence, not a replication.
Keep the existing $100k account, 20% symbol target, integer shares, liquidity caps,
fees/borrow assumptions, 1.2-bps SPY adverse-fill floor and all four scenarios unchanged.
Published spreads or these sampled quotes must not lower the costs.

## Readiness before simulation

- Verify the archived bar-adjustment convention and corporate-action coverage/availability
  for January 3–8, 2025. The saved action probe does not establish ex-date completeness.
  Preserve raw data and create a separate snapshot if a corrected basis is needed.
- Implement the signal through the normal reviewed workflow. Reuse the existing execution
  model; no futures adapter, ML framework, new scheduler or overnight capability is needed.
- Test both gap directions and zero gap, prefix/future-mutation causality, observed masks,
  shortened sessions, corporate actions, weekend/holiday adjacency and missing previous
  sessions. Test the real pilot path, not just the standalone signal function.
- Build signals with context **before** restricting tradable pilot dates. January 3 supplies
  the January 6 previous close but must not trade or count as a pilot observation. Existing
  pilot code filters dates before signal construction; this integration must be handled
  explicitly and verified without changing older pilot results.
- Freeze a fresh pilot-only policy, implementation, data and exclusions. Carry forward
  comparison floor 221. Never invoke `run` on the blocked discovery nomination or mutate
  its frozen files. No development periods or 2026 prices belong in that policy.

## Initial mechanics pilot, once ready

Use only January 6, 7 and 8, 2025, with January 3 as non-trading context. Dates were chosen
by calendar before new gap-sign/P&L inspection. No substitutions to obtain better returns
or both trade directions; synthetic timing tests cover directions absent in this tiny sample.
The existing pilot bypasses liquidity-selector warmup; it cannot validate the development
selector. A later economic screen must retain the lagged five-session capacity selector.

Run base, doubled costs/borrow, three-minute delay and half-liquidity scenarios. Independently
reconcile signals, fills, cash, fees, positions, equity, latency, caps and daily flatness.
Retain no-trade days and every error. Do not use three days' P&L as an economic gate or
respond with tuning. Review mechanics and limitations before considering one separately
authorized bounded development screen. No claim of profitability or execution readiness
follows merely from a successful pilot.
