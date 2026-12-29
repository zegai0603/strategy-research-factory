# History-informed discovery — 14 September 2026

Status: COMPLETE for the requested discovery pass. One research nomination; zero
economically qualified or execution-ready strategies. The next development experiment
is not run or complete.

## Decision

Select **USO + EIA closing continuation**, unchanged parameter 30, for bounded 2025
development preparation. This is the most useful next experiment among the reviewed
candidates, not a claim that it has the highest expected return. Its four-event pilot
tested mechanics and lost $34.07 in base; all stresses also lost. Neither pilot success
nor those few losses settles its economics. The broader TLT screen illustrates why
pilot results must not be promoted directly to economic conclusions.

The fresh packet measures 23 resolved October 2019 USO sessions and $234.60m median
daily dollar volume, passing the existing capacity filter. These are reused historical
capacity observations, not new alpha evidence, fully observed minutes, or present-day
liquidity. The packet separately includes all ten reviewed history entries dated
14 September 2026; it is not a point-in-time 2019 strategy decision.

The [source paper](https://digital.library.adelaide.edu.au/items/13d367dd-06b2-4eca-8d21-4dfeb46c4f55)
studied USO through July 2019. Our delayed fills and 15:50 liquidation differ from its
closing-half-hour construction. That mismatch and execution costs could erase the effect.
The [official EIA schedule](https://www.eia.gov/petroleum/supply/weekly/schedule.php)
also has holiday exceptions: an annual calendar must use actual releases, not every Wednesday.

## Alternatives remain distinguishable

| Candidate group | Decision this pass | What would reopen it |
| --- | --- | --- |
| Existing ETF catalogue/replay and TLT event rules | No unchanged repeat: broader tests already found losses or cost/concentration fragility | A specific new economic, execution or coverage question, not a nearby parameter |
| MNQ designs | Retain as untested backup; ETF losses are not MNQ results | Contract data, definitions, roll/calendar handling and validated futures accounting |
| MES Europe-open drift | Deprioritize this lead, not all MES strategies | Resolve source-window mismatch and address the author's adverse 2021–2025 update |
| ES/ZN allocation rebalancing | Retain as a distinct lead, outside the current holding horizon | Faithful replication conventions/data and authorization for next-day exposure |
| Stock events, ETF flows, Russell and other reviewed leads | Keep source-specific blockers; no fabricated executable rules | Point-in-time inputs or a defensible timing/exposure specification |

The [New York Fed update](https://libertystreeteconomics.newyorkfed.org/2026/07/the-disappearing-overnight-drift/)
and [allocation paper](https://afajof.org/management/viewp.php?n=144452) were revisited.
No new local strategy returns were calculated. This is a bounded review of known leads,
not an exhaustive market search. Missing data and being expensive to implement are not
negative profitability labels. New mechanisms can still enter a later packet.

## Readiness and exact next action

The local USO inventory contains 23 discovery dates and seven selected pilot dates,
not a full 2025 snapshot. A complete verified annual EIA calendar and fixed quote sample
also remain to be assembled. Historical SIP quote access works: two one-second probes
on the already-seen January 8 pilot date returned 10 entry-window and 36 exit-window
quotes. The exit response is saved, including four locked observations. These probes
establish access only; they are not a spread, depth, impact or short-availability pass.

The [next-experiment brief](protocols/uso-development-handoff.md) specifies one unchanged
annual screen, its preparation and existing gates. Next action is that bounded data/calendar
preparation and separate preregistration, not another pilot, parameter sweep or ML scheduler.
No data was purchased. Whether all required inputs can be assembled through existing
access remains unverified; the purchase budget is zero.

## Saved workflow and verification

Fresh environment: `runs/history-informed-discovery-20260914/`.
Inputs and quote-access evidence: `runs/discovery-input-20260914/`.
Batch: `uso-eia-development-nomination`.

The actual CLI initialization, discovery and registration freeze policy, source/data,
research history and proposal receipts. Every one of six seed-universe groups receives
a reasoned decision. The proposal cites the USO pilot and relevant related failures and
explains why the next experiment adds information. Its single nomination is explicitly
registered as blocked on development preparation, so it is not an executable annual
test. The policy retains archived pilot inputs for evidence only: do not invoke `run`
on this nomination or relabel the seven-date pilot as development. Use a fresh environment
after preparation. The conservative reservation floor is 218 → 219; no new backtest
has occurred. The earlier software reproduction is not independent evidence.

Verification checks cover all receipts, frozen inputs, required history references,
the blocked trial, one-slot budget, absence of a run marker, and the reserved-date
boundary. All 11 agent-workflow tests and `git diff --check` passed. No simulator/code
changes, data purchases, orders or 2026 prices were used.
