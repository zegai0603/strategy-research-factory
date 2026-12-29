"""Point-in-time US-listed common stocks, for mid and small cap studies.

No free source lists which symbols traded on a past date and what each was. Nasdaq Trader's
symbol directory files (nasdaqlisted.txt, otherlisted.txt and the combined nasdaqtraded.txt)
give every listed symbol with its security name and ETF and test-issue flags, and the Wayback
Machine holds copies of them at irregular dates. `snapshots` downloads every archived copy;
each is dated by its own "File Creation Time" trailer.

Alpaca serves daily bars for delisted symbols when asked by name with `asof=-` (no mapping
of old symbols to their current holder), but pads stretches without trading with zero-volume
bars repeating the last close, and a reused or relisted symbol comes back as one series. So
only bars with volume are kept, and a symbol's bars are split into separate securities at
any run of 5 or more sessions without a traded bar.

Bars with a sub-dollar close followed by a more than tenfold jump are split too: old shares
cancelled in a bankruptcy and new ones issued under the same symbol. A security's kind is
dated: on each session it is the kind the latest snapshot on or before that session gives,
among snapshots dated within its span. Names flip between ETF, fund, trust or depositary
wording and common stock wording without any change in the security, so after a snapshot
gives one of those kinds the security is common again only once two later snapshots in a
row say so. A security that both listed and stopped trading
between two snapshots has no kind and is left out; `report` counts how often that can
happen.

A symbol change would otherwise end one security and start another with no history.
`securities` joins an old and a new segment named by a change record (Alpaca's name-change
corporate actions, or another dated list) when the new one's first bar comes 1 to 3
sessions after the old one's last, from 3 sessions before the record's date to 5 after it,
or failing that from 30 before; the pair must be the only one, and the raw close must move
less than threefold across the join once any split recorded within 5 sessions of it is
allowed for. The old bars' adjusted prices are rescaled to the new symbol's basis.
Nothing after 2025 is downloaded or read.
"""

import argparse
import json
import re
import time
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from intraday_research.market_data import RENAMES, digest, get_pages, load_keys, write_json
from intraday_research.stock_groups import sessions
from intraday_research.stock_universe import LAST_DAY, members, read_membership

FILES = ["nasdaqlisted.txt", "otherlisted.txt", "nasdaqtraded.txt"]
HOSTS = ["www.nasdaqtrader.com/dynamic/SymDir/", "ftp.nasdaqtrader.com/dynamic/SymDir/"]
CDX = "https://web.archive.org/cdx/search/cdx"
RAW = "https://web.archive.org/web/{stamp}id_/{url}"
BREAK_SESSIONS = 5
LINK_WINDOW = (3, 5, 30)  # sessions before and after a change's date, and the wider look back
LINK_GAP = 3  # most sessions from the old symbol's last bar to the new one's first
STICKY = {"etf", "fund", "trust", "depositary"}
PINNED_SD = 0.003  # daily return sd below which a stock is a cash shell or a pending buyout
SUFFIXES = {"W": "warrant", "WS": "warrant", "U": "unit", "R": "right", "RT": "right",
            "WI": "when issued", "V": "when issued"}  # fmt: skip
FUND_SPONSORS = (  # closed-end fund families whose funds are often named "... Trust"
    r"^(The )?(BlackRock|Nuveen|Eaton Vance|PIMCO|Western Asset|Calamos|Cohen & Steers|"
    r"Gabelli|GAMCO|Deutsche|Royce|Tortoise|Kayne Anderson|John Hancock|MFS|Templeton|Aberdeen|"
    r"abrdn|Virtus|Neuberger|DoubleLine|Guggenheim|Voya|Putnam|Pioneer|Dreyfus|"
    r"BNY Mellon|Invesco|Allspring|Wells Fargo|Franklin|Delaware|Macquarie|Clough|"
    r"Liberty All|Ellsworth|Bancroft|Saba|Highland|Flaherty|Duff & Phelps|"
    r"First Trust|Morgan Stanley|Allianz|Barings|Angel Oak|Salient|Thornburg|XAI|Transamerica)"
    r"\b.*\b(Trust|Fund|Portfolio|Income|Municipals?|Investors(?!,? Inc)|Dividend|Strategic|"
    r"Opportunities)\b"
)
NOT_COMMON = [
    ("etf", (r"\b(ETFs?|ETNs?|Exchange[- ]Traded|Index Fund|iShares|SPDR|ProShares|PowerShares)\b"
             r"|\bLinked to\b")),
    ("fund", (r"\bFund\b|\bMunicipals?\b|\bMuni\b|\bTrust Units\b|\bTerm Trust\b|Closed[- ]End"
              r"|\bIncome Shares\b|\bTax-Free Income\b")),
    ("fund", FUND_SPONSORS),
    ("preferred", r"Preferred|\bPfd\b|\bPref\b|%"),
    ("warrant", r"Warrant"),
    ("unit", r"\b(Sub)?Units?\b"),
    ("right", r"\bRights?\b"),
    ("notes", r"\bNotes?\b|Debenture|\bBonds?\b"),
    ("depositary", r"Depositary|\bADR\b|\bADS\b"),
    ("spac", (r"\bAcquisitions?\b.*\b(Corp|Corporation|Co|Company|Inc|Ltd|Limited|Holdings|Group)\b"
              r"|\bAcquisitions?\s*(-|Class\b|Ordinary\b|Common\b|$)"
              r"|\b(Corp|Corporation|Co|Inc|Ltd)\.?,?\s+(I|II|III|IV|V|VI|VII|VIII|IX|X)\b"
              r"|\bMerger\b.*\b(Corp|Corporation|Partners|Inc|Ltd)\b|\bSPAC\b|Blank Check")),
    ("trust", (r"\bRoyal?i?ty Trust\b|\bGold Trust\b|\bSilver Trust\b|\bSTRATS\b|\bCABCO\b"
               r"|NextShares|\bMesabi Trust\b|\bBlack Warrior Trust\b|\bPPlus\b|Asset-Backed")),
    ("partnership", r"\bL\.\s?P\.|\bLP\b|Limited Partner"),
]  # fmt: skip


# Snapshots


def snapshot_list(session, pause=1.0):
    """Every archived copy (status 200) of the three files, one per file and day."""
    rows = []
    for host in HOSTS:
        for f in FILES:
            params = {"url": host + f, "output": "json", "filter": "statuscode:200",
                      "from": "2015", "to": "2025", "collapse": "timestamp:8"}  # fmt: skip
            r = session.get(CDX, params=params, timeout=120)
            r.raise_for_status()
            body = r.json()
            rows += [{"file": f, "stamp": e[1], "url": e[2]} for e in body[1:]]
            time.sleep(pause)
    frame = pd.DataFrame(rows).drop_duplicates(["file", "stamp"])
    return frame.assign(day=frame.stamp.str[:8]).drop_duplicates(["file", "day"])


def creation_date(text):
    """The snapshot's own date from its trailer, 'File Creation Time: MMDDYYYYHH:MM'."""
    m = re.search(r"File Creation Time:\s*(\d{2})(\d{2})(\d{4})", text)
    if not m:
        raise ValueError("No File Creation Time trailer")
    return f"{m.group(3)}-{m.group(1)}-{m.group(2)}"


def snapshots(out, pause=1.0):
    """Download every archived copy into `out/raw/`, with a manifest of their dates."""
    out = Path(out)
    if (out / "manifest.json").exists():
        raise ValueError(f"{out} is complete; a new snapshot needs a new folder")
    raw = out / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    session = requests.Session()
    session.headers["User-Agent"] = "Mozilla/5.0 (compatible; intraday-research)"
    listing = snapshot_list(session, pause)
    kept, refused = [], []
    for e in listing.itertuples(index=False):
        path = raw / f"{e.file[:-4]}-{e.stamp}.txt"
        if not path.exists():
            r = session.get(RAW.format(stamp=e.stamp, url=e.url), timeout=120)
            time.sleep(pause)
            if r.status_code != 200:
                refused.append(f"{e.file} {e.stamp} HTTP {r.status_code}")
                continue
            path.write_text(r.text)
        text = path.read_text()
        try:
            parse(text, e.file)
            day = creation_date(text)
        except ValueError as err:
            refused.append(f"{e.file} {e.stamp} {err}")
            continue
        kept.append({"file": e.file, "stamp": e.stamp, "created": day, "path": path.name,
                     "sha256": digest(path)})  # fmt: skip
    write_json(out / "manifest.json", {
        "source": "Nasdaq Trader symbol directory files as archived by the Wayback Machine",
        "files": kept, "refused": refused,
        "retrieved_at": pd.Timestamp.now(tz="UTC").isoformat()})  # fmt: skip


def parse(text, file):
    """Rows of one snapshot: symbol (class shares with a dot), name, ETF and test flags."""
    lines = [x for x in text.strip().splitlines() if x.strip()]
    head = lines[0].split("|")
    sym = {"nasdaqlisted.txt": "Symbol", "otherlisted.txt": "ACT Symbol",
           "nasdaqtraded.txt": "Symbol"}[file]  # fmt: skip
    for col in [sym, "Security Name", "ETF", "Test Issue"]:
        if col not in head:
            raise ValueError(f"{file}: no {col} column")
    rows = [x.split("|") for x in lines[1:] if not x.startswith("File Creation Time")]
    rows = [r for r in rows if len(r) == len(head)]
    if not rows:
        raise ValueError(f"{file}: no rows")
    frame = pd.DataFrame(rows, columns=head)
    return pd.DataFrame({"symbol": frame[sym].str.strip(), "name": frame["Security Name"],
                         "etf": frame.ETF.eq("Y"), "test": frame["Test Issue"].eq("Y")})  # fmt: skip


def kind(symbol, name, etf):
    """'common' or the first other kind the symbol or name shows. Class shares keep a
    one-letter suffix (BRK.B); preferreds carry a $ (AHT$F)."""
    if etf:
        return "etf"
    if "$" in symbol:
        return "preferred"
    suffix = symbol.split(".", 1)[1] if "." in symbol else ""
    if suffix in SUFFIXES:
        return SUFFIXES[suffix]
    if len(suffix) > 1:
        return "other"
    for label, pattern in NOT_COMMON:
        if re.search(pattern, name, flags=re.IGNORECASE):
            return label
    return "common"


def symbol_table(folder):
    """One row per symbol and snapshot date: kind and name; test issues dropped."""
    manifest = json.loads((Path(folder) / "manifest.json").read_text())
    parts = []
    for f in manifest["files"]:
        rows = parse((Path(folder) / "raw" / f["path"]).read_text(), f["file"])
        rows = rows[~rows.test]
        rows = rows.assign(created=f["created"], kind=[kind(s, n, e) for s, n, e in
                                                       zip(rows.symbol, rows.name, rows.etf)])  # fmt: skip
        parts.append(rows[["symbol", "created", "name", "kind"]])
    table = pd.concat(parts, ignore_index=True)
    return table.drop_duplicates(["symbol", "created", "kind"]).sort_values(["symbol", "created"])


# Bars


def download_bars(out, symbols, start="2016-01-04", end=LAST_DAY, batch=100):
    """Daily bars by symbol as traded (asof=-): open, high, low and close adjusted for splits
    and dividends, and the raw close and raw volume, since adjustment scales old volume by
    later splits and rounds it to zero after a deep reverse split. A bar counts as traded
    when its raw volume is above zero; the others are dropped and counted in the manifest."""
    out = Path(out)
    if out.exists():
        raise ValueError("Choose a new output directory to preserve the original snapshot")
    if end > LAST_DAY:
        raise ValueError(f"Stock bars after {LAST_DAY} are reserved")
    session = requests.Session()
    session.headers.update(load_keys())
    params = {"start": start + "T00:00:00Z", "end": end + "T23:59:59Z", "feed": "sip",
              "timeframe": "1Day", "limit": 10000, "sort": "asc", "asof": "-"}  # fmt: skip
    adjusted, refused = bar_pass(session, {**params, "adjustment": "all"}, symbols, batch)
    raw, refused_raw = bar_pass(session, {**params, "adjustment": "raw"}, symbols, batch)
    raw = raw[["symbol", "timestamp", "close", "volume"]].rename(
        columns={"close": "raw_close", "volume": "raw_volume"})  # fmt: skip
    frame = adjusted.drop(columns=["volume"]).merge(raw, on=["symbol", "timestamp"], how="inner")
    frame["timestamp"] = pd.to_datetime(frame.timestamp, utc=True)
    frame["date"] = frame.timestamp.dt.tz_convert("America/New_York").dt.date.astype(str)
    zero = frame.raw_volume <= 0
    padded = {s: int(n) for s, n in frame[zero].symbol.value_counts().items()}
    frame = frame[~zero].rename(columns={"raw_volume": "volume"})
    frame = frame[["symbol", "date", "open", "high", "low", "close", "raw_close", "volume"]]
    prices = frame[["open", "high", "low", "close", "raw_close"]]
    bad = ~np.isfinite(prices.to_numpy(float)).all(axis=1) | (prices <= 0).any(axis=1)
    if frame.duplicated(["symbol", "date"]).any():
        raise ValueError("Duplicate symbol/date bars")
    out.mkdir(parents=True)
    frame[~bad].to_parquet(out / "bars.parquet", index=False)
    write_json(out / "manifest.json", {
        "source": "Alpaca historical SIP REST, asof=-", "timeframe": "1Day",
        "adjustment": "all for open, high, low and close; raw for raw_close and volume",
        "start": start, "end": end, "requested": len(symbols),
        "returned": int(frame.symbol.nunique()), "refused": sorted(set(refused) | set(refused_raw)),
        "unmatched_rows": int(len(adjusted) - len(frame) - int(zero.sum())),
        "invalid_rows": int(bad.sum()), "zero_volume_dropped": padded,
        "retrieved_at": pd.Timestamp.now(tz="UTC").isoformat(),
        "files": {"bars.parquet": digest(out / "bars.parquet")}})  # fmt: skip


def bar_pass(session, params, symbols, batch):
    frames, refused = [], []
    for i in range(0, len(symbols), batch):
        chunk = symbols[i : i + batch]
        try:
            rows = fetch_bars(session, params, chunk)
        except ValueError:
            rows = []
            for sym in chunk:  # one invalid symbol refuses the whole request
                try:
                    rows += fetch_bars(session, params, [sym])
                except ValueError:
                    refused.append(sym)
        if rows:
            frames.append(pd.DataFrame(rows).rename(columns=RENAMES))
        print(f"bars ({params['adjustment']}): {min(i + batch, len(symbols))}/{len(symbols)}",
              flush=True)  # fmt: skip
    frame = pd.concat(frames, ignore_index=True)
    return frame[["symbol", "timestamp", "open", "high", "low", "close", "volume"]], refused


def fetch_bars(session, params, symbols):
    rows = []
    for page in get_pages(session, "/v2/stocks/bars", {**params, "symbols": ",".join(symbols)},
                          "bars"):  # fmt: skip
        rows.extend({**bar, "symbol": sym} for sym, bars in page.items() for bar in bars)
    return rows


def name_changes(out, start="2015-01-01", end=LAST_DAY):
    """Alpaca's name-change and split corporate actions, fetched a month at a time: symbol
    changes (old and new symbol, process date) and splits (symbol, ex date, and the factor
    by which the price moves: 10 for a 1-for-10 reverse split)."""
    out = Path(out)
    if out.exists():
        raise ValueError("Choose a new output directory to preserve the original snapshot")
    if end > LAST_DAY:
        raise ValueError(f"Corporate actions after {LAST_DAY} are reserved")
    session = requests.Session()
    session.headers.update(load_keys())
    changes, splits = [], []
    for lo in pd.date_range(start, end, freq="MS"):
        hi = min(lo + pd.offsets.MonthEnd(0), pd.Timestamp(end))
        params = {"types": "name_change,reverse_split,forward_split", "start": str(lo.date()),
                  "end": str(hi.date()), "limit": 1000, "sort": "asc"}  # fmt: skip
        for page in get_pages(session, "/v1/corporate-actions", params, "corporate_actions"):
            changes += page.get("name_changes", [])
            splits += page.get("reverse_splits", []) + page.get("forward_splits", [])
    changes = pd.DataFrame(changes, columns=["old_symbol", "new_symbol", "process_date"])
    changes = changes.drop_duplicates().sort_values(["process_date", "old_symbol"])
    splits = pd.DataFrame(splits, columns=["symbol", "ex_date", "old_rate", "new_rate"])
    splits = splits.assign(factor=splits.old_rate.astype(float) / splits.new_rate.astype(float))
    splits = splits.drop_duplicates(["symbol", "ex_date"]).sort_values(["ex_date", "symbol"])
    out.mkdir(parents=True)
    changes.to_parquet(out / "name_changes.parquet", index=False)
    splits.to_parquet(out / "splits.parquet", index=False)
    write_json(out / "manifest.json", {
        "source": "Alpaca /v1/corporate-actions, types name_change, reverse_split, forward_split",
        "start": start, "end": end, "name_changes": len(changes), "splits": len(splits),
        "name_changes_by_year": changes.process_date.str[:4].value_counts().sort_index().to_dict(),
        "splits_by_year": splits.ex_date.str[:4].value_counts().sort_index().to_dict(),
        "retrieved_at": pd.Timestamp.now(tz="UTC").isoformat(),
        "files": {f: digest(out / f) for f in ["name_changes.parquet", "splits.parquet"]}})  # fmt: skip


def read_changes(folders):
    """Symbol changes and splits from one or more folders, each change tagged with its
    folder; a folder may hold only name_changes.parquet."""
    changes, splits = [], []
    for f in folders:
        f = Path(f)
        if not (f / "manifest.json").exists():
            raise ValueError(f"{f} has no manifest; the download did not finish")
        changes.append(pd.read_parquet(f / "name_changes.parquet").assign(source=f.name))
        if (f / "splits.parquet").exists():
            splits.append(pd.read_parquet(f / "splits.parquet"))
    split = (pd.concat(splits, ignore_index=True) if splits
             else pd.DataFrame(columns=["symbol", "ex_date", "factor"]))  # fmt: skip
    return pd.concat(changes, ignore_index=True), split


def segments(dates, days, close=None, raw_close=None, gap=BREAK_SESSIONS):
    """Segment number for each traded date of one symbol. A new segment starts after `gap`
    or more sessions without a traded bar, or where the adjusted close rises more than
    tenfold in a session from a raw close under 1 dollar: new shares replacing old ones after
    a bankruptcy, as Whiting's did in September 2020."""
    pos = np.searchsorted(days, dates)
    new = np.diff(pos) > gap
    if close is not None:
        new |= (close[1:] / close[:-1] > 10) & (raw_close[:-1] < 1)
    return np.r_[0, np.cumsum(new)]


def securities(bars, table, days, changes=None, splits=None):
    """Bars with a security id (symbol#segment, the first one's for a chain of symbols); per
    security its span, symbols, latest kind and name, and the dated kinds from the snapshots
    that can describe it, and the symbol changes joined and refused. A snapshot describes a
    segment when it is dated within its span, or, for a symbol's first segment starting on
    the first session, before it."""
    bars = bars.sort_values(["symbol", "date"]).reset_index(drop=True)
    seg = np.zeros(len(bars), dtype=int)
    for idx in bars.groupby("symbol").indices.values():
        seg[idx] = segments(bars.date.to_numpy()[idx], days, bars.close.to_numpy()[idx],
                            bars.raw_close.to_numpy()[idx])  # fmt: skip
    bars["security"] = bars.symbol + "#" + seg.astype(str)
    span = bars.groupby("security").agg(symbol=("symbol", "first"), first=("date", "min"),
                                         last=("date", "max"), bars=("date", "size"))  # fmt: skip
    by_symbol = {s: g for s, g in table.groupby("symbol")}
    dated, names = {}, {}
    for sec, r in span.iterrows():
        g = by_symbol.get(r.symbol)
        lower = None if (sec.endswith("#0") and r["first"] == days[0]) else r["first"]
        if g is not None:
            g = g[((g.created >= lower) if lower else True) & (g.created <= r["last"])]
        if g is None or g.empty:
            continue
        # A snapshot listing the symbol twice (two files) counts as common only if both do.
        k = g.groupby("created").kind.agg(lambda k: "common" if set(k) == {"common"}
                                          else min(set(k) - {"common"}))  # fmt: skip
        dated[sec] = list(k.items())
        names[sec] = g.name.iloc[-1]
    links = {"joined": [], "refused": []}
    if changes is not None:
        bars, links = chain(bars, span, changes, days, splits)
    root = bars.groupby("security_part").security.first() if "security_part" in bars else None
    if root is None:
        root = pd.Series(span.index, index=span.index)
    parts = span.assign(root=root.reindex(span.index)).sort_values("first")
    out, history = [], {}
    for sec, g in parts.groupby("root", sort=False):
        h = sorted(x for part in g.index for x in dated.get(part, []))
        named = [names[p] for p in g.index if p in names]
        out.append({"security": sec, "symbol": g.symbol.iloc[-1], "symbols": ">".join(g.symbol),
                    "first": g["first"].min(), "last": g["last"].max(), "bars": int(g.bars.sum()),
                    "kind": h[-1][1] if h else "unknown", "name": named[-1] if named else ""})  # fmt: skip
        if h:
            history[sec] = h
    span = pd.DataFrame(out).set_index("security").sort_index()
    return bars.drop(columns=["security_part"], errors="ignore"), span, history, links


def chain(bars, span, changes, days, splits=None):
    """Join segments across symbol changes; see the module note. Bars keep their segment in
    `security_part` and take the chain's first segment as `security`."""
    before, after, back = LINK_WINDOW
    by_symbol = {s: g for s, g in span.reset_index().groupby("symbol")}
    last_close = bars.groupby("security").raw_close.last()
    first_close = bars.groupby("security").raw_close.first()
    split_on = {}
    if splits is not None:
        for sym, ex, f in splits[["symbol", "ex_date", "factor"]].itertuples(index=False):
            split_on.setdefault(sym, []).append((int(np.searchsorted(days, ex)), float(f)))
    parent, factor, joined, refused = {}, {}, [], []
    for c in changes.sort_values("process_date").itertuples(index=False):
        d = int(np.searchsorted(days, c.process_date))
        old, new = by_symbol.get(c.old_symbol), by_symbol.get(c.new_symbol)
        name = f"{c.old_symbol}>{c.new_symbol} {c.process_date}"
        if old is None or new is None:
            refused.append(f"{name}: no bars for one symbol")
            continue
        i = np.searchsorted(days, old["last"].to_numpy())
        j = np.searchsorted(days, new["first"].to_numpy())
        gap = j[None, :] - i[:, None]
        adjacent = (gap >= 1) & (gap <= LINK_GAP)
        pairs = np.argwhere(adjacent & (j[None, :] >= d - before) & (j[None, :] <= d + after))
        if len(pairs) == 0:
            pairs = np.argwhere(adjacent & (j[None, :] >= d - back) & (j[None, :] <= d + after))
        why = None
        if len(pairs) != 1:
            why = ("no segment ends and starts at the change" if len(pairs) == 0
                   else f"{len(pairs)} candidate pairs")  # fmt: skip
        else:
            a, b = old.security.iloc[pairs[0][0]], new.security.iloc[pairs[0][1]]
            at = j[pairs[0][1]]
            ratio = first_close[b] / last_close[a]
            f = 1.0
            if not 1 / 3 < ratio < 3:
                near = [k for sym in (c.old_symbol, c.new_symbol) for t, k in split_on.get(sym, [])
                        if abs(t - at) <= 5 and 1 / 3 < ratio / k < 3]  # fmt: skip
                f = near[0] if near else None
            if f is None:
                why = f"raw close moves {ratio:.2f}x with no split recorded"
            elif b in parent:
                why = "new segment already joined"
            elif a in parent.values():
                why = "old segment already joined"
            else:
                parent[b], factor[b] = a, f
                joined.append(f"{a}>{b} {c.process_date}" + (f" split {f:g}" if f != 1 else ""))
        if why:
            refused.append(f"{name}: {why}")
    bars = bars.assign(security_part=bars.security)
    if not parent:
        return bars, {"joined": joined, "refused": refused}

    def top(x):
        while x in parent:
            x = parent[x]
        return x

    bars["security"] = bars.security.map(top)
    # Rescale earlier segments so that the adjusted return across each join is the raw one,
    # net of any split at the join.
    ratio = bars.close / bars.raw_close
    first_ratio = ratio.groupby(bars.security_part).first()
    last_ratio = ratio.groupby(bars.security_part).last()
    scale = {}
    for b, a in sorted(parent.items(), key=lambda kv: span.loc[kv[0], "first"], reverse=True):
        scale[a] = scale.get(b, 1.0) * first_ratio[b] * factor[b] / last_ratio[a]
    mult = bars.security_part.map(scale).fillna(1.0)
    for col in [c for c in ["open", "high", "low", "close"] if c in bars]:
        bars[col] = bars[col] * mult
    return bars, {"joined": joined, "refused": refused}


def common_on(history, columns, days):
    """Sessions x securities: True when the latest snapshot on or before the session that
    describes the security lists it as common, and, if an earlier one gave a kind in STICKY,
    at least two snapshots in a row since then have listed it as common."""
    out = pd.DataFrame(False, index=days, columns=columns)
    idx = pd.Index(days)
    for sec in columns:
        dated = history.get(sec, [])
        tainted, run = False, 0
        for n, (created, k) in enumerate(dated):
            until = dated[n + 1][0] if n + 1 < len(dated) else "9999"
            if k in STICKY:
                tainted, run = True, 0
            run = run + 1 if k == "common" else 0
            if k == "common" and (not tainted or run >= 2):
                tainted = False
                out.loc[(idx >= created) & (idx < until), sec] = True
    return out


def panel(bars, keep, days, field):
    b = bars[bars.security.isin(keep)]
    return b.pivot(index="date", columns="security", values=field).reindex(days)


def liquidity_rank(raw_close, volume, eligible=None, min_price=5.0, history=240):
    """Sessions x securities: rank by median dollar volume (raw close times raw volume) over
    the 60 sessions through that close (at least 50), among securities with a bar that
    session, a raw close of at least `min_price`, bars on at least `history` of the last 252
    sessions and, if given, `eligible`; 1 is the most traded."""
    has = raw_close.notna()
    hist = has.rolling(252, min_periods=1).sum()
    liq = (raw_close * volume).rolling(60, min_periods=50).median()
    elig = has & (raw_close >= min_price) & (hist >= history) & liq.notna()
    if eligible is not None:
        elig &= eligible
    return liq.where(elig).rank(axis=1, ascending=False, method="first")


def moving(close, sd=PINNED_SD):
    """Sessions x securities: False when the standard deviation of daily returns over the 60
    sessions through that close (at least 50) is below `sd`: a cash shell such as a SPAC, or
    a stock pinned to a pending buyout price."""
    ret = close.pct_change(fill_method=None)
    return ret.rolling(60, min_periods=50).std() >= sd


def universe(bars, span, history, days, first=501, last=1500, parts=False):
    """Sessions x securities: True when a common, moving security ranks from `first` to
    `last`; with `parts`, also the common mask and the moving mask."""
    keep = span.index[span.kind != "unknown"]
    raw = panel(bars, keep, days, "raw_close")
    common = common_on(history, raw.columns, days)
    move = moving(panel(bars, keep, days, "close"))
    rank = liquidity_rank(raw, panel(bars, keep, days, "volume"), common & move)
    member = (rank >= first) & (rank <= last)
    return (member, rank, common, move) if parts else (member, rank)


def report(bars, span, history, table, days, sp500=None, links=None):
    """Checks before any study uses the universe. `sp500` is the S&P 500 member mask by
    ticker, compared with the top 500 here."""
    created = sorted(set(table.created))
    gaps = np.diff(pd.to_datetime(created)).astype("timedelta64[D]").astype(int)
    changed = [sec for sec, d in history.items() if len({k for _, k in d}) > 1]
    member, rank, common, move = universe(bars, span, history, days, parts=True)
    year = member.index.str[:4]
    # what the moving filter takes out: securities that would rank 501-1500 without it
    loose = liquidity_rank(panel(bars, member.columns, days, "raw_close"),
                           panel(bars, member.columns, days, "volume"), common)  # fmt: skip
    pinned = ((loose >= 501) & (loose <= 1500) & ~move.reindex(columns=loose.columns)
              .fillna(False).astype(bool))  # fmt: skip
    pinned_any = pinned.any()
    pinned_secs = pinned_any.index[pinned_any.to_numpy()]
    ranked = rank.notna()
    out = {
        "snapshot_dates": len(created), "first_snapshot": created[0], "last_snapshot": created[-1],
        "longest_gap_days": int(gaps.max()) if len(gaps) else None,
        "securities_by_latest_kind": span.kind.value_counts().to_dict(),
        "securities_whose_kind_changes": len(changed),
        "kind_changes_examples": {sec: history[sec] for sec in changed[:25]},
        "symbols_split": int((span.groupby("symbol").size() > 1).sum()),
        "unknown_with_240_or_more_bars": int(((span.kind == "unknown") & (span.bars >= 240)).sum()),
        "ranked_per_session_by_year": ranked.sum(axis=1).groupby(year).median().to_dict(),
        "members_per_session_by_year": member.sum(axis=1).groupby(year).median().to_dict(),
        "member_securities_by_year": {y: int(member[year == y].any().sum())
                                      for y in sorted(set(year))},
        "member_exits_by_year": exits(member, span),
        "securities_with_sticky_and_common_snapshots": int(sum(
            1 for d in history.values() if {k for _, k in d} & STICKY and "common" in {k for _, k in d})),
        "moving_filter_removed_per_session_by_year": pinned.sum(axis=1).groupby(year).median().to_dict(),
        "moving_filter_removed_securities": len(pinned_secs),
        "moving_filter_examples": {sec: span.loc[sec, "name"] for sec in pinned_secs[:60]},
        "symbol_changes_joined": len(links["joined"]) if links else 0,
        "symbol_changes_refused": len(links["refused"]) if links else 0,
        "symbol_changes_refused_by_reason": pd.Series(
            [re.sub(r"[\d.]+x", "Nx", r.split(": ", 1)[1]) for r in links["refused"]] if links else [],
            dtype=object).value_counts().to_dict(),
        "symbol_changes_refused_examples": links["refused"][:40] if links else [],
        "symbol_changes_joined_with_split": [x for x in links["joined"] if "split" in x][:40]
        if links else [],
        "chained_securities": int((span.symbols.str.contains(">")).sum()),
    }  # fmt: skip
    if sp500 is not None:
        top500 = rank <= 500
        share = {}
        for y in sorted(set(year)):
            rows = top500.index[year == y]
            d = rows[len(rows) // 2]
            on = bars[bars.date == d]
            sym = dict(zip(on.security, on.symbol))  # the symbol each security traded under
            ours = {sym[c] for c in top500.columns[top500.loc[d].to_numpy()] if c in sym}
            any_rank = {sym[c] for c in rank.columns[rank.loc[d].notna().to_numpy()] if c in sym}
            theirs = set(sp500.columns[sp500.loc[d].to_numpy()]) if d in sp500.index else set()
            share[d] = {"sp500_in_our_top_500": round(len(ours & theirs) / max(1, len(theirs)), 3),
                        "sp500_ranked_at_all": round(len(theirs & any_rank) / max(1, len(theirs)), 3),
                        "sp500_not_ranked": sorted(theirs - any_rank)}  # fmt: skip
        out["sp500_check"] = share
    return out


def exits(member, span):
    """Per year, member securities whose bars end while they are members (delistings and
    buyouts), the case a study must price; the last session of the data is not an exit."""
    last = span["last"]
    out = {}
    for sec in member.columns[member.any().to_numpy()]:
        d = last[sec]
        if d != member.index[-1] and d in member.index and member.at[d, sec]:
            out[d[:4]] = out.get(d[:4], 0) + 1
    return dict(sorted(out.items()))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    snap = commands.add_parser("snapshots")
    snap.add_argument("--out", required=True)
    get = commands.add_parser("bars")
    get.add_argument("--snapshots", required=True)
    get.add_argument("--out", required=True)
    rep = commands.add_parser("report")
    rep.add_argument("--snapshots", required=True)
    rep.add_argument("--bars", required=True)
    rep.add_argument("--out", required=True)
    rep.add_argument("--membership")
    rep.add_argument("--changes", nargs="+")
    names = commands.add_parser("name-changes")
    names.add_argument("--out", required=True)
    args = parser.parse_args()
    if args.command == "snapshots":
        snapshots(args.out)
        return
    if args.command == "name-changes":
        name_changes(args.out)
        return
    table = symbol_table(args.snapshots)
    if args.command == "bars":
        symbols = sorted(set(table.symbol[table.kind == "common"]))
        download_bars(args.out, symbols)
        return
    days = sessions("2016-01-04", LAST_DAY)
    changes, splits = read_changes(args.changes) if args.changes else (None, None)
    bars, span, history, links = securities(pd.read_parquet(Path(args.bars) / "bars.parquet"),
                                            table, days, changes, splits)  # fmt: skip
    span.to_parquet(Path(args.out).with_suffix(".securities.parquet"))
    sp500 = members(read_membership(args.membership), days) if args.membership else None
    write_json(args.out, {"snapshots_manifest": digest(Path(args.snapshots) / "manifest.json"),
                          "bars_manifest": digest(Path(args.bars) / "manifest.json"),
                          "changes_manifests": {f: digest(Path(f) / "manifest.json")
                                                for f in args.changes or []},
                          **report(bars, span, history, table, days, sp500, links)})  # fmt: skip


if __name__ == "__main__":
    main()
