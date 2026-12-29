# Constituent VWAP scope correction — 28 September 2026

Decision `stock-vwap-scope`: **accepted by the user's “proceed” on 28 September**
after the explicit proposal to make unused stock VWAP non-blocking and finish the
remaining 371 stocks' January–February 2025 coverage check. This is a disclosed
post-result acquisition-gate revision, not a new predictive rule or a discovered edge.

The original specification, [five-minute amendment](cross-asset-five-minute-amendment-20260926.md)
and [failed native comparison](../five-minute-feasibility-20260926.md) stay immutable.
The 449/549 stock-VWAP differences remain unresolved and are not relabeled equivalent.
The already-inspected 549 timestamps and OHLCV values agreed exactly.

## Exact change and invariants

For **constituent close-return features only**, require exact timestamp and OHLCV
agreement in the frozen eight-symbol-day cross-check. Exclude aggregated stock VWAP
equivalence from that gate because stock VWAP is not an input to the proposed model.
Retain raw VWAP and its discrepancy evidence; forbid introducing it as a predictor
under this exception. No changes to raw data, missingness, feature definitions, source
feed, adjustment or source-identity handling.

**SPY is not covered by this exception.** Its original one-minute bars, required VWAP,
structural validity and dollar-volume selector stay binding. This task reports SPY's
training-feature availability using the existing minute file; it does not certify its
annual execution readiness or waive its VWAP/quote/basis checks.

Each member still needs 2,705 of 2,847 observed training features (at least 95%) across
39 January–February 2025 sessions. At least 453 of the frozen 503 securities (90%)
must survive. Report decision availability requiring SPY and at least 95% of retained
stock features. Reuse the 132 cached profiles without selecting by profitability.
Empty bins remain missing; no price filling, median fitting, labels, model training,
P&L, cost changes, trading or 2026 market prices are authorized. Floor stays 223.

## Acquisition and stopping boundary

Use exactly the 38 remaining batches already fixed in the September 26 plan, covering
the other 371 historical identities, January–February 2025 only. No current-constituent
substitution, wider period, new symbols or whole-year restart. Preserve raw historical
GET responses and complete pagination. Use raw SIP, `5Min`, `asof=-`, ascending order.
Retain the original total budgets: 350 requests and 64 MiB compressed raw, **including
the six prior cross-check requests and 15,058 bytes**. Space requests by at least 2.1
seconds. Use the already-authorized Contextual Alpaca keys in memory only; no credential
output, account endpoints, subscription changes, orders or paid sources.

Write a new plan and receipt before acquisition; reference previous artifacts without
rewriting them. The small adapter may reuse the frozen downloader/profile routines with
a new output directory and two read-only evidence aliases. Its new cross-check receipt
must explicitly mean timestamp/OHLCV equivalence only and retain `vwap_equivalent=false`.
The old all-field check must remain failed, with no passing artifact added to its folder.

Stop on transport, structural, pagination, provenance or budget failure without turning
an incomplete request into an absent stock. A full cohort result is required for a pass.
If fewer than 453 members qualify, park this version without another threshold change.
If it passes, qualify **only first-fold training input coverage**, not annual readiness
or economics. Later periods and execution readiness are the next separately scoped work.

## Pipeline-impact record

- Current contract/evidence: the frozen all-field native check failed only on stock
  VWAP; these close-based features do not consume that field.
- Affected stage/user: research data qualification, not approval or execution.
- Advancement effect: allow the existing fixed remainder acquisition after the
  approved field-specific check; leave the 95%/90% gates unchanged.
- Valuation/risk and execution effect: none; no forecast, position, fill or P&L exists.
- Preserved invariants: cohort/identities, freshness, dates, feature/control definitions,
  SPY data requirements, costs/delays, holdout, audit trail and zero-purchase budget.
- New risk: an unused-field discrepancy could indicate a wider provider inconsistency.
  Exact OHLCV agreement is sample-bound, not a guarantee for all data. Keep structural
  checks and flag source semantics/arrival limitations for later interpretation.
- Necessity: avoids rejecting a close-return idea on a field it does not use, while
  not pretending that the discrepancy has been explained or corrected.
- Migration/rollback: append-only authorization, plan and result. Preserve all prior
  artifacts; rollback means stop using this new decision, not erase the failed test.
- Validation: raw hash/cursor replay, all-member denominator/masks, observed-only
  coverage, field-scoped negative tests, preservation checks and independent review.
