# Nasdaq futures: registered research design, not yet a performance study

Written 2026-09-11 before inspecting NQ/MNQ price history. This is our own experiment inspired
by the Reddit MA-cross description, not a reconstruction of that author's undisclosed system.
The first step is data access and specification. No futures performance claim is made here.

## Instrument and sample

- Primary execution instrument: MNQ, $2 per Nasdaq-100 point, 0.25-point ticks ($0.50).
  NQ is a related reference tape ($20 per point); it is not an independent second hypothesis.
- Original four older robustness blocks, inclusive dates: 2020-01-01–2020-03-31,
  2021-10-01–2021-12-31, 2022-04-01–2022-06-30, 2024-01-01–2024-03-31.
  These span pandemic disruption, a late-2021 rally, tightening in 2022 and early 2024.
  They were selected for context, not observed strategy returns. Missing coverage cannot be
  repaired by substituting more profitable dates. First five complete sessions per block
  are warmup and excluded from every candidate's score.
- Request all quarterly outright contracts under NQ.FUT and MNQ.FUT for these blocks.
  Use unadjusted contract prices, UTC minute-start timestamps and instrument definitions.
  Do not splice backward-adjusted continuous prices into execution.
- Calendar roll rule: switch at the start of the CME session whose trade date is the Thursday
  eight calendar days before the expiring quarter's third Friday. Use the next quarterly
  contract thereafter. Resolve holiday exceptions from the official calendar before loading
  prices; document any amendment before performance. No volume-based retrospective roll.
- Sessions: America/New_York, respecting daylight saving. Build five-minute bars from
  08:00 through 12:00. Entry decisions at completed five-minute boundaries from 09:00 up to
  and including 11:30, except opening-range entries start 09:45. Flatten at 11:59's open.
  Only sessions with the entire specified window are scored. Partial holidays are excluded
  by the calendar before results. Report missing-data and holiday exclusions separately.
- User-authorized recency amendment: add the full calendar year 2025 as the primary
  development period and run 2025, 2024, 2022, 2021, then 2020. Each period starts with
  $100,000 and trades chronologically; older periods retain their original quarter windows.
  Hard exclusion is now 2026-01-01 onward, with January–August 2026 reserved. No NQ/MNQ
  price history has been inspected. The original registration remains preserved.

## Six variants, three mechanisms

All calculations use the selected MNQ contract; do not generate on NQ and assume MNQ fills.
Five-minute OHLC bars cover [t-5min,t), available at t. Entry/exit market orders based on them
execute at t+1 minute's open; never at the bar's close. Evaluate exits before new entries;
no reversal or re-entry at the same decision. Signals outside the entry window can exit only.

1. **MA-cross continuation, SMA length 6 or 12.** A long entry requires previous completed
   close <= its contemporaneous SMA and current completed close > its contemporaneous SMA;
   short is the symmetric crossing. Each SMA includes its corresponding close. Both SMA
   values must have full history in the current session. Take the first eligible crossing
   while flat; no slope filter. Mechanism: persistent order imbalance after the opening
   information flow. Failure: sideways whipsaw and movement too small for round-trip costs.
2. **Opening-range continuation, buffer 0 or 0.10 × ATR.** Fix the high/low of 09:30–09:45.
   Enter long when a completed close exceeds high + buffer; short below low - buffer.
   Freeze ATR at 09:45 for the buffer. Only the first breakout in each direction per day
   can enter. Mechanism: price discovery continuing beyond the first cash-market range.
   Failure: exhaustion immediately beyond the range, macro-news reversal or wide gaps.
3. **Failed opening-range reversal, penetration 0 or 0.10 × ATR.** Same fixed opening range
   and 09:45 ATR. Arm a direction on a completed close beyond the range plus penetration.
   On a strictly later completed close back inside the inclusive range, enter against the
   armed direction. Keep the first armed direction until entry or 11:30; at most one entry
   per day. Mechanism: temporary liquidity demand and failed price discovery. Failure:
   persistent trend, repeated boundary noise or adverse selection while fading information.

Shared risk rules are fixed, not another optimization axis. ATR is the simple mean of the
last 12 completed five-minute true ranges; the first bar has high-low as true range. It resets
at 08:00. Entry needs a full ATR and ATR > 0. Stop distance is max(ATR, 8 ticks), rounded up
to a tick; target is 1.5 times that distance, rounded up to a tick. Both distances freeze
at signal time and anchor to actual simulated entry fill. Stop/target checks use completed
five-minute closes, not intrabar high/low touches: exit when close passes either threshold.
Maximum holding time is 30 minutes from fill; exit at the next minute open after expiry.
These are close-based exits, not guaranteed protective-stop fills. Maximum two entries/day
for MA and breakout, one for failed breakout. Skip a signal if liquidity prevents its entry;
do not leave a stale entry pending indefinitely.

## Account and execution

- $100,000 initial simulated account, one position at a time, both directions allowed.
  Planned risk <= $100 per trade including a base round-trip fee/slippage allowance;
  contracts = floor(100 / (stop_points × 2 + round_trip_allowance)), capped at two MNQ.
  If zero, remain flat. Limit notional to account equity and reserve 25% of contract notional
  as a conservative research collateral assumption, not a historical broker margin quote.
  This unlevered research cap avoids using a prop-firm account label as available risk capital.
- After realized daily losses reach $300, no new entries. Losses may exceed a nominal risk
  budget after gaps or execution friction. Track minute marked equity and all residual positions.
- Base assumed costs: $1.25 per contract per side plus one tick adverse slippage per side.
  These are deliberately labelled assumptions, not verified broker fees or historical spreads.
  Stress: $2.50 plus two ticks/side; signal delay 3 minutes; participation cap halved.
  With sampled BBO, report actual quoted half-spread separately; do not silently recalibrate
  the base after seeing P&L. If measured spread exceeds the assumption, invalidate the cost
  adequacy gate or register an explicit pre-performance execution amendment.
- Size cap <= 1% of the prior completed one-minute contract volume, using the lesser of risk,
  account and volume limits. Integer contracts only. No inferred liquidity from NQ volume.
  If entry capacity < requested quantity, skip the entry. Exits may fill partially subject
  to the same cap, retry each subsequent observed minute and flag a day invalid if not flat.
  No same-bar limit-touch fills. No data or no volume means no fill; never invent bars.
- No broker integration is necessary. The existing stock simulator cannot correctly price
  futures by changing ticker names: contract multipliers, collateral and session conventions
  require a tested futures execution path after data access is resolved.

## Frozen screening criteria and budget

Six primary variants × four scenarios × five independent periods = 120 development simulations; six pilot runs on the
first three complete sessions of Q1 2024 are timing/accounting checks only. The pilot dates
remain part of the prespecified development block; they are not an independent test and
must not be used to tune. All started, skipped, failed and invalid attempts are retained.
No additional ticker variants, time-window grids, stop grids or news exclusions.

To justify a longer walk-forward study, require >= 200 scored common sessions, >= 90% of
scheduled post-warmup dates in each block, valid accounting/flattening in all scenarios,
positive base and every stress net P&L in primary 2025, and positive base net P&L in >= 3/4
older blocks (the original robustness requirement), drawdown <= 5%,
>= 60 active days, top five positive days <= 35% of positive-day P&L, largest positive block
<= 60% of positive-block P&L, and both variants in the family positive under base costs.
Report all six candidates, daily-return correlations, turnover, costs, gross P&L on the same
filled quantities, block results, profit concentration, and parameter stability.

Use a seeded five-session block bootstrap stratified by development block. Seed 20260911,
9,999 repetitions. Include all prior comparisons plus this environment's 18 reserved slots
in the conservative correction: minimum comparison count 189; raise it for any intervening
registered research. Require corrected one-sided p <= .05. This does not account for every
unrecorded human/AI idea or establish live profitability. No forced shortlist. Archive exact
rules if they fail; errors in implementation are fixed with original results retained.

## Exact data access requirement

Minimum for the revised study: unadjusted one-minute OHLCV and instrument definitions for
NQ.FUT and MNQ.FUT covering 2025 and the four older blocks above, including premarket and roll overlap;
source/license metadata, timestamp semantics, instrument IDs, expiry, multiplier, tick size,
calendar and a data-quality manifest. Full-day exports permit reconstruction of session
boundaries; only the frozen window enters the strategy. NQ data is descriptive reference.

Execution diagnostic: BBO-1m for both roots on 2020-02-03, 2021-11-01, 2022-05-02 and
2024-02-01, plus 2025-02-03. These five non-result-selected slices measure sampled quoted spreads only,
not queue depth, all-session spread distributions or achieved fills. A full execution study
would need contemporaneous quotes/trades across the evaluation periods; do not claim the
small sample establishes that. Document that remaining limitation with any shortlist.

Access audit: no futures files found in the project and no callable futures connector.
A locally configured DATABENTO_API_KEY was detected without printing its value. Free
metadata calls authenticated successfully for GLBX.MDP3; dataset-range availability is not
proof of complete NQ/MNQ coverage. Cost estimates are archived in runs/nasdaq-data-access/.
No billable time-series request, subscription, account creation or order was made.
Account credits and payment terms have not been verified; an estimated nonzero cost is not
assumed free merely because a key exists. Data purchase requires the user's approval.

Sources checked 2026-09-11:
- [Reddit hypothesis](https://www.reddit.com/r/algotrading/comments/1wd4gq8/comment/p9353ki/)
- [CME MNQ specifications](https://www.cmegroup.com/markets/equities/nasdaq/micro-e-mini-nasdaq-100.contractSpecs.html)
- [CME NQ specifications](https://www.cmegroup.com/markets/equities/nasdaq/e-mini-nasdaq-100.contractSpecs.html)
- [Databento access and metadata API](https://databento.com/docs/api-reference-historical/basics/authentication?historical=http&live=http)
- [Databento pricing](https://databento.com/pricing)
- [IBKR historical limits](https://interactivebrokers.github.io/tws-api/historical_limitations.html): expired-futures history older than two years is listed as unavailable; do not assume it can supply these blocks.

Recency cost amendment: free authenticated metadata estimates $4.112148571760 for the
2025 addition (one-minute bars, definitions and the one sampled quote day), and
$7.915531937035 including the four original periods. Exact requests and responses are
archived in `runs/recent-first-registration/`. This exceeds the previously proposed $5
budget; purchase remains unapproved. No billable time-series request has been made.
