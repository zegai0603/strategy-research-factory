# Ideas-first validation — 20 September 2026

Root task: advance the frozen experiment's data preparation, with ideas and validation
before infrastructure. **BLOCKED — the required usable annual panel remains incomplete.**
Direct access works and the cutoff universe is reconstructed. The first training fold
cannot satisfy the unchanged feature-coverage contract on the acquired Alpaca bars.
This is data/specification infeasibility, **not a failed profitability test**.

## Decisive result and stopping decision

The first fold uses January–February 2025 training, March validation and April testing.
Its frozen universe has 503 securities. The exchange calendar supplies 39 training
sessions and 2,847 five-minute decisions; each feature requires six contiguous observed
minute bars, from `t-6` through `t-1`, within the same session.

| Check | Observed result |
|---|---:|
| First-fold securities with fully acquired and verified chains | 132 |
| Meet the frozen 95% feature-coverage requirement | 56 |
| Fail that requirement | 76 |
| Remaining securities, optimistically assumed perfect | 371 |
| Best possible total qualifying securities | **427 / 503 = 84.89%** |
| Required by the unchanged 90% universe-survival gate | **453** |

Passing requires at least 2,705 of 2,847 features. AAPL has 2,847, BRK.B 2,797,
AIZ 187 and AZO two. No prices, bars or returns were filled or synthesized. The
calculation uses timestamp availability only, not returns, labels, forecasts or P&L.
The checked securities are not a random sample, but **no extrapolation is needed**:
even every unchecked member passing cannot overcome 76 already verified failures.

The independent validator reproduced this bound from raw pages, separately verifying
the request ranges, hashes, unique ascending keys and complete cursor chains. Downloads
were paused at 08:19:59 UTC and terminated by 08:24:34 UTC. The journal hash stayed
unchanged; no acquisition process remains running. Further same-source, same-definition
downloads cannot rescue April's fold, so they would not advance this specification.
No automatic gate relaxation, liquidity-based universe substitution or model building followed.

The original acquisition plan is retained, explicitly incomplete: 136 bar cases finished,
four partial chains are preserved and excluded from the proof, and 389 cases were not
started (including all nine readiness quote windows). Its 1,427 successful raw pages
contain 13,578,103 bars, structurally checked and hash-replayed, in **289,820,972 compressed
bytes (276.4 MiB)**. The failure proof uses only 132 completed baseline names; four other
completed names are later additions. One compressed raw copy is retained, with no duplicate
annual Parquet panel. Nothing from prior research was deleted in this turn.

## Hypothesis and research qualification

The unchanged hypothesis asks whether lagged constituent returns add delayed, after-cost
value beyond SPY's own lagged return. Elastic net, random forest, controls, timing and
economic gates remain in the [frozen protocol](protocols/cross-asset-ml-discovery.md).
Missing data is not a negative profitability label.

The [February 2021 author manuscript](https://www.researchgate.net/publication/343949189_Intraday_market_predictability_A_machine_learning_approach)
reports 2005–2016 annualized excess returns after modeled spreads of −4% for elastic net
and +8% for random forest, with Sharpes −0.49 and 0.81 (Table 3, Panel E). Both have negative
out-of-sample R² in Table 1, Panel E. These results support a falsifiable adaptation, not
assumed present-day retail profitability. The cost-sensitive rule is Section 2.4.2,
equations 15–16, clarifying the earlier section citation without rewriting the protocol.

An illustrative calculation under the existing fee function, **assumed** price $600,
33 shares and 1.2-bp one-way floor produces $7.4116 round-trip cost: 3.743232 bp of
$19,800 notional, not of the $100,000 account. This is not a measured spread or P&L.

## Access, missing bars and identities

The user-authorized Contextual Alpaca keys were read only into memory. Neither value
was displayed, persisted, copied into this project or added to a production loader;
Contextual was unchanged. All calls were historical market-data GETs, not broker/order
endpoints, and stayed within 2025. The provider reported a 200-request/minute limit;
the one-off acquisition used a shared throttle below it. No purchase occurred.

An initial 12-request raw/pagination probe recovered 234 bars and exactly matched all
eight earlier nonempty connector bar groups. Its deliberately paginated five-symbol
batch completed in two pages; the pre-rename unmapped FISV negative control stayed empty.
The six sampled DFS gaps contain 110 trades, all with odd-lot condition `I`.
[Alpaca's aggregation rules](https://docs.alpaca.markets/us/docs/market-data-faq) exclude
odd lots from OHLC updates and omit bars whose prices remain unset. Those sampled gaps
are consistent with eligible-trade filtering, not absence of trading. This explanation
is **not independently established for every missing interval in the broader panel**.

The 503-security starting cohort now fully reconciles to the [December 2024 SPY N-PORT](https://www.sec.gov/Archives/edgar/data/884394/000175272425043826/0001752724-25-043826-index.htm),
filed February 27, 2025, before the first cutoff. All 503 XML investment records were
recovered through the public web text and retained compressed; 436 normalized unique
legal-name matches plus 67 reviewed aliases yield 503 unique ISINs. Twenty-six placeholder
CUSIPs were not used as keys. Distinct Alphabet, Fox and News Corp classes remain separate.
Fund holdings corroborate the pinned historical member list; they are not themselves an
official index certificate. Fourteen later additions have separately sourced class IDs.

All nine February–October cutoff cohorts have 503 securities, with 517 distinct securities
across them. Each agrees exactly with the separately pinned change series after primary
announcement review. [S&P's October notice](https://press.spglobal.com/2025-10-27-Solstice-Advance-Materials-and-Qnity-Electronics-Set-to-Join-S-P-500-Others-to-Join-S-P-SmallCap-600)
puts SOLS's addition before the October 30 open and KMX's deletion before October 31;
they are not flattened to one date. Two old CSV URLs contained unquoted commas; the new
parser repairs those two known URL splits and rejects unexplained extra columns, while
preserving the original evidence file unchanged.

PSKY's exact first index day is bounded August 7–25, not invented. Dated
[August 25](https://www.tradestation.com/insights/2025/08/25/megacaps-lag-powell-dovish/) and
[September 15](https://www.tradestation.com/insights/2025/09/15/ai-back-to-work/) TradeStation
tables explicitly identify it as an S&P 500 member. Those observations, carried forward
through the reconciled change ledger, give identical August, September and October
cutoffs under both ends of the bound. Publisher dates are not independently archived
first-public timestamps. Galt's tables were downgraded to contextual support after the
validator found a stale CE membership label; October's sector commentary is not certification.
This is a **cutoff-only public reconstruction**, not exact daily index history.

PARA and PSKY remain different class-level securities; no price splice was made.
FI/FISV and SQ/XYZ have explicit same-security ticker intervals. SOLSV when-issued
prices are not substituted for regular-way SOLS. Baseline IDs are stable local research
keys seeded by sourced identifiers, not a claim that external CUSIPs can never change.
The bounded corporate-action review found no additional confirmed 2025 same-ticker
replacement; it is not a gap-free corporate-actions certification of every stock.

## Required next decision — not more infrastructure

The first-fold failure needs a **scientific data-definition decision**, not more API
plumbing or an RL model. A next research step could examine a fixed five-minute-bar
sampling/missing-data convention against the paper before approving one revised protocol.
That is a proposal, not a tested remedy: it changes the present six-contiguous-minute
contract and must not be silently substituted, tuned to P&L or used to erase this result.
An independently qualified alternative historical source under the same contract is
another route; this audit does not prove every free source infeasible.

Remaining work is a viable full panel and its complete identity/basis/coverage audit,
later folds and quote readiness, then separately authorized implementation, registration
and model/economic testing. No model, new economic comparison, purchase, order, 2026
price read or holdout release occurred. Comparison floor remains **223**.

## Reproduction and verification

Evidence is in `data/idea-first-validation-20260920/`: source reconciliation, cutoff
membership, addition IDs, raw probe, the original annual plan/page journal, stop receipt
and `annual/early-stop-quality.json`. Offline commands need no network or credentials:

```sh
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python data/idea-first-validation-20260920/probe.py verify
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python data/idea-first-validation-20260920/membership.py
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python data/idea-first-validation-20260920/cutoffs.py
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python data/idea-first-validation-20260920/quality.py verify
```

Current-run checks: **82 unit tests passed**; raw replay, source/cohort reconciliation,
feature-boundary checks, lockfile, lint, formatting and whitespace checks passed. The
history integration preserves all 19 preceding entries and is excluded when 2025 is
reserved. NumPy/exchange-calendar deprecation warnings remain. No separate build,
type-check, migration or UI applies. Existing sample validation still reports its known
GLD gap; that is not a stock-panel result. Final independent verdict: **VALIDATED** for
the evidence bundle and justified stopping decision, **not** for a complete annual
dataset or trading hypothesis. The root task remains **BLOCKED and incomplete**.

Repository HEAD is `b95dfa59bb4152697cc35b19a14101a8045b1891`; pre-existing dirty work is
preserved. Frozen protocol SHA-256 remains
`35869cde2c8552f034cf0ce403da2dc5e054a2b0be0e9d30c2ab41fd783bb5b3`.
Production ingestion/execution modules, models, dependencies and gates were not changed.
The evidence-audit and scoped quality skills kept data failure separate from economic
failure. Ponytail kept work to reusable existing helpers and one-off evidence scripts;
the ideas-first rule is now explicit in [agent workflow](agent-workflow.md).
