"""Insider transactions: parsing the quarterly tables, keeping a line once, the 4/A link,
the acceptance-time join, filing sessions on member days, the EDGAR XML comparison, lags and
purchase clusters. Fixtures are synthetic; no request is sent."""

import json
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from intraday_research import insider_trades as it


def frame(cols, *rows):
    return pd.DataFrame([dict(zip(cols, r)) for r in rows], columns=cols).fillna("")


SUB = ["ACCESSION_NUMBER", "FILING_DATE", "PERIOD_OF_REPORT", "DATE_OF_ORIG_SUB",
       "DOCUMENT_TYPE", "ISSUERCIK", "ISSUERTRADINGSYMBOL", "AFF10B5ONE"]  # fmt: skip
OWN = ["ACCESSION_NUMBER", "RPTOWNERCIK", "RPTOWNERNAME", "RPTOWNER_RELATIONSHIP",
       "RPTOWNER_TITLE"]  # fmt: skip
TR = ["ACCESSION_NUMBER", "NONDERIV_TRANS_SK", "SECURITY_TITLE", "TRANS_DATE", "TRANS_CODE",
      "TRANS_SHARES", "TRANS_PRICEPERSHARE", "TRANS_PRICEPERSHARE_FN", "TRANS_ACQUIRED_DISP_CD",
      "SHRS_OWND_FOLWNG_TRANS", "DIRECT_INDIRECT_OWNERSHIP"]  # fmt: skip
NOTES = ["ACCESSION_NUMBER", "FOOTNOTE_ID", "FOOTNOTE_TXT"]


def tables():
    sub = frame(SUB, ("a1", "03-MAR-2020", "02-MAR-2020", "", "4", "0000000042", "XYZ", "1"),
                ("a2", "05-MAR-2020", "02-MAR-2020", "03-MAR-2020", "4/A", "0000000042", "XYZ",
                 "false"),
                ("a3", "05-MAR-2020", "02-MAR-2020", "", "3", "0000000042", "XYZ", ""))  # fmt: skip
    own = frame(OWN, ("a1", "0000000007", "DOE JANE", "Director,Officer", "CFO"),
                ("a1", "0000000008", "DOE FUND LP", "TenPercentOwner", ""),
                ("a2", "0000000007", "DOE JANE", "Director,Officer", "CFO"))  # fmt: skip
    tr = frame(TR, ("a1", "11", "Common", "02-MAR-2020", "P", "100", "12.5", "F1, F2", "A",
                    "1100", "D"),
               ("a1", "12", "Common", "02-MAR-2020", "P", "100", "12.5", "", "A", "1200", "I"),
               ("a2", "21", "Common", "02-MAR-2020", "P", "100", "12.75", "", "A", "1100", "D"),
               ("a3", "31", "Common", "02-MAR-2020", "J", "5", "", "", "A", "5", "D"))  # fmt: skip
    notes = frame(NOTES, ("a1", "F1", "Weighted average price."), ("a1", "F2", "Range $12-13."))
    return sub, own, tr, notes


class Parse(unittest.TestCase):
    def test_form4_lines_with_first_owner_roles_and_footnotes(self):
        rows = it.parse(*tables())
        self.assertEqual(list(rows.accession), ["a1", "a1", "a2"])  # the Form 3 is left out
        r = rows.iloc[0]
        self.assertEqual((r.issuer_cik, r.reporter_cik, r.reporters, r.reporter_ciks),
                         (42, 7, 2, "7;8"))  # fmt: skip
        self.assertEqual(
            (r.director, r.officer, r.ten_percent_owner, r.other), (True, True, False, False)
        )
        self.assertEqual(
            (r.filing_date, r.trans_date, r.officer_title), ("2020-03-03", "2020-03-02", "CFO")
        )
        self.assertEqual((r.shares, r.price, r.value, r.shares_after), (100, 12.5, 1250, 1100))
        self.assertTrue(r.rule_10b5_1)
        self.assertFalse(rows.iloc[2].rule_10b5_1)
        self.assertEqual(r.footnotes, "Weighted average price. | Range $12-13.")
        self.assertEqual(rows.iloc[2].original_date, "2020-03-03")

    def test_a_line_in_two_quarters_is_kept_once_but_equal_trades_stay(self):
        rows = it.parse(*tables())
        twice = pd.concat([rows, rows.iloc[:1]], ignore_index=True)
        self.assertEqual(len(it.dedup(twice)), 3)
        same = rows.iloc[:2].assign(direct_indirect="D", shares_after=1100.0)
        self.assertEqual(len(it.dedup(same)), 2)  # two keys: two trades

    def test_an_amendment_names_the_one_filing_it_amends(self):
        rows = it.parse(*tables())
        self.assertEqual(list(it.amended(rows)), [None, None, "a1"])
        extra = rows.iloc[:1].assign(accession="a0")  # a second Form 4 that day: no guess
        both = pd.concat([extra, rows], ignore_index=True)
        self.assertIsNone(it.amended(both).iloc[-1])


class Join(unittest.TestCase):
    def test_acceptance_times_come_from_main_files_and_older_pages(self):
        with tempfile.TemporaryDirectory() as d:
            sub = Path(d) / "submissions"
            sub.mkdir()
            recent = {"form": ["4", "8-K"], "accessionNumber": ["a1", "b1"],
                      "acceptanceDateTime": ["2020-03-03T21:05:00.000Z", "2020-03-03T12:00:00.000Z"]}  # fmt: skip
            (sub / "CIK0000000042.json").write_text(json.dumps({"filings": {"recent": recent}}))
            page = {"form": ["4/A"], "accessionNumber": ["a2"],
                    "acceptanceDateTime": ["2020-03-05T14:00:00.000Z"]}  # fmt: skip
            (sub / "CIK0000000042-submissions-001.json").write_text(json.dumps(page))
            (sub / "CIK0000000043.json").write_text("null")
            self.assertEqual(it.acceptance([d]), {"a1": "2020-03-03T21:05:00.000Z",
                                                  "a2": "2020-03-05T14:00:00.000Z"})  # fmt: skip

    def test_filing_sessions_count_only_on_member_days_inside_the_mapping(self):
        rows = it.parse(*tables()).assign(
            accepted_at=pd.to_datetime(
                ["2020-03-03T21:05:00Z", "2020-03-03T21:05:00Z", "2020-03-05T14:00:00Z"], utc=True
            )
        )
        ident = pd.DataFrame({"security": ["XYZ#0"], "cik": [42], "from": ["2020-01-02"],
                              "to": ["2020-03-04"]})  # fmt: skip
        members = pd.DataFrame({"date": ["2020-03-04", "2020-03-05"], "security": ["XYZ#0"] * 2})
        got = it.member_rows(rows, ident, members)
        # a1, accepted 16:05 New York on 3 March, counts for 4 March; a2 falls after `to`
        self.assertEqual(list(got.accession), ["a1", "a1"])
        self.assertEqual(set(got.session), {"2020-03-04"})


class Checks(unittest.TestCase):
    XML = b"""<ownershipDocument><reportingOwner><reportingOwnerId><rptOwnerCik>0000000007</rptOwnerCik>
    <rptOwnerName>DOE JANE</rptOwnerName></reportingOwnerId><reportingOwnerRelationship>
    <isDirector>1</isDirector><isOfficer>true</isOfficer><officerTitle>CFO</officerTitle>
    </reportingOwnerRelationship></reportingOwner><nonDerivativeTable>
    <nonDerivativeTransaction><transactionDate><value>2020-03-02</value></transactionDate>
    <transactionCoding><transactionCode>P</transactionCode></transactionCoding><transactionAmounts>
    <transactionShares><value>100</value></transactionShares><transactionPricePerShare>
    <value>12.5</value></transactionPricePerShare><transactionAcquiredDisposedCode><value>A</value>
    </transactionAcquiredDisposedCode></transactionAmounts><postTransactionAmounts>
    <sharesOwnedFollowingTransaction><value>1100</value></sharesOwnedFollowingTransaction>
    </postTransactionAmounts></nonDerivativeTransaction></nonDerivativeTable></ownershipDocument>"""

    def test_xml_and_table_lines_compare_equal(self):
        rows = it.parse(*tables())
        owners, lines = it.xml_lines(self.XML)
        self.assertEqual(lines, it.table_lines(rows.iloc[:1]))
        self.assertTrue(all(owners[7][c] == rows.iloc[0][c] for c in owners[7]))

    def test_a_sub_cent_price_matches_the_data_sets_cents_but_a_wrong_code_does_not(self):
        xml = [("2020-03-02", "S", "D", 100.0, 45.3024, 900.0)]
        self.assertTrue(it.same_lines(xml, [("2020-03-02", "S", "D", 100.0, 45.3, 900.0)]))
        self.assertFalse(it.same_lines(xml, [("2020-03-02", "S", "D", 100.0, 45.32, 900.0)]))
        self.assertFalse(it.same_lines(xml, [("2020-03-02", "P", "D", 100.0, 45.3, 900.0)]))

    def test_lag_counts_sessions_after_the_trade(self):
        rows = pd.DataFrame({"trans_date": ["2020-03-06", "2020-03-06"],
                             "accepted_at": pd.to_datetime(["2020-03-10T15:00:00Z",
                                                            "2020-03-07T15:00:00Z"], utc=True)})  # fmt: skip
        self.assertEqual(list(it.lag_sessions(rows)), [2, 0])  # Fri -> Tue; Fri -> Sat

    def test_clusters_count_once_per_episode(self):
        buys = pd.DataFrame({"issuer_cik": [1] * 5,
                             "trans_date": ["2020-01-01", "2020-01-10", "2020-01-20",
                                            "2020-05-01", "2020-05-02"],
                             "reporter_cik": [7, 8, 9, 7, 8]})  # fmt: skip
        self.assertEqual(it.clusters(buys, 2), {"2020": 2})
        self.assertEqual(it.clusters(buys, 3), {"2020": 1})


if __name__ == "__main__":
    unittest.main()
