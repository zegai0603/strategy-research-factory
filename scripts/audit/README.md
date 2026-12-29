# Backtest engine audit

Five checks for one question: did the single-stock rules fail because of a bug in the
backtest engine, rather than a lack of edge? The checks cover `stock_events.simulate`
(round 3b) and `stock_events4.simulate` (round 5). Nothing here changes a registered module
or config, or runs a held-out command. Outputs go to the git-ignored `runs/audit/`.

The first run on 25 October 2026 found no engine bug. All five checks passed.

Run each check from the repository root, in order (check 1's second step reads the first's
logs):

```sh
PYTHONPATH=. uv run python -m scripts.audit.c1_log
PYTHONPATH=. uv run python -m scripts.audit.c1_reconcile
PYTHONPATH=. uv run python -m scripts.audit.c2_c3
PYTHONPATH=. uv run python -m scripts.audit.c4_lookahead
PYTHONPATH=. uv run python -m scripts.audit.c5_data
```

`c1_reconcile` and `c5_data` make read-only Alpaca requests for raw bars and corporate
actions up to 2025. They cache the replies in `runs/audit/c1/alpaca/`, and fetch no 2026
prices because 2026 is reserved.

## 1. Trade reconciliation

**Files:** `engine_log.py`, `c1_log.py` and `c1_reconcile.py`.

`engine_log.py` runs the unchanged engines with a book that logs every entry, exit and
mark. It reads the session and fill price from the engine's own frames. `c1_log.py` reruns
round 3b H1 and round 5 P2 development, in the base and delay scenarios.
`c1_reconcile.py` imports nothing from `stock_events*`. It recomputes 20 base and 10
delay trades of each (seed 3) from Alpaca raw bars, splits and cash dividends. It also
rebuilds H1's daily base account from the trade log.

- The logged reruns reproduce the saved development results exactly. Base Sharpe is 0.2887
  for H1 and 0.0041 for P2; delay Sharpe is −0.0270 and 0.0445.
- Within 0.1 bp: fill prices against the bar files, position size (5% of equity) and
  costs, with the largest gap 0.018 bp of the position. Borrow matches within 0.002 bp,
  apart from one artefact in my own reconstruction, explained below. Every hold is exactly
  20 or 40 sessions.
- **Returns against raw prices:** these are bounded by Alpaca's cent rounding of adjusted
  prices, which is up to about 9 bp a price on cheap stocks, not by 0.1 bp. Trades with no
  later dividend or split match to 1e-11 bp. The rest are within their rounding bound:
  median 0.17–0.35 bp, largest 4.4 bp, and 0 of 60 over the bound.
- **Rebuilt account:** H1's daily account rebuilt from its trade log matches the engine on
  all 1,259 days. The largest gap is 9e-12 bp.
- **Invariants:**
  - H1 has 798 trades, every exit at 20 sessions, at most 20 positions, and no security
    re-entered while held.
  - P2 has 499 trades: 482 exit at 40 sessions, 4 are delistings and 13 are still open at
    the end.
- **Dividends:** Alpaca's corporate-actions endpoint filters by payment date, not ex-date,
  so the query runs 60 days past the exit.
- **PCRX borrow:** the 0.23 bp gap is a gap in my own reconstruction, not in the engine.
  A zero-volume halt bar (2018-02-15) was dropped from the bar file, so the engine logged
  no mark that day. It still charged borrow on the stale value.

## 2. Planted edge and random signals

**File:** `c2_c3.py`.

Round 5's universe and account, 2017–2020, with P1's weights and 20-session hold.

- **Planted edge:** long the 5 best and short the 5 worst next-20-session returns. It makes
  +182 bp a day gross, a Sharpe of 16.1. After base costs it makes +179 bp a day.
- **Stale versions:** shifted by 1 session it makes +176 bp a day, since 19 of the 20 days
  still overlap. Shifted by 20 sessions it makes −0.16 bp a day gross.
- **Random rules:** 5 seeds of about 2 signals a session with a random side.
  - Gross means are +0.27, +0.04, −1.29, −4.29 and +1.33 bp a day. The standard error is
    about 1.8 bp.
  - Controls beaten with `moved_clear`: 4, 9, 7, 1 and 16. With `stock_events3.moved`: 8, 9,
    5, 1 and 11. Both are within noise of the expected 10.

## 3. One-week reversal

**File:** `c2_c3.py`.

Each Friday, long the 20 members with the lowest 5-session return and short the 20 highest,
2.5% each, held 5 sessions. There are 80 slots, so a 4-session holiday week doesn't block
the next Friday.

- **Gross:** +4.68 bp a day, Sharpe 0.59, +48% over 2017–2020.
- **Base costs:** −8.67 bp a day, Sharpe −1.05. Costs take more than the gross return,
  since turnover is about 100× a year.

## 4. Lookahead and alignment

**File:** `c4_lookahead.py`.

The check samples 10 random development signals each from P1, P2 and H1.

- **Filing times:** all 30 filings were accepted after the previous session's 15:40
  cut-off and by the assigned session's cut-off.
- **Bars used:** the latest bar used is the session's own close.
- **Reaction z:** the engine's z equals an independent one from the stored bars and SPY.
  Beta uses sessions −120 to −1 and the deviation −60 to −1. The largest gap is 8e-14.
- **Perturbation:** every price and volume after a cut-off was replaced with noise. The
  half-spread, z, eligibility, P1's signals and the round 5 member mask are unchanged
  through the cut-off.

## 5. Data spot checks

**File:** `c5_data.py`.

- **Adjusted vs raw:** for 10 random member-sessions from each panel, the ratio of adjusted
  to raw close was divided by the same ratio on the security's last 2025 bar. The result
  matches Alpaca's splits and dividends in between, within cent rounding (−3.9 to +2.4 bp).
  One sample (NCR, renamed) has no raw bar at the end.
- **Delisted members:** for 5 of them (CALD, DST, P, WTW, CISN), positions close at the
  last close on the next session. Base charges no haircut. Stress takes 10% off longs only.

## Findings that didn't fail a check

- **Same-close decision:** the reaction uses the 16:00 close, and the trade fills at that
  same close, while filings are cut off at 15:40. This flatters the rules slightly. The
  delay scenario (next open) is the realistic version. Liquidity membership on a session
  also uses that session's closing volume.
- **Renames as delistings:** round 5 treats renames it could not join as delistings.
  WTW (Weight Watchers becoming WW in April 2019) is one. Under stress, a long held through
  one wrongly takes the 10% haircut.
- **Rounding:** Alpaca's cent rounding of adjusted prices adds noise to returns, but no
  bias.

## Not covered

- An independent re-implementation of which signals win the position slots; only the
  invariants were checked.
- Round 5's segment and chain construction, which uses later bars to link renamed
  securities.
- A daily account rebuild for P2.
- The engines of rounds 1, 2 and 4: the dip simulator, the learned ranker and peer
  breakaways.
