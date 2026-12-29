"""Check 1, part A: rerun round 3b H1 and round 5 P2 development (base and delay) through the
unchanged engines with position logging, confirm the runs reproduce the saved development
summaries, and write the trade logs and engine inputs to runs/audit/c1/."""

import json
from pathlib import Path

import pandas as pd

from intraday_research import stock_events as se
from intraday_research import stock_events3 as s3
from intraday_research import stock_events3b as s3b
from intraday_research import stock_events4 as s4
from intraday_research import stock_events5 as s5
from intraday_research.market_data import write_json
from scripts.audit.engine_log import logged

OUT = Path("runs/audit/c1")
OUT.mkdir(parents=True, exist_ok=True)


def trades(log, days):
    """Pair each entry with its exit; open positions at the end have no exit."""
    open_, rows = {}, []
    for e in log["events"]:
        if e["kind"] == "entry":
            open_[e["security"]] = e
        else:
            a = open_.pop(e["security"])
            rows.append(
                {
                    "security": e["security"],
                    "side": 1 if a["value"] > 0 else -1,
                    "entry_d": a["d"],
                    "entry_day": days[a["d"]],
                    "entry_value": a["value"],
                    "entry_price": a["price"],
                    "entry_equity": a["equity"],
                    "exit_d": e["d"],
                    "exit_day": days[e["d"]],
                    "exit_value": e["value"],
                    "exit_price": e["price"],
                    "why": e["why"],
                }
            )
    for a in open_.values():
        rows.append(
            {
                "security": a["security"],
                "side": 1 if a["value"] > 0 else -1,
                "entry_d": a["d"],
                "entry_day": days[a["d"]],
                "entry_value": a["value"],
                "entry_price": a["price"],
                "entry_equity": a["equity"],
                "exit_d": -1,
                "why": "open",
            }
        )
    return pd.DataFrame(rows)


def save(name, sc, res, log, days, extra=None):
    t = trades(log, days)
    if extra is not None:
        t = extra(t)
    t.to_parquet(OUT / f"{name}-{sc}-trades.parquet", index=False)
    pd.DataFrame(log["marks"], columns=["security", "d", "value"]).to_parquet(
        OUT / f"{name}-{sc}-marks.parquet", index=False
    )
    res.to_parquet(OUT / f"{name}-{sc}-engine.parquet")
    return t


report = {}

# Round 3b H1 (se.simulate, constant slippage)
reg = json.loads(Path(s3b.REGISTRATION).read_text())
study = s3b.Study(reg)
v = "H1-unscheduled-drift"
lo, hi = study.window("development")
days = study.days
i0, i1 = days.index(lo), days.index(hi) + 1
sig = s3b.signals(study, v)
close, open_ = study.px["close"].iloc[:i1], study.px["open"].iloc[:i1]
rule = s3.rules(reg, v)
saved = json.loads(Path("runs/stock-events-round3b/development.json").read_text())[v]
report[v] = {}
for sc in ["base", "delay"]:
    res, log = logged(
        se.simulate, days[:i1], close, open_, sig, rule, sc, "open" if sc == "delay" else "close"
    )
    r = res["return"].iloc[i0:]
    r = r[r.index.str[:4].isin(saved["filing_years_valid"])]
    stat = se.summary(r, study.spy)
    t = save("H1", sc, res, log, days)
    report[v][sc] = {
        "sharpe_now": stat["sharpe"],
        "sharpe_saved": saved["summary"][sc]["sharpe"],
        "total_now": stat["total_return"],
        "total_saved": saved["summary"][sc]["total_return"],
        "trades": len(t),
    }
held = sorted({x for e in log["events"] for x in [e["security"]]})
close[held].to_parquet(OUT / "H1-close.parquet")
open_[held].to_parquet(OUT / "H1-open.parquet")
write_json(OUT / "H1-meta.json", {"days": days[:i1], "i0": i0, "rule": rule})

# Round 5 P2 (s4.simulate, per-stock slippage, delisting)
reg = json.loads(Path(s5.REGISTRATION).read_text())
study = s5.Study(reg)
v = "P2-earnings-drift"
lo, hi = reg["periods"]["development"]
days = study.days
i0, i1 = days.index(lo), days.index(hi) + 1
sig = s5.signals(study, v)
close, open_ = study.px["close"].iloc[:i1], study.px["open"].iloc[:i1]
rule = s4.rules(reg, v)
saved = json.loads(Path("runs/stock-events-round5/development.json").read_text())[v]
report[v] = {}
for sc in ["base", "delay"]:
    slip = s4.slippage(study.h.iloc[:i1], sc, reg["costs"])

    def with_slip(t, slip=slip):
        S = slip.to_numpy()
        col = {c: j for j, c in enumerate(slip.columns)}
        return t.assign(
            entry_slip=[S[d, col[s]] for d, s in zip(t.entry_d, t.security)],
            exit_slip=[
                S[d, col[s]] if d >= 0 else float("nan") for d, s in zip(t.exit_d, t.security)
            ],
        )

    res, log = logged(
        s4.simulate,
        days[:i1],
        close,
        open_,
        sig,
        rule,
        sc,
        "open" if sc == "delay" else "close",
        slip,
        study.last_bar,
    )
    r = res["return"].iloc[i0:]
    r = r[r.index.str[:4].isin(saved["years_kept"])]
    stat = se.summary(r, study.spy)
    t = save("P2", sc, res, log, days, with_slip)
    report[v][sc] = {
        "sharpe_now": stat["sharpe"],
        "sharpe_saved": saved["summary"][sc]["sharpe"],
        "total_now": stat["total_return"],
        "total_saved": saved["summary"][sc]["total_return"],
        "trades": len(t),
        "delisted_exits": int((t.why == "delisted").sum()),
    }
write_json(OUT / "P2-meta.json", {"days": days[:i1], "i0": i0, "rule": rule})
print(json.dumps(report, indent=1))
write_json(OUT / "reproduce.json", report)
