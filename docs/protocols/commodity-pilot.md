# USO EIA initial pilot — 13 September 2026

Freeze one new configuration before retrieving pilot prices: on a verified Wednesday 10:30
EIA petroleum inventory release day, measure USO's return from the release-minute open through the last
completed close of the following 30 minutes. At 15:30 New York, follow its sign; a zero
return means no trade. No magnitude threshold, volatility filter or tuning. Hold until the
existing 15:50 liquidation decision; the engine applies one/three-minute latency and
prior-minute liquidity limits. Skip shortened sessions rather than moving the closing window.

This adapts Wen et al. (2023), DOI 10.5547/01956574.44.4.zwen, whose USO evidence links
the third half-hour on EIA days to the final half-hour. It is not an exact replication:
we use minute-bar opens/closes, next-open delayed fills, and flatten before the final ten
minutes. As in the paper, holiday-shifted releases are excluded. The source's published
returns are not assumed attainable.

Use the first three eligible 2025 Wednesday releases (January 8, 15 and 29 at 10:30),
plus March 12 at 10:30 for DST coverage. January 2 at 11:00 and January 23 at 12:00 are
excluded-event controls; January 3 is a non-event control. These seven dates are selected
before price inspection. Inspection of the paper's section 2.2 established the holiday
exclusion before acquisition; the initial prose draft was corrected to match that restriction.
Keep missing/no-trade outcomes; no substitute dates. Official EIA schedule and archive
provide calendar evidence. No inventory surprises, surveys or revised values enter signals.

Discovery uses all October 2019 regular-session USO minutes and the existing $100m median
daily dollar-volume / 15-complete-session thresholds. A separate USO-only snapshot/calendar
does not alter prior five-ETF studies. All 23 discovery dates will be requested, regardless
of returns. Daily bars already retrieved are preliminary capacity evidence only.

Reuse the existing $100,000 account, 20% symbol cap, integer shares, fees, partial fills,
daily flattening and four scenarios. Set USO's adverse-fill floor to 2 bps per side, doubled
to 4 bps in stress, plus the existing maximum with 10% of prior-minute range. This is an
unverified conservative modeling assumption, not a measured spread or calibrated cost.
No selector warmup for the pilot. Reserve one additional comparison: floor 217 → 218.

Acceptance requires all seven fixed sessions available; every scenario must execute an entry
and exit, reconcile cash/positions/equity, trade only on verified events and flatten daily.
Synthetic checks cover long/short, zero return, missing observations, non-events, shortened
sessions, DST, holiday timing and future-data perturbation. Report P&L for accounting only.
Pilot success permits designing a bounded development screen; it does not establish alpha.

Run the documented init → discover → register → run flow in a fresh environment, with
the new policy and source/evidence hashes frozen first. Preserve all historical runs and
their archived source versions; current implementation changes must not amend old hashes.
No 2026 local prices, paid data, orders or overnight positions are authorized by this pilot.

## Pre-simulation data amendment

The completed initial downloads have 225 missing minutes, only two strictly complete
discovery sessions and no strictly complete pilot session. Preserve that failed readiness
result. Two independent trade probes found odd-lot-only activity. Before any strategy P&L,
audit all 225 fixed missing intervals with uncapped SIP trade requests. Reuse the existing
`context_catalogue.apply_availability` treatment only for independently verified odd-lot-only
minutes: session-local valuation marks, zero usable bar volume, observed/tradable false,
no fills at unavailable current or preceding minutes. Unknown gaps still exclude sessions.
Empty, capped, invalid or mixed-condition trade samples do not resolve a gap. No window
substitutions. The original source bars remain untouched.

For this separate amended pilot, require at least 15 resolved discovery sessions and all
seven resolved pilot sessions. Record both strict and resolved coverage, plus the change in
data treatment. A missing formation observation suppresses the signal. This amendment
changes data handling before simulation, not the signal, dates, costs or one-variant budget.

### Source-supported extension before simulation

The first gap audit resolved 113 odd-lot intervals, leaving 107 empty intervals and five
with other conditions; retain its BLOCKED result. Alpaca's published tape-AB rules identify
I, B, V and 7 as excluding both OHLC updates; no-trade intervals also emit no bar.
Extend the separate availability snapshot to classify uncapped successful zero-trade
responses as `no_trades`, and intervals whose every valid tape-B trade carries I/B/V/7 as
`price_ineligible`. Reject any regular/unsupported trade or invalid/capped response. Do not
put those trades' prices or volumes into bars. Require an observed session opening and
retain the same no-signal/no-fill treatment. This source-supported extension is frozen
before registration and P&L; earlier strict and odd-lot-only outcomes are retained.
