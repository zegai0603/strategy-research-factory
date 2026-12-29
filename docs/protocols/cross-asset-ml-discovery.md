# Price-only cross-asset ML discovery — 18 September 2026

Preparation status: **COMPLETE**. Experiment status: **BLOCKED — required historical
inputs/access are not established; models are not implemented or trained**.
The user authorized a data-feasibility check and a fixed research specification, not
training, purchases, a holdout release or trading. This document freezes the scientific
choices below; it is not a checksummed execution registration with complete inputs.
The comparison floor remains **223** and no economic comparison was performed.

## Evidence and decision

Verdict: calibrated to **continue research**, not ready for an economic run. Replacing
missing constituents with today's winners or the five local ETFs would be too lenient;
interpreting missing access as a failed trading hypothesis would be too harsh.

The main reference is Huddleston, Liu and Stentoft,
[Intraday Market Predictability: A Machine Learning Approach](https://doi.org/10.1093/jjfinec/nbab007),
Journal of Financial Econometrics 21(2), 2023, pp. 485–527 (online 2021).
The [author-uploaded February 2021 manuscript](https://www.researchgate.net/publication/343949189_Intraday_market_predictability_A_machine_learning_approach)
provides the inspected methodological detail: Section 2 uses five-minute SPY returns
and lagged constituent returns, TAQ history through October 2016 and historical CRSP
membership; Section 2.3 and Section 3.3 evaluate a spread-sensitive no-trade rule;
Section 3.4 examines training windows. This supports the method family, not present-day
retail profitability. Bid–ask-spread deductions do not verify our delay, impact, fees or borrow.

This is a **2025 method adaptation**, not a numerical replication of the paper.
The shorter sample, delayed executable-return label, universe refresh, missingness policy,
restricted model budget and existing simulator are our predeclared design choices.
They are not parameter values established as optimal by the paper. No earnings, news,
factor-zoo, analyst, fundamental, overnight or order-book predictive inputs are used.

Related research: [Chinco, Clark-Joseph and Ye](https://doi.org/10.1111/jofi.12733)
supports sparse cross-stock prediction, but its one-minute horizon is not evidence for
our delayed trades. [Kolm, Turiel and Westray](https://doi.org/10.1111/mafi.12413)
requires granular order-flow inputs and studies very short effective horizons; it is
not a substitute for missing candle inputs. The previously recorded factor-portfolio ML
lead remains distinct; none of these studies is a completed local ML backtest.

## Feasibility receipt

Checks used file inventory, the annual manifest, Parquet metadata, symbol/timestamp keys
and SHA-256 hashes. No new signal, model, target return or strategy P&L was computed.
No 2026 market-price file or request was used.

| Required input | Evidence inspected | Decision |
|---|---|---|
| SPY minute prices | `data/recent-2025/SPY.parquet`: 96,960 rows over 250 observed dates, January 2–December 31, 2025; no duplicate/null keys; hash matches manifest | Structurally available, not a full price-quality or arrival-time certification |
| Broad stock minute panel | Saved Parquet basenames across `data/` are SPY, QQQ, IWM, TLT, GLD and USO only | Missing; ETFs are not constituent-stock inputs |
| Historical membership and security identities | No constituent/membership/security-master/holdings-named local input found; existing policy also records the missing stock master | Not established; filename search is not proof that no external source exists |
| Historical execution quotes | Existing files are selected readiness windows, not continuous quotes at this experiment's decisions/fills; new SPY probe failed | Missing for measured execution claims; modeled costs remain assumptions |
| Price basis/revisions | Annual manifest says connector-default adjustment was not independently verified | Verify raw/comparable intraday prices and symbol mappings; historical arrival/revision fidelity remains a separate limitation |
| ML workflow | Existing runner has no registered cross-asset ML family or training/feature pipeline | Implementation required after data feasibility; no new runner was built |

The same key/hash check found QQQ/IWM/TLT at 96,960 rows each and GLD at 96,958,
all on 250 observed dates with no duplicate/null keys. Their hashes match the manifest.
These counts do not mean all shared dates are complete. The GLD gaps must not remove
SPY observations from an unrelated stock-input experiment.

Live probes on September 18, all bounded to development data:

| Provider/read | Fixed request | Actual response |
|---|---|---|
| Alpaca SIP minute bars | AAPL, MSFT, SPY; 2025-01-02 15:00:00–15:05:00 UTC; `asof=2025-01-02`, ascending, limit 100 | Internal error, MCP -32603; no bars returned |
| Alpaca SIP quotes | SPY; 2025-01-02 15:00:00–15:00:01 UTC; same as-of, ascending, limit 100 | Internal error, MCP -32603; no quotes returned |
| Simplified bar retry | AAPL only; same five-minute window/feed; no as-of argument, ascending, limit 10 | Same internal error; no bars returned |
| Financial Datasets historical fund holdings | SPY, `as_of=2024-12-31`, equity, limit 3 | Provider reports balance $0.00 and requests credits; no holdings returned |

AAPL/MSFT were connector test symbols, not an approved historical universe. No credits
were purchased. Neither the cause of the Alpaca errors nor its full-year availability
was established. A fund's retrospectively reported holdings would also need effective
and public-availability dates; a holdings date alone is not a causal index-membership record.

The [official bar API](https://docs.alpaca.markets/us/reference/stockbars) documents raw
adjustments, entity mapping via `asof`, and pagination. The exposed connector lacks an
explicit adjustment or page-token argument. Its as-of argument maps symbols; it does
not certify what bar revisions were visible historically. Full acquisition must prove
coverage, retain failures and split capped intervals without losing boundary records.
Do not switch to IEX or silently interpret a capped/failed response as missing trading.

S&P documents [historical constituent data](https://www.marketplace.spglobal.com/en/datasets/s-p-dow-jones-indices-via-xpressfeed-%28116%29),
but an entitled, usable zero-purchase-cost export was not established here. This is not
a claim that a free reconstruction is impossible. A public reconstruction would require
its own dated-source and completeness audit before use.

## Frozen experiment

Question: do past stock returns add predictive and net economic value beyond SPY's own
past return, under the existing retail execution constraints?

### Universe and data contract

- Trade **SPY only** in this first reference experiment. Use constituent stocks as
  signal inputs, not positions. This tests one mechanism, not the best ticker in the market.
- Development interval: January 1–December 31, 2025 only. January–August 2026 remains
  reserved under `config/discovery_policy.json`; no later 2026 prices are in scope either.
- Use historically effective S&P 500 membership known by each fold's training cutoff.
  Freeze that list through its validation and test months. Preserve permanent security
  identity, effective symbol intervals, additions, removals and delisted names. Do not
  impose exactly 500 securities, select current constituents or rank by future returns.
- Membership rows need security ID, symbol, effective start/end, source and the time
  the membership information became public. Unknown availability blocks causal membership
  claims; there is no automatic waiver from the earlier SPY-gap study.
- Prices need security ID, symbol, UTC minute-start timestamp, OHLCV (also VWAP for
  SPY's existing dollar-volume selector), feed, adjustment,
  request range/retrieval time and hash. Retain raw responses and pagination/cap evidence.
  US cash sessions and early closes come from the exchange calendar, not a weekday rule.
- Validate uniqueness, price units/OHLC consistency, nonnegative volume, session coverage,
  splits/name changes, stale/missing intervals and eligible source trade conditions before
  outcome calculations. Never forward-fill an executable price or make a missing label zero.
- Within each fold, retain stock predictors with at least 95% observed training feature
  values; require at least 90% of the frozen membership to survive this check. Otherwise
  the fold is data-blocked. Fill remaining feature gaps with training-only medians, not
  later prices. At a decision require SPY data and at least 95% of retained stock features
  observed. Record all exclusions; do not replace difficult stocks with better performers.
  An inadmissible decision requests flat, not continuation of a stale forecast. Missing
  SPY observations cannot fill that exit; unresolved positions remain accounting failures.
- Latest historical bars can support retrospective development, not a claim of exact
  historical feed arrival. Raw-price/entity verification is required; arrival/revision
  fidelity, historical borrow and impact remain explicit execution-readiness limitations.

### Observations, labels and timing

One synchronized observation per five-minute decision, shared across all stock inputs.
At minute-start `t`, use only completed bars: each input is
`close[t-1] / close[t-6] - 1`, requiring six observed contiguous same-session minute bars
with consistent price basis. Include SPY's identical lagged return. No indicators, ticker
ID feature, additional lags, time filters selected from results, or alternative horizons.

The target is the SPY reference-price return `open[t+6] / open[t+1] - 1`: a five-minute
interval starting after the normal one-minute delay. These future prices are labels only.
They are not fill guarantees; the simulator determines actual fills, costs and partials.
Do not train on the immediate future five minutes and claim those returns after a delay.

Decision times run from open+10 through close-20 minutes inclusive, every five minutes.
Send a flat instruction at close-15; preserve the engine's compulsory liquidation during
the final ten minutes. This also applies to shortened sessions. No cross-session label.
Use the same trained predictions and instructions in the three-minute-delay stress;
do not retrain, select the preferred lag, or credit returns before actual entry.

### Learners and chronological validation

Two families only, with a deliberately small fixed grid. This grid is an engineering
choice to bound discovery, not a claim of optimality:

| Family | Fixed choices |
|---|---|
| Elastic net | Intercept; training-standardized features and target; L1 ratio 0.5; alpha 0.01 or 0.1; tolerance 1e-6; max iterations 20,000; cyclic solver |
| Random forest regression | 300 trees; maximum depth 3 or 6; minimum leaf 50; all features eligible at each split; bootstrap; squared-error objective; seed 20260918 |

Controls: an intercept-plus-one-lag SPY regression and an always-cash strategy. The
regression uses the identical delayed label, observations and execution rule. Retain
the zero-return forecast as the predictive-error benchmark. No neural nets, RL, ensemble
construction, feature-importance pruning or post-result model/universe expansion.

For each test month April–December 2025, train on January through two months before the
test month, and validate on the immediately preceding month. For example: January–February
training, March validation, April test. Select each family's hyperparameter by lowest
validation MSE, breaking ties toward alpha 0.1 / depth 3. Refit the selected setting using
only data before the test month and predict that entire month without within-month tuning.
Freeze the membership and retained-feature list from the original training cutoff; refit
imputation/scaling only on the expanded pre-test sample. Never randomly split stock rows
or allow labels spanning a split boundary. Stop and record convergence/fitting failures.

This gives nine chronological test months and three scored quarters (Q2–Q4), not a full
year's trading result. Dates and model families cannot be selected from test P&L.
2025 was already examined by the researcher: these are model-out-of-training predictions,
**not independent validation**. No good result releases the reserved holdout automatically.

### Trading and costs

Use the existing SPY execution engine, not a custom paper-style frictionless P&L loop:
$100,000 initial account per candidate/scenario, 20% SPY target, 95% gross cap, integer
shares, previous-minute 1% participation (0.5% stress), 1.2-bp one-way floor, 10% of the
previous-minute relative range when larger, and the current fee function. Base borrow
is zero; doubled-cost stress includes the engine's 3% annualized one-day short-cover charge.
These are preserved modeled assumptions, not verified current broker tariffs.
Keep SPY's existing lagged five-complete-session median dollar-volume minimum of $100m;
carry its context across month boundaries. The first test month has ample prior context.

No-trade threshold: at each decision estimate a full round-trip cost at the completed
SPY close `P`, using reference quantity `q=floor(20000/P)` so different scenario account
balances cannot change the common instructions. Let `c` be the base one-way floor/range
proxy in basis points. The threshold in return units is
`2*c/10000 + (fee_for(q,P,1) + fee_for(-q,P,1))/(q*P)`.
Actual simulation sizing still follows the existing equity-based 20% cap.
Forecasts are restored to return units.
Long or short only if the respective signed forecast strictly exceeds that estimate;
otherwise target zero. Zero quantity means cash. No extra tuned margin or profit threshold.
The same directions feed all four scenarios; the stress is not allowed to select trades.
This conservative entry filter does not claim to know the eventual exit spread or fill.

Directions persist until the next five-minute decision. Unchanged directions keep the
existing position; do not invent a forced round trip every five minutes. Reversals, cash
instructions, partial fills and session-end liquidation use the existing engine. Thus a
five-minute prediction horizon does not imply every realized trade lasts exactly five minutes.

Four scenarios: base, doubled costs/borrow, three-minute delay and half liquidity.
All start independently and none may be selected as the preferred economic result.

## Evaluation and stopping rule

Report both model families and controls, all folds, coverage/no-trade reasons, predictive
error versus controls, net P&L, turnover, drawdown, fill completion, costs, concentration
and per-quarter results. Prediction accuracy alone does not qualify an economic candidate.

Reuse the economic-screen requirements in [the existing protocol](event-development-screen.md):
reconciled accounting, no overnight residuals, at least 90% scheduled decision coverage
in every test month, at least 90% scored-session coverage, positive base and worst-scenario
P&L, three positive scored quarters, at most 70% positive-quarter concentration, at most
50% top-five-positive-day concentration and at most 15% drawdown. Parameter-sibling gates
do not apply to distinct model families; do not require both families to pass.
Data-excluded observations reduce coverage; legitimate cash decisions do not.
Additionally, an ML family must beat the own-return control's base net P&L under the
same observations/risk budget to justify the extra complexity. Report the paired daily
net-return difference and uncertainty; an isolated prediction-error improvement is not
an economic benefit. This additional usefulness check is our design, not a paper result.

Retain the five-session monthly-stratified block-bootstrap diagnostic (9,999 repeats,
seed 20260910), corrected for the entire comparison history. If separately registered,
reserve eight slots: four tuning configurations, two adaptive family procedures, one
own-return control and cash. The floor would be at least 223+8=231, or the then-current
floor plus eight if other work occurs first. All repeated fits remain in the trial log;
eight is not a claim of eight independent tests. Corrected p<=0.05 is the existing
advancement gate, not evidence that prior researcher selection has been erased.

Quote-readiness checks, before advancement: first full session of each scored quarter,
April 1, July 1 and October 1, 2025; two-second SIP windows at 09:41, 12:01 and 15:41 ET.
Require uncapped positive noncrossed records in all nine windows. Report locked quotes
separately; pooled p95 half-spread must not exceed 1.2 bps, and maximum 2.4 bps, matching
the existing SPY floor/stress. Do not replace failed windows or lower costs. This sample
does not certify every fill, impact or historical borrow. Missing quotes block advancement,
not the existence of a labeled modeled-cost diagnostic once separately authorized.

Outcomes remain distinct: `data/access blocked`, `inconclusive coverage/sample`,
`tested configuration failed economics`, or `candidate for further research`.
Failure does not reject all candle ML, all stocks, other horizons or order-flow research.
Keep zero/weak signals and rejected ideas in history; do not expand until a winner appears.

## Implementation boundary and exact next action

No production code, executable policy, dependency, old registration or prior result was
changed. This protocol is not accepted as a runnable ML family by the current CLI. A
future implementation must keep signal-stock features separate from SPY execution bars,
validate synchronized causal folds, record every fit and reuse existing accounting.
It must not inherit the five-ETF common calendar or silently run via an old template.

Next prerequisite: establish a usable historical membership/security-ID export and working
historical SIP access (or equivalent source with explicitly reviewed differences) under
the $0 purchase budget. An existing licensed export is acceptable; no new subscription or
credits are authorized. If access cannot be restored, request that export/access decision
rather than running a five-ETF substitute. Then audit coverage/basis, implement and test
the specified adapter, freeze exact inputs/source/package versions in a fresh registration,
and obtain the separately scoped run authorization. Those steps are **not completed**.

Checked source fingerprints at preparation (SHA-256):

```text
config/discovery_policy.json 930b3d5b103a3656c906954ff682541c48f709ef77c3fffd66b88d8fbd95f350
config/strategy_catalogue.json 9e46764cc57b54519d6f946a06e0fad8850ae3bd95bcea69d9833dd51112a5ce
intraday_research/liquidity_execution.py 0a1bdf813a7dc5ee9660996e18ee5a0a4dd993ffbe5733a2eef5a00f8611daa2
intraday_research/baseline_execution.py 13766fcb2b5796aaf87e0a75b7b6e555242c827105587b749eea3b907435f50a
data/recent-2025/SPY.parquet d25d97754fdb3d581888cdba72c224e415b59e271ff8a4aef5ad6dbf9b87918f
```

The evidence-audit skill kept research priority separate from execution readiness. The
scoped data-quality check verified keys/hashes and exposed access/identity gaps, not
profitability. Ponytail kept this preparation in the existing protocol/history workflow;
no new pipeline, scheduler, notebook, model dependency or synthetic result was necessary.

Preparation verification: all 11 agent-workflow tests passed; the new history entry
passes schema/source-path validation and is excluded when 2025 is reserved. Lockfile,
lint, formatting and whitespace checks passed. These checks verify the maintained
research record, not the unimplemented ML workflow or unavailable full stock dataset.
