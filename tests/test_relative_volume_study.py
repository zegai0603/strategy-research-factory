"""Checks specific to the fixed extension; existing suites cover shared strategy/execution."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

import intraday_research.relative_volume_study as extension
from intraday_research.context_catalogue import context_directions
from tests.test_context_catalogue import combine, observed
from tests.test_strategy_catalogue import fixture

ARCHIVED = unittest.skipUnless(
    Path("runs/volume-extension-registration/preregistration.json").exists(),
    "archived study registration was removed in the 2026-10-18 storage cleanup",
)


class ExtensionChecks(unittest.TestCase):
    @ARCHIVED
    def test_registration_locks_variants_sources_and_dates(self):
        plan = extension.read_plan()
        self.assertEqual(plan["hypothesis_budget"], 2)
        self.assertEqual(len(plan["blocks"]), 4)
        jobs = json.loads((extension.DATA / "requests.json").read_text())
        self.assertEqual(len(jobs), 253)
        self.assertTrue(all(j["key"] < "2025-01-01" for j in jobs))

    @ARCHIVED
    def test_history_crosses_month_boundary_and_resets_between_blocks(self):
        plan = extension.read_plan()
        panels = [observed(fixture(390, f"2018-10-{d:02}T13:30:00Z")) for d in [25, 26, 29, 30, 31]]
        today = observed(fixture(390, "2018-11-01T13:30:00Z"))
        today["volume"].iloc[:30, 0] *= 3
        for field in ["open", "close", "high", "low", "vwap"]:
            today[field].iloc[29:, 0] += 1
        full = combine(panels + [today])
        result = context_directions(full, extension.FAMILY, 2, plan).loc[today["close"].index]
        self.assertTrue(result.iloc[30:150, 0].eq(1).all())
        self.assertFalse(context_directions(today, extension.FAMILY, 2, plan).any().any())

    @ARCHIVED
    def test_gates_do_not_promote_sparse_or_cost_fragile_results(self):
        plan = extension.read_plan()
        row = pd.Series(
            {
                "sessions": 200,
                "active_sessions": 25,
                "top5_day_share": 0.3,
                "top_period_share": 0.4,
                "family_positive_fraction": 1,
                "p_bonferroni": 0.01,
            }
        )
        scenarios = pd.DataFrame(
            {"valid": [True] * 4, "net_pnl": [100] * 4, "max_drawdown": [0.01] * 4}
        )
        periods = pd.Series([10, 20, 30, 40])
        quality = [{"coverage": 1}] * 4
        self.assertTrue(all(extension.gate_checks(row, scenarios, periods, quality, plan).values()))
        row.active_sessions = 5
        scenarios.loc[1, "net_pnl"] = -1
        gates = extension.gate_checks(row, scenarios, periods, quality, plan)
        self.assertFalse(gates["active_sessions"])
        self.assertFalse(gates["positive_all_scenarios"])

    def test_repair_evidence_fails_closed(self):
        with tempfile.TemporaryDirectory() as d, patch.object(extension, "DATA", Path(d)):
            path = Path(d)
            job = {
                "key": "0",
                "symbol": "GLD",
                "start": "2018-10-01T15:00:00Z",
                "end": "2018-10-01T15:01:00Z",
            }
            (path / "gap_requests.json").write_text(json.dumps([job]))
            self.assertEqual(extension.resolved_gaps()[0], {})
            request = {
                "symbols": ["GLD"],
                "start": job["start"],
                "end": job["end"],
                "feed": "sip",
                "sort": "asc",
                "limit": 10000,
                "timeframe": "1Min",
            }
            trade = {"timestamp": job["start"], "conditions": ["I"], "size": 10, "price": 120}
            bodies = {
                "bars": {"request": request, "counts": {"records": 0}, "bars": {"GLD": []}},
                "trades": {
                    "request": request,
                    "counts": {"records": 1},
                    "trades": {"GLD": [trade]},
                },
            }
            for kind, b in bodies.items():
                (path / f"{kind}-0.json").write_text(json.dumps({"data": b}))
            self.assertEqual(len(extension.resolved_gaps()[0]), 1)
            bodies["trades"]["counts"]["records"] = 10000
            (path / "trades-0.json").write_text(json.dumps({"data": bodies["trades"]}))
            self.assertEqual(extension.resolved_gaps()[0], {})


if __name__ == "__main__":
    unittest.main()
