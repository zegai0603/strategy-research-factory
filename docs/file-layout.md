# File layout and historical provenance

All active Python imports now use `intraday_research`. Run CLI modules with
`uv run python -m intraday_research.MODULE` from the project root. All tests live in `tests/`.
There are no forwarding modules at the previous locations.

The frozen protocols and JSON configurations were moved without changing their bytes.
Original artifact names mentioned inside these recorded specifications and policies refer
to the previous identities in the table below. Saved `data/` and `runs/` files retain their
original names, contents, receipts and source snapshots.

## Source relocation receipt

`config/layout-migration.json` records the exact pre-refactor filename and SHA-256 digest,
new filename and new digest, plus the new provenance helper's digest. A historical source
check accepts only that exact pair. This records the authorized import/path refactor; it
does not claim that changed source bytes have their old hashes. Only Python sources receive
that exception. Configuration, policy, protocol and data content must still match exactly.
Missing files, unknown source versions, changed source sets and later edits fail verification.

New results snapshot the actual current files under their package paths and include the
relocation receipt and helper. Fresh baseline results save their configuration as
`config/baseline.json`. Historical run formats and their original snapshots are untouched.
Do not regenerate the relocation receipt to bless a strategy change; register new research
for subsequent behavioral changes.

The receipt covers only the implementation present immediately before this refactor.
Older discovery environments already incompatible with that implementation remain
incompatible: their archived code is not silently upgraded. In particular, a file move does
not authorize new development dates or change a policy's holdout boundary.

## Previous and current locations

| Previous file | Current file |
|---|---|
| `research.py` | [intraday_research/backtest.py](../intraday_research/backtest.py) |
| `engine.py` | [intraday_research/baseline_execution.py](../intraday_research/baseline_execution.py) |
| `catalogue_engine.py` | [intraday_research/liquidity_execution.py](../intraday_research/liquidity_execution.py) |
| `catalogue.py` | [intraday_research/strategy_catalogue.py](../intraday_research/strategy_catalogue.py) |
| `catalogue2.py` | [intraday_research/context_catalogue.py](../intraday_research/context_catalogue.py) |
| `volume_extension.py` | [intraday_research/relative_volume_study.py](../intraday_research/relative_volume_study.py) |
| `discovery.py` | [intraday_research/agent_workflow.py](../intraday_research/agent_workflow.py) |
| `diagnose.py` | [intraday_research/trade_diagnostics.py](../intraday_research/trade_diagnostics.py) |
| `cost_review.py` | [intraday_research/execution_cost_review.py](../intraday_research/execution_cost_review.py) |
| `recent_data.py` | [intraday_research/annual_data_import.py](../intraday_research/annual_data_import.py) |
| `market_data.py` | [intraday_research/market_data.py](../intraday_research/market_data.py) |
| `tests/test_research.py` | [tests/test_backtest.py](../tests/test_backtest.py) |
| `test_catalogue.py` | [tests/test_strategy_catalogue.py](../tests/test_strategy_catalogue.py) |
| `test_catalogue2.py` | [tests/test_context_catalogue.py](../tests/test_context_catalogue.py) |
| `test_volume_extension.py` | [tests/test_relative_volume_study.py](../tests/test_relative_volume_study.py) |
| `test_discovery.py` | [tests/test_agent_workflow.py](../tests/test_agent_workflow.py) |
| `tests/test_cost_review.py` | [tests/test_execution_cost_review.py](../tests/test_execution_cost_review.py) |
| `tests/test_recent_data.py` | [tests/test_annual_data_import.py](../tests/test_annual_data_import.py) |
| `config.json` | [config/baseline.json](../config/baseline.json) |
| `catalogue_plan.json` | [config/strategy_catalogue.json](../config/strategy_catalogue.json) |
| `catalogue2_plan.json` | [config/context_catalogue.json](../config/context_catalogue.json) |
| `volume_extension_plan.json` | [config/relative_volume.json](../config/relative_volume.json) |
| `discovery_policy.json` | [config/discovery_policy.json](../config/discovery_policy.json) |
| `discovery_proposal.json` | [config/discovery_proposal.json](../config/discovery_proposal.json) |
| `CATALOGUE.md` | [docs/protocols/strategy-catalogue.md](../docs/protocols/strategy-catalogue.md) |
| `CATALOGUE2.md` | [docs/protocols/context-catalogue.md](../docs/protocols/context-catalogue.md) |
| `VOLUME_EXTENSION.md` | [docs/protocols/relative-volume.md](../docs/protocols/relative-volume.md) |
| `NASDAQ_EXPERIMENT.md` | [docs/protocols/nasdaq-futures.md](../docs/protocols/nasdaq-futures.md) |
| `DISCOVERY.md` | [docs/agent-workflow.md](../docs/agent-workflow.md) |
| `notebooks/research.ipynb` | [notebooks/inspect_results.ipynb](../notebooks/inspect_results.ipynb) |
