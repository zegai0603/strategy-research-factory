# Free-source access and universe audit — 18 September 2026

Audit status: **COMPLETE**. Required ML dataset status: **BLOCKED — historical
membership/security mapping is not qualified and the annual stock panel is not acquired**.
This completes the authorized free-source feasibility check, not the ML experiment.
The [frozen specification](protocols/cross-asset-ml-discovery.md) is unchanged.
No model, return label, strategy P&L, purchase, registration or order was produced.
Comparison floor remains **223**. All price/quote requests were for January 2, 2025;
no 2026 market prices were requested or read.

## Decision

Use **Alpaca historical SIP as the acquisition route**, subject to a full acquisition
audit. Do not pay for data or switch the experiment to Yahoo/IEX merely because earlier
connector calls failed. Alpaca's [official FAQ](https://docs.alpaca.markets/us/docs/market-data-faq)
allows historical SIP queries without a subscription when the end is at least 15 minutes
old. This was already noted in the project's research guide; today's new evidence is
successful retrieval, not a newly discovered entitlement.

Public membership material is useful but **not an accepted point-in-time security master**.
The evidence-audit and scoped data-quality skills kept access, source correctness and
profitability separate. Ponytail reused the existing downloader and research-history
workflow; no new production pipeline, model dependency or scheduler was added.

## Access actually demonstrated

All times below are UTC on **2025-01-02**, through the connected Alpaca tool.

| Read | Result | Meaning |
|---|---|---|
| Market calendar | 09:30–16:00 US regular session | Calendar endpoint works |
| AAPL IEX, 15:00–15:05, limit 10 | 6 bars | Diagnostic only; not adopted as experiment input |
| AAPL/MSFT/SPY SIP, same window, limit 100 | 18 bars, 6 per symbol | Historical consolidated-feed access demonstrated |
| AAPL/MSFT/SPY SIP, 14:30–20:59, limit 10,000 | MCP -32603 internal error | Transport remains unreliable; cause not established |
| AAPL SIP, 14:30–20:59, limit 1,000 | 390 bars | Full single-symbol session recovered and checked |
| SPY SIP quotes, 15:00:00–15:00:01, limits 100 / 1,000 / 5,000 | 100 / 1,000 / 1,065 quotes | First two requests are capped; final response is below cap |

The calendar hours in the first row are local exchange time, not UTC. All price/quote
requests explicitly supplied start/end and historical `asof`. The successful AAPL
session has exactly the expected contiguous 390 timestamps, no duplicate minute keys,
finite OHLCV/VWAP, positive price bounds and internally consistent OHLC. This does not
certify other symbols, other dates, corporate actions or full-year availability.

The quote results are exact prefixes of the expanded response. The final 1,065 records
include **one crossed quote and 36 locked quotes**, with no nonpositive bid/ask prices.
All are retained. The crossed record at 15:00:00.832640 has bid 590.41 and ask 590.40.
This is an access/quality probe, **not** the protocol's fixed execution-readiness sample
and not evidence that its spread gate passes or fails. A successful download does not
make every quote executable. No spread-based cost estimate or P&L was computed.

Raw successful session/quote responses and the failed session receipt are retained in
`data/free-source-audit-20260918/`. The initial tiny bar/calendar probes remain in the
task transcript. The connector has no explicit adjustment/page-token argument; its
default price basis and historical revisions are still unverified. `asof` is symbol/entity
mapping, not an observation-vintage guarantee. Do not accept capped data as complete.

The existing `intraday_research.market_data` REST downloader already supports explicit
raw SIP and pagination. Its project `.env`/environment credentials are **not configured**;
no credential values were printed or sought elsewhere. Direct REST is an optional more
efficient acquisition route, not a prerequisite for the successful connector probes.

## Public membership audit

### A dated baseline exists

Saved [fja05680/sp500's December 10, 2024 snapshot](https://github.com/fja05680/sp500/blob/090f30b1f689fcae5d7af1d2f3342bcc9dbc4ed2/sp500.csv),
not today's constituents. It contains **503 unique symbols and 500 issuer CIKs**,
with no blank CIKs. GOOG/GOOGL, FOX/FOXA and NWS/NWSA share issuer IDs. Consequently,
CIK alone is not a security-level key and deduplicating to 500 rows would remove valid
share classes. The snapshot's commit is dated 2024-12-10; that is not independently
verified first-public-availability evidence or an official index-provider certification.

S&P's [December 6 announcement](https://press.spglobal.com/2024-12-06-Apollo-Global-Management-and-Workday-Set-to-Join-S-P-500-Others-to-Join-S-P-MidCap-400-and-S-P-SmallCap-600)
adds APO/WDAY and removes QRVO/AMTM effective December 23. Its
[December 18 announcement](https://press.spglobal.com/2024-12-18-Lennox-International-Set-to-Join-S-P-500-and-BILL-Holdings-to-Join-S-P-MidCap-400)
adds LII and removes CTLT on the same date. Applying those changes produces a
**provisional 503-symbol start-of-2025 list**, saved in `verification.json`.
It is not independently certified as a complete baseline and lacks the required
security-level identity/availability mapping. It is not connected to the training runner.

### Change dates are inspectable, but the files cannot be adopted blindly

Saved the [candidate change file at a pinned commit](https://github.com/fja05680/sp500/blob/a2430f2af0c79ddf0748e91de11bdeb1616ab5a7/sp500_changes_since_2019.csv).
It contains 16 dated 2025 change groups. The raw file also contains later membership
metadata; no 2026 row is applied to the provisional universe and it contains no prices.
The [maintainer's provenance notes](https://github.com/fja05680/sp500) describe manual
updates using Wikipedia and searches, and warn that selected-change lists are incomplete.

Seven 2025 groups were cross-checked against primary announcements, with both publication
date and before-open effective date retained in `reviewed-changes.csv`:

| Announcement | Effective | Add | Remove |
|---|---|---|---|
| [March 7](https://www.spglobal.com/spdji/en/documents/indexnews/announcements/20250307-1477251/1477251_march2025rebalance1500.pdf) | March 24 | DASH, TKO, WSM, EXE | BWA, TFX, CE, FMC |
| [May 12](https://press.spglobal.com/2025-05-12-Coinbase-Global-Set-to-Join-S-P-500) | May 19 | COIN | DFS |
| [July 2](https://press.spglobal.com/2025-07-02-Datadog-Set-to-Join-S-P-500) | July 9 | DDOG | JNPR |
| [July 14](https://press.spglobal.com/2025-07-14-The-Trade-Desk-Set-to-Join-S-P-500) | July 18 | TTD | ANSS |
| [July 18](https://press.spglobal.com/2025-07-18-Block-Set-to-Join-S-P-500) | July 23 | XYZ | HES |
| [August 25](https://press.spglobal.com/2025-08-25-Interactive-Brokers-Group-Set-to-Join-S-P-500,-Talen-Energy-to-Join-S-P-MidCap-400-and-Kinetik-Holdings-to-Join-S-P-SmallCap-600) | August 28 | IBKR | WBA |
| [September 5](https://press.spglobal.com/2025-09-05-AppLovin,-Robinhood-Markets-and-Emcor-Group-Set-to-Join-S-P-500-Others-to-Join-S-P-100,-S-P-MidCap-400-and-S-P-SmallCap-600) | September 22 | APP, HOOD, EME | MKTX, CZR, ENPH |

These seven matching groups are not proof of complete 2025 membership coverage. Exact
intraday publication times were not established; do not invent midnight timestamps.

Material findings:

- **High — premature/late membership in an automated source.** The inspected
  [leandroloi dataset](https://github.com/leandroloi/historical_sp500_constituents)
  lists COIN added May 13, removed May 14 and added May 17, versus S&P's effective May 19.
  It also dates the March additions March 25 instead of March 24. These observations
  reject direct use of its scrape-change dates as official effective dates; they do not
  reject a trading hypothesis or all public data.
- **High — ticker transition unresolved in the manually curated source.** The pinned
  fja file records PARA to PSKY on August 8. The
  [issuer's August 7 release](https://ir.paramount.com/news-releases/news-release-details/skydance-media-and-paramount-global-complete-merger-creating)
  says Class B PSKY begins trading that day. That establishes a conflict for ticker
  mapping, not by itself an index-membership effective date. Preserve the original;
  reconcile security succession and index treatment before joining prices.
- **High — identity and completeness unqualified.** Current symbols and issuer CIKs
  cannot alone establish permanent share-class identity, merger continuity, delisted
  symbol history or what was publicly known at each training cutoff. Spin-off additions
  and subsequent replacement/removal dates also require separate treatment; the
  [Solstice/Qnity announcement](https://press.spglobal.com/2025-10-27-Solstice-Advance-Materials-and-Qnity-Electronics-Set-to-Join-S-P-500-Others-to-Join-S-P-SmallCap-600)
  is retained as a reconciliation lead, not an automatic repair of the candidate dates.

## Remaining boundary and next action

The free-data route is **plausible and partially demonstrated**, not a qualified dataset.
Complete the historical membership/security-ID reconciliation (including baseline
completeness, publication evidence, share classes, mergers, spin-offs and symbol
intervals). Preserve removed names. Then acquire the 2025 constituent panel using the
existing tools, with explicit feed/basis and uncapped coverage checks before any labels
or models. Do not silently substitute IEX, current winners, a smaller ETF universe or
zero-filled missing stock returns. No purchase or model training is required for this
next data-preparation work. The frozen protocol still requires separately scoped
implementation/registration/run authorization afterwards.

## Reproduction and verification

Run `./.venv/bin/python data/free-source-audit-20260918/verify.py` from the project root.
It checks the saved source shapes, December membership edits, eight reviewed date groups
(one December 2024 group plus seven in 2025), AAPL coverage/OHLC, quote-cap prefixes and
quality counts, then prints hashes and the provisional symbol list. It does not fetch
data, create a runnable universe, train a model or calculate returns.

Source commits, limits and limitations are in `acquisition.json`; raw copies remain
unchanged. The upstream repository's MIT notice is retained in `SOURCE-LICENSE.txt`;
this is not a legal opinion about upstream index-data redistribution rights.
The frozen protocol SHA-256 remains
`35869cde2c8552f034cf0ce403da2dc5e054a2b0be0e9d30c2ab41fd783bb5b3`.

Verification: the saved-input audit passed; all 11 agent-workflow tests passed; the new
history entry passed schema/source-path validation and is excluded when 2025 is held
out. Lockfile, repository lint/format and whitespace checks passed. The standalone audit
script's formatting was corrected and rechecked. No market-data annual-coverage test,
ML build, training run or execution-readiness pass is claimed by these checks.
