# Single-stock factory round 3 — registered 25 October 2026

Return to the [README](../../README.md).

The rules, controls and gates are in `config/stock_events_round3.json` and
`intraday_research/stock_events3.py`. Both are committed before any return of these rules is
computed. Everything not described here is as in [round 1](stock-events.md): the universe of
point-in-time S&P 500 members, the close decision, eligibility, the account, costs, statistics
and gates.

**Periods.** Development runs 2017–2020, with 2016 as warm-up only. The held-out years are
2021–2025, run once and only for variants that pass development. January–September 2026 stays
reserved.

**Why this round.** Rounds 1 and 2 ran 12 daily rules on S&P 500 stocks and none passed.
Their gross edges either matched random controls or were lost to costs at high turnover.
Round 3 holds positions for 20 to 60 sessions after a company's own 8-K filing, which trades
far less, and uses filings data that is already checked: identity mapped by CIK and dates,
and every 8-K counted for the session after EDGAR accepted it.

## Filings

Only form 8-K counts; amendments (8-K/A) are left out. Each filing counts for the first session
whose 15:40 New York decision is after EDGAR's acceptance time, from a CIK only within its
mapping's sessions, and only when its ticker is a member. A ticker has at most one entry a
session.

The 8-K profile of 25 October 2026 counted member filings by item and year and computed no
returns. In 2016–2025 there were 68,533 member 8-Ks. Results (2.02) came in about 2,100 a year,
officer and director changes (5.02) about 1,300, other events (8.01) about 1,700, agreements
(1.01) about 700, and unregistered equity sales (3.02) about 36. Restatements (4.02) numbered
only 22 in ten years, and restructurings (2.05) about 32 a year, so neither is tested alone.
60% of 8-Ks are accepted after 16:00 and count for the next session. Ten filings checked
against EDGAR's own index pages all had the same items.

**Unscheduled items** are the events a company does not schedule: 1.01, 1.02, 2.01, 2.03,
2.04, 2.05, 2.06, 3.01, 3.02, 3.03, 4.01, 4.02, 5.01, 5.02, 5.04, 5.05 and 8.01. Results (2.02),
shareholder votes (5.07), Regulation FD material (7.01), bylaw changes (5.03) and exhibits
(9.01) are left out.

**Reaction.** A filing's reaction z is the return of the session it counts for, less beta
times SPY's return, over the standard deviation of the same residual in the 60 sessions
before. Beta comes from the 120 sessions before. A filing accepted after a close is measured
over the next session, which is the one it counts for.

## Variants

Four variants are registered and no others will be added to this round.

| Variant | Entry at the close of the session the 8-K counts for | Held |
|---|---|---|
| `H1-unscheduled-drift` | An unscheduled 8-K without results, with \|z\| ≥ 2: bought if z is positive, shorted if negative, largest \|z\| first | 20 sessions |
| `H2-earnings-drift` | A results 8-K (2.02) with \|z\| ≥ 2, in the direction of z | 40 sessions |
| `H3-weekend-drift` | An unscheduled 8-K accepted after the close of a session followed by two or more days without one, and before the next open, with \|z\| ≥ 1, in the direction of z | 20 sessions |
| `H4-equity-issue-shorts` | An 8-K reporting unregistered sales of equity (3.02), shorted | 60 sessions |

- **H1** asks whether prices underreact to unscheduled company news, as they are known to do
  after results.
- **H2** is the known post-earnings drift, run as a baseline: if it fails on large
  companies in these years, so may H1.
- **H3** tests news released when attention is lowest. Studies have found weaker first
  reactions and more drift after Friday results; this applies the idea to all other 8-Ks.
- **H4** follows the long-run weakness after companies issue equity.

**Control.** Each entry is moved to a random session of the same calendar year when the same
ticker is eligible, with the same side, then run through the same account. 20 seeds. This
keeps each variant's stocks, sides and number of trades, and tests only the timing after
the filing.

## Positions, costs and gates

Each entry takes 5% of equity and at most 20 positions are open. A stock already held is not
entered again. Costs, the delay scenario and the gates are round 1's.

1. **Development.** Gross mean daily return must beat all 20 of the variant's controls.
2. **Held out, 2021–2025, stress costs.** Sharpe at least 0.2 above SPY's, alpha t of at least
   2.0, and alpha positive in each half.
3. **January–September 2026, then the forward ledger.**

With 4 variants here, 5 in round 2 and 7 in round 1, about one false pass at t ≥ 2 is
plausible by chance.

## Data

Filings come from `data/sec-filings-2015-2025` and identity from `config/sec_identity.json`,
as in round 1. A year whose share of member-days with an 8-K falls below half of its 2021–2025
median is left out (round 1's rule).

## Development results

Run on 25 October 2026 after registration commit a740ccd. Gross figures are mean daily
returns; Sharpe and alpha are at base costs. Every filing year met the coverage rule.

| Variant | Gross bp/day | Controls' range | Controls beaten | Sharpe | Alpha t | Beta | Turnover a year | Exposure | Signals | Result |
|---|---|---|---|---|---|---|---|---|---|---|
| `H1-unscheduled-drift` | +0.70 | −3.83 to +3.36 | 9 of 20 | 0.15 | 0.12 | 0.05 | 19.6× | 0.78 | 1,216 | fails |
| `H2-earnings-drift` | +0.33 | +0.51 to +5.79 | 0 of 20 | 0.05 | 0.19 | −0.02 | 12.2× | 0.97 | 4,317 | fails |
| `H3-weekend-drift` | +2.18 | −1.86 to +2.49 | 18 of 20 | 0.55 | 1.51 | −0.15 | 15.0× | 0.59 | 708 | fails |
| `H4-equity-issue-shorts` | −1.91 | −3.50 to +0.62 | 8 of 20 | −0.28 | 0.18 | −0.38 | 2.5× | 0.31 | 125 | fails |

Base yearly returns for 2017, 2018, 2019 and 2020 were +8.4%, +2.3%, −0.9% and −5.8% for H1;
−6.1%, +2.3%, −2.6% and +7.2% for H2; −0.4%, +4.6%, −0.1% and +15.4% for H3; and −1.8%, +1.1%,
−1.8% and −21.1% for H4. SPY's Sharpe over 2017–2020 was 0.85.

Unscheduled 8-Ks with a large reaction (H1) drifted no more than the same stocks held at random
times of the year. The post-earnings drift (H2) is gone in these stocks and years: every control
did better. Weekend filings (H3) came closest, beating 18 of 20 controls with a stress Sharpe of
0.42, but most of the gain was in 2020 and it misses the bar, so it does not go on. Shorting
after equity sales (H4) lost money, mostly in 2020's rebound.

None of round 3's four variants passed development, so nothing runs on the held-out years.
Across rounds 1–3, 16 variants were run and none passed.

## Run

```sh
uv run python -m intraday_research.stock_events3 development --variants H1-unscheduled-drift H2-earnings-drift H3-weekend-drift H4-equity-issue-shorts
uv run python -m intraday_research.stock_events3 heldout --variants <those that passed>
```

Results go to the git-ignored `runs/stock-events-round3/`.
