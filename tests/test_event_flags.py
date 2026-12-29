"""Event flags: decision-time cutoffs, ticker sources, CIK checks, 8-K items and coverage.
Fixtures are synthetic records and fake hosts; no request is sent.
"""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pandas as pd

from intraday_research import event_flags as ef

DAYS = ["2016-03-01", "2016-03-02", "2016-03-03", "2016-03-04"]


def mask(cols, days=DAYS):
    return pd.DataFrame(True, index=days, columns=cols)


class Cutoffs(unittest.TestCase):
    def test_a_record_counts_for_the_first_session_whose_1540_is_after_it(self):
        times = ["2016-03-01 15:39:59-05:00", "2016-03-01 15:40:00-05:00",
                 "2016-03-01 20:00:00-05:00", "2016-03-02 09:00:00-05:00",
                 "2016-03-04 16:00:00-05:00", "2016-02-29 16:00:00-05:00",
                 "2016-02-29 15:39:00-05:00", "2015-06-01 12:00:00-04:00"]  # fmt: skip
        got = list(ef.assign_sessions(pd.to_datetime(times, utc=True), DAYS))
        self.assertEqual(got, ["2016-03-01", "2016-03-02", "2016-03-02", "2016-03-02", None,
                               "2016-03-01", None, None])  # fmt: skip


class News(unittest.TestCase):
    def test_counts_each_article_once_under_the_symbols_in_use_when_published(self):
        news = pd.DataFrame({
            "id": [1, 2, 3, 4, 5, 6],
            "created_at": pd.to_datetime(["2016-03-01 10:00-05:00", "2016-03-01 11:00-05:00",
                                          "2016-03-02 17:00-05:00", "2016-03-03 10:00-05:00",
                                          "2016-03-01 12:00-05:00", "2016-03-02 12:00-05:00"],
                                         utc=True),
            "symbols": ["AAA", "AAA,YHOO", "", "BBB,BALL", "BLL", "BF-B,BF.B"]})  # fmt: skip
        flags = ef.news_flags(news, mask(["AAA", "AABA", "BBB", "BLL", "BF.B"]))
        self.assertEqual(flags.loc["2016-03-01", "AAA"], 2)
        self.assertEqual(flags.loc["2016-03-01", "AABA"], 1)  # Yahoo's tag before the rename
        self.assertEqual(flags.loc["2016-03-03", "BBB"], 1)
        self.assertEqual(flags.loc["2016-03-01", "BLL"], 1)  # its own tag, not BALL's
        self.assertEqual(int(flags["BLL"].sum()), 1)
        self.assertEqual(flags.loc["2016-03-02", "BF.B"], 1)  # two tags, one article
        self.assertEqual(int(flags.to_numpy().sum()), 6)

    def test_a_dated_news_symbol_counts_only_in_its_dates(self):
        news = pd.DataFrame({
            "id": [1, 2], "symbols": ["YHOO", "YHOO"],
            "created_at": pd.to_datetime(["2017-06-15 10:00-04:00", "2017-06-20 10:00-04:00"],
                                         utc=True)})  # fmt: skip
        days = ["2017-06-15", "2017-06-16", "2017-06-19", "2017-06-20"]
        flags = ef.news_flags(news, mask(["AABA"], days))
        self.assertEqual(flags["AABA"].tolist(), [1, 0, 0, 0])

    def test_renamed_companies_count_news_under_the_old_symbol_until_the_switch(self):
        news = pd.DataFrame({
            "id": [1, 2, 3, 4], "symbols": ["PCLN", "PCLN", "BKNG", "AA"],
            "created_at": pd.to_datetime(["2018-02-26 10:00-05:00", "2018-02-27 10:00-05:00",
                                          "2018-02-27 11:00-05:00", "2016-11-01 10:00-04:00"],
                                         utc=True)})  # fmt: skip
        flags = ef.news_flags(news, mask(["BKNG", "ARNC"], ["2016-11-01", "2018-02-26",
                                                            "2018-02-27"]))  # fmt: skip
        self.assertEqual(flags["BKNG"].tolist(), [0, 1, 1])
        self.assertEqual(int(flags["ARNC"].sum()), 0)  # AA is the new Alcoa from November 2016

    def test_news_month_keeps_each_article_once_across_symbol_batches(self):
        page = [{"id": 7, "created_at": "2016-03-01T15:00:00Z", "symbols": ["A", "B"],
                 "headline": "x", "source": "benzinga"}]  # fmt: skip
        with mock.patch.object(ef, "get_pages", return_value=iter([page])) as pages:
            pages.side_effect = lambda *a, **k: iter([page])
            frame = ef.news_month(None, ["A", "B"], "2016-03", batch=1)
        self.assertEqual(len(frame), 1)
        self.assertEqual(pages.call_count, 2)
        self.assertNotIn("content", pages.call_args[0][2].get("include_content", "false"))
        self.assertEqual(pages.call_args[0][2]["include_content"], "false")


class Filings(unittest.TestCase):
    def setUp(self):
        self.filings = pd.DataFrame({
            "cik": [10, 10, 10, 20],
            "form": ["8-K", "8-K", "10-Q", "8-K/A"],
            "items": ["2.02,9.01", "5.02", "", "2.02"],
            "accepted_at": pd.to_datetime(["2016-03-01 16:05-05:00", "2016-03-02 08:00-05:00",
                                           "2016-03-02 08:00-05:00", "2016-03-03 12:00-05:00"],
                                          utc=True)})  # fmt: skip
        self.identity = {"mappings": [
            {"ticker": "AAA", "cik": 10, "periodic_years_ok": True},
            {"ticker": "BBB", "cik": 20, "periodic_years_ok": False}]}  # fmt: skip

    def test_8k_counts_skip_periodic_forms_and_unchecked_mappings(self):
        flags = ef.filing_flags(self.filings, self.identity, mask(["AAA", "BBB"]))
        self.assertEqual(flags.loc["2016-03-02", "AAA"], 2)
        self.assertEqual(int(flags["BBB"].sum()), 0)

    def test_earnings_only_keeps_item_202(self):
        flags = ef.filing_flags(self.filings, self.identity, mask(["AAA"]), earnings_only=True)
        self.assertEqual(flags["AAA"].tolist(), [0, 1, 0, 0])

    def test_a_reused_ticker_fails_the_periodic_check(self):
        sec = mock.Mock()
        recent = {"form": ["10-K", "10-Q"], "filingDate": ["2024-02-01", "2025-05-01"],
                  "accessionNumber": ["a", "b"], "acceptanceDateTime": ["x", "y"]}  # fmt: skip
        sec.get.return_value = {"name": "New Co", "filings": {"recent": recent}}
        self.assertFalse(ef.check_mapping(sec, "SNDK", 1, "2016", "2016", "t")["periodic_years_ok"])
        self.assertTrue(ef.check_mapping(sec, "NEW", 1, "2024", "2025", "t")["periodic_years_ok"])

    def test_submissions_reads_older_chunks_and_keeps_only_listed_forms(self):
        recent = {"form": ["8-K", "S-8"], "filingDate": ["2020-01-02", "2020-01-03"],
                  "accessionNumber": ["a", "b"], "items": ["2.02", ""],
                  "acceptanceDateTime": ["2020-01-02T16:01:00.000Z", "x"]}  # fmt: skip
        older = {"form": ["8-K", "8-K"], "filingDate": ["2014-12-30", "2015-06-01"],
                 "accessionNumber": ["c", "d"], "items": ["1.01", "7.01"],
                 "acceptanceDateTime": ["y", "2015-06-01T12:00:00.000Z"]}  # fmt: skip
        body = {"name": "Co", "filings": {"recent": recent, "files": [
            {"name": "old.json", "filingTo": "2015-12-31"},
            {"name": "older.json", "filingTo": "2010-12-31"}]}}  # fmt: skip
        sec = mock.Mock()
        sec.get.side_effect = [body, older]
        frame, names = ef.submissions(sec, 5)
        self.assertEqual(sorted(frame.accession), ["a", "d"])
        self.assertEqual(sec.get.call_count, 2)
        self.assertEqual(names["name"], "Co")


class Identity(unittest.TestCase):
    def test_normalize_drops_punctuation_state_tags_and_legal_forms(self):
        self.assertEqual(ef.normalize("BARD C R INC /NJ/"), "BARD C R")
        self.assertEqual(ef.normalize("Twenty-First Century Fox, Inc."), "TWENTY FIRST CENTURY FOX")
        self.assertEqual(ef.normalize("Bed Bath & Beyond Inc"), "BED BATH AND BEYOND")

    def test_two_ciks_of_one_ticker_are_summed_and_checked_together(self):
        filings = pd.DataFrame({
            "cik": [1, 2], "form": ["8-K", "8-K"], "items": ["", ""],
            "accepted_at": pd.to_datetime(["2016-03-01 10:00:00-05:00",
                                           "2016-03-01 11:00:00-05:00"], utc=True)})  # fmt: skip
        identity = {"mappings": [{"ticker": "DIS", "cik": 1, "periodic_years_ok": True},
                                 {"ticker": "DIS", "cik": 2, "periodic_years_ok": True}]}  # fmt: skip
        self.assertEqual(ef.filing_flags(filings, identity, mask(["DIS"])).iat[0, 0], 2)

    def test_a_cik_counts_only_within_its_sessions(self):
        filings = pd.DataFrame({
            "cik": [1, 2, 1, 2], "form": ["8-K"] * 4, "items": [""] * 4,
            "accepted_at": pd.to_datetime(["2016-03-01 10:00:00-05:00", "2016-03-01 11:00:00-05:00",
                                           "2016-03-03 10:00:00-05:00", "2016-03-03 11:00:00-05:00"],
                                          utc=True)})  # fmt: skip
        identity = {"mappings": [
            {"ticker": "APA", "cik": 1, "to": "2016-03-02", "periodic_years_ok": True},
            {"ticker": "APA", "cik": 2, "from": "2016-03-02", "periodic_years_ok": True}]}  # fmt: skip
        self.assertEqual(ef.filing_flags(filings, identity, mask(["APA"]))["APA"].tolist(),
                         [1, 0, 1, 0])  # fmt: skip

    def test_build_identity_replaces_draft_rows_with_the_hand_table(self):
        draft = {"built": "x", "unmapped": [{"ticker": "OLD", "member_years": ["2016", "2016"]}],
                 "mappings": [{"ticker": "DIS", "cik": 9, "member_years": ["2016", "2025"],
                               "periodic_years_ok": False},
                              {"ticker": "KO", "cik": 5, "member_years": ["2016", "2025"],
                               "periodic_years_ok": True}]}  # fmt: skip
        years = {1: ["2016-02-01", "2018-05-01"], 2: ["2019-05-01", "2024-11-01"],
                 3: ["2016-05-01"]}  # fmt: skip

        def subs(sec, cik):
            dates = years[cik]
            return (pd.DataFrame({"form": ["10-Q"] * len(dates), "filing_date": dates}),
                    {"name": f"c{cik}"})  # fmt: skip

        with tempfile.TemporaryDirectory() as tmp:
            d, h, o = (Path(tmp) / n for n in ["draft.json", "hand.json", "out.json"])
            d.write_text(json.dumps(draft))
            h.write_text(json.dumps({"ciks": {"DIS": [{"cik": 1, "to": "2019-03-20"},
                                                      {"cik": 2, "from": "2019-03-20"}],
                                              "OLD": [3]}}))  # fmt: skip
            with mock.patch.object(ef, "Sec"), mock.patch.object(ef, "submissions", subs):
                ef.build_identity(o, d, h)
            out = json.loads(o.read_text())
        rows = {(m["ticker"], m["cik"]): m["periodic_years_ok"] for m in out["mappings"]}
        self.assertEqual(rows, {("KO", 5): True, ("DIS", 1): True, ("DIS", 2): True,
                                ("OLD", 3): True})  # fmt: skip
        self.assertEqual(out["without_cik"], [])
        dis = [(m["from"], m["to"]) for m in out["mappings"] if m["ticker"] == "DIS"]
        self.assertEqual(dis, [(None, "2019-03-20"), ("2019-03-20", None)])


class Coverage(unittest.TestCase):
    def test_share_of_member_days_ignores_non_member_days(self):
        m = mask(["AAA", "BBB"])
        m.loc["2016-03-01", "BBB"] = False
        flags = pd.DataFrame(0, index=DAYS, columns=["AAA", "BBB"])
        flags.loc["2016-03-01", ["AAA", "BBB"]] = 1
        rep = ef.coverage(flags, m, [{"name": "g", "tickers": ["AAA", "BBB"]}])
        self.assertEqual(rep["year"]["2016"]["records"], 1)
        self.assertEqual(rep["year"]["2016"]["member_days"], 7)
        self.assertAlmostEqual(rep["year"]["2016"]["share_with_any"], round(1 / 7, 4))
        self.assertEqual(rep["lowest_tickers"]["BBB"], 0.0)


class Sec(unittest.TestCase):
    def test_refuses_without_a_contact_line(self):
        with (
            mock.patch.object(ef, "env_value", return_value=None),
            mock.patch.dict("os.environ", {}, clear=True),
            self.assertRaises(ValueError),
        ):
            ef.Sec()


if __name__ == "__main__":
    unittest.main()
