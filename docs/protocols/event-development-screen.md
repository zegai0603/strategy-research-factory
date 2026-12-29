# Bounded TLT event development screen — 11 September 2026

Register before computing full-year strategy returns. This follows the two preserved
implementation pilots. Reuse the four exact rules in `event-pilot.md` and the unchanged
execution engine. No new parameters, thresholds, strategy families or candidate selection.
This is a 2025 development screen, not independent validation or an extensive backtest.
Older windows and all local 2026 data are outside this registration. Each variant starts
with its own $100,000 account; results cannot be added into a portfolio.

Request January 1–December 31, 2025 from the existing annual five-ETF SIP snapshot.
Retain the strict common complete-session calendar, five-session prior-liquidity selector,
TLT-only pool, 20% target and existing four scenarios. Warmup consumes the first five
complete sessions and is not bypassed for development. Report event losses to warmup,
missing data and eligibility separately; never replace missing dates. Reuse the full
January 8–March 18 window for the runner's four base accounting checks; these overlap
previous pilot evidence and are not extra validation. Run all 16 development scenarios
once, preserving failures. Conservatively reserve four further comparisons: 213 → 217.

The calendar must contain every actual 2025 nominal fixed-rate 20/30-year Treasury auction
including reopenings, and every actual 08:30 ET CPI publication. Verify Treasury API
records against original offering PDFs; preserve the January schedule amendment.
BLS archive embargo timestamps determine publication dates. September CPI was released
October 24; October CPI was not published; November CPI was released December 18.
Do not trade on the superseded October 15 or November 13 CPI schedules, or use the
December CPI release in January 2026. Calendar metadata alone enters signals.

Historical quote review is a separate required readiness gate. Planned representative
sample: first actual auction and first actual CPI release in each calendar quarter,
at the two base entry times and the time exit (auction 13:06, 13:11, 14:01;
CPI 09:46, 10:01, 11:31 ET), two-second SIP quote windows. Dates are chosen by calendar,
not realized signals or returns. Require complete, uncapped, positive noncrossed quotes
in all 24 windows; report half-spread median, 95th percentile and maximum by window.
The 1.6-bp one-way execution floor must cover the pooled 95th-percentile half-spread and
the doubled floor the maximum. This screens the spread assumption only; displayed
quotes do not establish market impact, executable depth, broker fees or borrow availability.

Two initial SIP quote connector requests returned internal errors, and explicit project
credentials are absent. Preserve these failures. The bounded diagnostic screen may run
with the existing cost assumptions, but unavailable quote evidence blocks advancement
regardless of simulated profitability. Do not reduce costs, switch to IEX, or substitute
current spreads. A subsequent quote retrieval must retain the fixed sample and failures.

Before extensive research, require all of the following, reported separately:

- Valid reconciled accounting in every scenario; no overnight position or event mismatch.
- At least 90% post-warmup common-session coverage and 90% event-date coverage per family.
- Positive base and worst-scenario net P&L, both parameter siblings positive in base.
- At least three positive calendar quarters; no quarter above 70% of positive-quarter P&L.
- Five best positive days at most 50% of positive-day P&L; maximum drawdown at most 15%.
- Existing five-session block-bootstrap familywise adjusted p-value at most 0.05,
  with the full 217-comparison floor. Report sparse event counts and dependence limitations.
- Historical quote readiness above; historical short availability remains an additional
  unresolved feasibility condition for the CPI variants.

These are screening conditions, not deployment qualification. Failure means no advancement;
missing evidence is blocked, not a pass. Even passing this retrospective year would need a
separately registered larger historical study. Report all siblings and all outcomes without
retuning. An unchanged-rule extension requires a new registration and a reason independent
of choosing favorable outcomes.
