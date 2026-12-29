"""Check 5: data spot checks.

a) 10 random member-sessions each from round 5's and round 3b's price panels (seed 7): the
panel's adjusted close against Alpaca's raw close for that day, and the ratio between them
against the one implied by every split and cash dividend between it and the security's last 2025 bar (Alpaca's
corporate actions; a dividend scales earlier prices by 1 - dividend / previous close).
b) 5 round 5 members whose security stops trading before 2026: their last bars, and how
s4.simulate (unchanged, logged) closes a long and a short held through the last bar."""

import json
from pathlib import Path

import numpy as np
import pandas as pd

from intraday_research import stock_events3b as s3b
from intraday_research import stock_events4 as s4
from intraday_research import stock_events5 as s5
from intraday_research.market_data import write_json
from scripts.audit.c1_reconcile import actions, raw_bars
from scripts.audit.engine_log import logged

OUT = Path("runs/audit")


def implied(sym, day, end, asof):
    """Alpaca adjusts as of the download (October 2026), so prices carry 2026 dividends that
    must not be fetched here (2026 is reserved). Compare instead the adjusted / raw ratio on
    `day` with the ratio on `end`, the last 2025 session with both: their quotient is set by
    the splits and dividends between the two dates only."""
    b = raw_bars(sym, "2015-12-01", "2025-12-31", asof)
    a = actions(sym, "2015-12-01", "2026-02-28")  # process dates run past ex-dates
    f, notes = 1.0, 0
    for x in a.itertuples():
        if not (day < x.ex_date <= end):
            continue
        notes += 1
        if x.type in ("forward_splits", "reverse_splits"):
            f /= float(x.old_rate) / float(x.new_rate)
        elif x.type == "cash_dividends":
            prev = b[b.index < x.ex_date].c
            if len(prev):
                f *= 1 - float(x.rate) / prev.iloc[-1]
    return b.c.get(day, np.nan), b.c.get(end, np.nan), f, notes


def spot(study, member, name, symbol_of, asof):
    close = study.px["close"]
    cells = np.argwhere(member.to_numpy() & close.notna().to_numpy())
    rng = np.random.default_rng(7)
    rows = []
    for k in rng.choice(len(cells), 10, replace=False):
        i, j = cells[k]
        day, sec = member.index[i], member.columns[j]
        sym = symbol_of(sec)
        col = close.iloc[:, j].dropna()
        end = col.index[-1]
        adj, adj_end = float(close.iat[i, j]), float(col.iloc[-1])
        raw, raw_end, f, n = implied(sym, day, end, asof)
        rows.append(
            {
                "panel": name,
                "security": sec,
                "symbol": sym,
                "day": day,
                "end": end,
                "adjusted": adj,
                "raw": raw,
                "ratio_day_over_end": (adj / raw) / (adj_end / raw_end),
                "implied": f,
                "actions_between": n,
                "diff_bp": ((adj / raw) / (adj_end / raw_end) / f - 1) * 1e4,
                "cent_rounding_bp": (0.005 / adj + 0.005 / adj_end) * 1e4,
            }
        )
    return rows


def delisted(study, reg):
    """Five members whose last bar is before the last session, entered 10 sessions earlier."""
    days = study.days
    last = study.last_bar
    member = study.member
    cand = [
        c
        for j, c in enumerate(member.columns)
        if last[j] < len(days) - 1
        and member.iloc[max(last[j] - 20, 0) : last[j] + 1, j].any()
        and "2017-01-01" <= days[last[j]] <= "2020-12-31"
    ]
    pick = sorted(np.random.default_rng(8).choice(cand, 5, replace=False))
    rule = {
        "positions": {"weight": 0.05, "max_positions": 20, "hold_sessions": 20},
        "costs": reg["costs"],
    }
    rows = []
    for side in (1, -1):
        sig = {}
        for c in pick:
            j = list(member.columns).index(c)
            sig.setdefault(int(last[j]) - 10, []).append((c, side, 1.0))
        for sc in ["base", "stress"]:
            slip = s4.slippage(study.h, sc, reg["costs"])
            res, log = logged(
                s4.simulate,
                days,
                study.px["close"],
                study.px["open"],
                sig,
                rule,
                sc,
                "close",
                slip,
                last,
            )
            for e in log["events"]:
                if e["kind"] == "exit":
                    j = list(member.columns).index(e["security"])
                    rows.append(
                        {
                            "security": e["security"],
                            "side": side,
                            "scenario": sc,
                            "last_bar": days[last[j]],
                            "exit_session": days[e["d"]],
                            "why": e["why"],
                            "exit_price": e["price"],
                            "last_close": float(study.px["close"].iat[last[j], j]),
                            "haircut_charged": float(res.delisted.iloc[e["d"]]),
                        }
                    )
    bars = {}
    raw = pd.read_parquet(Path(reg["data"]["bars"]) / "bars.parquet")
    for c in pick:
        j = list(member.columns).index(c)
        sym = c.split("#")[0]
        b = raw[(raw.symbol == sym) & (raw.date <= days[last[j]])].tail(3)
        bars[c] = b[["date", "close", "raw_close", "volume"]].to_dict("records")
    return rows, bars


if __name__ == "__main__":
    reg5 = json.loads(Path(s5.REGISTRATION).read_text())
    st5 = s5.Study(reg5)
    rows = spot(st5, st5.member, "round5", lambda s: s.split("#")[0], "-")
    exits, bars = delisted(st5, reg5)
    del st5
    reg3 = json.loads(Path(s3b.REGISTRATION).read_text())
    st3 = s3b.Study(reg3)
    rows += spot(st3, st3.mask, "round3b", lambda s: s, None)
    t = pd.DataFrame(rows)
    t.to_csv(OUT / "c5_spot.csv", index=False)
    print(t.to_string())
    print(pd.DataFrame(exits).to_string())
    print(json.dumps(bars, indent=1, default=str))
    write_json(OUT / "c5_delisted.json", {"exits": exits, "last_bars": bars})
