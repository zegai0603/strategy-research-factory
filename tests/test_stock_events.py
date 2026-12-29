"""Round 1 rules: the quiet-dip filter on the catalogue engine, the fixed-hold account, group
breakaways, bellwether spillover, renamed tickers and the held-out receipt. Fixtures are
synthetic bars; no snapshot is read.
"""

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd

from intraday_research import stock_events as se

CATALOGUE = Path("research/strategy-catalogue/stock_dip.py")
RULES = {"positions": {"weight": 0.05, "max_positions": 20, "hold_sessions": 5},
         "costs": {"sell_fee_bps": 0.3, "borrow": {"base": 0.005, "stress": 0.03}},
         "breakaway": {"window": 3, "threshold": 3.0}}  # fmt: skip


def days(n, start="2016-01-04"):
    return [str(d.date()) for d in pd.bdate_range(start, periods=n)]


def dip_panel(n=420, k=40, seed=1):
    rng = np.random.default_rng(seed)
    idx = days(n)
    r = rng.normal(0.0005, 0.02, (n, k))
    close = pd.DataFrame(50 * np.exp(np.cumsum(r, axis=0)), index=idx,
                         columns=[f"S{i:02d}" for i in range(k)])  # fmt: skip
    gap = rng.normal(0, 0.006, (n, k))
    open_ = close.shift(1) * np.exp(gap)
    open_.iloc[0] = close.iloc[0]
    hi = np.maximum(open_, close) * 1.01
    lo = np.minimum(open_, close) * 0.99
    vol = pd.DataFrame(rng.integers(1e5, 2e5, (n, k)).astype(float), index=idx,
                       columns=close.columns)  # fmt: skip
    px = {"open": open_, "high": hi, "low": lo, "close": close, "volume": vol}
    mask = pd.DataFrame(True, index=idx, columns=close.columns)
    return px, mask


class QuietDips(unittest.TestCase):
    def setUp(self):
        self.px, self.mask = dip_panel()
        self.ind = se.dip_indicators(self.px, self.mask)
        self.lo, self.hi = self.px["close"].index[260], self.px["close"].index[-1]

    @unittest.skipUnless(CATALOGUE.exists(), "catalogue code not present")
    def test_plain_rule_matches_the_catalogue_engine(self):
        spec = importlib.util.spec_from_file_location("stock_dip", CATALOGUE)
        sd = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sd)
        elig, trend, rsi, ma5, ibs = sd.indicators(self.px, self.mask)
        for at, slip in [("close", 0.0), ("close", 5.0), ("open", 2.0)]:
            want, log, _ = sd.simulate(self.px, elig, trend, rsi, ma5, ibs, "rsi2", at=at,
                                       slip=slip, start=self.lo)  # fmt: skip
            got, entries = se.dip_simulate(self.px, self.ind, self.lo, self.hi, at, slip)
            want.index = want.index.strftime("%Y-%m-%d")
            pd.testing.assert_series_equal(got, want.loc[self.lo :], check_names=False)
            self.assertEqual(entries, len(log))
            self.assertGreater(entries, 20)

    def test_loud_candidates_are_never_bought_and_the_control_skips_as_many(self):
        loud = pd.DataFrame(False, index=self.mask.index, columns=self.mask.columns)
        loud.iloc[:, :20] = True
        base, n_plain = se.dip_simulate(self.px, self.ind, self.lo, self.hi)
        quiet, n_quiet = se.dip_simulate(self.px, self.ind, self.lo, self.hi, loud=loud)
        _, n_ctrl = se.dip_simulate(self.px, self.ind, self.lo, self.hi, loud=loud,
                                       rng=np.random.default_rng(0))  # fmt: skip
        self.assertFalse(base.equals(quiet))
        self.assertLess(n_quiet, n_plain)
        self.assertGreater(n_ctrl, 0)
        # every name loud: nothing is bought, and the control skips everything too
        everything = loud | True
        flat, n_flat = se.dip_simulate(self.px, self.ind, self.lo, self.hi, loud=everything)
        _, n_flat_ctrl = se.dip_simulate(self.px, self.ind, self.lo, self.hi, loud=everything,
                                         rng=np.random.default_rng(0))  # fmt: skip
        self.assertEqual((n_flat, n_flat_ctrl), (0, 0))
        self.assertEqual(float(flat.abs().sum()), 0.0)

    def test_loud_labels(self):
        idx = days(60)
        close = pd.DataFrame({"G": 100.0, "D": 100.0}, index=idx)
        open_ = close.copy()
        close.loc[idx[-2], ["G", "D"]] = 96.0
        close.loc[idx[-1], ["G", "D"]] = 90.0
        open_.loc[idx[-2], "G"], open_.loc[idx[-1], "G"] = 95.0, 91.0  # gaps: -5% then -5%
        open_.loc[idx[-2], "D"], open_.loc[idx[-1], "D"] = 99.9, 95.9  # small gaps
        gap = se.loud_gap({"close": close, "open": open_})
        self.assertTrue(gap.at[idx[-1], "G"])
        self.assertFalse(gap.at[idx[-1], "D"])
        vol = pd.DataFrame({"V": 100.0}, index=idx)
        vol.loc[idx[-2], "V"] = 250.0
        loud = se.loud_volume({"volume": vol})["V"]
        self.assertTrue(loud.iloc[-2] and loud.iloc[-1])
        self.assertFalse(loud.iloc[-3])
        news = pd.DataFrame({"N": 0}, index=idx)
        news.loc[idx[10], "N"] = 1
        flags = se.loud_events(news, news * 0)["N"]
        self.assertEqual(list(np.flatnonzero(flags.to_numpy())), [10, 11])


class Account(unittest.TestCase):
    def setUp(self):
        self.idx = days(12)
        self.close = pd.DataFrame({"X": np.linspace(100, 111, 12), "Y": 50.0}, index=self.idx)
        self.open_ = self.close.shift(1).fillna(100.0) + 0.5

    def test_a_long_is_held_five_sessions_and_pays_slippage_both_ways(self):
        run = se.simulate(self.idx, self.close, self.open_, {2: [("X", 1, 1.0)]}, RULES, "gross")
        self.assertEqual(run.positions.iloc[2], 1)
        self.assertEqual(run.positions.iloc[6], 1)
        self.assertEqual(run.positions.iloc[7], 0)
        gain = 0.05 * (self.close.X.iloc[7] / self.close.X.iloc[2] - 1)
        self.assertAlmostEqual(run.equity.iloc[-1], 1 + gain, places=10)
        base = se.simulate(self.idx, self.close, self.open_, {2: [("X", 1, 1.0)]}, RULES, "base")
        self.assertAlmostEqual(run.equity.iloc[-1] - base.equity.iloc[-1],
                               0.05 * 2e-4 * (1 + self.close.X.iloc[7] / self.close.X.iloc[2])
                               + 0.05 * 0.3e-4 * self.close.X.iloc[7] / self.close.X.iloc[2],
                               places=6)  # fmt: skip

    def test_a_short_pays_borrow_and_loses_when_the_price_rises(self):
        run = se.simulate(self.idx, self.close, self.open_, {2: [("X", -1, 1.0)]}, RULES,
                          "stress")  # fmt: skip
        self.assertLess(run.equity.iloc[-1], 1.0)
        self.assertGreater(run.borrow.sum(), 0.0)

    def test_open_fill_uses_the_next_open(self):
        run = se.simulate(self.idx, self.close, self.open_, {2: [("X", 1, 1.0)]}, RULES, "gross",
                          fill="open")  # fmt: skip
        self.assertEqual(run.positions.iloc[2], 0)
        self.assertEqual(run.positions.iloc[3], 1)
        x = self.close.X
        first_day = 0.05 * (x.iloc[3] / self.open_.X.iloc[3] - 1)
        self.assertAlmostEqual(run["return"].iloc[3], first_day, places=10)

    def test_slots_and_ranking(self):
        many = {1: [(f"S{i}", 1, float(i)) for i in range(30)]}
        cols = [f"S{i}" for i in range(30)]
        close = pd.DataFrame(10.0, index=self.idx, columns=cols)
        run = se.simulate(self.idx, close, close, many, RULES, "gross")
        self.assertEqual(run.positions.iloc[1], 20)


class Groups(unittest.TestCase):
    def frames(self, n=120, k=6, seed=3):
        rng = np.random.default_rng(seed)
        idx = days(n)
        cols = [f"G{i}" for i in range(k)]
        common = rng.normal(0, 0.01, (n, 1))
        ret = pd.DataFrame(common + rng.normal(0, 0.005, (n, k)), index=idx, columns=cols)
        gap = ret * 0.2
        on = pd.DataFrame(True, index=idx, columns=cols)
        return ret, gap, on

    def test_breakaway_fades_a_planted_move(self):
        ret, gap, on = self.frames()
        ret.iloc[100:103, 0] += 0.03
        frames = se.group_frames([{"name": "g", "tickers": list(ret.columns)}], on, ret, gap)
        sig = se.breakaway_signals(frames, RULES)
        self.assertIn(102, sig)
        self.assertIn(("G0", -1), [(t, s) for t, s, _ in sig[102]])
        # the gap filter skips it when the move came overnight
        gap.iloc[100:103, 0] += 0.03
        frames = se.group_frames([{"name": "g", "tickers": list(ret.columns)}], on, ret, gap)
        quiet = se.breakaway_signals(frames, RULES, quiet="gap")
        self.assertNotIn("G0", [t for t, _, _ in quiet.get(102, [])])

    def test_too_few_members_gives_no_signal(self):
        ret, gap, on = self.frames()
        on.iloc[:, 2:] = False
        ret.iloc[100:103, 0] += 0.05
        frames = se.group_frames([{"name": "g", "tickers": list(ret.columns)}], on, ret, gap)
        self.assertEqual(se.breakaway_signals(frames, RULES), {})

    def test_spillover_buys_lagging_peers_after_a_leader_gap(self):
        ret, gap, on = self.frames()
        ret.iloc[100, 0], gap.iloc[100, 0] = 0.08, 0.07
        ret.iloc[100, 1] = 0.06  # caught up
        ret.iloc[100, 2:] = 0.0
        frames = se.group_frames([{"name": "g", "tickers": list(ret.columns)}], on, ret, gap)
        leaders = pd.DataFrame({"g": "G0"}, index=ret.index)
        sig = se.spillover_signals(frames, ret, gap, leaders, "price")
        self.assertEqual(sorted(t for t, s, _ in sig[100]), ["G2", "G3", "G4", "G5"])
        self.assertTrue(all(s == 1 for _, s, _ in sig[100]))
        ctrl = se.spillover_signals(frames, ret, gap, leaders, "price",
                                    rng=np.random.default_rng(1))  # fmt: skip
        self.assertEqual(len(ctrl), 1)
        self.assertEqual(se.long_leg({1: [("a", 1, 1), ("b", -1, 1)]}), {1: [("a", 1, 1)]})

    def test_shuffled_groups_keep_sizes_and_tickers(self):
        groups = [{"name": "a", "tickers": list("abc")}, {"name": "b", "tickers": list("defg")}]
        out = se.shuffled_groups(groups, np.random.default_rng(0))
        self.assertEqual([len(g["tickers"]) for g in out], [3, 4])
        self.assertEqual(sorted(t for g in out for t in g["tickers"]), list("abcdefg"))

    def test_compose_takes_a_renamed_company_from_its_new_ticker(self):
        idx = days(6)
        mask = pd.DataFrame(False, index=idx, columns=["FB", "META"])
        mask.loc[idx[:3], "FB"], mask.loc[idx[3:], "META"] = True, True
        close = pd.DataFrame({"FB": [1.0, 2, 3, 99, 99, 99], "META": [1.0, 2, 3, 4, 5, 6]},
                             index=idx)  # fmt: skip
        px = {"close": close, "open": close}
        switch = pd.DataFrame(False, index=idx, columns=["FB", "META"])
        out, sw, on = se.compose(px, switch, mask, ["FB"], {"FB": ["META"]})
        self.assertEqual(out["close"]["FB"].tolist(), [1.0, 2, 3, 4, 5, 6])
        self.assertTrue(sw["FB"].iloc[3])
        self.assertTrue(on["FB"].all())


class Statistics(unittest.TestCase):
    def test_newey_west_matches_ols_without_autocorrelation_roughly(self):
        rng = np.random.default_rng(0)
        x = rng.normal(0, 0.01, 3000)
        y = 0.0004 + 0.5 * x + rng.normal(0, 0.01, 3000)
        _, t, b = se.nw_t(y, x)
        self.assertAlmostEqual(b, 0.5, delta=0.05)
        self.assertGreater(t, 1.0)

    def test_event_variants_keep_only_years_with_coverage(self):
        idx = ["2016-06-01", "2017-06-01", "2018-06-01"]
        r = pd.Series([0.1, 0.2, 0.3], index=idx)
        study = SimpleNamespace(valid={"news": ({"2017", "2018"}, {}),
                                       "filings": ({"2016", "2017"}, {})})  # fmt: skip
        res = {"returns": {"gross": r}, "plain": {"gross": r}, "controls": [r], "entries_gross": 3}
        kept = se.event_years(study, "A3-quiet-news", res)
        self.assertEqual(list(kept["returns"]["gross"].index), ["2017-06-01"])
        self.assertEqual(list(kept["controls"][0].index), ["2017-06-01"])
        self.assertIs(se.event_years(study, "A1-quiet-gap", res), res)

    def test_heldout_needs_development_and_runs_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            (out / "development.json").write_text(json.dumps({
                "A1-quiet-gap": {"passes_development": False},
                "B1-breakaway-gap": {"passes_development": True}}))  # fmt: skip
            study = SimpleNamespace(window=lambda p: ["2021-01-04", "2025-12-31"])
            with self.assertRaises(ValueError):
                se.heldout(study, ["A1-quiet-gap"], out)
            (out / "heldout-receipt.json").write_text(json.dumps({"B1-breakaway-gap": "x"}))
            with self.assertRaises(ValueError):
                se.heldout(study, ["B1-breakaway-gap"], out)


if __name__ == "__main__":
    unittest.main()
