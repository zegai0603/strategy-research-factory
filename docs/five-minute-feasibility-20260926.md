# Five-minute feasibility check — 26 September 2026

Root task status: **COMPLETE — bounded feasibility check, independently VALIDATED**.
The check reached its frozen stopping condition. **The dataset remains BLOCKED;
no ML or economic test ran.** This completion does not qualify the annual experiment.

The amended observation rule improves cached coverage, but the native-bar cross-check
fails on stock VWAP. All sampled timestamps and OHLCV agree exactly. This is not a
failed close-return hypothesis, nor proof that free data is unsuitable.

## What was fixed and why

The [separate amendment](protocols/cross-asset-five-minute-amendment-20260926.md)
was frozen at 09:03:20 UTC before revised coverage or new requests. It replaces only
the six-contiguous-minute feature requirement with two nonempty adjacent completed
five-minute bins. Each endpoint must originate inside its own bin, giving a source-bin
age upper bound of at most five minutes at that bin's end. No empty-bin or session
carry-forward. The older endpoint can be ten minutes old at the decision; asynchronous
stock prices can generate apparent predictability.

The [reference manuscript](https://www.researchgate.net/publication/343949189_Intraday_market_predictability_A_machine_learning_approach)
supports five-minute aggregation, not this exact freshness/missingness policy. Its
cleaned TAQ data differs from provider OHLCV. This is a development-informed engineering
adaptation, not a replication or an independent out-of-sample result. Historical
arrival, late revisions and exact trade-time freshness remain unverified.

Historical membership, 95% member coverage, 90% universe survival, SPY-only trading,
one-minute SPY execution data, labels, costs, delays, controls and economic gates stay
unchanged. The original specification and failed September 20 result are preserved.

## Cached first-fold result

Replayed all 132 previously completed baseline members from their original hashed raw
pages. Partial request chains were excluded. The 39 January–February 2025 sessions
contain 2,847 scheduled decisions; a member must have at least 2,705 observed features.
The existing annual raw pages were read for integrity replay before extracting those
months; history therefore conservatively records a December 31, 2025 evidence boundary.

| Rule | Passing members | Failing members |
|---|---:|---:|
| Original six contiguous minutes | 56 | 76 |
| Amended two observed five-minute bins | 125 | 7 |

Every originally admissible decision remains admissible. No price, return or missing
feature was filled. Failures: AIZ 2,548; AMP 2,704; ANSS 2,665; AZO 780; BKNG 2,146;
BR 2,688; CPAY 2,637 observed features. AMP misses by one; the threshold was not moved.

The full cohort still needs **453 of 503** members. The 371 unchecked members cannot
be presumed to pass: 496 possible survivors is only an optimistic bound, not a result.
This nonrandom, acquisition-order subset does not estimate whole-universe success.

Freshness diagnostic, across 398,941 observed regular-session stock bins: the source
minute gives upper age bounds of 1/2/3/4/5 minutes in respectively
372,889 / 17,905 / 4,971 / 2,118 / 1,058 bins. These count observed bins, not trades or
independent samples. Contributing-minute counts are also saved per member. A full
five-minute bin can hide sparse minutes; the amendment does not make those minutes exist.

## Native aggregation cross-check and stop

Six read-only historical SIP requests, 09:03:22–09:03:32 UTC, covered AAPL, AIZ, AZO
and BRK.B on January 2 and February 28. Pagination reached a null cursor for both
batches. Requests were at least 2.100202 seconds apart; only **15,058 compressed bytes**
were added as raw market data. No account, broker, order, subscription or key-setting
endpoint was called. Credentials stayed in memory. No 2026 market prices were read.

- All **549/549 timestamps and OHLCV** agree exactly between native `5Min` bars and
  local aggregation of the previously acquired `1Min` bars.
- **449/549 VWAPs** differ beyond the frozen 0.0001 USD absolute tolerance, affecting
  all eight symbol-days. The largest difference is 3.325363847 USD (AZO, January 2,
  09:30 ET). This is not explained by the allowed rounding tolerance.
- Example: AAPL's January 2 09:30 bin is 248.043253197 USD locally versus
  248.075395 USD natively, while its OHLCV is identical.
- The acquisition gate remains failed. No remaining-universe request, annual
  acquisition restart, model implementation, label calculation or economic run followed.

[Alpaca's current documentation](https://docs.alpaca.markets/us/docs/market-data-faq)
describes larger intraday bars as aggregations of minute bars, with volume-weighted
VWAP. It also explains that a minute VWAP's eligible volume can differ from the
reported total volume. Exported OHLCV does not expose all those internal quantities.
The exact cause of the observed discrepancy is **unresolved**: internal weighting,
provider implementation and snapshot revisions were not independently distinguished.
Do not present a plausible explanation as a verified cause.

## Judgment and exact next action

There is a flaw in our cross-check design: it made **stock VWAP**, which the close-return
features do not use, a blocking condition for those features. That does not justify
changing the frozen criterion after seeing it fail, but it does mean this failure must
not eliminate the underlying idea. The sampled feature closes agree, and no return or
P&L has been selected on.

The smallest sensible next action is a separately recorded **field-level data-contract
decision**: consider allowing constituent close-feature qualification to depend on
timestamp/OHLCV agreement, retain stock VWAP discrepancy as unresolved metadata, and
leave SPY's one-minute VWAP-dependent execution/selection checks fully binding. This
would be a post-result acquisition-gate revision, not a discovered edge; it requires
explicit authorization and has **not** been applied. Alternatively, reconcile native
VWAP semantics with the provider before changing any gate. Neither path warrants paid
data, RL, a new platform or a freshness/coverage threshold search.

Only after that decision could the fixed January–February remainder check resume.
Even a whole first-fold pass would not qualify the annual panel, later folds, quote
readiness or profitability. Keep the distinct outcomes: unresolved provider-field
semantics, partial input-coverage improvement, and completely untested economics.

Proposed pipeline decision `stock-vwap-scope`: **user decision required, not applied**.
It would change only the data-acquisition advancement gate above, preserving every
predictive, risk, execution and approval rule. Its benefit is avoiding rejection on an
unused field; its risk is overlooking a wider provider inconsistency. Retain exact
timestamp/OHLCV checks, preserve the failed receipt, prohibit stock VWAP as a feature,
and require a separate SPY VWAP check before any downstream use. A new append-only
decision/receipt would supersede, never overwrite, this blocked version.

## Reproducibility and preservation

Evidence directory: `data/five-minute-feasibility-20260926/` (local, gitignored).
`plan.json` fixes source hashes, all 503 identities, cases, budgets and code before
results; `subset.json` records per-member counts, packed masks and age diagnostics;
`cross-receipt.json` plus six gzip pages preserve requests and raw responses;
`cross-discrepancies.json` records every field comparison and selected exact examples.
No old evidence was deleted, duplicated into a new annual dataset or overwritten.

Offline reproduction from the project root:

```sh
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python data/five-minute-feasibility-20260926/test_check.py
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python data/five-minute-feasibility-20260926/check.py subset
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python data/five-minute-feasibility-20260926/diagnose_cross.py
```

`check.py cross-check` intentionally raises on the frozen VWAP criterion; the diagnostic
records the failure without bypassing it. Do not rerun `freeze`/`fetch`, modify the
frozen code or resume the old annual downloader. Final verification checks are recorded
in `verification-final.json`; `independent-validation.json` records the exact validator
verdict. Fresh checks passed: 82 repository tests, nine boundary tests, lint, formatting,
lockfile and whitespace checks; 72 protected files and all 20 earlier history entries
remain unchanged. Actual HTTP-error/budget-exhaustion paths were inspected but not
executed. Full-cohort/joint coverage, annual equivalence and historical arrival remain
unverified. No UI, build, type-check or migration workflow was changed or required.

The evidence/data-quality skills kept sampling support, data usability and economic
claims distinct. Ponytail kept this a one-off audit using existing packages and raw
files; no production adapter, model dependency, scheduler or platform was added.

Frozen plan SHA-256: `e91151c3d6f986eccbe40ef6f75eea3fb7e5b1ae3749fcac5df02e96384b8a92`.
Original protocol SHA-256: `35869cde2c8552f034cf0ce403da2dc5e054a2b0be0e9d30c2ab41fd783bb5b3`.
