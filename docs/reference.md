# Reference

Local strategy research for a **US$100,000 shared simulated account**. The only order path
is a monthly rebalancer for the fixed portfolio that calls Alpaca's paper host; there is no
live-account connection and no scheduled job.

## Quick start

Run commands from the project root:

```sh
uv sync --locked
uv run python -m intraday_research.backtest validate --data data/sample
uv run python -m intraday_research.backtest screen --data data/sample
uv run jupyter lab notebooks/inspect_results.ipynb
```

The screen prints a self-contained HTML report. The notebook only inspects completed
baseline runs. The local five-ETF sample has three complete shared sessions in January
2024; one session is excluded for a missing GLD minute. It checks the workflow, not
profitability. Local data and results are ignored by Git and are not bundled in a checkout.

## Layout

```text
intraday_research/     Python package: data, simulation, research workflows and diagnostics
config/               Baseline settings, study plans, discovery policy and proposal
  layout-migration.json  Exact source relocation receipt for saved studies
tests/                All automated checks, named after the modules they exercise
docs/                 Usage, study history and research reviews
  protocols/          Frozen study specifications, preserved byte-for-byte
notebooks/            Interactive inspection of saved results
data/                 Local market snapshots and acquisition evidence (ignored)
runs/                 Local registrations, journals, reports and source snapshots (ignored)
```

| Module in `intraday_research/` | Responsibility |
|---|---|
| `market_data.py` | Download/import, checksums and shared-session validation |
| `annual_data_import.py` | Assemble the registered annual connector exports |
| `baseline_execution.py` | Baseline signals, allocation and account simulation |
| `liquidity_execution.py` | Volume-limited execution and additional signals |
| `event_signals.py` | Registered TLT auction and CPI event signals |
| `gap_signals.py` | Fixed SPY gap rule and authorized retrospective pilot/development scopes |
| `backtest.py` | Baseline screen, walk-forward and holdout gates |
| `strategy_catalogue.py` | Multi-strategy catalogue study |
| `context_catalogue.py` | Prior-session, cross-asset and event-context study |
| `relative_volume_study.py` | Fixed relative-volume historical extension |
| `agent_workflow.py` | Bounded agent proposals, registrations and causal routing |
| `factory_data.py` | Strategy-factory panels: minute bars per session, or daily bars |
| `factory_strategies.py` | Strategy-factory rule catalogues: intraday and daily/weekly |
| `factory_selection.py` | Deflated Sharpe, CSCV overfitting check, decorrelation, layered weights |
| `strategy_factory.py` | Strategy-factory pipeline, netted account simulation and report |
| `fixed_portfolio.py` | Registered fixed portfolio: history run and the one 2026 holdout run |
| `paper_rebalancer.py` | Monthly paper-account plan, submit and status for the fixed portfolio |
| `dashboard.py` | Read-only local page for both paper accounts (template in `dashboard.html`) |
| `stock_universe.py` | Point-in-time S&P 500 membership, ticker sources and daily stock bars |
| `stock_relationships.py` | Registered residual mean-reversion and pairs study on S&P 500 stocks |
| `stock_factors.py` | Registered monthly momentum and low-volatility study on S&P 500 stocks |
| `event_flags.py` | News and SEC filing times for S&P 500 members, as event flags only |
| `stock_events.py` | Registered round 1 single-stock study: quiet dips, breakaways, spillover |
| `short_volume.py` | FINRA daily short-sale volume: download and session figures |
| `stock_events2.py` | Single-stock round 2: short-sale pressure, group capitulation, learned ranker |
| `stock_events3.py` | Single-stock round 3: 8-K filing events held for weeks |
| `rule_generator.py` | Rule generator: grammar, hash-chained registry, screen, held-out and shelf |
| `stock_groups.py` | Groups of related S&P 500 stocks, built once from 2016–2020 returns; bellwethers |
| `trade_diagnostics.py` | Reconcile a completed baseline run and explain costs |
| `execution_cost_review.py` | Reprice fixed orders against saved quotes |
| `project.py` | Project paths, source snapshots and checked source relocation |

CLI modules use `uv run python -m intraday_research.MODULE --help`. Numerical strategy rules
remain with the execution modules; workflow modules own registrations, orchestration and
reports. New tests belong in `tests/`, general documentation in `docs/`, and notebooks in
`notebooks/`. Use fresh output directories and preserve failed attempts and source evidence.

## Guides

- [Strategy factory](strategy-factory.md): mass-generated rules, overfitting gates and
  layered combination. None of the three 18 October runs (intraday on five or 15 ETFs, daily
  and weekly on 16 ETFs) advances.
- [Fixed portfolio holdout protocol](protocols/fixed-portfolio-2026-holdout.md): a
  risk-balanced core with a trend overlay, registered before the January–August 2026 test;
  profitable after costs but behind the passive core, so it did not pass.
- [Paper trading](paper-trading.md): the fixed portfolio rebalanced monthly in an Alpaca
  paper account, its guards and the monthly routine.
- [Paper mix](paper-mix.md): the stock dip rule plus the ETF system, 50/50, run daily in a
  separate Alpaca paper account; its rules, checks and review.
- [Paper dashboard](paper-dashboard.md): one read-only local page with both paper
  accounts' return against SPY, drawdown against the backtest, positions and recent fills.
- [Paper ledger](paper-ledger.md): a self-run ledger that forward-tests any number of
  registered strategy books side by side at official closes, without a broker account; it
  starts with a copy of the paper mix and a SPY benchmark.
- [Listed universe](listed-universe.md): point-in-time US common stocks ranked 501–1,500 by dollar volume, with delisted names, for mid and small cap studies.
- [Stock relationships scope](stock-relationships-scope.md) and
  [protocol](protocols/stock-relationships.md): residual mean-reversion and pairs rules
  on point-in-time S&P 500 stocks, registered and run once; a gross edge in one residual
  variant, but no variant survives costs.
- [Slow stock factors protocol](protocols/stock-factors.md): monthly momentum and
  low-volatility baskets of S&P 500 stocks against an equal-weight benchmark, registered
  and run once; low costs, but no variant has a reliable edge.
- [Stock groups protocol](protocols/stock-groups.md): 16 groups of related S&P 500
  stocks (banks, semiconductors, utilities and others), built once from 2016–2020 residual
  returns before any strategy return; the universe for the single-stock strategy factory.
- [Single-stock factory round 1 protocol](protocols/stock-events.md): quiet dips, group
  breakaways and bellwether spillover (7 variants), registered before any return; development
  2017–2020, held out 2021–2025.
- [Single-stock factory round 2 protocol](protocols/stock-events-round2.md): short-sale
  pressure, group capitulation and a learned ranker (5 variants), registered before any
  return; development 2017–2020 (2018–2020 for the ranker), held out 2021–2025.
- [Single-stock factory round 3 protocol](protocols/stock-events-round3.md): 8-K filing
  events held for 20 to 60 sessions (4 variants), registered before any return; development
  2017–2020, held out 2021–2025.
- [Single-stock factory round 4 protocol](protocols/stock-events-round4.md): mid and
  small caps from the listed universe, peer breakaways and a learned ranker (3 variants),
  registered before any return; development 2017–2020 (2018–2020 for the ranker), held out
  2021–2025. None of the 3 passed development.
- [Single-stock factory round 5 protocol](protocols/stock-events-round5.md): round 3's
  four 8-K filing rules on the listed universe's mid and small caps, with companies from the
  listed identity map (4 variants), registered before any return; development 2017–2020,
  held out 2021–2025.
- [Single-stock factory round 3b protocol](protocols/stock-events-round3b.md): round 3's
  four 8-K rules rerun on a rebuilt 8-K table, a corrected hand map and controls kept a
  holding period from the event, registered before any return; development 2017–2020, held
  out 2021–2025.
- [Single-stock factory round 6 protocol](protocols/stock-events-round6.md): insider
  purchases (clusters of buyers, chief-officer buys and buys after a bad 8-K) on the listed
  universe's mid and small caps (3 variants), registered before any return; development
  2017–2020, held out 2021–2025.
- [Noise-band intraday protocol](protocols/noise-band.md): Zarattini, Aziz and Barbon's
  intraday momentum on SPY and QQQ as published (2 variants), registered before any return;
  development February 2016 to May 2024, held out June 2024 to December 2025.
- [Rule generator](rule-generator.md): random daily-close single-stock rules from a
  fixed grammar, registered in a hash chain before any return, screened on 2017–2020 and
  sent once to 2021–2025; the first batch of 20 had no development pass.
- [Research guide](research-guide.md): data acquisition, baseline rules, diagnostics,
  walk-forward and the original baseline holdout.
- [Agent workflow](agent-workflow.md): discovery → proposal → registration → simulation,
  including its separately authorized development dates.
- [Studies and results](studies.md): protocols, reproduction commands and saved reports.
- [SPY gap mechanics pilot](spy-gap-pilot-results-20260915.md): completed retrospective
  three-day replay; not economic qualification.
- [SPY 2025 economic screen](spy-gap-development-results-20260916.md): completed;
  all four scenarios lost and the exact configuration does not advance.
- [File relocation and provenance](file-layout.md): previous names, current locations,
  snapshot integrity and the boundary around older implementations.
- [Nasdaq futures design](protocols/nasdaq-futures.md): proposed experiment and missing inputs.

## Verify

```sh
uv lock --check
uv run ruff check --no-cache .
uv run ruff format --check --no-cache .
uv run python -m unittest -v
```

For one module: `uv run python -m unittest -v tests.test_agent_workflow`.
`backtest validate` checks data readiness; the sample screen above exercises the complete
local data → simulation → report flow. No separate service health endpoint, build,
type-checker or database migration command exists.

Credentials, `.venv/`, data, results and generated caches remain local and ignored.
Run folders of the archived pre-factory studies were deleted in the 18 October 2026 storage
cleanup; their 13 registration-dependent tests are skipped with that reason.
