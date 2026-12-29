"""Books run by the paper ledger. Each is registered here before its first plan.

A book is a dict: `id`, `decide`, `capital`, `slippage` and `stress_slippage` (a fraction of
price per side), `borrow` (a year, on short value), `allow_short`, `registered` (the date it
was added), `pass_rule` (how it will be judged, written before it starts) and optional
`symbols` it needs besides the S&P 500 members.

`decide(view, market)` returns whole-share targets {symbol: shares}; anything left out is
sold. `view` holds the book's `shares`, `equity`, `cash`, `entries` (signal session of each
holding) and `age` (sessions since that entry). `market` holds `px` (adjusted daily frames
`open`, `high`, `low`, `close`, `volume` by symbol, with today's IEX prices as the last row
in close mode), `members`, `session` and `mode`. A book must not read anything else.

Every book appears on the dashboard with its pass rule, and the count of books is always
shown, so a winner is never picked from the batch after the fact. Rules on the rule
generator's shelf add two books each (`shelf_books`).
"""

import json
from pathlib import Path

import numpy as np

from intraday_research import paper_mix, rule_generator


def decide_stock_rsi2(view, market):
    """`stock_rsi2` exactly as `paper_mix` runs it: exits, then the lowest-RSI dips into free
    10% slots; ETFs left over from the old 50/50 mix are sold."""
    px, members = market["px"], market["members"]
    sig = paper_mix.stock_signals({"close": px["close"]}, members)
    stocks = {s: q for s, q in view["shares"].items() if s not in paper_mix.ETFS}
    age = {s: view["age"][s] for s in stocks}
    target, _, _ = paper_mix.stock_targets(sig, stocks, age, view["equity"])
    return target


def decide_spy_hold(view, market):
    """All equity in SPY from the first close, held; the benchmark every book is shown against."""
    if view["shares"]:
        return dict(view["shares"])
    price = market["px"]["close"]["SPY"].iloc[-1]
    return {"SPY": int(view["equity"] // price)} if np.isfinite(price) else {}


BOOKS = [
    {"id": "stock_rsi2_copy", "decide": decide_stock_rsi2, "capital": 100_000.0,
     "slippage": 0.0002, "stress_slippage": 0.0005, "borrow": 0.005, "allow_short": False,
     "registered": "2026-10-24", "seed": "paper-mix",
     "pass_rule": "A copy of the paper-mix account, seeded from its 23 October 2026 close and "
                  "re-seeded from its 28 October 2026 close after the ledger fix; it counts from "
                  "the reset. It passes when, over 20 sessions, its planned orders match the "
                  "account's plans "
                  "(same symbols and sides) on every session both traded, and its fills are "
                  "within 5 bp of the account's closing-auction fills on average. It checks "
                  "the ledger, not the strategy."},
    {"id": "spy_hold", "decide": decide_spy_hold, "capital": 100_000.0, "slippage": 0.0002,
     "stress_slippage": 0.0005, "borrow": 0.005, "allow_short": False,
     "registered": "2026-10-24", "symbols": ["SPY"],
     "pass_rule": "Benchmark only; it is not judged."},
]  # fmt: skip


def shelf_books(config=rule_generator.CONFIG):
    """Two books for each rule on the rule generator's shelf, the rule and its moved-entry
    control, read from the shelf file in the generator's configured output folder."""
    cfg = json.loads(Path(config).read_text())
    path = Path(cfg["out"]) / "shelf.json"
    rules = json.loads(path.read_text())["rules"] if path.exists() else []
    return [b for entry in rules for b in rule_generator.ledger_pair(entry, cfg)]


BOOKS += shelf_books()


def by_id(book_id):
    for book in BOOKS:
        if book["id"] == book_id:
            return book
    raise ValueError(f"No book {book_id}; registered: {[b['id'] for b in BOOKS]}")
