# Single-stock factory round 6 — registered 26 October 2026

Return to the [README](../../README.md).

The rules, controls and gates are in `config/stock_events_round6.json` and
`intraday_research/stock_events6.py`. Both are committed before any return of these rules is
computed. The universe, companies, account, costs and gates are
[round 5](stock-events-round5.md)'s, and the controls are [round 3b](stock-events-round3b.md)'s.

**Why this round.** Rounds 1 to 5 tested price patterns and company filings. The gross edges
were small, and trading costs took them. Insider purchases carry information instead: an
officer or director spending their own money on the company's shares. They are rare, they
matter most in smaller companies, and a position held for months trades little, so costs
stay low. The data is SEC's own, and it maps onto the universe through the company map built
for round 5.

**Periods.** Development runs 2017–2020. The held-out years are 2021–2025, run once and only
for variants that pass development. January–September 2026 stays reserved.

## Purchases

The data is SEC's Insider Transactions Data Sets for 2015–2025: 3.28 million Form 4 lines.
Twenty filings were checked against EDGAR line by line, and ten acceptance times to the
second.

A **purchase filing** is a Form 4 (not an amendment) with at least one line that passes all
of these:

- **Kind.** The line is an open-market purchase (code P, acquired).
- **Buyer.** The filer is a director or an officer. Funds that are only 10% owners are left
  out.
- **Price.** The price is within 25% of the stock's close on the trade date. This drops unit
  errors, such as a line booked at $29 million a share.
- **Timing.** The trade is at most 5 sessions before the filing counts.

Exact repeated lines count once. A filing counts for the first session whose 15:40 New York
decision time comes after EDGAR accepted it, and only while the company is a member. Its
**value** is shares times price over its valid lines.

In 2017–2025, between 290 and 480 member companies a year had an insider purchase.

## Variants

Three variants are registered and no others will be added to this round. Each buys at the
close, 5% a position, at most 20 positions, held 60 sessions. All are long only.

| Variant | Rule |
|---|---|
| `I1-cluster-buys` | Two or more officers or directors buy within 30 calendar days, $100,000 or more between them. The entry is on the session the cluster forms. A company's cluster ends when the buyers in the window fall below two, and only then can a new one start. Largest value first. |
| `I2-chief-buys` | The CEO, CFO or president buys $100,000 or more in one filing. Largest value first. |
| `I3-buys-after-bad-news` | An insider buys $25,000 or more 1 to 20 sessions after the company's 8-K drew a reaction z of −2 or below. Largest \|z\| first. |

- **I1** asks whether insiders who agree with each other know something. Studies have found
  this before, so it is the baseline.
- **I2** asks whether the people who run the company know most.
- **I3** is this factory's own idea. After bad news, the market sells, and an insider who buys
  is saying the market is wrong. The reaction is round 3's: the session's return less beta
  times SPY's, in standard deviations of the 60 earlier residuals.

**Controls.** Each entry moves to a random session of the same calendar year when the same
stock is eligible, more than 60 sessions from the event. The side and score stay the same,
and the entry runs through the same account. There are 20 seeds. This tests the timing after
the purchase, not the choice of stock.

## Costs and gates

These are round 5's.

- **Slippage, each side.** The larger of 5 bp and the half-spread in the base case, 10 bp and
  1.5 times it in stress, and 20 bp and twice it in harsh.
- **Borrow and delistings.** Borrow costs 1%, 5% or 10% a year on shorts (there are none
  here). A delisted long takes a haircut of 0%, 10% or 20%.
- **Gates.** All 20 controls in development. Then, at stress costs over 2021–2025: Sharpe at
  least 0.2 above SPY's, alpha t of at least 2.0, and alpha positive in each half.

A long-only book of smaller stocks carries market risk, so alpha against SPY matters more
here than the raw Sharpe. With 3 variants here and 27 runs before, one or two false passes
at t ≥ 2 are plausible by chance.

## Data

These inputs are hashed in the registration:

- round 5's inputs
- `data/sec-insider-2015-2025/transactions.parquet` and its manifest

The development run reports, by year: member purchase filings and the securities with them,
their median value, chief-officer filings, and each variant's events.

## Run

```sh
uv run python -m intraday_research.stock_events6 development --variants I1-cluster-buys I2-chief-buys I3-buys-after-bad-news
uv run python -m intraday_research.stock_events6 heldout --variants <those that passed>
```

Results go to the git-ignored `runs/stock-events-round6/`.

## Results — development, 26 October 2026

No variant passes development, so none is run on the held-out years. Every year is kept.

Member purchase filings and events by the session the filing counts for:

| Year | Purchase filings | Securities | Median value | Chief-officer filings | I1 | I2 | I3 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2017 | 980 | 324 | $99,824 | 324 | 112 | 192 | 217 |
| 2018 | 1,242 | 389 | $101,716 | 322 | 167 | 157 | 326 |
| 2019 | 1,113 | 330 | $98,868 | 313 | 132 | 151 | 247 |
| 2020 | 1,673 | 452 | $97,650 | 474 | 213 | 244 | 313 |
| 2021 | 802 | 316 | $104,158 | 177 | 91 | 120 | 153 |
| 2022 | 1,149 | 342 | $151,300 | 358 | 136 | 263 | 186 |
| 2023 | 1,005 | 309 | $112,542 | 298 | 131 | 185 | 190 |
| 2024 | 713 | 257 | $124,832 | 190 | 96 | 130 | 195 |
| 2025 | 1,030 | 340 | $144,300 | 306 | 139 | 199 | 295 |

Development, 2017–2020 (SPY's Sharpe 0.85):

| Variant | Controls beaten | Gross bp/day (controls' mean) | Sharpe gross / base / stress | Alpha t (base) | Beta | Signals | Turnover |
|---|---|---|---|---:|---:|---:|---:|
| `I1-cluster-buys` | 18/20 | +3.52 (+1.04) | 0.30 / 0.22 / 0.17 | −1.37 | 1.21 | 624 | 7.5× |
| `I2-chief-buys` | 18/20 | +1.75 (+0.51) | 0.16 / 0.09 / 0.04 | −1.91 | 1.14 | 744 | 7.2× |
| `I3-buys-after-bad-news` | 9/20 | +2.15 (+2.46) | 0.20 / 0.12 / 0.06 | −2.06 | 1.16 | 1,103 | 7.5× |

- **Small caps dominate the result.** All three are long books of smaller stocks with beta
  1.1–1.2. Small caps lagged SPY badly over 2017–2020, so alpha is −11% to −18% a year.
- **I1 comes closest.** It beats 18 of 20 controls, with a gross mean 3.4 times the
  controls'. But it fails the gate, and no held-out run follows.
- **A flaw in the rule text.** CHIEF matched "president" as a whole word, so 256 of the
  2,769 chief filings (9.2%) are vice presidents. This is recorded, not changed.
