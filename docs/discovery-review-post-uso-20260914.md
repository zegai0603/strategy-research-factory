# Post-USO discovery review — 14 September 2026

Status: COMPLETE for this bounded discovery pass. **One research nomination; zero
currently executable or economically qualified candidates.** The pilot-ready shortlist
is empty until the nomination's explicit readiness checks are completed. No strategy
simulation was run, and the completed USO failure is not reopened.

## Decision

Retain **SPY overnight-gap reversal** as the one lead worth preparing for a mechanics
pilot. This is a familiar market hypothesis, newly distinguished from the repository's
tested rules—not a claim of original discovery or a demonstrated edge.

[Liu and Tse (2017)](https://www.sciencedirect.com/science/article/pii/S1059056016301563)
report a negative relationship between overnight returns and the first cash-session
half-hour in their US-market analysis through 2014. Our proposed sign-only rule is an
adaptation of that association, not a replication of their predictive regressions or
their published returns. It does not require holding overnight.

The existing `prior_close_reversal` instead uses the previous session's **last-hour
return**, requires a confirming opening move, and sets entry/exit decisions at 09:45/11:00.
The new proposal uses **previous close to current open**, no confirming-move threshold,
and 09:35/10:00 decisions. These differences were checked in
`intraday_research/context_catalogue.py`, not inferred from strategy names. The prior
VWAP/reversal and ETF replay failures remain relevant evidence about execution costs;
they are cited in the new proposal rather than treated as a ban on all reversal ideas.

The main objection is substantial: the effect could occur before our delayed entry or
reflect opening-price microstructure rather than executable profit.
[Lachance (2021)](https://www.sciencedirect.com/science/article/pii/S138641812030032X)
finds that ETF overnight/intraday return differences are materially distorted by order
imbalances and spreads. Its own close-to-open strategy also depends on attainable auction
prices and lies outside our holding mandate. We do not infer profitability by simply
shorting an ETF during the day, assume auction fills, or lower costs.

## Other leads remain visible

Six fresh or newly distinguished leads were assessed: the SPY gap rule, natural-gas
announcement shorts, country-ETF asynchrony, sector lead–lag, high-frequency factor
prediction, and the overnight ETF microstructure strategy discussed above. Earlier
inventory was checked alongside them. This is bounded discovery, not an exhaustive search.

| Lead | This pass's decision and reopening condition |
| --- | --- |
| Natural-gas announcement short | Distinct from USO continuation. The [source](https://centaur.reading.ac.uk/90003/1/NG_paper_final_round.pdf) shorts 90 minutes before release and exits 30 minutes after; it also cautions that the anomaly faded. For a standard [10:30 ET release](https://ir.eia.gov/ngs/schedule.html), entry is 09:00, outside our regular cash session. [UNG](https://www.uscfinvestments.com/ung) is a futures-linked fund, not the contract itself. Reopen with a justified cash-session adaptation or supported futures replication, not an automatic ticker substitution. |
| Country-ETF asynchrony | [Levy and Lieberman](https://www.sciencedirect.com/science/article/abs/pii/S0378426612000866) distinguish foreign-market overlap from non-overlap and find excessive sensitivity to US returns. We have not established a same-session correction window or obtained matched foreign-index/NAV/FX inputs. Retain the mechanism; do not nominate an arbitrary country pool or treat the missing inputs as a loss. |
| Sector/index lead–lag | [Hasbrouck](https://onlinelibrary.wiley.com/doi/10.1046/j.1540-6261.2003.00609.x) provides price-discovery evidence, including SPY's contribution to sector ETFs. That does not establish a profitable rule after our one-/three-minute delays. Reopen with source-supported lag and execution evidence, not an unconstrained correlation scan. |
| High-frequency factor ML | [Aleti, Bollerslev and Siggaard](https://public.econ.duke.edu/~boller/Papers/MS_2025.pdf) supply a credible intraday ML alternative: 15-minute returns on 272 portfolios, with a 1996–2020 source sample. Required factor inputs and causal construction are not local. Reopen if those data and their publication/formation conventions are available. Replacing them with a few ETF bars would be a different hypothesis. The paper predicts returns; it is not an RL discovery scheduler. |
| Existing MNQ, MES, ES/ZN and stock-event leads | Preserve their source-specific data, accounting and holding-horizon issues. Nothing here turns ETF losses into futures results or authorizes next-day exposure. |
| Tested ETF, TLT and USO configurations | No unchanged repeat or parameter sweep. The exact USO EIA development failure remains recorded; a materially different mechanism can still be considered. |

## Bounded readiness evidence

The fresh packet contains all **11** then-reviewed history entries and ten universe-group
decisions. SPY clears the unchanged capacity filter on 19 complete October 2019 sessions,
with median daily dollar volume of $14.80bn. This is reused historical capacity evidence,
not current liquidity, new alpha evidence, or a point-in-time 2019 research decision.

The proposed pilot dates are January 6–8, 2025: the first three sessions of the first full
trading week, fixed before checking their gap signs or strategy returns. January 3 is
prior-session context only. All four dates have 390 SPY bars in the existing snapshot.
These are already-seen development dates, not independent validation.

Six two-second SIP quote windows were fixed at the nominal base fill times, 09:36 and
10:01 ET on each pilot date. Two initial responses hit their 1,000-record cap; the same
windows were retried at 10,000, preserving the original responses. The six final responses
contain 5,170 records, five locked quotes and no crossed quotes. Pooled quote-update-weighted
95th-percentile half-spread is 0.3403 bps; maximum is 0.4254 bps. Neither the 1.2-bps base
floor nor 2.4-bps stress floor is reduced. These checks show access and sampled spreads,
not complete provider coverage, depth, impact, fees, borrow, or an opening-gap price-basis pass.

The manifest still says connector adjustment is not independently verified. The provider's
[API documentation](https://docs.alpaca.markets/us/reference/stockbarsingle-1) says its default
is raw; that alone does not prove how the archived connector request was constructed.
A corporate-action probe returned a September ex-date with an October process date despite
an October–January request. It therefore does **not** prove that no action affected the
pilot dates, nor provide point-in-time announcement completeness. Those checks remain open.

## Handoff and verification

The [fixed readiness brief](protocols/spy-gap-reversal-handoff.md) specifies the sole
configuration and what must precede a pilot. The existing CLI completed
`init → discover → register`. Registration explicitly marks the unsupported signal blocked;
`run` was not invoked. Do not run this discovery environment: its retained historical pilot
field is context only and does not implement this new rule.

The conservative reservation floor rises **220 → 221** for this nomination; there are
zero new simulated comparisons. A later execution must use a fresh, separately registered
environment and carry forward the floor. Software verification is not an economic trial.

- [Proposal and every universe decision](../runs/post-uso-discovery-input-20260914/proposal.json)
- [Frozen discovery packet](../runs/post-uso-discovery-20260914/discovery.json)
- [Registration](../runs/post-uso-discovery-20260914/batches/spy-gap-reversal-nomination/registration.json)
- [Evidence checks, quote statistics and hashes](../runs/post-uso-discovery-20260914/verification.json)
- [Runnable verification](../runs/post-uso-discovery-input-20260914/verify.py)

Checks cover frozen source/data/history receipts, all ten decisions, the one-slot budget,
blocked status, absent execution marker, quote identity/bounds/caps/integrity, and pilot/context
bar coverage. No new library or simulator code, dependencies, purchases, orders, overnight
exposure, or local 2026 market-price access were introduced. Published returns were not
replicated. A mechanics pilot and economic screen remain separate, unperformed phases.

All 72 existing unit tests, Ruff lint/format checks, lockfile consistency and
`git diff --check` passed. After updating the maintained history to 13 entries, the
11 workflow tests and frozen-environment/input-hash checks passed again; this environment
retains its original 11-entry history. Existing NumPy/calendar deprecation warnings were
non-fatal. Ponytail kept verification experiment-scoped and reused existing validators;
the simulator and pipeline implementation were not changed in this pass.

Subsequent [readiness follow-through](spy-gap-readiness-results-20260914.md) corroborated
the eight sampled raw opening/closing prices but could not establish point-in-time
corporate-action coverage. The requested pilot remains blocked; no simulation was run.
