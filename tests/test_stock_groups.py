"""Stock groups: candidates, residuals, share classes, the tree split, stability, successors
and bellwethers. Fixtures are synthetic returns; no data snapshot is read.
"""

import unittest

import numpy as np
import pandas as pd

from intraday_research import stock_groups as sg

YEARS = ["2016", "2017"]


def days():
    return [str(d.date()) for d in pd.bdate_range("2016-01-04", "2017-12-29")]


def planted(seed=0, noise=1.0):
    """Two groups of 10 driven by their own factor, 10 loners, all with market beta 1."""
    rng = np.random.default_rng(seed)
    idx = days()
    market = rng.normal(0, 0.01, len(idx))
    f1, f2 = rng.normal(0, 0.01, (2, len(idx)))
    cols = {}
    for i in range(10):
        cols[f"A{i}"] = market + f1 + rng.normal(0, 0.01 * noise, len(idx))
        cols[f"B{i}"] = market + f2 + rng.normal(0, 0.01 * noise, len(idx))
        cols[f"L{i}"] = market + rng.normal(0, 0.012, len(idx))
    return pd.DataFrame(cols, index=idx)


class Groups(unittest.TestCase):
    def test_candidates_need_coverage_every_year_membership_and_one_source(self):
        ret = planted()
        ret.loc[ret.index.str[:4] == "2017", "A0"] = np.nan
        mask = pd.DataFrame(True, index=ret.index, columns=ret.columns)
        mask["A1"] = False
        switch = pd.DataFrame(False, index=ret.index, columns=ret.columns)
        switch.iloc[100, 2] = True
        names = sg.candidates(ret, mask, switch, YEARS, 0.95)
        self.assertNotIn("A0", names)
        self.assertNotIn("A1", names)
        self.assertNotIn(ret.columns[2], names)
        self.assertIn("B5", names)

    def test_residuals_remove_the_market(self):
        ret = planted()
        resid = sg.residuals(ret, YEARS)
        market = ret.mean(axis=1)
        for t in ["L0", "A0"]:
            self.assertLess(abs(np.corrcoef(resid[t], market)[0, 1]), 0.05)

    def test_share_classes_keep_the_more_traded(self):
        ret = planted()
        ret["A0X"] = ret["A0"] + 1e-5
        dv = pd.Series(1.0, index=ret.columns)
        dv["A0X"] = 5.0
        kept, dropped = sg.drop_share_classes(sg.residuals(ret, YEARS), dv, 0.95)
        self.assertEqual(dropped, ["A0"])
        self.assertIn("A0X", kept)

    def test_tree_finds_the_planted_groups_and_not_the_loners(self):
        resid = sg.residuals(planted(), YEARS)
        corr = resid.corr().to_numpy()
        found = [sorted(resid.columns[i] for i in g) for g in sg.split_tree(corr, 12, 0.25)]
        big = [g for g in found if len(g) >= 8]
        self.assertEqual(sorted(big), [[f"A{i}" for i in range(10)], [f"B{i}" for i in range(10)]])

    def test_a_large_tight_node_is_split(self):
        resid = sg.residuals(planted(), YEARS)
        corr = resid.corr().to_numpy()
        self.assertTrue(all(len(g) <= 6 for g in sg.split_tree(corr, 6, 0.25)))

    def test_stabilize_drops_a_member_that_is_weak_in_one_year(self):
        ret = planted()
        late = ret.index.str[:4] == "2017"
        ret.loc[late, "A3"] = ret.loc[late, "L0"].to_numpy() * 0.5 + 0.001
        resid = sg.residuals(ret, YEARS)
        names = list(resid.columns)
        year = resid.index.str[:4]
        yearly = [resid[year == y].corr().to_numpy() for y in YEARS]
        group = [names.index(f"A{i}") for i in range(10)]
        kept = sg.stabilize(group, yearly, 0.15, 8, 0.15)
        self.assertEqual(sorted(names[i] for i in kept), [f"A{i}" for i in range(10) if i != 3])
        self.assertIsNone(sg.stabilize(group[:9], yearly, 0.15, 9, 0.15))

    def test_successor_keeps_a_renamed_company_in_its_group(self):
        idx = days()[:6]
        mask = pd.DataFrame(False, index=idx, columns=["FB", "META", "X"])
        mask.loc[idx[:3], "FB"] = True
        mask.loc[idx[3:], "META"] = True
        mask["X"] = True
        groups = [{"name": "g", "tickers": ["FB", "X"]}]
        on = sg.active(groups, mask, {"FB": ["META"]})["g"]
        self.assertTrue(on["FB"].all())
        self.assertFalse(sg.active(groups, mask, {})["g"]["FB"].iloc[4])

    def test_bellwether_uses_past_volume_and_current_members(self):
        idx = days()[:8]
        dv = pd.DataFrame({"P": [1.0] * 8, "Q": [2.0] * 8}, index=idx)
        dv.loc[idx[4], "P"] = 100.0
        mask = pd.DataFrame(True, index=idx, columns=["P", "Q"])
        mask.loc[idx[7], "Q"] = False
        bw = sg.bellwethers([{"name": "g", "tickers": ["P", "Q"]}], mask, dv, window=3)["g"]
        self.assertTrue(bw.iloc[:3].isna().all())
        self.assertEqual(bw.iloc[3], "Q")
        self.assertEqual(bw.iloc[4], "Q")  # the spike on session 4 counts from session 5
        self.assertEqual(bw.iloc[5], "P")
        self.assertEqual(bw.iloc[7], "P")


if __name__ == "__main__":
    unittest.main()
