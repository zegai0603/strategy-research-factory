"""Checks 2 and 3 on round 5's universe and account (s4.simulate, unchanged), 2017-2020.

2: a planted look-ahead edge (long the 5 best and short the 5 worst next-20-session returns
each session, P1's weights and hold) must earn a very large return, and shifting it by 1 and
20 sessions must shrink it; random signals must earn about zero and beat about 10 of 20
controls under both control schemes.
3: one-week reversal: each Friday, long the 20 members with the lowest 5-session return and
short the 20 highest, 2.5% each, held 5 sessions, gross and base."""

import json
from pathlib import Path

import numpy as np
import pandas as pd

from intraday_research import stock_events as se
from intraday_research import stock_events3 as s3
from intraday_research import stock_events3b as s3b
from intraday_research import stock_events4 as s4
from intraday_research import stock_events5 as s5
from intraday_research.market_data import write_json

OUT = Path("runs/audit")
reg = json.loads(Path(s5.REGISTRATION).read_text())
study = s5.Study(reg)
days = study.days
lo, hi = reg["periods"]["development"]
i0, i1 = days.index(lo), days.index(hi) + 1
close, open_ = study.px["close"].iloc[:i1], study.px["open"].iloc[:i1]
E = study.elig.to_numpy()
C = study.px["close"].to_numpy()
cols = list(study.elig.columns)
P1 = s4.rules(reg, "P1-unscheduled-drift")


def run(sig, rule=P1, sc="gross"):
    slip = s4.slippage(study.h.iloc[:i1], sc, reg["costs"])
    r = s4.simulate(days[:i1], close, open_, sig, rule, sc, "close", slip, study.last_bar)
    part = r.iloc[i0:]
    ret = part["return"]
    return {
        "total": float((1 + ret).prod() - 1),
        "mean_bp": float(ret.mean() * 1e4),
        "sharpe": se.sharpe(ret),
        "exposure": float(((part.long + part.short) / part.equity).mean()),
    }, ret


def ranked(score, k, d):
    ok = E[d] & np.isfinite(score)
    j = np.flatnonzero(ok)
    if len(j) < 2 * k:
        return []
    order = j[np.argsort(score[j])]
    return [(cols[c], -1, float(abs(score[c]))) for c in order[:k]] + [
        (cols[c], 1, float(abs(score[c]))) for c in order[-k:]
    ]


report = {}

# 2a: planted edge and its stale versions
fwd = np.full_like(C, np.nan)
fwd[:-20] = C[20:] / C[:-20] - 1
cheat = {d: ranked(fwd[d], 5, d) for d in range(i1)}
cheat = {d: v for d, v in cheat.items() if v}
report["planted"] = {}
for shift in [0, 1, 20]:
    sig = {d + shift: v for d, v in cheat.items() if d + shift < i1}
    report["planted"][f"shift_{shift}"] = {sc: run(sig, sc=sc)[0] for sc in ["gross", "base"]}
    print("planted", shift, report["planted"][f"shift_{shift}"], flush=True)

# 2b: random signals, about two a session like P1, and their controls
report["random"] = []
n_elig = E[i0:i1].sum(axis=1).mean()
p = 2.0 / n_elig
for seed in range(5):
    rng = np.random.default_rng(100 + seed)
    sig = {}
    for d in range(i1):
        for c in np.flatnonzero(E[d] & (rng.random(len(cols)) < p)):
            sig.setdefault(d, []).append((cols[c], int(rng.choice([-1, 1])), float(rng.random())))
    stat, ret = run(sig)
    mean = ret.mean()
    beaten = {}
    for name, mover in [
        ("moved_clear", lambda s, g: s3b.moved_clear(s, study.elig, g, 20)),
        ("moved", lambda s, g: s3.moved(s, study.elig, g)),
    ]:
        ctl = [run(mover(sig, np.random.default_rng(k)))[1].mean() for k in range(se.SEEDS)]
        beaten[name] = {
            "beaten": int(sum(mean > c for c in ctl)),
            "control_mean_bp": float(np.mean(ctl) * 1e4),
        }
    row = {
        "seed": seed,
        "signals": sum(len(v) for d, v in sig.items() if d >= i0),
        **stat,
        "controls": beaten,
    }
    report["random"].append(row)
    print("random", row, flush=True)

# 3: one-week reversal on Fridays (the last session of each calendar week)
week = pd.to_datetime(pd.Index(days)).to_period("W-FRI")
fridays = [d for d in range(i1 - 1) if week[d] != week[d + 1]] + [i1 - 1]
past = np.full_like(C, np.nan)
past[5:] = C[5:] / C[:-5] - 1
rev = {}
for d in fridays:
    picks = ranked(-past[d], 20, d)  # lowest past return gets the long side
    if picks:
        rev[d] = picks
# 80 slots so a 4-session holiday week does not block the next Friday's 40 entries
rule = {
    "positions": {"weight": 0.025, "max_positions": 80, "hold_sessions": 5},
    "costs": reg["costs"],
}
report["reversal"] = {sc: run(rev, rule, sc)[0] for sc in ["gross", "base"]}
print("reversal", report["reversal"], flush=True)
write_json(OUT / "c2_c3.json", report)
