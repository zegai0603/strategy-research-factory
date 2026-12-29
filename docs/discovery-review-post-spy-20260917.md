# Post-SPY discovery review — 17 September 2026

Status: **COMPLETE**. The requested three-lead discovery pass produced **zero nominations**
and no pilot or economic test. The comparison floor remains **223**. The failed
[SPY configuration](spy-gap-development-results-20260916.md) is not inverted, tuned or rerun.

This is a focused prerequisite review, not an exhaustive search or evidence that no
profitable intraday strategy exists. The existing research history was checked first:
earnings elaborates the earlier `stock_events` lead; Treasury month-end is an explicit
revisit; measured closing imbalance is distinct from tested price-only late momentum,
but shares the earlier auction-data limitation. These are not three independent discoveries.

## Decisions

| Universe and mechanism | Decision now | Evidence that would justify reopening |
| --- | --- | --- |
| Historically eligible liquid US stocks: earnings-surprise continuation | Watchlist; historical event inputs not established | First-public-release times, a surprise measure using only then-available information, historical universe membership, and a justified same-session holding window. |
| Historically eligible NYSE stocks: closing-imbalance pressure | Data/execution blocked | A usable historical imbalance feed and a separately approved execution design compatible with its signal window. |
| TLT as a possible expression of Treasury month-end demand | Defer; unresolved instrument/horizon adaptation | Evidence connecting the demand mechanism to a specified cash-session TLT window after our delays and costs. |

Empty parameters and unselected stock symbols are deliberate. No historical stock universe
has been reconstructed from today's survivors, and no arbitrary threshold or timing was
chosen to manufacture a testable candidate.

## Why these leads do not advance

### 1. Earnings-surprise continuation

The hypothesis is gradual incorporation of earnings news, with direction determined by
the surprise—not simply a large opening price move. In the inspected
[Battalio–Mendenhall manuscript](https://home.business.utah.edu/finea/Trading%20the%20SUE%20Manuscript.pdf),
the 1993–2002 sample uses exact announcement times and earnings expectations. Section 3.4
holds positions through the subsequent earnings announcement; intraday entry does not make
its reported result a same-day-exit strategy. Its returns therefore cannot qualify our rule.

Free [SEC submissions APIs](https://www.sec.gov/search-filings/edgar-application-programming-interfaces)
are a possible filing-history input, not a verified first-release calendar or expectations
dataset. A filing timestamp cannot simply be assumed to be the first public earnings release.
The exposed earnings connector describes recent filings and offers no historical as-of/date
bound; the asset-list connector is not proof of historical listed/delisted membership.
Those are capability checks, not successful acquisition of a causal 2025 panel.

No matching event/master files were found in the reviewed local filename inventory.
Stock bars alone do not fill these gaps. Event-time spreads, borrow and delayed-entry
economics remain unmeasured; ETF cost assumptions cannot establish stock execution quality.
First gate: verify a small historical event-data sample before proposing a broad stock screen.
Missing inputs defer this idea; they do not establish negative returns.

### 2. Closing-auction imbalance pressure

The hypothesis uses observable signed demand rather than price momentum. NYSE's
[November 2024 description](https://www.nyse.com/data-insights/the-nyse-significant-imbalance-enhanced-trading-opportunities-at-the-nyse-closing-auction)
places its Significant Imbalance flag at **15:50 ET**. Its separate
[auction-impact study](https://www.nyse.com/data-insights/closing-auction-immediate-market-impact-price-drift-and-transaction-cost-of-trading)
examines **15:55–16:00**. Neither demonstrates our one-/three-minute delayed net returns.

The current engine sets target weights to zero during the last ten session minutes,
beginning at 15:50 on a normal day, and has no closing-auction allocation/fill model.
Consequently these particular signal windows cannot be traded faithfully through the
unchanged path. This is not a claim that all historical imbalance information starts at 15:50.

NYSE offers [historical TAQ imbalance data](https://www.nyse.com/market-data/historical/taq-order-imbalances)
commercially, alongside samples. Its [public analysis tool description](https://www.nyse.com/data-insights/nyse-introduces-closing-auction-imbalance-analysis-tool)
covers a trailing three-month view, not an established free full-2025 panel. No purchase,
trial signup or live viewer was used. First gate: resolve data access and the execution-window
conflict together; free data alone would not make the current simulator suitable.

### 3. Treasury month-end demand

This was already deferred in the [12 September review](discovery-review-20260912.md).
The [Hartley–Schwarz paper](https://rodneywhitecenter.wharton.upenn.edu/wp-content/uploads/2019/12/17-19.Schwarz.pdf)
provides a plausible index/rebalancing-demand explanation, but its 1990–2018 Treasury
return strategy spans days and includes overnight financing. It does not test same-session
TLT exposure. The [Federal Reserve's 3 p.m. observation](https://www.federalreserve.gov/newsevents/speech/brainard20181203a.htm)
concerns a volume spike; that is not evidence of signed buying or a profitable TLT window.

The local 2025 manifest lists TLT bars, so price-data availability is not the central gap.
No inspected source in this bounded pass resolved the timing/instrument mismatch. First
gate: justify that adaptation before selecting an entry time. Do not reuse the paper's
returns or rerun the already-failed TLT auction/CPI configurations as its proxy.

## Pipeline handoff and limits

Keep all three leads visible with the reopening conditions above. No fresh environment,
proposal, variant reservation, signal code, ML/RL machinery or backtest is needed for an
empty shortlist. The maintained history records the review; existing frozen histories and
registrations remain unchanged. No data budget, session boundary, cost assumption or
2026 holdout boundary changes.

This screen does not require published proof that an exact rule is profitable before a
pilot. It does require a plausible tradable window and a credible input path. Here the
missing prerequisites are specific; adding a simulation would not resolve them. Future
review should respond to new evidence or an explicit constraint change, not cycle through
the same deferred leads. The idea-generation skill's evidence-first triage kept readiness
blocks separate from economic failures.

Literature returns were not replicated; stock event coverage, historical auction-feed access,
borrow and executable costs remain unverified. No 2026 market-price data was requested or
opened. Source publication/access dates are not performance sample dates. The history entry's
2025 year-end boundary conservatively includes reviewed local metadata, not a new 2025 test.

Verification completed:

- The maintained history validates with 16 entries; all 15 prior entries are unchanged.
  The new entry has exactly three leads, no selected parameters, and passes holdout filtering.
- `verify(runs/spy-gap-development-20260916)` passes source, data, policy and frozen-history
  checks. That environment still retains its original 14-entry history.
- All 11 `test_agent_workflow.py` regression tests pass. An existing NumPy timedelta
  deprecation warning is non-fatal. These are software checks, not economic trials.
- Final document/history review and `git diff --check` pass. This turn changes only this
  review, the maintained history, and the studies/workflow pointers; it adds no executable code.
