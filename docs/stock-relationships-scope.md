# Stock relationships study — scope, 19 October 2026

Return to the [README](../README.md).

Status: **registered 19 October 2026** in the
[stock relationships protocol](protocols/stock-relationships.md). The ETF strategy factory found no edge in
relationships between 16 ETFs (14 pairs, cross-asset rankings, lead-lag). The published
evidence for trading relationships is among individual stocks, where there are thousands of
links and large firms cannot trade all of them. This study tests that on S&P 500 stocks.

## Hypotheses

1. **Residual mean reversion** (main test). Each stock's daily return is explained by a few
   common factors: principal components of the S&P 500's returns over the last 252 sessions.
   When a stock's cumulative residual moves far from its recent level, bet on it returning:
   buy the stocks that fell too far relative to their factors, short those that rose too far,
   market- and factor-neutral. Source: Avellaneda and Lee (2010), who report the edge
   shrinking after the early 2000s; we test whether any of it is left after costs.
2. **Pairs trading** (comparison). Each month, match every stock to the one whose
   normalized price path was closest over the past 12 months, trade the spread when it
   widens by two standard deviations, and close it when it converges or after six months.
   Source: Gatev, Goetzmann and Rouwenhorst (2006), who also report a decline after 2000.
3. **Industry lead-lag** (optional, needs a classification). Lagged peer returns predict a
   stock's next returns, as in Hou (2007) and Cohen and Frazzini (2008). Supplier–customer
   links need paid segment data, so only industry peers are in scope.

Each is a few fixed variants, not a mass-generated catalogue, because the factory showed that
searching thousands of rules on the same data overfits.

## Data

| Need | Source | Checked 19 October |
|---|---|---|
| Who was in the S&P 500 on each date | [fja05680/sp500](https://github.com/fja05680/sp500), community list from Clenow's data, updated from Wikipedia | 728 tickers in 2016–2025; latest row 18 August 2026 |
| Daily prices, including delisted stocks | Alpaca free SIP bars, dividend-adjusted and split-only | 723 of 728 tickers have bars; SIVB, FRC, TWTR, ATVI present to their last day |
| Industry (hypothesis 3 only) | SEC EDGAR SIC codes, free | Not checked |

About 2 million daily bars; the free tier handles that in minutes. No paid data is needed
for hypotheses 1 and 2.

**Known data problems to fix before any test:**

- Five tickers have no bars under the listed symbol because they were renamed (BHGE, CCE, FI,
  JEC, WLTW). Each needs a manual mapping.
- About a dozen tickers were reused by a different company (for example STI, TE, SNDK), so
  their bars belong to the wrong firm for part of the period. Bars are kept only inside
  the membership dates, and every ticker whose bar history does not cover its membership
  is checked by hand.
- Delisting returns are missing: a stock that collapses after its last trade (SIVB) shows
  its last trade price, not the loss that followed. This is minor for S&P 500 members and is
  noted, not fixed.
- The membership list is community-maintained; the first years are less certain, which is
  why the study starts in 2016.

## Test plan

- **Universe:** stocks in the index on each date, using only information available that day.
- **Execution:** targets set from the close, traded at the next open, as in the ETF work;
  a one-session-delay scenario; per-share fees, 2 bp slippage base and 5 bp stress, and 0.5%
  a year borrow on shorts.
- **Account:** the same netted $100,000 account, gross exposure capped at 200% (100% long,
  100% short).
- **Periods:** develop on 2017–2022 (2016 is warm-up, since Alpaca bars start in 2016),
  validate on 2023–2025, then one registered holdout on
  January–September 2026. The ETF work has used January–August 2026, so that period is not
  clean for market direction, but no stock-level residual or pair has been looked at in it.
- **Pass:** validation and holdout Sharpe above 0.5 after stress costs, positive in both,
  low correlation with SPY, and better than a random-pairs or shuffled-signal control.

## Main risk

These are high-turnover strategies: residual reversion can trade a large fraction of the book
every day. The published gross edges are a few basis points a day, about the size of
realistic costs. The study is mainly a test of whether anything survives costs.

## Steps

1. Download membership history and daily bars; build and test the point-in-time universe
   and the ticker-mapping fixes.
2. Register the variants, costs and pass rules before running anything on 2023 or later.
3. Development run on 2016–2022, then a single validation run.
4. If it passes, register the 2026 holdout; if that passes, paper trade it with the existing
   paper order path, extended to short sales.
