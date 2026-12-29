# First-fold request extension — 1 October 2026

Decision `first-fold-700`: accepted by the user's “proceed” after the explicit
proposal to raise the cumulative ceiling from 350 to 700 historical GET requests.
This changes only acquisition capacity. It does not change Alpaca's plan or limits.

Resume the [stopped run](../first-fold-coverage-20260928.md) from its exact saved
pagination cursor. Preserve its 344 pages and receipt plus the six earlier native
cross-check requests: **350 requests and 18,341,763 compressed bytes already used**.
Allow at most 350 additional attempts; stop once all fixed cases finish, even below
700. Never reset the cumulative count, overwrite old evidence or redownload finished
pages. If the saved cursor fails, stop with evidence rather than silently restart.

Keep the same 38 original batches and 371 identities, of which 22 batches/220
identities are complete and 151 identities remain unresolved. Only January–February
2025 raw SIP five-minute bars, `asof=-`, ascending pagination, through historical
GET `data.alpaca.markets/v2/stocks/bars`. No wider dates, new names, paid source,
account/plan changes, orders, labels, models, P&L or 2026 market prices.

The 64 MiB cumulative compressed-raw cap includes all earlier cross-check and
continuation pages. Preserve the 2.1-second monotonic throttle and below-30/minute
rate; record monotonic request timestamps for this new process. Earlier UTC timing
limitations remain disclosed, not retrospectively repaired. Authorized Contextual
keys may be read in memory only; no secret output or environment edits.

Freeze a separate plan, source/old-evidence hashes and new code before the first
request. Append a new receipt and raw pages; reference old pages without copying.
Reuse existing structural/feature checks. Stop on HTTP, schema, structural, cursor,
provenance or budget error; retain partial evidence without treating it as missing
trading. Check the unchanged impossibility bound after completed batches and stop
if more than 50 of 503 members fail. A pass requires the entire cohort.

Scientific invariants: [the approved constituent field scope](stock-vwap-scope-20260928.md)
and [five-minute observation rule](cross-asset-five-minute-amendment-20260926.md),
2,705/2,847 observed features per member, 453/503 survivors, no imputation, binding
SPY checks and unchanged costs/delays/holdout. Report SPY and joint decision coverage
only if complete. Even a pass qualifies only first-fold training-input availability.
No annual or economic qualification and no automatic next-phase implementation.

Pipeline impact: acquisition can finish the same test; selection, valuation, risk,
approval and execution behavior do not change. The reason is smaller-than-estimated
response pages, not selective expansion after returns. Risks are additional API
usage/storage and mixing retrieval vintages; all pages retain retrieval timestamps,
identity, parameters, hashes and cursor lineage. No historical snapshot consistency
or original arrival-time claim is introduced. Rollback means stop using the extension,
not delete prior findings. Verify quotas, exact continuation, error/no-overwrite paths,
raw/mask replay, preservation and independent review before reporting completion.
