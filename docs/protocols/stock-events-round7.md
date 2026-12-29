# Single-stock factory round 7 — registered 27 October 2026

Return to the [README](../../README.md).

The rules, controls and gates are in `config/stock_events_round7.json` and
`intraday_research/stock_events7.py`. Both are committed before any return of these rules is
computed. Results go to `runs/stock-events-round7/`.

**Why this round.** ZK asked whether the stocks that keep rising when the S&P falls can be
picked systematically. Momentum has never been tested here as a rule on its own, only as one
input of the round 2 and round 4 learned rankers. Down-day strength is our own variant. Both
rebalance monthly, so turnover stays low, which is the lesson of every earlier round.

**What is known.**
- **Momentum.** Momentum (Jegadeesh and Titman 1993) is widely known and has been weaker since
  the 2000s. It crashes in sharp rebounds after falls, as in 2009 (Daniel and Moskowitz
  2016). The March–April 2020 rebound falls inside development.
- **Beta.** Long-only books carry market beta, so alpha against SPY matters more than return.

**Periods.** Development runs 2017–2020. The held-out years, 2021–2025, are run once, and
only for variants that pass development. January–September 2026 stays reserved; it is
downloaded only if a variant passes the held-out gates.

## Universes

- **S&P 500**, as in rounds 1–3:
  - members from the membership history, with bars by membership ticker spliced across
    renames;
  - eligible when a member with a bar, a close above $5 and bars on 240 of the last 252
    sessions (round 1's rule);
  - round 3b's identity fixes map tickers to SEC companies for filings only, so they change no
    price or member here.
- **Smaller stocks**, ranks 501–1,500 of the listed universe, as in rounds 4–6. Eligible when a
  member with a bar and a spread estimate.
- **Prices.** In both universes, prices are split- and dividend-adjusted closes. Every input
  file, and the round 1 and round 4 code these loaders come from, is hashed in the
  registration and checked on every run.

## Scores

Each score is computed at the 15:40 decision on the last session of each month, from returns
through the previous close.

- **Momentum** (M1, M2): the compounded return from the close 252 sessions before the decision
  to the close 21 sessions before. At least 220 of its 231 daily returns must be present.
- **Down-day strength** (M3, M4):
  - beta is the OLS beta of the stock's daily return on SPY's over the previous 252 sessions
    (at least 220 returns);
  - down days are the sessions among the previous 126 when SPY's close-to-close return was
    below 0;
  - the score is the mean, over down days with a stock return (at least 40), of the stock's
    return less beta times SPY's. It measures how much better the stock held up than its beta
    predicts, which takes out the plain low-beta effect.

Both universes start on 4 January 2016. Momentum's first list is on 30 December 2016.
Down-day strength needs 252 sessions for beta, so its first list is on 31 January 2017, and
M3, M4 and their controls hold cash in January 2017.

## Variants and portfolio

| Variant | Universe | Score |
|---|---|---|
| `M1-momentum-sp500` | S&P 500 | momentum |
| `M2-momentum-smaller` | ranks 501–1,500 | momentum |
| `M3-down-day-strength-sp500` | S&P 500 | down-day strength |
| `M4-down-day-strength-smaller` | ranks 501–1,500 | down-day strength |

At each rebalance a variant holds the top 10% of eligible members with a score (rounded), at
most 50, best first. That is about 50 names in the S&P and 100 in the smaller stocks, capped
at the top 50.

- **Sizing.** Each name is bought at 2% of equity, long only, at that session's close.
- **Rebalancing.** Names that leave the list are sold, and new names are bought. Names that
  stay are neither traded nor resized.
- **Search.** No parameter was searched.

The account mirrors `stock_events4.simulate`: the same marking, costs, sell fee and
delistings. It is rewritten only because that function exits by holding age, not by list.

**Controls.** 20 seeds. At each rebalance, the scores are shuffled among the eligible members
with a score. Then the same portfolio rule and account run at gross cost. This tests the
ranking, not the stock selection or the market.

## Costs and delistings

Round 5's, unchanged:
- **Slippage, each side.** The larger of 5 bp and the half-spread (base); of 10 bp and 1.5 ×
  (stress); of 20 bp and 2 × (harsh). The half-spread is Abdi and Ranaldo's (2017) estimate.
- **Sell fee.** 0.3 bp.
- **Delistings.** A position with no later bar is closed at its last close on the next
  session. Longs lose 0%, 10% or 20% of their value (base, stress, harsh).
- **Delay.** The same decisions are filled at the next open, at base cost.

## Gates

1. **Development**, 2017–2020: the gross mean daily return beats all 20 controls. A variant
   that fails stops here.
2. **Held out**, 2021–2025 at stress, once, behind `runs/stock-events-round7/heldout-receipt.json`:
   - Sharpe at least SPY's + 0.2;
   - alpha t at least 2.0 (Newey-West, 5 lags);
   - alpha positive in both halves (2021-01-04 to 2023-06-30, and 2023-07-01 to 2025-12-31).
3. **2026 check**, January–September 2026, only if a variant passes gate 2. Then a watch book
   or a paper account.

**Multiple tests.** This round adds 4 variants. With rounds 1–6 and 3b, that makes 34
variant runs, or 30 distinct rules, across the single-stock rounds. At alpha t ≥ 2, one or
two false passes among them are plausible. A pass here therefore needs the 2026 check before
any money goes in.

## Run

```sh
uv run python -m intraday_research.stock_events7 development --variants M1-momentum-sp500 M2-momentum-smaller M3-down-day-strength-sp500 M4-down-day-strength-smaller
```

The development report also gives each universe's score correlation and betas: the mean
Spearman correlation between momentum and down-day strength across eligible members at each
rebalance, and the mean beta of the down-day-strength list against all eligible members'.

## Results — development, 2017–2020

Run once (`runs/stock-events-round7/development.json`, about 80 seconds). SPY's Sharpe over the
same days is 0.85. Sharpe ratios are annualised; "t" is the Newey-West alpha t-statistic
against SPY. Turnover counts both sides, as a multiple of equity a year.

| Variant | Controls beaten | Gross bp/day (controls) | Base Sharpe (t) | Stress Sharpe (t) | Beta | Turnover a year | Names held | Passes |
|---|---|---|---|---|---|---|---|---|
| M1 momentum, S&P | 7/20 | 5.53 (4.18 to 6.58) | 0.49 (−1.49) | 0.44 (−1.75) | 1.17 | 7.3× | 49.9 | no |
| M2 momentum, smaller | 20/20 | 11.72 (4.59 to 7.97) | 0.78 (0.37) | 0.69 (0.11) | 1.35 | 8.3× | 49.8 | **yes** |
| M3 down-day strength, S&P | 10/20 | 5.63 (3.87 to 7.26) | 0.58 (−0.93) | 0.49 (−1.32) | 0.98 | 9.5× | 48.9 | no |
| M4 down-day strength, smaller | 20/20 | 10.14 (2.77 to 8.13) | 0.80 (0.43) | 0.64 (0.00) | 1.09 | 10.6× | 48.5 | **yes** |

Yearly returns at base cost:

| Variant | 2017 | 2018 | 2019 | 2020 |
|---|---|---|---|---|
| M1 | +15.0% | −12.1% | +23.0% | +15.6% |
| M2 | +33.0% | −19.3% | +47.1% | +45.8% |
| M3 | +20.4% | −3.9% | +23.3% | +4.0% |
| M4 | +12.6% | −12.8% | +28.7% | +65.9% |

**Scores and betas.** At each rebalance, the two scores' Spearman correlation across eligible
members averages 0.43 in both universes. The down-day-strength list's mean beta is 0.99 in the
S&P (all eligible members: 1.02), and 1.21 in the smaller stocks (all eligible: 1.13).

**Rule minus the mean of its controls** (gross; a check added after the run, on development
data only):

| Variant | Mean | Alpha a year (t) | Beta |
|---|---|---|---|
| M1 | 0.04 bp/day | −1.3% (−0.21) | 0.09 |
| M2 | 5.73 bp/day | 11.3% (1.04) | 0.19 |
| M3 | 0.35 bp/day | 2.4% (0.46) | −0.09 |
| M4 | 4.68 bp/day | 12.9% (1.37) | −0.07 |

**Verdict.**
- **What passes.** M2 and M4 pass development, and M1 and M3 do not. In the S&P, neither
  score ranks better than chance.
- **The smaller stocks.** In the smaller stocks both scores beat every control. The lead is
  not market beta: the excess over the controls has a beta of 0.19 for M2 and −0.07 for M4.
- **But the evidence is weak.**
  - In four years, the excess has an alpha t of only 1.0–1.4.
  - Against SPY, both books carry beta above 1, and their stress Sharpe is below SPY's, with
    an alpha t near 0.
  - Much of M4's return is from 2020.
  - The held-out gate asks for a stress Sharpe at least SPY's + 0.2 and an alpha t of at least
    2. Neither passer meets it in development.
- **Next step.** Under the protocol, M2 and M4 may each run once on 2021–2025. They are not run
  without the coordinator's go-ahead.

## Results — held out, 2021–2025

Run once for M2 and M4, exactly as registered, on 27 October 2026. Each receipt was written
before that variant's run (`runs/stock-events-round7/heldout-receipt.json`; results in
`heldout.json`). SPY's Sharpe over the same days is 0.87.

**Registered gates, at stress cost.** Both fail every gate.

| Variant | Stress Sharpe (needs ≥ 1.07) | Alpha a year (t, needs ≥ 2) | Alpha, 2021 to Jun 2023 | Alpha, Jul 2023 to 2025 | Passes |
|---|---|---|---|---|---|
| M2 momentum, smaller | 0.39 | −7.1% (−0.52) | −3.1% | −14.7% | no |
| M4 down-day strength, smaller | −0.02 | −19.5% (−1.81) | −26.1% | −13.7% | no |

| Variant | Base Sharpe (t) | Harsh Sharpe (t) | Beta | Turnover a year | Names held | Max drawdown (stress) |
|---|---|---|---|---|---|---|
| M2 | 0.46 (−0.31) | 0.31 (−0.75) | 1.52 | 8.1× | 49.8 | −48.2% |
| M4 | 0.10 (−1.43) | −0.16 (−2.20) | 1.25 | 10.8× | 49.6 | −66.2% |

Yearly returns at base cost:

| Variant | 2021 | 2022 | 2023 | 2024 | 2025 |
|---|---|---|---|---|---|
| M2 | −0.6% | +1.6% | +15.1% | +26.3% | +14.8% |
| M4 | −11.8% | −33.0% | +7.2% | +17.7% | +21.4% |

**Diagnostic, not a gate.** This is each rule's gross return minus the mean of its 20
shuffled-score controls, regressed on SPY. It needs the controls on 2021–2025, which the
registered held-out run does not compute. So they were run once, after the gated run, for
this diagnostic only (`heldout-diagnostic.json`).

| Variant | Controls beaten (gross) | Excess, bp a day | Alpha a year (t) | Beta | First half alpha | Second half alpha |
|---|---|---|---|---|---|---|
| M2 | 20/20 | 4.96 | 6.4% (0.55) | 0.41 | 8.1% | 0.5% |
| M4 | 5/20 | −0.94 | −4.6% (−0.51) | 0.15 | −13.8% | 3.3% |

**Verdict.**
- **The gate.** Neither variant passes, so nothing goes to 2026 and no 2026 data is downloaded.
- **Down-day strength (M4).** It does not survive. It lost to most of its controls, and lost a
  third of its value in 2022.
- **Momentum (M2).** It still ranks better than the controls. But the excess, about 5 bp a day,
  is not significant (t 0.55), and part of it is extra beta (0.41). The book's beta of 1.5 then
  turns a weak ranking edge into a negative alpha against SPY.
- **Overall.** With 34 variant runs (30 distinct rules) across the single-stock rounds, nothing has passed the
  held-out gates.
