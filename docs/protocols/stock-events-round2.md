# Single-stock factory round 2 — registered 24 October 2026

Return to the [README](../../README.md).

The rules, controls and gates are in `config/stock_events_round2.json` and
`intraday_research/stock_events2.py`. Both are committed before any return of these rules is
computed. Everything not described here is as in [round 1](stock-events.md): the universe of
point-in-time S&P 500 members, the 16 [stock groups](stock-groups.md), the close decision, the
account, costs, statistics and gates.

**Periods.** Development runs 2017–2020, with 2016 as warm-up only. The learned ranker's
development years are 2018–2020, because 2017 has too little earlier data to train on. The
held-out years are 2021–2025, run once and only for variants that pass development.
January–September 2026 stays reserved.

**What round 1 changes.** None of round 1's seven variants passed. Its one steady pattern was
the short leg of the group breakaways. No variant here reuses that rule or its thresholds,
but the learned ranker can find the pattern itself from earlier years. The held-out years are
the clean test of anything that passes.

## Variants

Five variants are registered and no others will be added to this round.

### D. Short-sale pressure (FINRA daily short-sale volume)

FINRA publishes each day's short-sale volume and total volume by symbol for trades reported
off-exchange. This is volume sold short that day, not short interest. A large part of it is
dealers selling short to fill customer buy orders.

- The **short ratio** is short-sale volume over total volume, summed over FINRA's facility
  files.
- A session's **abnormal ratio** is its short ratio less the mean of the 60 sessions before
  it, in their standard deviations.
- **Pressure** p at a close decision is the mean abnormal ratio of the previous 5 sessions. The
  day's own file appears only in the evening, so it is not used.

| Variant | Rule |
|---|---|
| `D1-short-pressure` | At the close, short every eligible member with p ≥ 2 and buy every one with p ≤ −2, largest \|p\| first |
| `D2-quiet-dip-shorts` | Round 1's plain `stock_rsi2`, skipping dips with p ≥ 1 (short sellers leaning on the dip) |

**Controls.** For D1, p is shuffled among eligible members on each session, then the same rule
is applied. D2 uses round 1's control: the same number of dips is skipped at random. D2 also
has round 1's extra held-out gate: it must beat the plain rule with t ≥ 2.

### E. Group capitulation

- A group's daily return m is the mean of its active members, when at least 5 are active.
- Its **z** is the sum of the last 3 values of m, over the standard deviation of m in the 60
  sessions ending 3 sessions earlier, times √3.
- **Breadth** is the share of active members down over the 3 sessions.
- An **event** is z ≤ −2.5 with breadth ≥ 0.8, when the group had no event in the previous 5
  sessions.

| Variant | Bought at the close of an event, long only |
|---|---|
| `E1-capitulation-group` | Every active member, the largest 3-session fall first |
| `E2-capitulation-laggards` | The 5 members furthest below the group's 3-session mean |

**Control.** For each group and year, the same number of events is placed on random sessions
of that year. 20 seeds.

### M. One learned ranker

`M1-learned-ranker` predicts each eligible member's return over the next 5 sessions, relative
to the other eligible members. It uses 23 inputs, each ranked across members every session:

- past returns over 1, 5, 20 and 60 sessions, and 120-session momentum without the last 20
- the overnight gap, the day's range and its 5-session average
- volatility over 20 and 60 sessions, distance from the 200-session average, RSI(2), and beta
  to SPY over 120 sessions
- the previous session's volume against its 50-session median, and 60-session dollar volume
- 1- and 5-session returns against the stock's group
- news over 2 and 20 sessions, 8-Ks over 5 sessions, and a results 8-K in the last 5 sessions
- short-sale pressure and the previous session's short ratio

The model is a gradient-boosted tree regressor with fixed settings and no tuning: 300 trees of
depth 3, learning rate 0.05, at least 1,000 rows a leaf, L2 penalty 1. Before each calendar
year it is refit on every 5th session since the first session with all inputs, using only
targets that end before that year.

Each session, the 10 members with the highest prediction are bought and the 10 with the lowest
are shorted.

**Control.** The same refits are run with the target shuffled among members within each
training session. 20 seeds.

## Positions, costs and gates

Each entry takes 5% of equity, at most 20 positions are open, and each is held 5 sessions. A
stock already held is not entered again. Costs, the delay scenario and the gates are round 1's.

1. **Development.** Gross mean daily return must beat all 20 of the variant's controls.
2. **Held out, 2021–2025, stress costs.** Sharpe at least 0.2 above SPY's, alpha t of at least
   2.0, and alpha positive in each half. D2 must also beat the plain rule with t ≥ 2.
3. **January–September 2026, then the forward ledger.**

With 5 variants here and 7 in round 1, about one false pass at t ≥ 2 is plausible by chance.

## Data

The short-sale figures come from FINRA's daily files, downloaded once into
`data/finra-short-2015-2025b` with a manifest (`intraday_research/short_volume.py`). Before
August 2018 FINRA has no combined file, so the FNSQ, FNYX, FORF and FNQC files are summed
throughout. Symbols are matched to members by the symbol in use that day, as for news.

**Correction before any D or M result.** The first download (`data/finra-short-2015-2025`)
kept only the dated symbols in the news table, which missed 12 companies renamed in 2016–2019:
BKNG (PCLN), CBRE (CBG), CPRI (KORS), JEF (LUK), KDP (DPS), TPR (COH), WELL (HCN), SPGI (MHFI),
IQV (Q), LHX (HRS), ARNC (AA, until the Alcoa split) and UAA. Those companies had no figure
before their switch, about 1.9% of 2016 member-days, 1.4% of 2017 and 0.5% of 2018. Under
Armour was worse than a gap: the membership file names class A UAA and class C UA throughout,
while FINRA listed class A as UA and class C as UA/C until 6 December 2016, so UA took class
A's figures for about 166 sessions. Each switch date was found in FINRA's own files, where
the old symbol's last session is the one before the new symbol's first and the volumes join.
The dated table now covers these companies for news and FINRA alike
(`event_flags.NEWS_SYMBOLS`, `short_volume.FINRA_SYMBOLS`), and the figures come from a new
download, `data/finra-short-2015-2025b`. News had the same gap, so round 1's news counts had
no articles for these companies before their switch (filings match by CIK and were not
affected); round 1's results are not rerun. CCEP is listed beside CCE from 4 January to 27 May 2016, the same company under its
later name, with no FINRA or news rows; this falls in the warm-up year and is left as is.

D1, D2 and M1 run only after the coverage report below is published. A year whose share of
member-days with a FINRA figure falls below half of its 2021–2025 median is left out. News and
filing years follow round 1's rule.

## Short-sale coverage

Snapshot `data/finra-short-2015-2025b`, manifest sha256
`dd231ca3ae1b1f7776f08c94e858924e1829fa1f3d18bd915fe60f8c1d653fa6`, 4,257,295 rows,
2015-06-01 to 2025-12-31, 2,664 sessions.

| Year | Member-days | Share with a figure | Median short ratio | FINRA volume over bar volume |
|---|---|---|---|---|
| 2016 | 127,356 | 0.9992 | 0.456 | 0.234 |
| 2017 | 126,995 | 1.0000 | 0.432 | 0.220 |
| 2018 | 126,917 | 1.0000 | 0.414 | 0.203 |
| 2019 | 127,260 | 0.9999 | 0.433 | 0.209 |
| 2020 | 127,767 | 0.9999 | 0.441 | 0.223 |
| 2021 | 127,260 | 0.9999 | 0.438 | 0.216 |
| 2022 | 126,437 | 0.9999 | 0.485 | 0.234 |
| 2023 | 125,750 | 0.9999 | 0.502 | 0.285 |
| 2024 | 126,757 | 0.9999 | 0.491 | 0.312 |
| 2025 | 125,752 | 0.9999 | 0.520 | 0.355 |

The FNQC file is absent on every session from June 2015 to July 2018 (798 files) and has no
rows for members until March 2019; no FNSQ, FNYX or FORF file is missing. FINRA's share of
volume rises from about a fifth to a third since 2022, as off-exchange trading grew. The
renamed companies and both Under Armour classes have a figure on every member-day with a bar.
Every year clears the coverage rule, so no year is left out.

## Run

```sh
uv run python -m intraday_research.stock_events2 development --variants E1-capitulation-group E2-capitulation-laggards
uv run python -m intraday_research.stock_events2 development --variants D1-short-pressure D2-quiet-dip-shorts M1-learned-ranker
uv run python -m intraday_research.stock_events2 heldout --variants <those that passed>
```

Results go to the git-ignored `runs/stock-events-round2/`.

## Development results

Run on 24 October 2026: the E variants after registration commit 5c7e346, and D1, D2 and
M1 after the coverage commit 88d90bf. Gross figures are mean daily returns; Sharpe and
alpha are at base costs.

| Variant | Gross bp/day | Controls' range | Controls beaten | Sharpe | Alpha t | Beta | Turnover a year | Entries | Result |
|---|---|---|---|---|---|---|---|---|---|
| `E1-capitulation-group` | −2.57 | −3.19 to +11.76 | 1 of 20 | −0.39 | −2.00 | 0.54 | 20.0× | 2,250 | fails |
| `E2-capitulation-laggards` | −1.85 | −1.33 to +7.81 | 0 of 20 | −0.26 | −1.69 | 0.59 | 12.8× | 865 | fails |
| `D1-short-pressure` | +0.13 | −1.76 to +2.69 | 7 of 20 | −0.06 | 0.55 | −0.15 | 32.7× | 3,108 | fails |
| `D2-quiet-dip-shorts` | +6.80 | +5.93 to +7.23 | 14 of 20 | 0.88 | 0.87 | 0.57 | – | 2,228 | fails |
| `M1-learned-ranker` (2018–2020) | +0.81 | −5.59 to +2.85 | 13 of 20 | −0.03 | −0.02 | −0.01 | 101× | 15,120 | fails |

Base yearly returns were 2017 +2.7%, 2018 −13.5%, 2019 −8.1% and 2020 −12.8% for E1, and
+2.4%, −9.5%, +2.0% and −19.4% for E2. SPY's Sharpe over 2017–2020 was 0.85. Filled at the
next open instead, the Sharpe was −0.11 for E1 and −0.01 for E2, so group sell-offs kept
falling into the next session more often than they bounced. Neither variant goes on to the
held-out years.

Base yearly returns were 2017 +1.9%, 2018 +0.1%, 2019 −8.9% and 2020 +4.4% for D1; +20.1%,
−6.8%, +15.3% and +32.1% for D2; and 2018 +1.0%, 2019 +1.6% and 2020 −6.7% for M1, whose SPY
Sharpe over its window was 0.70. Short-sale pressure carried no usable signal at the close:
D1's gross return sat inside its shuffled controls. Skipping dips with high pressure lifted
D2's base Sharpe from the plain rule's 0.81 to 0.88, but skipping the same number of dips at
random did about as well, so the skip is not the reason. The learned ranker's long-short book
earned 0.81 bp a day before costs, inside the range of the same model trained on shuffled
targets, and lost money at base costs on about 101 times turnover a year.

None of round 2's five variants passed development, so nothing runs on the held-out years.
Across rounds 1 and 2, 12 variants were run and none passed.
