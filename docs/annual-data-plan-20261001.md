# Remaining 2025 data: inventory and acquisition plan — 1 October 2026

Inventory/plan status: **COMPLETE**. Acquisition under this plan: **NOT STARTED**.
The ML experiment remains **IN PROGRESS**, with later-fold data and implementation
unverified. No HTTP requests, credentials, labels, models, returns or P&L were used
in this inventory. The comparison floor remains 223. No 2026 prices were read.

## What can be reused

The offline replay checked compressed/raw hashes, lengths, request parameters,
pagination tokens, unique ascending timestamps and requested date boundaries.

- Original annual stock cache: **1,427 pages / 13,578,103 bars / 276.39 MiB**.
  **136 complete** symbol request chains can be reused and aggregated locally.
  This includes APP, COIN, DASH and DDOG, which were outside the original first-fold
  membership. Completing a request does not certify annual feature coverage or
  OHLC/price-basis quality.
- **Four incomplete** annual chains: DELL, DG, DGX and DHI. Their latest saved
  timestamps reach October 22, August 4, June 24 and February 7 respectively.
  Preserve these pages; do not classify their unrequested tails as absent trading.
  The plan conservatively credits only completed request intervals. Some cached
  one-minute prefixes therefore overlap newly proposed five-minute requests.
- Completed native five-minute cache: **38 chains / 371 identities / 579 pages /
  1,349,134 bars / 29.44 MiB**, covering the January–February intervals, including
  historical symbol boundaries. Together with the earlier cache, the existing
  [first-fold check](first-fold-coverage-20261001.md) already qualifies 474/503 inputs.
- Existing SPY file: **96,960 unique minute bars over all 250 scheduled 2025 sessions**;
  **zero missing regular-session minutes in every month**. Hash and structural checks
  pass. Its manifest still says connector-default adjustment is unverified. Preserve
  this file for reconciliation with an explicit raw SIP export, rather than calling
  its execution price basis verified.

## Exact missing-data plan

Use the existing nine historical training-cutoff cohorts: **503 members per fold,
517 distinct identities**. Each identity is required from January through its last
applicable test month, clipped to the existing raw-symbol intervals. FI/FISV and
SQ/XYZ retain their permanent identities; PARA and PSKY remain separate. Removed
stocks are not replaced, and the first fold's 474 retained inputs are not reused as
the annual universe.

Subtract completed annual and January–February native request intervals, then split
uncovered stock ranges by calendar month and group at most ten symbols sharing
exactly the same range. The resulting plan contains **389 stock bar cases** plus
**one raw one-minute SPY case**. A case is a paginated request chain, not one HTTP call.

| Month | Missing stock symbol intervals | Batched cases |
|---|---:|---:|
| January | 9 | 3 |
| February | 8 | 1 |
| March | 379 | 38 |
| April | 379 | 38 |
| May | 377 | 38 |
| June | 377 | 38 |
| July | 377 | 38 |
| August | 378 | 40 |
| September | 375 | 38 |
| October | 375 | 39 |
| November | 374 | 40 |
| December | 372 | 38 |

Stock requests use `5Min`, SIP, `adjustment=raw`, `asof=-`, ascending order and a
10,000-record limit with explicit continuation tokens. SPY uses the same basis
with `1Min`, January–December 2025, retaining VWAP for execution and liquidity
checks. Do not redownload the 136 completed annual stock chains or fill data gaps.

## Bounded next acquisition

Recommend the **March-first batch**: the 42 stock cases ending before April 1
(including uncovered earlier history for later-cohort members), plus the one
raw SPY case. This covers **8,271 stock member-sessions**. Based on actual native
January–February page/byte use, estimate **331 stock HTTP calls / 16.83 MiB**.
Reserve an additional 100 calls and 16 MiB for SPY and operational overhead; those
allowances are conservative planning assumptions, not measured SPY forecasts.

Proposed fresh hard stops: **700 total bar HTTP attempts, 64 MiB new compressed
responses, at least 2.1 seconds between request starts and below 30 requests in any
rolling minute**. Count retries and failures. Stop and retain a partial receipt on
any cap, access error, repeated cursor or data-integrity failure. These are **new
proposed limits**: the previous 700-call authorization applied to January–February
only and is not automatically transferable to March or SPY's annual export.

Recheck March feature availability and the next training-cutoff cohort before
continuing to April. Apply the frozen 95% training-feature and 90% membership
survival gates independently to each fold; preserve all exclusions and unknowns.
The joint-decision mask still needs SPY plus at least 95% of retained stock inputs.
No coverage failure authorizes lowering a threshold or choosing better-performing
stocks. Annual qualification remains required before the full economic experiment.

For planning the whole remainder, scaling 79,648 uncovered member-sessions gives
**3,188 stock calls / 162.06 MiB**. With the same SPY/operational allowance and a
50% planning margin, proposed eventual full-remainder hard stops are **5,000 bar
attempts / 288 MiB new compressed responses**. The March-first batch is contained
within, not additional to, that estimate. These estimates can be wrong: page fill,
extended-hours activity and monthly splitting may differ. No whole-year restart
has been launched. The old annual 20,000-call/4-GiB plan remains stopped.

The nine prescribed two-second SPY quote windows are unrequested in the annual
journal. Existing gap-study/catalogue windows are different and are not substitutes.
Keep this separate advancement check deferred until relevant; proposed allowance
is 20 attempts / 2 MiB. Do not replace failed windows. A missing quote check does
not establish that an otherwise authorized modeled-cost diagnostic cannot run.

## Evidence and limitations

Inspectable code: `data/annual-coverage-plan-20261001/inventory.py`.
Machine-readable inventory, source hashes, cohorts, exact cases and estimates:
`data/annual-coverage-plan-20261001/inventory.json`. Both are local, git-ignored
research artifacts; this Markdown report is the reviewable project record.

Run the inventory once into a fresh output folder; its exclusive output prevents
overwriting evidence. The embedded check is repeatable:

```sh
.venv/bin/python data/annual-coverage-plan-20261001/inventory.py --self-check
```

Verification: full offline raw-page/cursor replay; interval/month-boundary self-checks;
an independent daily-set reconciliation against all historical raw-symbol ranges;
no duplicate planned days, no overlap with credited complete caches and no 2026
request ranges; SPY calendar/key/hash checks; targeted Ruff lint/format and Git
whitespace checks. Existing research results and protocol thresholds are preserved.

The data-quality check keeps acquisition completeness separate from observed feature
coverage. Latest bars still do not establish original feed-arrival/revision fidelity,
source-condition eligibility or synchronized tradability. The constituent VWAP
exception remains limited to its approved close-only predictor use; it does not
waive SPY VWAP, execution quality or future-fold coverage. Models, full annual
price-quality checks, execution reconciliation, quotes and net economics are unverified.

The next action is to approve and execute the **March-first acquisition with the
fresh 700-attempt / 64-MiB limits**, then apply the existing coverage gates. No new
model family, trading rule, infrastructure platform or paid source is proposed.
