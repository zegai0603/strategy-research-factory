"""Round 5 rules: identity rows as filing mappings, one count per 8-K across share classes,
and the yearly 8-K share that decides which years are kept. Fixtures are synthetic; no
snapshot is read."""

import unittest

import numpy as np
import pandas as pd

from intraday_research import stock_events3 as s3
from intraday_research import stock_events5 as s5


def days(n, start="2021-01-04"):
    return [str(d.date()) for d in pd.bdate_range(start, periods=n)]


class Mappings(unittest.TestCase):
    def test_the_last_session_of_a_mapping_keeps_its_filings(self):
        idx = days(6)
        identity = pd.DataFrame({"security": ["A#0"], "cik": [11], "from": [idx[1]],
                                 "to": [pd.Timestamp(idx[3])]})  # fmt: skip
        maps = s5.identity_mappings(identity)["mappings"]
        self.assertEqual(maps[0]["from"], idx[1])
        filings = pd.DataFrame({"cik": [11, 11, 11], "form": ["8-K"] * 3,
                                "accession": ["a", "b", "c"], "items": ["8.01"] * 3,
                                "accepted_at": pd.to_datetime([f"{d} 12:00" for d in
                                                               (idx[0], idx[3], idx[4])])
                                .tz_localize("America/New_York")})  # fmt: skip
        mask = pd.DataFrame(True, index=idx, columns=["A#0"])
        ev = s3.filing_events(filings, {"mappings": maps}, mask)
        self.assertEqual(list(ev.accession), ["b"])


class OncePerFiling(unittest.TestCase):
    def test_a_filing_reaching_two_classes_counts_for_the_more_traded(self):
        idx = days(3)
        ev = pd.DataFrame({"ticker": ["A#0", "B#0", "B#0"], "session": [idx[1], idx[1], idx[2]],
                           "accession": ["x", "x", "y"], "items": [frozenset({"8.01"})] * 3})  # fmt: skip
        dollar = pd.DataFrame({"A#0": [1.0, 5.0, 5.0], "B#0": [2.0, 3.0, 3.0]}, index=idx)
        got = s5.once_per_filing(ev, dollar)
        self.assertEqual(list(zip(got.ticker, got.accession)), [("A#0", "x"), ("B#0", "y")])

    def test_a_member_without_volume_history_loses_the_tie(self):
        idx = days(2)
        ev = pd.DataFrame({"ticker": ["A#0", "B#0"], "session": [idx[1]] * 2,
                           "accession": ["x", "x"], "items": [frozenset()] * 2})  # fmt: skip
        dollar = pd.DataFrame({"A#0": [np.nan, np.nan], "B#0": [1.0, 1.0]}, index=idx)
        self.assertEqual(list(s5.once_per_filing(ev, dollar).ticker), ["B#0"])


class Years(unittest.TestCase):
    def test_share_counts_member_days_with_a_filing(self):
        idx = ["2021-12-29", "2021-12-30", "2022-01-03", "2022-01-04"]
        member = pd.DataFrame({"A": [True, True, True, True], "B": [True, False, True, True]},
                              index=pd.Index(idx))  # fmt: skip
        ev = pd.DataFrame({"ticker": ["A", "B", "A"],
                           "session": ["2021-12-29", "2021-12-30", "2022-01-04"]})  # fmt: skip
        share = s5.filing_share(ev, member)
        self.assertAlmostEqual(share["2021"], 1 / 3)  # B is not a member on the 30th
        self.assertAlmostEqual(share["2022"], 1 / 4)

    def test_a_thin_year_is_left_out(self):
        share = {"2017": 0.01, "2018": 0.03, "2021": 0.04, "2022": 0.05, "2023": 0.06}
        self.assertEqual(s5.valid_years(share, ["2021", "2022", "2023"]),
                         ["2018", "2021", "2022", "2023"])  # fmt: skip


if __name__ == "__main__":
    unittest.main()
