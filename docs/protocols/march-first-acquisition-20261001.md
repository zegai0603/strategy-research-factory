# March-first acquisition — authorized 1 October 2026

The user accepted the [inventory proposal](../annual-data-plan-20261001.md) with
“proceed”: obtain the 42 planned stock cases ending before April 2025 and the
one explicit raw SIP SPY one-minute case for January–December 2025. Select these
exact cases from `data/annual-coverage-plan-20261001/inventory.json`, with SPY first.
No other price interval, quote acquisition, model, label, P&L or trading is authorized.

Fresh limits for this batch: **700 total HTTP attempts**, **64 MiB added compressed
raw responses**, at least **2.1 seconds between request starts**, below **30 starts
in any rolling minute**. Count failed calls. Stop on transport, HTTP, provenance,
structural, pagination or budget failure and preserve the partial receipt. No
automatic restart or budget/feed change. The old annual acquisition stays stopped.

Use only historical GETs at `https://data.alpaca.markets/v2/stocks/bars`, raw SIP,
`asof=-`, ascending, the exact requested ranges and complete cursor chains. Reuse
the already-authorized Contextual Alpaca credentials in memory only. Do not print
credentials or access account, order, configuration, subscription or paid endpoints.

Keep existing caches, results and the inventory immutable. Freeze source/code hashes
and this authorization before acquisition. Store one gzip copy of each accepted raw
response, with hashes, request/cursor provenance and monotonic timing. Persist the
receipt at start and after each response; keep incomplete chains distinct from
missing observations. No duplicate derived price cache or new dependency is needed.

After acquisition, replay all new pages and reuse the completed earlier stock
chains. Evaluate April's January–February training cohort, its March validation
availability, and May's January–March training cohort separately. Use the existing
observed-only five-minute endpoint masks and historical identities. Each stock
needs 95% observed training features; at least 90% of the frozen 503-member cohort
must survive. Joint masks need SPY and 95% of retained stocks. Do not fit medians,
fill prices, select by returns, substitute members or change thresholds.

Reconcile the explicit raw SPY export against the old regular-session file field
by field, retaining any discrepancy instead of assuming equivalence. Report calendar
coverage, timestamp/OHLCV/VWAP validity and its explicit requested basis. Structural
validity and source-basis provenance do not certify every price, original arrival,
historical revisions, source trade conditions, quotes, borrow, impact or execution.
The constituent-only VWAP exception does not extend to SPY.

Passing removes only the measured training/validation coverage obstacles. April
stock prices and later fold qualification remain outside this batch. The comparison
floor stays 223; the reserved 2026 holdout is not read or released.

Pipeline effect: data qualification only. Membership, features, models, costs,
decision/exit rules and advancement gates stay fixed. The new risk is mixed retrieval
vintages and asynchronous closes; retain provenance and all failures. Rollback means
stop using this batch, not erase past evidence. Verify request/storage limits, negative
boundary tests, cursor/hash replay, full cohort denominators and preservation before
reporting completion.
