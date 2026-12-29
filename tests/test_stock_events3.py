"""Round 3 rules: 8-K events by member ticker and session, the weekend test, reactions from
earlier sessions only, entries and controls. Fixtures are synthetic; no snapshot is read."""

import unittest

import numpy as np
import pandas as pd

from intraday_research import stock_events3 as s3

DAYS = ["2016-03-03", "2016-03-04", "2016-03-07", "2016-03-08"]  # Thursday to Tuesday
U = ["1.01", "5.02", "8.01"]


def at(*stamps):
    return pd.to_datetime(list(stamps)).tz_localize("America/New_York").tz_convert("UTC")


def filings():
    return pd.DataFrame({
        "cik": [1, 1, 1, 2, 3],
        "accession": ["a", "b", "c", "d", "e"],
        "form": ["8-K", "8-K/A", "8-K", "8-K", "8-K"],
        "filing_date": DAYS[:1] * 5,
        "accepted_at": at("2016-03-04 17:00", "2016-03-04 17:00", "2016-03-08 08:00",
                          "2016-03-03 10:00", "2016-03-07 12:00"),
        "items": ["5.02,9.01", "5.02", "2.02,9.01", "8.01", "1.01"]})  # fmt: skip


IDENTITY = {"mappings": [
    {"ticker": "AAA", "cik": 1, "periodic_years_ok": True},
    {"ticker": "BBB", "cik": 2, "periodic_years_ok": True, "from": "2016-03-04"},
    {"ticker": "CCC", "cik": 3, "periodic_years_ok": False}]}  # fmt: skip


class Events(unittest.TestCase):
    def setUp(self):
        self.mask = pd.DataFrame(True, index=DAYS, columns=["AAA", "BBB", "CCC"])
        self.ev = s3.filing_events(filings(), IDENTITY, self.mask)

    def test_member_8ks_count_for_their_session_within_the_mapping(self):
        self.assertEqual(list(zip(self.ev.ticker, self.ev.session)),
                         [("AAA", "2016-03-07"), ("AAA", "2016-03-08")])  # fmt: skip
        self.assertEqual(self.ev["items"].iloc[0], frozenset({"5.02", "9.01"}))

    def test_a_non_member_session_is_dropped(self):
        mask = self.mask.copy()
        mask.loc["2016-03-08", "AAA"] = False
        self.assertEqual(len(s3.filing_events(filings(), IDENTITY, mask)), 1)

    def test_weekend_means_after_a_close_before_a_break_and_before_the_next_open(self):
        ev = pd.DataFrame({"session": ["2016-03-07", "2016-03-07", "2016-03-08", "2016-03-04"],
                           "accepted_at": at("2016-03-04 17:00", "2016-03-07 08:00",
                                             "2016-03-08 08:00", "2016-03-04 15:00")})  # fmt: skip
        self.assertEqual(s3.after_weekend(ev, DAYS).tolist(), [True, True, False, False])


class Reaction(unittest.TestCase):
    def test_a_jump_is_scored_on_its_session_from_earlier_sessions_only(self):
        n = 200
        idx = [str(d.date()) for d in pd.bdate_range("2016-01-04", periods=n)]
        rng = np.random.default_rng(0)
        spy = pd.Series(rng.normal(0, 0.01, n), index=idx)
        ret = pd.DataFrame({"A": 1.5 * spy + rng.normal(0, 0.005, n)}, index=idx)
        ret.iloc[180, 0] += 0.08
        z = s3.reaction(ret, spy)
        self.assertGreater(z.iloc[180, 0], 8)
        before = s3.reaction(ret.iloc[:180], spy.iloc[:180])
        np.testing.assert_allclose(z.iloc[:180, 0].to_numpy(), before.iloc[:, 0].to_numpy())
        self.assertTrue(z.iloc[:120, 0].isna().all())


class Signals(unittest.TestCase):
    def setUp(self):
        self.ev = pd.DataFrame({
            "ticker": ["AAA", "BBB", "CCC", "AAA", "BBB"],
            "session": ["2016-03-04", "2016-03-04", "2016-03-04", "2016-03-07", "2016-03-07"],
            "accepted_at": at("2016-03-03 17:00", "2016-03-03 17:00", "2016-03-03 17:00",
                              "2016-03-04 17:00", "2016-03-07 10:00"),
            "accession": list("abcde"),
            "items": [frozenset({"8.01"}), frozenset({"2.02", "8.01"}), frozenset({"5.02"}),
                      frozenset({"3.02", "9.01"}), frozenset({"1.01"})]})  # fmt: skip
        self.z = pd.DataFrame([[0, 0, 0], [-2.5, 3.0, 1.5], [1.2, 2.2, 0], [0, 0, 0]],
                              index=DAYS, columns=["AAA", "BBB", "CCC"], dtype=float)  # fmt: skip
        self.elig = pd.DataFrame(True, index=DAYS, columns=self.z.columns)

    def test_unscheduled_follows_a_large_reaction_and_skips_results(self):
        rule = {"any": U, "exclude": ["2.02"], "z": 2.0}
        sig = s3.event_signals(self.ev, self.z, self.elig, rule)
        self.assertEqual(sig, {1: [("AAA", -1, 2.5)], 2: [("BBB", 1, 2.2)]})

    def test_weekend_rule_and_fixed_side_rule(self):
        rule = {"any": U + ["3.02"], "z": 1.0, "weekend": True}
        self.assertEqual(s3.event_signals(self.ev, self.z, self.elig, rule),
                         {2: [("AAA", 1, 1.2)]})  # fmt: skip
        short = s3.event_signals(self.ev, self.z, self.elig, {"any": ["3.02"], "side": -1})
        self.assertEqual(short, {2: [("AAA", -1, 1.0)]})

    def test_an_ineligible_ticker_is_not_entered(self):
        self.elig.loc["2016-03-04", "AAA"] = False
        sig = s3.event_signals(self.ev, self.z, self.elig, {"any": U, "z": 2.0})
        self.assertEqual(sig, {1: [("BBB", 1, 3.0)], 2: [("BBB", 1, 2.2)]})

    def test_controls_keep_ticker_side_and_year(self):
        idx = [str(d.date()) for d in pd.bdate_range("2016-12-01", "2017-01-31")]
        elig = pd.DataFrame(True, index=idx, columns=["AAA"])
        elig.iloc[:5] = False
        sig = {10: [("AAA", -1, 2.0)], 30: [("AAA", 1, 3.0)]}
        for seed in range(5):
            ctl = s3.moved(sig, elig, np.random.default_rng(seed))
            got = sorted((idx[d][:4], e) for d, es in ctl.items() for e in es)
            self.assertEqual(got, [("2016", ("AAA", -1, 2.0)), ("2017", ("AAA", 1, 3.0))])
            self.assertTrue(all(elig.iat[d, 0] for d in ctl))


if __name__ == "__main__":
    unittest.main()
