# First-fold coverage continuation — 28 September 2026

Root task status: **BLOCKED — remaining-stock coverage check incomplete**.
The authorized run stopped at its cumulative 350-request ceiling. Increasing that
ceiling to 700 has been proposed but **not approved or applied**. This is neither a
whole-universe coverage failure nor evidence against the strategy's economics.

## Authorized change and result

The [separate field-scope decision](protocols/stock-vwap-scope-20260928.md) accepts
the already-observed timestamp/OHLCV agreement for constituent close-return features
only. The old all-field check remains failed: 449 stock-VWAP discrepancies are still
unresolved. Stock VWAP cannot become a predictor under this exception; SPY's one-minute
VWAP, selection and execution checks are not waived. No freshness or coverage gate changed.

The frozen continuation covers the same 371 remaining historical identities in 38
batches, January–February 2025 only. Acquisition added 344 successful historical GET
responses, which together with six earlier cross-check requests exhaust the 350 ceiling.
All responses were HTTP 200; the stop was local, not a provider rate-limit rejection.
Twenty-two batches finished, the next has two saved pages and a non-null cursor, and
15 batches have not been requested. Raw responses, hashes, parameters and cursors remain
available; no implicit retry, restart or overwrite occurred.

| First-fold member status | Count |
|---|---:|
| Previously cached, completely checked | 132 |
| Newly completely checked | 220 |
| Total completely checked | 352 |
| Passing the unchanged member-coverage rule | 331 |
| Failing that rule | 21 |
| Unresolved, not counted as failures | 151 |

Each member still needs at least 2,705 of 2,847 observed two-bin features across 39
sessions. The complete cohort needs 453 of 503 survivors. With 21 known failures,
the optimistic maximum remains 482; qualification is therefore **unresolved**.
The acquisition-order subset is not a random sample or an estimate of final survival.
No full-result artifact, SPY/joint whole-cohort qualification, labels, model training,
P&L, purchase, order or 2026 price read was produced. Comparison floor remains 223.

Failures so far: AIZ, AMP, ANSS, AZO, BKNG, BR, CPAY, EG, EQIX, ERIE, ESS, FDS, FICO,
GWW, IEX, IT, LII, MLM, MTD, NDSN and NVR. Unfinished pagination is never used to
classify a stock as missing or to remove it from the frozen universe.

## Storage, pacing and evidence limits

New compressed raw data: **18,326,705 bytes (17.48 MiB)**. Including the prior native
cross-check: 18,341,763 bytes, below the unchanged 64 MiB raw-data cap. This is not
the whole project's storage footprint. The receipt contains 802,048 returned records,
including the partial batch; structural coverage qualification uses completed chains only.

The immutable downloader enforces a 2.1-second delay using a monotonic clock, but
does not save monotonic timestamps. UTC receipt gaps have a minimum of 2.020877 seconds
and four are below 2.1 seconds. The maximum observed rolling 60-second count is 29.
Exact monotonic spacing cannot be independently reconstructed, and the cause of the
short UTC gaps is not established. The initial audit assertion requiring UTC gaps of
at least 2.09 seconds failed; the diagnostic now preserves these gaps explicitly and
checks the observed below-30/minute envelope, without claiming exact-spacing proof or
altering the frozen downloader, acquisition plan or scientific rules.

## Resume boundary

The next required user decision is whether to raise the **local cumulative** request
ceiling from 350 to 700 for these same missing pages. This does not change Alpaca's
plan, rate limits, account settings or permissions, and does not authorize purchases
or trading. It would allow up to 350 additional GETs, still stop once complete, retain
the 64 MiB cap and unchanged request pacing, and preserve every existing response.
The existing downloader is intentionally non-resumable: an approved continuation needs
an append-only receipt and exact cursor reuse, not an edit to this frozen plan or a
fresh allowance that forgets earlier requests. No such continuation is implemented.

[Alpaca documents](https://docs.alpaca.markets/us/v1.1/reference/stockbars) a maximum
page size, not guaranteed fullness, and requires following pagination tokens. More
requests reflect transport pagination, not extra symbols, dates or strategy variants.
Requests consume the account's applicable market-data rate allowance while running;
the endpoint returns 429 if that allowance is exceeded. No account-wide activity or
billing configuration was queried. A larger local ceiling cannot guarantee completion
or a passing coverage result.

## Reproducibility

Local evidence: `data/first-fold-coverage-20260928/`. `plan.json`,
`continue_check.py`, `test_continue.py` and field-scoped `cross-check.json` were frozen
before acquisition. `rest-receipt.json` and 344 gzip responses preserve the stopped
run. `audit.py` and `data-audit.json` replay raw hashes and cursor chains, structural
checks and observed-only masks for completed identities, keeping partial identities
unresolved. The original 132 profiles and all prior negative findings are preserved.

New plan SHA-256: `394ef663382a92495d8999a4555baadfa70c38bb2cd997728c4f211e2b709f18`.
Receipt SHA-256: `1c6dee4fb306f29afcbcba9a3e99b70b3c39f9281494d27d3ca83d59f66ffc35`.
Verification commands and preservation checks are recorded in `verification.json`.
Independent review is recorded separately; it cannot turn incomplete acquisition into
a completed root task or qualify profitability. Later-fold, annual, quote and economic
checks remain outside this continuation.
