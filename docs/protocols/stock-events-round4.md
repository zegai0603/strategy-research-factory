# Single-stock factory round 4 — registered 25 October 2026

Return to the [README](../../README.md).

The rules, controls and gates are in `config/stock_events_round4.json` and
`intraday_research/stock_events4.py`. Both are committed before any return of these rules is
computed. The statistics and gates are [round 1](stock-events.md)'s; everything else is new.

**Why this round.** Rounds 1 to 3 ran 16 rules on S&P 500 stocks and none passed. Mispricing
should last longer where fewer people trade and look, so round 4 moves to the next 1,000
stocks by trading value. It reruns the two ideas that came closest: round 1's group
breakaway (19 of 20 controls beaten) and round 2's learned ranker (13 of 20). Both are
adapted to stocks with no fixed groups. Filing and short-sale rules are left out: there is
no company-identity map for these stocks, and the short-sale download holds only S&P names.

**Periods.** Development runs 2017–2020 (2018–2020 for the learned ranker, which trains on
earlier years). The held-out years are 2021–2025, run once and only for variants that pass
development. January–September 2026 stays reserved.

## Universe

The [listed universe](../listed-universe.md) (commit e2d5987): on each session, US common
stocks ranked 501 to 1,500 by the 60-session median of raw close times raw volume. To rank,
a stock needs a raw close of at least $5, traded bars on 240 of the last 252 sessions, and a
60-session daily return standard deviation of at least 0.3%. Delisted stocks are included.
A stock is eligible on a session when it is a member, has a bar and has a spread estimate.

## Peers

On the first session of each month, each member's **peers** are the 10 other members whose
daily returns over the previous 252 sessions were most correlated with its own. A member with
fewer than 200 returns in that window has no peers that month. The peers are fixed for the
month. Every excess return and z for that month's sessions uses them, including the earlier
sessions z needs, so a z never mixes two peer sets.

A member's **excess return** (or excess gap) is its return (or overnight gap) less the mean
of its peers that have one that session, when at least 5 do.

## Variants

Three variants are registered and no others will be added to this round.

| Variant | Rule | Book |
|---|---|---|
| `K1-peer-breakaway` | z is the sum of the last 3 excess returns, over their standard deviation in the 60 sessions ending 3 sessions earlier times √3. Short at the close when z ≥ 3, buy when z ≤ −3. Skip a move made mostly by overnight gaps (round 1's B1). Largest \|z\| first. | 5% a position, at most 20, held 5 sessions |
| `K2-peer-breakaway-shorts` | K1's shorts only | as K1 |
| `K3-learned-ranker` | Round 2's model, settings and yearly refits, predicting each member's 20-session return rank. Inputs are round 2's 15 price and volume inputs, the 1- and 5-session excess returns against peers, and the half-spread. Each session the best new long and the best new short are entered. | 2.5% a position, at most 40, held 20 sessions |

- **K1** asks whether a stock that breaks away from the stocks it usually moves with comes
  back, now with peers found from returns rather than fixed industry groups.
- **K2** tests round 1's one steady pattern, which came from the short side.
- **K3** gives a learner the same inputs on a less efficient set of stocks. It trades on a
  20-session horizon: round 2's 5-session ranker lost its edge to costs at 101 times turnover.

**Controls.** For K1 and K2, each member's 10 peers are drawn at random from the other
members each month, then the same rule runs. For K3, the same refits run with the target
shuffled among members within each training session. Each uses 20 seeds.

## Costs and delistings

Spreads are wider in these stocks, so costs are per stock and per session.

- **Spread estimate.** The half-spread comes from the close-high-low estimator of Abdi and
  Ranaldo (2017). It averages 60 sessions through the close and is capped at 5%.
- **Slippage, each side.** Base: the larger of 2 bp and the half-spread. Stress: the larger
  of 5 bp and 1.5 times it. Harsh: the larger of 10 bp and twice it.
- **Fees and borrow.** The sell fee is 0.3 bp. Borrow on shorts costs 1% a year in the base
  case, 5% in stress and 10% in harsh. The delay scenario fills the same decisions at the
  next open, with base costs.
- **Delistings.** A position whose stock has no later bar is closed at its last close on the
  next session. In stress a long also loses 10% of its value, and in harsh 20%. Of 388 member
  exits in 2017–2025, none was a distressed failure; most were takeovers.

## Gates

1. **Development.** Gross mean daily return must beat all 20 of the variant's controls.
2. **Held out, 2021–2025, stress costs.** Sharpe at least 0.2 above SPY's, alpha t of at least
   2.0, and alpha positive in each half.
3. **January–September 2026, then the forward ledger.**

With 3 variants here, 4 in round 3, 5 in round 2 and 7 in round 1, about one false pass at
t ≥ 2 is plausible by chance.

## Data

These inputs are hashed in the registration:

- the snapshots `data/symbol-directory-2015-2025`
- the bars `data/listed-daily-2016-2025b`
- the corporate actions `data/alpaca-corporate-actions-2015-2025`
- SPY's bars

The development run also reports, by year, the members and eligible members a session, the
median half-spread, and the members with a peer z.

## Development results

Run on 25 October 2026 after registration commit 7dfa801. Gross figures are mean daily
returns; Sharpe and alpha are at base costs.

| Variant | Gross bp/day | Controls' range | Controls beaten | Sharpe | Alpha t | Beta | Turnover a year | Entries | Result |
|---|---|---|---|---|---|---|---|---|---|
| `K1-peer-breakaway` | −3.77 | −6.04 to +0.36 | 5 of 20 | −1.58 | −3.31 | 0.09 | 91× | 17,395 | fails |
| `K2-peer-breakaway-shorts` | −1.96 | −1.40 to +1.68 | 0 of 20 | −0.96 | −0.87 | −0.85 | 73× | 9,133 | fails |
| `K3-learned-ranker` (2018–2020) | +0.06 | −2.95 to +4.70 | 11 of 20 | −0.61 | −1.27 | −0.01 | 25× | 7,560 | fails |

Base yearly returns were 2017 −28.4%, 2018 −5.0%, 2019 −14.1% and 2020 −48.1% for K1;
−29.8%, +11.5%, −23.5% and −33.6% for K2; and 2018 −3.4%, 2019 +13.1% and 2020 −32.8% for K3.
SPY's Sharpe was 0.85 over 2017–2020 and 0.70 over 2018–2020.

- **K1.** Fading breakaways from correlation peers lost money before costs, and so did the
  same rule with random peers (19 of its 20 controls). In these stocks, a 3-sigma move away
  from other stocks tended to keep going for the next 5 sessions rather than come back. The
  peers made no difference.
- **K2.** The short side lost too, unlike round 1's S&P result. Its alpha before costs was
  +9.1% a year at t 1.15, but a beta of −0.85 in rising markets swamped it.
- **K3.** The ranker's long-short book earned 0.06 bp a day before costs, inside the range
  of the same model trained on shuffled targets.
- **Delistings** cost K3 0.88% of equity in stress and nothing in any other case.
- **Spread estimate.** The median half-spread among eligible members was 2.2 bp in 2017,
  4–18 bp in 2018–2022 and 23 bp in 2025, but exactly 0 in 2023 and 2024. In those years
  at least half of the 60-session means of the Abdi–Ranaldo term were negative and clipped
  to zero. So base costs were mostly the 2 bp floor, which is too low for these stocks.
  This changes no result here, since every variant already fails before costs. A held-out
  run on this universe should first check the estimate against quoted spreads, or use a
  higher floor.
- **Not exact in the code.** The gap-led test sums excess gaps over the full panel, so in a
  month's first two sessions it mixes last month's peers with this month's; z itself never
  does. A delisted position is closed with no exit spread. In K3 training, a stock that
  delists within 20 sessions has no target and is left out. None of these could turn a
  result.

None of round 4's three variants passed development, so nothing runs on the held-out years.
Across rounds 1 to 4, 19 variants have been run and none passed.

## Run

```sh
uv run python -m intraday_research.stock_events4 development --variants K1-peer-breakaway K2-peer-breakaway-shorts K3-learned-ranker
uv run python -m intraday_research.stock_events4 heldout --variants <those that passed>
```

Results go to the git-ignored `runs/stock-events-round4/`.
