# Rule generator — built 28 October 2026

Return to the [README](../README.md).

The generator draws single-stock rules at random from a fixed grammar. It registers each one
before computing any return, screens it on 2017–2020, sends passers once to 2021–2025, and
shelves the ones that pass there for forward testing. No step needs a person to choose a rule.

The code is `intraday_research/rule_generator.py`, the settings `config/rule_generator.json`
and the tests `tests/test_rule_generator.py`. Outputs go to the folder named by `out` in the
config, `runs/generator/`, relative to the checkout the command runs in.

```sh
uv run python -m intraday_research.rule_generator batch    # one batch of 20 rules
uv run python -m intraday_research.rule_generator status   # trials, passes, shelf
uv run python -m intraday_research.rule_generator verify   # check the registry hash chain
```

**2 November 2026: batches are run by hand**, with
`uv run python -m intraday_research.rule_generator batch`. There is no schedule. The weekly
job in the first design was never installed, and its plist has been deleted, for two reasons:

- The data is fixed history, so a batch next week sees what a batch today sees.
- Each batch adds 20 trials, which raises the hurdle for every later rule.

| Trials | Sharpe a year needed to beat luck |
|---:|---:|
| 64 | 1.26 |
| 584 | about 1.65 |
| 1,104 | about 1.75 |

These use batch-0001's spread of Sharpes. Calendar time matters only for the forward test,
and the ledger's own schedule already runs those books.

The first batch ran in a separate worktree before the branch was rebased onto main. Its
registry lines name commit `5a61802` and that commit's module hash. The local tag
`rule-generator-batch-0001` keeps that commit reachable.

## What it reuses

Everything not described here is as in the rounds: point-in-time S&P 500 members, the close
decision, `stock_rsi2` eligibility, the account and costs of
[round 1](protocols/stock-events.md), and round 1's `summary` and Newey-West t. The rule
generator adds only the grammar, the registry, the gates and the shelf.

- **Bars and members**: round 1's snapshot and membership file, checked against their hashes.
- **8-Ks**: [round 3b](protocols/stock-events-round3b.md)'s corrected table and hand map,
  checked against their hashes, with round 3's set of unscheduled items.
- **Short-sale pressure**: [round 2](protocols/stock-events-round2.md)'s p, from FINRA figures
  through the previous session.
- **News**: round 1's article counts, up to 15:40 New York.
- **Control**: round 3's moved entries. Each entry moves to a random session in the same year
  when its ticker is eligible, with the same side. There are 20 seeds, at gross cost.
- **Coverage years**: round 1's rule. A year in which an event source covers less than half
  of its 2021–2025 median share of member-days is left out of that trigger's statistics.
  In this data, every year from 2016 to 2025 meets the bar for news, 8-Ks and FINRA figures.

## Grammar

A rule is one trigger, one context, one universe filter, one side and one holding period.
At a close it buys or shorts every eligible member that meets all three conditions. Each
entry is 5% of equity, with at most 20 open at once, strongest trigger first, and no
re-entry while held. Each position is held for a fixed number of sessions.

| Block | Values |
|---|---|
| Trigger (18) | RSI(2) < 10 or > 90; 1-, 3- or 5-session return z ≤ −2 or ≥ 2; group-relative 3-session z ≤ −2.5 or ≥ 2.5; overnight gap z ≤ −2 or ≥ 2; volume above 2× its 50-session median (filled at the next open); an unscheduled 8-K counted today; a results 8-K (2.02) counted today; short-sale pressure p ≥ 2 or ≤ −2; a news article counted today |
| Context (9) | none; SPY above or below its 200-session average; SPY's session return below −1% or above +1%; breadth (share of eligible members above their 50-session average) below 30% or above 70%; SPY 20-session volatility in the top or bottom third of its last 252 sessions |
| Universe (6) | none; above or below its own 200-session average; 60-session volatility in the top or bottom third of eligible members; 60-session dollar volume in the top half |
| Side (2) | long, short |
| Hold (3) | 5, 10 or 20 sessions |

That made 5,832 possible rules in batch-0001.

**28 October 2026: close-only blocks from batch-0002 on.** ZK chose to have the generator
draw only blocks a ledger book can run, so every rule that reaches the shelf can be
forward-tested.
- **Removed from `config/rule_generator.json`:** the news, unscheduled 8-K, results 8-K and
  short-pressure triggers (both signs), the gap z triggers (both signs), `volume>2x` and the
  `dollar60-top-half` universe. Why each cannot run is under Ledger books.
- **What is left:** 10 triggers × 9 contexts × 5 universes × 2 sides × 3 holds = **2,700**
  possible rules.
- **Mutation and old rules:** mutation draws only from the current grammar. A shelf rule that
  uses a removed block is not mutated. The code still evaluates the removed blocks, so
  batch-0001's registry lines still verify.
- **Trial count:** unchanged. The 44 prior trials and batch-0001's 20 rules still count. The definitions follow the rounds:

- A return z is the sum of n daily log returns over the standard deviation of the 60 sessions
  before them (at least 50), times √n.
- A gap z is the overnight gap over the standard deviation of the 60 gaps before it.
- The group z is round 1's breakaway z: the leave-one-out excess return of a member within its
  stock group, summed over 3 sessions.

Every frame uses only data through the decision session. A test changes all bars, events and
FINRA figures after session t, and checks that no signal at t or before moves. Another test
checks that `entries_at(data, spec, session)` gives the same entries from data cut at that
session as from the full data. A ledger book can call `entries_at` each day.

## Registry

`runs/generator/registry.jsonl` gets one line per rule. Each line holds the canonical spec,
its SHA-256, the git HEAD, the module's SHA-256, the UTC time, the batch id and the SHA-256 of
the previous line. A batch writes all its lines before it loads any data. A spec already in
the registry is never drawn again. `verify` checks the chain, every spec hash and duplicates.

The trial count is **N = prior trials + registry lines**.

**Prior trials: 44.** This is every single-stock rule test this project ran before the
generator:

| Source | Trials | Basis |
|---|---:|---|
| Single-stock rounds 1–7 and 3b | 34 | variant runs (30 distinct rules), as counted in [round 7](protocols/stock-events-round7.md) |
| Stock relationships | 3 | `residual-pca15`, `residual-market`, `pairs-top20` |
| Slow stock factors | 4 | the four variants in `config/stock_factors.json` |
| Strategy catalogue stock dips | 2 | `stock_rsi2` and `stock_ibs` in `stock_dip.py` |
| `stock_rsi2` on 1998–2015 | 1 | the rerun registered on 19 October 2026 |
| **Total** | **44** | |

The brief named rounds 1–3. I also counted rounds 3b and 4–7 because they are single-stock rule
tests too, and I counted variant runs rather than distinct rules. Both choices raise the
hurdle, so the count is conservative.

## Gates

**Development, 2017–2020.** A rule passes only if all of these hold:

- at least 100 entries;
- a gross mean daily return above all 20 moved-entry controls;
- a deflated Sharpe probability of at least 0.95 for the base-cost daily returns, against N trials;
- a Sharpe above 0 at stress cost.

The deflated Sharpe is `factory_selection.deflated_sharpe`. The benchmark is the expected best
of N zero-edge daily Sharpes. The variance it uses is that of the daily base Sharpes of every
rule the generator has screened so far, as the strategy factory uses its own cross-section. It
never falls below 1/(sessions − 1), the variance of one Sharpe estimate.

**Held out, 2021–2025.** This step is automatic for development passers, and runs once per
rule. The receipt, `runs/generator/heldout-receipts.json`, is written before the run. A second
run, or a rule that failed development, is refused. Costs are at stress. A rule passes only if
all of these hold:

- alpha against SPY with a Newey-West (5 lags) t of at least max(2.0, z₁₋₀.₀₅/ₖ), where k is the
  number of rules ever sent to the held-out years, this one included;
- alpha positive in 2021-01-04 to 2023-06-30, and in 2023-07-01 to 2025-12-31;
- a Sharpe of at least 0 at harsh cost.

**Shelf.** `runs/generator/shelf.json` holds held-out passers with their spec, hashes, dates
and forward pass rule. The forward rule needs at least 120 ledger sessions. Then the
Newey-West t of the book's daily return, less its moved-entry control book's, must be at least
max(2.0, z₁₋₀.₀₅/ₘ), where m is the number of shelf rules whose books were ever started. The
shelf holds at most 20 rules. When it is full, `batch` generates nothing and says so.

**Generation.** A batch is 20 rules, seeded from the batch id, so the same id gives the same
batch. When the shelf has rules, half the batch are copies of shelf rules with one block
changed.

## Departures from the brief

These are the smallest changes that kept the design workable with the existing engines.

- **Entries** are signals in the window, as the rounds count them. Some are not filled, for
  example when 20 positions are already open.
- **The group z** exists only for members of the 16 fixed stock groups from 2016–2020, so the
  group triggers never fire for other members. It is computed on membership tickers. A renamed
  company's new ticker starts its own 60-session history.
- **The deflated Sharpe variance** is pooled across batches and has a floor, as described
  under Gates. A run that tests one batch at a time has no full cross-section of its own.
- **The control** is round 3's, as the brief asks, and not round 3b's. Round 3b's keeps each
  moved entry at least one holding period away from its event. Round 3's can land just before
  an event and catch part of its reaction, which makes the control a little harder to beat for
  event triggers.

## Ledger books

A shelf rule is forward-tested as two books in the [paper ledger](paper-ledger.md). The books
use the ledger's own inputs: they plan at 15:42 New York from adjusted bars through the
previous session, plus each stock's latest IEX trade as today's close. They trade whole
shares and fill at the official close.

1. **Shelved.** A held-out passer is added to `shelf.json` with its spec, hash, shelf date
   and forward rule. Its `ledger` field says `ready`, or why it cannot run live.
2. **Registered.** `ledger_books.shelf_books` reads the shelf from the generator's
   configured folder. For each ready rule, `rule_generator.ledger_pair` returns two book
   definitions, appended to `ledger_books.BOOKS`:
   - `gen-<first 12 of the spec hash>`, the rule itself;
   - `gen-<…>-control`, its control.

   Both are registered on the shelf date with the pass rule above, so they appear on the
   dashboard before they start. A book id comes from the spec hash, so an id can never name
   another spec, and a shelf entry whose hash does not match its spec is refused.
3. **Started.** Nothing starts on its own. Start both books at the same close with the
   ledger's `start` command:

   ```sh
   uv run python -m intraday_research.paper_ledger start --book gen-<hash12> --session <YYYY-MM-DD>
   uv run python -m intraday_research.paper_ledger start --book gen-<hash12>-control --session <YYYY-MM-DD>
   ```
4. **Run.** The ledger's scheduled `run` plans and fills both books every session.
5. **Judged.** After 120 sessions, take the Newey-West t of the rule's daily return less the
   control's, and compare it with max(2.0, z₁₋₀.₀₅/ₘ).

**Trading as the backtest did.**
- **Exits.** A holding leaves once its age, in sessions since its entry signal, reaches the hold.
- **Entries.** Today's entries, strongest first, each take whole shares worth 5% of equity,
  while fewer than 20 are held. A stock already held is not entered again.
- **Short rules.** These books may short, and pay the ledger's 0.5% a year borrow.
- **Members.** A book sees today's members only, so for every past row it treats today's
  members as the members. The backtest used each day's members.

**The control, run forward.** Round 3's control moves each entry to a random session of the
same year when its ticker is eligible. A forward book cannot move an entry into the future, so
the control book does this instead:
- Each session it takes the rule's entries from the last 252 sessions of its bar history.
  In practice that is about 70 sessions, because the ledger loads 450 calendar days of bars
  and eligibility needs 240.
- It moves each entry to a random eligible session in that window, with the same side.
- It enters those that land on today.

The seed is `seed_of(spec hash)` together with the session date, so a rerun of a session gives
the same control entries.

**Rules that cannot run as books.** A ledger book sees only adjusted bars, and today's open,
high, low and volume in a 15:42 plan are IEX-only. The ledger requires any book that uses them
to have a backtest built the same way, and these backtests were not. So shelf rules using
these blocks get no books; the shelf records why instead:

| Block | Why it cannot run live |
|---|---|
| `gapz` triggers | they use today's open |
| `volume>2x` | it uses today's volume, and fills at the next open |
| `dollar60-top-half` | it uses today's volume |
| news, 8-K and short-pressure triggers | the ledger gives a book no news, 8-K or FINRA data |

Every other block uses closes only, either members' or SPY's. Running these blocked rules
would mean a change to the ledger engine, which I did not make.

## First batch

`batch-0001` ran on 28 October 2026 (Singapore), at commit `5a61802`. Its 20 rules took N
from 44 to 64. The deflated-Sharpe benchmark was a daily Sharpe of 0.080, or 1.26 a year.

**No rule passed development.** None went to the held-out years, and the shelf is empty.

| Rule (trigger, side, context, universe, hold) | Entries | Controls beaten | Gross bp/day | Base Sharpe | Stress Sharpe | Deflated Sharpe |
|---|---:|---:|---:|---:|---:|---:|
| ret5z ≥ 2, short, SPY day > +1%, none, 5 | 2,226 | 20/20 | 4.61 | 1.01 | 0.93 | 0.280 |
| ret1z ≤ −2, long, breadth > 70%, dollar top half, 20 | 1,279 | 0/20 | 2.51 | 0.64 | 0.61 | 0.107 |
| RSI(2) < 10, long, SPY > 200-day, none, 10 | 44,740 | 15/20 | 4.16 | 0.58 | 0.50 | 0.092 |
| 8-K unscheduled, short, SPY vol bottom, vol60 bottom, 20 | 1,444 | 20/20 | −1.29 | −0.67 | −0.92 | 0.000 |
| short p ≥ 2, long, SPY day > +1%, below 200-day, 10 | 144 | 18/20 | 0.56 | 0.22 | 0.21 | 0.018 |
| short p ≤ −2, long, SPY < 200-day, vol60 top, 20 | 35 | – | 0.23 | 0.14 | 0.13 | 0.011 |
| other 14 rules | 164–28,348 | 0–18/20 | −4.61 to 1.56 | −0.90 to 0.19 | −1.01 to 0.17 | ≤ 0.016 |

- **The closest rule** fades 5-session spikes on strong market days. It beat all 20 controls,
  and its base alpha t was 2.45. But a Sharpe of 1.0 over four years is short of the 1.26 a
  year that the best of 64 zero-edge rules would be expected to reach.
- **The `stock_rsi2`-like rule** (RSI(2) < 10, long, only when SPY is above its 200-day
  average) earned 4.2 bp a day gross. It beat only 15 of 20 controls, and its alpha t was 0.07.
- **Two short 8-K rules beat their controls** while losing money. Shorting at random sessions
  of the same year lost even more in 2017–2020, so beating the control alone is not enough.
  That is why the other three gates exist.
- **One rule had only 35 entries**, so its controls were not run.

The full numbers are in `runs/generator/batch-0001/report.json` and `report.md`.
