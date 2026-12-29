"""Measured trading costs for the noise-band rule (`config/noise_band_costs.json`).

`fills` lists every order the rule places in development on the base-scenario equity path.
`download` fetches Alpaca's historical SIP quotes from 5 seconds before to 5 seconds after
each fill, read-only, under 200 requests a minute, and saves them by symbol and year with a
manifest. Nothing after 31 May 2024 is requested. `measure` prices each fill against the
last valid quote at or before its time (else the first after): a buy takes the size shown
at the ask and each further block of that size one cent higher, a sell the mirror image at
the bid, and the cost is the distance of the average price from the mid in bp. Alpaca's SIP
quotes are NBBO updates (one exchange shown per side), so they are used as delivered.
"""

import argparse
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from intraday_research import noise_band as nb
from intraday_research.market_data import digest, load_keys, write_json

RULE = "config/noise_band_costs.json"
OUT = Path("data/noise-band-quotes-2016-2024")
SYMBOLS = {"N1-noise-band-SPY": "SPY", "N2-noise-band-QQQ": "QQQ"}
FIELDS = ["t", "bp", "ap", "bs", "as", "bx", "ax", "c", "z"]
LOT = 100  # Alpaca's quote sizes are round lots before November 2025
TICK = 0.01
MAX_MISSING = 0.05


# Fills


def orders(spells):
    """{minute: signed shares} for one session: the net change in position at each minute."""
    held = {}
    for a, z, side, q in spells:
        held[a] = held.get(a, 0) + side * q
        held[z] = held.get(z, 0) - side * q
    return {m: n for m, n in sorted(held.items()) if n}


def fills(reg, symbol):
    """Every development order on the base-scenario equity path: session, minute, fill time
    (UTC, the open of that minute) and signed shares."""
    study = nb.Study(reg, symbol, "development")
    acct = reg["account"]
    _, ledger = nb.simulate(study.days, study.inp, reg["costs"], "base", acct["equity"], 0,
                            acct["max_leverage"])  # fmt: skip
    lo, hi = reg["periods"]["development"]
    opens = nb.schedule(lo, hi)["open"]
    rows = [{"symbol": symbol, "session": d, "minute": m, "shares": n,
             "time": (opens[d] + pd.Timedelta(minutes=int(m))).tz_convert("UTC")}
            for d, s in sorted(ledger.items()) if lo <= d <= hi
            for m, n in orders(s).items()]  # fmt: skip
    return pd.DataFrame(rows)


# Download


class Client:
    """Read-only GETs to Alpaca's data API, at most 200 a minute, with retries."""

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update(load_keys())
        self.last = 0.0

    def get(self, params):
        for attempt in range(6):
            time.sleep(max(0.0, self.last + 0.31 - time.monotonic()))
            self.last = time.monotonic()
            r = self.session.get("https://data.alpaca.markets/v2/stocks/quotes", params=params,
                                 timeout=60)  # fmt: skip
            if r.status_code == 429 or r.status_code >= 500:
                time.sleep(min(2 ** (attempt + 1), 30))
                continue
            r.raise_for_status()
            return r.json()
        raise ValueError(f"Alpaca quote request failed after retries: {params}")

    def window(self, symbol, start, end):
        params = {"symbols": symbol, "start": start, "end": end, "feed": "sip", "limit": 10000,
                  "sort": "asc"}  # fmt: skip
        rows = []
        while True:
            body = self.get(params)
            rows += body.get("quotes", {}).get(symbol, [])
            token = body.get("next_page_token")
            if not token:
                return rows
            params["page_token"] = token


def download(out=OUT, rule=RULE):
    out = Path(out)
    if (out / "manifest.json").exists():
        raise ValueError(f"{out} is complete; a new snapshot needs a new folder")
    out.mkdir(parents=True, exist_ok=True)
    reg = json.loads(Path(nb.REGISTRATION).read_text())
    last = json.loads(Path(rule).read_text())["quotes"]["last_date"]
    f = pd.concat([fills(reg, s) for s in SYMBOLS.values()], ignore_index=True)
    if f.session.max() > last:
        raise ValueError("A fill falls after the last date quotes may be requested for")
    f["fill_id"] = np.arange(len(f))
    f.to_parquet(out / "fills.parquet", index=False)
    client, counts = Client(), {}
    for (symbol, year), g in f.groupby([f.symbol, f.session.str[:4]]):
        path = out / f"{symbol}-{year}.parquet"
        if not path.exists():
            frames = []
            for r in g.itertuples(index=False):
                rows = client.window(symbol, (r.time - pd.Timedelta(seconds=5)).isoformat(),
                                     (r.time + pd.Timedelta(seconds=5)).isoformat())  # fmt: skip
                q = pd.DataFrame(rows, columns=FIELDS).assign(fill_id=r.fill_id)
                frames.append(q.assign(c=q.c.astype(str)))
            pd.concat(frames, ignore_index=True).to_parquet(path, index=False)
            print(f"quotes {symbol} {year}: {len(g)} fills", flush=True)
        q = pd.read_parquet(path)
        counts[f"{symbol}-{year}"] = {"fills": len(g), "quotes": len(q),
                                      "fills_without_quotes": len(set(g.fill_id) - set(q.fill_id))}  # fmt: skip
    write_json(out / "manifest.json", {
        "source": "Alpaca /v2/stocks/quotes, feed sip, read-only", "window_seconds": [-5, 5],
        "last_date": last, "rule": rule, "rule_sha256": digest(rule),
        "registration_sha256": digest(nb.REGISTRATION), "fills": len(f), "counts": counts,
        "retrieved_at": pd.Timestamp.now(tz="UTC").isoformat(),
        "files": {p.name: digest(p) for p in sorted(out.glob("*.parquet"))}})  # fmt: skip


# Measurement


def valid(q):
    return q[(q.bp > 0) & (q.ap > q.bp) & (q.bs > 0) & (q["as"] > 0)]


def pick(q, t):
    """The last valid quote at or before t, else the first valid one after; None if none."""
    q = valid(q)
    before = q[q.t <= t]
    if len(before):
        return before.iloc[-1]
    after = q[q.t > t]
    return after.iloc[0] if len(after) else None


def fill_cost(quote, shares):
    """(average price, cost in bp, past the touch) for signed shares against one quote."""
    buy = shares > 0
    n = abs(shares)
    touch = (quote["as"] if buy else quote.bs) * LOT
    px = quote.ap if buy else quote.bp
    full, rest = divmod(n, touch)
    steps = np.arange(full)
    filled = touch * (px * full + (1 if buy else -1) * TICK * steps.sum())
    filled += rest * (px + (1 if buy else -1) * TICK * full)
    avg = filled / n
    mid = (quote.ap + quote.bp) / 2
    cost = (avg - mid) / mid if buy else (mid - avg) / mid
    return float(avg), float(cost * 1e4), bool(n > touch)  # numpy bools sum as logical or


def measure(out=OUT, dest="runs/noise-band/costs.json", symbols=None, strict=True):
    """Per symbol cost statistics; a symbol with too many fills lacking a quote stops the
    measurement, or with `strict` false is recorded as dropped."""
    out = Path(out)
    f = pd.read_parquet(out / "fills.parquet")
    rows = []
    for symbol in symbols or SYMBOLS.values():
        q = pd.concat([pd.read_parquet(p) for p in sorted(out.glob(f"{symbol}-*.parquet"))])
        q["t"] = pd.to_datetime(q.t, utc=True, format="ISO8601")
        by = {k: g.sort_values("t") for k, g in q.groupby("fill_id")}
        for r in f[f.symbol == symbol].itertuples(index=False):
            quote = pick(by[r.fill_id], r.time) if r.fill_id in by else None
            if quote is None:
                rows.append({"symbol": symbol, "session": r.session, "minute": r.minute,
                             "shares": r.shares, "covered": False})  # fmt: skip
                continue
            avg, cost, past = fill_cost(quote, r.shares)
            rows.append({"symbol": symbol, "session": r.session, "minute": r.minute,
                         "shares": r.shares, "covered": True, "cost_bp": cost,
                         "notional": abs(r.shares) * avg, "past_touch": past,
                         "half_spread_bp": (quote.ap - quote.bp) / (quote.ap + quote.bp) * 1e4,
                         "quote_age_s": (r.time - quote.t).total_seconds()})  # fmt: skip
    m = pd.DataFrame(rows)
    result = {}
    for symbol, g in m.groupby("symbol"):
        missing = 1 - g.covered.mean()
        if missing > MAX_MISSING:
            reason = f"{symbol}: {missing:.1%} of fills have no valid quote in the window"
            if strict:
                raise ValueError(reason)
            result[symbol] = {"dropped": reason, "fills": len(g), "share_missing": round(float(missing), 4)}
            continue
        c = g[g.covered]

        def wmean(x):
            return float(np.average(x.cost_bp, weights=x.notional))

        result[symbol] = {
            "fills": len(g), "covered": len(c), "share_missing": round(float(missing), 4),
            "cost_bp_weighted_mean": wmean(c), "cost_bp_median": float(c.cost_bp.median()),
            "cost_bp_p90": float(c.cost_bp.quantile(0.9)),
            "share_past_touch": float(c.past_touch.mean()),
            "half_spread_bp_median": float(c.half_spread_bp.median()),
            "quote_age_s_median": float(c.quote_age_s.median()),
            "share_quote_after_fill": float((c.quote_age_s < 0).mean()),
            "by_year": {y: wmean(x) for y, x in c.groupby(c.session.str[:4])},
            "by_minute": {str(k): wmean(x) for k, x in c.groupby("minute")}}  # fmt: skip
    write_json(dest, result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["download", "measure"])
    args = parser.parse_args()
    download() if args.command == "download" else measure()


if __name__ == "__main__":
    main()
