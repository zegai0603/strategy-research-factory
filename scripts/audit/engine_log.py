"""Audit helper: run the registered engines unchanged while logging every position event.

`logged(fn, *args)` calls `se.simulate` or `s4.simulate` with `se.Book` swapped for a book
whose value dict records entries, exits and marks. The session index and fill price are read
from the engine's own frames, so the engine code is not copied or edited."""

import sys

from intraday_research import stock_events as se


def _frames():
    f = sys._getframe(2)
    sim = caller = None
    while f is not None:
        if caller is None and f.f_code.co_name in ("trade", "simulate"):
            caller = f
        if f.f_code.co_name == "simulate":
            sim = f
            break
        f = f.f_back
    return sim, caller


class LogDict(dict):
    def __init__(self, log):
        super().__init__()
        self.log = log

    def __setitem__(self, t, v):
        sim, caller = _frames()
        d = sim.f_locals["d"]
        if t in self:
            self.log["marks"].append((t, d, v))
        else:
            loc = caller.f_locals
            px, col = loc["px"], loc["col"]
            self.log["events"].append(
                {
                    "kind": "entry",
                    "security": t,
                    "d": d,
                    "value": v,
                    "price": float(px[col[t]]),
                    "equity": loc["equity"],
                }
            )
            self.log["marks"].append((t, d, v))
        super().__setitem__(t, v)

    def pop(self, t, *default):
        sim, caller = _frames()
        d = sim.f_locals["d"]
        v = super().pop(t, *default)
        if caller.f_code.co_name == "simulate":  # s4's delisting loop
            last = sim.f_locals["last"]
            price, why = float(last[sim.f_locals["col"][t]]), "delisted"
        else:
            loc = caller.f_locals
            price, why = float(loc["px"][loc["col"][t]]), "hold"
        self.log["events"].append(
            {"kind": "exit", "security": t, "d": d, "value": v, "price": price, "why": why}
        )
        return v


def logged(fn, *args, **kwargs):
    log = {"events": [], "marks": []}
    plain = se.Book

    class LogBook(plain):
        def __init__(self):
            super().__init__()
            self.value = LogDict(log)

    se.Book = LogBook
    try:
        out = fn(*args, **kwargs)
    finally:
        se.Book = plain
    return out, log
