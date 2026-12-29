# Paper trading the fixed portfolio

Return to the [README](../README.md).

After the 2026 holdout, the only clean evidence left is data that has not happened yet. The
[registered fixed portfolio](protocols/fixed-portfolio-2026-holdout.md) now runs in an
Alpaca **paper** account, rebalanced once a month exactly as registered: inverse-volatility
core, 12-month trend overlay, targets set at the last session of each month and traded at
the next open. It is unlevered (50–100% of equity). Leverage is not part of the registered
rules and is not applied.

`intraday_research/paper_rebalancer.py` only ever calls `https://paper-api.alpaca.markets`;
the live trading host appears nowhere in the code. It uses the same `.env` keys as the data
downloads, which are paper keys. Bars after August 2026 are used only to set paper targets;
they are not research evidence for any earlier rule.

## Monthly routine

Run from the project root on the first trading day after a month end, before the 09:30 New
York open (21:30 Singapore time during US daylight saving, 22:30 otherwise):

```sh
uv run python -m intraday_research.paper_rebalancer plan
uv run python -m intraday_research.paper_rebalancer submit --plan runs/paper/<date>/plan.json
uv run python -m intraday_research.paper_rebalancer status
```

- `plan` downloads about 18 months of daily bars into `runs/paper/<date>/`, takes the targets
  decided at the latest completed month end, and writes `plan.json` with the netted
  whole-share orders. It sends nothing.
- `submit` sends exactly the orders in a reviewed plan as day market orders while the market
  is closed; Alpaca queues them and executes them from the open, close to the model's
  next-open fill. Market-on-open (`opg`) orders were used for the first open and 14 of 16
  expired: Alpaca's paper simulator treats them as market orders at the open and cancels
  whatever has not filled 30 seconds later
  ([Alpaca forum](https://forum.alpaca.markets/t/recently-seeing-partial-fills-on-market-opg-order-s-p500-stocks/13906)).
- `status` prints equity, positions with their weights, and the last 20 closed orders.

The first entry can happen mid-month: it buys the targets decided at the previous month end,
which is what the backtest would hold that day.

## Payouts

Payouts are gains only. Each month, `plan` takes the account's equity minus everything paid
so far; anything above the $100,000 starting capital is that month's payout, and orders are
sized on the rest. When `submit` sends the month's orders it appends the payout to
`runs/paper/payouts.json`. The paper account cannot withdraw money, so paid-out cash stays in
it uninvested and is excluded from later sizing. With a real account you would withdraw it.

Because every gain is paid out, the invested capital never grows above $100,000, and after a
loss nothing is paid until the loss is recovered. On 2017–2025 history this rule paid about
$5,700 a year, in 48 of 108 months, with the longest gap 23 months (SPY: about $14,200 a
year, 52 of 108 months, also a 23-month gap). These figures are from data already seen.

## Guards

`plan` refuses when the market is open, when the bars do not end on the session before the
next open, when the account has open orders or holds a symbol outside the 16 ETFs, or when
targets are still warming up. `submit` refuses when the plan was already submitted, when the
next open, the payout ledger or the account's positions and open orders have changed since
the plan, or when the market is open. Each order carries
the client id `fp-<open date>-<symbol>`, so Alpaca itself rejects a resend for the same open.
If a submission fails part-way, `submitted.json` records what was sent and the next `plan`
stops on the open orders.

## What is measured

The paper account's daily equity is the record; Alpaca keeps it, and `runs/paper/` (git
ignored) keeps each month's plan and order replies. Judge it against the passive core and
SPY over the same months, with the power caveat from the holdout: a few months of returns
cannot confirm an edge. Whole-share rounding leaves about 2% of the target exposure in
cash at $100,000.

## Log

| Open | Targets from | Orders | Payout | Notes |
|---|---|---:|---:|---|
| 2026-10-19 | 2026-09-30 | 16 sent, 2 filled, 14 expired | $0 | LQD 52 at $103.31 (plan $103.40), IEF 52 of 68 at $90.33 (plan $90.42); the rest were `opg` orders cancelled by the paper simulator, see the routine above |
| 2026-10-20 | 2026-09-30 | 15 sent, 15 filled (top-up, day market orders) | $0 | Buys the 14 ETFs that expired on 19 October plus 17 more IEF; LQD already on target. All filled at full size between 13:30 and 13:34 UTC for $71,766, $30 under plan prices; account fully on plan, 81.9% of $100,204 equity invested (plan 84.2% at 19 October closing prices) |
| 2026-11-05 | 2026-10-30 | 14 sent, 14 filled (8 buys, 6 sells, day market orders) | $240.94 | Ran three sessions late because the Mac was disconnected from 2 to 4 November. Equity $100,240.94 at the 4 November close, so the gains above $100,000 were set aside. All filled at full size between 14:30 and 14:36 UTC, $25 better than plan prices in total; 82.0% of $99,598 equity invested at 15:17 UTC |
