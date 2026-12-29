# Studies and saved results

Latest: [slow stock factors on S&P 500 members](protocols/stock-factors.md).
Monthly momentum, low-volatility and combined baskets of 50 point-in-time S&P 500 stocks,
plus a momentum long-short, registered before any run and run once on 2017–2022 and
2023–2025. No variant passes. Costs were small; the edge was missing. Momentum beat the
equal-weight members by 23.6 points in 2023–2025 but added nothing in 2017–2022 and trailed
6 of 20 random baskets.

Earlier: [stock relationships on S&P 500 members](protocols/stock-relationships.md).
Residual mean reversion (15 or 1 factors) and distance pairs on point-in-time S&P 500 stocks,
registered before any run and run once on 2017–2022 and 2023–2025. No variant passes. The
15-factor residual rule had a real gross edge in validation (Sharpe 1.15, above all 20
controls, SPY correlation 0.05), but at about 120× annual turnover, fees and slippage turned
it into −19% after base costs.

Earlier: [fixed portfolio on the 2026 holdout](protocols/fixed-portfolio-2026-holdout.md).
A risk-balanced core of 16 ETFs with a 12-month trend overlay, registered before any
January–August 2026 data was requested and run once. It made +6.7% at 5.3% volatility
(Sharpe 1.87, max drawdown −2.8%) and was profitable under stress costs, but trailed the
passive core (Sharpe 1.96), so it does not pass. The holdout is now spent.

Earlier: [strategy factory daily and weekly run](strategy-factory.md#third-run-18-october-2026-daily-and-weekly-rules-on-16-etfs).
2,976 daily and weekly rules across 16 ETFs over 2016–2025; 197 passed in-sample gates and
30 were combined. Costs stopped mattering, but the netted $100,000 account went from
in-sample Sharpe 2.60 to 0.16 in validation and −0.27 in test, below a passive
inverse-volatility basket (1.28 and 1.79), so it does not advance. The two earlier intraday
runs (five ETFs, and 15 ETFs over 2016–2025) also did not advance. Earlier run folders were
deleted in the 18 October cleanup; their write-ups below remain.

Earlier: [existing-data cross-asset ML pilot](cross-asset-march-pilot-results-20261002.md).
The two fixed model families were actually trained on January–February and evaluated
on March 2025, using 474 historical stock predictors plus SPY. All four settings had
worse MSE than a zero forecast. The MSE-selected elastic net/forest stayed cash; the
looser elastic net lost $2,022.36 in base, while the deeper forest's $14.64 came from
one round trip and does not qualify. Exact replay, 1,448-fill accounting and 87 tests
passed. No new data purchase/download or 2026 read. Comparison floor is now 231.
March is development selection data, not the original April test; the root edge
search remains IN PROGRESS. This exact configuration is parked, not all candle ML.

Earlier: [March-first input coverage](march-first-results-20261001.md). The approved
42 stock cases plus raw SPY case completed in 369 GETs / 21.48 MiB. March inputs
have 1,533/1,533 joint observations and SPY raw values match the old cache. This was
data preparation only; labels and models first appear in the separately authorized
October 2 pilot above. The May cohort is independently qualified, not substituted
for the pilot's original first cohort. No April stock acquisition occurred.

Earlier: [completed first-fold coverage calculation](first-fold-coverage-20261001.md).
The explicitly approved cumulative 700-request ceiling allowed exact-cursor resumption.
All 503 frozen identities are checked: 474 meet the unchanged member-coverage rule,
above 453 required; 29 fail and none remain unresolved. SPY and at least 95% of retained
stock features are observed at all 2,847 training decisions. Acquisition stopped at
585 cumulative GETs and 29.45 MiB cumulative compressed native raw evidence. This is
first-fold input availability only, not annual/execution readiness or an edge; no
models, labels, economic comparisons, purchases, trades or 2026 prices. Floor stays 223.

Earlier: [first-fold coverage continuation](first-fold-coverage-20260928.md).
The separately approved unused-stock-VWAP scope correction leaves SPY and every
coverage gate unchanged. Acquisition stopped at the local 350-request ceiling:
22/38 remaining batches completed; 352/503 members are checked, with 331 passing,
21 failing and 151 unresolved. The maximum possible 482 survivors still exceeds
453 required, so neither a full pass nor a failure is established. The 700-request
ceiling is proposed, not approved. No ML, economic test, paid data or 2026 prices;
floor remains 223. New compressed raw data is 17.48 MiB; saved pages are preserved.

Earlier: [five-minute feature feasibility](five-minute-feasibility-20260926.md).
The separately frozen amendment raises cached first-fold coverage from 56 to 125
passing members out of 132; this does not qualify the full 503-member universe.
All 549 sampled native-bar timestamps and OHLCV agree, but 449 VWAPs fail the frozen
cross-check. Further acquisition stopped; stock VWAP is unused by the close features,
so this is an unresolved acquisition-contract issue, not evidence against ML economics.
No models, new economic comparisons, paid data or 2026 prices; floor remains 223.

Earlier: [ideas-first validation](idea-first-validation-20260920.md). Authorized Contextual
credentials work, and all nine historical cutoff cohorts reconcile. Actual acquisition
established a first-fold data blocker: 76 of 132 verified members fail the frozen feature
coverage rule, leaving at most 427/503 possible survivors against 453 required. Further
downloads stopped; the annual panel remains incomplete. This is source/protocol data
infeasibility, not failed ML profitability. Compressed evidence is retained; no model or
economic comparison ran. Floor remains 223.

Earlier: [acquisition edge cases and storage cleanup](acquisition-probe-20260919.md).
Renamed, removed and separate-share-class stocks are accessible in bounded 2025 probes.
Capped batches can conceal symbols, and DFS retains six unresolved minute gaps. No
annual dataset or ML run is accepted. About 36% of project allocation was recovered
by deleting only verified scratch duplicates and regenerable caches; original research
is preserved. Comparison floor remains 223.

Earlier: [free-source access and universe audit](free-source-audit-20260918.md).
Historical Alpaca SIP access is demonstrated, including a complete AAPL session and an
uncapped SPY quote probe. A public pre-2025 constituent snapshot and dated announcements
provide a reconstruction route, but membership dates/security identities are not yet
qualified and the annual stock panel is missing. No ML training or economic comparison;
floor remains 223. The frozen specification below is unchanged.

Earlier: [research-backed cross-asset ML specification](protocols/cross-asset-ml-discovery.md).
The September 18 feasibility review is complete; the experiment remains data/access and
implementation blocked. One price-only method adaptation, two model families and one
five-minute horizon are fixed before training. No models, new economic comparisons,
purchases or holdout reads occurred; the comparison floor stays 223.

Earlier: [post-SPY three-lead discovery review](discovery-review-post-spy-20260917.md).
Earnings continuation, closing-auction imbalance and Treasury month-end demand remain
deferred for specific data, execution or timing prerequisites. Zero nominations or new
simulations; comparison floor remains 223. These are not additional economic failures.

Earlier: [SPY 2025 economic screen](spy-gap-development-results-20260916.md).
The separately authorized retrospective screen completed: base −$2,062.01, worst stress
−$4,158.96; all four scenarios and base quarters lost. All 245 scored sessions and 231
eligible gap dates were covered, with independently reconciled accounting. The exact rule
does not advance. Quote readiness also fails; point-in-time actions and historical execution
remain unverified. Comparison floor 223; no economically qualified candidate.

Earlier: [post-USO discovery review](discovery-review-post-uso-20260914.md) nominated the
fixed SPY rule. Its original blocked nomination remains preserved; later pilot and annual
registrations were separate and explicitly authorized.

Earlier: [USO full-2025 development result](uso-development-results-20260914.md).
The unchanged rule lost $955.78 in base and lost in all four scenarios and every quarter.
All 250 sessions were resolved, 43 event days traded, and accounting/quote checks passed.
The exact configuration does not advance; historical execution and borrow remain unverified.

Earlier: [history-informed discovery](discovery-review-20260914.md).
One unchanged USO EIA strategy is nominated for bounded 2025 development preparation;
no strategy is economically qualified. Full-year inputs and the fixed quote check remain
pending. The six universe decisions preserve untested alternatives and avoid repeating
completed screens; the seven-date pilot is not rerun as development.

Earlier: [gold, commodity and index review with USO pilot](gold-commodity-index-review-20260913.md).
One new USO EIA configuration completed its seven-date pilot and independent 188-fill audit.
Mechanics passed, but all four scenarios lost money; no economic qualification is claimed.

Earlier: [fresh discovery and TLT spread review](discovery-review-20260912.md).
Nine additional ideas yielded no pilot-ready candidate. All 24 fixed historical quote
windows were recovered and passed the sampled spread check; actual execution remains
unverified. The four unchanged TLT configurations still fail the
[registered 2025 development screen](event-development-results-20260911.md).

Earlier: [discovery and initial TLT pilot results](event-pilot-results-20260911.md).
Four TLT variants now have entry/exit coverage; 24 small scenario runs and 47 fills were
audited. The initial auction no-trade result remains preserved, with the subsequent
fixed coverage registration reported separately. No candidate qualifies from this pilot.

Run all commands from the project root. Return to the [project overview](../README.md).

These descriptions record the saved studies and their original boundaries. For the active
agent workflow and its current date policy, see [agent workflow](agent-workflow.md).

## First bounded catalogue study

The frozen specification is [strategy catalogue](protocols/strategy-catalogue.md), with 10 hypotheses, 24 fixed variants and one fixed shared-account mixture control. The original four families and their saved pilot/cost results remain intact. The January 2024 three-day sample is used only for sanity checks. The common development months are October 2019, March 2020, June 2022 and November 2023; no 2025–2026 holdout is used.

Connected Alpaca one-minute SIP exports are stored in `data/catalogue-20260910/`, with request metadata, checksums and transport errors. No additional package, paid data or broker execution is required. Reproduce into a **new** results directory:

```sh
uv run python -m intraday_research.strategy_catalogue --out runs/catalogue-reproduction
```

The importer rejects capped responses and checks every regular-session minute. The catalogue execution loop reuses baseline signals, allocation and data validation; it adds causal volume caps, partial fills, coordinated paired orders, fee stress and liquidity-limited exits. All 100 development scenarios retain orders, equity, daily results and an append-only attempt journal. `comparison.csv`, `scenarios.csv`, parameter-stability, attribution and correlation tables support the self-contained `report.html`. Assumed historical execution is explicitly separated from the measured pilot quotes. Invalid runs remain visible and cannot qualify.

The preregistration snapshots and pre-result implementation clarifications are in `runs/catalogue-20260910/`. Reproduction verifies the plan hash. Every screen uses the fixed budget and common warm-up/scoring dates; it never tunes a variant or forces a shortlist.

The completed local comparison is `runs/catalogue-screen-20260910-final/report.html`; `verification.md` records the checks and limitations, and `data_requirements.md` specifies the additional evidence needed for stronger execution and crisis claims. Both the first screen and its exact reproduction are preserved. No variant qualified on the available 51 scored sessions.

## Second catalogue: context and events

The frozen [context catalogue](protocols/context-catalogue.md) specifies five new mechanisms and ten variants:
prior-close reversal, prior-day continuation, relative-volume selection, stock–bond rotation,
and post-FOMC drift. Five old configurations remain controls. All variants use the same
$100,000 shared-account rules and four execution-cost scenarios. Reproduce using the saved
inputs into a **fresh** directory:

```sh
uv run python -m intraday_research.context_catalogue --out runs/catalogue2-reproduction
```

The [loss/data diagnostic](../runs/catalogue2-diagnostic/report.html) separates price-move
contributions from assumed costs and includes 40 measured historical quote observations.
Independent trade queries explain 12 isolated missing bars as odd-lot-only intervals;
official exchange records explain the March 2020 halt gaps. The second study adds separate
observation/trading masks: carried prices are valuation marks only, unavailable minutes cannot
fill orders or supply signal observations, and unknown gaps still exclude the shared session.
The original data and first-catalogue results are preserved.

The [second comparison](../runs/catalogue2-screen/report.html) covers 67 scored sessions across
the same four development months, with 60 scenario runs, 15 pilot runs and five control bridge
runs. The controls reproduce the original fills/equity on the original 51 dates. Two new
variants have small positive base P&L, but only five and nine active days; **none qualifies**.
These are previously seen development windows, not independent validation. FOMC has only two
scored announcements. Do not tune thresholds or keep expanding until a winner appears.

The append-only attempt journal, source/evidence hashes, all fills, per-scenario metrics,
parameter stability, profit concentration, correlations and multiplicity corrections are
saved beside the report. [Verification](../runs/catalogue2-screen/verification.md) explains the
independent accounting checks and remaining execution/browser limitations. No data purchase,
order submission, broker infrastructure, or 2025–2026 holdout access was involved.

## Fixed relative-volume historical extension

The subsequent user-authorized follow-up is frozen in
[relative-volume protocol](protocols/relative-volume.md). It keeps the 1.5× and 2× relative-volume rules
and execution assumptions unchanged, extending the sample to Q4 2018, Q2 2020, Q3 2022 and
Q2 2024. The first five resolved days per quarter are warm-up; the remaining common dates
are scored once. The 2025–2026 holdout stays reserved. Missing-data repair selection is
bounded and runs before performance calculations. No date substitutions or endpoint
extensions are allowed in response to the results.

Saved connector exports and evidence live in `data/volume-extension/`. To reproduce from
those inputs, use a **fresh** result directory:

```sh
uv run python -m intraday_research.relative_volume_study run --out runs/volume-extension-reproduction
```

The command checks preregistered strategy/execution source hashes, reproduces the original
two volume variants, runs all eight fixed extension scenarios, and writes the complete
comparison and attempt journal. Earlier studies remain preserved. Outcomes are judged on
the extension alone, with the prior search included in multiplicity corrections.

The [completed available-data report](../runs/volume-extension-screen/report.html) covers 212
scored sessions. The 1.5× and 2× variants lost $1,065.47 and $887.38 respectively, and were
negative in all four blocks and all four execution scenarios. Neither qualifies. Q3 2022
coverage was 79.661%, below the 80% gate; the full registered-sample conclusion is therefore
inconclusive. [Verification and exact remaining data requirements](../runs/volume-extension-screen/verification.md)
document the pre-result recovery amendment, preserved errors, 47 passing tests and independent
audit of 10 runs/754 fills. These rules are archived without further tuning or automatic
historical extensions.

## Agent-directed universe and strategy research

The [cross-asset ML preparation](protocols/cross-asset-ml-discovery.md) fixes a paper-linked,
price-only method adaptation. The [September 20 review](idea-first-validation-20260920.md)
demonstrates direct raw SIP access, reconciles historical membership and preserves the
original six-minute rule's coverage failure. Under the separately amended five-minute
rule, the [October 1 check](first-fold-coverage-20261001.md) qualifies first-fold training
input availability for 474 of the 503 members. Later test-period, annual and execution
readiness remain unverified. At that data-only checkpoint no model had been trained.

The [remaining-data inventory and bounded acquisition plan](annual-data-plan-20261001.md)
reuses 136 complete annual stock chains and preserves four partial chains. The
[completed March-first batch](march-first-results-20261001.md) uses 369 requests /
21.48 MiB and qualifies all 1,533 March validation observations plus 474/503 inputs
for the second training cohort. Raw SPY matches all 96,960 cached regular-session
minutes exactly in OHLCV and VWAP. That acquisition did not train models or evaluate
economics; later stock periods and execution readiness remain unverified.

The separately authorized [October 2 ML pilot](cross-asset-march-pilot-results-20261002.md)
now trains the fixed learners and computes March modeled-cost development results.
All four settings lose to zero-forecast MSE; selected settings stay cash and neither
family qualifies for the April follow-up. This configuration is parked, with no
trading nomination. The root edge search remains IN PROGRESS at comparison floor 231.

Earlier: the [post-SPY review](discovery-review-post-spy-20260917.md) leaves the nomination
list empty and preserves three conditional leads. No pipeline or execution rules changed.

The [SPY 2025 economic screen](spy-gap-development-results-20260916.md) completed
under a separate retrospective-data authorization following the
[mechanics pilot](spy-gap-pilot-results-20260915.md). Its exact rule fails economics and
does not advance. The conservative comparison floor is 223.

The [local discovery environment](agent-workflow.md) lets a Codex agent inspect a dated liquidity
packet, choose universes and strategy hypotheses, submit a bounded JSON proposal, and run
the supported candidates through the existing simulator. It freezes inputs, journals rejected
and blocked attempts, caps cumulative variants, and preserves the holdout. This is a supervised
local agent workflow, not an unattended agent service or broker connection.

```sh
uv run python -m intraday_research.agent_workflow init --env runs/agent-discovery-new
uv run python -m intraday_research.agent_workflow discover --env runs/agent-discovery-new
uv run python -m intraday_research.agent_workflow register --env runs/agent-discovery-new --proposal config/discovery_proposal.json
uv run python -m intraday_research.agent_workflow run --env runs/agent-discovery-new --batch recent-first
```

The [Nasdaq experiment](protocols/nasdaq-futures.md) defines six MNQ variants, four development
quarters, exact execution/risk rules and data requirements. Authenticated free Databento
metadata estimates $3.8034 for the proposed NQ/MNQ bars, definitions and sampled quotes;
no billable history was downloaded. The existing stock simulator is not a futures simulator.
The saved agent demonstration in `runs/agent-discovery/` uses previously examined ETF windows
and is explicitly ineligible for independent validation. Futures proposals remain blocked.


## Recent-first development amendment

The user released 2025 for development, retaining January–August 2026 untouched. The current
policy runs 2025 first, then 2024 Q2, November 2023, June 2022 and March 2020 with independent
$100,000 yearly accounts and unchanged ETF baseline parameters/costs. Current results are in
`runs/recent-first-2025/batches/recent-first/`; the original agent replay remains preserved.
This amendment does not rewrite the completed historical studies described above.

## Candidate discovery, 11 September 2026

The [project review and new shortlist](discovery-review-20260911.md) records a fresh
`init → discover → register` pass in `runs/candidate-discovery-20260911/`. Six seed
universes were considered and 12 variants registered across three selected universes:
TLT auction reversal and CPI-day continuation, MES European-opening drift, and the six
unchanged MNQ hypotheses. All require additional data or implementation before simulation.
This pass evaluated no new strategy returns; the research-priority ranking is not a
profitability ranking. The cumulative reserved comparison floor is 207.
