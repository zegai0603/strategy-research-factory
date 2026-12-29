# Single-stock factory round 5 — registered 25 October 2026

Return to the [README](../../README.md).

The rules, controls and gates are in `config/stock_events_round5.json` and
`intraday_research/stock_events5.py`. Both are committed before any return of these rules is
computed. The filing rules are [round 3](stock-events-round3.md)'s, unchanged; the universe,
account and costs are [round 4](stock-events-round4.md)'s, with higher cost floors.

**Why this round.** Round 3 ran four 8-K rules on S&P 500 stocks and none passed. News in
large companies is read by many people within minutes. Mid and small caps have fewer
analysts, so a filing's price reaction should take longer to complete. Round 4 could not run
filing rules on these stocks because there was no map from security to SEC company. That map
now exists (`intraday_research/listed_identity.py`), so round 5 reruns round 3's rules on
round 4's universe. Nothing is retuned: a rule either holds on smaller stocks or it does not.

**Periods.** Development runs 2017–2020. The held-out years are 2021–2025, run once and only
for variants that pass development. January–September 2026 stays reserved.

## Universe and companies

- **Universe.** The [listed universe](../listed-universe.md): on each session, US common
  stocks ranked 501 to 1,500 by trading value, with delisted stocks included. A stock is
  eligible on a session when it is a member, has a bar and has a spread estimate.
- **Companies.** Each part of a security maps to at most one SEC CIK. A CIK is accepted
  when its periodic filings (10-K, 10-Q, 10-KT, 20-F or 40-F) fall in the part's span and
  its current or a former EDGAR name agrees with the part's name. The span is trimmed to
  the dates those filings cover, give or take 120 days (400 days for companies that report
  only once a year). A part with no candidate, or with two or more, has no filings in this
  round. Within the years each S&P 500 stock was a member, the map agrees with the
  hand-checked S&P map on 99.5% of stocks. Over all years it agrees on 97.0%: every
  difference is a symbol that a different company used in other years.
- **Filings.** Form 8-K only; 8-K/A amendments are left out. An 8-K counts for the first
  session whose 15:40 New York decision time is after EDGAR's acceptance time, and only
  while the security is a member. An 8-K that reaches two members on one session (share
  classes of one company) counts once, for the one with the higher trading value.
- **Acceptance times.** Before registration, 20 random 8-Ks from the table, at least 10 of
  them accepted during trading hours, must match EDGAR's filing index to the second. The
  older S&P filing table used in rounds 1 and 3 has times 4–5 hours late for about 60% of
  its companies; it is not used here.
- **Foreign filers.** About 9% of mapped companies file 6-K reports instead of 8-Ks. They
  stay in the universe and in the denominator of the yearly 8-K share, but they cannot
  trigger a rule.

## Variants

Four variants are registered and no others will be added to this round. The rules are
round 3's H1–H4 word for word.

| Variant | Rule | Held |
|---|---|---|
| `P1-unscheduled-drift` | An unscheduled 8-K without results (2.02) and a reaction of at least 2 in absolute value: bought if positive, shorted if negative, at the close. Largest \|z\| first. | 20 sessions |
| `P2-earnings-drift` | A results 8-K (2.02) with a reaction of at least 2, in its direction. The known post-earnings drift, as a baseline. | 40 sessions |
| `P3-weekend-drift` | An unscheduled 8-K accepted after the close before two or more days without a session (Friday evenings, weekends, before holidays) and before the next open, with a reaction of at least 1, in its direction. | 20 sessions |
| `P4-equity-issue-shorts` | An 8-K reporting unregistered sales of equity (3.02) is shorted at the close of the session it counts for. | 60 sessions |

The unscheduled items are 1.01, 1.02, 2.01, 2.03–2.06, 3.01–3.03, 4.01, 4.02, 5.01, 5.02,
5.04, 5.05 and 8.01. The **reaction** z is the session's return less beta times SPY's, over
the standard deviation of the residuals in the 60 sessions before it. Beta comes from the
120 sessions before.

Each position is 5% of equity, with at most 20 open. A security already held is not entered
again.

**Controls.** Each entry is moved to a random session of the same calendar year when the same
security is eligible, with the same side and score, then the same account. 20 seeds.

## Costs and delistings

Costs are round 4's, except that the slippage floors are higher. In round 4 the spread
estimate was zero on most member-sessions in 2023–2024, so the 2 bp floor set most costs,
and quoted spreads in these stocks are rarely that tight.

- **Slippage, each side.** Base: the larger of 5 bp and the half-spread. Stress: the larger
  of 10 bp and 1.5 times it. Harsh: the larger of 20 bp and twice it.
- **Fees and borrow.** The sell fee is 0.3 bp. Borrow on shorts costs 1% a year in the base
  case, 5% in stress and 10% in harsh. The delay scenario fills the same decisions at the
  next open, with base costs.
- **Delistings.** A position whose stock has no later bar is closed at its last close on the
  next session. In stress a long also loses 10% of its value, and in harsh 20%.

## Gates

1. **Development.** Gross mean daily return must beat all 20 of the variant's controls.
2. **Held out, 2021–2025, stress costs.** Sharpe at least 0.2 above SPY's, alpha t of at least
   2.0, and alpha positive in each half.
3. **January–September 2026, then the forward ledger.**

A year whose share of member-days with a counted 8-K is below half of its 2021–2025 median
is left out of every variant's statistics (round 1's rule).

With 4 variants here, 3 in round 4, 4 in round 3, 5 in round 2 and 7 in round 1, about one
false pass at t ≥ 2 is plausible by chance.

## Data

These inputs are hashed in the registration:

- round 4's snapshots, bars, corporate actions and SPY's bars
- the identity map `data/listed-identity-2026c/identity.parquet`
- the 8-K table `data/sec-filings-listed-2015-2025`

The development run also reports, by year, the members a session, the member 8-Ks, the share
of member-days with an 8-K, the results and equity-sale 8-Ks, and whether the year is kept.

## Run

```sh
uv run python -m intraday_research.stock_events5 development --variants P1-unscheduled-drift P2-earnings-drift P3-weekend-drift P4-equity-issue-shorts
uv run python -m intraday_research.stock_events5 heldout --variants <those that passed>
```

Results go to the git-ignored `runs/stock-events-round5/`.

## Results — development, 25 October 2026

None of the four variants passes development, so none is run on the held-out years. Every year
2016–2025 is kept; 3.7–4.3% of member-days in 2017–2025 have a counted 8-K (2.8% in 2016,
when the universe has members only from December).

| Variant | Controls beaten | Gross bp/day | Controls bp/day | Sharpe gross / base / stress | Signals | Turnover |
|---|---|---|---|---|---|---|
| `P1-unscheduled-drift` | 0/20 | +0.86 | +2.40 to +8.73 | 0.16 / −0.38 / −0.84 | 2,084 | 23.9× |
| `P2-earnings-drift` | 0/20 | +1.79 | +2.99 to +9.61 | 0.51 / 0.00 / −0.48 | 7,045 | 12.4× |
| `P3-weekend-drift` | 1/20 | −0.20 | −3.28 to +6.01 | −0.04 / −0.58 / −1.03 | 1,346 | 20.9× |
| `P4-equity-issue-shorts` | 9/20 | −7.43 | −11.27 to −2.12 | −0.75 / −0.88 / −1.08 | 549 | 7.6× |

- **Costs take what little there is.** The best rule, P2 (results 8-Ks), earns a gross Sharpe of
  0.51 over 2017–2020. That is below SPY's 0.85, and base costs bring it to zero. Every variant
  loses after costs in every scenario, except P2 filled at the next open, which breaks even.
- **Weekend filings don't carry over.** Round 3's weekend rule beat 18 of 20 controls on S&P
  stocks. Here it beats 1, and loses money before costs.
- **Equity-sale shorts are a market short.** P4's beta is −0.98, and its controls lose as much
  as it does.
- **A flaw in the controls.** Each control entry moves to a random session of the same year, and
  that session can come just before the filing. A control can then hold through the filing's
  own price jump, which the rule only trades after. This inflates P1–P3's controls, and is
  likely why they average 3 to 6 bp a day while the rules earn under 2. It does not change this
  round's verdict, since every variant loses after costs, but the development gate in rounds 3
  and 5 was harder than intended for the reaction rules. Any rerun will exclude control
  sessions within a hold period of the event.
- **Wording.** The registration's identity text leaves out the word-set name fallback and the
  ticker tie-break, which listed_identity applies (docs/listed-universe.md, "Company
  identity"). Text only; no rule changes.
