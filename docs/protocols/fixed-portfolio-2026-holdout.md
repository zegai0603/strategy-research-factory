# Fixed portfolio on the 2026 holdout — registered and run 18 October 2026

Return to the [strategy factory guide](../strategy-factory.md).

Three strategy-factory runs failed out of sample because choosing winners from thousands of
rules overfits. This protocol tests the one design the evidence still supports: a few fixed
sleeves chosen in advance, judged against a passive basket. The rules, pass criteria and
data paths are in `config/fixed_portfolio_2026.json` and were committed before any
January–August 2026 bar was requested.

## Rules

- **Universe:** SPY, QQQ, IWM, DIA, EFA, EEM, TLT, IEF, HYG, LQD, GLD, SLV, USO, UNG, UUP
  and XLE, on dividend-adjusted daily bars.
- **Core:** each ETF weighted inverse to its 60-session volatility of daily log returns,
  normalized to 100% of equity.
- **Trend overlay:** half of each ETF's core weight is always held; the other half only while
  its 250-session total return is positive (12-month time-series momentum). Exposure is
  between 50% and 100% of equity, never levered or short.
- **Timing:** targets are set at the last session of each month and traded at the next open.
- **Account:** the daily factory account: $100,000, netted orders, per-order fee schedule,
  0.5 bp slippage (2 bp stress), and a one-session delay scenario.
- **Comparisons:** the passive core alone (full inverse-volatility weights, same timing and
  costs) and SPY buy-and-hold.

The trend overlay follows Moskowitz, Ooi and Pedersen (2012) and Faber (2007); inverse
volatility is a simple risk-parity weighting. No parameter was tuned: 60 and 250 sessions and
the 50/50 split are the standard choices, fixed before the history run below. The design
was chosen after the three factory runs, whose after-the-fact references showed passive and
12-month trend portfolios doing well in 2023–2025, so 2016–2025 is not evidence for it.

## Pass criteria for 2 January – 31 August 2026

1. Base-cost Sharpe ≥ 0.
2. Net P&L > 0 under stress costs.
3. Base-cost Sharpe ≥ the passive core's.

It passes only if all three hold. The run happens once, into
`runs/fixed-portfolio-2026-holdout`; the module refuses a holdout run unless this
registration and its sources are committed and unchanged, and refuses any session after
31 August 2026.

**Power.** About 165 sessions give an annualized Sharpe standard error of roughly 1.2, so
this test can catch a broken design but cannot confirm an edge. Criterion 3 in particular
is close to a coin flip when the overlay is mostly invested, as it was in 2023–2025.

## History before registration (2016–2025, already seen)

`uv run python -m intraday_research.fixed_portfolio history --out runs/fixed-portfolio-history`

| Base costs | 2016–2022 | 2023 – June 2024 | July 2024 – 2025 |
|---|---:|---:|---:|
| Overlay Sharpe | 0.63 | 1.35 | 1.53 |
| Overlay max drawdown | −14.3% | −5.1% | −7.4% |
| Passive core Sharpe | 0.54 | 1.38 | 1.53 |
| Passive core max drawdown | −17.8% | −5.5% | −7.8% |
| SPY Sharpe | 0.70 | 2.04 | 0.99 |

The overlay ran at about 5.5–7% annual volatility. On this history it matches the passive
core on Sharpe and trims drawdowns; it does not beat SPY's return, and is not meant to.

## Holdout result, run once on 18 October 2026

Run after registration commit b7d8618, on 166 sessions from 2 January to 31 August 2026
(`runs/fixed-portfolio-2026-holdout`, local and git-ignored; its `sources.json` hashes match
the committed sources). The account had compounded from 2016, so returns below are
percentages of the equity held at the start of 2026.

**Verdict: does not pass.** Criteria 1 and 2 hold; criterion 3 fails.

| Holdout, base costs | Overlay | Passive core | SPY |
|---|---:|---:|---:|
| Sharpe | 1.87 | 1.96 | 1.47 |
| Return | +6.7% | +7.0% | +12.5% |
| Annualized volatility | 5.3% | 5.3% | 12.7% |
| Max drawdown | −2.8% | −2.7% | −8.1% |

Under stress costs the overlay still made +6.7% (Sharpe 1.87); with a one-session delay
+6.7% (1.87). Fees and slippage were about $255, because it trades once a month.

The overlay was almost fully invested all period (peak exposure 99%), so it behaved like the
passive core minus the few ETFs whose 12-month trend was negative, and those cost it a little.
That is the regime where a trend overlay is expected to lag; it is meant to pay off in long
declines, which this window did not contain. With about 165 sessions the gap of 0.09 in
Sharpe is far inside the noise. The portfolio worked as designed after costs, but this test
gives no evidence that the overlay adds value over simply holding the risk-balanced basket.
The January–August 2026 months are now spent.
