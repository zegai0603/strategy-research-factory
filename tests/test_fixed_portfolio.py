"""Registered fixed-portfolio rules, causality and holdout refusal.

Fixtures are synthetic random walks and never research evidence.
"""

import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from intraday_research.factory_data import load_daily_panel
from intraday_research.fixed_portfolio import REGISTRATION, targets
from tests.test_strategy_factory import DAILY, write_daily

REG = json.loads(Path(REGISTRATION).read_text())


def plan_for(root, reserved=("2026-01-01", "2026-08-31")):
    return {"symbols": DAILY["symbols"], "reserved_holdout": list(reserved) if reserved else None,
            "splits": {"validation": ["2024-07-01", "2024-09-30"],
                       "test": ["2024-10-01", "2024-12-31"]},
            "data": {"total_return": str(root / "total"), "price": str(root / "price")}}  # fmt: skip


class FixedPortfolioChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        write_daily(root / "a")
        write_daily(root / "b", shock_after=pd.Timestamp("2024-06-03"))
        cls.panel = load_daily_panel(plan_for(root / "a"))
        cls.shocked = load_daily_panel(plan_for(root / "b"))
        cls.root = root

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_registration_matches_the_documented_rules(self):
        self.assertEqual(REG["rules"]["vol_lookback"], 60)
        self.assertEqual(REG["rules"]["trend_lookback"], 250)
        self.assertEqual(REG["rules"]["core_share"], 0.5)
        self.assertEqual(REG["holdout"]["window"], ["2026-01-01", "2026-08-31"])
        self.assertEqual(len(REG["symbols"]), 16)

    def test_future_prices_never_change_earlier_targets(self):
        before = self.panel.sessions.index < "2024-06-03"
        for overlay in [True, False]:
            a = targets(self.panel, REG["rules"], overlay)
            b = targets(self.shocked, REG["rules"], overlay)
            pd.testing.assert_frame_equal(a[before], b[before])

    def test_overlay_holds_half_to_all_of_the_core_and_changes_monthly(self):
        core = targets(self.panel, REG["rules"], overlay=False)
        mix = targets(self.panel, REG["rules"])
        live = core.sum(axis=1) > 0
        np.testing.assert_allclose(core[live].sum(axis=1), 1.0)
        ratio = (mix[live] / core[live]).to_numpy()
        self.assertTrue(np.isin(np.round(ratio, 12), [0.5, 1.0]).all())
        month = pd.to_datetime(mix.index).to_period("M")
        changed = mix.diff().abs().sum(axis=1) > 0
        last = np.r_[month[1:] != month[:-1], True]
        self.assertTrue((~changed | last).all())

    def test_history_loader_refuses_the_holdout(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_daily(Path(tmp), start="2025-12-01", end="2026-01-09")
            plan = plan_for(Path(tmp))
            plan["splits"] = {"test": ["2025-12-01", "2026-01-09"]}
            with self.assertRaisesRegex(ValueError, "Reserved holdout"):
                load_daily_panel(plan)
            plan["reserved_holdout"] = None
            plan["splits"] = {"holdout": ["2026-01-01", "2026-01-06"]}
            with self.assertRaisesRegex(ValueError, "after the last configured window"):
                load_daily_panel(plan)


if __name__ == "__main__":
    unittest.main()
