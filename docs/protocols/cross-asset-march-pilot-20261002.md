# Existing-data ML pilot — frozen 2 October 2026

The user's “proceed” accepts the proposed January–February training / March
validation experiment and modeled-cost development diagnostic. This is a new
execution registration, not a rewrite of the original feasibility authorizations.
The root research question remains whether price-only inputs contain an economic
edge. A completed pilot is not completion of that research goal.

## Scope and invariants

Use the [original specification](cross-asset-ml-discovery.md), the accepted
[five-minute feature amendment](cross-asset-five-minute-amendment-20260926.md)
and [unused-stock-VWAP exception](stock-vwap-scope-20260928.md). Reuse completed
local raw sources and the first cohort / retained list from
[March coverage](../march-first-results-20261001.md). No new market-data request,
paid data, broker/account/order access, 2026 prices or holdout release.

Training: January–February 2025, 39 sessions / 2,847 scheduled decisions.
Validation: March 2025, 21 sessions / 1,533 scheduled decisions.
The first cohort has 503 historical security identities and 474 fixed retained
stock predictors, plus SPY's own return. Do not use the second cohort's different
retained list. Replay raw source hashes/cursors; exclude incomplete chains. Restrict
outcome calculations to these three months even where a source covers all 2025.
Do not create duplicate raw or normalized price caches.

Use only observed closes in the two adjacent completed same-session five-minute
bins. Empty bins remain missing; require the original joint observation mask.
Record native endpoint-age bounds and minute-derived endpoint-age diagnostics.
Never forward-fill prices. Labels remain SPY open[t+6]/open[t+1]-1. Record missing
labels separately, without imputing them or interpreting them as cash returns.

Fit the two fixed elastic-net settings and two fixed forest depths using only
January–February. Fit imputation, feature/target standardization and the own-SPY
linear-regression control only on training observations. No within-March fitting,
refitting, extra indicators, feature pruning, random split, RL, or extra settings.
Select one setting per family by March MSE, with the original tie-breaks. Preserve
all five actual fits, four tuning outcomes, own-SPY and zero-forecast controls.
Record installed package versions; use the already-installed scikit-learn rather
than add a dependency or training platform. Fitting/convergence failures stop the
run and remain visible. Exact input/code hashes are frozen before labels or fits.

## Economic diagnostic and interpretation

Report all four settings and controls, not just the chosen settings. Use the
existing SPY engine and prior-five-complete-session liquidity selector, carrying
January–February context into March. Directions persist between five-minute
decisions; request flat at close-15 and retain compulsory final-ten-minute exits.
Use the original reference-size round-trip threshold, integer sizing, fees,
participation, costs, delays and all four scenarios unchanged. Reconstruct cash,
positions, every fill's timing/cost/cap and equity independently, including cash
controls. Save predictions, missingness, fit logs, directions, orders and daily
results compactly, without model pickles. Added pilot artifacts are bounded to
32 MiB; preserve all earlier evidence.

Reserve the original eight comparison slots (four tuning settings, two adaptive
family procedures, own-return and cash): prior floor 223, resulting floor **231**.
Twenty-four scenario simulations are not twenty-four independent discoveries.
Report the existing 9,999-repeat, seed-20260910, five-session circular block
bootstrap for base daily returns and paired differences versus own-SPY. Intervals
and corrected p-values are descriptive on 21 already-examined validation sessions;
they are not valid independent post-selection confirmation.

March is both hyperparameter-selection data and this diagnostic's evaluation
data. Never relabel it as the frozen April test, an annual screen, independent
validation or proof of long-term profitability. Full nine-month economic gates,
quarter consistency and fixed quote readiness cannot pass from this pilot.
Quotes, source-condition cleaning, original arrival/revisions, historical borrow
and impact remain unverified. Modeled costs are unchanged assumptions, not broker
tariff assertions. Asynchronous constituent closes can produce artificial signal.

For bounded triage only, flag a selected family as promising when its March MSE
beats both own-SPY and zero forecasts, its base and worst scenario P&L are positive,
its base P&L beats own-SPY, and all accounting/coverage checks pass. Report each
condition separately. This is not an advancement gate. A flag supports the next
frozen April test with its missing inputs; no flag means stop expanding this
configuration, preserve the result, and distinguish a weak pilot from rejection
of all candle ML, universes or horizons. Do not tune until a winner appears.

## Verification and reproducibility

Leave one offline test file covering future-bar contamination, empty/session bins,
training-only preprocessing, labels/delays, threshold boundaries, persistence,
early closes, flat controls and independent account checks. Reconcile feature
masks to the earlier coverage receipt. Independently recompute consequential
prediction metrics and ledger totals from saved outputs. Re-run the actual pilot
into a fresh directory, verify identical predictions/decisions/daily results,
and run relevant repository tests, lint, formatting and whitespace checks.
Append a dated result to the research history; do not overwrite prior findings.
