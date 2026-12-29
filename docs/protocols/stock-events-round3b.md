# Single-stock factory round 3b — registered 25 October 2026

Return to the [README](../../README.md).

The rules, controls and gates are in `config/stock_events_round3b.json` and
`intraday_research/stock_events3b.py`. Both are committed before any return on the corrected
data is computed. Everything not described here is as in [round 3](stock-events-round3.md):
the four rules, the S&P 500 universe, the account, costs, periods and gates.

**Why a rerun.** Three faults in round 3 came to light after it ran:

- **Late acceptance times.** Round 3's 8-K table had acceptance times 4 or 5 hours late on
  65% of its rows: every row of 406 of its 703 companies, and none of the rest. The rebuilt
  table matches EDGAR's filing index to the second. With the old times, 1,756 of the 29,188
  member 8-Ks in 2017–2020 (6%) counted a session late. 236 of H3's 708 weekend entries were
  wrong: 176 missing and 60 that should not have been there.
- **Two wrong companies in the hand map.** BBT pointed at Berkshire Hills Bancorp and PARA
  at an unrelated shell. DD and BG were already split at the right dates; DD's second
  mapping now starts at its return in June 2019 instead of September 2017, which changes
  nothing because DD was not a member in between.
- **Leaky controls.** A control entry could land just before its filing and hold through the
  filing's own price reaction, which the rule only trades after. That makes the controls look
  better than chance.

This is a correction, not a new idea. Round 3's development results were seen before this
registration, so its pass/fail is not blind. The held-out years 2021–2025 were never run,
and they stay the real test.

## Changes from round 3

| | Round 3 | Round 3b |
|---|---|---|
| 8-K table | `data/sec-filings-2015-2025` | `data/sec-filings-2015-2025c`, rebuilt from EDGAR submissions with the raw pages kept |
| Hand map | `config/sec_identity.json` | `config/sec_identity_2026b.json`: BBT → 92230, PARA → 813828; DD → 1666700 from June 2019 (was September 2017) and BG → 1144519 before November 2023, as before |
| Control | random eligible session of the same year | the same, but more than one holding period (20, 40 or 60 sessions) from the event |

Before registration, 20 random 8-Ks from the rebuilt table, at least 10 of them accepted
during trading hours, must match EDGAR's filing index to the second.

## Gates

As round 3: all 20 controls in development (2017–2020), then stress-cost Sharpe 0.2 above
SPY's, alpha t of at least 2.0 and alpha positive in each half over 2021–2025.

Across rounds 1–5 there have been 27 variant runs: 23 distinct rules, plus these 4 reruns.
At t ≥ 2, one or two false passes are plausible by chance.

## Run

```sh
uv run python -m intraday_research.stock_events3b development --variants H1-unscheduled-drift H2-earnings-drift H3-weekend-drift H4-equity-issue-shorts
uv run python -m intraday_research.stock_events3b heldout --variants <those that passed>
```

Results go to the git-ignored `runs/stock-events-round3b/`.

## Results — development, 25 October 2026

H1 beats all 20 controls and passes development, so it gets its one held-out run. H2, H3
and H4 stop here. Every year 2016–2025 is kept. Round 3's figures are in brackets.

| Variant | Controls beaten | Gross bp/day | Controls bp/day, range (mean) | Sharpe gross / base / stress | Signals | Turnover |
|---|---|---|---|---|---|---|
| `H1-unscheduled-drift` | 20/20 (9/20) | +1.07 (+0.70) | −4.51 to −0.04, mean −1.80 (−3.83 to +3.36, mean +1.01) | 0.38 / 0.29 / 0.07 (0.24 / 0.15 / −0.05) | 1,239 (1,216) | 19.8× (19.6×) |
| `H2-earnings-drift` | 17/20 (0/20) | +0.62 (+0.33) | −1.99 to +2.36, mean −0.55 (+0.51 to +5.79, mean +2.75) | 0.22 / 0.15 / −0.08 (0.12 / 0.04 / −0.19) | 4,334 (4,317) | 12.2× (12.2×) |
| `H3-weekend-drift` | 18/20 (18/20) | +0.63 (+2.18) | −3.28 to +1.15, mean −1.50 (−1.86 to +2.49, mean +0.45) | 0.18 / 0.12 / −0.02 (0.60 / 0.55 / 0.42) | 824 (708) | 16.4× (15.0×) |
| `H4-equity-issue-shorts` | 5/20 (8/20) | −1.90 (−1.91) | −2.87 to +0.03, mean −1.07 (−3.50 to +0.62, mean −1.56) | −0.27 / −0.28 / −0.33 (−0.27 / −0.28 / −0.33) | 125 (125) | 2.5× (2.5×) |

- **The leak-free controls are much weaker.** H1's control mean went from +1.01 to −1.80 bp
  a day and H2's from +2.75 to −0.55. So round 3's controls were picking up the event's own
  price reaction.
- **H1 passes mostly because its controls fell.** Its own gross mean rose only from +0.70 to
  +1.07 bp, and its stress Sharpe is 0.07.
- **The corrected times removed most of H3's round 3 result.** Gross fell from +2.18 to
  +0.63 bp a day.
- **H4 is unchanged.** Its trades and returns are the same as in round 3. Only its controls
  moved.

## Results — held out, 2021–2025

`H1-unscheduled-drift` was the only variant run, once. Its receipt is dated 2026-10-25 12:11
UTC. The gates use the stress scenario, over 1,255 sessions and 1,292 signals, at a
turnover of 19.6× a year.

| Gate | Needed | H1 (stress) | Passes |
|---|---|---|---|
| Sharpe | ≥ SPY's 0.87 + 0.2 = 1.07 | 0.17 | no |
| Alpha t (Newey-West, 5 lags) | ≥ 2.0 | 0.76 | no |
| Alpha, 2021-01-04 to 2023-06-30 | > 0 | +0.2% a year (t 0.05) | yes |
| Alpha, 2023-07-01 to 2025-12-31 | > 0 | +5.0% a year (t 1.12) | yes |

| Scenario | Total | Sharpe | Alpha a year | Alpha t | Beta | Max drawdown |
|---|---|---|---|---|---|---|
| gross | +17.0% | 0.48 | +4.5% | 1.49 | −0.07 | −13.1% |
| base | +13.4% | 0.40 | +3.9% | 1.29 | −0.07 | −13.7% |
| stress | +4.7% | 0.17 | +2.3% | 0.76 | −0.07 | −15.3% |
| harsh | −0.3% | 0.03 | +1.3% | 0.43 | −0.07 | −16.2% |
| delay | +11.5% | 0.35 | +3.4% | 1.16 | −0.07 | −15.3% |

Stress return by year: 2021 +5.3%, 2022 −0.3%, 2023 +2.7%, 2024 +5.6%, 2025 −8.0%.

**Verdict: H1 fails.** Its stress Sharpe of 0.17 is far below the 1.07 needed, and its alpha
t of 0.76 is far below 2. It was the first of the 27 variant runs in rounds 1–5 and 3b to
reach the held-out years, so none has passed.
