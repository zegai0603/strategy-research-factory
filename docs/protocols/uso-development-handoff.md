# Next experiment: unchanged USO EIA development screen

Discovery handoff dated 14 September 2026. The subsequent
[completed result](../uso-development-results-20260914.md) fails the economic screen.
The original pre-simulation text is frozen in the study's evidence snapshot.

Test one question: does the existing USO EIA closing-continuation rule retain positive
net economics across calendar 2025 under the existing execution stresses? Keep parameter
30, formation 10:30–10:59, entry decision 15:30 and flatten decision 15:50 New York.
Use only verified Wednesday 10:30 releases, not holiday-shifted releases. Keep the
[pilot's](commodity-pilot.md) missing-observation and shortened-session exclusions.
This remains an adaptation of the paper, not replication of its final-half-hour return.

## Prepare once, then freeze before computing returns

- Assemble all regular-session USO one-minute SIP bars for January–December 2025,
  including non-event days needed for the lagged five-session liquidity selector.
  The archived seven dates are not annual coverage. Retain original bars, capped/failed
  requests and every excluded session. Reuse the reviewed availability policy only
  with independent trade evidence; do not turn unknown gaps into tradable bars.
- Verify the complete actual 2025 EIA calendar against the official archive and holiday
  schedule. Do not infer every Wednesday is a release. Freeze source evidence/checksums.
- Freeze eight two-second SIP quote windows: first eligible full-session release in
  each calendar quarter, at 15:31 and 15:51 ET. Select dates from the verified calendar,
  not returns, trades or successful downloads. Preserve missing/capped requests;
  no replacement dates. Today's access probes are not this readiness sample.
- Create a fresh development policy/environment with the annual data. Carry forward
  the recorded comparison floor of 219, including this blocked nomination; reserve
  the separately registered execution conservatively under the existing convention.
  Neither the software reproduction nor cost scenarios are independent discoveries.

## Existing execution and decision rules

Reuse the $100,000 account, 20% symbol cap, prior-five-session $100m liquidity filter,
integer shares, fees, partial fills and all four scenarios. Keep the USO adverse-fill
floor at 2 bps per side, 4 bps in doubled-cost stress; do not calibrate it downward
after seeing quotes. Use the archived pilot as regression evidence, not another economic
trial. Report the four already-seen eligible pilot events as overlapping development data.

Use the existing [bounded development screen](event-development-screen.md) accounting,
90% session/event coverage, positive base/worst-scenario P&L, quarterly consistency,
concentration, drawdown and multiplicity-adjusted diagnostic gates. The sibling-parameter
condition is inapplicable: there is only one configuration. Report each gate separately,
including sparse-event/statistical limitations; no single discovery score replaces them.
For the fixed quote sample, require positive noncrossed uncapped observations in every
window, with pooled 95th-percentile half-spread no greater than 2 bps and maximum no
greater than 4 bps. Report locked quotes separately. Quotes do not verify impact,
executable depth, historical fees or short availability.

Missing evidence means blocked advancement, not proof of no edge. Economic failure means
do not advance this configuration or tune it opportunistically. Even a pass only supports
separately reviewed broader research. No older-window expansion, 2026 prices, paid data,
orders, futures substitution or overnight holding is part of this handoff.
