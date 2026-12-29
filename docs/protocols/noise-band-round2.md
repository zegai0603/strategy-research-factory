# Noise-band round 2 — registered 26 October 2026

Return to the [README](../../README.md). Round 1 is [noise-band.md](noise-band.md).

The rules, members, costs and gates are in `config/noise_band_round2.json` and
`intraday_research/noise_band2.py`, which reuses round 1's `noise_band.py` unchanged. Both
are committed before any return of these rules is computed.

**What this is.** Round 1 ran the published noise-band rule on SPY and QQQ. It kept a gross
edge after publication but failed the held-out gates at stress costs, and its alpha turned
negative from March 2025. ZK asked whether the rule works across other markets and whether
more rules layered on top would help. This round tests five variants. One applies the rule
to a basket of markets. Four add one filter each, with a reason given before any result.
Nothing in the round-1 rule is searched or changed: 14-session lookback, 30-minute checks,
2% volatility target and 4× cap.

**What is not blind.** The June 2024 to December 2025 window is not blind for this family.
Round 1 showed the base rule failed there, with alpha negative from March 2025. Each
variant's reason stands without 2025, but that window is a second look, not a clean test.
Two tests are blind:

- **New markets (gate 2b).** The eight sector SPDRs, which are never used in development.
- **January–September 2026 (gate 3).** Then a paper account.

Round 1's registered results are not rerun or changed.

## Sessions and members

Round 1 counted a session only if every regular minute had a bar. Under that rule only
SPY, QQQ, IWM, EEM and XLE kept 95% of their 2016–2018 sessions. Most missing minutes are one
to three quiet minutes with no trade, so this round counts a session under a looser rule:

- At most 5% of its scheduled regular minutes may have no bar.
- The first and last regular minutes must have one.
- A missing minute carries the previous close as its open, close and VWAP, with zero volume.
  Moves, bounds, VWAP and checks therefore use the last traded price.
- An order due at a minute without a bar fills at the open of the next minute that has one,
  and still pays the registered friction. The results count these moved orders per symbol.

Under this rule SPY and QQQ gain a handful of sessions compared with round 1.

A candidate is a member if at least 95% of its 2016–2018 sessions count. Membership is set
by data coverage only, and recorded before any return.

| Development candidate | Share of 2016–18 sessions that count | Every minute (round 1's rule) | Member |
|---|---:|---:|---|
| SPY | 100% | 99.9% | yes |
| QQQ | 99.6% | 99.5% | yes |
| IWM | 100% | 99.9% | yes |
| DIA | 100% | 47.2% | yes |
| EFA | 100% | 91.4% | yes |
| EEM | 100% | 99.3% | yes |
| TLT | 99.5% | 56.1% | yes |
| HYG | 99.7% | 43.8% | yes |
| LQD | 97.9% | 18.0% | yes |
| GLD | 100% | 78.9% | yes |
| SLV | 98.8% | 19.1% | yes |
| USO | 98.7% | 42.6% | yes |
| XLE | 100% | 99.2% | yes |
| IEF | 38.9% | 1.9% | no |
| UNG | 43.6% | 8.4% | no |
| UUP | 1.6% | 0.3% | no |

The sector SPDRs are the new-market set. Their split-adjusted minute bars for 2016–2025 were
downloaded on 26 October into `data/sector-2016-2025`, and no return on them was computed.
They take the same coverage test, and all eight pass:

| New-market candidate | Share that count | Every minute | Member |
|---|---:|---:|---|
| XLK | 100% | 89.4% | yes |
| XLF | 100% | 99.9% | yes |
| XLV | 100% | 89.7% | yes |
| XLI | 100% | 89.7% | yes |
| XLY | 100% | 77.6% | yes |
| XLP | 100% | 81.6% | yes |
| XLU | 100% | 91.1% | yes |
| XLB | 100% | 52.7% | yes |

They are US equities correlated with SPY. Gate 2b is therefore blind to this rule, but not
independent of the US market.

**Dividends.** Each set's cash dividends come from Alpaca's corporate actions, saved once:
`data/noise-band2-dividends` and `data/noise-band2-sector-dividends`. Alpaca's records for
most of these funds start in June 2016, as round 1 found for SPY. The few ex-dates before
then are missing, and on those sessions the bound uses the unadjusted previous close. The
gaps aren't filled by guessing.

## Variants

All five use the round-1 rule. The basket variants (X1, X2, X4, X5) hold one sleeve per
member. At each open, each sleeve is sized from the account's equity divided by the number
of members, using round 1's sizing, so the book stays within 4×. A sleeve whose session does
not count stays in cash.

A filter may block a new side, meaning an entry or a reversal. A blocked reversal goes flat.
Exits are never blocked.

| Variant | Rule | Reason |
|---|---|---|
| `X1-basket` | The rule on the 13-member basket | Intraday trends in stocks, bonds, gold and commodities are only loosely correlated, so a basket should raise the t-stat if each sleeve has a small edge |
| `X2-basket-high-vol` | X1, but a session is traded only if the last VIX close before it (FRED VIXCLS) is above the median of the 252 closes ending with that one | Intraday momentum is stronger in volatile markets (Gao, Han, Li and Zhou 2018; Baltussen, Da, Lammers and Martens 2021, who tie it to dealers' gamma hedging) |
| `X3-index-agreement` | SPY and QQQ sleeves, 50/50. A sleeve takes a new side only if both indexes' round-1 targets are that side at that check | A breakout that shows in both indexes is less likely to be noise. This is our own idea |
| `X4-basket-volume-confirmed` | X1, but a new side needs the symbol's cumulative volume from the open through the check bar above its mean over the 14 previous counted sessions at that minute | A breakout on unusually heavy trading reflects real order flow, not noise. Relative volume as a standalone rule ([relative-volume.md](relative-volume.md)) failed; here it is only a confirmation |
| `X5-basket-trend-aligned` | X1, but longs only when the previous close is above the mean of the 200 previous counted closes (including it), and shorts only below. A symbol without 200 earlier counted sessions is not traded | Intraday breakouts in the direction of the longer trend should last longer |

**Controls.** Each variant has 20 seeds. Every rule spell in every sleeve keeps its entry
minute, exit minute and shares, but gets its side from a fair coin. The control is resized to
its own equity and runs at gross costs. Filters carry over, because the controls copy the
rule's spells.

## Costs

Commission, fees, borrow and their scenario multiples are round 1's. Friction is measured
per symbol as in round 1's cost amendment: NBBO records as delivered, the last valid quote
within 5 seconds before the fill (else the first after), the touch, then a cent per
touch-size block.

**What is measured.** A seeded random sample of 500 of the round-1 rule's orders per symbol,
each sized from a fixed sleeve of $100,000 divided by the number of members, so no return
is computed. Development members are measured over February 2016 to May 2024. Sector SPDRs
are measured over February 2016 to October 2025, before Alpaca's quote sizes stop being
round lots. Measuring every order would take about 7 hours, which is why the orders are
sampled.

**Scenarios.**
- Base is the measured cost, with a floor of 0.5 bp a side.
- Stress is twice base, and harsh three times. Delay uses base.
- SPY and QQQ use round 1's measurement.
- A member with more than 5% of its sampled fills lacking a valid quote is dropped for that
  reason, and the drop is recorded before any return.

**Measured.** 9,500 sampled fills over 19 symbols. No symbol was dropped; the most fills
missing a quote was 0.8%, for HYG. Base friction is in bp a side, after the 0.5 bp floor.

| Development | Measured | Base |
|---|---:|---:|
| SPY (round 1) | 0.26 | 0.50 |
| QQQ (round 1) | 0.51 | 0.51 |
| IWM | 0.36 | 0.50 |
| DIA | 0.38 | 0.50 |
| EFA | 0.74 | 0.74 |
| EEM | 1.18 | 1.18 |
| TLT | 0.44 | 0.50 |
| HYG | 0.60 | 0.60 |
| LQD | 0.44 | 0.50 |
| GLD | 0.41 | 0.50 |
| SLV | 2.91 | 2.91 |
| USO | 1.53 | 1.53 |
| XLE | 0.80 | 0.80 |

| New markets | Measured | Base |
|---|---:|---:|
| XLK | 0.76 | 0.76 |
| XLF | 1.63 | 1.63 |
| XLV | 0.55 | 0.55 |
| XLI | 0.65 | 0.65 |
| XLY | 0.71 | 0.71 |
| XLP | 0.80 | 0.80 |
| XLU | 0.96 | 0.96 |
| XLB | 0.98 | 0.98 |

## Gates

1. **Development, February 2016 to May 2024.** Gross mean daily return must beat all 20
   controls, and the stress Sharpe must be above SPY's over the same days.
2. **June 2024 to December 2025, run once behind its receipt.** At stress costs:
   - Sharpe at least SPY's + 0.2.
   - Alpha t of at least 2.0.
   - Alpha positive in each half: June 2024 to February 2025, and March to December 2025.
   - The window is not blind, as explained above.

   **2b. New markets (X1, X2, X4 and X5).** The same variant on the sector-SPDR basket over
   February 2016 to December 2025, run once behind its own receipt. It uses the same criteria,
   with halves of 2016–2020 and 2021–2025.

   X3 has no new-market analogue, so it relies on gates 2 and 3 only.
3. **January–September 2026, run once.** Only for variants that pass gate 2 and, for X1, X2,
   X4 and X5, gate 2b. Stress Sharpe at or above SPY's and alpha positive. Then a paper
   account. No 2026 minute bars or VIX are downloaded unless a variant reaches this gate.

**Multiple tests.** This round has 5 variants, after 2 in round 1 of this family. At a
threshold of t ≥ 2, one false pass across all of them is plausible. That is why gate 2b and
the 2026 window matter most.

## Run

```sh
uv run python -m intraday_research.noise_band2 coverage
uv run python -m intraday_research.noise_band2 dividends
uv run python -m intraday_research.noise_band2 vix
uv run python -m intraday_research.noise_band2 quotes
uv run python -m intraday_research.noise_band2 measure
uv run python -m intraday_research.noise_band2 development --variants X1-basket X2-basket-high-vol X3-index-agreement X4-basket-volume-confirmed X5-basket-trend-aligned
uv run python -m intraday_research.noise_band2 gate2 --variants <those that passed>
uv run python -m intraday_research.noise_band2 gate2b --variants <those that passed, not X3>
```

## Results — development, February 2016 to May 2024

Run once on 26 October 2026, after registration commit cdd93d5. SPY's Sharpe over the same
days was 0.86. Results are in `runs/noise-band-round2/development.json`.

**No variant passes.** Every variant's gross return beat its coin-flip controls (X2 beat 19
of 20), so the breakout direction carries information in every market. But at measured
costs every basket variant loses heavily, and X3's stress Sharpe is below SPY's.

| Variant | Controls beaten | Gross Sharpe (alpha t) | Base Sharpe (alpha t) | Stress Sharpe | Beta | Turnover a day | Costs / gross (base) | Passes |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| X1 basket | 20 | 1.03 (3.26) | −1.98 (−5.73) | −8.69 | −0.02 | 4.2× | 3.06 | no |
| X2 high VIX | 19 | 0.49 (1.64) | −1.12 (−3.09) | −2.77 | −0.02 | 1.7× | 3.17 | no |
| X3 SPY–QQQ agreement | 20 | 1.39 (4.45) | 0.85 (2.75) | 0.30 | −0.04 | 2.8× | 0.37 | no |
| X4 volume confirmed | 20 | 0.92 (2.89) | −1.15 (−3.15) | −3.44 | −0.02 | 2.5× | 2.29 | no |
| X5 trend aligned | 20 | 0.82 (2.56) | −1.46 (−4.45) | −3.91 | 0.00 | 1.9× | 2.78 | no |

Yearly returns, base costs:

| Variant | 2016 | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 to May |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| X1 | −13.1% | −16.5% | −3.1% | −10.7% | −9.2% | −12.2% | −10.6% | −9.8% | −5.0% |
| X2 | −3.2% | −4.1% | −3.0% | −3.7% | −4.9% | −3.7% | −11.9% | −2.9% | −1.8% |
| X3 | −7.8% | −7.0% | +43.6% | −2.1% | +17.3% | +3.3% | +19.0% | +17.3% | +5.4% |
| X4 | −5.4% | −10.0% | +0.8% | −5.6% | −4.0% | −8.0% | −5.6% | −4.6% | −3.1% |
| X5 | −1.5% | −6.5% | −2.8% | −5.1% | −6.4% | −3.5% | −5.5% | −5.9% | −1.3% |

**Verdict.**
- **The basket.** The basket's gross edge is real, with an alpha t of 3.3, but small:
  about 2.4 bp a day. Thirteen sleeves trade about 11 times a day and turn over about 4
  times equity. Friction and per-share commission then cost about three times the gross
  return, in every year.
- **The layers.** Each filter cuts trading by roughly half but cuts the gross edge about as
  much, so none fixes the cost problem.
- **X3.** X3 is the strongest variant this family has produced in development. Its gross
  Sharpe is 1.39, and at base cost 0.85 with an alpha t of 2.75. At stress cost (2× measured
  friction and 2× fees) its Sharpe is 0.30, below SPY's 0.86, so it fails the registered
  gate. Its gain is also concentrated in 2018 (+44%) and 2020.
- **No later gates.** Under the protocol no variant goes to gate 2, gate 2b or 2026. Few
  orders were moved to a later minute: at most 11 for a symbol, LQD.

## X3 watch book — registered 27 October 2026

X3 failed development, but it was the closest variant, so ZK chose to watch it forward
without orders and then move on. It is not a gate and does not reopen this round. Its rules
were fixed before its first session, in `config/noise_band_x3_watch.json`:

- **Rule.** X3 exactly as registered here at cdd93d5 and run by `noise_band2.py`, with no
  parameter changed. The code (`noise_band.py`, `noise_band2.py`, `noise_band_watch.py`) and
  this round's registration are hashed in the watch registration, and every run checks them.
- **Book.** $100,000 from the session of **27 October 2026** (the first full New York session
  after the registration commit), compounding. It is booked at base and at stress costs (this
  round's measured friction and fee schedule), with SPY's total return over the same sessions.
  It places no orders and reads no account. The book is `runs/ledger/noise_band_x3_watch/
  equity.csv`.
- **Data.** Each run fetches SPY and QQQ 1-minute SIP bars for every completed session since
  the last booked one, plus the 30 sessions before for the noise and sizing (15 counted
  sessions are needed), and SPY and QQQ cash dividends, all from Alpaca by read-only GETs.
  Bars are cached in `data/noise-band-watch` once a session's close is 20 minutes old.
- **Sessions.** This round's session rule. A session that SPY or QQQ does not count for, or
  that lacks history, is booked flat as **skipped**, with the reason, as this round scored such
  a day. Missed runs catch up, so a night the Mac is asleep loses nothing.
- **Schedule.** It runs at the start of the hourly dashboard job (`com.zk.paper-dashboard`,
  which runs whenever the Mac is awake and at login). No power or launchd setting changed.
- **Pass rule.** Reviewed after 250 sessions (skipped sessions count, as flat days). It becomes
  a candidate for a paper account only if its stress Sharpe is at or above SPY's over the same
  sessions and its alpha t is at least 2.0 (daily OLS on SPY, Newey-West, 5 lags). Otherwise it
  stays failed. `python -m intraday_research.noise_band_watch review` prints both numbers.
- **Dashboard.** The Ledger books panel shows it as "Failed development, watching", with base
  and stress returns against SPY's.

Tests (`tests/test_noise_band_watch.py`) check that the book reproduces this round's X3 trades
and returns on a fixed synthetic fixture, that a catch-up over a gap books every missed
session once and equals booking them in one go, and that a session QQQ does not count for is
booked flat as skipped. A dry run on 20 June 2025 (an SPY ex-dividend day already seen in
round 1) fetched bars identical to this round's snapshot and was not booked.

