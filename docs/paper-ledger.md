# Paper ledger

Return to the [README](../README.md).

Alpaca allows three paper accounts per login and two are in use (the fixed portfolio and the
stock dip mix), so new strategies are forward-tested in a self-run ledger instead. Each
**book** is a virtual account with its own cash, positions, fills and daily equity. The ledger
only reads Alpaca's data host; it has no way to send, change or cancel an order.

Code: `intraday_research/paper_ledger.py` (engine) and `intraday_research/ledger_books.py`
(the registered books). Records: `runs/ledger/<book>/` (git ignored).

## How a day works

1. **Plan, 15:42 New York.** Every book is first brought up to the previous close. It then
   decides from adjusted daily bars up to the previous session plus each stock's latest IEX
   trade as today's close, the same inputs `paper_mix` uses. Its whole-share orders go to
   `<book>/<session>/plan.json` with the time and a hash of the book's code. A plan is never
   rewritten, and a plan made after 15:50 is refused when it is filled.
2. **Fill, after the close.** Once the session's bars are final (30 minutes after the close),
   planned orders fill at the official daily close plus the book's slippage (2 bp a side for
   the books below). Each fill is written to `<book>/<session>/fill.json`.
3. **Missed close.** If no run falls in the window, the next run while the market is shut
   plans from the finished close, and those orders fill at the next session's official open,
   as in `paper_mix`.
4. **Marks.** Each session appends one row to `<book>/equity.csv`: cash, long and short
   value, equity, equity at stress slippage (5 bp a side on all traded notional), dividends,
   borrow, traded notional and the number of positions.

Positions are carried as split-adjusted value, so a split needs no handling. Dividends are paid
to cash for holders at the previous close and charged to shorts. Short positions pay borrow
(0.5% a year by default) by calendar day. Paper accounts at Alpaca are not paid dividends, so
a book's equity will run slightly ahead of an Alpaca copy over time; the `dividends` column
shows by how much.

## Books

| Book | What it does | How it is judged |
|---|---|---|
| `stock_rsi2_copy` | A copy of the paper-mix account, seeded from its positions and cash at the 23 October 2026 close, and re-seeded at the 28 October 2026 close (see below) | Over 20 sessions its plans match the account's (same symbols and sides) whenever both trade, and its fills are within 5 bp of the account's closing-auction fills on average. It checks the ledger, not the strategy. |
| `spy_hold` | All equity in SPY from its first close | Benchmark only |

A new book is added to `BOOKS` with its pass rule and registration date **before** it starts,
then started with `start` (or `seed` for an account copy). The dashboard lists every registered
book and how many are running, so a winner is never picked from the batch after the fact.

The Ledger books panel also shows `noise_band_x3_watch`, which is not run by this ledger: an
intraday, no-order watch of noise-band round 2's X3 with its own registration
(`config/noise_band_x3_watch.json`), code (`intraday_research/noise_band_watch.py`) and book
(`runs/ledger/noise_band_x3_watch/equity.csv`), booked by the hourly dashboard job. See
[noise-band round 2](protocols/noise-band-round2.md#x3-watch-book--registered-27-october-2026).

**Reset, 28 October 2026.** Until e7fee73, every 15:42 close plan crashed on a pending
next-open plan, so the copy traded at the next open on 26 and 27 October. The account itself
had close orders expire on 21–23 October and sold its stale ADM exit only on 28 October. So the
two books had drifted apart. After the first clean close for both, on 28 October,
`stock_rsi2_copy` was re-seeded from the account's positions, cash and entry dates at that
close. Its pass rule counts from the reset. The earlier history is kept, unchanged, in
`runs/ledger/stock_rsi2_copy/before-reset-20261028/`, and `resets.json` in the book's folder
records the reset.

`stock_rsi2_copy` is compared with the paper-mix account on every run: `<book>/compare.csv`
lines up each session's orders (symbol, side, quantity) and the ledger's official close
against the account's average fill price, in basis points.

## Commands

```sh
uv run python -m intraday_research.paper_ledger seed --book stock_rsi2_copy   # copy paper-mix
uv run python -m intraday_research.paper_ledger start --book spy_hold --session 2026-10-23
uv run python -m intraday_research.paper_ledger run      # advance, compare, plan if in window
uv run python -m intraday_research.paper_ledger status   # return, stress return, drawdown
uv run python -m unittest -v tests.test_paper_ledger
```

`seed` reads the paper-mix account with GET requests only, while the market is shut and the
account has no open orders.

## Schedule

A launchd agent, separate from `com.zk.paper-mix`, runs `run` at these Singapore times:

| Time (Singapore) | Days | What it does |
|---|---|---|
| 03:42 | Tuesday – Saturday | 15:42 New York under EDT: plan the close |
| 04:42 | Tuesday – Saturday | 15:42 New York under EST, from 2 November: plan the close |
| 05:40 | Tuesday – Saturday | After the close: fill and mark the day |
| 20:50 | Monday – Friday | Before the New York open: fill anything left; plan a missed close |

A run that has nothing to do only logs it. Install it with:

```sh
cp runs/ledger/com.zk.paper-ledger.plist ~/Library/LaunchAgents/
launchctl load ~/Library/LaunchAgents/com.zk.paper-ledger.plist
```

Each run appends one line to `runs/ledger/run.log`. To stop it,
`launchctl unload ~/Library/LaunchAgents/com.zk.paper-ledger.plist`.

## Limits

- Fills use the official daily close or open. Real closing-auction fills can differ by a few
  basis points; the copy book measures that against the paper-mix account.
- Whole shares, no partial fills, no rejected orders, no halts beyond a missing bar.
- Today's open, high, low and volume in a close plan are IEX-only, not the consolidated tape.
  A book that uses them must say so in its registration, and its backtest must use the same.
