"""Noise-band intraday momentum (Zarattini, Aziz and Barbon 2024) on SPY and QQQ, as published.

Each session draws a band around the open as wide as the symbol's average absolute move from
the open to that minute over the previous 14 sessions, measured from the higher (upper) or
lower (lower) of the open and the previous close less any dividend going ex today. Every
half hour from 10:00 the last completed minute's close sets the target: long above the
higher of the upper bound and the session VWAP, short below the lower of the lower bound and
the VWAP, flat in between, so the same levels are the entries and the trailing stops (the
paper's stops; reading them state-free is this study's interpretation). Orders fill at the open of the minute that
starts at the check (two minutes later in the delay scenario), and everything is closed at
the open of the final minute. Each day's size targets 2% daily volatility from the last 14
daily returns, capped at 4 times equity, in whole shares fixed for the day; the $100,000
account compounds. A position change is one order for the difference in shares, paying
commission, fees and friction on it, and a day of borrow on any short it covers.

The registration (`config/noise_band.json`) fixes every rule before any return is computed;
development runs first, and a variant reaches the held-out window only if it passed, once,
behind a receipt written before the run. The `dividends` command saves SPY's and QQQ's cash
dividends from Alpaca's corporate actions once, before registration.
"""

import argparse
import json
import warnings
from pathlib import Path

import exchange_calendars as xc
import numpy as np
import pandas as pd
import requests

from intraday_research import stock_events as se
from intraday_research.market_data import digest, get_pages, load_keys, write_json

REGISTRATION = "config/noise_band.json"
COSTS = "config/noise_band_costs.json"
OUT = Path("runs/noise-band")
VARIANTS = ["N1-noise-band-SPY", "N2-noise-band-QQQ"]
TZ = "America/New_York"
LOOKBACK = 14
STEP = 30  # minutes between checks, from the open
SEEDS = 20


# Data


KNOWN_GAPS = {"SPY 2016-03-18": "missing from Alpaca's corporate actions and from its adjusted "
              "SPY bars (Alpaca's SPY dividends start 2016-06-17); not guessed, so that "
              "session's bound uses the unadjusted previous close"}  # fmt: skip


def save_dividends(out, symbols=("SPY", "QQQ"), start="2015-01-01", end="2026-03-31",
                   last_ex="2025-12-31"):  # fmt: skip
    """Cash dividends from Alpaca's corporate actions, one row per symbol and ex-date through
    `last_ex`. The API filters by process (payment) date, so the request runs past `last_ex`
    to reach December dividends paid the next year; later ex-dates are dropped unsaved."""
    out = Path(out)
    if (out / "manifest.json").exists():
        raise ValueError(f"{out} is complete; a new snapshot needs a new folder")
    session = requests.Session()
    session.headers.update(load_keys())
    params = {"symbols": ",".join(symbols), "types": "cash_dividend", "start": start,
              "end": end, "limit": 1000}  # fmt: skip
    rows = [r for page in get_pages(session, "/v1/corporate-actions", params, "corporate_actions")
            for r in page.get("cash_dividends", [])]  # fmt: skip
    raw = pd.DataFrame(rows)
    later = int((raw.ex_date > last_ex).sum())
    raw = raw[raw.ex_date <= last_ex]
    keep = raw.rename(columns={"rate": "cash"})[["symbol", "ex_date", "cash", "special"]]
    keep = keep.assign(cash=keep.cash.astype(float))
    dropped = raw[keep.duplicated(["symbol", "ex_date", "cash"])]
    keep = keep.drop_duplicates(["symbol", "ex_date", "cash"]).sort_values(["symbol", "ex_date"])
    if keep.duplicated(["symbol", "ex_date"]).any():
        raise ValueError("Two different cash amounts share an ex-date")
    out.mkdir(parents=True, exist_ok=True)
    keep.reset_index(drop=True).to_parquet(out / "dividends.parquet", index=False)
    write_json(out / "manifest.json", {
        "source": "Alpaca /v1/corporate-actions, type cash_dividend", "request": params,
        "last_ex_date": last_ex, "records_after_last_ex_dropped": later,
        "records": len(raw), "rows": len(keep), "known_gaps": KNOWN_GAPS,
        "duplicates_dropped": dropped[["symbol", "ex_date", "rate", "id"]].to_dict("records"),
        "by_symbol": keep.groupby("symbol").ex_date.agg(["min", "max", "count"])
        .to_dict(orient="index"),
        "retrieved_at": pd.Timestamp.now(tz="UTC").isoformat(),
        "files": {"dividends.parquet": digest(out / "dividends.parquet")}})  # fmt: skip


def schedule(start, end):
    """Sessions with their regular open (New York) and length in minutes."""
    cal = xc.get_calendar("XNYS", start="2015-01-02")
    s = cal.sessions_in_range(start, end)
    opens = cal.opens[s].dt.tz_convert(TZ)
    closes = cal.closes[s].dt.tz_convert(TZ)
    length = ((closes - opens).dt.total_seconds() // 60).astype(int)
    return pd.DataFrame({"open": opens.to_numpy(), "minutes": length.to_numpy()},
                        index=[str(d.date()) for d in s])  # fmt: skip


def load_sessions(folder, symbol, start, end):
    """Regular-session minute bars by session, as arrays aligned to minutes from the open,
    for sessions with every scheduled regular minute; the file's checksum is verified."""
    folder = Path(folder)
    manifest = json.loads((folder / "manifest.json").read_text())
    path = folder / f"{symbol}.parquet"
    if digest(path) != manifest["files"][f"{symbol}.parquet"]:
        raise ValueError(f"{path} does not match its manifest")
    bars = pd.read_parquet(path)
    return sessions_from(bars, schedule(start, end))


def sessions_from(bars, sched):
    ts = pd.DatetimeIndex(bars.timestamp).tz_convert(TZ)
    day = np.asarray(ts.strftime("%Y-%m-%d"))
    out = {}
    for d, idx in pd.Series(np.arange(len(bars))).groupby(day):
        if d not in sched.index:
            continue
        open_, n = sched.loc[d, "open"], int(sched.loc[d, "minutes"])
        m = ((ts[idx.to_numpy()] - open_).total_seconds() // 60).astype(int)
        ok = (m >= 0) & (m < n)
        if ok.sum() != n or len(set(m[ok])) != n:
            continue
        g = bars.iloc[idx.to_numpy()[ok]]
        order = np.argsort(m[ok])
        out[d] = {k: g[k].to_numpy(float)[order] for k in ["open", "close", "vwap", "volume"]}
    return out


def read_dividends(path, symbol):
    d = pd.read_parquet(path)
    d = d[d.symbol == symbol]
    return dict(zip(d.ex_date, d.cash.astype(float)))


# Rule


def inputs(days, divs):
    """Per counted session: open, previous close less any dividend going ex that day,
    sigma by minute from the 14 previous counted sessions, and the volatility for sizing.
    A session without enough history has sigma or vol of NaN and is not traded."""
    dates = sorted(days)
    width = max(len(days[d]["open"]) for d in dates)
    move = np.full((len(dates), width + 1), np.nan)
    prev = np.full(len(dates), np.nan)
    ret = np.full(len(dates), np.nan)
    for k, d in enumerate(dates):
        b = days[d]
        move[k, 1 : len(b["close"]) + 1] = np.abs(b["close"] / b["open"][0] - 1)
        if k:
            prev[k] = days[dates[k - 1]]["close"][-1] - divs.get(d, 0.0)
            ret[k] = b["close"][-1] / prev[k] - 1
    out = {}
    for k, d in enumerate(dates):
        past = move[k - LOOKBACK : k] if k >= LOOKBACK else None
        # A previous 13:00 close has no late minutes; sigma there averages the sessions that do.
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)  # minutes no past session reached
            sigma = np.nanmean(past, axis=0) if past is not None else None
        r = ret[k - LOOKBACK : k] if k >= LOOKBACK + 1 else None
        out[d] = {"open": days[d]["open"][0], "prev_close": prev[k], "sigma": sigma,
                  "vol": float(np.std(r, ddof=1)) if r is not None else np.nan}  # fmt: skip
    return out


def checks(n):
    """Check minutes from the open: every 30 from 10:00 to the last at least 30 before the close."""
    return list(range(STEP, n - STEP + 1, STEP))


def decide(bars, inp):
    """Targets (-1, 0, 1) set at each check, as {minute from the open: target}. The check
    at minute T uses the close of the bar starting at T - 1 and the VWAP through it."""
    n = len(bars["close"])
    o, pc, sigma = inp["open"], inp["prev_close"], inp["sigma"]
    if sigma is None or not np.isfinite(pc):
        return {}
    pv = np.cumsum(bars["vwap"] * bars["volume"])
    vol = np.cumsum(bars["volume"])
    state, out = 0, {}
    for t in checks(n):
        price = bars["close"][t - 1]
        vwap = pv[t - 1] / vol[t - 1] if vol[t - 1] > 0 else price
        upper = max(o, pc) * (1 + sigma[t])
        lower = min(o, pc) * (1 - sigma[t])
        # State-free: the stops max(upper, VWAP) and min(lower, VWAP) are also the entry levels.
        new = 1 if price > max(upper, vwap) else (-1 if price < min(lower, vwap) else 0)
        if new != state:
            out[t] = new
            state = new
    return out


def shares_for(equity, inp, cap=4.0, target=0.02):
    lev = min(cap, target / inp["vol"]) if inp["vol"] > 0 else cap
    return int(np.floor(equity * lev / inp["open"]))


def order_cost(shares, price, cost, sc, covered=0):
    """Commission, fees and friction on one order of `shares`, and a day of borrow on any
    short shares it covers."""
    if shares == 0:
        return 0.0
    fm = cost["fee_multiple"][sc]
    fees = fm * (max(shares * cost["commission_per_share"], cost["commission_min"])
                 * (1 + cost["commission_tax"]) + shares * cost["other_fees_per_share"])  # fmt: skip
    friction = shares * price * cost["friction_bps_per_side"][sc] / 1e4
    borrow = covered * price * cost["borrow_annual"][sc] / 360
    return fees + friction + borrow


def session_trades(bars, targets, q, lag=0):
    """Position spells (start minute, end minute, side, shares) from the targets, filled at
    the open of minute T + lag, all closed at the open of the final minute."""
    n = len(bars["open"])
    spells, state, start = [], 0, None
    for t in sorted(targets):
        at = min(t + lag, n - 1)
        if state:
            spells.append((start, at, state, q))
        state, start = targets[t], at
    if state:
        spells.append((start, n - 1, state, q))
    return spells


def run_day(bars, spells, sc, cost):
    """P&L, costs and traded shares of one session's spells; adjacent spells that meet at a
    minute (a reversal) are one order for the difference."""
    o = bars["open"]
    pnl = sum(side * q * (o[b] - o[a]) for a, b, side, q in spells)
    held = {}
    for a, b, side, q in spells:
        held[a] = held.get(a, 0) + side * q
        held[b] = held.get(b, 0) - side * q
    pos, costs = 0, 0.0
    for m in sorted(held):
        new = pos + held[m]
        covered = max(0, -pos) - max(0, -new) if pos < 0 else 0
        costs += order_cost(abs(new - pos), o[m], cost, sc, max(covered, 0))
        pos = new
    return pnl, costs


def simulate(days, inp, cost, sc, equity=100_000.0, lag=0, cap=4.0, given=None, rule_equity=None):
    """Daily returns and per-day records for one scenario. With `given` (session -> spells),
    those spells are traded instead of the rule's (the coin-flip control), each resized by
    this account's equity over the rule's (`rule_equity`, session -> equity at the open), so
    the control runs at the rule's leverage on its own equity."""
    rows, ledger = [], {}
    for d in sorted(days):
        b, x = days[d], inp[d]
        if given is not None:
            k = equity / rule_equity[d] if rule_equity is not None else 1.0
            spells = [(a, z, s, int(np.floor(q * k))) for a, z, s, q in given.get(d, [])]
        else:
            targets = decide(b, x) if np.isfinite(x["vol"]) else {}
            spells = session_trades(b, targets, shares_for(equity, x, cap) if targets else 0, lag)
        pnl, costs = run_day(b, spells, sc, cost)
        exposure = sum(q * b["open"][a] * (z - a) for a, z, _, q in spells) / len(b["open"])
        rows.append({"date": d, "equity_start": equity, "gross_pnl": pnl, "costs": costs,
                     "trades": len(spells), "exposure": exposure / equity})  # fmt: skip
        ledger[d] = spells
        equity += pnl - costs
    out = pd.DataFrame(rows).set_index("date")
    out["return"] = (out.gross_pnl - out.costs) / out.equity_start
    return out, ledger


# Runs


class Study:
    """One symbol's counted sessions and rule inputs from the warm-up through the end of
    `phase`, so a development run never reads the held-out window."""

    def __init__(self, reg, symbol, phase):
        d = reg["data"]
        for key, path in d["hashes"].items():
            if digest(path) != d["sha256"][key]:
                raise ValueError(f"{path} does not match the registered hash")
        self.reg, self.symbol = reg, symbol
        p = reg["periods"]
        self.days = load_sessions(d["minutes"], symbol, p["warmup_from"], p[phase][1])
        self.inp = inputs(self.days, read_dividends(d["dividends"], symbol))
        spy = pd.read_parquet(d["spy_daily"])
        spy.index = spy.timestamp.dt.tz_convert(TZ).dt.date.astype(str)
        self.calendar = list(schedule(p["warmup_from"], p[phase][1]).index)
        self.spy = spy.close.reindex(self.calendar).pct_change()


def window(study, frame, phase):
    """Every session of the window, with a zero return where the symbol was not counted."""
    lo, hi = study.reg["periods"][phase]
    cal = [d for d in study.calendar if lo <= d <= hi]
    return frame.reindex(cal).fillna({"return": 0.0, "gross_pnl": 0.0, "costs": 0.0,
                                      "trades": 0, "exposure": 0.0})  # fmt: skip


def stats(study, frame, phase, halves=None):
    r = frame["return"]
    s = se.summary(r, study.spy, halves)
    gross = frame.gross_pnl.sum()
    s.update({"trades_per_day": float(frame.trades.mean()),
              "share_days_traded": float((frame.trades > 0).mean()),
              "average_exposure": float(frame.exposure.mean()),
              "costs_share_of_gross": float(frame.costs.sum() / gross) if gross else None})  # fmt: skip
    return s


def run(study, phase, scenarios, controls=False):
    cost = study.reg["costs"]
    cap = study.reg["account"]["max_leverage"]
    eq = study.reg["account"]["equity"]
    out, frames = {}, {}
    for sc in scenarios:
        lag = 2 if sc == "delay" else 0
        frame, ledger = simulate(study.days, study.inp, cost, "base" if sc == "delay" else sc,
                                 eq, lag, cap)  # fmt: skip
        frames[sc] = window(study, frame, phase)
        if sc == "gross":
            study.ledger, study.rule_equity = ledger, frame.equity_start.to_dict()
    out["frames"] = frames
    if controls:
        out["controls"] = []
        for seed in range(SEEDS):
            rng = np.random.default_rng(seed)
            given = {d: [(a, z, int(rng.choice([-1, 1])), q) for a, z, _, q in s]
                     for d, s in sorted(study.ledger.items())}  # fmt: skip
            frame, _ = simulate(study.days, study.inp, cost, "gross", eq, 0, cap, given,
                                study.rule_equity)  # fmt: skip
            out["controls"].append(window(study, frame, phase)["return"])
    return out


def development(reg, variants, out, name="development.json"):
    results = {}
    for v in variants:
        study = Study(reg, reg["variants"][v]["symbol"], "development")
        res = run(study, "development", ["gross", "base", "stress", "harsh", "delay"], True)
        gross = res["frames"]["gross"]["return"]
        means = [c.mean() for c in res["controls"]]
        beaten = int(sum(gross.mean() > m for m in means))
        results[v] = {"passes_development": beaten == SEEDS, "controls_beaten": beaten,
                      "gross_mean_bp": gross.mean() * 1e4,
                      "control_mean_bp": [round(m * 1e4, 3) for m in means],
                      "control_seeds": list(range(SEEDS)),
                      "summary": {sc: stats(study, f, "development")
                                  for sc, f in res["frames"].items()},
                      "yearly": {sc: se.yearly(res["frames"][sc]["return"])
                                 for sc in ["gross", "base"]},
                      "sessions_counted": sum(1 for d in study.days
                                              if reg["periods"]["development"][0] <= d
                                              <= reg["periods"]["development"][1])}  # fmt: skip
        print(f"{v}: beats {beaten}/{SEEDS} controls; gross {results[v]['gross_mean_bp']:.2f} bp/day",
              flush=True)  # fmt: skip
    path = out / name
    old = json.loads(path.read_text()) if path.exists() else {}
    write_json(path, {**old, **results})
    return results


def monthly(r):
    r = r.dropna()
    return {m: float((1 + g).prod() - 1) for m, g in r.groupby(r.index.str[:7])}


def measured_costs(reg, symbol, rule=COSTS):
    """The registered costs with the friction measured from quotes for `symbol` (the cost
    amendment); used by the held-out run only."""
    friction = json.loads(Path(rule).read_text())["friction_bps_per_side"][symbol]
    if not all(isinstance(friction[k], (int, float)) for k in ["base", "stress", "harsh"]):
        raise ValueError(f"{rule} has no measured friction for {symbol}")
    return {**reg["costs"], "friction_bps_per_side": {"gross": 0.0, **friction}}


def heldout(reg, variants, out, name=None):
    rule = json.loads(Path(COSTS).read_text())
    guard = rule["heldout_guard"].split()[0].rstrip(",")  # the path, before its explanation
    dev = json.loads((out / (name or Path(guard).name)).read_text())
    receipt_path = out / "heldout-receipt.json"
    receipt = json.loads(receipt_path.read_text()) if receipt_path.exists() else {}
    halves = [tuple(h) for h in reg["periods"]["heldout_halves"]]
    results = {}
    for v in variants:
        if not dev.get(v, {}).get("passes_development"):
            raise ValueError(f"{v} did not pass development; it is not run on the held-out window")
        if v in receipt:
            raise ValueError(f"{v} was already run on the held-out window ({receipt[v]})")
        receipt[v] = pd.Timestamp.now(tz="UTC").isoformat()
        write_json(receipt_path, receipt)
        symbol = reg["variants"][v]["symbol"]
        study = Study(reg, symbol, "heldout")
        study.reg = {**reg, "costs": measured_costs(reg, symbol)}
        res = run(study, "heldout", ["gross", "base", "stress", "harsh", "delay"])
        stress = stats(study, res["frames"]["stress"], "heldout", halves)
        results[v] = {"summary": {sc: stats(study, f, "heldout") for sc, f in res["frames"].items()},
                      "stress": stress, "yearly_stress": se.yearly(res["frames"]["stress"]["return"]),
                      "yearly": {sc: se.yearly(res["frames"][sc]["return"]) for sc in ["gross", "base"]},
                      "monthly": {sc: monthly(res["frames"][sc]["return"]) for sc in ["gross", "base"]},
                      "friction_bps_per_side": study.reg["costs"]["friction_bps_per_side"],
                      "gates": se.gates(stress, reg)}  # fmt: skip
    path = out / "heldout.json"
    old = json.loads(path.read_text()) if path.exists() else {}
    write_json(path, {**old, **results, "variants_registered": len(VARIANTS)})
    return results


def series(reg, out):
    """Daily returns behind the saved results, for charts: development (gross, base) and the
    held-out window (gross, base, stress at the measured friction), replayed with the
    registered code and inputs. It writes `series.json` only if every replayed summary
    equals the saved one, and it never reads or writes the held-out receipt."""
    dev = json.loads((out / "development.json").read_text())
    held = json.loads((out / "heldout.json").read_text())
    result = {"development": {}, "heldout": {}, "spy": {}}
    for v, spec in reg["variants"].items():
        for phase, saved, scenarios in [("development", dev, ["gross", "base"]),
                                        ("heldout", held, ["gross", "base", "stress"])]:  # fmt: skip
            study = Study(reg, spec["symbol"], phase)
            if phase == "heldout":
                study.reg = {**reg, "costs": measured_costs(reg, spec["symbol"])}
            frames = run(study, phase, scenarios)["frames"]
            for sc, f in frames.items():
                if stats(study, f, phase) != saved[v]["summary"][sc]:
                    raise ValueError(f"{v} {phase} {sc}: the replay differs from the saved result")
            result[phase][v] = {sc: f["return"].round(10).to_dict() for sc, f in frames.items()}
            lo, hi = reg["periods"][phase]
            result["spy"].update(study.spy.loc[lo:hi].dropna().round(10).to_dict())
    write_json(out / "series.json", result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("phase", choices=["dividends", "development", "heldout", "series"])
    parser.add_argument("--variants", nargs="+")
    parser.add_argument("--out")
    parser.add_argument("--results",
                        help="development results file to write (default development.json) or "
                             "for heldout's guard to read (default the cost amendment's)")  # fmt: skip
    args = parser.parse_args()
    if args.phase == "dividends":
        save_dividends(args.out or "data/noise-band-dividends")
        return
    if args.phase == "series":  # a replay for charts; no receipt is read or written
        series(json.loads(Path(REGISTRATION).read_text()), Path(args.out or OUT))
        return
    unknown = set(args.variants or []) - set(VARIANTS)
    if unknown or not args.variants:
        raise ValueError(f"Choose variants from {VARIANTS}")
    reg = json.loads(Path(REGISTRATION).read_text())
    out = Path(args.out or OUT)
    out.mkdir(parents=True, exist_ok=True)
    run_file = (
        Path(args.results or "development.json").stem + "-run.json"
        if args.phase == "development"
        else "heldout-run.json"
    )
    write_json(out / run_file, {
        "registration_sha256": digest(REGISTRATION), "code_sha256": digest(__file__),
        "round1_code_sha256": digest(se.__file__), "variants": args.variants,
        "started": pd.Timestamp.now(tz="UTC").isoformat()})  # fmt: skip
    if args.phase == "development":
        development(reg, args.variants, out, args.results or "development.json")
    else:
        heldout(reg, args.variants, out, args.results)


if __name__ == "__main__":
    main()
