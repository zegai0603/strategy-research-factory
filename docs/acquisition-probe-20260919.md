# Acquisition edge cases and storage cleanup — 19 September 2026

Task status: **COMPLETE — independent final verdict: VALIDATED**.
The bounded acquisition diagnostic and cleanup have run. The annual stock dataset and
ML experiment remain **BLOCKED**, not rejected on profitability. The
[frozen method](protocols/cross-asset-ml-discovery.md) is unchanged; comparison floor 223.
No new strategy evaluation, label, model, purchase or order was produced, and no 2026
market-price dataset was requested or inspected. Existing unit tests use their fixtures;
their accounting checks are not a new economic comparison.

## Acquisition result

The fixed cases were selected for identity/transport coverage, not returns. The saved
`data/acquisition-probe-20260919/plan.json` predates the requests. All original windows
are 15:00–15:29 UTC, one-minute SIP, ascending, with explicit historical `asof` and
limit 100 except the deliberately capped five-symbol request (limit 10).

| Case | Date | Result |
|---|---|---|
| Ordinary AAPL | January 2, 2025 | 30/30 minute slots |
| Removed name DFS | January 2, 2025 | 24/30; six unresolved gaps, retained |
| Separate share classes GOOG and GOOGL | January 2, 2025 | 30/30 each; distinct observations |
| Punctuated class symbol BRK.B | January 2, 2025 | 30/30 using the dot symbol |
| FI before rename | November 10, 2025 | 30/30 |
| FISV mapped back, `asof=2025-11-11` | November 10, 2025 | Same 30 FI bars, except symbol label |
| FISV after rename | November 11, 2025 | 30/30 |
| FISV before rename, mapping disabled (`asof=-`) | November 10, 2025 | Empty; preserved as the identity negative control |
| AAPL/DFS/GOOG/GOOGL/BRK.B batch, limit 10 | January 2, 2025 | Only 10 AAPL bars; other symbols empty |

The last row exactly matches the first ten bars of the independent AAPL read. Separate
requests recover observations for every requested symbol. **Never interpret an empty
symbol in a capped multi-symbol response as unavailable history.** Alpaca documents a
global, not per-symbol, limit and warns that even responses below the limit can have
more pages. This connector exposes no cursor or explicit adjustment argument, so this
probe does not establish complete pagination or independently verified raw prices.
[Official bar API](https://docs.alpaca.markets/us/reference/stockbars).

DFS is deliberately kept: its later index removal is confirmed by
[S&P's May 12 announcement, effective May 19](https://press.spglobal.com/2025-05-12-Coinbase-Global-Set-to-Join-S-P-500).
Missing minutes are 15:05, 15:09, 15:10, 15:11, 15:16 and 15:22 UTC. Two documented
mechanical follow-ups stayed inside the original window: six equal-start/end requests
returned MCP -32603 errors; six nonzero 59-second requests returned empty successfully.
All 12 receipts are retained, with plans written before each group. The cause of the
equal-bound errors is not established. Empty narrower reads do not distinguish
trade-eligibility rules, true no-bar minutes or provider coverage defects. Do not fill
these gaps, exclude DFS from membership, or infer that its trading strategy failed.
The observed 80% bar-slot coverage is not the frozen 95% *training-feature* gate.

[Nasdaq's November 3 notice](https://nasdaqtrader.com/TraderNews.aspx?id=DTN2025-32)
maps FI to FISV for November 11 and records the same security identifier on both sides.
The observed relabeling agrees with that notice. It supports this one symbol transition,
not a complete historical security master. Explicit symbol intervals and security-level
IDs remain necessary; issuer IDs must not collapse Alphabet's two share classes.
Using a later `asof` here diagnoses entity mapping only; it is not a causal-universe
selection rule or proof of historical information availability.

All 244 returned bars (including repeated/capped observations) passed UTC minute alignment,
session bounds, per-response key uniqueness, finite positive price/VWAP, OHLC consistency,
and nonnegative volume/trade-count checks. Original successful and failed connector
payloads, caller/provider request metadata, retrieval times and hashes are saved locally.
The exact-grid checks explicitly report rather than conceal missing bars. Normalization
and temporary Parquet round trips reused the existing implementation without saving a
second normalized copy. No labels or returns are calculated by the audit script.

## What this permits

The free SIP route remains plausible for ordinary, renamed, removed and dual-class
stocks. **Do not launch bulk annual acquisition or ML yet.** Complete historical
membership/security mapping and resolve acquisition semantics (raw basis, paging and
missing-bar classification) before accepting training inputs. Existing project REST
credentials are still absent; the working connector is not evidence of a paid-data
requirement. Its inaccessible cursors and adjustment setting are specific limitations,
not grounds to switch silently to Yahoo/IEX or today's winners.

The present ETF `load_sessions` helper drops a shared session for any symbol gap. Do
not apply that rule unmodified to the future stock-predictor panel: it differs from the
frozen training-only missingness policy. No production loader or scientific rule was
changed in this task. Research history records these as data findings, not failed ideas.

## Storage result and recovery

Removed **10,794 byte-identical copies**, totaling **1,038,139,392 allocated bytes**,
only under these old private verification workspaces' `data/` and `runs/` subdirectories:

- `.codex/readable-layout/workspace/`
- `.codex/readable-layout/workspace-final/`
- `.codex/readable-layout/workspace-validated/`

Also removed the current package/test Python caches and Ruff cache (2,768,896 allocated
bytes); these regenerate. No virtual environment, original dataset, canonical run,
frozen protocol, dirty source edit or unique research result was deleted. In particular,
the 30 nonidentical scratch-run files and historical source versions were retained.
All **4,805 retained workspace files** match their hashes. Before the new study/history
notes were appended, all **6,192 protected files** matched the pre-cleanup manifest.
The notes' before/after receipts separately identify those two intentional updates.

Project allocation measured by `du -k` fell from approximately **2.67 GiB to 1.71 GiB**
(about **36%**), including the small new audit evidence. These are directory allocation
measurements, not a guarantee about immediate filesystem free-space accounting or APFS
snapshots. The active environment is kept because removing it would break normal use.

The deleted copies were not moved to Trash. They can be reconstructed from the retained
canonical files while the recorded hashes still match. Old private replay helpers need
those copies restored before use; the normal project CLI does not depend on them.
The manifest and guarded recovery command are in
`.codex/acquisition-storage-20260919/README.md`. Recovery was exercised on disposable
fixtures, including refusal to overwrite existing targets or accept changed originals.

To avoid repeating this growth, new verification uses temporary directories for disposable
outputs, retains compact checksums/logs, and does not clone all saved data/runs by default.
No automatic deletion policy or background job was installed.

## Verification

- `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python data/acquisition-probe-20260919/verify.py`
  reproduces all saved-input checks and validates input hashes; no network or P&L.
- The actual normalize → Parquet → read → validate preparation path passes. Empty,
  duplicate and invalid-OHLC inputs are rejected; they are never promoted to usable data.
- Canonical `backtest validate --data data/sample` still reports three complete sessions
  and the known January 4, 2024 GLD missing minute; this is a mechanics fixture only.
- All 82 existing unit tests passed; existing NumPy/calendar deprecation warnings remain.
- Cleanup checks compare all removed copies with retained canonical hashes, all unique
  scratch evidence, and the protected pre-task files. Synthetic recovery/guard tests pass.
- Lockfile, lint, format and whitespace checks pass; no separate build, type-check or
  migration command is configured. No financial decision/calculation code changed.

Ponytail kept the change to existing preparation helpers and small audit artifacts.
The cleanup review prevented deletion of unique historical copies; scoped data-quality
checks kept observed gaps separate from assumptions about their cause or profitability.
Independent final validation reproduced the acquisition and cleanup checks, all 82 tests,
canonical readiness, hash preservation, recovery guards, lockfile, lint and formatting.
The final measured net reduction is approximately 987 MiB (36%). Full-year availability, complete identities,
raw-price adjustments, paging and historical revision/arrival fidelity are not certified.
