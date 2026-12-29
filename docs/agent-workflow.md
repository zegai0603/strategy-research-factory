# Local environment for agent-directed research

The agent decides which universe and mechanism to investigate. Python verifies inputs,
limits and accounting. The executable environment reuses existing dependencies and execution
code. It has no model API dependency, daemon, broker connection or purchase endpoint.
Codex in this workspace is the initial agent host: it reads a packet, reasons about the choices,
writes a proposal, then invokes the local CLI. This is a working agent-assisted loop; it is
not an unattended service that spawns new agents indefinitely.

## Ideas and validation before infrastructure

Start with a source-backed mechanism, a fixed universe, causal inputs, a simple control,
and an explicit falsifier. Run the smallest scientifically valid test using existing tools;
add infrastructure only when a demonstrated bottleneck prevents that test. Necessary data
acquisition is part of validation, not a reason to require proven profits beforehand.
Keep data/mechanics checks separate from economic results. Missing inputs mean untested,
not unprofitable; passing an access probe does not establish an edge.

For the [frozen cross-asset experiment](protocols/cross-asset-ml-discovery.md), resolve only
its historical constituent/security mappings and required 2025 inputs. Do not build a general
security-master service, scheduler, RL platform or continuous all-stock quote store first.
A smaller economic sample, changed universe or relaxed gate requires an explicit protocol
decision; a convenient diagnostic must not silently replace the frozen experiment.
The [20 September review](idea-first-validation-20260920.md) records the new evidence.
The separately authorized [26 September sampling amendment and check](five-minute-feasibility-20260926.md)
improves cached feature coverage but fails its frozen native-VWAP equivalence gate.
Stock VWAP is not a predictor, so preserve the discrepancy without calling it a failed
trading idea. A field-level acquisition-contract revision requires an explicit decision;
do not silently waive it, resume downloads or build/train ML. That September 26 result
did not qualify the full first-fold universe or annual experiment.

The [28 September continuation](first-fold-coverage-20260928.md) separately approves
the unused-constituent-VWAP scope correction without waiving SPY checks or changing
coverage thresholds. That remaining-stock run stopped incomplete at its unchanged local
350-request ceiling: 352 members checked, 331 passing, 21 failing, 151 unresolved.
Saved pages must be preserved; incomplete pagination is not negative coverage evidence.
An increase to 700 was proposed but not approved in that phase. Its frozen receipt
cannot be overwritten, its cumulative count reset or its partial coverage called a pass.

The separately authorized [1 October request extension and result](first-fold-coverage-20261001.md)
supersedes that transport block, without rewriting its evidence. Exact-cursor continuation
finished at 585 cumulative requests: all 503 identities checked, 474 passing versus
453 required, 29 failing, and full SPY/joint training-decision availability. Only this
first-fold input-coverage gate passes. Do not treat it as annual/execution readiness,
profitability, model-training authorization or permission to relax any later gate.

## Run the full workflow

The [17 September discovery pass](discovery-review-post-spy-20260917.md) reviewed three
distinct leads and nominated none. Their data/timing prerequisites remain visible in the
maintained research history. No new environment or simulation was created; the comparison
floor stays 223. This is an empty shortlist, not a rejection of every intraday mechanism.

The [SPY gap pilot](spy-gap-pilot-results-20260915.md) completed the fixed January 6–8
mechanics replay under an explicitly authorized retrospective-data amendment. All four
scenarios passed accounting checks, not economic qualification. January 3 is context only.
The pilot exception remains pilot-only. A [separate September 16 authorization](protocols/spy-gap-development-authorization.md)
enabled the [completed 2025 economic screen](spy-gap-development-results-20260916.md)
under retrospective actions. All four scenarios and all four base quarters lost; the exact
configuration does not advance. The scope guard permits only the fixed pilot or that
authorized annual policy. Point-in-time actions and historical execution remain unverified,
and three crossed quotes fail the fixed quote gate. The conservative floor is now **223**;
old example policies below retain their historical budgets for reproduction.

The [USO 2025 development result](uso-development-results-20260914.md) completes the
history-informed nomination's follow-up. All four unchanged scenarios and all quarters
lost; the exact configuration does not advance. Annual inputs, the fixed quote check
and independent accounting audit are saved separately from the earlier pilot.

The [13 September commodity pilot](gold-commodity-index-review-20260913.md) adds one USO EIA
configuration. Its [protocol](protocols/commodity-pilot.md) and saved policy use independently
verified unavailable-minute masks and a policy-specific USO cost floor. Historical strict
calendars and catalogue costs remain unchanged. The pilot completed, with negative P&L in
all four scenarios; mechanics passing does not establish economic viability.

For the new TLT event candidates, the [initial pilot protocol](protocols/event-pilot.md)
uses `config/event_pilot.json` and a `pilot_only` stage with no development periods.
Run the same four CLI steps below with that policy and its registered proposal. Fixed
event dates, source evidence and code are frozen before simulation. No-trade results
are retained as incomplete coverage, and a pilot result does not establish profitability.
The [completed pilot review](event-pilot-results-20260911.md) records both the first run
and its separate, explicitly adaptive auction-coverage follow-up.

The subsequent [bounded development protocol](protocols/event-development-screen.md)
and [2025 result review](event-development-results-20260911.md) complete the next simulation
step. All four configurations failed the economic gates. Historical quote acquisition
was blocked at that report's completion. The [12 September follow-up](discovery-review-20260912.md)
recovered all 24 frozen windows and passed the sampled spread check; actual execution
remains unverified. Its fresh discovery review yielded no additional pilot-ready candidate.
A successful pilot or diagnostic run alone cannot clear an execution-readiness gate.

Use a fresh directory. The example proposal retains the original agent-authored choices,
with research-context explanations added on 14 September for reproduction; it is not an
optimized configuration or a fresh nomination. To make a different choice, write another
proposal before registering it. Previously frozen proposals are unchanged.

```sh
uv run python -m intraday_research.agent_workflow init --env runs/agent-research-reproduction
uv run python -m intraday_research.agent_workflow discover --env runs/agent-research-reproduction
# Agent reads runs/agent-research-reproduction/agent-task.md and discovery.json, writes a proposal.
uv run python -m intraday_research.agent_workflow register --env runs/agent-research-reproduction --proposal config/discovery_proposal.json
uv run python -m intraday_research.agent_workflow run --env runs/agent-research-reproduction --batch recent-first
```

Outputs: discovery.json, research-history.json, immutable-by-checksum policy/source/data registration, complete
proposal decisions, attempts.jsonl, and batches/recent-first/report.html with CSVs, orders and
equity. Every registration is cumulative against an 18-variant budget, including blocked
variants. Rejected proposal payloads/reasons are journaled. Concurrent writers use a local
file lock. Running a registered batch consumes its one-shot marker before computation;
failures cannot be silently retried and relabelled. Investigate a failure and preserve its
inputs/results before an explicit new registration. Reproductions in a new environment must
be labelled reproductions and not counted as independent evidence.

## Discovery and selection are different decisions

New environments automatically freeze a compact, reviewed research summary from
`config/research_history.json` into `research-history.json`. `discover` includes it under
`discovery.json.research_history`: exact family/symbol/parameter combinations, study stage,
findings, unresolved questions and source-document paths. Its `reviewed_on` date is separate
from the historical liquidity `as_of` date. Findings are retrospective development knowledge,
not point-in-time trading features or independent validation. Entries whose `evidence_end`
reaches the policy's reserved holdout are omitted, including literature using those dates.

Each proposed strategy must include:

```json
"research_context": {
  "references": ["etf-context", "relative-volume-extension"],
  "why_next": "Explain what new evidence or unresolved question justifies this experiment given the prior findings."
}
```

Registration requires a nonblank explanation and valid history IDs, including every entry
with the same family and overlapping symbols (regardless of parameter). Related mechanisms
with different names still need agent review; matching does not claim semantic novelty.
Use an empty references list when nothing directly matches, explaining the evidence gap.
Earlier losses never automatically reject a proposal, and missing data, missing code and
insufficient observations are not negative profitability labels. An unchanged reproduction
can be registered with that explicit rationale; it is not a new economic test. The validator
checks references and explanation presence, not the scientific quality of the explanation.

After reviewing a completed study, update the summary alongside its result review: retain
exact configurations, qualify what the evidence supports, and add the source document and
latest evidence date. Empty parameter lists denote leads without selected executable rules;
null evidence dates are reserved for designs without inspected market-performance evidence.
This is a small maintained research index, not automatic interpretation of arbitrary run
files. New environments receive updates; existing environments keep their checksummed copy,
so updating the index does not invalidate their registrations. Historical environments still
require their original frozen code. Pilot, development and execution gates are unchanged.

1. **Agent universe research:** inspect each seed universe's availability, measured prior
   liquidity, economic characteristics and missing data. Explain both selections and rejections.
   Initial seeds: five existing liquid ETFs, Nasdaq futures, S&P futures and liquid stock events.
   This is a bounded seed inventory, not a scan of every exchange or historical listed security.
   Derive additional seeds from official contract catalogues or a point-in-time stock master;
   add their documented metadata to a new policy before evaluating their returns. Never invent
   historical membership from today's most successful tickers.
2. **Agent strategy research:** choose mechanisms appropriate to a market/session, specify
   rules and failure conditions, cite sources and document missing evidence. Submit at most
   three universes, three strategies per universe and two variants per strategy. Existing
   executable templates are opening range, trend and VWAP reversion; unknown strategies are
   retained as implementation-blocked, not evaluated as code. New signal logic needs normal
   reviewed implementation and timing tests before a new frozen environment. Agents may
   author it through the ordinary coding workflow, not arbitrary eval/shell in a JSON proposal.
3. **Causal daily selection:** within an agent-selected ETF pool, rank by the prior five complete
   sessions' median dollar volume, require >= $100m and select at most two. Freeze selection
   before the session. No qualifying instrument means cash. Rankings use volume×VWAP, never
   later returns or the current day's final volume. Ties resolve by ticker. Warmup resets
   for each development block. This selector is one registered hypothesis, not an alpha claim.
4. **Deterministic execution:** fixed completed-five-minute signals, one-minute latency and
   prior-minute liquidity caps. Reuse the catalogue's four cost/capacity scenarios and $100k
   shared account, 20% per-symbol cap and 95% gross limit. A candidate shares capital across
   its selected tickers; separate candidate returns cannot be added as a portfolio. A future
   chosen combination would require another registered shared-account simulation.
5. **Review:** compare every result and failure, correlation, parameter siblings, concentration,
   turnover, valid cost stresses and data exclusions. AI can explain evidence and propose a
   follow-up; it cannot confer a passing status by narrative. An unsupported universe remains
   data/implementation-blocked. No profitability gate applies to three-day pilot checks.

## Current bounds and interpretation

The runner also supports `"replay_order": "newest_year_first"` in a newly registered policy.
It evaluates years from newest to oldest, labels the newest as the primary view and retains
older failures as robustness evidence. Each year starts with its own $100,000 account and
trades forward in time; it never carries equity backward across years. Within a year, selected
months are joined chronologically and the five-session selector warmup is applied once.
Reports label selected windows as partial-year coverage. No stopping or tuning between years
is introduced. The user authorized 2025 development after reviewing the revised split.
January 1 through August 31, 2026 remains reserved. Existing saved policies/results are preserved.

The current replay requests the full 2025 calendar year first, then April–June 2024,
November 2023, June 2022 and March 2020, in that order. Older blocks are partial-year
robustness checks, not full annual returns. The existing October 2019 discovery packet and
SPY/QQQ/IWM pool remain fixed so the more recent replay does not select earlier tickers using
future information. Five complete sessions warm up each year; 2024 history carries across
its three adjacent months. 2025 is newly inspected development, while the older windows
have already been examined. All results remain exploratory; there is no automatic
qualification or deployment. The dedicated design is in [Nasdaq futures](protocols/nasdaq-futures.md).

Same common five-ETF complete-session calendar for all candidates, even when they select a
subset. Unknown missing bars exclude the shared date, with exclusions reported. This reuses
strict baseline validation; it does not silently reinterpret the previous study's odd-lot/halt
repairs. Missing-data selection can bias conclusions. Signal history has no cross-block carry.
The three-day pilot runs the proposed pool without the five-day selector warmup so it actually
exercises entries and accounting; it cannot test the historical selector or establish an edge.

Measured inputs: exported bar prices/volume and derived liquidity/ranges. Assumptions: spread,
market impact, fees, short availability and fill model. A candle range is not a measured spread.
The existing catalogue engine hardcodes its historical fee scenario; it is preserved, not
represented as today's quoted broker schedule. Borrow is zero in base and 3% annualized with
one-day charges in the doubled-cost/borrow stress. Historical short availability is unknown.

The correction uses a minimum of 171 previous/reserved comparisons plus all 18 reserved slots, including
blocked/rejected-by-results research. Raw/corrected bootstrap p-values are descriptive here,
not an independent-validation certificate. Correlated choices, repeatedly seen history, unknown
prior trials, and LLM knowledge of historical events can invalidate naive statistical claims.
An agent's point-in-time packet limits supplied data; it cannot erase the model's training
knowledge. A frozen forward test remains necessary if a candidate eventually qualifies.

## Boundaries and extending the environment

Agents receive discovery features, reviewed prior research and a schema example. New batch
results are unavailable at proposal time; previous development findings are explicitly
retrospective context. Registered evaluations check source, policy, proposal, history and data checksums.
The active policy rejects any manifest that includes 2026 or later, even for a requested earlier slice.
No generic network/download tool exists in the runner. Nasdaq data metadata checks happened
separately in the current authorized Codex session and no billable download was made.

These are local research integrity controls, **not an OS security sandbox**: an agent or human
with full workspace access could edit receipts, read another file or call external tools.
For autonomous untrusted agents, enforce read-only discovery mounts, no holdout mount,
network-denied execution and separate write-only proposal/results directories at the host
level. That isolation is not installed here and is not required for this supervised local loop.
Do not describe it as protection already provided. An unattended model service, data-provider
adapter or new asset execution path should be added only for a concrete approved experiment.

## Verification

```sh
uv run python -m unittest -v tests.test_agent_workflow
uv run python -m unittest -v
uv run ruff check .
uv run ruff format --check intraday_research/agent_workflow.py tests/test_agent_workflow.py
```

The focused tests cover causal selection, malformed/unbounded proposals, holdout boundaries,
evidence/source tampering, budget consumption and one-shot execution. The real-data replay
checks the complete packet → agent proposal → registration → simulations → comparative report
workflow. Browser rendering is separate from calculation/HTML generation verification.

## 2025 acquisition

`intraday_research/annual_data_import.py` verifies the daily connector exports in `data/recent-2025/` and assembles
the full-year request into a checksummed snapshot. It rejects capped responses and out-of-request
observations, preserves transport errors and missing dates, and refuses to overwrite a finalized
manifest. Rebuild only in a copied raw-export folder without a manifest: `uv run python -m intraday_research.annual_data_import FOLDER`.
The acquisition budget is two attempts per scheduled date, no paid data and no return-based gap
repair. Whole shared sessions with any unknown missing minute are excluded. Report actual coverage
against the exchange calendar; a full-year request is not a claim of complete coverage.
