# Stock dip rule on 1998–2015 — registration, 19 October 2026

Written before any pre-2016 stock bar was downloaded. The rule is `stock_rsi2` from the
[stock dip study](stock-dip-registration.md), unchanged. Results go to
`runs/stock-dip-long/` in test4 and `stock-dip-long-results.md` here.

## Why

`stock_rsi2` passed its 2017–2025 test but did not beat SPY on the project's bar
([system.md](system.md#gate-before-paper-trading-zk-19-october-2026)). Nothing in this project
has looked at stock returns before 2016, so 1998–2015 (18 years, including 2000–02 and 2008) is
held out for this rule.

## Data

- Point-in-time S&P 500 membership: `data/sp500-membership/history-20261019.csv`.
- Daily OHLC from Yahoo Finance (via `yfinance`, split- and dividend-adjusted) for every ticker
  that was a member at any time in 1996–2015, from 1995-01-01 to 2015-12-31; tickers mapped by
  replacing `.` with `-`. SPY from the same source.
- **Known bias:** Yahoo has no history for many delisted or acquired companies. Missing members
  are simply ineligible. The coverage of members by year is reported. If fewer than 75% of
  member-sessions have bars in any year, that year is reported but the result is flagged.

## Rule, costs, execution

Exactly as registered for `stock_rsi2`: eligible = member, traded, close > $5, at least 240 of
the last 252 sessions with bars; enter at the close when close > 200-session average and 2-day
RSI < 10, lowest RSI first, up to 10 positions of 10%; exit above the 5-session average, after
10 sessions, or when no longer eligible. Commission zero; slippage 2 bp base, 5 bp stress,
10 bp harsh; next-open delay scenario.

## Pass (the beat-the-market bar), 1998-01-01 to 2015-12-31, stress costs

1. Sharpe at least 0.2 above SPY's over the same dates.
2. Alpha against SPY (daily OLS on SPY returns, Newey-West standard errors with 5 lags),
   t ≥ 2.0.
3. Alpha positive in 1998–2006 and in 2007–2015.
4. At least 5 years: met by construction.

Also reported: 20 random-pick controls as before, calendar years, drawdowns, and the same
statistics pooled with 2017–2025.
