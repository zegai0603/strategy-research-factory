# SPY overnight-gap retrospective pilot — 15 September 2026

Root-task status: **COMPLETE** for the user-authorized implementation and three-day
mechanics pilot. No economic screen, qualification, live execution or profitability claim.
The [limited amendment](protocols/spy-gap-retrospective-pilot.md) allows retrospective
corporate-action exclusions only for this pilot. The earlier
[readiness blocker](spy-gap-readiness-results-20260914.md) is preserved, not reclassified
as a point-in-time data pass.

## Outcome

The fixed SPY gap-reversal signal and context-aware pilot path are implemented. The actual
CLI completed `init → discover → register → run` in a fresh environment. January 3, 2025
provided context; only January 6, 7 and 8 traded and counted in each $100,000 account.
One unchanged variant, four execution scenarios, no tuning or date substitutions.

| Scenario | Net P&L | Fills | Entry / final exit, ET |
|---|---:|---:|---|
| Base | −$27.23 | 6 | 09:36 / 10:01 |
| Doubled costs and borrow | −$53.77 | 6 | 09:36 / 10:01 |
| Three-minute delay | +$29.46 | 6 | 09:38 / 10:03 |
| Half liquidity | −$27.23 | 6 | 09:36 / 10:01 |

All three dates traded in every scenario, with one entry and one exit per day. Directions
were short, short, long. January 8's negative gap was only about 0.34 bps; the registered
rule has no magnitude threshold, so it still traded. This is not a reason to add a filter
after observing results. All positions were flat daily. Actual volumes allowed full fills
even with half the capacity; partial-fill behavior was separately exercised synthetically.
The delay result is not evidence to choose a different delay.

## Verification

- 79 unit tests passed, including both signs/zero, prefix and future-data mutation,
  observed masks, excluded/unverified actions, missing adjacent sessions, holidays,
  DST, shortened sessions, latency, partial fills and the real pilot execution path.
- Independent fixed-clock audit reconstructed signals and delayed 20% targets without
  calling the strategy or simulator. All 24 fills reconciled: integer sizing, previous-bar
  capacity and range-based adverse prices, commission/regulatory fees/GST, stress borrow,
  cash, positions, daily P&L, gross limits and daily flatness. Maximum equity discrepancy
  was $0.0000000000291 (floating-point rounding).
- Four older USO and sixteen older TLT scenario outputs were reproduced in temporary
  folders. Orders, equity, signals, targets, daily results and metrics were identical;
  original artifacts were not changed.
- Repository Ruff lint/format, experiment-script lint/format, lockfile and whitespace checks
  passed. Existing NumPy/calendar deprecation warnings are non-fatal. No separate build,
  type-checker, service or database migration is configured for this Python repository.

No failed or missing pilot scenarios. Frozen source/data/proposal/history hashes and the
receipt chain verified. Reservation floor advances 221 → 222; one newly simulated variant,
not four independently selected strategies. The frozen packet retains 13 history entries;
the maintained inventory adds this result separately.

## Evidence and reproduction

- [Frozen environment and source snapshot](../runs/spy-gap-pilot-20260915/)
- [Pilot report](../runs/spy-gap-pilot-20260915/batches/spy-gap-retrospective-pilot/report.html)
- [All scenario metrics](../runs/spy-gap-pilot-20260915/batches/spy-gap-retrospective-pilot/scenarios.csv)
- [Independent accounting audit](../runs/spy-gap-pilot-20260915/accounting-audit.json)
- [Older-pilot regression evidence](../runs/spy-gap-pilot-preparation-20260915/regression.json)
- [Preparation and audit scripts](../runs/spy-gap-pilot-preparation-20260915/)

Recheck the saved result without simulating again, from the project root:

```sh
PYTHONPATH=. uv run python runs/spy-gap-pilot-preparation-20260915/audit.py
```

Do not rerun the consumed registration or the original blocked nomination. A reproduction
requires a fresh output directory and the same frozen source, policy and data. Older
environments require their original source snapshots; the current workflow deliberately
rejects source drift.

## Limits and handoff

The data slice retains the original prices. Raw units were corroborated at eight sampled
open/close endpoints; all 1,560 context/pilot minute bars were present. Retrospective action
history returned no action on these dates, but historical announcement availability and
revision completeness remain unverified. The replay does not resolve those limitations.
Sampled quotes do not prove executable depth, impact, historical short availability or fees.
The simulator still uses the previously frozen cost assumptions.

Three already-seen development dates cannot establish an edge. The pilot bypasses the
five-session liquidity-selector warmup. No full-year screen or local 2026 market-price
access occurred, and no data was purchased or orders submitted. Any economic screen needs
separate authorization, a frozen evaluation protocol and a decision on its unresolved data
requirements; this amendment must not silently carry into it.

Ponytail kept the implementation to one fixed signal and narrow pilot-policy guard, reusing
the existing execution engine and dependencies. No RL/ML scheduler or new execution layer
was introduced.
