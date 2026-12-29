# Noise-band round 3 (wider bands) — registered 27 October 2026

**This round is post hoc.** It was proposed after round 1 failed the June 2024 to December 2025
window and after round 2 lost to costs in development. ZK was told the band should be wider
than the paper's. The two widths are round numbers chosen without a search, and nothing else
changes. Registration: `config/noise_band_round3.json`. Code: `intraday_research/noise_band3.py`,
which reuses `noise_band2.py` unchanged. Results: `runs/noise-band-round3/`.

## The change

The rule gets one new parameter, the band width multiplier k:

- upper = max(open, previous close) × (1 + k·sigma)
- lower = min(open, previous close) × (1 − k·sigma)

Entries and exits still use max(upper, VWAP) and min(lower, VWAP), now with the wider bounds.
So a long exits when price falls back below the wider upper bound or below VWAP. k = 1 is
round 2. The sessions, members, sizing, forced close, costs, controls and data are round 2's,
and their hashes are checked on every run.

**Why.** A wider band waits for a larger move from the open. It should take fewer, larger
breakouts: less turnover, so lower costs, and possibly fewer false signals. Round 2's basket
lost because costs were about three times its gross edge.

## Variants

| Variant | Base | k |
|---|---|---|
| W1-x3-k1.5 | X3: SPY and QQQ, a new side only when both agree | 1.5 |
| W2-x3-k2 | X3 | 2 |
| W3-basket-k1.5 | X1: the 13-ETF development basket | 1.5 |
| W4-basket-k2 | X1 | 2 |

**Multiple tests.** This round adds 4 variants to the 2 in round 1 and the 5 in round 2, so
there are 11 in this family. At t ≥ 2, at least one false pass among them is plausible. The
blind tests, gate 2b and January–September 2026, therefore carry the most weight.

## Costs and controls

Round 2's, unchanged:
- per-symbol measured friction, base = max(measured, 0.5 bp), stress = 2× base, harsh = 3× base;
- round 2's fee schedule;
- 20 coin-flip controls per variant.

## Gates

1. **Development**, February 2016 to May 2024: the gross mean daily return beats all 20
   controls, and the stress Sharpe is above SPY's.
2. **Gate 2**, June 2024 to December 2025, run once behind
   `runs/noise-band-round3/heldout-receipt.json`. Round 2's criteria at stress: Sharpe ≥ SPY's +
   0.2, alpha t ≥ 2 (Newey-West, 5 lags), alpha positive in both halves. **This window is not
   blind for this family**: round 1 failed there, and that is part of why this round exists.
3. **Gate 2b**, W3 and W4 only: the same variant on the sector-SPDR basket (XLK, XLF, XLV, XLI,
   XLY, XLP, XLU, XLB), February 2016 to December 2025, run once behind
   `new_markets-receipt.json`, with round 2's criteria and halves 2016–2020 and 2021–2025. No
   variant of this family has been run on these ETFs.
4. **Gate 3**, only for variants passing gate 2 (and 2b where it applies): January–September
   2026, run once. Stress Sharpe at or above SPY's and alpha positive. Then a watch book or a
   paper account.

## Run

```sh
uv run python -m intraday_research.noise_band3 development --variants W1-x3-k1.5 W2-x3-k2 W3-basket-k1.5 W4-basket-k2
```

Gates 2 and 2b (`gate2`, `gate2b`) refuse a variant that failed development or has already
run. They are not run without the coordinator's go-ahead.

## Results — development, February 2016 to May 2024

Run once (`runs/noise-band-round3/development.json`, about 8 minutes). Round 2's k = 1 numbers are
shown for comparison; SPY's Sharpe over the same days is 0.86. Sharpe ratios are annualised, and
"t" is the alpha t-statistic against SPY.

| Variant | k | Controls beaten | Gross Sharpe (t) | Base Sharpe (t) | Stress Sharpe (t) | Beta | Trades a day | Turnover a day | Costs ÷ gross (base) | Passes |
|---|---|---|---|---|---|---|---|---|---|---|
| X3 (round 2) | 1 | 20/20 | 1.39 (4.45) | 0.85 (2.75) | 0.30 (1.06) | −0.04 | 1.17 | 2.80× | 0.37 | no |
| W1-x3-k1.5 | 1.5 | 20/20 | 1.09 (3.36) | 0.67 (2.13) | 0.24 (0.89) | −0.05 | 0.71 | 1.70× | 0.40 | no |
| W2-x3-k2 | 2 | 15/20 | 0.25 (0.92) | −0.08 (0.03) | −0.41 (−0.85) | −0.05 | 0.43 | 1.06× | 1.47 | no |
| X1 (round 2) | 1 | 20/20 | 1.03 (3.26) | −1.98 (−5.73) | −8.69 (−16.41) | −0.02 | 11.34 | 4.18× | 3.06 | no |
| W3-basket-k1.5 | 1.5 | 20/20 | 0.98 (3.13) | −1.43 (−4.01) | −4.26 (−12.27) | −0.02 | 7.12 | 2.67× | 2.46 | no |
| W4-basket-k2 | 2 | 17/20 | 0.39 (1.29) | −1.56 (−4.24) | −3.60 (−9.97) | −0.01 | 4.39 | 1.68× | 4.58 | no |

Yearly returns at base cost (2024 runs to May):

| Variant | 2016 | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 |
|---|---|---|---|---|---|---|---|---|---|
| X3 (k = 1) | −7.8% | −7.0% | +43.6% | −2.1% | +17.3% | +3.3% | +19.0% | +17.3% | +5.4% |
| W1 | +7.3% | −2.5% | +29.5% | −1.7% | +5.1% | −6.1% | +10.4% | +8.6% | +2.5% |
| W2 | +2.7% | −2.4% | +17.7% | −3.7% | +0.8% | −14.4% | +0.4% | −6.8% | +1.4% |
| X1 (k = 1) | −13.1% | −16.5% | −3.1% | −10.7% | −9.2% | −12.2% | −10.6% | −9.8% | −5.0% |
| W3 | −6.3% | −10.1% | −0.4% | −7.8% | −5.4% | −7.5% | −6.3% | −4.8% | −3.5% |
| W4 | −3.7% | −6.1% | −0.9% | −7.2% | −4.5% | −8.9% | −5.4% | −4.3% | −3.1% |

**Verdict.**
- **No variant passes.** No variant goes to gate 2, gate 2b or 2026.
- **Turnover.** Widening the band cuts turnover as expected: by 40% at k = 1.5 and by 60% at
  k = 2.
- **The gross edge.** The edge falls faster than turnover: X3's gross mean is 6.4 bp a day at
  k = 1, 4.0 bp at 1.5 and 0.75 bp at 2.
- **Costs.** As a share of gross, costs do not improve: X3's rises from 0.37 to 0.40, then
  1.47.
- **The basket.** W3 loses less than X1, but it still loses money in every year.
- **Where the edge is.** The breakouts that carry the edge are the early, smaller ones that a
  wider band skips. That is evidence against the "wider is better" advice for this rule.
