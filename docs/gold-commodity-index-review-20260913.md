# Gold, commodity and index research — 13 September 2026

**COMPLETE — targeted discovery, data feasibility and the initial USO pilot are finished.**
The USO EIA configuration passes implementation checks but lost money in all four pilot
scenarios. It is not qualified for extensive backtesting or trading. Gold and equity indices
remain research universes; earlier failures reject configurations, not an entire asset class.

## Pilot outcome

One fixed USO rule ran on seven preregistered dates, with four eligible Wednesday releases
and three controls. It follows the 10:30–11:00 return at the 15:30 decision, with existing
latency and 15:50 forced liquidation. Each scenario starts with $100,000 and a 20% target.

| Scenario | Net P&L | Fills |
|---|---:|---:|
| Base | −$34.07 | 41 |
| Doubled costs and borrow | −$116.81 | 41 |
| Three-minute delay | −$43.22 | 40 |
| Half liquidity | −$70.74 | 66 |

All scenarios exercised entries and exits, flattened every day, and stayed flat on the
holiday-shifted and non-event controls. The independent audit reconciled **188 fills** and
every minute of equity, with maximum error below $5.83 × 10⁻¹¹. The base run's same-fill
price contribution was about $45.35 before $47.47 in fees and $31.94 in adverse-fill costs.
Partial child fills incur the engine's existing fees. These are accounting observations
from four active dates, not a statistical economic screen or an independent validation set.

The documented discovery → registration → initial pilot → review flow was exercised.
The conservative comparison reservation increased from 217 to **218**. No alternative
threshold, window or instrument was searched after results. A bounded 2025 development
screen and fixed historical quote checks would be the next assessment, with rules and costs
unchanged; the pilot alone does not justify extensive backtesting. Actual fills, market
impact, historical fee applicability and short availability remain unverified.

## Research decisions

| Market | Candidate and current decision |
|---|---|
| Gold: GLD; GC/MGC futures | GLD was already included in the catalogue. A new macro-announcement idea needs a tradeable delay: [Smales and Yang](https://www.sciencedirect.com/science/article/abs/pii/S1057521915000289) report most gold-futures reaction within 90 seconds. This does not establish a delayed GLD continuation rule. Gold fixing price discovery likewise is not directional alpha. GC/MGC intraday history and futures execution would enable a separate research design. |
| Oil: USO; CL/MCL futures | Piloted one USO EIA closing-continuation hypothesis; mechanics pass, economics unproven. [Wen et al.](https://digital.library.adelaide.edu.au/items/13d367dd-06b2-4eca-8d21-4dfeb46c4f55) specifically study USO and distinguish the EIA-release half-hour from generic opening momentum. This is a more specific input than the previously reviewed generic commodity momentum. No claim of an attainable published Sharpe ratio. |
| Natural gas and other commodities | Gas storage releases are a separate possible event family, not an automatic transfer of the oil result. No gas rule is selected without source-specific direction/timing and validated data. Commodity carry/basis and medium-term momentum need contract curves and longer holding periods; [NBER research](https://www.nber.org/papers/w13249) provides motivation, not an intraday specification. |
| Equity indices: SPY/QQQ/IWM; ES/MES/NQ/MNQ | ETF opening-range, trend, VWAP, reversal and late-momentum configurations have already been tested. The six [MNQ morning designs](protocols/nasdaq-futures.md) remain untested on futures and require contract-level data/execution. Preserve the prior MES overnight-drift rejection. A new ticker alone does not establish a new mechanism. |
| Stock/bond allocation rebalancing | Distinct index-related research lead, with ES and the 10-year Treasury futures corresponding to Bloomberg TY / CME ZN. Continue only with correctly matched returns and an explicit holding horizon; TLT is not an interchangeable substitute. |

Gold bullion exposure and oil futures exposure must be distinguished. GLD aims to reflect
[gold bullion less expenses](https://www.ssga.com/uk/en_gb/intermediary/etfs/spdr-gold-shares-gld).
USO holds oil-related instruments and its portfolio construction changed materially in 2020
and subsequently; its [2025 filing](https://www.sec.gov/Archives/edgar/data/1327068/000110465926021501/uso-20251231x10k.htm)
describes the transition back toward its benchmark futures contract by January 2024.
An ETF pilot is not a backtest of the corresponding futures contract.

## Futures data feasibility

Free authenticated Databento metadata requests succeeded. These are provider estimates
retrieved on 13 September, not purchases, proof of complete histories, or total research costs.
Parent requests include all contracts under the listed symbols, rather than an unspecified
continuous series. Costs below are rounded up to the nearest cent.

| Fixed request | Schema and period | Estimated USD |
|---|---|---:|
| ES + ZN | Daily bars, 2024–2025 | $0.07 |
| GC + MGC | Minute bars, January 2025 | $0.68 |
| CL + MCL | Minute bars, January 2025 | $2.84 |
| ES + MES + NQ + MNQ | Minute bars, January 2025 | $0.61 |

The existing zero-purchase budget remains binding. Account credits were not verified and no
billable time-series request was sent. Definitions, contemporaneous quotes, historical fees,
roll handling and a futures simulator remain additional requirements. Gold's [GC/MGC
contract sizes](https://www.cmegroup.com/markets/metals/precious/gold-futures.html) and the
[index micro contracts](https://www.cmegroup.com/articles/faqs/micro-e-mini-equity-index-futures-frequently-asked-questions.html)
cannot use ETF share accounting unchanged.

## Allocation-signal replication requirements

The inspected December 2025 [paper, Appendices A–B](https://afajof.org/management/viewp.php?n=144452)
starts from 60/40. The equity weight after a return observation is
`w × (1 + equity_return) / [w × (1 + equity_return) + (1 − w) × (1 + bond_return)]`;
the signal measures deviation from 60%. Calendar and threshold reset timing must be
reproduced separately, reconciling the appendix's indexing and the main text before coding.

The source rolls from first to second nearby contracts at the end of the month preceding
expiry. Returns must use the same selected contract on both sides of each return calculation,
with exchange closures handled explicitly. Databento daily trade bars are not automatically
equivalent to Bloomberg's stated return series or settlement conventions. A two-year data
estimate is for implementation feasibility, not full-paper replication. Next-day prediction
does not by itself establish an intraday-only execution rule. No strategy P&L was computed
for this lead and no overnight scope was assumed.

## USO preparation

The [fixed pilot protocol](protocols/commodity-pilot.md) records one rule, the exact seven
dates, source restrictions, cost assumptions and the pre-simulation availability amendments.
The initial 30 daily SIP exports contain 225 absent regular-session minutes: only 2/23
discovery sessions and 0/7 pilot sessions satisfy the strict full-bar rule. These failures
are preserved separately from any subsequent evidence-based availability treatment.

All 225 independent trade queries succeeded. The original odd-lot-only audit explained 113
intervals and retained a BLOCKED outcome. The remaining 107 had no trades; five contained
other price-ineligible conditions. [Alpaca's condition rules](https://docs.alpaca.markets/us/docs/market-data-faq)
confirm the relevant tape-B I/B/V/7 trades do not update OHLC prices and empty intervals
produce no bar. Before simulation, a separate availability snapshot classified all 225
intervals accordingly. No trade prices or volumes were substituted into bars.

The amended treatment retains **23/23 discovery sessions and 7/7 requested pilot sessions**,
with median usable discovery dollar volume of $234.60m. These are resolved calendars, not
complete observed bars. Valuation-only marks cannot generate observations or fills, and an
unavailable previous minute cannot supply execution volume. Unknown gaps still disqualify
sessions. Other dates between January 2 and March 12 were not acquired; this is not a
continuous-quarter coverage claim.

Regression tests required keeping the historical context module and catalogue cost file
unchanged. The new agent-workflow adapter reuses their mask/valuation mechanics and labels
the new evidence classes explicitly; the USO floor is frozen in the new policy. An initial
environment created before that regression fix is retained as abandoned before registration,
with no strategy simulation. The final verified environment contains the actual pilot.

**Verification:** 67 automated tests passed, including causal signals, long/short behavior,
DST, holiday exclusions, missing formation observations, unavailable execution minutes and
daily flattening. Lint, formatting, dependency lock, checksum and independent accounting
checks passed. Original historical result files and their source snapshots remain intact.

Saved acquisition and gap evidence: `data/commodity-pilot-20260913/`.
Strict coverage and data audit: `runs/commodity-discovery-20260913/`.
No local 2026 price data, orders, paid downloads or previous-run modifications were involved.

- [Pilot report](../runs/uso-eia-pilot-20260913-verified/batches/uso-eia-pilot/report.html)
- [Independent fill/signal audit](../runs/commodity-discovery-20260913/pilot-audit.json)
- [Final verification and limitations](../runs/commodity-discovery-20260913/verification.json)
- [Final policy](../data/commodity-pilot-20260913/policy.json) and [proposal](../data/commodity-pilot-20260913/proposal.json)
