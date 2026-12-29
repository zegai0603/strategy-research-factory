"""Local monitoring page for the two paper accounts; read-only, it never sends an order.

`build` reads each account's daily equity, open positions and recent fills from Alpaca's
paper host, and SPY's daily closes from the data host, then writes one self-contained page
to `runs/dashboard/index.html` (git ignored, like every other account record). Only GET
requests are made. A launchd agent rebuilds the page every hour; `--open` also opens it.

For each account the page shows the equity curve against SPY from the close before its
first open, the total return, the current drawdown against the backtest's range, the open
positions and the fills of the last few sessions. Before building, the job also books the
X3 watch book (`noise_band_watch`, market data only, no orders).
"""

import argparse
import html
import json
import subprocess
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import exchange_calendars as xc
import pandas as pd
import requests

from intraday_research import (
    dashboard_noise,
    job_lock,
    ledger_books,
    market_data,
    noise_band_watch,
    paper_mix,
)

PAPER = "https://paper-api.alpaca.markets"
DATA = "https://data.alpaca.markets"
NY, SG = ZoneInfo("America/New_York"), ZoneInfo("Asia/Singapore")
OUT = Path("runs/dashboard/index.html")
LEDGER = Path("runs/ledger")
TEMPLATE = Path(__file__).with_name("dashboard.html")
FILL_DAYS = 5

# Backtest drawdowns from docs/protocols/fixed-portfolio-2026-holdout.md and docs/paper-mix.md.
ACCOUNTS = [
    {"id": "fixed", "name": "16-ETF fixed portfolio", "cadence": "Rebalances monthly",
     "keys": lambda: market_data.load_keys(), "start": "2026-10-16", "capital": 100_000.0,
     "worst": -0.143, "review": None,
     "range_note": "Backtest worst −14.3% (2016–2022); −5% to −7% in 2023–2025"},
    {"id": "mix", "name": "Stock dip + ETF mix", "cadence": "Trades every weekday",
     "keys": lambda: paper_mix.load_keys(), "start": "2026-10-19", "capital": 100_000.0,
     "worst": paper_mix.BACKTEST_WORST_DRAWDOWN, "review": paper_mix.REVIEW_DRAWDOWN,
     "range_note": f"Backtest worst {paper_mix.BACKTEST_WORST_DRAWDOWN:.0%} (2017–2025, at the "
                   f"close); stop and review at {paper_mix.REVIEW_DRAWDOWN:.0%}".replace("-", "−")},
]  # fmt: skip


class Reader:
    """GET-only access to the paper and data hosts; there is no method that can send."""

    def __init__(self, headers=None, session=None):
        self.session = session or requests.Session()
        if headers:
            self.session.headers.update(headers)

    def get(self, url, **params):
        response = self.session.get(url, params=params, timeout=30)
        if not response.ok:
            raise ValueError(f"Alpaca HTTP {response.status_code} on {url.split('.markets')[-1]}")
        return response.json()


def ny_date(epoch):
    return datetime.fromtimestamp(epoch, NY).strftime("%Y-%m-%d")


def latest_session(now, calendar):
    """Today's date while the market is open, otherwise the session that closed last."""
    minute = pd.Timestamp(now).tz_convert("UTC").floor("min")
    if calendar.is_open_on_minute(minute):
        return now.astimezone(NY).strftime("%Y-%m-%d")
    return calendar.previous_close(minute).tz_convert(NY).strftime("%Y-%m-%d")


def equity_curve(reader, start, capital, session):
    """Daily equity from the start close (the starting capital) to the live equity."""
    hist = reader.get(PAPER + "/v2/account/portfolio/history", period="1A", timeframe="1D")
    curve = {start: capital}
    for t, e in zip(hist.get("timestamp") or [], hist.get("equity") or []):
        if e and start < ny_date(t) <= session:
            curve[ny_date(t)] = float(e)
    curve[session] = float(reader.get(PAPER + "/v2/account")["equity"])
    return sorted(curve.items())


def spy_closes(reader, start, now):
    """SPY daily closes up to 16 minutes ago (the data plan's delay on SIP).

    Split-adjusted only: Alpaca's paper accounts are not paid dividends, so SPY's dividends
    are left out too and the two lines compare price returns.
    """
    end = (now - timedelta(minutes=16)).astimezone(UTC)
    params = {"symbols": "SPY", "timeframe": "1Day", "adjustment": "split", "feed": "sip",
              "start": start + "T00:00:00Z", "end": end.strftime("%Y-%m-%dT%H:%M:%SZ"),
              "limit": 10000, "sort": "asc"}  # fmt: skip
    bars = []
    for page in market_data.get_pages(reader.session, "/v2/stocks/bars", params, "bars"):
        bars.extend(page.get("SPY", []))
    return {datetime.fromisoformat(b["t"]).astimezone(NY)
            .strftime("%Y-%m-%d"): float(b["c"]) for b in bars}  # fmt: skip


def spy_on(dates, closes):
    """SPY's close on each curve date, carrying the last close over days without a bar."""
    out, last = [], None
    for d in dates:
        last = closes.get(d, last)
        out.append(last)
    return out


def positions(reader):
    rows = []
    for p in reader.get(PAPER + "/v2/positions"):
        rows.append({"symbol": p["symbol"], "side": p.get("side", "long"),
                     "kind": "ETF" if p["symbol"] in paper_mix.ETFS else "Stock",
                     "qty": abs(float(p["qty"])), "value": float(p["market_value"]),
                     "pl_pct": float(p.get("unrealized_plpc") or 0.0)})  # fmt: skip
    return sorted(rows, key=lambda r: (r["kind"] != "Stock", -abs(r["value"])))


def recent_fills(reader, days=FILL_DAYS):
    """Filled orders from the last `days` sessions with a fill, newest first."""
    orders = reader.get(PAPER + "/v2/orders", status="closed", limit=500, direction="desc")
    fills = []
    for o in orders:
        qty = float(o.get("filled_qty") or 0)
        if qty > 0 and o.get("filled_at"):
            when = datetime.fromisoformat(o["filled_at"]).astimezone(NY)
            price = float(o["filled_avg_price"])
            fills.append({"date": when.strftime("%Y-%m-%d"), "time": when.strftime("%H:%M"),
                          "symbol": o["symbol"], "side": o["side"], "qty": qty,
                          "price": price, "value": qty * price})  # fmt: skip
    fills.sort(key=lambda f: (f["date"], f["time"]), reverse=True)
    keep = sorted({f["date"] for f in fills}, reverse=True)[:days]
    return [f for f in fills if f["date"] in keep]


def summarize(spec, curve, spy):
    dates, equity = [d for d, _ in curve], [e for _, e in curve]
    peak = max(equity)
    drawdown = equity[-1] / peak - 1
    if spec["review"] is not None and drawdown <= spec["review"]:
        state = ("critical", "At the review line: stop and review")
    elif drawdown <= spec["worst"]:
        state = ("serious", "Deeper than the backtest's worst")
    else:
        state = ("good", "Within the backtest range")
    base = spy[0]
    return {"dates": dates, "equity": equity,
            "account_pct": [e / spec["capital"] - 1 for e in equity],
            "spy_pct": [None if (s is None or base is None) else s / base - 1 for s in spy],
            "total_return": equity[-1] / spec["capital"] - 1,
            "spy_return": (spy[-1] / base - 1) if base and spy[-1] else None,
            "drawdown": drawdown, "peak": peak, "state": state}  # fmt: skip


def read_account(spec, now, session=None):
    last = latest_session(now, xc.get_calendar("XNYS"))
    reader = Reader(None if session else spec["keys"](), session)
    curve = equity_curve(reader, spec["start"], spec["capital"], last)
    spy = spy_on([d for d, _ in curve], spy_closes(reader, spec["start"], now))
    held = positions(reader)
    equity = curve[-1][1]
    for row in held:
        row["weight"] = row["value"] / equity
    return {**summarize(spec, curve, spy), "positions": held, "fills": recent_fills(reader)}


# Page


def pct(x, signed=True, digits=1):
    if x is None:
        return "–"
    s = f"{x * 100:+.{digits}f}%" if signed else f"{x * 100:.{digits}f}%"
    return s.replace("-", "−")


def short(x):
    return (f"{x * 100:.1f}".rstrip("0").rstrip(".") + "%").replace("-", "−")


def money(x, signed=False):
    s = f"${abs(x):,.0f}"
    return ("−" if x < 0 else "+" if signed else "") + s


def esc(x):
    return html.escape(str(x))


def drawdown_bar(spec, s):
    floor = min(spec["review"] or spec["worst"], spec["worst"]) * 1.25

    def at(v):
        return f"{min(v / floor, 1) * 100:.2f}%"

    marks = [
        (
            f'<span class="tick" style="left:{at(spec["worst"])}"></span>'
            f'<span class="tick-label" style="left:{at(spec["worst"])}">'
            f"worst {short(spec['worst'])}</span>"
        )
    ]
    if spec["review"] is not None:
        marks.append(
            f'<span class="tick review" style="left:{at(spec["review"])}"></span>'
            f'<span class="tick-label review" style="left:{at(spec["review"])}">'
            f"review {short(spec['review'])}</span>"
        )
    level, label = s["state"]
    icon = {"good": "✓", "serious": "!", "critical": "■"}[level]
    return (
        f'<div class="dd"><div class="dd-track"><span class="dd-fill {level}" '
        f'style="width:{at(s["drawdown"])}"></span>{"".join(marks)}</div>'
        f'<div class="dd-state"><span class="badge {level}">{icon}</span> {esc(label)}</div>'
        f'<div class="muted small">{esc(spec["range_note"])}</div></div>'
    )


def tiles(spec, s):
    beat = None if s["spy_return"] is None else s["total_return"] - s["spy_return"]
    vs = (
        ""
        if beat is None
        else f'<div class="sub">SPY {pct(s["spy_return"], True, 2)} · '
        f"{'ahead' if beat >= 0 else 'behind'} by {pct(abs(beat), False, 2)}</div>"
    )
    return (
        '<div class="tiles">'
        f'<div class="tile"><div class="label">Total return</div>'
        f'<div class="value {"pos" if s["total_return"] >= 0 else "neg"}">'
        f"{pct(s['total_return'], True, 2)}</div>{vs}</div>"
        f'<div class="tile"><div class="label">Equity</div><div class="value">'
        f'{money(s["equity"][-1])}</div><div class="sub">from '
        f"{money(spec['capital'])} on {esc(day(spec['start']))}</div></div>"
        f'<div class="tile wide"><div class="label">Current drawdown</div>'
        f'<div class="value">{pct(s["drawdown"], False, 2)}</div>{drawdown_bar(spec, s)}</div>'
        "</div>"
    )


def day(iso):
    return date.fromisoformat(iso).strftime("%-d %b")


def positions_table(rows):
    if not rows:
        return '<p class="muted">No open positions.</p>'
    kinds = {r["kind"] for r in rows}
    body = []
    for r in rows:
        side = "" if r["side"] == "long" else ' <span class="tag">short</span>'
        kind = f'<td class="muted">{r["kind"]}</td>' if len(kinds) > 1 else ""
        body.append(f"<tr><td><b>{esc(r['symbol'])}</b>{side}</td>{kind}"
                    f'<td class="num">{money(r["value"])}</td>'
                    f'<td class="num">{pct(r["weight"], False)}</td>'
                    f'<td class="num {"pos" if r["pl_pct"] >= 0 else "neg"}">'
                    f"{pct(r['pl_pct'])}</td></tr>")  # fmt: skip
    kind_head = "<th>Type</th>" if len(kinds) > 1 else ""
    return (
        f'<div class="scroll"><table><thead><tr><th>Symbol</th>{kind_head}'
        '<th class="num">Value</th><th class="num">Weight</th><th class="num">P/L</th>'
        f"</tr></thead><tbody>{''.join(body)}</tbody></table></div>"
    )


def fills_block(fills):
    if not fills:
        return '<p class="muted">No fills yet.</p>'
    days = []
    for d in sorted({f["date"] for f in fills}, reverse=True):
        rows = [f for f in fills if f["date"] == d]
        bought = sum(f["value"] for f in rows if f["side"] == "buy")
        sold = sum(f["value"] for f in rows if f["side"] != "buy")
        nb = sum(f["side"] == "buy" for f in rows)
        parts = ([f"{nb} bought {money(bought)}"] if nb else []) + (
            [f"{len(rows) - nb} sold {money(sold)}"] if len(rows) > nb else []
        )
        detail = "".join(
            f"<tr><td>{f['time']}</td><td><b>{esc(f['symbol'])}</b></td>"
            f'<td class="{"pos" if f["side"] == "buy" else "neg"}">{esc(f["side"])}</td>'
            f'<td class="num">{f["qty"]:g}</td><td class="num">${f["price"]:,.2f}</td>'
            f'<td class="num">{money(f["value"])}</td></tr>'
            for f in rows
        )
        days.append(
            f"<details><summary><b>{esc(day(d))}</b> · {' · '.join(parts)}</summary>"
            '<div class="scroll"><table><thead><tr><th>NY time</th><th>Symbol</th>'
            '<th>Side</th><th class="num">Qty</th><th class="num">Price</th>'
            '<th class="num">Value</th></tr></thead>'
            f"<tbody>{detail}</tbody></table></div></details>"
        )
    return "".join(days)


def panel(spec, result):
    head = (
        f'<div class="panel-head"><h2>{esc(spec["name"])}</h2>'
        f'<span class="muted">{esc(spec["cadence"])}</span></div>'
    )
    if "offline" in result:
        last = result["last_good"]
        when = (
            ""
            if last is None
            else " Last good read: "
            + datetime.fromisoformat(last).astimezone(SG).strftime("%-d %b, %H:%M")
            + " Singapore."
        )
        return (f'<section class="panel">{head}<p class="error">Network unavailable: couldn\'t '
                f'reach Alpaca from this Mac.{esc(when)}</p></section>')  # fmt: skip
    if "error" in result:
        return (
            f'<section class="panel">{head}<p class="error">Couldn\'t read this account: '
            f"{esc(result['error'])}</p></section>"
        )
    s = result
    chart = {"dates": s["dates"], "account": s["account_pct"], "spy": s["spy_pct"]}
    return (
        f'<section class="panel">{head}{tiles(spec, s)}'
        f'<h3>Return since start vs SPY</h3><div class="chart" data-chart=\''
        f"{esc(json.dumps(chart))}'></div>"
        '<div class="legend"><span><i class="sw acct"></i>Account</span>'
        '<span><i class="sw spy"></i>SPY</span></div>'
        f'<h3>Open positions <span class="muted">· {len(s["positions"])}</span></h3>'
        f"{positions_table(s['positions'])}"
        f"<h3>Recent fills</h3>{fills_block(s['fills'])}</section>"
    )


# Ledger books: read from the ledger's local files, no request


def ledger_rows(folder=LEDGER):
    """One row per registered book, from `<book>/equity.csv`; return since its first row."""
    rows = []
    for book in ledger_books.BOOKS:
        path = Path(folder) / book["id"] / "equity.csv"
        row = {"id": book["id"], "pass_rule": book["pass_rule"], "started": path.exists()}
        if path.exists():
            curve = pd.read_csv(path)
            first, last = curve.iloc[0], curve.iloc[-1]
            row.update(since=first.session, last=last.session, sessions=len(curve) - 1,
                       equity=float(last.equity),
                       ret=float(last.equity / first.equity - 1),
                       stress=float(last.stress_equity / first.equity - 1),
                       drawdown=float(last.equity / curve.equity.max() - 1),
                       positions=int(last.positions))  # fmt: skip
        rows.append(row)
    return rows


def watch_row(folder):
    """The X3 watch book: no orders, so return since its $100,000 start, base and stress, and
    SPY's over the same sessions."""
    reg = json.loads(Path(noise_band_watch.REGISTRATION).read_text())
    path = Path(folder) / "equity.csv"
    row = {"id": folder.name, "pass_rule": reg["pass_rule"], "started": path.exists(),
           "label": "Failed development, watching"}  # fmt: skip
    if path.exists():
        curve = pd.read_csv(path)
        last, start = curve.iloc[-1], reg["equity"]
        row.update(since=curve.session.iloc[0], sessions=len(curve), equity=float(last.equity),
                   ret=float(last.equity / start - 1), stress=float(last.stress_equity / start - 1),
                   drawdown=float(last.equity / max(start, curve.equity.max()) - 1),
                   positions=0, spy=float((1 + curve.spy_return.fillna(0)).prod() - 1),
                   skipped=int((curve.status == "skipped").sum()))  # fmt: skip
    return row


def ledger_panel(rows):
    running = [r for r in rows if r["started"]]
    head = ('<div class="panel-head"><h2>Ledger books</h2><span class="muted">'
            f"{len(rows)} registered · {len(running)} running · each judged only on its own "
            "rule</span></div>")  # fmt: skip
    if not running:
        empty = '<p class="muted">No book has started yet.</p>'
        return f'<section class="panel full">{head}{empty}</section>'
    body = []
    for r in rows:
        if not r["started"]:
            body.append(f'<tr><td><b>{esc(r["id"])}</b></td><td class="muted" colspan="6">'
                        "not started</td></tr>")  # fmt: skip
            continue
        body.append(
            f"<tr><td><details><summary><b>{esc(r['id'])}</b></summary>"
            f'<div class="muted small">{esc(r["pass_rule"])}</div></details>{watch_note(r)}</td>'
            f"<td>{esc(day(r['since']))} · {r['sessions']} sessions</td>"
            f'<td class="num">{money(r["equity"])}</td>'
            f'<td class="num {"pos" if r["ret"] >= 0 else "neg"}">{pct(r["ret"], True, 2)}</td>'
            f'<td class="num">{pct(r["stress"], True, 2)}</td>'
            f'<td class="num">{pct(r["drawdown"], False, 2)}</td>'
            f'<td class="num">{r["positions"]}</td></tr>'
        )
    return (f'<section class="panel full">{head}<div class="scroll"><table><thead><tr>'
            '<th>Book</th><th>Since</th><th class="num">Equity</th><th class="num">Return</th>'
            '<th class="num">At stress costs</th><th class="num">Drawdown</th>'
            '<th class="num">Positions</th></tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table></div></section>')  # fmt: skip


def watch_note(r):
    if "label" not in r:
        return ""
    return (
        f'<div class="muted small">{esc(r["label"])} · SPY {pct(r["spy"], True, 2)} over the '
        f"same sessions · {r['skipped']} skipped</div>"
    )


def render(results, now, ledger="", noise=""):
    stamp = now.astimezone(SG).strftime("%-d %b %Y, %H:%M") + " Singapore"
    panels = "".join(panel(spec, results[spec["id"]]) for spec in ACCOUNTS) + ledger
    page = TEMPLATE.read_text().replace("{{stamp}}", esc(stamp)).replace("{{panels}}", panels)
    return page.replace("{{noise}}", noise)


def build(out=OUT, now=None, sessions=None, ledger=LEDGER, noise=dashboard_noise.RUNS):
    now = now or datetime.now(UTC)
    out = Path(out)
    good_path = out.with_name("last-good.json")  # when each account was last read
    good = json.loads(good_path.read_text()) if good_path.exists() else {}
    results = {}
    for spec in ACCOUNTS:
        try:
            results[spec["id"]] = read_account(spec, now, (sessions or {}).get(spec["id"]))
            good[spec["id"]] = now.isoformat()
        except requests.ConnectionError:  # DNS or no network, e.g. a dark wake on battery
            results[spec["id"]] = {"error": "network unavailable", "offline": True,
                                   "last_good": good.get(spec["id"])}  # fmt: skip
        except Exception as error:  # noqa: BLE001 -- one failing account leaves the other on the page
            results[spec["id"]] = {"error": f"{type(error).__name__}: {error}"}
    try:
        watch = watch_row(Path(ledger) / noise_band_watch.OUT.name)
        books = ledger_panel(ledger_rows(ledger) + [watch])
    except Exception as error:  # noqa: BLE001 -- a broken ledger file leaves the accounts on the page
        books = f'<section class="panel full"><p class="error">Ledger: {esc(error)}</p></section>'
    try:
        noise_tab = dashboard_noise.tab(Path(noise))
    except Exception as error:  # noqa: BLE001 -- a broken result file leaves the accounts on the page
        noise_tab = (
            f'<section class="panel full"><p class="error">Noise band: {esc(error)}</p></section>'
        )
    out.parent.mkdir(parents=True, exist_ok=True)
    good_path.write_text(json.dumps(good, indent=1))
    tmp = out.with_suffix(".tmp")
    tmp.write_text(render(results, now, books, noise_tab))
    tmp.replace(out)
    return out, results


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default=str(OUT))
    parser.add_argument("--open", action="store_true", help="open the page when built")
    args = parser.parse_args()
    with job_lock.hold():  # never alongside the ledger's run or a Refresh
        try:  # the X3 watch book books any completed sessions first; it never stops the page
            print(f"x3 watch: booked {len(noise_band_watch.run())} sessions", flush=True)
        except Exception as error:  # noqa: BLE001
            print(f"x3 watch failed: {type(error).__name__}: {error}", flush=True)
        out, results = build(args.out)
    failed = [k for k, r in results.items() if "error" in r]
    stamp = datetime.now(SG).isoformat(timespec="seconds")
    print(stamp, out, "ok" if not failed else f"failed: {', '.join(failed)}", flush=True)
    if args.open:
        subprocess.run(["open", str(out)], check=False)


if __name__ == "__main__":
    main()
