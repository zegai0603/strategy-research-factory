# Slow stock factors on S&P 500 members — registered 19 October 2026

The rules, costs, controls and pass criteria are in `config/stock_factors.json` and
`intraday_research/stock_factors.py`, committed before any return of these rules was
computed. One run covers development (2017–2022) and validation (2023–2025); nothing is
changed between them. January–September 2026 stock bars stay reserved and not downloaded,
for a later final check of anything that passes.

Why this study: the [stock relationships](stock-relationships.md) residual rule had a real
gross edge that costs destroyed at about 120× annual turnover. Monthly factor baskets trade
far less, so the question is whether a slow, well-documented stock premium survives costs on
the same point-in-time data.

## Universe and data

The same as the stock relationships study: point-in-time S&P 500 members (728 tickers),
Alpaca free SIP daily bars from 4 January 2016, 2016 as warm-up only. A stock is eligible at
a month-end close when it is a member, traded that day, and is missing at most 5% of its last
252 returns; at least 200 eligible stocks are required (the smoke check found 497–504).

## Rules

At the last session of each month, eligible stocks are scored from returns through that
close:

- **Momentum (12-1):** total return over the last 252 sessions, excluding the latest 21.
- **Low volatility:** minus the standard deviation of the last 252 daily returns.
- **Combined:** the average of the two percentile ranks.

| Variant | Basket |
|---|---|
| `momentum-long` | 50 highest momentum, equal weight, 100% of equity |
| `lowvol-long` | 50 lowest volatility, equal weight, 100% of equity |
| `momentum-lowvol-long` | 50 best combined rank, equal weight, 100% of equity |
| `momentum-long-short` | Long the 50 highest and short the 50 lowest momentum, 50% each side |

Baskets trade at the next open and are held without trading until the next month end; a stock
that leaves the index or stops trading mid-month is held (at its last price) until then.

**Benchmark.** Long-only variants are judged against an equal-weight basket of every eligible
member, on the same schedule, account and costs. SPY held open to open is reported for context.

## Account and costs

The daily factory account as in the stock relationships study: $100,000, netted orders,
$0.0035 a share (minimum $0.35, plus 9% tax) and $0.001 a share other fees, 2 bp slippage
base and 5 bp stress, a one-session delay scenario, and 0.5% a year borrow on short notional.

## Controls and pass criteria

Controls, 20 seeds, pick random stocks from the same eligible set at each month end and are
scored on validation gross returns (above the benchmark for long-only variants).

A long-only variant passes only if all hold: validation stress information ratio against the
benchmark at least 0.3; validation stress total return above the benchmark's; development
base information ratio above zero; and validation gross active Sharpe above every control.

The long-short variant passes only if all hold: validation stress Sharpe at least 0.5;
validation stress net P&L above zero; development base Sharpe above zero; absolute daily
correlation with SPY at most 0.3; and validation gross Sharpe above every control.

## Run

`uv run python -m intraday_research.stock_factors --out runs/stock-factors`

## Results — run 19 October 2026 (registration commit 8b6b4b9)

**No variant passes.** Costs were small this time (at most about 8× a year turnover for the long-only
baskets, under $3,500 of fees and stress slippage over three years); the rules simply have no
reliable edge over holding the members in equal weight.

Validation 2023–2025, stress costs (SPY held open to open: +86.0%, Sharpe 1.39):

| Variant | Total return | Sharpe | Max drawdown | vs benchmark | Info ratio | Controls beaten |
|---|---|---|---|---|---|---|
| Equal-weight members (benchmark) | +42.8% | 0.88 | −18.6% | — | — | — |
| `momentum-long` | +66.4% | 0.90 | −25.8% | +23.6 pts | 0.48 | 14 of 20 |
| `lowvol-long` | +19.8% | 0.59 | −9.2% | −23.1 pts | −0.55 | 4 of 20 |
| `momentum-lowvol-long` | +34.3% | 0.88 | −10.9% | −8.5 pts | −0.25 | 8 of 20 |
| `momentum-long-short` | +6.7% | 0.26 | −10.3% | — | — | 15 of 20 |

Development 2017–2022, base costs: benchmark +83.6% (Sharpe 0.62); `momentum-long` +77.9%
(0.54, information ratio 0.01); `lowvol-long` +80.7% (0.75, −0.08); `momentum-lowvol-long`
+65.3% (0.60, −0.19); `momentum-long-short` −9.3% (−0.03).

- `momentum-long` met three of four checks: it beat the benchmark by 23.6 points in validation
  with an information ratio of 0.48. But it added nothing in 2017–2022 (0.01) and its gross
  active Sharpe (0.51) was below 6 of 20 baskets of random members, so the 2023–2025 gain
  looks like the mega-cap rally rather than a momentum premium. Its daily correlation with SPY
  was 0.89.
- `lowvol-long` cut drawdowns (−9.2% in validation) but gave up 23 points of return, behind
  most random baskets.
- `momentum-long-short` had low SPY correlation (0.13) but lost money in 2017–2022 and made
  6.7% in 2023–2025 under stress costs (Sharpe 0.26).
- The one-session delay scenario changed little for any variant.

Nothing changes in the paper portfolio. The January–September 2026 stock data stays reserved.
Daily accounts and `summary.json` are in the git-ignored `runs/stock-factors/`.
