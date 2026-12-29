"""Authorized annual routing contracts, using synthetic prices only."""

import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import exchange_calendars as xc
import pandas as pd

from intraday_research.agent_workflow import (
    _evaluate,
    read,
    route,
    strategy_signal,
    validate_policy,
)
from intraday_research.gap_signals import FAMILY, validate_gap_replay
from tests.test_gap_pilot import gap_bars, gap_policy
from tests.test_strategy_catalogue import PLAN

ARCHIVED = unittest.skipUnless(
    Path("runs/post-uso-discovery-input-20260914/policy.json").exists(),
    "archived study registration was removed in the 2026-10-18 storage cleanup",
)


def development_policy():
    policy = gap_policy()
    policy.update(
        stage="bounded_development",
        evaluation=[{"folder": "data/recent-2025", "start": "2025-01-01", "end": "2025-12-31"}],
        prior_comparison_floor=222,
        replay_order="newest_year_first",
    )
    policy["gap_replay"].update(
        basis="retrospective_exploratory_development",
        authorized_on="2026-09-16",
        corporate_action_status=dict.fromkeys(
            xc.get_calendar("XNYS", start="2025-01-01", end="2025-12-31").sessions.strftime(
                "%Y-%m-%d"
            ),
            "clear",
        ),
    )
    return policy


class GapDevelopmentChecks(unittest.TestCase):
    @ARCHIVED
    def test_scope_cannot_expand_or_reuse_pilot_exception(self):
        validate_policy(development_policy())
        for change in [
            {"evaluation": [{"start": "2025-01-01", "end": "2026-01-01"}]},
            {"evaluation": [{"start": "2025-04-01", "end": "2025-12-31"}]},
            {"total_variant_budget": 2},
            {"prior_comparison_floor": 221},
            {"selector": {"lookback_sessions": 1}},
            {"gap_replay": gap_policy()["gap_replay"]},
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_gap_replay(development_policy() | change)
        for status_change in ["missing", "2026"]:
            p = development_policy()
            status = p["gap_replay"]["corporate_action_status"]
            if status_change == "missing":
                status.pop("2025-01-10")
            else:
                status["2026-01-02"] = "clear"
            with self.assertRaises(ValueError):
                validate_gap_replay(p)

    @ARCHIVED
    def test_context_and_selector_carry_across_quarter_causally(self):
        dates = [
            "2025-03-24",
            "2025-03-25",
            "2025-03-26",
            "2025-03-27",
            "2025-03-28",
            "2025-03-31",
            "2025-04-01",
        ]
        bars = gap_bars(dates, list(range(100, 107)))
        policy = development_policy()
        signal = strategy_signal(bars, FAMILY, 30, PLAN, policy)
        routed, choices = route(bars, signal, ["SPY"], policy["selector"])
        self.assertEqual([c["selected"] for c in choices], [""] * 5 + ["SPY"] * 2)
        self.assertEqual(routed.loc["2025-04-01 13:35:00+00:00", "SPY"], -1)
        changed = copy.deepcopy(bars)
        changed["volume"].loc["2025-04-01":] = 0
        pd.testing.assert_frame_equal(
            routed, route(changed, signal, ["SPY"], policy["selector"])[0]
        )
        policy["gap_replay"]["corporate_action_status"]["2025-03-31"] = "unverified"
        masked = strategy_signal(bars, FAMILY, 30, PLAN, policy)
        self.assertFalse(masked.loc["2025-03-31":].any().any())

    @ARCHIVED
    def test_actual_yearly_path_warmup_context_artifacts_and_account(self):
        policy = development_policy()
        dates = [
            "2025-03-24",
            "2025-03-25",
            "2025-03-26",
            "2025-03-27",
            "2025-03-28",
            "2025-03-31",
            "2025-04-01",
        ]
        annual = gap_bars(dates, list(range(100, 107)))
        trial = {
            "id": "spy-gap-30",
            "parameter": 30,
            "blocked": None,
            "spec": {"id": "spy-gap", "family": FAMILY, "symbols": ["SPY"]},
        }
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            with patch(
                "intraday_research.agent_workflow.load_period",
                side_effect=[
                    (annual, {"expected_sessions": 7, "complete_sessions": 7}),
                    (gap_bars(), {}),
                ],
            ):
                _evaluate(folder, policy, {"multiplicity": 223, "trials": [trial]})
            self.assertEqual(read(folder / "completion.json")["status"], "COMPLETE")
            self.assertEqual(
                read(folder / "2025/completion.json")["data_basis"],
                "retrospective_exploratory_development",
            )
            for scenario in PLAN["scenarios"]:
                run = folder / "2025" / ("spy-gap-30--" + scenario)
                signal = pd.read_parquet(run / "signals.parquet")
                self.assertEqual(len(signal), 780)
                self.assertEqual(signal.iloc[5, 0], -1)
                self.assertEqual(signal.iloc[395, 0], -1)
                daily = pd.read_csv(run / "daily.csv")
                self.assertAlmostEqual(daily.pnl.sum(), daily.equity.iloc[-1] - 100000)
                self.assertNotEqual(daily.equity.iloc[0], 100000)
                self.assertTrue(read(run / "metrics.json")["valid"])
                self.assertEqual(len(pd.read_parquet(run / "targets.parquet")), 780)
            pilot = folder / "2025/spy-gap-30--pilot_sanity"
            self.assertEqual(len(pd.read_parquet(pilot / "equity.parquet")), 1170)
