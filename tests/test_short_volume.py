"""Short volume: file parsing, absent files, symbol matching and facility sums.
Fixtures are synthetic files and a fake host; no request is sent."""

import unittest
from unittest import mock

import pandas as pd

from intraday_research import short_volume as sv

FILE = """Date|Symbol|ShortVolume|ShortExemptVolume|TotalVolume|Market
20160104|AAPL|7836303|91287|18109841|Q
20160104|BRK/B|825645|4459|1263835|Q
20160104|ZZZ|1|0|2|Q
3"""


def mask(cols, days):
    return pd.DataFrame(True, index=days, columns=cols)


class Parse(unittest.TestCase):
    def test_keeps_listed_symbols_and_writes_class_shares_with_a_dot(self):
        frame = sv.parse(FILE, "FNSQ", {"AAPL", "BRK.B"})
        self.assertEqual(frame.symbol.tolist(), ["AAPL", "BRK.B"])
        self.assertEqual(frame.date.unique().tolist(), ["2016-01-04"])
        self.assertEqual(frame.total.tolist(), [18109841, 1263835])

    def test_refuses_a_file_whose_count_line_does_not_match(self):
        with self.assertRaises(ValueError):
            sv.parse(FILE.replace("\n3", "\n4"), "FNSQ", {"AAPL"})

    def test_an_empty_file_has_no_rows(self):
        self.assertTrue(sv.parse("|".join(sv.HEADER) + "\n0", "FNQC", {"AAPL"}).empty)


class Fetch(unittest.TestCase):
    def test_403_means_no_file_and_errors_are_retried(self):
        session = mock.Mock()
        session.get.side_effect = [mock.Mock(status_code=500), mock.Mock(status_code=403)]
        with mock.patch.object(sv.time, "sleep"):
            self.assertIsNone(sv.fetch(session, "FNQC", "2016-01-04"))
        self.assertEqual(session.get.call_count, 2)
        self.assertIn("FNQCshvol20160104.txt", session.get.call_args[0][0])


class Ratio(unittest.TestCase):
    def test_sums_facilities_and_uses_the_symbol_in_use_that_day(self):
        frame = pd.DataFrame({
            "date": ["2017-06-15", "2017-06-15", "2017-06-20", "2017-06-20", "2017-06-16"],
            "symbol": ["YHOO", "YHOO", "AABA", "YHOO", "AAPL"],
            "facility": ["FNSQ", "FNYX", "FNSQ", "FNSQ", "FNSQ"],
            "short": [30, 10, 5, 99, 1], "exempt": [0] * 5, "total": [60, 40, 10, 100, 4]})  # fmt: skip
        days = ["2017-06-15", "2017-06-16", "2017-06-19", "2017-06-20"]
        ratio, volume = sv.short_ratio(frame, mask(["AABA", "AAPL"], days))
        self.assertEqual(ratio.loc["2017-06-15", "AABA"], 0.4)
        self.assertEqual(volume.loc["2017-06-15", "AABA"], 100)
        self.assertEqual(ratio.loc["2017-06-20", "AABA"], 0.5)  # not the later YHOO row
        self.assertTrue(pd.isna(ratio.loc["2017-06-19", "AABA"]))
        self.assertEqual(ratio.loc["2017-06-16", "AAPL"], 0.25)

    def test_renamed_companies_and_under_armour_classes_take_the_finra_symbol_of_the_day(self):
        days = ["2016-12-06", "2016-12-07", "2018-02-26", "2018-02-27"]
        rows = [("2016-12-06", "UA", 10, 100), ("2016-12-06", "UA.C", 20, 100),
                ("2016-12-07", "UA", 30, 100), ("2016-12-07", "UAA", 40, 100),
                ("2018-02-26", "PCLN", 50, 100), ("2018-02-27", "BKNG", 60, 100),
                ("2018-02-27", "PCLN", 99, 100)]  # fmt: skip
        frame = pd.DataFrame(rows, columns=["date", "symbol", "short", "total"])
        frame = frame.assign(facility="FNSQ", exempt=0)
        ratio, _ = sv.short_ratio(frame, mask(["UA", "UAA", "BKNG"], days))
        self.assertEqual(ratio["UAA"].tolist()[:2], [0.1, 0.4])  # class A: UA, then UAA
        self.assertEqual(ratio["UA"].tolist()[:2], [0.2, 0.3])  # class C: UA/C, then UA
        self.assertEqual(ratio["BKNG"].tolist()[2:], [0.5, 0.6])


if __name__ == "__main__":
    unittest.main()
