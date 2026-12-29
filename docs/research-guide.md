# Research guide

Run all commands from the project root. Return to the [project overview](../README.md).

## Diagnose the pilot

To diagnose the original pilot using its existing data and unchanged parameters:

```sh
uv run python -m intraday_research.trade_diagnostics runs/20260910T094542Z-6a429919 --out runs/my-pilot-diagnostic
```

Use a new output directory. The diagnostic verifies source/data provenance, reproduces the original
results, independently reconciles every order and minute of equity, and writes an HTML report plus
CSV cost breakdowns for every original variant and the combined account. Gross P&L uses the original
quantities at minute opens; the separately labelled zero-cost resimulation can have different sizes.
Standalone strategy results are not additive portfolio contributions. No data download is required.

The subsequent execution-cost review reprices the three retained trend/VWAP hypotheses using
archived SIP bid/ask quotes at their original order times. It compares stated IBKR and Alpaca fee
scenarios with execution-delay and price-buffer sensitivities. Reproduce it from the saved inputs:

```sh
uv run python -m intraday_research.execution_cost_review
```

Its report is `runs/execution-cost-review-20260910/report.html`; `method.md` there records the
fee sources, quote protocol and limitations. This is a fixed-order cost sensitivity, not a fresh
backtest: quantities remain frozen, partial fills are unmodeled, and 2026 fees are applied to the
2024 tape. Original strategy rules, configuration and pilot results remain unchanged.

## Download a reproducible history snapshot

Copy `.env.example` to `.env` and set your Alpaca data API credentials **locally**. Do not paste secrets into chat. The connected Codex account does not automatically supply credentials to a Python process. The downloader only sends GET requests to `data.alpaca.markets`.

```sh
cp .env.example .env
# Edit .env locally, then:
uv run python -m intraday_research.backtest download --out data/development --start 2016-01-01 --end 2024-12-31
uv run python -m intraday_research.backtest validate --data data/development
uv run python -m intraday_research.backtest screen --data data/development
uv run python -m intraday_research.backtest walkforward --data data/development
```

The downloader requests `feed=sip` explicitly, follows all pages, retries throttled/server responses, and saves raw minute bars, dividend/split-adjusted daily SPY benchmark bars, corporate-action responses, and SHA-256 checksums. The requested dates are inclusive. Use a new output directory for a new snapshot; incomplete downloads have no manifest and cannot be used. A failed download may need restarting into a new directory.

Alpaca documents historical SIP queries without a subscription when the query end is at least 15 minutes old; access and historical coverage must be checked for your account. This setup has verified the connected connector, not a local REST credential pair. Sources: [data plans](https://docs.alpaca.markets/us/docs/about-market-data-api), [market-data FAQ](https://docs.alpaca.markets/us/docs/market-data-faq).

Connector JSON exports can also be imported. Put one response per symbol in `SPY.json`, etc. Each must contain `request` and `bars` (or be wrapped in `structuredContent`), use `1Min` and `sip`, cover the same interval, and remain below the connector record cap:

```sh
uv run python -m intraday_research.backtest import --source data/import --out data/another-snapshot
```

## The experiments

Settings and search ranges are in `config/baseline.json`:

| Family | Exact rule | Parameters |
|---|---|---|
| Opening range | After the opening interval, hold long above its high or short below its low; retain direction until an opposite breakout or scheduled exit | 15, 30, 60 minutes |
| Trend | Long/short according to the last completed five-minute close relative to the mean of the last N completed closes | N = 3, 6, 12 |
| VWAP reversion | Fade deviations from session VWAP beyond a threshold; flatten inside the threshold | 15, 30, 60 basis points |
| Relative value | Fade the difference between SPY and QQQ returns since that session's open, with opposing legs; flatten inside the threshold | 15, 30, 60 basis points |

Signals reset each session. These are hypotheses, not recommended trades. The relative-value pair is dollar-weighted, not a fitted beta-neutral hedge. The first two families can be highly correlated.

The screen selects one parameter per family using training daily-return Sharpe (net return only when the sample is too short to publish Sharpe), then averages those four directional signals and resimulates one account. The complete parameter table remains visible. Rejected candidates are recorded and excluded; a family without a valid candidate leaves its allocation in cash. The walk-forward command selects parameters using the preceding three calendar years and applies them to the following calendar year, carrying the combined account equity across evaluation folds. At least 200 observed sessions per training year are required. Folds never train on their subsequent evaluation data. Human changes based on fold results still count as development.

## Execution and data assumptions

- Five-minute signals use only completed minutes, and execute at the next minute's open with adverse slippage. There are no same-candle stop/target fills, queue-position assumptions or limit-order touch fills.
- Whole shares, 20% target cap per symbol, 95% target gross exposure, one shared capital pool. Orders that release cash precede orders that use it. Signal changes and risk reductions trigger orders; positions are not continuously resized for tiny weight drift. A run fails on rejected orders, nonpositive equity, actual marked gross exposure above 1.001x, or a failure to flatten.
- Scheduled flattening uses the final regular-session minute's open, including exchange early closes. The simulation cannot prove that a live order would fill then.
- Cost defaults are **research assumptions**, not a broker quote: $0.0035/share with a $0.35 minimum, 9% service tax on that commission, $0.001/share other fees, and 2 bps execution friction **per side** combining spread/slippage. They are editable and recorded with every run. The stress scenario doubles commissions, other fees, borrow and execution friction; a separate scenario delays signals by two minutes while retaining the scheduled closing exit.
- Short borrow defaults to 3% annualized, conservatively charging one full day on the covered notional for **every short cover**, including intraday covers. Fees are charged inside the simulation and reduce later buying power. This is not a claim about IBKR/Alpaca intraday charging. Historical short availability is unknown. Cash earns zero interest; margin borrowing is not used.
- Impossible OHLC, duplicate bars, nonfinite data, changed checksums and malformed timestamps fail validation. Any missing minute in any instrument excludes the **entire shared session**, with the exact gaps reported. No prices are invented. Such exclusions may bias results; clean data is required for the final freeze gate.
- Raw prices are not compared across session boundaries, avoiding split/dividend gaps in these intraday signals. Corporate-action records are archived for inspection but are not used as point-in-time predictive features: Alpaca returns them by processing date, which does not certify announcement-time availability.
- With REST-downloaded benchmark data, the comparator is a dividend/split-adjusted SPY buy-and-hold **total-return proxy**, before benchmark investment costs. It is not the exact S&P 500 index. Connector-only imports display a clearly labelled price-only comparator and cannot pass the total-return benchmark gate.

## Reports and research integrity

Each timestamped `runs/` directory includes:

- `report.html`: self-contained interactive equity chart, candidate table, stress results, gates, yearly returns and data limitations.
- `orders.csv`, `trades.csv`, `equity.csv`, `daily_returns.csv`, `yearly_returns.csv`.
- `experiments.jsonl`: every started/evaluated experiment, including failure records.
- `run.json`, `config/baseline.json`, `data_quality.json`, `results.json`, and source/lockfile snapshots.

Sharpe is calculated from daily account returns, not annualized minute observations, and is suppressed below 60 sessions. Annualized return is suppressed below 252 sessions. A seeded five-session block-bootstrap diagnostic on the combined daily returns requires at least 252 observations. Its one-sided p-value receives a conservative Bonferroni correction using the recorded started experiments across the run directory. It does not correct unknown trials, deleted history, or all possible market dependence. Keep the experiment history intact.

Down-market results include returns on benchmark-negative days and individual calendar years. Those descriptions do not establish profitability in every bear market. The report never automatically activates a strategy or submits an order.

## Reserved holdout: do not run during setup

The legacy baseline configuration ends development on December 31, 2024 and retains its
original January 2025–August 2026 holdout for reproduction. The separately registered current
agent pipeline now permits 2025 development and reserves January–August 2026; use [the agent workflow](agent-workflow.md)
for that workflow. Do not mix the legacy freeze/holdout commands with the new development split.
On 18 October 2026 the January–August 2026 holdout was allotted to the
[fixed portfolio protocol](protocols/fixed-portfolio-2026-holdout.md) and spent the same day;
those months are no longer unseen for any workflow here.

After completing development and reviewing walk-forward evidence, freeze the selected screen. This requires at least 756 clean development sessions, data through the configured boundary, and a total-return benchmark:

```sh
uv run python -m intraday_research.backtest freeze runs/YOUR_DEVELOPMENT_RUN
```

Only when intentionally consuming the final test:

```sh
uv run python -m intraday_research.backtest download --out data/holdout --start 2025-01-01 --end 2026-08-31
uv run python -m intraday_research.backtest holdout --data data/holdout --frozen runs/YOUR_DEVELOPMENT_RUN/frozen.json
```

The holdout command requires the exact frozen configuration and source hashes. It writes a consumption receipt before evaluation and refuses a second evaluation against that receipt. If a run fails after consumption, inspect the saved failure rather than treating the history as untouched. These are local research guardrails; they cannot prevent a researcher from manually changing files or using another workspace.

## Reproducible environment

VectorBT 0.28.5 is pinned through `uv.lock`; Plotly is constrained below 6 to avoid the
observed template incompatibility with newer releases. Synthetic test fixtures are not used
in research reports.
