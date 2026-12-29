# Stock relationships on S&P 500 members — registered 19 October 2026

Return to the [scope](../stock-relationships-scope.md).

The rules, costs, controls and pass criteria are in `config/stock_relationships.json` and
`intraday_research/stock_relationships.py`, committed before any strategy return was
computed on these stocks. One run covers development (2017–2022) and validation
(2023–2025); nothing is changed between them. January–September 2026 stock bars are reserved
and not downloaded.

## Universe and data

- Members of the S&P 500 on each session from the fja05680/sp500 history (file hash in the
  registration), with renamed tickers mapped to the Alpaca symbol holding their bars
  (`SOURCES` in `stock_universe.py`).
- Alpaca free SIP daily bars, which start on 4 January 2016, dividend-adjusted for returns and
  split-only for share counts. 2016 is warm-up only, because every rule needs 252 sessions of
  history. A return is never computed across a missing bar or a change of symbol.
- A stock is eligible at a close when it is a member, traded that day, and is missing at most
  5% of its last 252 returns (missing returns count as zero in the factor estimate).

## Variants

| Variant | Rule |
|---|---|
| `residual-pca15` | Avellaneda–Lee residual reversion on 15 principal-component factors |
| `residual-market` | The same with one factor (the first component, close to the market) |
| `pairs-top20` | Gatev–Goetzmann–Rouwenhorst distance pairs, 20 per monthly portfolio |

**Residual rules.** Factors come from the eigenvectors of the correlation matrix of eligible
stocks' last 252 returns, as volatility-scaled portfolios. Each stock's last 60 returns are
regressed on the factor returns with an intercept; the cumulative residual is fitted as an
AR(1). Stocks whose fitted reversion takes longer than 30 sessions are skipped. The s-score is
minus the centred equilibrium level over its equilibrium standard deviation. Open long below
−1.25, short above 1.25; close a long above −0.50 and a short below 0.75. Longs share 100% of
equity equally and shorts −100%, and the book is flat unless each side has at least 10 names.

**Pairs rules.** At each month end, among members with a full 252-session history, the 20 pairs
with the smallest summed squared distance between normalized total-return prices are chosen,
skipping pairs whose daily returns correlate above 0.95 (share classes of one company). Each
pair trades until the sixth following month end: when the normalized spread exceeds two
formation standard deviations, short the higher and buy the lower, and close when the prices
cross, when either leaves the index or stops trading, or at the end. Six portfolios overlap;
each leg is 1/120 of equity, so gross exposure is at most 200%.

## Account and costs

Targets decided at a close trade at the next open in the daily factory account: $100,000,
netted orders, $0.0035 a share (minimum $0.35, plus 9% tax) and $0.001 a share other fees,
2 bp slippage base and 5 bp stress, a one-session delay scenario, and 0.5% a year borrow on
short notional. A delisted stock's final move after its last trade is not captured.

## Controls and pass criteria

Controls, 20 seeds each, are scored on validation gross returns. For the residual variants
each stock takes another stock's s-scores (a fixed random relabelling, only while it is
itself eligible), keeping turnover and position counts; for pairs, random eligible pairs
replace the closest ones.

A variant passes validation only if all hold:

1. Stress-cost Sharpe at least 0.5.
2. Stress-cost net P&L above zero.
3. Absolute correlation of daily returns with SPY at most 0.3.
4. Gross Sharpe above every one of its 20 controls.

Three variants are tested, so one pass in three has a higher false-positive rate than any
single test. A passing variant would next get a registered January–September 2026 holdout.

## Run

`uv run python -m intraday_research.stock_relationships --out runs/stock-relationships`

The module refuses to run unless this registration and its sources are committed.

## Result, run once on 19 October 2026

Run after registration commit 95484f3 (`runs/stock-relationships`, local and git-ignored;
its `sources.json` hashes match the committed sources). 728 tickers and 1,268,251 member
sessions; 0.14% of member sessions have no bar.

**Verdict: no variant passes.** Only `residual-pca15` shows a gross edge, and costs remove it.

| Validation 2023–2025 | `residual-pca15` | `residual-market` | `pairs-top20` |
|---|---:|---:|---:|
| Gross Sharpe (before costs) | 1.15 | −0.08 | −0.01 |
| Best of 20 controls, gross | 0.88 | 0.91 | 0.38 |
| Base-cost Sharpe | −1.31 | −1.13 | −0.41 |
| Stress-cost Sharpe | −2.39 | −1.55 | −0.53 |
| Base-cost return | −19.1% | −35.6% | −3.6% |
| Fees / slippage, base | $14,709 / $3,736 | $15,347 / $3,410 | $1,759 / $664 |
| Turnover | 355× | 335× | 35× |
| Correlation with SPY | 0.05 | 0.17 | 0.07 |

Development (2017–2022) gross Sharpe was 0.41, 0.35 and 0.12; every variant lost money after
base costs there too (Sharpe −1.51, −0.32 and −0.18).

`residual-pca15` is the one real signal in this project's research so far: before costs it
beat all 20 relabelled controls in validation and was nearly uncorrelated with the market.
But it turns the book over about 120 times a year, and at $100,000 its roughly 6% a year
gross return is smaller than the registered per-share and minimum fees on hundreds of small
daily orders plus slippage. The one-factor version is not market-neutral and has no edge;
distance pairs among S&P 500 stocks show no edge before costs.

Any change made now (a commission-free cost model, slower bands, larger orders) would be
chosen after seeing validation, so it could only be tested on the reserved January–September
2026 stock data, and nine months cannot confirm a Sharpe near 1.

## Lower-cost check after the run (2017–2022 only)

Before any 2026 stock bar was requested, `residual-pca15` was re-simulated on development
data only with zero commission (0.02 cents a share in regulatory fees), keeping the 2 bp and
5 bp slippage. Six versions were tried (registered bands, exits at zero, entries at ±2.0;
each deciding daily or holding positions between Fridays), so the best is flattered.

| 2017–2022 Sharpe | Gross | Base | Stress | Turnover |
|---|---:|---:|---:|---:|
| Registered bands, daily | 0.41 | −0.11 | −0.77 | 765× |
| Registered bands, weekly | 0.55 | 0.11 | −0.41 | 572× |
| Entries ±2.0, exits at zero, weekly | 0.48 | 0.26 | 0.00 | 413× |

Even the best version roughly breaks even under stress slippage, so testing it would most
likely spend the reserved January–September 2026 stock data on a rule expected to earn
about zero.
