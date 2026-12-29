# Strategy Research Factory

> **This is a public copy of my private repo, taken on 29 December 2026.** I left out the old commit history, the market data and the saved runs.

If you test thousands of trading rules, some will look great by luck. I wanted to see how much of a good backtest is luck, so I built a pipeline that makes thousands of simple ETF rules and then tries to prove them wrong.

**None of the 9,256 rules passed.**

![The selected rules climb steadily until 2023, then go flat on data they had not seen](docs/images/factory-oos-collapse.png)

The mix it picked had a Sharpe of 2.60 on the data it was chosen on, and -0.27 on the final test.

## How it works

1. Generate rules from families such as trend, reversal, pairs and rotation, each in both directions.
2. Charge realistic costs, then repeat with worse costs and with a delayed fill.
3. Keep the rules that pass on the first period, and drop the ones that move together.
4. Correct for how many rules were tried, using the Deflated Sharpe ratio and the probability of backtest overfitting.
5. Test on later data the rules never saw.

## Results

| Run | Rules | Passed Deflated Sharpe of 0.95 |
| --- | --- | --- |
| Three runs: two intraday, one daily | 9,256 | 0 |

After that I stopped searching. I wrote down one simple portfolio and its pass mark, then tested it once on January to August 2026. It made money after costs (Sharpe 1.87) but was behind just holding the same ETFs (1.96), so it did not pass. About 165 trading days is too short to tell those two apart.

## Where to look

| File | What it does |
| --- | --- |
| `intraday_research/factory_strategies.py` | Generates the rules |
| `intraday_research/factory_selection.py` | Deflated Sharpe, overfitting check and decorrelation |
| `intraday_research/strategy_factory.py` | The pipeline and the simulated account |
| `intraday_research/fixed_portfolio.py` | The one-shot 2026 test, which refuses to run if anything changed |
| `intraday_research/paper_rebalancer.py` | Paper trading, with checks for stale data and duplicate orders |

## Tests

```sh
uv sync --locked
uv run python -m unittest
```

Market data and saved runs are not included, so the few tests that need them are skipped. The full study list and commands are in [docs/reference.md](docs/reference.md). Links there into `runs/` point to saved reports that I kept private.

## Limits

- Fees and slippage are assumed, not measured from real quotes.
- Many rules are close cousins, so 9,256 overstates the number of independent tries.
- The overfitting correction was done per run, not across all three.
- Paper trading only. Nothing here is investment advice.

I built this with AI coding agents.
