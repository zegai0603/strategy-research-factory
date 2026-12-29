# Groups of related S&P 500 stocks — registered 24 October 2026

Return to the [README](../../README.md).

The rules are in `config/stock_groups.json` and `intraday_research/stock_groups.py`; the
groups they produced are in `config/stock_groups_2016_2020.json`, with the hashes of the
registration, the code and the bar snapshot. They were built once, from 2016–2020 daily
returns only, before any strategy return on them was computed. They are the universe for
the single-stock strategy factory's round 1 (quiet dips, group breakaways and bellwether
spillover) and are not changed by any result.

## How groups are made

1. **Candidates.** Every point-in-time S&P 500 ticker that was a member on some session of
   2016–2020 and has a return on at least 95% of sessions in each of those five years (542
   tickers). A ticker whose bars switch source symbol during those years is left out, since
   its history mixes two companies (IR holds Trane's history until March 2020; BHGE, APTV and
   ANDV likewise).
2. **Residuals.** Each day's total return less the stock's beta times the equal-weight mean
   of all candidates, with beta fitted within each calendar year.
3. **Share classes.** Of two tickers whose residuals correlate above 0.95, the one with less
   dollar volume is dropped (CCE, DISCK, FOX, GOOG, JEC).
4. **Tree.** Average-linkage clustering on 1 − residual correlation over all five years. Read
   from the top, a node becomes a group when it has at most 30 stocks and a mean pairwise
   correlation of at least 0.25; otherwise both branches are read.
5. **Stability.** In each year, a member whose mean correlation with the rest falls below
   0.15 is dropped, one at a time, until none does. A group is kept only if at least 8
   members remain and its mean pairwise correlation is at least 0.15 in every year.

The thresholds were chosen on 24 October 2026 from the number and size of the groups each
setting gave (0.15 to 0.30 were tried, giving 13 to 18 groups); no strategy return had been
computed. The plan asked for about 10 to 15 groups of 8 to 30; this gives 16.

## The groups

Labels are descriptive only; the rules saw nothing but returns.

| Group | Label | Stocks | Mean corr. (lowest year) | Members |
|---|---|---|---|---|
| group-01 | Utilities | 25 | 0.60 (0.53) | AEE AEP ATO AWK CMS CNP D DTE DUK ED ES ETR EXC FE KO LNT NEE NI PEG PNW PPL SO SRE WEC XEL |
| group-02 | Airlines and cruise lines | 8 | 0.53 (0.29) | AAL ALK CCL DAL LUV NCLH RCL UAL |
| group-03 | Residential, storage and industrial REITs | 11 | 0.53 (0.46) | AIV ARE AVB DRE EQR ESS EXR MAA PLD PSA UDR |
| group-04 | Retail, office and health-care REITs | 11 | 0.52 (0.48) | BXP FRT KIM MAC O REG SLG SPG VNO VTR WELL |
| group-05 | Banks and brokers | 24 | 0.50 (0.44) | BAC BK C CFG CMA FITB GS HBAN JPM KEY MS MTB NTRS PBCT PNC RF RJF SCHW SIVB STT TFC USB WFC ZION |
| group-06 | Oil and gas | 23 | 0.47 (0.40) | APA COP CVX CXO DVN EOG FANG HAL HES HP KMI MRO MUR NOV OKE OXY PSX PXD RIG SLB WMB XEC XOM |
| group-07 | Household and packaged foods | 15 | 0.44 (0.33) | CAG CHD CL CLX CPB GIS HRL HSY K KMB MDLZ MKC PEP PG SJM |
| group-08 | Semiconductors | 15 | 0.41 (0.30) | ADI AMAT AVGO INTC KLAC LRCX MCHP MU MXIM NVDA QRVO SWKS TER TXN XLNX |
| group-09 | Homebuilders and home improvement | 8 | 0.37 (0.28) | DHI FBHS HD LEN LOW MAS NVR PHM |
| group-10 | Large tech, internet and payments | 19 | 0.35 (0.22) | AAPL ADBE AMZN ATVI CDNS CRM EA FB GOOGL GPN INTU MA MSFT PAYC PYPL SNPS TTWO V VRSN |
| group-11 | Property and casualty insurers | 8 | 0.35 (0.33) | AIZ CB CINF HIG L RE TRV WRB |
| group-12 | Life-science tools and diagnostics | 10 | 0.34 (0.28) | A ABT BAX BDX DHR ILMN MTD PKI TMO WAT |
| group-13 | Machinery and electrical equipment | 11 | 0.32 (0.25) | AME CAT CMI DOV EMR ETN ITW PCAR PH ROK URI |
| group-14 | Apparel and department stores | 12 | 0.32 (0.26) | CPRI FL GPS HBI JWN KSS LB M PVH RL TPR URBN |
| group-15 | Medical devices | 8 | 0.30 (0.21) | BSX COO ISRG MDT STE SYK TFX ZBH |
| group-16 | Insurance brokers and exchanges | 9 | 0.28 (0.24) | AJG ALL AON CBOE CME ICE MMC NDAQ PGR |

217 of the 542 candidates are in a group. The rest, including NFLX, TSLA, the health insurers,
railroads and most other retailers, did not stay correlated enough with any group in
every year.

## Using the groups

- **Point in time.** A member counts on a session only when it, or the ticker it was renamed
  to, is an S&P 500 member that session. Renames after 2020 are listed under `successors` in
  the registration (FB to META, PKI to RVTY, RE to EG and eight others). Each was found by a
  ticker leaving and another joining within five sessions with returns correlating above 0.99
  over the previous 79 sessions, and checked as the same company; mergers such as UTX into RTX
  are not successors. A reused ticker's later bars (FB after June 2022) are never read, because
  the old ticker is no longer a member.
- **Thinning.** Groups lose members as stocks leave the index. The fewest members on any
  session of each year:

  | Group | 2016 | 2018 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 |
  |---|---|---|---|---|---|---|---|---|
  | group-02 Airlines and cruise lines | 6 | 8 | 8 | 8 | 8 | 7 | 6 | 6 |
  | group-06 Oil and gas | 21 | 20 | 19 | 17 | 17 | 17 | 15 | 14 |
  | group-14 Apparel and department stores | 11 | 11 | 6 | 4 | 2 | 2 | 2 | 2 |
  | group-15 Medical devices | 5 | 6 | 8 | 8 | 8 | 8 | 8 | 7 |

  The other groups keep at least 6 members in 2016–2017 and at least 7 from 2018. Rules that
  compare a stock with its group must set a minimum number of members on the day (round 1
  uses 5), so group-14 drops out of the held-out years almost entirely.
- **Bellwether.** At each close, the current member with the highest dollar volume over the
  previous 60 sessions, from data up to the session before (`stock_groups.bellwethers`).
- **How clean the held-out years are.** The groups come from 2016–2020, so a development test
  on those years uses groups fitted to the same returns, which flatters any rule that relies on
  co-movement. Against 2021–2025 they are fixed in advance. Development results are a screen;
  the held-out years are the test.

## Reproduce

```sh
uv run python -m intraday_research.stock_groups --out runs/stock-groups-check.json
uv run python -m unittest -v tests.test_stock_groups
```

The command refuses to overwrite an existing output, and the result must match
`config/stock_groups_2016_2020.json` group for group.
