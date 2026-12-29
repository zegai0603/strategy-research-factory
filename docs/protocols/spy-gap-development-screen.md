# SPY gap development screen — preparation, 16 September 2026

Status: **BLOCKED — data-basis decision required before execution**. The user authorized
preparation of this protocol and resolution of data requirements. No full-year signal,
strategy P&L, new registration or simulation has been computed in this preparation.
The [completed mechanics pilot](../spy-gap-pilot-results-20260915.md) and its
[pilot-only retrospective exception](spy-gap-retrospective-pilot.md) remain unchanged.

## Fixed question and scope

Does the single unchanged SPY overnight-gap reversal rule show enough net economic
potential across 2025 to warrant further research? This is exploratory development on
previously examined data, not independent validation. No other symbol, threshold,
parameter, ML model, preferred latency, filter or second attempt is selected from results.

Load SPY only from January 1–December 31, 2025. The first five complete sessions provide
warmup: January 2, 3, 6, 7 and 8. Score January 10–December 31 (245 exchange sessions in
the current complete snapshot). Thus all three pilot dates are warmup, not scored trades;
this does not make the remaining previously examined development year independent.
No 2024 context is required for a scored gap. Carry context across months and quarters.

Use the existing previous-five-complete-session median dollar-volume selector, lagged
one session, minimum $100m. Complete shortened sessions can enter this unchanged selector,
but cannot generate a signal, nor can a session immediately following a shortened session.
Do not restart warmup monthly, bridge a missing adjacent exchange session, or treat unknown
data as zero-return evidence. Calendar holidays/weekends are not missing trading sessions.

Keep the [fixed signal](spy-gap-reversal-handoff.md): at 09:35 ET target the opposite sign
of current observed 09:30 minute open / adjacent prior-session final-minute close − 1.
Require all opening five minutes observed, an actual complete adjacent prior session,
both sessions full-length and both action statuses clear under the selected data basis.
Zero gap means cash. Target zero at 10:00; no re-entry or magnitude threshold.
Known actions exclude the ex-date and the next exchange session, matching the pilot's
both-session guard. Preserve every excluded day and its reason.

Reuse the engine unchanged: $100,000 starting account per scenario, 20% target, 95% gross
cap, integer shares, previous-minute capacity 1% (0.5% half-liquidity), SPY floor 1.2 bps
per side (2.4 doubled), 10% previous-minute range floor, existing fees/GST/borrow,
one-minute lag (three-minute stress), partial fills and emergency daily liquidation.
Run base, double costs/borrow, delay three minutes and half liquidity, once each. No
quarterly account resets. Inspect actual completion times rather than assuming 10:00 fills.

## Data readiness and unresolved choice

The scoped data-quality check uses the original SPY-minute grain and existing strict
loader, not an unrelated five-ETF common calendar. Current evidence:

| Requirement | Evidence | State |
|---|---|---|
| Annual observed bars | 96,960 rows; 250/250 complete sessions; no duplicate symbol/minute keys or null cells; manifest hash matches | Pass for structural coverage |
| Price units/revisions | Eight pilot/context endpoints corroborated raw; annual manifest still says connector adjustment unverified | Annual verification outstanding |
| Annual action history | Expanded all-types process-date query returned nine records, including four 2025 ex-dates | Retrospective evidence only |
| Information available at decisions | No announcement/as-of revision fields in the available action response | Not established |
| Quarterly spread sample | Fixed dates/times below | Planned, not retrieved |
| Historical short availability, impact and fees | Existing modeled assumptions; no verified full-year evidence | Not deployment-ready |
| Development implementation | Current policy guard explicitly permits only the three-day pilot | Must be extended/tested after authorization |

The saved pilot action request ended at process date December 31, 2025 and omitted the
December 19 ex-date processed January 30, 2026. The expanded query through March 31, 2026
recovers that record; it reads corporate-action metadata, **not 2026 market prices**.
The API's [process-date semantics and availability warning](https://docs.alpaca.markets/us/reference/corporateactions-1)
make both distinctions material. An uncapped historical response is not proof of
completeness or of when the records became available.

Returned 2025 ex-dates are March 21, June 20, September 19 and December 19. The exchange
calendar has shortened sessions July 3, November 28 and December 24. Under the existing
both-session guard these produce 14 post-warmup exclusions, leaving 231 potential signal
dates before liquidity, zero gaps or additional verified exclusions. This is a calendar
count, not a strategy-return calculation or clearance of all those dates.

**Decision needed:** either obtain contemporaneously available, dated action evidence
with adequate coverage, or explicitly authorize use of retrospective actions for this
one exploratory economic screen. The latter is the recommended lower-cost research path,
not a factual data-quality pass. Its label must be `retrospective_exploratory_development`;
positive economics would still not authorize independent-validation or trading claims.
The user's September 15 approval does not automatically authorize that extension.
Without a decision, keep the current scope guard and stop before registration/execution.

## Fixed remaining checks before any authorized run

Use January 10, April 1, July 1 and October 1: first structurally eligible post-warmup
session in each quarter, chosen from calendar metadata without new gap/P&L inspection.
Do not replace a date following a failed request or unfavorable quote or signal.

- At each date, request two-second SIP quotes starting 09:36 and 10:01 ET. Require
  nonempty, uncapped, positive noncrossed records in all eight windows. Report locked
  quotes, per-window spreads and pooled quote-update-weighted 95th-percentile half-spread.
  Keep the existing diagnostic spread criteria: p95 ≤1.2 bps and maximum ≤2.4 bps;
  do not recalibrate the costs downward. Failure/missing evidence blocks advancement.
- Corroborate the first-minute open and adjacent-session final-minute close against
  condition-eligible raw trades on those four fixed dates. Prefer explicit raw request
  provenance for the annual snapshot; endpoint sampling does not prove all annual prices
  or revision timing. A mismatch requires repair with a separate snapshot or stopping,
  never ad-hoc scaling. Freeze the verified extent and any remaining limitations.
- Freeze the complete action/exclusion records and their basis, price/quote evidence,
  annual data hashes, this protocol and the reviewed implementation in a fresh environment.
  Extend the pilot-only guard only for the separately authorized development policy;
  preserve pilot reproduction and causal context/selection across the actual annual path.
  Reuse the existing engine and tests rather than adding a new scheduler.

## Existing economic-screen criteria, not new optimization targets

Reuse the project's [development criteria](event-development-screen.md); the sibling
parameter condition is inapplicable to one fixed variant. Report each item separately:

- Reconciled signals, lagged selection/targets, fills, quantities, fees, cash and equity
  in all four scenarios; no overnight residual, accounting invalidity or data mismatch.
- At least 90% post-warmup session coverage and 90% coverage of otherwise eligible gap
  dates. In the current snapshot denominators are 245 and, conditionally on the proposed
  retrospective exclusions, 231. Unknown actions/missing context must reduce coverage,
  not quietly shrink these denominators. Show all no-trade and missing reasons separately.
- Strictly positive base and worst-scenario net P&L; at least three positive quarters.
- Largest positive quarter at most 70% of total positive-quarter P&L; five best positive
  days at most 50% of total positive-day P&L; maximum drawdown at most 15%.
- Existing monthly-stratified circular five-session block bootstrap: 9,999 repetitions,
  seed 20260910, familywise adjusted p ≤0.05 using the full reserved comparison floor.
  Include valid no-trade days in daily-return inference; never fill missing days with zero.
  Treat this as a development diagnostic, not protection against every prior adaptive choice.
- Report historical quote readiness and unresolved action/basis/short-availability
  limitations alongside the economic checks. A missing prerequisite is not an economic fail.

If an economic criterion fails on adequately observed data, do not advance or tune this
configuration from those results. A pass only supports a separately reviewed next research
decision; it does not override unverified feasibility or validate retrospective inputs.

## Budget, evidence and resumption

Current comparison floor remains **222**. Preparation is not a new simulated comparison.
If subsequently authorized, a fresh one-slot registration will conservatively reserve
**223**, with no new discovery, other-year expansion, purchases, overnight holdings,
orders or local 2026 market-price reads. Preserve all attempts and original artifacts.

- [Readiness checks and hashes](../../runs/spy-gap-development-preparation-20260916/readiness.json)
- [Runnable readiness check](../../runs/spy-gap-development-preparation-20260916/checks.py)
- [Expanded raw action response](../../data/spy-gap-development-readiness-20260916/corporate-actions.json)

Reproduce the metadata/coverage checks without simulating:

```sh
PYTHONPATH=. uv run python runs/spy-gap-development-preparation-20260916/checks.py
```

Remaining work is explicit: choose/authorize the action-data basis, finish the fixed
price/quote checks, implement and verify annual routing under that basis, freeze/register,
then run and independently audit all four scenarios. This preparation does not mark those
steps complete. The data-quality skill exposed the year-end process-date omission;
Ponytail kept the checker local and reused existing validators without changing the runner.

Preparation verification: the reproducible readiness assertions passed, as did checker
lint/format, `git diff --check`, and all 18 gap-pilot/workflow regression tests. The existing
pilot freeze still verifies. No production code, execution guard, old data or prior result
was modified. These checks verify preparation, not unperformed development execution.
