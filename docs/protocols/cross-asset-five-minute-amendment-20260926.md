# Five-minute feature sampling — frozen 26 September 2026

This is one development-informed amendment to the September 18
[specification](cross-asset-ml-discovery.md), authorized for a **data-feasibility check
only**. The original specification and September 20 failed coverage result remain
unchanged. No labels, fits, P&L, purchases, orders or 2026 market prices are authorized.
The original comparison floor remains 223; this is not another economic test.

## Research basis and limits

Huddleston, Liu and Stentoft's [author-uploaded February 2021 manuscript](https://www.researchgate.net/publication/343949189_Intraday_market_predictability_A_machine_learning_approach),
Section 2 and Appendix A.1, uses lagged constituent returns and five-minute market
returns. It aggregates cleaned second-level trades/quotes into five-minute intervals,
links securities using CUSIP/CRSP identifiers, filters sale conditions and disciplines
trade prices with quotes. The inspected appendix does **not** establish our precise
endpoint selection, empty-bin handling or maximum price-age rule.

Five-minute sampling therefore has a research basis; the rules below are explicitly
our engineering adaptation, not a replication or an academically optimal threshold.
Alpaca's [aggregation documentation](https://docs.alpaca.markets/us/docs/market-data-faq)
states that non-minute intraday bars aggregate existing minute bars, taking the last
bar's close; empty price bars are not emitted. This does not reproduce the paper's
exchange selection or quote-based cleaning. Native aggregation cannot recover prices
from excluded trades. Current retrospective bars do not prove historical arrival time.

## The single amended rule

At decision time `t`, define `C0` as the last observed eligible minute close within
`[t-10min,t-5min)` and `C1` similarly within `[t-5min,t)`. The candidate input is
`C1/C0 - 1`. Both bins must belong to the same regular session and be nonempty.
Use session-open-aligned, completed, left-closed/right-open five-minute bins. A bar
starting at `t` is unavailable to that decision. Never carry prices across an empty
bin or across sessions. Unchanged prices backed by actual bars are observations,
not evidence of a missing trade.

Freshness: each endpoint must have an observed source minute inside its **own** bin.
Its conservative SIP-time price-age upper bound at that bin's end is at most five
minutes. Where minute data exists, record `bin_end - last_minute_start` (1–5 minutes),
which is an upper bound, not an exact trade age. Where only native five-minute data
exists, only the at-most-five-minute bound is established. The older endpoint is
intentionally a lagged reference: it can be up to ten minutes old at decision `t`.
These are nominal five-minute grid returns, not necessarily prices exactly five
minutes apart; asynchronous closes can create spurious lead–lag predictability.
No stricter age cutoff is selected after seeing coverage, and no freshness claim
about live delivery, original exchange execution time or revisions is made.

Apply the same feature definition to SPY's own-return control. **Keep original
one-minute SPY execution bars, delayed labels, decision grid, flat/exit rules, fees,
cost/delay/liquidity stresses, models, controls and economic gates unchanged.**
All nine historical cohorts/identity boundaries remain frozen. No replacement stocks.
Each member still needs at least 95% training feature coverage; at least 90% of its
cohort must survive. Decision admissibility still requires SPY and 95% of retained
members. No medians/imputation are fitted or applied in this feasibility check.

## Fixed bounded sequence and stopping rules

1. Freeze this document and the machine-readable plan before revised coverage is
   calculated. Preserve original source/code hashes. Reuse the 132 completed
   first-fold baseline members, not partial annual request chains. January–February
   2025 has 39 XNYS sessions and 2,847 scheduled decisions. A member needs 2,705
   observed features; the 503-member cohort needs 453 survivors.
2. Cross-check native raw SIP `5Min` against local minute aggregation for **AAPL,
   AIZ, AZO and BRK.B**, on **January 2 and February 28, 2025**, regular sessions.
   These deliberately cover previously known dense/sparse/class-symbol cases;
   they are not a representative random sample. Compare keys and OHLCV exactly;
   permit only 0.0001 USD absolute rounding difference for aggregated VWAP.
   Preserve pagination to a null cursor, including sparse/empty symbol results.
   Any discrepancy blocks equivalence; report it, do not silently pick a source.
3. If more than 50 verified cohort members fail, even perfect unseen members cannot
   reach 453: park this amended version without more universe acquisition.
   Otherwise obtain only missing members' **January–February five-minute bars**,
   with explicit historical symbol intervals, and evaluate the full first-fold
   cohort. A partial result can establish impossibility, never a full pass.
4. Use historical GETs only on `data.alpaca.markets/v2/stocks/bars`, `feed=sip`,
   `adjustment=raw`, `asof=-`, ascending, fully paginated. Use the already-authorized
   Contextual keys in memory only. Maximum 30 requests/minute, 350 total attempts,
   64 MiB added compressed raw data. Stop on errors/budget exhaustion with evidence;
   no automatic change of feed, paid source, membership, thresholds or dates.
5. A full first-fold pass removes only this training-input coverage obstacle.
   Report joint observed-feature decision coverage and SPY availability, but do
   not infer later-fold, validation/test-month, annual, quote or economic readiness.
   No ML implementation or training follows automatically in this task.

## Pipeline-impact decision

- Decision ID: `five-minute-features-20260926`; accept for feasibility only.
- Current evidence: the original six-contiguous-minute input fails its first-fold
  95%/90% gates; failure is preserved, not relabeled an economic loss.
- Proposed behavior/affected stage: replace only feature observation construction
  during development data qualification; implement later only if separately scoped.
- Advancement effect: more genuinely observed but potentially older endpoints may
  qualify. Gates and denominator are unchanged; data qualification is not edge.
- Valuation/risk and approval/execution: none in this task; all execution rules and
  authorization boundaries remain intact. No trading interface is introduced.
- New risk: asynchronous/staler closes and different source cleaning may produce
  artificial predictability. Retain endpoint-age diagnostics and flag this for any
  future economic interpretation. One inspected year cannot establish durability.
- Necessity: six continuous minutes is stronger than the two endpoint observations
  needed for a sampled return; testing one explicit alternative avoids rejecting
  the broader idea because of that implementation choice.
- Rollback: retain separate immutable amendment, plan and results; no migration,
  overwrite, backfill of old results or production-loader change.
- Verification: session/boundary/missingness tests, raw hash and cursor replay,
  native aggregation cross-check, full denominator or impossibility bound,
  preservation checks and independent review. Failure parks this version; no
  further sampling relaxation is authorized.
