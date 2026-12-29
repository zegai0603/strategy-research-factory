# Fresh discovery review — 12 September 2026

**COMPLETE — the bounded discovery review and frozen TLT spread follow-up are finished.**
Nine additional ideas were reviewed; none passed the prerequisites for registration and
an initial pilot. No new strategy simulations were run and no candidate advances to
extensive backtesting. This is an empty shortlist, not evidence that all possible strategies
have been exhausted.

The documented flow remains discovery → registration → initial pilot → review → bounded
development. The earlier TLT candidates completed that flow and failed the
[2025 development screen](event-development-results-20260911.md). This pass found no fresh
candidate ready to enter it. The verified historical capacity packet was reused: SPY, QQQ,
IWM, TLT and GLD retain eligibility on the 19 complete October 2019 sessions. That packet
does not establish current liquidity or expected returns.

## Candidate decisions

| Idea | Decision | Evidence and missing prerequisite |
|---|---|---|
| Allocation-driven stock/bond rebalancing | Priority research lead; blocked | The inspected December 2025 [Harvey–Mazzoleni–Melone paper](https://afajof.org/management/viewp.php?n=144452) tests next-day equity and 10-year Treasury futures returns. Its return-based signals do not require proprietary institutional flows, which validate the interpretation. Need reproducible ES/TY histories, roll/timing rules and faithful signal replication before considering a separate intraday hypothesis. TLT is not a 10-year Treasury proxy. |
| Unexpected ETF creation/redemption flows | Research lead; blocked | [Xu, Yin and Zhao](https://onlinelibrary.wiley.com/doi/10.1111/fima.12396) provide a distinct information hypothesis. Historical NAV, share counts, creation/redemption flows and publication timestamps are missing. Bar volume cannot substitute for ETF fund flows. |
| Russell reconstitution pressure | Research lead; blocked | The [official 2025 recap](https://www.lseg.com/content/dam/ftse-russell/en_us/documents/other/2025-russell-recon-recap-final.pdf) establishes the event, not an IWM trade direction. Need timestamped constituent changes, point-in-time liquidity and auction data; the current engine flattens before the close. |
| Pre-FOMC equity drift | Deprioritized | [Kurov, Wolfe and Gilbert](https://www.skidmore.edu/economics/documents/KurovWolfeGilbert-TheDisappearingPre-FOMC-Announce-Drift-200914.pdf) report disappearance after 2015 in their sample through 2019. Prior 24-hour evidence does not establish a cash-session-only rule. |
| Month-end Treasury demand | Not selected | The inspected November 2019 [Hartley–Schwarz paper](https://rodneywhitecenter.wharton.upenn.edu/wp-content/uploads/2019/12/17-19.Schwarz.pdf) studies holdings across the final days of the month. [Federal Reserve evidence](https://www.federalreserve.gov/newsevents/speech/brainard20181203a.htm) of 3 p.m. activity does not itself establish intraday directional profit. |
| FX fixing reversal | Not selected | [Krohn, Mueller and Whelan](https://onlinelibrary.wiley.com/doi/full/10.1111/jofi.13306) report negative cost-adjusted client returns. Their liquidity-provider result requires a different execution model; local FX history and execution support are absent. |
| Leveraged ETF closing amplification | Not selected | Overlaps prior late-momentum work. [Federal Reserve research](https://www.federalreserve.gov/econres/feds/are-concerns-about-leveraged-etfs-overblown.htm) finds capital flows can offset mechanical rebalancing demand. Day return is not a measured rebalance flow. |
| Gold fixing directional trade | Not selected | The [gold price-discovery paper](https://www.pure.ed.ac.uk/ws/files/82358957/GoldILS_JFutMkt_Forthcoming.pdf) measures venue information contribution, not a profitable GLD direction around the fix. |
| Commodity ETF intraday momentum | Not selected | [The reviewed study](https://pubmed.ncbi.nlm.nih.gov/34173420/) finds market-specific predictive half-hour intervals. Searching another interval would extend the already-tested late/same-slot momentum family; no such parameter search was run. |

The existing **MES European-opening drift proposal is deprioritized**. The authors'
[July 2026 New York Fed update](https://libertystreeteconomics.newyorkfed.org/2026/07/the-disappearing-overnight-drift/)
finds the 02:00–03:00 ET drift flat during January 2021–December 2025. Separately, the
original proposal's 08:00–09:00 London window normally maps to 03:00–04:00 ET, with further
US/UK daylight-saving alignment issues. These are adverse mechanism evidence and a source
timing mismatch, not an exact backtest of the two proposed variants. Their frozen designs
remain intact. The six MNQ morning designs remain data/implementation-blocked.

## Frozen TLT spread check

The original 24 two-second SIP quote windows were retrieved without changing their event
selection or timestamps: **3,005 quotes**, including 385 locked quotes and no crossed or
invalid quotes. All windows were nonempty, uncapped and within bounds. Half-spread is
`10,000 × (ask − bid) / (ask + bid)`; locked quotes contribute zero.

| Quote-update-weighted statistic | Observed | Frozen limit |
|---|---:|---:|
| Median half-spread | 0.572 bps | — |
| 95th-percentile half-spread | 0.585 bps | 1.6 bps |
| Maximum half-spread | 1.162 bps | 3.2 bps |

**The sampled spread-readiness gate passes.** Twenty failed requests in this follow-up and
the two previous failures are preserved. Successful retries used equivalent UTC instants;
the connector's failure cause was not established. Some windows contain only one or two
updates. This is neither full-event coverage nor a time-weighted spread estimate.

Actual fills, depth, impact, historical fee applicability and short availability remain
unverified. No costs were reduced, simulations rerun or negative TLT decisions reversed.
The earlier frozen policy and blocked-at-the-time reports remain unchanged as provenance.

## Evidence and next action

The next research step is data feasibility and faithful reproduction of the allocation
rebalancing signals. An intraday adaptation needs its own stated mechanism; the paper's
overnight holding horizon is outside the current scope. No data was purchased and no
overnight mandate was assumed. Public sources published in 2026 are retrospective knowledge;
no local 2026 price/holdout data was accessed. The comparison floor remains **217**, with
zero new strategy trials.

- [Machine-readable discovery decisions](../runs/discovery-review-20260912/discovery-review.json)
- [Spread checks and raw-file hashes](../runs/discovery-review-20260912/quote-review.json), [per-window results](../runs/discovery-review-20260912/quote-windows.csv)
- [Verification](../runs/discovery-review-20260912/verification.json) and [deliverable manifest](../runs/discovery-review-20260912/deliverable-manifest.json)

The local analysis checks raw request identity, quote integrity, fixed thresholds and prior
registration hashes. Literature mechanisms were assessed for source fit and feasibility;
their published returns were not independently replicated.
