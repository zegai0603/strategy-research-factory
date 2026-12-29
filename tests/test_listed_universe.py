"""Listed universe: snapshot parsing and dating, security kinds, splitting a symbol's bars at
long breaks and bankruptcy jumps, dated kinds from snapshots inside each security's span,
and ranking. Fixtures are synthetic; no request is sent."""

import unittest

import numpy as np
import pandas as pd

from intraday_research import listed_universe as lu

OTHER = """ACT Symbol|Security Name|Exchange|CQS Symbol|ETF|Round Lot Size|Test Issue|NASDAQ Symbol
BRK.B|Berkshire Hathaway Inc. Class B|N|BRK.B|N|100|N|BRK.B
AHT$F|Ashford Hospitality Trust Inc 7.375% Series F Preferred|N|AHTpF|N|100|N|AHT-F
SPY|SPDR S&P 500 ETF Trust|P|SPY|Y|100|N|SPY
ZZT|Test Issue Common|N|ZZT|N|100|Y|ZZT
File Creation Time: 0601201821:31||||||"""


class Snapshots(unittest.TestCase):
    def test_parses_rows_and_dates_the_file_by_its_trailer(self):
        rows = lu.parse(OTHER, "otherlisted.txt")
        self.assertEqual(rows.symbol.tolist(), ["BRK.B", "AHT$F", "SPY", "ZZT"])
        self.assertEqual(rows.etf.tolist(), [False, False, True, False])
        self.assertEqual(rows.test.tolist(), [False, False, False, True])
        self.assertEqual(lu.creation_date(OTHER), "2018-06-01")

    def test_a_file_without_its_columns_or_trailer_is_refused(self):
        with self.assertRaises(ValueError):
            lu.parse("Symbol|Name\nA|B", "nasdaqlisted.txt")
        with self.assertRaises(ValueError):
            lu.creation_date("Symbol|Security Name\nA|B")


class Kinds(unittest.TestCase):
    def test_common_and_other_kinds(self):
        cases = [("BRK.B", "Berkshire Hathaway Inc. Class B", False, "common"),
                 ("AAPL", "Apple Inc. - Common Stock", False, "common"),
                 ("AHT$F", "Ashford 7.375% Series F", False, "preferred"),
                 ("SPY", "SPDR S&P 500 ETF Trust", True, "etf"),
                 ("GAB", "Gabelli Equity Trust Fund", False, "fund"),
                 ("ARQQW", "Arqit Quantum Inc. - Warrants", False, "warrant"),
                 ("ACAMU", "Acamar Partners Acquisition Corp. - Unit", False, "unit"),
                 ("ACAM", "Acamar Partners Acquisition Corp. - Class A", False, "spac"),
                 ("TSM", "Taiwan Semiconductor American Depositary Shares", False, "depositary"),
                 ("C.WS", "Citigroup warrants", False, "warrant"),
                 ("EPD", "Enterprise Products Partners L.P. Common Units", False, "unit"),
                 ("DEUR", "iPath ETNs linked to the Euro", False, "etf"),
                 ("ACKIT", "Ackrell SPAC Partners I Co. Subunits", False, "unit"),
                 ("ALGR", "Allegro Merger Corp. Common Stock", False, "spac"),
                 ("BDJ", "BlackRock Enhanced Equity Dividend Trust", False, "fund"),
                 ("BLK", "BlackRock, Inc. Common Stock", False, "common"),
                 ("AAT", "American Assets Trust, Inc. Common Stock", False, "common"),
                 ("MMP", "Magellan Midstream Partners LP", False, "partnership"),
                 ("HCAC", "Hennessy Capital Investment Acquisition Corp. IV - Class A", False, "spac"),
                 ("CCIV", "Churchill Capital Corp IV Class A", False, "spac"),
                 ("AMCI", "AMCI Acquisition Corp. II Class A", False, "spac"),
                 ("LGVW", "Longview Merger II Corp. Class A", False, "spac"),
                 ("GGT", "The Gabelli Multimedia Trust Inc.", False, "fund"),
                 ("GGN", "GAMCO Global Gold, Natural Resources & Income Trust", False, "fund"),
                 ("PBT", "Permian Basin Royalty Trust", False, "trust"),
                 ("GLDM", "World Gold Trust", False, "trust"),
                 ("GOOGL", "Alphabet Inc. Class A", False, "common"),
                 ("CI", "Cigna Corp", False, "common"),
                 ("ATVI", "Activision Blizzard, Inc - Common Stock", False, "common"),
                 ("DNAA", "Social Capital Suvretta Holdings Corp. I Class A", False, "spac"),
                 ("CPTK", "Crown PropTech Acquisitions Class A", False, "spac"),
                 ("AMPI", "Advanced Merger Partners, Inc. Class A", False, "spac"),
                 ("LEO", "BNY Mellon Strategic Municipals, Inc.", False, "fund"),
                 ("HQH", "abrdn Healthcare Investors", False, "fund"),
                 ("DEX", "Delaware Enhanced Global Dividend and Income Fund", False, "fund"),
                 ("TAI", "Transamerica Income Shares, Inc.", False, "fund"),
                 ("NRT", "North European Oil Royality Trust", False, "trust"),
                 ("MSB", "Mesabi Trust", False, "trust"),
                 ("BEN", "Franklin Resources, Inc. Common Stock", False, "common"),
                 ("IVZ", "Invesco Ltd. Common Stock", False, "common")]  # fmt: skip
        for symbol, name, etf, want in cases:
            self.assertEqual(lu.kind(symbol, name, etf), want, symbol)


class Securities(unittest.TestCase):
    def setUp(self):
        self.days = [str(d.date()) for d in pd.bdate_range("2018-01-01", periods=60)]

    def test_a_run_of_missing_sessions_starts_a_new_security(self):
        d = self.days
        seg = lu.segments([d[0], d[1], d[3], d[9], d[10]], d)
        self.assertEqual(seg.tolist(), [0, 0, 0, 1, 1])  # a 1-session gap does not split

    def test_a_tenfold_jump_from_under_a_dollar_starts_a_new_security(self):
        d = self.days
        close = np.array([0.5, 0.4, 30.0, 31.0, 0.2, 1.9])
        raw = np.array([0.5, 0.4, 30.0, 31.0, 0.2, 1.9])
        seg = lu.segments(d[:6], d, close, raw)
        self.assertEqual(seg.tolist(), [0, 0, 1, 1, 1, 1])  # 0.2 to 1.9 is under tenfold
        # a reverse split moves the raw close but not the adjusted one
        seg = lu.segments(d[:3], d, np.array([2.0, 2.1, 2.5]), np.array([0.2, 0.21, 25.0]))
        self.assertEqual(seg.tolist(), [0, 0, 0])
        # a tenfold rise from a raw close of a dollar or more is left as it is
        seg = lu.segments(d[:2], d, np.array([1.0, 12.0]), np.array([1.0, 12.0]))
        self.assertEqual(seg.tolist(), [0, 0])

    def test_kind_comes_from_snapshots_inside_each_span(self):
        d = self.days
        bars = pd.DataFrame({"symbol": ["PAY"] * 6 + ["NEW"] * 2,
                             "date": [d[0], d[1], d[2], d[30], d[31], d[32], d[40], d[41]],
                             "close": 10.0, "raw_close": 10.0})  # fmt: skip
        table = pd.DataFrame({
            "symbol": ["PAY", "PAY", "NEW"],
            "created": [d[1], d[31], d[50]],
            "name": ["Verifone Systems Common Stock", "Paymentus ETF", "New Co"],
            "kind": ["common", "etf", "common"]})  # fmt: skip
        bars, span, history, _ = lu.securities(bars, table, d)
        self.assertEqual(span.kind.to_dict(), {"NEW#0": "unknown", "PAY#0": "common",
                                               "PAY#1": "etf"})  # fmt: skip
        self.assertEqual(span.loc["PAY#0", "name"], "Verifone Systems Common Stock")
        self.assertEqual(bars.security.tolist()[:3], ["NEW#0", "NEW#0", "PAY#0"])
        self.assertEqual(history, {"PAY#0": [(d[1], "common")], "PAY#1": [(d[31], "etf")]})

    def test_a_symbol_in_two_files_on_one_date_is_common_only_if_both_say_so(self):
        d = self.days
        bars = pd.DataFrame({"symbol": "AAA", "date": d[:5], "close": 10.0, "raw_close": 10.0})
        table = pd.DataFrame({"symbol": "AAA", "created": [d[2], d[2]], "name": ["A", "A Fund"],
                              "kind": ["common", "fund"]})  # fmt: skip
        history = lu.securities(bars, table, d)[2]
        self.assertEqual(history["AAA#0"], [(d[2], "fund")])

    def test_common_only_from_a_common_snapshot_until_the_next_snapshot(self):
        d = self.days[:10]
        history = {"A#0": [(d[2], "common"), (d[6], "spac")], "B#0": [(d[0], "spac"),
                                                                       (d[4], "common")]}  # fmt: skip
        out = lu.common_on(history, ["A#0", "B#0", "C#0"], d)
        self.assertEqual(out["A#0"].tolist(), [False] * 2 + [True] * 4 + [False] * 4)
        self.assertEqual(out["B#0"].tolist(), [False] * 4 + [True] * 6)
        self.assertFalse(out["C#0"].any())

    def test_after_a_depositary_or_fund_snapshot_two_common_ones_are_needed(self):
        d = self.days[:10]
        history = {"A#0": [(d[0], "depositary"), (d[4], "common")],
                   "B#0": [(d[0], "common"), (d[2], "fund"), (d[4], "common"), (d[6], "common")]}  # fmt: skip
        out = lu.common_on(history, ["A#0", "B#0"], d)
        self.assertFalse(out["A#0"].any())
        self.assertEqual(out["B#0"].tolist(), [True] * 2 + [False] * 4 + [True] * 4)

    def test_a_flat_price_is_not_moving(self):
        days = [str(x.date()) for x in pd.bdate_range("2018-01-01", periods=80)]
        rng = np.random.default_rng(0)
        close = pd.DataFrame({"SPAC": 10 * np.cumprod(1 + rng.normal(0, 0.001, 80)),
                              "REAL": 10 * np.cumprod(1 + rng.normal(0, 0.01, 80))},
                             index=days)  # fmt: skip
        move = lu.moving(close)
        self.assertFalse(move.iloc[:50].any().any())
        self.assertEqual(move.iloc[-1].tolist(), [False, True])


class Chains(unittest.TestCase):
    def setUp(self):
        self.days = [str(d.date()) for d in pd.bdate_range("2018-01-01", periods=80)]
        d = self.days
        self.bars = pd.DataFrame({
            "symbol": ["FB"] * 10 + ["META"] * 10 + ["ZZ"] * 5,
            "date": d[:10] + d[10:20] + d[30:35],
            "close": [2.0] * 10 + [21.0] * 10 + [5.0] * 5,  # FB is on an older adjustment basis
            "raw_close": [20.0] * 10 + [21.0] * 10 + [5.0] * 5})  # fmt: skip
        self.table = pd.DataFrame({"symbol": ["FB", "META", "ZZ"], "created": [d[5], d[15], d[31]],
                                   "name": ["Facebook", "Meta", "Zed"], "kind": "common"})  # fmt: skip

    def test_a_symbol_change_continues_the_security_on_the_new_basis(self):
        d = self.days
        changes = pd.DataFrame({"old_symbol": ["FB", "ZZ"], "new_symbol": ["META", "YY"],
                                "process_date": [d[10], d[30]]})  # fmt: skip
        bars, span, history, links = lu.securities(self.bars, self.table, d, changes)
        self.assertEqual(span.index.tolist(), ["FB#0", "ZZ#0"])
        self.assertEqual(span.loc["FB#0", ["symbol", "symbols", "bars"]].tolist(),
                         ["META", "FB>META", 20])  # fmt: skip
        self.assertEqual(span.loc["FB#0", "name"], "Meta")
        self.assertEqual(history["FB#0"], [(d[5], "common"), (d[15], "common")])
        fb = bars[bars.security == "FB#0"].close.tolist()
        self.assertAlmostEqual(fb[9], 20.0)  # rescaled to META's basis: no jump at the join
        self.assertEqual(links["joined"], [f"FB#0>META#0 {d[10]}"])
        self.assertEqual(links["refused"], [f"ZZ>YY {d[30]}: no bars for one symbol"])

    def test_a_record_dated_early_or_up_to_30_sessions_late_still_joins(self):
        d = self.days
        for when in [d[8], d[15], d[40]]:
            ch = pd.DataFrame(
                {"old_symbol": ["FB"], "new_symbol": ["META"], "process_date": [when]}
            )
            self.assertEqual(len(lu.securities(self.bars, self.table, d, ch)[3]["joined"]), 1, when)

    def test_a_change_far_from_its_record_or_with_a_price_jump_is_refused(self):
        d = self.days
        late = pd.DataFrame({"old_symbol": ["FB"], "new_symbol": ["META"], "process_date": [d[60]]})
        links = lu.securities(self.bars, self.table, d, late)[3]
        self.assertIn("no segment ends and starts", links["refused"][0])
        bars = self.bars.copy()
        bars.loc[bars.symbol == "META", "raw_close"] = 210.0
        on = late.assign(process_date=d[10])
        links = lu.securities(bars, self.table, d, on)[3]
        self.assertIn("raw close moves 10.50x with no split", links["refused"][0])

    def test_a_recorded_consolidation_at_the_change_joins_and_is_netted_out(self):
        d = self.days
        bars = self.bars.copy()
        meta = bars.symbol == "META"
        bars.loc[meta, "raw_close"] = 105.0  # 1-for-5 with the change, then a 5% gain
        bars.loc[meta, "close"] = 105.0
        ch = pd.DataFrame({"old_symbol": ["FB"], "new_symbol": ["META"], "process_date": [d[10]]})
        splits = pd.DataFrame({"symbol": ["META"], "ex_date": [d[10]], "factor": [5.0]})
        bars, _, _, links = lu.securities(bars, self.table, d, ch, splits)
        self.assertEqual(links["joined"], [f"FB#0>META#0 {d[10]} split 5"])
        close = bars[bars.security == "FB#0"].close.to_numpy()
        self.assertAlmostEqual(close[10] / close[9], 1.05)


class Exits(unittest.TestCase):
    def test_the_last_session_of_the_data_is_not_an_exit(self):
        days = ["2018-01-02", "2018-01-03", "2018-01-04"]
        member = pd.DataFrame({"A#0": [True, True, False], "B#0": [True, True, True]}, index=days)
        span = pd.DataFrame({"last": ["2018-01-03", "2018-01-04"]}, index=["A#0", "B#0"])
        self.assertEqual(lu.exits(member, span), {"2018": 1})


class Liquidity(unittest.TestCase):
    def test_ranks_by_trailing_dollar_volume_among_eligible_securities(self):
        days = [str(d.date()) for d in pd.bdate_range("2016-01-04", periods=300)]
        close = pd.DataFrame({"A": 10.0, "B": 20.0, "C": 3.0, "D": 50.0}, index=days)
        volume = pd.DataFrame({"A": 1e6, "B": 1e6, "C": 1e7, "D": 1e6}, index=days)
        close.iloc[:200, 3] = float("nan")  # D has too short a history until session 440
        rank = lu.liquidity_rank(close, volume)
        common = pd.DataFrame(True, index=days, columns=close.columns)
        common.iloc[-1, 1] = False
        self.assertEqual(lu.liquidity_rank(close, volume, common).iloc[-1].A, 1.0)
        self.assertTrue(rank.iloc[:239].isna().all().all())
        last = rank.iloc[-1]
        self.assertEqual((last.A, last.B), (2.0, 1.0))
        self.assertTrue(pd.isna(last.C))  # under 5 dollars
        self.assertTrue(pd.isna(last.D))


if __name__ == "__main__":
    unittest.main()
