# Strategy factory

Run all commands from the project root. Return to the [project overview](../README.md).

The factory replaces one-idea-at-a-time screening with a fixed catalogue: generate many
simple rules, keep only those that survive in-sample robustness gates, drop near-duplicates,
and combine the remainder in layers. A config's `horizon` picks the catalogue: `intraday`
(minute bars, flat by the close or held overnight) or `daily` (daily bars, decided at a
close and traded at the next open). Validation and test sessions never choose a rule or a
weight; they are reported once. No order submission, broker connection or download occurs.

```sh
uv run python -m intraday_research.strategy_factory run --out runs/factory-new
uv run python -m unittest -v tests.test_strategy_factory
```

Settings are in `config/strategy_factory.json` (first run, five ETFs),
`config/strategy_factory_2016.json` (second run, 15 ETFs over 2016–2025) and
`config/strategy_factory_daily.json` (third run, daily and weekly rules on 16 ETFs); pass
the others with `--config`. Any folder tree of `SYMBOL.parquet` minute files in the `market_data`
layout can be listed under `data`, so a longer `backtest download` snapshot can be added
without code changes. Data inside `reserved_holdout` (January–August 2026) is refused.

To download a longer split-adjusted history for more markets (needs Alpaca keys in `.env`):

```sh
uv run python -m intraday_research.backtest download --out data/factory-2016-2025 \
  --start 2016-01-01 --end 2025-12-31 --adjustment split \
  --symbols SPY,QQQ,IWM,DIA,EFA,EEM,TLT,IEF,HYG,LQD,GLD,SLV,USO,UNG,UUP,XLE
```

The daily catalogue needs two daily snapshots of the same symbols: dividend-and-split
adjusted (`--adjustment all`, total return) and split-only (`--adjustment split`, price).
The difference between them is each ETF's income, which the carry rules rank on.

```sh
uv run python -m intraday_research.backtest download --out data/daily-2016-2025 \
  --start 2016-01-01 --end 2025-12-31 --adjustment all --timeframe 1Day \
  --symbols SPY,QQQ,IWM,DIA,EFA,EEM,TLT,IEF,HYG,LQD,GLD,SLV,USO,UNG,UUP,XLE
uv run python -m intraday_research.backtest download --out data/daily-2016-2025-split \
  --start 2016-01-01 --end 2025-12-31 --adjustment split --timeframe 1Day \
  --symbols SPY,QQQ,IWM,DIA,EFA,EEM,TLT,IEF,HYG,LQD,GLD,SLV,USO,UNG,UUP,XLE
```

## Pipeline

1. **Panel.** Regular-hours minutes (09:30–16:00 New York) only. Sessions where every symbol
   has its first minute and at most `max_missing_minutes` missing (3% in the first run, 10% in
   the second); gaps carry the last close as a zero-volume mark. Bars of 5, 15 and 30
   minutes. Blocks follow the downloaded snapshots, by quarter when a snapshot is longer than
   130 sessions; a session dropped for missing minutes never splits a block. Sessions are
   split in-sample / validation / test by the configured dates.
2. **Catalogue.** 1,594 rules on five ETFs, 4,686 on 15, from 11 families: trend, z-score
   band, session-VWAP deviation, opening range, overnight gap, intraday momentum (first vs
   last half hour), RSI, channel breakout, time-of-day clock, overnight hold, and
   dollar-neutral pairs (six for five ETFs, 14 for 15). Every family is generated with both
   signs. Rules decide at a bar close; intraday rules are flat at the close.
3. **Unit-notional returns.** Each rule's daily return per $1 under three scenarios: base
   (0.5 bp slippage per side plus per-share fees on a $25,000 reference order), stress (2 bp),
   and a one-bar (five-minute) execution delay.
4. **In-sample gates.** At least 20 active days, Sharpe ≥ 0.75 in base, ≥ 0 in stress and
   delay, and positive in ≥ 60% of the in-sample blocks. Every rule also gets a deflated
   Sharpe ratio against the expected best of all trials in the catalogue, and the catalogue
   gets a CSCV probability of backtest overfitting (PBO) for "pick the in-sample best".
5. **Decorrelation.** Candidates in Sharpe order; skip any with |correlation| > 0.5 to an
   earlier pick; at most 8 per sleeve and 30 in total.
6. **Layers.** Sleeves are market × horizon (for example equity, bonds, credit, gold, energy,
   relative value × intraday, overnight). Inverse-volatility weights within each sleeve,
   inverse-volatility across sleeves, scaled to 10% annual in-sample volatility and capped at
   2× gross.
7. **Account.** One $100,000 account nets all rules per symbol each five minutes and pays the
   minimum-commission fee schedule on each actual order, slippage and 3% short borrow.
8. **Null and verdict.** The selected mix is compared with 2,000 random same-size mixes from the
   eligible pool. It advances only if validation Sharpe ≥ 0.5, validation stress P&L > 0, test
   Sharpe ≥ 0 and it beats ≥ 90% of random mixes.

## First run, 18 October 2026

Report: `runs/factory-20261018/report.html` (local, git-ignored). 573 sessions from October
2018 to December 2025: 445 in-sample, 64 validation, 64 test; six sessions were dropped for
missing data, including three March 2020 halt days.

**Verdict: does not advance.** Selection overfits, as the deflated Sharpe predicted.

| Stage | Count |
|---|---:|
| Rules generated | 1,594 |
| Enough in-sample activity | 1,466 |
| Passed in-sample gates | 63 |
| Picked after decorrelation | 13 |
| Deflated Sharpe ≥ 0.95 | 0 |

| Netted $100,000 account, base costs | In-sample | Validation | Test |
|---|---:|---:|---:|
| Sharpe | 4.30 | −0.34 | −0.20 |
| Net P&L | +$101,579 | −$1,641 | −$1,267 |
| Max drawdown | −2.9% | −2.9% | −5.3% |
| Fees + slippage | $21,713 | $4,216 | $3,932 |

Under stress costs validation loses $7,573 and test $6,680. CSCV PBO for the in-sample best
rule is 0.22. Median rule Sharpe is negative in every family except the z-score band, whose
median rule is near zero because it rarely trades; most high-turnover rules lose mainly to costs. The selected mix beats 98% of random mixes in validation only because the
random mixes are dominated by those cost-losing rules (median random Sharpe −5.5).

**One lead, not a result.** Holding GLD from close to next open carried almost all of GLD's
return: +0.44 log return overnight versus +0.08 intraday in-sample, and positive overnight in
9 of 11 blocks. "Long GLD overnight after a down day" had Sharpe 2.0 in-sample, 2.7 in
validation and 1.8 in test; the unconditional overnight hold was 1.7 / 2.7 / 3.1. That was
seen after looking at validation and test, so it is not confirmed. It overlaps with gold's
2025 rally and needs the untouched 2026 holdout, with a fixed rule registered first.

## Second run, 18 October 2026: 15 ETFs, 2016–2025

Report: `runs/factory-2016-2025/report.html` (local, git-ignored). Split-adjusted Alpaca SIP
minute bars for SPY, QQQ, IWM, DIA, EFA, EEM, TLT, IEF, HYG, LQD, GLD, SLV, USO, UNG and XLE.
UUP was downloaded but left out before the run: it trades in a median 247 of 390 regular
minutes, so almost every session would have been dropped. With 10% allowed missing minutes,
1,945 of 2,514 sessions were kept (569 dropped, mostly thin IEF days in 2017 and UNG days in
2016–2021): 1,194 in-sample (2016–2022), 373 validation (2023 to June 2024) and 378 test
(July 2024 to 2025).

The first attempt on this data let dropped sessions split the in-sample history into 41
blocks, many of one to three days, so the consistency gate could not be met (best rule 61%).
Blocks now follow the downloaded snapshots. This fix was made after seeing that attempt;
it changes only block labels, and every rule it let through failed out of sample.

**Verdict: does not advance.** Ten in-sample years make the overfitting plainer.

| Stage | Count |
|---|---:|
| Rules generated | 4,686 |
| Enough in-sample activity | 4,356 |
| In-sample Sharpe ≥ 0.75 | 20 |
| Passed all in-sample gates | 6 |
| Picked after decorrelation | 5 |
| Deflated Sharpe ≥ 0.95 | 0 |

| Netted $100,000 account, base costs | In-sample | Validation | Test |
|---|---:|---:|---:|
| Sharpe | 2.00 | −0.76 | −1.39 |
| Net P&L | +$151,172 | −$17,205 | −$31,136 |
| Max drawdown | −10.9% | −12.8% | −15.2% |
| Fees + slippage | $43,964 | $21,793 | $19,283 |

Under stress costs validation loses $31,664 and test $33,295. The five picks were an XLE
overnight hold after up days, XLE and QQQ session-VWAP rules, and SPY and USO gap rules; none
kept a positive Sharpe in both validation and test. CSCV PBO for the in-sample best rule is
0.07, but that only says the best rule tends to stay above the median rule, which loses to
costs. The mix beat 97% of random mixes in validation only because the median random mix
had Sharpe −3.9.

**The GLD lead from the first run does not hold up.** "Long GLD overnight after a down day"
had in-sample Sharpe 0.34 over 2016–2022 and was negative under stress costs. The
unconditional GLD overnight hold was 0.76 in-sample, 1.09 in validation and 2.28 in test,
which is mostly gold's 2023–2025 rally; equity overnight holds (SPY 0.05 in-sample, 0.77 and
0.94 later) show the same regime dependence. Of 4,356 eligible rules, 73 had Sharpe above
0.5 in both validation and test (52 of them gap rules); choosing among them now would be
selection on validation and test.

## Daily and weekly catalogue

The daily panel keeps sessions where every symbol has both a total-return and a price bar.
A target decided at the close of session t is held from the open of t+1 to the open of
t+2; returns are open-to-open on dividend-adjusted prices, so long positions earn and short
positions pay dividends. The delay scenario trades one session later. The account rebalances
at each open to the netted targets, lets holdings drift between opens, and pays the same
fee schedule, slippage and borrow (by calendar day) as the intraday account.

| Family | Rule | Variants |
|---|---|---|
| `tsmom` | Sign of the return over 20, 60, 120 or 250 sessions | long/short or long/flat, daily, weekly or monthly rebalance |
| `ma` | Price or a 20/50-session average against a 50/100/200-session average | long/short or long/flat, daily or weekly |
| `breakout` | Close beyond the prior 20, 55 or 120-session high or low; exit at the half-length channel | — |
| `reversal` | 2, 5 or 10-session move beyond 1, 1.5 or 2 sigma; hold 2 or 5 sessions | — |
| `turn_of_month` | Hold from 1–3 sessions before month end to the 2nd, 3rd or 5th session | — |
| `pair` | Log-ratio z-score of 14 pairs over 20 or 60 sessions, enter at 1.5 or 2 | dollar-neutral |
| `rotation` | Rank all 16 by 20/60/120/250-session return; hold the top 1, 3 or 5 | long-only or long/short, weekly or monthly |
| `carry` | Rank by trailing 250-session income; hold the top 3 or 5 | long-only or long/short, optional 120-session trend filter, monthly |

Every family has both signs. Weekly and monthly rules change position only at the last
session of the week or month. The in-sample Sharpe gate is 0.4 rather than 0.75, set before
the run, because slower rules are meant to be combined at lower individual Sharpe. The run
summary also reports a passive comparison: every symbol held long at inverse in-sample
volatility, without costs.

## Third run, 18 October 2026: daily and weekly rules on 16 ETFs

Report: `runs/factory-daily-2016-2025/report.html` (local, git-ignored). All 16 ETFs,
including UUP, which is too thin in minute bars but complete in daily bars. 2,514 sessions:
1,762 in-sample (2016–2022), 374 validation (2023 to June 2024) and 378 test (July 2024 to
2025); none dropped.

**Verdict: does not advance.** Costs are no longer the problem; selection is.

| Stage | Count |
|---|---:|
| Rules generated | 2,976 |
| Enough in-sample activity | 2,976 |
| Passed in-sample gates | 197 |
| Picked after decorrelation | 30 |
| Deflated Sharpe ≥ 0.95 | 0 |

| Netted $100,000 account, base costs | In-sample | Validation | Test |
|---|---:|---:|---:|
| Sharpe | 2.60 | 0.16 | −0.27 |
| Net P&L | +$125,686 | +$2,230 | −$5,160 |
| Max drawdown | −3.6% | −6.3% | −6.9% |
| Fees + slippage | $8,126 | $2,643 | $2,332 |
| Passive inverse-volatility basket Sharpe | 0.73 | 1.28 | 1.79 |

The 30 picks were scaled to half size by the 2× gross cap, so the account ran at about 5%
volatility. Under stress costs validation was flat (−$57) and test lost $6,897. CSCV PBO for
the in-sample best rule is 0.56: picking the in-sample winner was a coin flip out of sample.
The mix beat 74% of random same-size mixes in validation, short of the 90% check.

The median rule in every family had Sharpe near zero in all three periods, as expected when
each family is generated with both signs. The 197 candidates had median Sharpe 0.58
in-sample, 0.69 in validation and 0.45 in test, but most are long-biased and 2023–2025 rewarded
simply being long: the passive basket did better than the candidates, and better than the
combined account. Simple monthly trend portfolios built after the run as a reference (every
symbol's 250-session long/flat trend rule, inverse-volatility weighted) had Sharpe 0.67, 1.09
and 1.70, also below passive in test. None of these references was selected in advance, so
they are context, not results.

**Next:** a fixed risk-balanced core with a trend overlay was registered in
[the 2026 holdout protocol](protocols/fixed-portfolio-2026-holdout.md) before any 2026 data
was requested, and run once. It was profitable after costs but trailed the passive core, so
it did not pass.
It now runs in an Alpaca paper account, rebalanced monthly; see
[paper trading](paper-trading.md).

## Limitations

- The first run had only five ETFs and about 28 non-contiguous months of minute data. The
  second run uses ten years of Alpaca minute bars for 15 ETFs; thin ETFs (IEF, UNG) still
  cost about a fifth of the sessions, and stale zero-volume marks flatter fills in thin minutes.
- All of 2016–2025 has been looked at, and the January–August 2026 holdout was spent on the
  fixed portfolio; any further test needs data after August 2026 or paper trading.
- The daily run's validation and test periods (2023–2025) were a strong bull market across
  most of these ETFs, which flatters any long-biased rule and makes the passive basket hard
  to beat.
- Fees use the stated per-share schedule and assumed slippage, not measured historical quotes.
- Rule returns use bar closes, not quotes; the delay scenario is the only latency check.
- The first run used the configuration exactly as written. In the second, UUP was dropped and
  missing minutes raised to 10% after a data check but before the run; the block fix above
  came after an attempt.
