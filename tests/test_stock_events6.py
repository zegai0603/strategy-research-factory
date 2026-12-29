"""Round 6 rules: member purchase filings from Form 4 lines, clusters of buyers, chief
officer buys and buys after a bad 8-K. Fixtures are synthetic; no snapshot is read."""

import unittest

import numpy as np
import pandas as pd

from intraday_research import stock_events6 as s6

RULES = {"max_lag_sessions": 5, "max_price_gap": 0.25}


def days(n, start="2018-01-02"):
    return [str(d.date()) for d in pd.bdate_range(start, periods=n)]


def line(accession, reporter, trade, accepted, shares=1000, price=10.0, **kw):
    row = {"accession": accession, "form": "4", "issuer_cik": 11, "reporter_cik": reporter,
           "director": True, "officer": False, "officer_title": "", "trans_date": trade,
           "trans_code": "P", "acquired_disposed": "A", "shares": shares, "price": price,
           "direct_indirect": "D", "shares_after": 5000, "security_title": "Common",
           "accepted_at": pd.Timestamp(accepted, tz="America/New_York")}  # fmt: skip
    return {**row, **kw}


class Filings(unittest.TestCase):
    def setUp(self):
        self.idx = days(30)
        self.member = pd.DataFrame(True, index=self.idx, columns=["A#0"])
        self.raw = pd.DataFrame(10.0, index=self.idx, columns=["A#0"])
        self.identity = pd.DataFrame({"security": ["A#0"], "cik": [11], "from": [self.idx[0]],
                                      "to": [self.idx[-1]]})  # fmt: skip

    def build(self, rows):
        return s6.purchase_filings(pd.DataFrame(rows), self.identity, self.member, self.raw, RULES)

    def test_valid_lines_sum_per_filing_and_count_after_acceptance(self):
        d = self.idx
        # the third line repeats the first exactly and is dropped
        f = self.build([line("a", 1, d[3], f"{d[4]} 17:00"),
                        line("a", 1, d[3], f"{d[4]} 17:00", shares=500, price=10.5),
                        line("a", 1, d[3], f"{d[4]} 17:00")])  # fmt: skip
        self.assertEqual(list(f.session), [d[5]])
        self.assertAlmostEqual(f.value.iloc[0], 1000 * 10.0 + 500 * 10.5)

    def test_unit_errors_late_filings_sales_and_owners_are_left_out(self):
        d = self.idx
        f = self.build([line("a", 1, d[3], f"{d[4]} 10:00", price=1000.0),  # unit error
                        line("b", 2, d[3], f"{d[12]} 10:00"),  # 9 sessions late
                        line("c", 3, d[3], f"{d[4]} 10:00", trans_code="S"),
                        line("d", 4, d[3], f"{d[4]} 10:00", director=False),  # owner only
                        line("e", 5, d[3], f"{d[4]} 10:00", form="4/A")])  # fmt: skip
        self.assertTrue(f.empty)

    def test_chief_titles(self):
        d = self.idx
        f = self.build([line("a", 1, d[3], f"{d[4]} 10:00", officer=True,
                             officer_title="President & CEO"),
                        line("b", 2, d[3], f"{d[4]} 10:00", officer=True,
                             officer_title="VP Operations")])  # fmt: skip
        self.assertEqual(dict(zip(f.accession, f.chief)), {"a": True, "b": False})


class Events(unittest.TestCase):
    def test_a_cluster_starts_once_and_restarts_after_it_lapses(self):
        f = pd.DataFrame({"ticker": "A#0",
                          "session": ["2018-01-02", "2018-01-10", "2018-01-12", "2018-03-01",
                                      "2018-03-05"],
                          "reporter_cik": [1, 2, 3, 1, 4], "value": [60e3, 50e3, 10e3, 80e3, 30e3]})  # fmt: skip
        ev = s6.cluster_events(f, 2, 100e3, 30)
        self.assertEqual(list(ev.session), ["2018-01-10", "2018-03-05"])
        self.assertEqual(list(ev.score), [110e3, 110e3])

    def test_a_small_cluster_waits_for_enough_value(self):
        f = pd.DataFrame({"ticker": "A#0", "session": ["2018-01-02", "2018-01-03", "2018-01-04"],
                          "reporter_cik": [1, 2, 3], "value": [20e3, 20e3, 70e3]})  # fmt: skip
        self.assertEqual(list(s6.cluster_events(f, 2, 100e3, 30).session), ["2018-01-04"])

    def test_buys_after_bad_news(self):
        idx = days(40)
        z = pd.DataFrame(0.0, index=idx, columns=["A#0", "B#0"])
        z.iloc[5, 0], z.iloc[5, 1] = -3.0, -1.0
        ev8k = pd.DataFrame({"ticker": ["A#0", "B#0"], "session": [idx[5], idx[5]]})
        sh = s6.shocks(ev8k, z, -2.0)
        self.assertEqual(list(sh.ticker), ["A#0"])
        f = pd.DataFrame({"ticker": ["A#0", "A#0", "A#0", "B#0"],
                          "session": [idx[5], idx[10], idx[30], idx[10]],
                          "value": [50e3] * 4})  # fmt: skip
        ev = s6.bad_news_events(f, sh, idx, 25e3, 20)
        self.assertEqual(list(zip(ev.ticker, ev.session)), [("A#0", idx[10])])
        self.assertEqual(float(ev.score.iloc[0]), 3.0)

    def test_signals_need_eligibility(self):
        idx = days(5)
        elig = pd.DataFrame({"A#0": [True, True, False, True, True]}, index=idx)
        ev = pd.DataFrame({"ticker": ["A#0", "A#0"], "session": [idx[1], idx[2]],
                           "score": [1.0, 2.0]})  # fmt: skip
        self.assertEqual(s6.to_signals(ev, elig), {1: [("A#0", 1, 1.0)]})

    def test_trade_sessions_roll_back_to_the_last_session(self):
        idx = ["2018-01-05", "2018-01-08"]
        got = s6.trade_sessions(pd.Series(["2018-01-06", "2018-01-04", "2018-01-08"]), idx)
        self.assertEqual(list(got), ["2018-01-05", None, "2018-01-08"])
        self.assertTrue(np.all(got.index == [0, 1, 2]))


if __name__ == "__main__":
    unittest.main()
