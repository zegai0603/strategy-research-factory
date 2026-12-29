# USO EIA: 2025 development result

Status: **COMPLETE**. The unchanged configuration fails the economic screen and does
not advance. The research task completed; the strategy did not qualify.

## Result

One USO closing-continuation rule, parameter 30, was run once over the requested 2025
calendar year in four existing execution scenarios. Each scenario starts with $100,000;
the results are alternatives, not additive portfolio returns.

| Scenario | Net P&L | Account return | Fills |
| --- | ---: | ---: | ---: |
| Base | -$955.78 | -0.956% | 416 |
| Doubled costs plus borrow | -$1,819.43 | -1.819% | 415 |
| Three-minute delay | -$836.99 | -0.837% | 422 |
| Half available liquidity | -$1,144.40 | -1.144% | 655 |

Base quarterly P&L: Q1 -$185.34, Q2 -$283.13, Q3 -$250.59, Q4 -$236.72.
All quarters lost. Base maximum drawdown was 0.958%; the multiplicity-adjusted
bootstrap diagnostic p-value was 1.0. This is exploratory development, not a forward test.

The base result comprises a **-$125.10 same-fill before-cost contribution**, $488.92
in modeled fees and $341.75 in adverse-price adjustments. Removing those recorded
charges from the same quantities still leaves a loss. That attribution is not a new
frictionless simulation: different costs could change quantities and fills.

Accounting, session/event coverage, drawdown and the sampled quote gate passed.
Positive net P&L, stress robustness, quarterly consistency, concentration and the
statistical diagnostic gates failed. Historical short availability remains unverified
separately; it is not the reason for the observed economic losses. With no positive
quarters, the review's positive-quarter concentration value of 1.0 is a failure sentinel,
not a claim that one quarter supplied all profits.

## Coverage and unchanged rules

All 250 exchange sessions were downloaded; 245 were scored after five-session liquidity
warmup. Of 53 actual releases in the [official EIA archive](https://www.eia.gov/petroleum/supply/weekly/archive/),
45 meet the fixed Wednesday 10:30 rule. Holiday-shifted releases remain excluded using
the [official schedule](https://www.eia.gov/petroleum/supply/weekly/schedule.php).
There were 44 scored eligible event dates (97.78% coverage including the warmup exclusion)
and 43 active trading days. January 8 is lost to warmup; March 19 has an unavailable
formation observation and cannot signal. The detailed event files distinguish these
exclusions, liquidity selection and actual signals.

The same 10:30–10:59 formation window, 15:30 entry decision, 15:50 start of forced
liquidation, prior-five-session liquidity filter, 20% target allocation, partial fills,
fees and USO 2/4-bps cost floors were retained. No parameters or endpoints were tuned.
The runner also reproduced the archived seven-date base sanity check: -$34.07 and
41 fills. That regression check is not another economic trial. Four pilot event dates
overlap the requested year; the January 8 event is consumed by development warmup.

## Data and execution evidence

Only 102 sessions initially had every observed bar. Independent SIP trade records
explain all 552 missing minutes: 533 price-ineligible intervals and 19 with no trades.
The pre-existing availability policy resolves all 250 sessions. Carried marks have
zero usable volume and cannot supply signal observations or fills. No unknown gap was
filled, no session substituted, and original bars remain unchanged.

Eight preselected two-second quote windows cover January 8, April 2, July 2 and October 1
at 15:31 and 15:51 ET. All returned uncapped positive, noncrossed observations: 219 quotes,
including 13 locked quotes. Pooled 95th-percentile half-spread was 0.745 bps; maximum
1.293 bps, below the unchanged 2/4-bps thresholds. These brief samples do not verify
every simulated fill, executable depth, market impact, historical fees or borrow.

Failed connector requests are retained. Eight daily bar requests required two smaller
time windows; boundaries, overlap equality and counts were checked before assembly.
All 552 gap intervals ultimately returned uncapped trade evidence. No purchase or
2026 price access was needed.

## Verification and decision

The independent audit reconstructed clock-based signals and lagged liquidity selection,
then checked all **1,949 fills**: 1,908 annual-scenario fills and 41 regression fills.
Fees, borrow, adverse fills, latency, prior-minute participation and daily flattening
passed. Maximum reconstructed equity error was less than $0.000000001.
All 72 tests, Ruff lint/format checks, lockfile validation and diff checks passed.

The only library change lets the existing annual importer accept an explicit USO pool
and either connector row format, while retaining the original five-ETF default and
validation. This follows Ponytail's reuse-first approach; the simulator is unchanged.

Archive this exact configuration from advancement. Its full-year losses provide a
substantive reason not to spend further research effort on an unchanged extension.
This does not disprove every USO/EIA mechanism. A future proposal needs materially
different, source-supported reasoning, not a threshold adjustment in response to these losses.

Saved [screen review](../runs/uso-development-20260914/screen-review.json),
[scenario report](../runs/uso-development-20260914/batches/uso-eia-development/2025/report.html),
[accounting audit](../runs/uso-development-20260914/accounting-audit.json), and
[event details](../runs/uso-development-20260914/event-triggers.csv).
The frozen environment is `runs/uso-development-20260914/`; input evidence is
`data/uso-development-20260914/`. The conservative comparison floor is 220.
