# Paper trading the stock dip rule at the close

Registered on 19 October 2026 as a 50/50 mix of stock dips and the ETF system. On 21 October
2026, before the first order under the new rules, ZK switched the account to the stock dip
rule on 100% of equity, traded at the close, accepting more risk for more return. Return to
the [README](../README.md).

## Why it changed

ZK said that in this project they will accept greater risk for higher profits. The analysis is
in the strategy catalogue's `beat-spy-options.md`. It used 2017–2025 data that earlier studies
had already seen, so these numbers are context and not a test:

| 2017–2025, base costs | Return a year | Sharpe | Max drawdown | 2022 |
|---|---:|---:|---:|---:|
| Old: 50% stocks, 50% ETF system, fills at the next open | 8.2% | 0.87 | −18% | +4% |
| **New: 100% stock dip, fills at the close** | **15.3%** | **0.90** | **−22%** | **+10%** |
| SPY | 14.9% | 0.86 | −34% | −18% |

The new version has not been shown to beat SPY on a risk-adjusted basis. Its alpha t was 1.4,
and the beat-SPY gate in the strategy catalogue's `system.md` needs 2.0. The paper account
checks the implementation and the design on new data. It does not count as evidence for the
gate. In 2023–2025 the rule made +54%, against SPY's +86%.

## Account

This is the same **separate** Alpaca paper account, which started with $100,000. Its keys are
in `.env.paper-mix` (git ignored). The fixed-portfolio paper account, its `.env` keys and
`runs/paper/` are not touched. `intraday_research/paper_mix.py` refuses to start if
`.env.paper-mix` holds the same key as `.env`, and every trading request goes to
`https://paper-api.alpaca.markets`.

## Rules (fixed from 21 October 2026)

- **The whole account runs `stock_rsi2`** as registered in the strategy catalogue.
  - **Eligible stocks:** a current S&P 500 member that closes above $5 and has traded at least
    240 of the last 252 sessions.
  - **Entry:** buy when the close is above the 200-session average and the 2-day RSI is below
    10, lowest RSI first.
  - **Sizing:** up to 10 slots of 10% of account equity each.
  - **Exit:** sell when the close is above the 5-session average, after 10 sessions, or when the
    stock is no longer eligible.
  - **Member list:** the latest row of the fja05680 membership history, refreshed weekly.
- **The ETF half is wound down.** Every ETF the mix held is sold on the first run, and no ETF is
  bought again.
- **Execution:** at 15:40 New York the runner takes each stock's latest IEX trade as that day's
  close and appends it to the daily bars up to the previous session. It then computes the
  signals and sends market orders, which fill within seconds at about 15:40. The backtest's
  base case trades at the close, so fills are about 20 minutes early.
- **Why not market-on-close.** From 21 to 23 October 2026 the runner sent market-on-close
  orders (`time_in_force: cls`). Alpaca's paper account filled only 8 of 59 in full, even 7
  shares of SPY. The rest got partial fills in the last seconds or expired at 16:00. So ETFs
  stayed held, and some buys never happened. Each order was sent and accepted on time. From
  26 October 2026 the runner sends market orders instead (ZK, 24 October 2026).

Implementation choices the backtest did not have:

- Whole shares.
- The signal uses a price from about 20 minutes before the close, not the close itself, and
  the orders fill at that time too.
- **Network.** Every GET retries a failed connection, such as a DNS lookup while the Mac's
  network wakes, for about two minutes. Order POSTs are never retried.
- **Fallback when the close is missed.** If no run falls in the 15:30–15:49 window, for example
  because the Mac was asleep, the next run while the market is shut works from that day's
  finished close. It sends day market orders that fill at the next open, which is the
  backtest's next-open variant (Sharpe 0.74 rather than 0.90 for the stock rule). Each close
  is traded once, at the close or at the next open, never both.
- The ten stocks bought at the 20 October open stay at 5% of equity until they exit; new slots
  are 10%. Their entry dates in `runs/paper-mix/entries.json` were set back to
  19 October, the signal close, so that they count their 10 sessions the way the backtest does.

## Checked before the first close order

- 14 unit tests with a fake Alpaca API cover the following:
  - the key guard
  - exits, entries and the 10% slots
  - order netting
  - closing the ETF positions
  - refusal outside 15:30–15:49 New York, or when the market is shut
  - refusal of trades not dated today
  - refusal of a submit after the cutoff
  - the next-open fallback for a missed close, including a close planned but not sent
  - no fallback within 30 minutes of the close, and none for a close already traded
  - one submission per session
  - recording how each session's orders ended, once they have all finished
- The stock rule's logic is unchanged from the version replayed against the backtest (872 of 872
  entries on 2023 – June 2024).

## Daily routine

A launchd job, `runs/paper-mix/com.zk.paper-mix.plist`, runs
`uv run python -m intraday_research.paper_mix run` from the project root under `caffeinate`
at these Singapore times:

| Time (Singapore) | Days | What it does |
|---|---|---|
| 03:40 | Tuesday – Saturday | 15:40 New York under EDT: trades at the close |
| 04:40 | Tuesday – Saturday | 15:40 New York under EST, from 2 November: trades at the close |
| 20:45 | Monday – Friday | 08:45 or 07:45 New York, before the open: fallback for a missed close |

The runner decides from Alpaca's clock, not from the schedule. Inside the close window it trades
the close. While the market is shut, and at least 30 minutes after a close that was not traded,
it trades that close at the next open. Otherwise it logs `skipped` and exits. So the run that
does not match the season's clock does nothing, and a run launchd starts on wake after a missed
time does whichever of the two is still possible. No `pmset` wake is needed. A day is lost only
if the Mac is asleep from the close window until the next open. Each run writes
`runs/paper-mix/<session>/plan.json` (close) or `plan-open.json` (fallback), sends the orders
and records `submitted.json` or `submitted-open.json`. Each run first checks earlier sessions:
once all of a session's orders have finished, it writes their final status and filled shares
to `fills.json` in that session's folder and logs how many filled, part filled or did not fill.
`runs/paper-mix/2026-10-20/` is the exception: it holds the last 50/50 orders and is named for
the open they filled at, so the runner treats the 20 October close as traded.

By hand, during 15:30–15:49 New York for the close, or while the market is shut for the
fallback:

```sh
uv run python -m intraday_research.paper_mix plan      # writes a plan, sends nothing
uv run python -m intraday_research.paper_mix submit --plan runs/paper-mix/<date>/plan.json
uv run python -m intraday_research.paper_mix status
```

**Guards.**

- `plan` refuses when:
  - the market is open outside 15:30–15:49 New York, or it is under 30 minutes after a close
  - that session's close was already planned in the same mode, or traded
  - the stock bars do not end on the previous session (close) or on the session (fallback)
  - fewer than 95% of members have a price for the session, or a held ETF has none
  - the account has open orders
  - the account holds a stock that the runner did not buy and that is not a member
- `submit` refuses when:
  - that session's close was already sent
  - the plan is no longer for the coming close or open, or the time is past 15:49 for a close
    plan
  - the positions or open orders have changed since the plan
- Order ids are `mix-<session date>-<symbol>`, so Alpaca rejects a resend.

## Review

- **Monthly:** compare return, drawdown and exposure with SPY and with the fixed-portfolio paper
  account. Also check the closing-auction fills against the plan's prices.
- **Stop and review** if the account falls 30% below its peak. The backtest's worst drawdown was
  −22% at the close and −26% at the next open.
- **At 12 months (October 2027):** compare the result with the backtest's expectations of about
  15% a year, 17% volatility and a −22% max drawdown. A year cannot confirm the edge, since the
  Sharpe standard error is about 1. It can show whether the runner trades as designed and
  whether the design breaks in new data.
