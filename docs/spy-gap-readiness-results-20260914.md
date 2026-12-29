# SPY gap pilot readiness — 14 September 2026

Root-task status: **BLOCKED — incomplete**. The requested outcome is the fixed
SPY signal implementation and January 6–8 mechanics pilot, after the readiness checks
in the [unchanged handoff](protocols/spy-gap-reversal-handoff.md). No strategy code was
changed and no pilot or economic simulation was run in this follow-through.

## Evidence obtained

Eight preselected two-second SIP trade windows cover the first open and final-minute
close of January 3, 6, 7 and 8, 2025. All responses were below their 10,000-record caps:
6,297 records in total. Applying the provider's tape-B minute-price
[condition rules](https://docs.alpaca.markets/us/docs/market-data-faq#how-are-bars-aggregated),
all eight endpoint prices match the archived SPY bars exactly. Official-open, odd-lot,
derivatively priced and contingent conditions are not treated as eligible prices.
Endpoint-inclusive records are retained, but the following minute is excluded.

All four sessions contain 390 bars; the original file matches its manifest hash.
These checks corroborate raw price units at the sampled endpoints, not every bar's
adjustment basis or historical revision/arrival timing. The original manifest is unchanged.

The expanded all-types corporate-action query spans process dates January 2024 through
December 2025. It returned eight cash dividends and no other actions. No returned ex-date
falls in January 3–8. This is retrospective evidence only: the response supplies neither
announcement timestamps nor an as-of revision history. The provider
[documents processing delays and no creation-time guarantee](https://docs.alpaca.markets/us/reference/corporateactions-1).
An uncapped response alone is not independent proof of completeness.

The pre-pilot January 2024 SPY
[prospectus](https://www.sec.gov/Archives/edgar/data/884394/000119312524016958/d109104d497.htm),
pages 10 and 74–76, describes ordinary distributions but also permits special payments,
changed ex-dates and additional year-end distributions. It cannot establish that no
exception was known before these particular January decisions. Later publications or
today's rolling issuer calendar cannot substitute for contemporaneous evidence.

## Exact blocker and decision required

The protocol requires verified corporate-action information available by each decision
and skips unverified sessions. That condition is not established for any of the fixed
pilot dates. Labelling all three sessions verified would weaken the protocol; labelling
an all-skipped run a successful execution pilot would not test the requested mechanics.

To resume under the current protocol, supply an archived, dated issuer/exchange/broker
action record with coverage and availability sufficient to establish status before each
09:35 ET decision. No paid data acquisition has been authorized.

Alternatively, explicitly authorize a **mechanics-only retrospective replay**, using
the saved action history while retaining the point-in-time limitation. This is a proposed
protocol amendment, not an executed change. It would test software and accounting only,
not causal economic validity, and would not clear this data gate for a development screen.
The fixed dates, signal, costs, four scenarios and untouched 2026 holdout would remain.

Remaining work after that decision: implement/test the signal and context-aware pilot
path, freeze a fresh registration carrying comparison floor 221, run all four scenarios,
and independently reconcile the results. The original blocked nomination is unchanged;
there is no new registration, its execution marker remains absent, and the floor is 221.

## Reproduction and verification

- [Saved raw evidence](../data/spy-gap-pilot-20260914/)
- [Runnable checks](../runs/spy-gap-pilot-preparation-20260914/verify_readiness.py)
- [Checks, hashes, endpoint matches and explicit blocked status](../runs/spy-gap-pilot-preparation-20260914/readiness.json)

From the project root:

```sh
PYTHONPATH=. uv run python runs/spy-gap-pilot-preparation-20260914/verify_readiness.py
```

Evidence checks pass; readiness does not. The first invocation without `PYTHONPATH=.`
failed to import the package, then passed with the documented invocation. Existing
NumPy/calendar deprecation warnings are non-fatal. No purchases, orders, local 2026
market-price access, or changes to the old bar snapshot were made.

All 72 existing unit tests passed, as did repository Ruff lint/format, standalone
verifier lint, lockfile consistency and `git diff --check`. These are regression and
evidence checks, not tests of an implemented gap signal or a completed pilot.

Ponytail kept the checks experiment-scoped and reused the loader and hash utilities;
no simulator, dependency or workflow abstraction was added while the prerequisite is blocked.
