# Listed universe

Return to the [README](../README.md).

A point-in-time universe of US-listed common stocks for studies beyond the S&P 500: on each
session from 2017, the stocks ranked 501 to 1,500 by trailing dollar volume. It is built
from free data only and includes stocks that later delisted.

Code: `intraday_research/listed_universe.py`, tests in `tests/test_listed_universe.py`. Data:
`data/symbol-directory-2015-2025`, `data/listed-daily-2016-2025b` and
`data/alpaca-corporate-actions-2015-2025` (git ignored). Checks:
`runs/listed-universe-report.json`.

## Sources

- **Security types.** Nasdaq Trader's symbol directory files (`nasdaqlisted.txt`,
  `otherlisted.txt`, `nasdaqtraded.txt`) list every listed symbol with its name and ETF and
  test-issue flags. The Wayback Machine holds 153 usable copies from March 2015 to November
  2025, on 115 dates, at most 272 days apart. Each copy is dated by its own "File Creation
  Time" trailer. Ten early copies without an ETF column are refused.
- **Bars.** Alpaca daily SIP bars requested by symbol as traded (`asof=-`), so delisted
  symbols are included. Open, high, low and close are adjusted for splits and dividends; the
  raw close and raw volume are kept too, because adjusted volume rounds to zero after a deep
  reverse split. 9,010 symbols that were ever common were requested and 8,829 returned.
- **Symbol changes and splits.** Alpaca's name-change, reverse-split and forward-split
  corporate actions. Name changes are effectively recorded only from late 2019 (3,206 rows;
  2 in 2017, 2 in 2018, 53 in 2019, then 300 to 700 a year).

## Rules

1. **Traded bars.** A bar counts only when its raw volume is above zero; Alpaca pads quiet
   stretches with zero-volume bars.
2. **Securities.** A symbol's bars split into separate securities at any run of 5 or more
   sessions without a traded bar, and where the adjusted close rises more than tenfold from a
   raw close under $1 (old shares cancelled in a bankruptcy and new ones issued under the
   same symbol, as Whiting's were in September 2020).
3. **Symbol changes.** An old and a new segment named by a change record join into one
   security when the new one's first bar comes 1 to 3 sessions after the old one's last,
   from 3 sessions before the record's date to 5 after it (or, failing that, from 30
   before), the pair is the only one, and the raw close moves less than threefold across the
   join once a split recorded within 5 sessions is allowed for. The old bars are rescaled to
   the new symbol's adjustment basis, so the adjusted return across the join is the raw one
   net of any split.
4. **Kinds.** Each snapshot gives a kind from the ETF flag, the symbol and the name: common,
   etf, fund, trust, preferred, warrant, unit, right, notes, depositary, spac, partnership
   or when issued. A security's kind on a session is the latest snapshot on or before it,
   among those dated within its span. After an etf, fund, trust or depositary snapshot, it
   is common again only once two snapshots in a row say so, because names flip between
   those and common wording with no change in the security.
5. **Ranking.** Among securities that are common that session, with a raw close of at least
   $5, traded bars on 240 of the last 252 sessions, and a daily return standard deviation of
   at least 0.3% over the last 60 sessions, rank by the median of raw close times raw volume
   over the 60 sessions through that close. Members are ranks 501 to 1,500. The volatility
   floor removes cash-shell SPACs and stocks pinned to a pending buyout price.

Membership on a session uses only snapshots and bars up to that session. Adjusted prices are
not causal (they include later splits and dividends, and a join rescales earlier bars), so
they are for returns only; the ranking uses raw prices and volume.

## Checks (25 October 2026)

- 1,000 members every session from 2017. 1,363 to 1,472 distinct members a year.
- Members whose bars end while they are members: 60, 61, 38, 38, 42, 41, 45, 29 and 34 a year
  for 2017 to 2025. A study must price these exits.
- The volatility floor removes 1 to 5 would-be members a session (median by year; 179
  securities in all). Of the 178 checked in an earlier run, 160 stopped trading within a year
  of removal (buyouts), 3 had SPAC names, and the other 15 were pending takeovers, some of
  which later failed; no stock was removed just for being calm.
- 654 symbol changes joined. Joins checked by hand are continuous: FB to META, CHK to EXE,
  HCP to PEAK, CBS.A to VIACA to PARAA, ECA to OVV (with a 1-for-5 consolidation) and BIOS to
  OPCH (1-for-4). 2,426 change records name a symbol with no common bars (preferreds,
  warrants, ETFs) and are refused, as they should be.
- Spot checks: Verifone and Paymentus under PAY, the old and new Hertz, Chesapeake, CBL and
  Whiting are separate securities; Wheeler (WHLR) and 22nd Century (XXII) keep their full
  history through deep reverse splits.
- Our top 500 holds 74% to 80% of S&P 500 members, and 97% to 99.8% of members are ranked
  somewhere from 2017 on. The S&P members not ranked are mostly spin-offs and renames under a
  year old, and a few pending buyouts (XL in 2018, RHT in 2019, JNPR in 2025).

## Known limits

- **Renames before late 2019 are not joined.** Alpaca has no records, Nasdaq Trader's change
  history cannot be fetched by script, and stockanalysis.com shows only 50 rows a year for
  free and rewrites old changes to today's symbol. A detector from our own bars (an old
  segment ending and a new one starting 1 to 3 sessions later at a similar price and volume)
  found 9 of the 12 known S&P renames, but in 2020 and 2021 only 84 of its 148 pairs matched
  an Alpaca record (and it found only 84 of Alpaca's 223); most of the rest were unrelated
  pairs, such as a buyout ending in the session an IPO started. So a company renamed in
  2016 to 2019 (Priceline to Booking, for example) restarts as a new security, is not ranked
  for about a year, and its old symbol looks like an exit. A study should not charge a
  delisting loss on an exit that such a detector pairs with a new listing.
- **ADR wording.** A depositary receipt whose snapshot names lacked "Depositary" counts as
  common until the wording changes: Fresenius Medical Care (FMS) until April 2024, POSCO
  (PKX) until April 2022 and IRSA (IRS) until April 2024.
- **Business development companies** count as common until Nasdaq Trader's names say
  "Fund", which for FDUS, GLAD, PSEC, GBDC and SLRC was September 2023.
- **Reverse mergers** join as one security when a split explains the price change, which is
  right for the shares but means the business changed. Of the 64 such joins, 24 trade under
  $5 afterwards and 6 ever become members.
- **Royalty trusts** (Permian Basin, San Juan, Mesabi and others) are excluded as trusts.
- **Generic SPAC names** with no "Acquisition" or "Merger" wording rely on the volatility
  floor.

## Company identity

`intraday_research/listed_identity.py` maps each part of each security that is ever a member
(one symbol of a chain of symbol changes) to its SEC company number (CIK), dated, so filing
rules can run on these stocks. Data: `data/sec-identity-listed-2026c` (SEC's two lists and
every candidate's saved submissions), the map `data/listed-identity-2026c/identity.parquet`
with `identity.status.parquet`, and the filings `data/sec-filings-listed-2015-2025`.

**Rule.**

1. **Candidates.** The CIK that SEC's current ticker file gives for the symbol, only for a
   part still trading on 31 December 2025, and every CIK in EDGAR's list of entity names whose
   name normalises like one of the part's Nasdaq Trader names, or has the same set of words
   ("SMITH A O CORP" for A. O. Smith). Normalising drops EDGAR's state tags (/DE/),
   parentheses, par values, apostrophes, punctuation, share-class wording and company
   suffixes, and joins runs of single letters (N.V., S.A.B. de C.V.). A part's names come from
   snapshots up to 400 days before its first bar, but not from before the last bar of an
   earlier holder of the symbol.
2. **Filings.** A candidate must have filed a 10-K, 10-Q, 20-F or 40-F from the part's first
   bar to 100 days after its last (not past 2025). A name candidate must also have a current
   or former EDGAR name that agrees with one of the part's names; the current-ticker candidate
   needs no name, since SEC's own file names it.
3. **One company.** A part is mapped when one candidate passes. When several pass, the ticker
   candidate is taken only if every passing candidate files across the whole span (a parent
   and a subsidiary that report jointly). Otherwise the part is ambiguous and is not mapped.
4. **Dates.** A mapping covers only the part's span within 120 days of the first and last
   periodic report found, or 400 days for a filer of annual reports only; the rest of the
   part is unmapped. The 8-K and 6-K years are kept for each mapping, since a filer can move
   between 8-Ks and foreign forms.

**Coverage (25 October 2026).**

- Of 3,055 parts: 2,806 mapped, 66 partly mapped, 158 ambiguous and 25 with no passing
  candidate. Of 2,872 securities, 2,627 are fully mapped, 91 partly and 154 not at all.
- 93.7% of member-days have a mapped company (92.4% to 95.3% by year), and 85.1% have one that
  files 8-Ks that year (84% to 86% by year). That 85% is what a filing rule can see.
- Against the hand-checked S&P map (`config/sec_identity.json`), two figures. Matched by
  symbol alone, 384 of 396 mapped parts give the same CIK (97.0%). Matched only within the
  years each hand-mapped ticker was an S&P member, 382 of 384 do (99.5%). The hand map names a
  company by its later ticker, so a symbol held earlier by another company (AXON for Axovant,
  COR for CoreSite, FI for Frank's, WTW for Weight Watchers) is compared with the wrong one;
  the member-year figure is the right measure. Of the 2 left, CTRA differs only because whole
  member years start in January, and the hand map's PARA entry (CIK 1826011) looks wrong.

**Known limits.**

- **Successor issuers are left ambiguous.** A company that moved to a new registrant (a new
  holding company, a redomiciling or a spin-off parent: Aaron's, APA and Apache, Apollo,
  Arconic, Ashland) has two passing CIKs over one part. Most of the 158 ambiguous parts are
  this case; splitting a part at the switch would resolve them.
- **Foreign filers have no 8-Ks.** 191 to 231 mapped parts a year file 6-Ks and no 8-Ks, so an
  8-K rule never fires for them.
- **Dual-class pairs share a CIK** (HEI and HEI.A, UA and UAA, DISCA and DISCK, LBTYA and
  LBTYK, LBRDA and LBRDK, Z and ZG, LVNTA and QVCA). A study must count each filing once.
- **Subsidiaries that report jointly with a parent** (PCG and Pacific Gas & Electric, REITs and
  their operating partnerships, AFG) are resolved by the current ticker only for parts trading
  at the end of 2025; earlier ones stay ambiguous.
- **Two companies in one security.** AA (Alcoa Inc, then Alcoa Corp from November 2016) and
  DOC (Physicians Realty, then Healthpeak from March 2024) pass from one company to the next
  with no break in their bars, and are left ambiguous.
- **Not mapped:** rename tails at the end of 2025 with no report before the window ends,
  banks that file with the FDIC rather than the SEC (First Republic), closed-end funds, and a
  few names with no candidate.

```sh
uv run python -m intraday_research.listed_identity download --out data/sec-identity-listed-2026c \
  --securities runs/listed-universe-report.securities.parquet --snapshots data/symbol-directory-2015-2025
uv run python -m intraday_research.listed_identity build --identity data/sec-identity-listed-2026c \
  --out data/listed-identity-2026c/identity.parquet
uv run python -m intraday_research.listed_identity report --identity data/sec-identity-listed-2026c \
  --build data/listed-identity-2026c/identity.parquet --out runs/listed-identity/report.json
uv run python -m intraday_research.listed_identity filings --identity data/sec-identity-listed-2026c \
  --build data/listed-identity-2026c/identity.parquet --out data/sec-filings-listed-2015-2025
```

`download` also takes `--bars` and `--changes` (by default the universe's folders), rebuilds
the universe and refuses to run if it differs from `--securities`; `--reuse <folder>`
hard-links files saved there before, and the manifest records it. `filings` reads only the
saved submissions and lists any page it had to fetch.

## Commands

```sh
uv run python -m intraday_research.listed_universe snapshots --out data/symbol-directory-2015-2025
uv run python -m intraday_research.listed_universe bars --snapshots data/symbol-directory-2015-2025 \
  --out data/listed-daily-2016-2025b
uv run python -m intraday_research.listed_universe name-changes --out data/alpaca-corporate-actions-2015-2025
uv run python -m intraday_research.listed_universe report --snapshots data/symbol-directory-2015-2025 \
  --bars data/listed-daily-2016-2025b --changes data/alpaca-corporate-actions-2015-2025 \
  --out runs/listed-universe-report.json --membership data/sp500-membership/history-20261019.csv
```

The report writes the securities table to `runs/listed-universe-report.securities.parquet`.
Each download refuses to overwrite a finished folder.
