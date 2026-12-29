# First-fold coverage result — 1 October 2026

Root task status: **COMPLETE — independently VALIDATED**.
The approved task is the January–February 2025 first-fold
coverage check, not the broader search for a profitable intraday strategy.

The full 503-member check **passes the unchanged training-input coverage gate**:
474 stocks qualify against 453 required. This removes one data obstacle; it does not
establish predictive power, profitability, annual readiness or executable prices.

## Full-cohort result

The [approved request extension](protocols/first-fold-request-extension-20261001.md)
resumed the exact saved cursor, completed all 16 unfinished batches, and preserved
all earlier raw pages. All 38 original remaining-stock batches are now complete.
The fixed 503 historical identities comprise 132 originally cached members, 220
completed on September 28 and 151 completed by this continuation. No replacements,
future-winner selection or unfinished identities were dropped.

| Check | Observed result | Frozen requirement |
|---|---:|---:|
| Historical cohort fully checked | 503/503 | Entire cohort for a pass |
| Members meeting feature coverage | 474/503 (94.23%) | At least 453/503 |
| Observations needed per member | 2,705 of 2,847 | At least 95% |
| Members below that threshold | 29 | Record, do not replace |
| SPY own-return feature availability | 2,847/2,847 | Observed SPY required |
| Joint admissible training decisions | 2,847/2,847 | SPY plus at least 451/474 retained stocks |

The 39 regular sessions use two adjacent nonempty completed five-minute bins, with
no cross-bin or overnight filling. At every decision at least 463 of the 474 retained
stock features are observed, exceeding the required 451. This is timestamp/observation
availability, not 2,847 independent samples or an assessment of predictive information.
No medians were fitted, missing features filled, labels calculated or models trained.

The 29 failures are AIZ, AMP, ANSS, AZO, BKNG, BR, CPAY, EG, EQIX, ERIE, ESS, FDS,
FICO, GWW, IEX, IT, LII, MLM, MTD, NDSN, NVR, ORLY, POOL, SNA, TDG, TDY, TPL, TYL
and WTW. Their counts and masks remain in `result.json`; AMP still misses by one
observation and no threshold was moved. The original six-minute-rule failure and
unused-stock-VWAP mismatch remain separate, preserved findings.

## Acquisition and storage

- 235 new GET requests; **585 cumulative**, including the prior 350, below 700.
- All new responses HTTP 200, with complete cursor chains and no retries or restarts.
- 547,086 new returned records; together with September 28, 1,349,134 native records.
  Returned records include extended hours; only the frozen regular-session grid is scored.
- **12,542,722 new compressed bytes (11.96 MiB)**; cumulative native raw evidence,
  including the six earlier cross-check requests, is 30,884,485 bytes (29.45 MiB),
  below the unchanged 64 MiB cap. This is not the whole project's footprint.
- New-process monotonic request gaps are at least **2.100047709 seconds**, with a
  maximum 29 requests in a rolling minute. Earlier UTC timing limitations remain.

The extension was frozen at 08:59:54 UTC and ran until 09:08:07 UTC on October 1.
Raw responses retain separate September 28/October 1 retrieval timestamps and hashes.
This is a mixed-retrieval-vintage historical dataset, not a snapshot of original feed
arrival. The cursor succeeded without refetching old pages, but provider revision
fidelity and original arrival times are not established.

Only historical market-data GETs used the previously authorized credentials in memory.
No order, account-setting, subscription or purchase endpoint was used; no 2026 market
prices were requested. No new dependency, production-loader change or model platform.

## Interpretation and boundaries

The approved [constituent field-scope exception](protocols/stock-vwap-scope-20260928.md)
remains narrow: stock VWAP is not a predictor, its 449 sampled discrepancies are
unresolved, and the old all-field gate has not been relabeled a pass. Exact sampled
timestamp/OHLCV agreement is not a guarantee about every provider observation.
**SPY's one-minute VWAP, dollar-volume selection, quote and execution requirements
remain binding**; its reported feature availability does not certify those other uses.

Nominal five-minute closes may be asynchronous and differ in trade-price age. A full
coverage pass cannot rule out artificial lead–lag predictability, source-cleaning bias,
stale features or unprofitable turnover. The research comparison floor stays 223:
zero new economic comparisons, labels, fits, simulations, paid purchases or orders.

The next separately scoped prerequisite is remaining-period/later-fold data and SPY
execution-input qualification under the existing specification. This result does not
authorize a whole-year restart, strategy tuning, training or an economic run. Preserve
the first-fold result and reuse acquired evidence in any subsequently approved work.

## Reproduction and verification

Local evidence: `data/first-fold-coverage-20261001/`. The new plan binds the original
plan, stopped receipt, old evidence and authorized code before requests. `attempts.jsonl`
records every new attempt before sending; `receipt.json` and 235 gzip pages retain
responses, hashes, parameters, exact cursor lineage and monotonic timing. `result.json`
stores every member's count/mask and the SPY/joint result. `resume.py verify` replays
the stopped run and all new complete chains without any HTTP requests.

Preflight review caught a failure-path audit gap that could skip saved malformed
payloads without cursors. Before freezing or acquisition, raw integrity checks were
made unconditional for every saved page and fixed parameters checked for every
attempt, including failures. Offline regression tests also cover exact continuation,
cumulative budgets, HTTP failure, cursor loops, invalid prices and no overwrite.

`checks.py` records 104 passing repository/boundary/transport tests, lint/format,
offline lock, history holdout filtering, whitespace and preservation checks in
`verification.json`. The independent final reviewer reproduced all 503 masks, the
SPY/joint result, source/cursor integrity and budgets, reran the 104 tests and returned
**VALIDATED**, with no mandatory correction. All 360 bound source hashes, 77 unrelated
protected paths and 22 prior history entries were preserved. Independent evidence and
the final verdict are saved in `executor-audit.json` and `independent-validation.json`.
These checks
support this data result only; annual, later-fold, quote, execution and economics
remain unverified.

Plan SHA-256: `5239f83dd15962ff4a0288a3a6ca3955419cdd8e485c73fe689060386ee668ab`.
Receipt SHA-256: `0f85888920b42a0615bd58cfd5b26392600798b0c897713fa3d177658bbe6e8e`.

Ponytail kept the implementation local and reused frozen structural/feature routines;
the data-quality checks retained the full denominator and missingness evidence, and
financial QA required independent review without changing advancement thresholds.
