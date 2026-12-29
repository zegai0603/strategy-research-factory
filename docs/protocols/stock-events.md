# Single-stock factory round 1 — registered 24 October 2026

Return to the [README](../../README.md).

The rules, controls, costs and gates are in `config/stock_events.json` and
`intraday_research/stock_events.py`. Both were committed before any return of these rules was
computed. The universe is point-in-time S&P 500 members for the dip variants, and the 16
[stock groups](stock-groups.md) for the group variants.

**Periods.** Development runs 2017–2020, with 2016 as warm-up only. The held-out years are
2021–2025, run once and only for variants that pass development. January–September 2026 stock
bars stay reserved and are not downloaded. They are a single final check for anything that
passes the held-out years.

**The question.** Was a price move caused by information or by someone needing to trade?
Moves without information should come back. Each candidate tests this two ways: from the tape
(overnight gaps and volume) and from whether the company had a news article or 8-K that day.

## Variants

Seven variants are registered and no others will be added to this round.

### A. Quiet dips (`stock_rsi2` with loud dips skipped)

The rule is exactly the catalogue's `stock_rsi2`. A member is eligible when it is trading
above $5 and had bars on at least 240 of the last 252 sessions. Candidates close above their
200-session average with a 2-day RSI below 10. Lowest RSI is bought first, into 10 slots of
10% of equity each. A position is sold above its 5-session average, after 10 sessions, when it
is no longer eligible, or after 15 sessions without a bar. Each variant skips the candidates
it calls **loud**:

| Variant | Loud means | Fill |
|---|---|---|
| `A1-quiet-gap` | The two overnight gaps of the dip are more than half of its two-day log decline | Close |
| `A2-quiet-volume` | Volume on the dip day or the day before is above twice the median of the previous 50 sessions | Next open |
| `A3-quiet-news` | A news article or 8-K counts for the dip day or the day before | Close |

A2 trades at the next open because a session's full volume is only known after its close. It
is compared with the plain rule, also trading at the next open.

**Control.** On each session, the same number of candidates is skipped at random. 20 seeds.

**Extra held-out gate.** The variant must beat the plain rule. The Newey-West t statistic of
the mean daily return difference (stress costs) must be at least 2.0.

Before any return was computed, the code was checked against the catalogue engine. The plain
rule reproduces `research/strategy-catalogue/stock_dip.py` exactly on synthetic bars, for
close and open fills with and without slippage (`tests/test_stock_events.py`).

### B. Group breakaways

A group counts on a session only when at least 5 of its members are trading.

- A member's **excess return** is its close-to-close return less the mean of the other members.
- Its **z** is the sum of its last 3 excess returns, divided by the standard deviation of its
  daily excess return over the 60 sessions ending 3 sessions earlier, times √3.
- **Entry.** At the close, a member with z ≥ 3 is shorted and one with z ≤ −3 is bought.
- **Positions.** Each is 5% of equity, held 5 sessions. At most 20 are open; the largest |z|
  are taken first.

| Variant | Skipped |
|---|---|
| `B1-breakaway-gap` | Moves where the member's overnight gaps, less the other members', are more than half of the 3-session excess move |
| `B2-breakaway-news` | Moves where the member had a news article or 8-K in the 3 sessions |

**Control.** The same grouped stocks are dealt at random into groups of the same sizes. 20 seeds.

The 3σ threshold, rather than the plan's "2+", was chosen before any return, so the rule
trades rare extremes and stays far below the 120× turnover that ended the residual study.

### C. Bellwether spillover

A group's **bellwether** is its member with the highest dollar volume over the previous 60
sessions.

| Variant | Event on the bellwether |
|---|---|
| `C1-spillover-price` | An overnight gap of at least 3σ of its previous 60 gaps, and a session return in the same direction of at least 2σ |
| `C2-spillover-earnings` | An 8-K with item 2.02 (results) that counts for the session, and a session return of at least 1σ |

On an event day, every other member that has moved less than half as far as the bellwether in
its direction is bought (bellwether up) or shorted (bellwether down) at the close. Sizing and
holding are as in B, with the largest catch-up gap taken first.

The plan's heavy-volume condition is left out of C1, because the session's volume is not known
at the close decision.

**Control.** For each group and year, the same number of event days is placed on random
sessions. The bellwether's return that day gives the direction. 20 seeds.

**Long leg.** Each B and C variant also reports its long entries alone, as a long-only book.
It may run long-only only if the long-short variant passes development and the long book
passes every held-out gate on its own.

## Costs and execution

Commission is zero. Slippage is 2 bp a side (base), 5 bp (stress) or 10 bp (harsh). Sales pay
0.3 bp in SEC and FINRA fees. Short positions pay borrow of 0.5% a year (base) or 3% (stress),
by calendar day. Dividends are in the adjusted prices. A delay scenario fills the same
decisions at the next open with base costs.

## Gates

1. **Development, 2017–2020.** Gross mean daily return must beat all 20 of the variant's
   controls. A variant that fails stops here.
2. **Held out, 2021–2025, run once, stress costs.** All three must hold, plus A's extra gate:
   - Sharpe at least 0.2 above SPY's.
   - Alpha against SPY with a t statistic of at least 2.0 (daily OLS, Newey-West, 5 lags).
   - Alpha positive in 2021 to mid-2023 and in mid-2023 to 2025.

   `heldout-receipt.json` is written before each held-out run. The run refuses a variant that
   did not pass development or that already has a receipt.
3. **January–September 2026, then the forward ledger.** Only for variants that pass gate 2.

With 7 variants, about one false pass at t ≥ 2 is plausible by chance. The held-out report
gives the count run and the count passed.

## Event data

A3, B2 and C2 run only after the coverage report below is published. A news article or filing
counts for the first session whose 15:40 New York decision time is after it became public. A
source is not used in a year when its share of member-days with any record falls below half of
its 2021–2025 median, and those years are left out of the variant's statistics.

**Correction, 24 October 2026.** The dated news symbols missed 12 companies renamed in
2016-2019 (BKNG, CBRE, CPRI, JEF, KDP, TPR, WELL, SPGI, IQV, LHX, ARNC and UAA), so round 1's
news counts had no articles for them before their switch dates. The table in `event_flags.py`
now covers them; see the [round 2 protocol](stock-events-round2.md). Filings match by CIK and
were not affected. Round 1's results stand as run and are not rerun.

## Run

```sh
uv run python -m intraday_research.stock_events development    # A1, A2, B1, C1
uv run python -m intraday_research.stock_events development --variants A3-quiet-news B2-breakaway-news C2-spillover-earnings
uv run python -m intraday_research.stock_events heldout --variants <those that passed>
```

Results go to the git-ignored `runs/stock-events/`.

## Development results, price-only variants: run 24 October 2026 (registration commit e1ff1ec)

**None of the four passes.** The gate was to beat all 20 controls on gross mean daily return
over 2017–2020, and none did. None goes to the held-out years. Over the same 1,007 sessions,
SPY's Sharpe was 0.85.

| Variant | Controls beaten | Gross bp/day (controls' range) | Base Sharpe | Base alpha t | Beta |
|---|---|---|---|---|---|
| `A1-quiet-gap` | 8 of 20 | 7.17 (6.57–8.47) | 0.99 | 1.17 | 0.52 |
| `A2-quiet-volume` | 8 of 20 | 5.03 (3.66–6.59) | 0.61 | 0.03 | 0.61 |
| `B1-breakaway-gap` | 19 of 20 | 3.26 (−0.62–3.42) | 0.99 | 1.77 | 0.01 |
| `C1-spillover-price` | 8 of 20 | −0.80 (−4.03–3.18) | −0.26 | −0.07 | −0.13 |

- **A1 and A2.** Skipping gap-led or high-volume dips does no better than skipping the same
  number of dips at random. A1 does beat the plain rule (base Sharpe 0.99 against 0.81). But
  random skipping beats it about as often, so this is not a gap effect.
- **B1** came closest: one control in 20 (3.42 bp) beat it. The long-short book was
  market-neutral (beta 0.01), with turnover of about 32 times a year. Its 2020 return was
  +24.6%, against −1.6% to +6.2% in the other years. Its long leg alone lost 21%, so the
  return came from shorting stocks that had jumped away from their group. It fails as
  registered. The thresholds will not be loosened to rescue it.
- **C1.** Lagging peers did not catch up with a bellwether's gap within 5 sessions. The long
  leg lost 26%.
- A2's delay figures equal its base figures by design, since A2 always trades at the next open.

Daily figures are in the git-ignored `runs/stock-events/development.json`.

## Event-data coverage: published 24 October 2026, before any event-variant return

**Snapshots.** News is `data/alpaca-news-2015-2025`: 684,952 Benzinga articles from Alpaca,
headlines and tags only. Filings are `data/sec-filings-2015-2025`: 122,444 8-K, 8-K/A, 10-K and
10-Q records of 703 companies from SEC EDGAR. Both were retrieved on 24 October 2026. The full
report is the git-ignored `runs/stock-events/coverage.json`, from `event_flags coverage`.

**Share of member-days with at least one record**

| Year | News | Any 8-K | Results 8-K (item 2.02) |
|---|---|---|---|
| 2016 | 0.219 | 0.058 | 0.017 |
| 2017 | 0.201 | 0.057 | 0.017 |
| 2018 | 0.216 | 0.055 | 0.017 |
| 2019 | 0.203 | 0.053 | 0.017 |
| 2020 | 0.261 | 0.058 | 0.017 |
| 2021 | 0.283 | 0.053 | 0.017 |
| 2022 | 0.305 | 0.050 | 0.017 |
| 2023 | 0.330 | 0.051 | 0.017 |
| 2024 | 0.330 | 0.051 | 0.017 |
| 2025 | 0.338 | 0.052 | 0.017 |

The bar is half of each source's 2021–2025 median: 0.165 for news, 0.026 for any 8-K and 0.008
for results 8-Ks. Every year passes, so no year is left out.

**Company numbers.** 738 of 741 ticker-to-CIK mappings pass the 10-K and 10-Q year check
(`config/sec_identity.json`, built from `config/sec_identity_hand.json` for 156 renamed, merged
or reused tickers). These tickers have no usable SEC filings: CCEP (a 20-F filer), FRC and SBNY
(they filed with the FDIC), BRCM and PCP (members only in January 2016), and EVHC (its
pre-merger filer is not mapped). Together they are 2,008 member-days. ARES, CRH and CVNA,
members from 2023–2025, show no 8-Ks and have not been checked.

**Fixed before this report.**

- Records from before the first session had all been counted on 2016-01-04.
- News was looked up under the symbol holding a ticker's bars, not the symbol it traded under
  when the article was published. That gave BLL, PKI, JEC and CCE almost no news, and gave WLTW
  the WTW articles of Weight Watchers. `NEWS_SYMBOLS` in `event_flags.py` now lists the dated
  news symbols.

**Hand check.** A random sample of 15 results 8-Ks and 10 articles from 2017–2020 is in the
git-ignored `runs/stock-events/timing_check.txt`. All 25 were assigned to the session the 15:40
rule gives. But in 4 of the 15 results 8-Ks, the filing time was not when the results became
public:

- Two were second 2.02 filings. HPE filed one before its release, and Citi filed another three
  days after its results.
- One was a monthly-metrics 2.02 (RJF).
- One 8-K came a session after the news (NKTR).

C2 is run as registered. Its 1σ condition on the bellwether's return drops most such days,
because the wrong session usually has a small move.

Two of the 10 sampled articles were only loosely about the tagged company, for example a
cannabis roundup tagged KO. Benzinga rarely tags class-B symbols: BF.B and BRK.B had news on
3.5% and 4.2% of member-days in 2017–2020. A3 and B2 therefore treat them as quiet more often.

## Development results, event variants: run 24 October 2026 (commit ee30734)

**None of the three passes, so round 1 ends with no variant reaching the held-out years.** Every
source met its coverage bar in every year, so all 1,007 sessions were used. SPY's Sharpe over
the window was 0.85.

| Variant | Controls beaten | Gross bp/day (controls' range) | Base Sharpe | Base alpha t | Beta |
|---|---|---|---|---|---|
| `A3-quiet-news` | 7 of 20 | 3.87 (2.51–5.33) | 0.46 | −0.36 | 0.58 |
| `B2-breakaway-news` | 0 of 20 | 1.55 (2.85–4.93) | 0.94 | 1.85 | −0.02 |
| `C2-spillover-earnings` | 11 of 20 | 0.30 (−2.29–4.21) | 0.02 | −0.14 | 0.04 |

- **A3.** Skipping dips that had news or an 8-K lowered the plain rule's base Sharpe from 0.81
  to 0.46. The dips with news recovered at least as well as the quiet ones.
- **B2.** Keeping only breakaways without news earned less than every random subset of the same
  size. The return again came from the short side (long leg −6.6%), and 2020 was again the
  largest year.
- **C2.** Peers did not catch up with a bellwether's results-day move within 5 sessions.

**Round 1 in sum.** None of the seven variants passed. Over 2017–2020, whether a move had
information behind it, judged by gaps, volume, news or 8-Ks, did not tell which moves came
back. The one consistent pattern was B's short leg: members that jumped away from their group
fell back. It does not pass as registered, and it is noted for round 2 rather than rerun with
new thresholds.

The run receipt's code hash covers only `stock_events.py`; the event-flag code is that of
commit ee30734.
