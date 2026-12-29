"""Noise-band round 2: the round-1 rule (`noise_band.py`, unchanged) on baskets and with one
added filter at a time, registered in `config/noise_band_round2.json` before any return.

A basket holds one sleeve per member, each sized from the account's equity over the number of
members at the open with the round-1 sizing (2% volatility target, 4x cap per sleeve), so the
book stays within 4x. The variants add one condition each to the round-1 rule: X2 trades a
session only when the previous VIX close is above its median of the last 252; X3 (SPY and QQQ)
takes a new side only when both are beyond their own levels on that side at the check; X4 only
when cumulative volume through the check bar is above its 14-session mean at that minute; X5
longs only above the 200-session average close and shorts only below it. Exits are the
round-1 rule's.

A session counts if at most 5% of its regular minutes have no bar and the first and last are
present. A missing minute carries the previous close with zero volume, and an order due at a
minute without a bar fills at the open of the next minute that has one. Development runs
first; the 2024-2025 window (gate 2) and the sector SPDRs (gate 2b) each run once behind
their own receipt.
"""

import argparse
import json
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from intraday_research import noise_band as nb
from intraday_research import noise_band_quotes as nq
from intraday_research import stock_events as se
from intraday_research.market_data import digest, write_json

REGISTRATION = "config/noise_band_round2.json"
OUT = Path("runs/noise-band-round2")
VARIANTS = ["X1-basket", "X2-basket-high-vol", "X3-index-agreement",
            "X4-basket-volume-confirmed", "X5-basket-trend-aligned"]  # fmt: skip
SCENARIOS = ["gross", "base", "stress", "harsh", "delay"]
MAX_MISSING = 0.05
SMA = 200
VIX_WINDOW = 252


# Data


def sessions_from(bars, sched, max_missing=MAX_MISSING):
    """Regular-session minutes by session for sessions missing at most `max_missing` of their
    minutes, with the first and last present. A missing minute carries the previous close as
    its open, close and VWAP with zero volume; `traded` marks the minutes that had a bar."""
    ts = pd.DatetimeIndex(bars.timestamp).tz_convert(nb.TZ)
    day = np.asarray(ts.strftime("%Y-%m-%d"))
    out = {}
    for d, idx in pd.Series(np.arange(len(bars))).groupby(day):
        if d not in sched.index:
            continue
        open_, n = sched.loc[d, "open"], int(sched.loc[d, "minutes"])
        m = ((ts[idx.to_numpy()] - open_).total_seconds() // 60).astype(int)
        ok = (m >= 0) & (m < n)
        g = bars.iloc[idx.to_numpy()[ok]]
        m = m[ok]
        traded = np.zeros(n, bool)
        traded[m] = True
        if (
            len(set(m)) != len(m)
            or not (traded[0] and traded[-1])
            or (~traded).mean() > max_missing
        ):
            continue
        cols = {k: np.full(n, np.nan) for k in ["open", "close", "vwap"]}
        for k, v in cols.items():
            v[m] = g[k].to_numpy(float)
        close = pd.Series(cols["close"]).ffill().to_numpy()
        cols = {k: np.where(traded, v, close) for k, v in cols.items()}
        volume = np.zeros(n)
        volume[m] = g.volume.to_numpy(float)
        out[d] = {**cols, "volume": volume, "traded": traded}
    return out


def load_sessions(folder, symbol, start, end):
    folder = Path(folder)
    manifest = json.loads((folder / "manifest.json").read_text())
    path = folder / f"{symbol}.parquet"
    if digest(path) != manifest["files"][f"{symbol}.parquet"]:
        raise ValueError(f"{path} does not match its manifest")
    return sessions_from(pd.read_parquet(path), nb.schedule(start, end))


def coverage(folder, symbols, start="2016-01-01", end="2018-12-31"):
    """Share of scheduled sessions that count, per symbol: the basket membership test."""
    n = len(nb.schedule(start, end))
    return {s: round(len(load_sessions(folder, s, start, end)) / n, 4) for s in symbols}


def save_vix(out, start="2014-01-01", end="2025-12-31"):
    """FRED's VIXCLS daily closes, requested only through `end`, saved once with a manifest."""
    out = Path(out)
    if (out / "manifest.json").exists():
        raise ValueError(f"{out} is complete; a new snapshot needs a new folder")
    url = "https://fred.stlouisfed.org/graph/fredgraph.csv"
    params = {"id": "VIXCLS", "cosd": start, "coed": end}
    r = requests.get(url, params=params, timeout=60)
    r.raise_for_status()
    out.mkdir(parents=True, exist_ok=True)
    (out / "VIXCLS.csv").write_bytes(r.content)
    v = read_vix(out / "VIXCLS.csv")
    if v.index.max() > end:
        raise ValueError("FRED returned dates after the requested end")
    write_json(out / "manifest.json", {
        "source": url, "request": params, "rows": len(v), "first": v.index.min(),
        "last": v.index.max(), "retrieved_at": pd.Timestamp.now(tz="UTC").isoformat(),
        "files": {"VIXCLS.csv": digest(out / "VIXCLS.csv")}})  # fmt: skip


def read_vix(path):
    v = pd.read_csv(path)
    v.columns = ["date", "vix"]
    v["vix"] = pd.to_numeric(v.vix, errors="coerce")
    return v.dropna().set_index("date").vix


def high_vix(vix, sessions):
    """{session: whether the last VIX close before it is above the median of the 252 closes
    ending with that one}; False without 252 earlier closes."""
    dates, vals = vix.index.to_numpy(str), vix.to_numpy(float)
    out = {}
    for d in sessions:
        i = int(np.searchsorted(dates, d)) - 1  # the last close dated before the session
        out[d] = bool(i >= VIX_WINDOW - 1 and vals[i] > np.median(vals[i - VIX_WINDOW + 1 : i + 1]))
    return out


# Rule


def extras(days):
    """Per counted session: the mean cumulative volume through each minute over the 14 previous
    counted sessions, and the side of the previous close against the mean of the 200 closes
    before today (NaN without 200 earlier sessions)."""
    dates = sorted(days)
    width = max(len(days[d]["volume"]) for d in dates)
    cum = np.full((len(dates), width), np.nan)
    close = np.array([days[d]["close"][-1] for d in dates])
    for k, d in enumerate(dates):
        v = np.cumsum(days[d]["volume"])
        cum[k, : len(v)] = v
    out = {}
    for k, d in enumerate(dates):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)  # minutes no past session reached
            mean = np.nanmean(cum[k - nb.LOOKBACK : k], axis=0) if k >= nb.LOOKBACK else None
        trend = float(np.sign(close[k - 1] - close[k - SMA : k].mean())) if k >= SMA else np.nan
        out[d] = {"volume_mean": mean, "trend": trend}
    return out


def targets(bars, inp):
    """The round-1 rule's state-free target at every check, {T: -1, 0 or 1}; {} for a session
    it does not trade (no sigma, previous close or volatility)."""
    o, pc, sigma = inp["open"], inp["prev_close"], inp["sigma"]
    if sigma is None or not np.isfinite(pc) or not np.isfinite(inp["vol"]):
        return {}
    pv = np.cumsum(bars["vwap"] * bars["volume"])
    vol = np.cumsum(bars["volume"])
    out = {}
    for t in nb.checks(len(bars["close"])):
        price = bars["close"][t - 1]
        vwap = pv[t - 1] / vol[t - 1] if vol[t - 1] > 0 else price
        upper = max(o, pc) * (1 + sigma[t])
        lower = min(o, pc) * (1 - sigma[t])
        out[t] = 1 if price > max(upper, vwap) else (-1 if price < min(lower, vwap) else 0)
    return out


def changes(raw, allow=None):
    """Position changes from the state-free targets; a new side (an entry or a reversal) is
    taken only if allow(T, side), else the position goes flat. Exits are never blocked."""
    state, out = 0, {}
    for t, new in raw.items():
        if new and new != state and allow is not None and not allow(t, new):
            new = 0
        if new != state:
            out[t] = new
            state = new
    return out


def plan(kind, book, vix=None):
    """{(symbol, session): position changes} for one variant's filter over a book of sleeves."""
    raw = {
        (s, d): targets(sl["days"][d], sl["inp"][d]) for s, sl in book.items() for d in sl["days"]
    }
    out = {}
    for (s, d), r in raw.items():
        if not r or (kind == "high_vix" and not vix.get(d, False)):
            continue
        x, b = book[s]["extra"][d], book[s]["days"][d]
        if kind == "trend" and not np.isfinite(x["trend"]):
            continue
        if kind == "agreement":
            others = [raw.get((o, d), {}) for o in book if o != s]
            allow = lambda t, side, others=others: all(o.get(t) == side for o in others)
        elif kind == "volume":
            cum, mean = np.cumsum(b["volume"]), x["volume_mean"]
            allow = lambda t, side, cum=cum, mean=mean: (
                mean is not None and cum[t - 1] > mean[t - 1]
            )
        elif kind == "trend":
            allow = lambda t, side, trend=x["trend"]: side == trend
        else:
            allow = None
        c = changes(r, allow)
        if c:
            out[(s, d)] = c
    return out


def session_trades(bars, changes_, q, lag=0):
    """Round 1's spells, with each fill moved to the next minute that has a bar; also the
    number of orders moved."""
    spells = nb.session_trades(bars, changes_, q, lag)
    traded = bars["traded"]
    nxt = np.flip(
        np.minimum.accumulate(np.flip(np.where(traded, np.arange(len(traded)), len(traded))))
    )
    moved = {m for a, z, _, _ in spells for m in (a, z) if not traded[m]}
    return [(int(nxt[a]), int(nxt[z]), side, n) for a, z, side, n in spells], len(moved)


def simulate(book, plan_, sc, equity=100_000.0, lag=0, cap=4.0, calendar=None, given=None,
             rule_equity=None):  # fmt: skip
    """Daily returns of one account holding every sleeve of `book`, each sized at the open from
    equity / number of sleeves. With `given` ((symbol, session) -> spells), those spells are
    traded instead (the coin-flip control), resized by equity over the rule's (`rule_equity`)."""
    n = len(book)
    rows, ledger, moved = [], {}, dict.fromkeys(book, 0)
    for d in calendar:
        pnl = costs = turnover = 0.0
        trades = 0
        for s, sl in book.items():
            if d not in sl["days"]:
                continue
            b, x = sl["days"][d], sl["inp"][d]
            if given is not None:
                k = equity / rule_equity[d]
                spells = [
                    (a, z, side, int(np.floor(q * k))) for a, z, side, q in given.get((s, d), [])
                ]
            else:
                c = plan_.get((s, d), {})
                spells, m = session_trades(b, c, nb.shares_for(equity / n, x, cap) if c else 0, lag)
                moved[s] += m
            p, cost = nb.run_day(b, spells, "base" if sc == "delay" else sc, sl["cost"])
            pnl, costs, trades = pnl + p, costs + cost, trades + len(spells)
            turnover += sum(abs(q) * b["open"][m] for m, q in nq.orders(spells).items())
            if spells:
                ledger[(s, d)] = spells
        rows.append({"date": d, "equity_start": equity, "gross_pnl": pnl, "costs": costs,
                     "trades": trades, "exposure": 0.0, "turnover": turnover / equity})  # fmt: skip
        equity += pnl - costs
    out = pd.DataFrame(rows).set_index("date")
    out["return"] = (out.gross_pnl - out.costs) / out.equity_start
    return out, ledger, moved


# Runs


def costs(reg, symbol):
    friction = reg["costs"]["friction_bps_per_side"][symbol]
    return {**reg["costs"]["schedule"], "friction_bps_per_side": {"gross": 0.0, **friction}}


class Study:
    """One variant's book on one market set, from the warm-up through the end of `phase`."""

    def __init__(self, reg, variant, phase):
        d = reg["data"]
        for key, path in d["hashes"].items():
            if digest(path) != d["sha256"][key]:
                raise ValueError(f"{path} does not match the registered hash")
        spec = reg["variants"][variant]
        market = reg["markets"]["new" if phase == "new_markets" else "development"]
        members = spec.get("members") or market["members"]
        self.reg, self.kind = reg, spec["filter"]
        p = reg["periods"]
        end = p[phase][1]
        self.book = {}
        for s in members:
            days = load_sessions(market["minutes"], s, p["warmup_from"], end)
            self.book[s] = {"days": days, "inp": nb.inputs(days, nb.read_dividends(market["dividends"], s)),
                            "extra": extras(days), "cost": costs(reg, s)}  # fmt: skip
        self.calendar = list(nb.schedule(p["warmup_from"], end).index)
        vix = high_vix(read_vix(d["vix"]), self.calendar) if self.kind == "high_vix" else None
        self.plan = plan(self.kind, self.book, vix)
        spy = pd.read_parquet(d["spy_daily"])
        spy.index = spy.timestamp.dt.tz_convert(nb.TZ).dt.date.astype(str)
        self.spy = spy.close.reindex(self.calendar).pct_change()


def window(study, frame, phase):
    lo, hi = study.reg["periods"][phase]
    cal = [d for d in study.calendar if lo <= d <= hi]
    return frame.reindex(cal).fillna({"return": 0.0, "gross_pnl": 0.0, "costs": 0.0, "trades": 0,
                                      "exposure": 0.0, "turnover": 0.0})  # fmt: skip


def stats(study, frame, phase, halves=None):
    s = nb.stats(study, frame, phase, halves)
    s.pop("average_exposure")
    s["turnover_per_day"] = float(frame.turnover.mean())
    return s


def run(study, phase, scenarios, controls=False):
    acct = study.reg["account"]
    out = {"frames": {}}
    for sc in scenarios:
        frame, ledger, moved = simulate(study.book, study.plan, sc, acct["equity"],
                                        2 if sc == "delay" else 0, acct["max_leverage"],
                                        study.calendar)  # fmt: skip
        out["frames"][sc] = window(study, frame, phase)
        if sc == "gross":
            study.ledger, study.rule_equity, out["fills_moved"] = (
                ledger,
                frame.equity_start.to_dict(),
                moved,
            )
    if controls:
        out["controls"] = []
        for seed in range(nb.SEEDS):
            rng = np.random.default_rng(seed)
            given = {k: [(a, z, int(rng.choice([-1, 1])), q) for a, z, _, q in s]
                     for k, s in sorted(study.ledger.items())}  # fmt: skip
            frame, _, _ = simulate(study.book, {}, "gross", acct["equity"], 0, acct["max_leverage"],
                                   study.calendar, given, study.rule_equity)  # fmt: skip
            out["controls"].append(window(study, frame, phase)["return"])
    return out


def development(reg, variants, out):
    results = {}
    for v in variants:
        study = Study(reg, v, "development")
        res = run(study, "development", SCENARIOS, True)
        gross = res["frames"]["gross"]["return"]
        means = [c.mean() for c in res["controls"]]
        beaten = int(sum(gross.mean() > m for m in means))
        summary = {sc: stats(study, f, "development") for sc, f in res["frames"].items()}
        above = summary["stress"]["sharpe"] > summary["stress"]["spy_sharpe"]
        results[v] = {"passes_development": beaten == nb.SEEDS and above, "controls_beaten": beaten,
                      "stress_sharpe_above_spy": above, "gross_mean_bp": gross.mean() * 1e4,
                      "control_mean_bp": [round(m * 1e4, 3) for m in means],
                      "members": list(study.book), "fills_moved": res["fills_moved"],
                      "summary": summary,
                      "yearly": {sc: se.yearly(res["frames"][sc]["return"]) for sc in ["gross", "base"]},
                      "sessions_counted": {s: sum(1 for d in sl["days"] if reg["periods"]["development"][0]
                                                  <= d <= reg["periods"]["development"][1])
                                           for s, sl in study.book.items()}}  # fmt: skip
        print(f"{v}: beats {beaten}/{nb.SEEDS} controls; stress Sharpe {summary['stress']['sharpe']:.2f} "
              f"vs SPY {summary['stress']['spy_sharpe']:.2f}", flush=True)  # fmt: skip
    path = out / "development.json"
    old = json.loads(path.read_text()) if path.exists() else {}
    write_json(path, {**old, **results})
    return results


def gate(reg, variants, out, phase):
    """Gate 2 (`heldout`) or gate 2b (`new_markets`), each run once per variant behind its
    receipt, only for variants that passed development (and, for 2b, have a new-market set)."""
    dev = json.loads((out / "development.json").read_text())
    receipt_path = out / f"{phase}-receipt.json"
    receipt = json.loads(receipt_path.read_text()) if receipt_path.exists() else {}
    halves = [tuple(h) for h in reg["periods"][f"{phase}_halves"]]
    results = {}
    for v in variants:
        if not dev.get(v, {}).get("passes_development"):
            raise ValueError(f"{v} did not pass development; it is not run on {phase}")
        if phase == "new_markets" and reg["variants"][v].get("members"):
            raise ValueError(f"{v} has no new-market basket")
        if v in receipt:
            raise ValueError(f"{v} was already run on {phase} ({receipt[v]})")
        receipt[v] = pd.Timestamp.now(tz="UTC").isoformat()
        write_json(receipt_path, receipt)
        study = Study(reg, v, phase)
        res = run(study, phase, SCENARIOS)
        stress = stats(study, res["frames"]["stress"], phase, halves)
        results[v] = {"members": list(study.book), "fills_moved": res["fills_moved"],
                      "summary": {sc: stats(study, f, phase) for sc, f in res["frames"].items()},
                      "stress": stress, "gates": se.gates(stress, {"gates": {"heldout": reg["gates"]["heldout"]}}),
                      "yearly": {sc: se.yearly(res["frames"][sc]["return"]) for sc in ["gross", "base", "stress"]},
                      "monthly": {sc: nb.monthly(res["frames"][sc]["return"]) for sc in ["gross", "base"]}}  # fmt: skip
    path = out / f"{phase}.json"
    old = json.loads(path.read_text()) if path.exists() else {}
    write_json(path, {**old, **results, "variants_registered": len(VARIANTS)})
    return results


# Costs


def cost_fills(reg, market, symbols, lo, hi, sample, seed):
    """A seeded random sample of `sample` orders per symbol from the round-1 rule (X1's plan)
    between `lo` and `hi`, each sized from a fixed sleeve of equity / members (no returns are
    computed): session, minute, fill time (UTC) and signed shares."""
    m = reg["markets"][market]
    p = reg["periods"]
    opens = nb.schedule(p["warmup_from"], hi)["open"]
    n = len(m["members"])
    rows = []
    for s in symbols:
        days = load_sessions(m["minutes"], s, p["warmup_from"], hi)
        inp = nb.inputs(days, nb.read_dividends(m["dividends"], s))
        for d in sorted(days):
            c = changes(targets(days[d], inp[d])) if lo <= d <= hi else {}
            if not c:
                continue
            spells, _ = session_trades(days[d], c, nb.shares_for(reg["account"]["equity"] / n, inp[d],
                                                                 reg["account"]["max_leverage"]))  # fmt: skip
            rows += [{"symbol": s, "session": d, "minute": t, "shares": q,
                      "time": (opens[d] + pd.Timedelta(minutes=int(t))).tz_convert("UTC")}
                     for t, q in nq.orders(spells).items()]  # fmt: skip
    f = pd.DataFrame(rows)
    rng = np.random.default_rng(seed)
    picked = [g.iloc[np.sort(rng.choice(len(g), min(sample, len(g)), replace=False))]
              for _, g in f.groupby("symbol", sort=True)]  # fmt: skip
    return pd.concat(picked, ignore_index=True)


def download_quotes(reg, out):
    out = Path(out)
    if (out / "manifest.json").exists():
        raise ValueError(f"{out} is complete; a new snapshot needs a new folder")
    out.mkdir(parents=True, exist_ok=True)
    rule = reg["costs"]["measurement"]
    frames = [cost_fills(reg, mk, spec["symbols"], *spec["window"], rule["sample_per_symbol"], rule["seed"])
              for mk, spec in rule["markets"].items()]  # fmt: skip
    f = pd.concat(frames, ignore_index=True)
    f["fill_id"] = np.arange(len(f))
    f.to_parquet(out / "fills.parquet", index=False)
    client, counts = nq.Client(), {}
    for symbol, g in f.groupby("symbol"):
        path = out / f"{symbol}-all.parquet"
        if not path.exists():
            parts = []
            for r in g.itertuples(index=False):
                rows = client.window(symbol, (r.time - pd.Timedelta(seconds=5)).isoformat(),
                                     (r.time + pd.Timedelta(seconds=5)).isoformat())  # fmt: skip
                q = pd.DataFrame(rows, columns=nq.FIELDS).assign(fill_id=r.fill_id)
                parts.append(q.assign(c=q.c.astype(str)))
            pd.concat(parts, ignore_index=True).to_parquet(path, index=False)
            print(f"quotes {symbol}: {len(g)} fills", flush=True)
        counts[symbol] = {"fills": len(g), "quotes": len(pd.read_parquet(path))}
    write_json(out / "manifest.json", {
        "source": "Alpaca /v2/stocks/quotes, feed sip, read-only", "window_seconds": [-5, 5],
        "registration_sha256": digest(REGISTRATION), "fills": len(f), "counts": counts,
        "retrieved_at": pd.Timestamp.now(tz="UTC").isoformat(),
        "files": {p.name: digest(p) for p in sorted(out.glob("*.parquet"))}})  # fmt: skip


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["coverage", "dividends", "vix", "quotes", "measure",
                                            "development", "gate2", "gate2b"])  # fmt: skip
    parser.add_argument("--variants", nargs="+")
    parser.add_argument("--out")
    args = parser.parse_args()
    reg = json.loads(Path(REGISTRATION).read_text())
    if args.command == "coverage":
        for mk, m in reg["markets"].items():
            print(mk, coverage(m["minutes"], m["candidates"]))
        return
    if args.command == "dividends":
        for mk, m in reg["markets"].items():
            if not Path(m["dividends"]).exists():
                nb.save_dividends(Path(m["dividends"]).parent, tuple(m["members"]))
        return
    if args.command == "vix":
        save_vix(Path(reg["data"]["vix"]).parent)
        return
    rule = reg["costs"]["measurement"]
    if args.command == "quotes":
        download_quotes(reg, rule["quotes"])
        return
    if args.command == "measure":
        symbols = [s for spec in rule["markets"].values() for s in spec["symbols"]]
        print(nq.measure(rule["quotes"], rule["result"], symbols, strict=False))
        return
    unknown = set(args.variants or []) - set(VARIANTS)
    if unknown or not args.variants:
        raise ValueError(f"Choose variants from {VARIANTS}")
    out = Path(args.out or OUT)
    out.mkdir(parents=True, exist_ok=True)
    phase = {"development": "development", "gate2": "heldout", "gate2b": "new_markets"}[
        args.command
    ]
    write_json(out / f"{phase}-run.json", {
        "registration_sha256": digest(REGISTRATION), "code_sha256": digest(__file__),
        "round1_code_sha256": digest(nb.__file__), "variants": args.variants,
        "started": pd.Timestamp.now(tz="UTC").isoformat()})  # fmt: skip
    if phase == "development":
        development(reg, args.variants, out)
    else:
        gate(reg, args.variants, out, phase)


if __name__ == "__main__":
    main()
