"""Listed identity: name normalisation and word sets, candidates, the filing window, trimming a
mapping to its filings, the ticker tie-break, ambiguity, former names and the dated 8-K flag.
Fixtures are synthetic; no request is sent."""

import unittest

import pandas as pd

from intraday_research import listed_identity as li


def body(name, forms, former=(), files=()):
    return {"name": name, "formerNames": [{"name": n} for n in former],
            "filings": {"recent": {"form": [f for f, _ in forms],
                                   "filingDate": [d for _, d in forms]}, "files": list(files)}}  # fmt: skip


PART = {"security": "HRS#0", "symbol": "HRS", "first": "2016-01-04", "last": "2019-06-28",
        "names": "Harris Corporation Common Stock"}  # fmt: skip
YEARLY = [("10-K", f"{y}-02-20") for y in range(2016, 2020)] + [("10-Q", "2019-05-01")]


class Names(unittest.TestCase):
    def test_edgar_state_tags_apostrophes_countries_and_par_values_are_dropped(self):
        pairs = [("HARRIS CORP /DE/", "Harris Corporation Common Stock"),
                 ("SOTHEBYS", "Sotheby's Common Stock"),
                 ("YAMANA GOLD INC", "Yamana Gold Inc. Ordinary Shares (Canada)"),
                 ("DREW INDUSTRIES INC", "Drew Industries Incorporated Common Stock ($0.01 Par Value)"),
                 ("BANCORPSOUTH INC/NEW", "BancorpSouth, Inc. Common Stock"),
                 ("FINISH LINE INC /IN/", "The Finish Line, Inc. - Class A Common Stock")]  # fmt: skip
        for edgar, nasdaq in pairs:
            self.assertEqual(li.norm(edgar), li.norm(nasdaq, nasdaq=True), (edgar, nasdaq))
        self.assertNotEqual(li.norm("Harris Corp"), li.norm("Harris Teeter Supermarkets Inc"))

    def test_foreign_suffixes_trust_wording_and_abbreviations_are_dropped(self):
        pairs = [("AEGON NV", "AEGON N.V. Common Stock"),
                 ("AMERICA MOVIL SAB DE CV",
                  "America Movil, S.A.B. de C.V. American Depositary Shares (each twenty)"),
                 ("ENI SPA", "ENI S.p.A. Common Stock"),
                 ("American Homes 4 Rent", "American Homes 4 Rent Common Shares of Beneficial Interest"),
                 ("COMPASS MINERALS INTERNATIONAL INC", "Compass Minerals Intl Inc Common Stock")]  # fmt: skip
        for edgar, nasdaq in pairs:
            self.assertEqual(li.norm(edgar), li.norm(nasdaq, nasdaq=True), (edgar, nasdaq))

    def test_par_value_after_class_words_and_aktiengesellschaft(self):
        pairs = [("GREEN DOT CORP", "Green Dot Corporation Class A Common Stock, $0.001 par value"),
                 ("Fiverr International Ltd.", "Fiverr International Ltd. Ordinary Shares, no par value"),
                 ("DEUTSCHE BANK AKTIENGESELLSCHAFT", "Deutsche Bank AG Common Stock")]  # fmt: skip
        for edgar, nasdaq in pairs:
            self.assertEqual(li.norm(edgar), li.norm(nasdaq, nasdaq=True), (edgar, nasdaq))

    def test_word_sets_match_edgar_reversed_names(self):
        for edgar, nasdaq in [("SMITH A O CORP", "A.O. Smith Corporation Common Stock"),
                              ("FULLER H B CO", "H. B. Fuller Company Common Stock")]:  # fmt: skip
            self.assertNotEqual(li.norm(edgar), li.norm(nasdaq, nasdaq=True))
            self.assertEqual(li.words(li.norm(edgar)), li.words(li.norm(nasdaq, nasdaq=True)))
            self.assertEqual(li.agreement([nasdaq], {"name": edgar}), "name (words)")
        exact, by_words = li.lookup_index("SMITH A O CORP:0000091142:")
        parts = pd.DataFrame([{**PART, "names": "A.O. Smith Corporation Common Stock"}])
        self.assertEqual(li.candidates(parts, {}, (exact, by_words), "2025-12-31")[0],
                         {91142: "words"})  # fmt: skip

    def test_names_come_only_from_after_an_earlier_holder_of_the_symbol(self):
        self.assertEqual(li.name_window("2020-12-09", []), "2019-11-05")
        self.assertEqual(li.name_window("2020-12-09", ["2017-01-01", "2020-12-04"]), "2020-12-05")

    def test_lookup_lines_keep_colons_in_names(self):
        exact, _ = li.lookup_index("HARRIS CORP /DE/:0000202058:\nFOO: BAR CO:0000000007:\n:9:")
        self.assertEqual(exact["harris"], {202058})
        self.assertEqual(exact["foo bar"], {7})

    def test_ticker_candidates_only_for_parts_trading_on_the_last_session(self):
        parts = pd.DataFrame([{**PART, "symbol": "BRK.B", "last": "2025-12-31"}, PART])
        tickers = li.ticker_index({"fields": ["cik", "name", "ticker", "exchange"],
                                   "data": [[1067983, "BERKSHIRE", "BRK-B", "NYSE"],
                                            [202058, "L3HARRIS", "HRS", "NYSE"]]})  # fmt: skip
        found = li.candidates(parts, tickers, ({}, {}), "2025-12-31")
        self.assertEqual(found[0], {1067983: "ticker"})
        self.assertEqual(found[1], {})


class Decisions(unittest.TestCase):
    def test_a_candidate_must_file_periodic_reports_in_the_window(self):
        early = body("HARRIS CORP", [("10-K", "2015-03-01"), ("10-K", "2019-12-01")])
        self.assertEqual(li.evaluate([PART["names"]], PART["first"], PART["last"], early, [])
                         ["periodic"], [])  # fmt: skip
        status, row, _ = li.decide(PART, {216374: "name"}, lambda c: (early, []))
        self.assertEqual((status, row), ("none", None))

    def test_a_final_report_after_the_last_bar_counts(self):
        late = body("HARRIS CORP", [("10-Q", "2019-09-15")])
        status, row, _ = li.decide(PART, {1: "name"}, lambda c: (late, []))
        self.assertEqual(
            (status, row["from"], row["to"]), ("partly mapped", "2019-05-18", "2019-06-28")
        )

    def test_a_mapping_is_trimmed_to_its_filings(self):
        b = body("HARRIS CORP", [("10-K", "2018-03-01"), ("10-Q", "2018-11-01")])
        status, row, _ = li.decide(PART, {1: "name"}, lambda c: (b, []))
        self.assertEqual(
            (status, row["from"], row["to"]), ("partly mapped", "2017-11-01", "2019-03-01")
        )
        status, row, _ = li.decide(PART, {1: "name"}, lambda c: (body("HARRIS CORP", YEARLY), []))
        self.assertEqual((status, row["from"], row["to"]), ("mapped", PART["first"], PART["last"]))

    def test_an_annual_filer_is_covered_for_400_days_around_its_reports(self):
        part = {**PART, "last": "2019-12-31"}
        annual = body("HARRIS CORP", [("20-F", f"{y}-04-30") for y in range(2016, 2020)])
        status, row, _ = li.decide(part, {1: "name"}, lambda c: (annual, []))
        self.assertEqual((status, row["from"], row["to"]), ("mapped", part["first"], part["last"]))
        self.assertTrue(li.covers(li.evaluate([part["names"]], part["first"], part["last"],
                                              annual, []), part["first"], part["last"]))  # fmt: skip
        quarterly = body("HARRIS CORP", [("10-K", "2016-02-20"), ("10-Q", "2019-05-01")])
        _, row, _ = li.decide(part, {1: "name"}, lambda c: (quarterly, []))
        self.assertEqual(row["to"], "2019-08-29")

    def test_former_names_count_and_older_pages_are_read(self):
        b = body("L3HARRIS TECHNOLOGIES, INC.", [("10-Q", "2020-05-01")], ["HARRIS CORP /DE/"])
        page = {
            "form": ["10-K", "10-K", "8-K", "10-K", "10-Q"],
            "filingDate": ["2016-02-01", "2017-02-01", "2018-09-01", "2019-02-01", "2019-05-01"],
        }
        status, row, _ = li.decide(PART, {202058: "name"}, lambda c: (b, [page]))
        self.assertEqual((status, row["cik"], row["method"], row["periodic_forms"]),
                         ("mapped", 202058, "former name", "10-K,10-Q"))  # fmt: skip

    def test_two_passing_candidates_are_ambiguous_and_not_mapped(self):
        b = body("HARRIS CORP", YEARLY)
        status, row, passing = li.decide(PART, {1: "name", 2: "name"}, lambda c: (b, []))
        self.assertEqual((status, row, passing), ("ambiguous", None, [1, 2]))

    def test_a_disagreeing_name_does_not_pass(self):
        b = body("HARRIS TEETER SUPERMARKETS", YEARLY)
        self.assertEqual(li.decide(PART, {3: "name"}, lambda c: (b, []))[0], "none")

    def test_the_current_ticker_passes_on_filings_and_breaks_a_parent_subsidiary_tie(self):
        part = {
            **PART,
            "symbol": "PCG",
            "last": "2019-06-28",
            "names": "Pacific Gas & Electric Co.",
        }
        parent, utility = body("PG&E CORP", YEARLY), body("PACIFIC GAS & ELECTRIC CO", YEARLY)
        load = {1004980: (parent, []), 75488: (utility, [])}.get
        status, row, _ = li.decide(part, {1004980: "ticker"}, load)
        self.assertEqual((status, row["cik"], row["method"]), ("mapped", 1004980, "ticker"))
        status, row, _ = li.decide(part, {1004980: "ticker", 75488: "name"}, load)
        self.assertEqual((status, row["cik"]), ("mapped", 1004980))

    def test_no_tie_break_when_another_passing_candidate_stops_early(self):
        part = {**PART, "symbol": "DOC", "names": "Physicians Realty Trust Common Shares"}
        stops = body("PHYSICIANS REALTY TRUST", [("10-K", "2016-02-20"), ("10-K", "2017-02-20")])
        load = {1: (body("PHYSICIANS REALTY TRUST", YEARLY), []), 2: (stops, [])}.get
        status, row, passing = li.decide(part, {1: "ticker", 2: "name"}, load)
        self.assertEqual((status, row, passing), ("ambiguous", None, [1, 2]))

    def test_the_8k_flag_is_dated_by_year_inside_the_mapping(self):
        b = body("HARRIS CORP", [("10-K", "2016-03-01"), ("8-K", "2017-02-01"),
                                 ("20-F", "2019-04-01"), ("6-K", "2019-05-01"),
                                 ("8-K", "2021-01-05")])  # fmt: skip
        _, row, _ = li.decide(PART, {9: "name"}, lambda c: (b, []))
        self.assertEqual(
            (row["years_8k"], row["years_6k"], row["files_8k"]), ("2017", "2019", True)
        )
        self.assertEqual(row["periodic_forms"], "10-K,20-F")

    def test_filing_rows_parse_as_event_flags_does(self):
        recent = {"form": ["8-K", "4", "6-K"], "filingDate": ["2018-01-02", "2018-01-03", "2014-12-31"],
                  "accessionNumber": ["a1", "a2", "a3"], "acceptanceDateTime":
                  ["2018-01-02T16:05:00.000Z"] * 3, "items": ["2.02,9.01", "", ""]}  # fmt: skip
        rows = li.filing_rows(5, {"filings": {"recent": recent}}, [])
        self.assertEqual([(r["accession"], r["form"], r["items"]) for r in rows],
                         [("a1", "8-K", "2.02,9.01")])  # fmt: skip


if __name__ == "__main__":
    unittest.main()
