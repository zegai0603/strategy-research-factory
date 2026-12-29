# SPY overnight-gap development screen — 16 September 2026

Root-task status: **COMPLETE**. The authorized 2025 exploratory screen ran and was
independently reconciled. **This exact configuration does not advance:** all four
scenarios and all four base-case quarters lost money. This does not reject every gap
strategy or SPY as a universe. No result-driven filter, new delay or parameter was selected.

The [prepared protocol](protocols/spy-gap-development-screen.md) is preserved as written.
The separate [authorization addendum](protocols/spy-gap-development-authorization.md)
records permission to use retrospective corporate actions for this one economic screen.
Basis: `retrospective_exploratory_development`, not independent validation or trading readiness.

## Economic result

One unchanged sign-only SPY rule; 09:35 entry decision and 10:00 exit decision.
Each scenario has one continuous $100,000 account with 20% target exposure.
All 250 exchange sessions were complete; the first five were warmup, leaving 245 scored
sessions from January 10 through December 31. All 231 otherwise eligible dates traded;
eight action-related and six shortened-session-related dates were excluded. No missing
context, liquidity failures or zero gaps occurred in scored otherwise eligible dates.
Excluded sessions remain valid no-trade days in daily inference, not omitted observations.

| Scenario | Net P&L | Account return | Fills | Actual entry / final exit, ET |
|---|---:|---:|---:|---|
| Base | −$2,062.01 | −2.06% | 462 | 09:36 / 10:01 |
| Doubled costs and borrow | −$4,158.96 | −4.16% | 462 | 09:36 / 10:01 |
| Three-minute delay | −$1,906.01 | −1.91% | 462 | 09:38 / 10:03 |
| Half liquidity | −$2,062.01 | −2.06% | 462 | 09:36 / 10:01 |

Actual previous-minute volume permitted full fills in every annual scenario, including
half liquidity. Every day ended flat. The saved quantities at reference prices, adding
back modeled impact/fees/borrow, still lost **$170.24** in base; this is a same-fill
attribution, not a separately simulated frictionless strategy. Base modeled adverse-price
impact was $1,278.40 and fees were $613.36. Base borrow is zero by the frozen assumption,
not evidence of free historical borrow. Pilot sanity reproduced −$27.23 and is not annual evidence.

Base quarter P&L: Q1 −$478.75, Q2 −$793.72, Q3 −$513.05, Q4 −$276.49.

| Fixed criterion | Result |
|---|---|
| Accounting, flatness, four valid scenarios | Pass |
| ≥90% scored-session and eligible-gap coverage | Pass: 245/245 and 231/231 |
| Positive base and worst scenario | Fail |
| ≥3 positive quarters | Fail: 0/4 |
| Positive-quarter concentration ≤70% | Not meaningful with no positive quarters; gate fails by existing conservative convention |
| Five best positive days ≤50% of positive-day P&L | Pass: 26.61% |
| Maximum drawdown ≤15% | Pass: base 2.18% |
| Multiplicity-adjusted p ≤0.05 | Fail: 1.0, raw one-sided p 0.9939 |
| Fixed historical quote sample | Fail: three crossed records |
| Historical short availability | Unverified prerequisite, not an economic loss label |

The bootstrap retains all 245 scored days, using the unchanged monthly-stratified,
circular five-session blocks, 9,999 repetitions, seed 20260910 and reserved floor **223**.
This development diagnostic does not undo earlier adaptive research or establish an edge.

## Readiness and limits

The four sample dates were fixed before examining new signals/P&L: January 10, April 1,
July 1 and October 1. All eight two-second quote requests and eight trade requests were
nonempty and uncapped; no dates/windows were replaced. The eight raw endpoint prices
matched condition-eligible trades. This is sampled corroboration, not verification of
every annual price adjustment, arrival time or historical revision.

The eight quote windows contained 7,453 records, including 152 locked and **three crossed**
quotes in January 10's 10:01 ET window. Those records remain in evidence and fail the
noncrossed requirement. Signed pooled quote-update-weighted p95 half-spread was 0.3592 bps;
maximum was 0.5387 bps. Those favorable spread statistics do not override the failed
quality gate or justify lower modeled costs. All 1.2/2.4-bps assumptions stayed fixed.

The expanded action history captures the December 19 ex-date processed in January 2026.
Only corporate-action metadata used 2026 process dates; no local 2026 market prices were
read. The action feed does not establish contemporaneous availability or completeness.
Historical short availability, executable depth, impact and fees remain unverified.
No purchases, orders, overnight holdings or independent-validation claims.

## Implementation and verification

Ponytail kept the change to the existing runner: a narrowly authorized annual scope,
context-only pilot masking, saved annual signals/targets and explicit retrospective labels.
The pure signal, selector and execution engine were unchanged. Month/quarter boundaries
do not reset context, warmup or account balances.

- 82 unit tests passed, including new scope-rejection, lagged-selection causality,
  quarter-boundary context and actual annual-path tests, plus existing missing-context,
  action/observation masks, holidays, DST, shortened sessions and partial-fill tests.
- All 24 preexisting SPY/USO/TLT pilot scenarios reproduced exactly in temporary folders:
  orders, equity, signals, targets, daily results and metrics. Originals remain unchanged.
- Independent audit reconciled 1,848 annual fills plus six pilot-sanity fills without
  calling the strategy, selector or simulator. It rebuilt signals, targets, integer sizing,
  capacity, adverse prices, fees/GST/borrow, realized P&L, cash, equity, daily returns,
  drawdown, bootstrap and gates. Maximum equity discrepancy was $2.04e−10.
- The audit initially encountered an absent optional observation mask and a column-axis
  name mismatch. A separate [compatibility correction](../runs/spy-gap-development-preparation-20260916/audit-amendment.md)
  preserves the original frozen audit and failed attempts. No simulation was changed or rerun.
- Source/data/proposal/history checksums, Ruff lint/format, lockfile and whitespace checks
  passed. No separate build, type-checker, service or database migration is configured.

One newly simulated variant reserves floor 222 → 223, not four independently selected
strategies. The frozen research packet has 14 entries; this result is appended separately
to the maintained history. Original nomination, blocked readiness and pilot artifacts remain.

## Evidence and reproduction

- [Frozen environment](../runs/spy-gap-development-20260916/)
- [Fixed market-readiness evidence](../data/spy-gap-development-readiness-20260916/market-readiness.json)
- [Pre-execution receipt](../runs/spy-gap-development-preparation-20260916/authorized-preparation-receipt.json)
- [Scenario results](../runs/spy-gap-development-20260916/batches/spy-gap-development/2025/scenarios.csv)
- [Per-session decisions and exclusions](../runs/spy-gap-development-20260916/gap-triggers.csv)
- [Independent accounting audit](../runs/spy-gap-development-20260916/accounting-audit.json)
- [Gate review](../runs/spy-gap-development-20260916/screen-review.json)
- [Exact pilot regression receipt](../runs/spy-gap-development-preparation-20260916/regression.json)

Reconcile saved results without rerunning simulations:

```sh
PYTHONPATH=. uv run python -W ignore::DeprecationWarning runs/spy-gap-development-preparation-20260916/review_mask_compat.py
```

The run is deliberately single-use. If current production source later changes, use the
frozen source rather than weakening verification or invoking the consumed registration.
This exact rule is retained as a failed economic screen; further discovery needs a distinct,
evidence-backed question, not tuning prompted by these losses or a blanket family ban.
