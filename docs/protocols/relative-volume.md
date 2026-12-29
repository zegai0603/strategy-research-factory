# Frozen relative-volume historical extension

Status at registration: no extension bars or performance examined. The user authorized this
bounded follow-up on 11 September 2026. It does not change the earlier failed qualification
decisions. Both existing relative-volume variants are included, not just the better performer.

## Fixed scope

Use SPY, QQQ, IWM, TLT and GLD one-minute SIP bars in four previously untested calendar blocks:

| Block | Inclusive dates | Selection rationale |
|---|---|---|
| 2018-Q4 | 2018-10-01 to 2018-12-31 | Late-2018 risk selloff |
| 2020-Q2 | 2020-04-01 to 2020-06-30 | Pandemic rebound after the already-seen March crisis |
| 2022-Q3 | 2022-07-01 to 2022-09-30 | Inflation/tightening with rally and reversal |
| 2024-Q2 | 2024-04-01 to 2024-06-30 | More recent expansion conditions |

Dates were chosen from broad known market history, not strategy returns. They are unseen by
this workspace's previous backtests, not a randomly sampled or prospectively collected test.
Inspect source manifests for overlap before registration. No 2025–2026 data may be requested.
No endpoint extensions, substitutions, new instruments or threshold changes after results.

The first five resolved common sessions in each three-month block are warm-up. History carries
across months within a block and resets between blocks. Score every later resolved session,
including flat days. This is the same previous-five-resolved-session rule on longer contiguous
blocks. No candidate-specific date exclusions. Evaluate the full registered sample once.

## Unchanged strategy and execution

Reuse `catalogue2.context_directions` for `relative_volume_selection`, parameters 1.5 and 2.0.
At minute 30 after open, opening-half-hour volume divided by its average over the previous five
resolved sessions must meet the threshold, and the opening return magnitude must be >=20 bps.
Among eligible ETFs select the highest relative volume, break ties in fixed symbol order,
follow its opening return sign, and exit at minute 150. Required opening observations must all
be present. Signal times have the existing execution latency. No overnight exposure.

Keep the $100,000 shared account, 20% per-symbol target, 95% gross target, whole shares,
previous-minute participation caps, ten-minute liquidation, fees, spread/range proxy, and the
base/double-cost-plus-borrow/three-minute-delay/half-liquidity scenarios. Exactly two variants
times four scenarios = eight new performance runs. Source hashes lock the reused code.
Earlier studies are comparison context; do not combine their returns into the new-test gates.

## Data and bounded repairs

Download complete registered regular sessions through the available read-only connector. Save
every request, response hash and error. Retry failed requests at most three times; split a
capped multi-symbol response by symbol with identical bounds. No purchases or order APIs.

Reuse the observation/availability policy from catalogue two. Unknown missing bars exclude the
whole shared date. Before any performance computation, inspect missingness and independently
requery bars and trades for up to 100 isolated missing symbol-minutes (gaps of one or two
consecutive minutes), in timestamp/symbol order. A gap is eligible for a valuation-only mark
only if an uncapped fresh bar query confirms no bar and uncapped trades are all positive
odd-lot condition I. Apply the same two-sided current/prior-minute execution mask. No future
backfills. Other gaps remain exclusions; no ad hoc price repair or performance-based repairs.
An unresolved opening mark excludes the date. Lack of adequate coverage means inconclusive.

## Decision rules and finite research budget

Keep the existing thresholds: >=60 scored common days, >=80% coverage in each block after
warm-up, >=20 active sessions, valid execution in all four scenarios, positive net P&L in all
four scenarios, maximum drawdown <=15% in each, >=3 positive blocks out of four, top five
positive days <=50% of positive profits, strongest positive block <=70% of positive block
profits, both parameter variants positive in base, and multiplicity-adjusted one-sided p<=.05.
Here a regime period is a registered three-month block; report monthly results separately.
Changing the period length changes aggregation and is explicit, not a replication of the old
monthly gate. All other numeric thresholds and the three-of-four regime requirement remain.

Use the existing within-month five-session circular bootstrap, 9,999 draws, seed 20260911,
shared across variants. Bonferroni count 42 includes the previous 40 comparisons plus these
two; also report a 153-comparison sensitivity including earlier recorded work. Show raw
p-values and descriptive intervals; neither erases human selection or unrecorded trials.

Complete all eight runs before making a decision. Passing qualifies only for a separately
registered walk-forward study. Nonpositive/fragile performance is unsuccessful; insufficient
coverage, active days or statistical evidence is inconclusive. Neither outcome permits an
automatic extension or threshold change. No forced shortlist or paper-execution build.

## Deliverables and limits

Save all attempts including failures, source/data hashes, per-run fills/equity, net and gross
attribution, drawdowns, turnover, all cost stresses, parameter stability, day/block/symbol/side
profit concentration and daily correlations. Independently reconcile saved fills to equity
and check availability/capacity/fees, and reproduce the original volume variants on the old
sample as a code-regression check (not new hypotheses). Use local reports and existing
dependencies. No browser-policy workarounds.

Costs and fills remain assumptions. Prior quote samples are measured observations on other
dates and do not validate these extension fills. Historical short availability and corporate
action adjustments remain unverified. A successful backtest cannot establish perpetual
profitability or superiority to the S&P 500. This study measures an intraday strategy, with
cash earning zero, over discontinuous windows and does not report CAGR.

Sources for the unchanged mechanism and costs are in `CATALOGUE2.md`; overfitting reference:
https://www.davidhbailey.com/dhbpapers/overfitting.pdf.
