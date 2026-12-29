# Candidate discovery — 11 September 2026

**12 September update:** the [fresh discovery review](discovery-review-20260912.md) found
no additional pilot-ready candidate and deprioritized MES European-opening drift on newer
evidence and a source timing mismatch. The frozen TLT spread check now passes; negative
strategy decisions remain unchanged. The records below preserve earlier statuses.

**11 September update:** the [registered 2025 development screen](event-development-results-20260911.md)
has run all four unchanged TLT configurations. All lost in base and fail advancement gates.
Historical cost verification remains blocked on quote access. The records below preserve
the earlier discovery and pilot decisions.

**Subsequent update:** the [initial TLT pilots and review](event-pilot-results-20260911.md)
have now been run. The four TLT variants have real-data entry/exit coverage. The original
registration-only record below is preserved as history; it is superseded by the pilot
review for current status. Futures remain blocked and no candidate is qualified.

**IN PROGRESS — the requested discovery pipeline is incomplete.**
Project review, universe discovery, mechanism research and shortlist registration are finished.
This pass ran `init → discover → register`; it stopped before pilot simulation. The earlier
COMPLETE label incorrectly treated registration as completion of the requested pipeline.
The objective is a better-founded research queue before extensive backtesting, not a claim
that better-performing strategies have been found. All proposed strategies remain unqualified.

## Project state

The project is a local intraday research system for a shared simulated $100,000 account.
`intraday_research/market_data.py` owns checksummed snapshots and session validation; `intraday_research/baseline_execution.py` owns baseline
signals; `intraday_research/liquidity_execution.py` adds liquidity-constrained execution and catalogue signals.
The catalogue and extension runners preserve their registered studies. `intraday_research/agent_workflow.py` creates
a dated capacity packet, accepts bounded proposals, freezes their inputs and journals trials.
There is no order execution or unattended agent service.

The previous work is more extensive than the discovery CLI's three exposed templates suggest:
the catalogues already include failed breakouts, cross-sectional and late momentum,
compression breakouts, volume reversals, same-slot continuation, prior-session rules,
relative-volume selection, stock–bond rotation and post-FOMC drift. These are not new leads.
The relative-volume historical extension was negative for both variants and did not justify
further tuning. The full study history remains in [Studies and saved results](studies.md).

The latest 2025 replay scored 243 sessions from 248 complete sessions out of 250 scheduled.
Opening range 30 earned $1,137.91 under base assumptions but lost $4,484.14 in the worst stress.
Trend 12 lost $36,656.84 and VWAP 15 bps lost $24,462.48. None qualified; all older replay
windows failed their 90% coverage threshold. These are previously seen development results,
not fresh evidence generated during this pass. See the preserved
[findings](../runs/recent-first-2025/findings.md).

The existing discovery runner only exposes opening range, trend and VWAP templates in its
current policy. Unsupported family names are correctly registered as blocked. Merely adding
a name to a policy would not implement its rules. Futures also require different accounting,
contract definitions, calendars and execution costs. No engine changes were needed for this
discovery-stage task.

## Universe discovery

The new packet uses the existing October 2019 discovery snapshot: **19 complete common
sessions out of 23**. Four dates are excluded under the existing strict data policy. All five
ETFs pass the frozen $100m median daily dollar-volume threshold. These measurements establish
historical capacity eligibility only; they neither rank expected returns nor measure spreads.

| Instrument | Median daily dollar volume | Decision in this proposal |
|---|---:|---|
| SPY | $14.801bn | No new strategy nominated; generic equity mechanisms already studied |
| QQQ | $4.253bn | No new strategy nominated; retain separate MNQ research design |
| IWM | $2.208bn | No distinct evidence-backed mechanism nominated in this bounded pass |
| TLT | $1.135bn | Select for long-duration auction and CPI mechanisms |
| GLD | $0.903bn | Eligible, but no distinct gold mechanism strong enough to nominate |

The seed inventory expands from four to six universes by adding Treasury futures ZN and
micro gold MGC from official CME product catalogues. Instrument existence is verified;
historical contract-level liquidity is **not** measured for any futures universe.

| Universe | Decision | Reason |
|---|---|---|
| Existing ETFs | Select TLT | Its rate exposure fits the event hypotheses and local minute bars exist |
| Nasdaq futures | Retain MNQ | Preserve the existing six untested variants without changing their rules |
| S&P futures | Select MES | European-opening hypothesis has S&P-specific research support |
| Stock events | Reject for this batch | Missing point-in-time master, delisted coverage and original event timestamps |
| Treasury futures | Reject for this batch | ZN adds data, delivery/roll and duration-sizing work; begin with the TLT adaptation |
| Gold futures | Reject for this batch | No measured historical capacity or sufficiently distinct gold-specific hypothesis |

The futures seeds are documented by [CME MNQ](https://www.cmegroup.com/markets/equities/nasdaq/micro-e-mini-nasdaq-100.contractSpecs.html),
[CME MES](https://www.cmegroup.com/markets/equities/sp/micro-e-mini-sandp-500.contractSpecs.html),
[CME ZN](https://www.cmegroup.com/markets/interest-rates/us-treasury/10-year-us-treasury-note.contractSpecs.html)
and [CME MGC](https://www.cmegroup.com/markets/metals/precious/e-micro-gold.contractSpecs.html).
TLT is a basket of long-maturity Treasuries, not the auctioned security or an exact ZN proxy.
Its mandate is documented by [iShares](https://www.ishares.com/us/products/239454/ishares-20-year-treasury-bond-etf).

A TLT-only strategy pool is deliberate. The existing raw-dollar-volume selector would usually
favor equity ETFs if all five were pooled, even when the hypothesis specifically concerns rates.
TLT must still pass prior-five-session liquidity eligibility each day; it otherwise stays in cash.

## Ranked research shortlist

Priority reflects evidence, economic fit, novelty and work needed to test the idea. It is a
qualitative research decision, not a fitted score or a forecast of profitability. Exact rules,
failure conditions, citations and parameters are stored in the
[registered proposal](../runs/candidate-discovery-20260911/batches/mechanism-shortlist/proposal.json).

| Priority | Candidate | Bounded variants | Why investigate | Readiness |
|---|---|---|---|---|
| 1 | **TLT auction concession reversal** | Enter 5 or 10 minutes after auction | A specific inventory-pressure mechanism; one long entry per auction date | ETF bars available; auction calendar and signal implementation missing |
| 2 | **MES European-opening drift** | Unconditional control; prior US closing selloff of at least 0.5% | Different trading session with S&P-specific evidence; one long entry per date | Contract bars/BBO, calendars and futures simulator missing |
| 3 | **Existing MNQ morning designs** | SMA cross 6/12; breakout buffer 0/0.1 ATR; failed breakout penetration 0/0.1 ATR | Preserve the instrument-specific hypotheses already specified | Six retained variants; futures data and simulator still missing |
| 4 | **TLT CPI-day opening continuation** | First 15 or 30 minutes of the regular session | A defined information event and duration exposure, with limited turnover | ETF bars available; actual CPI timestamps and signal implementation missing |

**TLT auction reversal.** On nominal 20- and 30-year auction dates, including reopenings,
require at least a 10 bp TLT decline during the hour before the verified competitive bidding
close. Enter long after the fixed delay if price remains below the start-of-hour reference.
Exit on recovery to that reference or 60 minutes after the auction; no re-entry. New York Fed
research documents intraday auction pressure and subsequent reversal in Treasury securities.
Transferring that result to TLT and these rules is our hypothesis, not a replication or evidence
of net ETF profits. It can fail through basket mismatch, persistent information shocks,
recovery before entry or event-window costs.
[Fleming, Liu and Nguyen, Staff Report 1188](https://www.newyorkfed.org/research/staff_reports/sr1188).

**MES European opening.** Enter long at the next minute open after 08:00 London; leave after
the 09:00 decision unless the specified close-based stop triggers earlier. Compare the
unconditional control with a fixed condition based on the immediately preceding US session's
last 75-minute price decline. The New York Fed documents European-opening drift and an
asymmetric relation to preceding US closing pressure. Our price-return filter is an imperfect
proxy for order imbalance; the paper does not establish these exact MES rules. MES costs and
liquidity need separate evidence, and UK/US daylight-saving differences must be handled.
[Boyarchenko, Larsen and Whelan, Staff Report 917](https://www.newyorkfed.org/research/staff_reports/sr917).

**MNQ.** Retain the [existing experiment](protocols/nasdaq-futures.md) unchanged. CME specifications
establish a $2-per-point multiplier and 0.25-point tick; they do not support an alpha claim.
The moving-average anecdote is weaker evidence than a tested mechanism. These six variants
are included as the existing research queue, not represented as new discoveries. A preserved
copy of their full specification is checksummed with this run's supplementary evidence.

**TLT CPI continuation.** On actual verified 08:30 New York CPI release dates, follow a
regular-session opening move of at least 10 bp after 15 or 30 minutes; exit two hours after
the regular open. This tests delayed ETF repricing, not a fill at the news release. Federal
Reserve research supports yield sensitivity to macro announcements, but does not establish
profitable delayed continuation. Most information may be priced before the ETF opens, and
monthly events produce a small sample. Do not lower sample requirements to manufacture a pass.
[Beechey and Wright](https://www.federalreserve.gov/pubs/feds/2008/200839/index.html).

The new ETF proposals each allow one entry per date and retain the existing account, timing,
capacity and four cost scenarios. Lower intended turnover addresses an identifiable research
weakness, but is not evidence that either signal earns enough to cover costs. Unchanged cost
assumptions remain assumptions, especially around announcements and auctions.

## Registration and next-stage requirements

The pipeline successfully created a fresh environment, generated a discovery packet and
registered **6 strategies / 12 variants across 3 selected universes**. Six variants are newly
proposed; six are the unchanged MNQ designs. All 12 are explicitly implementation/data-blocked.
No backtest was run merely to produce a report full of blocked entries.

The environment reserves 18 slots. The previous cumulative reservation was 189 comparisons;
the new conservative floor is **207**, including the six unused variant slots.
This is bookkeeping, not a statistical guarantee.
The baseline/extension search history remains counted. No parameters, periods, costs or gates
were optimized from new returns during this pass.

Before a simulation registration, resolve these concrete inputs:

1. For auction reversal, freeze the complete historical 20/30-year nominal auction announcement
   list and actual competitive-close timestamps from
   [TreasuryDirect](https://www.treasurydirect.gov/auctions/announcements-data-results/).
   Reconcile missing/special dates, count eligible events against the common data calendar and
   sample event-window quotes before inspecting strategy returns. Do not infer times from a
   generic calendar or choose auctions by observed outcome.
2. For CPI continuation, freeze actual original publication dates/times using the
   [BLS release archive](https://www.bls.gov/bls/news-release/cpi.htm), reconciled against the
   [2025 schedule](https://www.bls.gov/schedule/2025/home.htm). Scheduled and actual dates can differ.
3. Implement only the selected exact rules, with causal/event-time and account checks, then
   create a new frozen environment. This discovery environment must remain unchanged. The
   inherited ETF periods are a proposed development envelope, not a futures data registration.
4. For MNQ/MES, obtain appropriately licensed contract history, definitions and BBO, verify
   calendars/rolls, and validate contract-specific accounting. The last saved NQ/MNQ data
   estimate is $7.9155, not a current quote or a MES estimate. The purchase budget remains zero.
5. Before evaluating returns, freeze promotion gates suited to the event count and costs.
   Require both parameter siblings and valid stresses, publish all losses and exclusions,
   review concentration and multiplicity, and reserve independent forward evidence. The
   runner's registration alone does not establish these new strategies as test-ready.

**Next pipeline step: initial pilot backtest.** For the TLT auction candidate, first verify and
freeze its event calendar, implement the registered signal, and test its timing; then freeze
an executable environment and exercise actual event sessions in a pilot. The existing
January 2–5 sample cannot be assumed to contain the required events. Pilot dates must be
chosen by event/data availability before viewing returns, and the pilot must exercise entries,
exits, fees, latency, liquidity constraints and flattening. A no-trade run is insufficient.
Pilot success establishes implementation/accounting sanity, not profitability. Event-window
execution evidence also needs review before interpreting economic results. MES and MNQ retain
their explicit data and futures-implementation blockers. Larger development screens follow
pilot review; no extensive backtest has been completed for these proposals.

## Evidence boundaries and verification

The market-capacity packet is dated October 2019, but this proposal uses knowledge available
on 11 September 2026. In particular, the auction paper was published in March 2026 and revised
in July 2026. These are retrospective research designs; earlier dates are not independent
out-of-sample evidence. Primary-source research was reviewed at abstract/summary level, not
independently replicated. Current product pages were used for mandates/specifications only.

No local 2026 holdout snapshot was opened or strategy-evaluated, and no new historical market
data was downloaded. The issuer webpage incidentally displayed current/2026 performance
statistics; those were not used for selection or copied into research features. Consequently,
this report does not claim that the agent has no public knowledge of 2026 markets.

Verification includes the complete discovery CLI path through registration, frozen source,
policy, data and proposal checksum checks, all-universe decisions, parameter/budget limits,
and confirmation that no simulation start marker exists. The focused discovery tests, full
unittest suite, dependency lock, Ruff lint and formatting checks are recorded in
[verification.json](../runs/candidate-discovery-20260911/verification.json).
There is no separate project build, type-checker or migration command. No strategy simulation,
futures accounting, event dataset completeness or HTML/browser rendering is claimed verified.

Artifacts: [environment](../runs/candidate-discovery-20260911),
[discovery packet](../runs/candidate-discovery-20260911/discovery.json),
[registration](../runs/candidate-discovery-20260911/batches/mechanism-shortlist/registration.json),
[readiness](../runs/candidate-discovery-20260911/readiness.json),
and [attempt journal](../runs/candidate-discovery-20260911/attempts.jsonl).
