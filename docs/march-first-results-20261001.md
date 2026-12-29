# March-first data acquisition and coverage — 1 October 2026

Root task: **COMPLETE** — the approved 43-case acquisition, raw-SPY reconciliation
and scoped coverage checks are finished. The ML experiment remains **IN PROGRESS**;
no model, label, forecast, strategy return or P&L was computed. Floor stays 223.

This executes the [accepted authorization](protocols/march-first-acquisition-20261001.md)
and [inventory plan](annual-data-plan-20261001.md). No April-or-later stock acquisition,
quote acquisition, paid purchase, account/order endpoint or 2026 price read occurred.
The separately approved raw SPY export covers January–December 2025.

## Result

| Check | Observed result | Meaning |
|---|---|---|
| April training cohort, January–February | 474/503 retained; 453 required | Original first-fold training gate still passes; all 503 saved masks are unchanged |
| March validation, using that first fold's retained list | 1,533/1,533 joint observations; minimum 464 retained stock inputs observed, 451 required | March input availability passes the joint mask; no validation error or model fit was computed |
| May training cohort, January–March | 474/503 retained; 453 required | Second training gate passes independently over 60 sessions / 4,380 decisions |
| Second fold's joint training availability | 4,380/4,380; minimum 463 observed retained stock inputs, 451 required | SPY plus at least 95% of retained stock features are observed throughout |
| Raw SPY reconciliation | All 96,960 regular-session minutes match exactly in OHLC, volume and VWAP | The prior file's values are corroborated against an explicitly raw SIP request; broader execution readiness is not certified |

First-fold stock eligibility still requires **2,705/2,847** observed features;
second-fold eligibility requires **4,161/4,380**. Both use the fixed 95% threshold,
the existing observed-only adjacent completed five-minute bins and historical
cohorts. Both have 29 excluded inputs. No price filling, median fitting or
profitability-based selection was used.

The two retained lists are **not identical**, despite both containing 474 names.
March's historical membership replaces BWA/FMC/CE/TFX with DASH/EXE/TKO/WSM.
WAT and MKTX additionally fall below the unchanged training-coverage threshold in
the longer window; AMP and BR meet it. These are membership/availability changes,
not outcomes-based pruning. All identity-level counts and masks remain in the result.

## Acquisition and storage

- **369 HTTP 200 GETs**, below the fresh 700-attempt cap: 347 stock calls and 22 SPY calls.
- **42 stock cases plus one SPY case** completed through null pagination cursors.
- **770,626 stock bars** and **211,589 SPY minute bars** returned. The stock cases
  cover the prescribed missing historical intervals through March only.
- **22,528,254 compressed raw bytes / 21.48 MiB**, below 64 MiB: stocks 17,888,863
  bytes and SPY 4,639,391 bytes. One gzip copy per response; no derived price cache.
- Minimum monotonic request-start gap **2.100020625 seconds**; maximum **29** starts
  in any rolling minute. No errors, retries, budget increases or source switches.
- Raw SPY contains every **96,960 scheduled regular-session minute** over 250 sessions.
  No missing or duplicate regular keys and zero field differences versus the old file.

Earlier complete stock caches were replayed locally, not redownloaded. The four
old partial annual chains remain preserved and uncredited as completed requests.
The old 20,000-call/4-GiB annual job remains stopped. No cache was deleted.

## Verification and evidence

Artifacts are local, git-ignored under `data/march-first-20261001/`: immutable
`plan.json`, checkpointed `receipt.json`, request-start `attempts.jsonl`, 369 gzip
responses, `result.json`, `batch.py`, `test_batch.py`, `checks.py` and `checks.json`.
The small runner reuses existing credential, parser, calendar, mask and raw-replay
helpers; no production module, new dependency or model platform was added.

- Full new-page hash/length/parameter/cursor replay and structural checks, including
  cross-page uniqueness and date boundaries; completed earlier stock sources replayed.
- **1,006 cohort masks** rechecked by a separate mask-decoding path; all **503** first-fold
  masks match the preserved earlier result exactly. SPY field equality was replayed again.
- **8 offline negative/boundary tests**: complete pagination, request/storage caps,
  HTTP failures, repeated cursor, cross-page duplicate, wrong year and feature boundary.
- **13 existing annual-import/discovery-workflow tests** passed, including history and
  holdout boundaries. Targeted lint/format and Git whitespace checks passed.
- Original source fingerprints, user changes and 23 previous research-history entries
  are preserved; only the research index and study index receive scoped updates.

Non-fatal existing NumPy/pandas deprecation and timestamp-format warnings were seen.
Parsing and validity checks passed; no library upgrade or warning suppression was used.

| Artifact | SHA-256 |
|---|---|
| plan.json | `2b6e9f26fe21a9df67f9044a79fef2edd5d86bfd7c74cb57cfc93b9157e10f3d` |
| receipt.json | `b83d4e73e8247f83fb11e03b1e6a7175b80f7cd58b5b40d67a4c2dbd6a0ee9ff` |
| result.json | `f7a197b1c46bfea4d5aaaf773506bab6eeedee586da05b9603526d077b426e58` |
| checks.json | `4e5f523a17ef67e74b3af4803c7a9a4a0ec96f2db3868065f135fcde1ea596c5` |

## Remaining work

The data-quality workflow keeps acquisition completeness, feature availability,
price-basis corroboration and execution readiness separate. Matching retrospective
values does not prove original arrival/revision fidelity, source-condition eligibility,
historical quotes, borrow or impact. Asynchronous stock closes may still create false
predictability. The earlier stock-VWAP discrepancy and constituent-only exception
remain unchanged; SPY's own VWAP requirements were not waived.

The next data action is **April stock qualification**, using only uncovered intervals
from the saved inventory plan, followed by the remaining chronological fold checks.
This acquisition did not authorize those later cases. Annual stock qualification,
SPY liquidity/exit and quote readiness, ML implementation, registration and economic
testing remain unverified or unperformed. Neither this pass nor the SPY match is
evidence of a profitable intraday strategy or permission to trade/release the holdout.
