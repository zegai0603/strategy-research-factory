# Noise-band intraday momentum — registered 26 October 2026

Return to the [README](../../README.md).

The rules, controls and gates are in `config/noise_band.json` and
`intraday_research/noise_band.py`. Both are committed before any return of these rules is
computed.

**What this is.** Zarattini, Aziz and Barbon published "Beat the Market: An Effective
Intraday Momentum Strategy for S&P500 ETF (SPY)" in May 2024. Each day they draw a band
around the open, as wide as the stock usually moves by that time of day. They trade only
when the price breaks out of that band, on the idea that a move larger than the usual noise
starts a trend that lasts into the close. This study takes their rules as published and
changes nothing. The question is whether the strategy held up after publication, with
realistic costs.

**Periods.** Development runs from February 2016 to May 2024, which covers the paper's own
sample. The held-out window, June 2024 to December 2025, starts after publication, so it is
out of sample for the authors as well as for us. January–September 2026 stays reserved; no
minute bars for it have been downloaded.

**What was seen before.** Earlier intraday catalogues here tested related rules on SPY and
QQQ through 2025: opening-range breakouts, and momentum from the first half hour to the
last. All failed. This rule itself has never been run.

## Rules

- **Noise.** For each minute of the day, the noise is the average absolute move from the
  open to that minute over the previous 14 sessions.
- **Band.**
  - Upper bound: the higher of today's open and yesterday's close, times one plus the
    noise.
  - Lower bound: the lower of the two, times one minus the noise.
  - Yesterday's close is reduced by any dividend going ex today.
- **Checks.** Every half hour, from 10:00 to 15:30, or to 12:30 on early-close days. The
  check uses the last completed minute's close, and orders fill at the next minute's open.
- **Entry.** At each check, the target is long when the price is above both the upper
  bound and the session's VWAP, short when it is below both the lower bound and the VWAP,
  and flat otherwise. A breakout entry therefore also needs the price on the right side of
  VWAP.
- **Exit.** The same targets act as the trailing stops.
  - A long is closed once the price is at or below the higher of the upper bound and VWAP.
  - A short is closed once the price is at or above the lower of the lower bound and VWAP.
  - A target on the other side at the same check is a reversal.
  - This state-free reading is an **interpretation**. The paper gives these stops, checked
    only on the half hour, but does not say whether the stopped side may be re-entered at
    the same check, and its code links no longer resolve. Under this reading the VWAP stop
    changes positions, as in the paper's 20 January 2022 example.
- **Close.** Everything is closed at the open of the final minute. Nothing is held
  overnight.
- **Size.** Each day the target is 2% daily volatility, using the last 14 daily returns,
  capped at 4 times equity. Whole shares, on a $100,000 account that compounds.

| Variant | Instrument |
|---|---|
| `N1-noise-band-SPY` | SPY, as in the paper |
| `N2-noise-band-QQQ` | QQQ, the same rule |

**Controls.** The rule's own trades are kept, with the same entry minute, exit minute and
shares, but each side is set by a fair coin. There are 20 seeds. This tests whether the
breakout's direction carries information.

## Costs

The earlier intraday pilot's cost model is used:

- **Commission:** $0.0035 a share, with a $0.35 minimum and 9% tax.
- **Other fees:** $0.001 a share.
- **Friction:** 2 bp a side in the base case. Stress doubles the fees and friction, and harsh
  uses 6 bp of friction.
- **Borrow:** 3% a year (6% in stress), charged as one day for each short cover.
- **Delay:** the delay scenario fills 2 minutes later, with base costs.

## Gates

1. **Development.** Gross mean daily return must beat all 20 controls.
2. **Held out, June 2024 to December 2025, stress costs.**
   - Sharpe at least 0.2 above SPY's.
   - Alpha t of at least 2.0.
   - Alpha positive in each half: June 2024 to February 2025, and March to December 2025.
3. **January–September 2026, then a paper account on the forward ledger.**

The held-out window is only 19 months. Reaching an alpha t of 2 there needs a Sharpe of
about 1.6, which is close to what the paper reports.

## Data

These inputs are hashed in the registration:

- `data/factory-2016-2025`: one-minute SIP bars, split-adjusted. A session counts only if it
  has every regular minute.
- SPY's and QQQ's dividends.
- SPY's daily bars, for the benchmark.

## Run

```sh
uv run python -m intraday_research.noise_band development --variants N1-noise-band-SPY N2-noise-band-QQQ
uv run python -m intraday_research.noise_band heldout --variants <those that passed>
```

Results go to the git-ignored `runs/noise-band/`.

## Results — development, 26 October 2026

February 2016 to May 2024: 2,098 sessions, 2,090 counted for each symbol (a counted session
has every regular minute). SPY's Sharpe over the window is 0.86.

**Both variants pass the development gate.** Each beats all 20 coin-flip controls once the
control's sizing defect is fixed (below). Before costs the rule earns about what the paper
reports. After the registered costs both lose, because each trade costs more than it earns.

### N1 — SPY

| Scenario | Total | Sharpe | Alpha a year | Alpha t | Beta | Max drawdown | Costs / gross |
|---|---:|---:|---:|---:|---:|---:|---:|
| gross | +327.6% | 1.30 | +19.5% | 4.05 | −0.068 | −19.6% | 0 |
| base | −60.0% | −0.69 | −9.0% | −1.82 | −0.061 | −66.8% | 2.07 |
| stress | −96.8% | −2.69 | −39.5% | −7.53 | −0.055 | −96.9% | 12.8 |
| harsh | −99.9% | −5.13 | −78.2% | −13.5 | −0.060 | −99.9% | (gross < 0) |
| delay | −68.1% | −0.88 | −11.7% | −2.34 | −0.067 | −71.0% | 2.71 |

It averages 0.88 trades a day, trades on 60% of days, and has average exposure of 0.68 times
equity.

| | 2016 | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 (to May) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| gross | −6.0% | −7.0% | +53.9% | +9.1% | +24.5% | +27.2% | +23.4% | +36.5% | +9.3% |
| base | −32.5% | −39.1% | +13.2% | −18.3% | +6.0% | −3.7% | +3.3% | +4.6% | −4.5% |

### N2 — QQQ

| Scenario | Total | Sharpe | Alpha a year | Alpha t | Beta | Max drawdown | Costs / gross |
|---|---:|---:|---:|---:|---:|---:|---:|
| gross | +493.2% | 1.58 | +23.2% | 5.09 | −0.054 | −19.2% | 0 |
| base | −9.4% | −0.01 | +0.6% | 0.13 | −0.050 | −43.0% | 1.07 |
| stress | −86.4% | −1.55 | −22.2% | −4.49 | −0.046 | −87.5% | 2.81 |
| harsh | −97.6% | −2.87 | −43.0% | −8.24 | −0.045 | −97.7% | 5.29 |
| delay | −24.7% | −0.17 | −1.7% | −0.36 | −0.048 | −43.0% | 1.22 |

It averages 0.85 trades a day, trades on 59% of days, and has average exposure of 0.55 times
equity.

| | 2016 | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 (to May) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| gross | −0.5% | +27.5% | +65.7% | +8.1% | +20.2% | +19.1% | +20.5% | +35.1% | +11.9% |
| base | −25.9% | −9.3% | +32.5% | −15.2% | +4.0% | −5.2% | +5.8% | +12.0% | +2.5% |

### Against the paper

The paper's figures are for May 2007 to April 2024 on IQFeed data, with $0.0035 a share
commission and $0.001 a share slippage.

| SPY | Paper | Ours, gross | Ours, base |
|---|---:|---:|---:|
| Annual return | 19.6% (IRR) | about 19% | −10% |
| Sharpe | 1.33 | 1.30 | −0.69 |
| Alpha a year | 19.6% | 19.5% | −9.0% |
| Beta | −0.07 | −0.068 | −0.061 |
| Max drawdown | 25% | 19.6% | 66.8% |

Before costs our SPY run reproduces the paper closely. The difference is the cost model.

### Control defect

The registered control gave each control its own compounding equity, but kept the rule's
fixed share counts. When a coin-flip control lost, its equity fell while its shares did not,
so its leverage grew without limit and its daily returns blew up. This was fixed as an
implementation defect, with the specification unchanged (commit 47416eb). Each control trade
now takes the rule's shares times the control's equity over the rule's equity at that
session's open. The registered output stays in `runs/noise-band/development.json`. The rerun
is in `development-fixed.json`, and every scenario in it is identical.

| | Registered controls (bp/day) | Beaten | Fixed controls (bp/day) | Beaten |
|---|---|---:|---|---:|
| N1 SPY, gross +7.32 | −54.42 to +5.71, mean −0.28 | 20/20 | −2.63 to +4.06, mean +0.84 | 20/20 |
| N2 QQQ, gross +8.88 | −472.6 to +1,962.7, mean +38.35 | 18/20 | −3.30 to +2.61, mean +0.23 | 20/20 |

### Costs

In the base scenario:

| | SPY | QQQ |
|---|---:|---:|
| Friction (2 bp a side) | 84.6% | 81.8% |
| Commission and fees | 7.2% | 10.3% |
| Borrow | 8.2% | 7.9% |
| Base costs per day | about 11.7 bp of equity | about 8.9 bp |
| Gross per day | about 5.7 bp | about 8.3 bp |

Holding the other costs fixed, the rule breaks even at about **0.8 bp a side** of friction
on SPY and about **1.9 bp** on QQQ. The registered base is 2 bp and stress is 4 bp. For scale:

- SPY's and QQQ's quoted half-spread is about half a cent, roughly 0.1–0.2 bp at their
  prices.
- The paper's slippage of $0.001 a share is about 0.03 bp.

Whether the edge survives therefore depends on what an order at a minute's open really
costs. A held-out run waits for that question to be settled.

## Cost amendment

Registered 26 October 2026, before any quote was downloaded and before any held-out run.
The rule is in `config/noise_band_costs.json`.

**Why.** The registered friction of 2 bp a side (base) and 4 bp (stress) was a general
assumption carried over from the earlier intraday pilot. Development then showed that the
rule breaks even at about 0.8 bp a side on SPY and 1.9 bp on QQQ, and the few SPY and QQQ
quotes already held had quoted half-spreads near 0.1–0.3 bp. So the cost that decides the
held-out gate is measured from real quotes, by a rule fixed now. This amendment was written
after development results were seen. Only the friction changes.

**Measurement.**

- **Fills.** Every order the rule places in development (February 2016 to May 2024), for
  SPY and QQQ, on the base-scenario equity path: the fill time (the open of the minute
  starting at the check), the side and the shares. Final-minute closes are included, and a
  reversal is one order for the difference.
- **Quotes.** These are Alpaca historical SIP quotes from 5 seconds before to 5 seconds
  after each fill, for dates up to 31 May 2024.
  - The quote used is the last valid one at or before the fill. If there is none, the first
    valid one after is used.
  - Crossed and locked quotes, and quotes with a zero price or size, are dropped.
  - Before measuring, Alpaca's documentation and the data are checked for whether the
    records are the consolidated NBBO. If they are not, the NBBO is rebuilt from each
    exchange's latest quote in the window. The record says which was used.
- **Fill price.** A buy fills the size shown at the ask, then each further block of that
  size one cent higher. A sell is the mirror image at the bid.
- **Cost.** The cost of a fill is its distance from the mid, in bp of notional. The measured
  cost per symbol is the notional-weighted mean over all fills. The median, the 90th
  percentile, the share of fills past the touch, and results by year and by check time are
  also reported.
- **Coverage.** If more than 5% of fills have no valid quote in the window, the measurement
  stops. The window is not widened.

**New friction per side, per symbol.** Base is the measured cost, stress is twice it, and
harsh is three times it. The delay scenario uses base.

**Unchanged.** Commission, other fees, borrow and their stress multiples stay as
registered. So do the rule, sizing, periods, controls and gates.

**Held-out run.** The new friction applies to the held-out run only. Development stays
reproducible as registered. The held-out guard reads `development-fixed.json`, where both
variants pass after the control fix.

## Results — held out, June 2024 to December 2025

The held-out run was made once, at the measured friction. Its receipt is dated 26 October 2026,
11:57:46 UTC for N1 and 11:57:51 UTC for N2. The guard read `development-fixed.json`. All
397 sessions were counted for both symbols. SPY's Sharpe over the window was 1.10.

An earlier attempt, a minute before, stopped at the guard. It read the whole
`heldout_guard` sentence as a file path (fixed in commit 0d38ecf). No receipt was written and
no return was computed. Its run record is kept as `heldout-run-failed-guard-path.json`.

**Neither variant passes.**

| Gate (stress) | Needed | N1 SPY | N2 QQQ |
|---|---|---:|---:|
| Sharpe | ≥ SPY's 1.10 + 0.2 = 1.30 | 0.12 | 0.43 |
| Alpha t | ≥ 2.0 | 0.28 | 0.56 |
| Alpha, June 2024 to February 2025 | > 0 | +29.6% (t 1.80) | +25.8% (t 1.63) |
| Alpha, March to December 2025 | > 0 | −18.0% (t −1.07) | −6.4% (t −0.31) |
| Passes | | no | no |

N1 SPY, friction per side 0.26 bp (base), 0.52 (stress) and 0.78 (harsh):

| Scenario | Total | Sharpe | Alpha a year | Alpha t | Beta | Max drawdown | Trades a day | Costs / gross |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| gross | +22.8% | 0.94 | +15.9% | 1.33 | −0.094 | −12.8% | 0.86 | 0 |
| base | +11.4% | 0.53 | +9.6% | 0.80 | −0.086 | −15.7% | 0.86 | 0.50 |
| stress | +1.1% | 0.12 | +3.3% | 0.28 | −0.078 | −19.1% | 0.86 | 0.95 |
| harsh | −3.5% | −0.08 | +0.3% | 0.03 | −0.077 | −20.7% | 0.86 | 1.16 |
| delay | −4.1% | −0.10 | +0.3% | 0.02 | −0.094 | −20.3% | 0.86 | 1.65 |

N2 QQQ, friction per side 0.51 bp (base), 1.02 (stress) and 1.53 (harsh):

| Scenario | Total | Sharpe | Alpha a year | Alpha t | Beta | Max drawdown | Trades a day | Costs / gross |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| gross | +36.4% | 1.28 | +21.4% | 1.67 | −0.017 | −14.0% | 0.82 | 0 |
| base | +22.3% | 0.85 | +14.3% | 1.11 | −0.012 | −17.2% | 0.82 | 0.37 |
| stress | +9.6% | 0.43 | +7.3% | 0.56 | −0.006 | −20.3% | 0.82 | 0.72 |
| harsh | +2.4% | 0.17 | +3.0% | 0.23 | −0.005 | −22.2% | 0.82 | 0.93 |
| delay | +4.1% | 0.24 | +3.9% | 0.32 | −0.003 | −18.9% | 0.82 | 0.74 |

Yearly returns, gross and base:

| | 2024 (from June) gross | 2024 base | 2025 gross | 2025 base |
|---|---:|---:|---:|---:|
| N1 SPY | +22.0% | +17.6% | +0.6% | −5.3% |
| N2 QQQ | +24.9% | +20.2% | +9.2% | +1.8% |

The monthly figures are in `runs/noise-band/heldout.json`. Both variants made most of their gain
from June 2024 to February 2025, then gave back from May to September 2025.

**Diagnostic at the originally registered friction (2, 4 and 6 bp).** This is not the gate.

| Base / stress | Total | Sharpe | Alpha t |
|---|---|---|---|
| N1 SPY | −18.6% / −54.6% | −0.79 / −3.28 | −0.87 / −4.02 |
| N2 QQQ | +0.3% / −27.7% | 0.09 / −1.13 | 0.13 / −1.43 |

At 6 bp, SPY's account had almost run out before June 2024, so its harsh row there is empty.

**Verdict.** Neither variant passes. Before costs, the rule kept a real edge after publication:
SPY's gross Sharpe was 0.94 and QQQ's 1.28, near the paper's 1.33. But it was concentrated in
2024, and alpha turned negative in March to December 2025. The base case came closest. At
the measured cost, QQQ had a Sharpe of 0.85 and an alpha t of 1.11, and SPY 0.53 and 0.80,
against a bar of 1.30 and 2.0. The gate is on stress costs, where they reached 0.43 and 0.12.
No paper account follows from this study. The held-out window is now spent.
