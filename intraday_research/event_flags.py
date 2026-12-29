"""Company event flags for S&P 500 members: Alpaca news times and SEC filing times.

Only event fields are kept. A news record is its id, publication and update times, tagged
symbols, source and headline; no article body is requested. A filing record is a company's
CIK, accession number, form, filing date, acceptance time and 8-K item numbers, for forms
8-K, 8-K/A, 10-K and 10-Q only; no filing document is read. Each source is downloaded once
into its own folder with a manifest of row counts, date range and file hashes, and is never
edited in place.

Tickers map to SEC company numbers through one dated table, `config/sec_identity.json`. A
mapping is accepted only when that company filed a 10-K or 10-Q in the first and the last
year the ticker was a member, so a ticker later reused by another company (SNDK, STI, TE) is
not credited with the new company's filings.

A record counts for the first session whose 15:40 New York decision time is after it became
public, so anything later than 15:40 counts for the next session. Every request is a GET:
Alpaca's data host with the project keys, and SEC's public hosts with the contact line SEC
asks for (`SEC_USER_AGENT` in `.env`). Nothing after 2025 is requested.
"""

import argparse
import json
import os
import re
import time
from pathlib import Path

import exchange_calendars as xc
import numpy as np
import pandas as pd
import requests

from intraday_research.market_data import digest, get_pages, load_keys, write_json
from intraday_research.stock_universe import LAST_DAY, members, read_membership, sources_for

TZ = "America/New_York"
DECISION = "15:40"
FIRST_DAY = "2015-01-01"
FORMS = {"8-K", "8-K/A", "10-K", "10-Q"}
IDENTITY = "config/sec_identity.json"
GROUPS_REGISTRATION = "config/stock_groups.json"
NEWS_COLUMNS = ["id", "created_at", "updated_at", "symbols", "source", "headline"]
FILING_COLUMNS = ["cik", "accession", "form", "filing_date", "accepted_at", "items"]


def sessions(start, end):
    return [str(d.date()) for d in xc.get_calendar("XNYS").sessions_in_range(start, end)]


def tickers(membership, start="2016-01-04", end=LAST_DAY):
    """Every membership ticker of the period, the symbols holding their bars, and the
    tickers they were renamed to."""
    mask = members(read_membership(membership), sessions(start, end))
    names = set(mask.columns)
    names |= {s for t in mask.columns for s, _, _ in sources_for(t)}
    successors = json.loads(Path(GROUPS_REGISTRATION).read_text())["successors"]
    names |= {s for new in successors.values() for s in new}
    return sorted(names), mask


def months(start, end):
    first = pd.Period(start[:7], "M")
    return [str(p) for p in pd.period_range(first, pd.Period(end[:7], "M"), freq="M")]


def news_month(session, symbols, month, batch):
    """One month of news for the symbols, each article once."""
    lo = pd.Period(month, "M").start_time.strftime("%Y-%m-%dT00:00:00Z")
    hi = pd.Period(month, "M").end_time.strftime("%Y-%m-%dT23:59:59Z")
    seen = {}
    for i in range(0, len(symbols), batch):
        params = {"symbols": ",".join(symbols[i : i + batch]), "start": lo, "end": hi,
                  "limit": 50, "sort": "asc", "include_content": "false"}  # fmt: skip
        for page in get_pages(session, "/v1beta1/news", params, "news"):
            for item in page:
                seen[item["id"]] = {
                    "id": item["id"], "created_at": item["created_at"],
                    "updated_at": item.get("updated_at"),
                    "symbols": ",".join(item.get("symbols") or []),
                    "source": item.get("source"), "headline": item.get("headline") or "",
                }  # fmt: skip
    frame = pd.DataFrame(list(seen.values()), columns=NEWS_COLUMNS)
    for col in ["created_at", "updated_at"]:
        frame[col] = pd.to_datetime(frame[col], utc=True, format="ISO8601")
    return frame.sort_values(["created_at", "id"]).reset_index(drop=True)


def download_news(out, membership, start=FIRST_DAY, end=LAST_DAY, batch=200):
    """Month by month into `out/parts/`; a finished month is kept, so a stopped run resumes.
    The manifest is written only when every month is present."""
    if end > LAST_DAY:
        raise ValueError(f"Nothing after {LAST_DAY} is requested")
    out = Path(out)
    if (out / "manifest.json").exists():
        raise ValueError(f"{out} is complete; a new snapshot needs a new folder")
    parts = out / "parts"
    parts.mkdir(parents=True, exist_ok=True)
    symbols, _ = tickers(membership)
    session = requests.Session()
    session.headers.update(load_keys())
    for month in months(start, end):
        path = parts / f"{month}.parquet"
        if path.exists():
            continue
        frame = news_month(session, symbols, month, batch)
        frame.to_parquet(path.with_suffix(".tmp"), index=False)
        path.with_suffix(".tmp").rename(path)
        print(f"news {month}: {len(frame):,} articles", flush=True)
    files = sorted(parts.glob("*.parquet"))
    frame = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
    frame = frame.drop_duplicates("id").sort_values(["created_at", "id"])
    frame.to_parquet(out / "news.parquet", index=False)
    write_json(out / "manifest.json", {
        "source": "Alpaca news API v1beta1 (Benzinga), GET only, no article bodies",
        "start": start, "end": end, "symbols": symbols, "rows": len(frame),
        "first": frame.created_at.min(), "last": frame.created_at.max(),
        "retrieved_at": pd.Timestamp.now(tz="UTC").isoformat(),
        "files": {"news.parquet": digest(out / "news.parquet")},
    })  # fmt: skip


class Sec:
    """GET-only SEC client at under ten requests a second."""

    def __init__(self):
        agent = os.getenv("SEC_USER_AGENT") or env_value("SEC_USER_AGENT")
        if not agent or "@" not in agent:
            raise ValueError("Set SEC_USER_AGENT in .env to a name and contact email")
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": agent, "Accept-Encoding": "gzip"})
        self.last = 0.0

    def get(self, url):
        for attempt in range(5):
            time.sleep(max(0.0, self.last + 0.15 - time.monotonic()))
            self.last = time.monotonic()
            response = self.session.get(url, timeout=60)
            if response.status_code == 404:
                return None
            if response.status_code in (403, 429) or response.status_code >= 500:
                time.sleep(2 ** (attempt + 1))
                continue
            response.raise_for_status()
            return response.json()
        raise ValueError(f"SEC request failed after retries: {url}")


def env_value(key):
    path = Path(".env")
    if not path.exists():
        return None
    for line in path.read_text().splitlines():
        if line.strip().startswith(key + "="):
            return line.split("=", 1)[1].strip().strip("\"'")
    return None


def submissions(sec, cik):
    """All filings of one company from 2015, as rows of FILING_COLUMNS plus its names."""
    body = sec.get(f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json")
    if body is None:
        return pd.DataFrame(columns=FILING_COLUMNS), {}
    chunks = [body["filings"]["recent"]]
    for extra in body["filings"].get("files", []):
        if extra.get("filingTo", "9999") >= FIRST_DAY:
            chunks.append(sec.get(f"https://data.sec.gov/submissions/{extra['name']}"))
    rows = []
    for c in chunks:
        for i, form in enumerate(c["form"]):
            if form in FORMS and FIRST_DAY <= c["filingDate"][i] <= LAST_DAY:
                rows.append({"cik": int(cik), "accession": c["accessionNumber"][i], "form": form,
                             "filing_date": c["filingDate"][i],
                             "accepted_at": c["acceptanceDateTime"][i],
                             "items": c.get("items", [""] * len(c["form"]))[i] or ""})  # fmt: skip
    names = {"name": body.get("name"), "tickers": body.get("tickers", []),
             "former_names": body.get("formerNames", [])}  # fmt: skip
    return pd.DataFrame(rows, columns=FILING_COLUMNS), names


def member_years(mask):
    """Per ticker, the first and last calendar year it was a member."""
    years = {}
    for t in mask.columns:
        on = mask.index[mask[t].to_numpy()]
        if len(on):
            years[t] = (on[0][:4], on[-1][:4])
    return years


def draft_identity(out, membership):
    """Map each membership ticker to a CIK from SEC's current ticker file, check it against
    the company's own 10-K and 10-Q years, and list what still needs a hand mapping."""
    sec = Sec()
    current = sec.get("https://www.sec.gov/files/company_tickers.json")
    by_ticker = {row["ticker"].replace("-", "."): row["cik_str"] for row in current.values()}
    _, mask = tickers(membership)
    years = member_years(mask)
    successors = json.loads(Path(GROUPS_REGISTRATION).read_text())["successors"]
    rows, unmapped = [], []
    for t, (first, last) in sorted(years.items()):
        options = [t] + [s for s, _, _ in sources_for(t)] + successors.get(t, [])
        cik = next((by_ticker[o] for o in options if o in by_ticker), None)
        if cik is None:
            unmapped.append({"ticker": t, "member_years": [first, last]})
            continue
        rows.append(check_mapping(sec, t, cik, first, last, "SEC current ticker file"))
    write_json(out, {"built": pd.Timestamp.now(tz="UTC").isoformat(), "mappings": rows,
                     "unmapped": unmapped})  # fmt: skip


def check_mapping(sec, ticker, cik, first, last, basis):
    filings, names = submissions(sec, cik)
    periodic = filings[filings.form.isin(["10-K", "10-Q"])].filing_date.str[:4]
    ok = first in set(periodic) and last in set(periodic)
    return {"ticker": ticker, "cik": int(cik), "name": names.get("name"), "basis": basis,
            "member_years": [first, last], "periodic_years_ok": bool(ok)}  # fmt: skip


SUFFIXES = {"INC", "CORP", "CORPORATION", "CO", "COMPANY", "PLC", "LTD", "LIMITED", "NV",
            "SA", "LLC", "THE", "COS", "INCORPORATED"}  # fmt: skip
NAMES = "config/sec_names.json"
HAND = "config/sec_identity_hand.json"
LOOKUP = "data/sec-cik-lookup"


def normalize(name):
    """Upper case, no punctuation, no state tags like /DE/, no legal-form words."""
    name = re.sub(r"/[A-Z]{2,3}/?", " ", name.upper())
    words = re.sub(r"[^A-Z0-9 ]", " ", name.replace("&", " AND ")).split()
    return " ".join(w for w in words if w not in SUFFIXES)


def lookup_table(sec, folder=LOOKUP):
    """SEC's list of every filer name and CIK, saved once as a snapshot."""
    folder = Path(folder)
    path = folder / "cik-lookup-data.txt"
    if not path.exists():
        folder.mkdir(parents=True, exist_ok=True)
        response = sec.session.get("https://www.sec.gov/Archives/edgar/cik-lookup-data.txt",
                                   timeout=300)  # fmt: skip
        response.raise_for_status()
        path.write_bytes(response.content)
        write_json(folder / "manifest.json", {
            "source": "https://www.sec.gov/Archives/edgar/cik-lookup-data.txt",
            "retrieved_at": pd.Timestamp.now(tz="UTC").isoformat(),
            "files": {"cik-lookup-data.txt": digest(path)}})  # fmt: skip
    table = {}
    for line in path.read_text(errors="replace").splitlines():
        name, _, rest = line.rstrip(":").rpartition(":")
        if name and rest.isdigit():
            table.setdefault(normalize(name), set()).add(int(rest))
    return table


def candidates(out, membership, names=NAMES):
    """For each hand-named ticker, every CIK whose normalized name equals a given name, with
    the years it filed a 10-K or 10-Q, for review before the hand table is written."""
    sec = Sec()
    table = lookup_table(sec)
    _, mask = tickers(membership)
    years = member_years(mask)
    result = {}
    for ticker, wanted in json.loads(Path(names).read_text())["names"].items():
        rows = []
        for want in wanted:
            for cik in sorted(table.get(normalize(want), set())):
                filings, info = submissions(sec, cik)
                periodic = sorted(set(filings[filings.form.isin(["10-K", "10-Q"])]
                                      .filing_date.str[:4]))  # fmt: skip
                rows.append({"name_given": want, "cik": cik, "sec_name": info.get("name"),
                             "periodic_years": periodic,
                             "eight_ks": int(filings.form.isin(["8-K", "8-K/A"]).sum())})  # fmt: skip
        result[ticker] = {"member_years": years.get(ticker), "candidates": rows}
    write_json(out, result)


def hand_entry(entry):
    """A hand-table CIK as (cik, from, to): from the first session on or after `from` to the
    last before `to`, either open."""
    if isinstance(entry, int):
        return entry, None, None
    return int(entry["cik"]), entry.get("from"), entry.get("to")


def build_identity(out, draft, hand=HAND):
    """The identity table: the draft's checked mappings, except tickers in the hand table,
    which take every CIK listed there, each alone or with the sessions it applies to. A
    ticker passes when its CIKs together filed a 10-K or 10-Q in its first member year and in
    its last or the year before (a company bought in January files none that year), and
    each of them did in some member year."""
    sec = Sec()
    draft = json.loads(Path(draft).read_text())
    chosen = json.loads(Path(hand).read_text())["ciks"]
    rows = [m for m in draft["mappings"] if m["ticker"] not in chosen]
    member = {m["ticker"]: m["member_years"] for m in draft["mappings"]}
    member.update({u["ticker"]: u["member_years"] for u in draft["unmapped"]})
    for ticker, ciks in sorted(chosen.items()):
        first, last = member[ticker]
        span = {str(y) for y in range(int(first), int(last) + 1)}
        found, each = set(), []
        for entry in ciks:
            cik, start, stop = hand_entry(entry)
            filings, info = submissions(sec, cik)
            periodic = set(filings[filings.form.isin(["10-K", "10-Q"])].filing_date.str[:4])
            found |= periodic
            each.append((cik, start, stop, info.get("name"), bool(periodic & span)))
        ok = (first in found and (last in found or str(int(last) - 1) in found)
              and all(e[4] for e in each))  # fmt: skip
        rows += [{"ticker": ticker, "cik": int(cik), "name": name, "basis": "hand table",
                  "from": start, "to": stop, "member_years": [first, last],
                  "periodic_years_ok": ok}
                 for cik, start, stop, name, _ in each]  # fmt: skip
    unmapped = sorted(set(member) - {m["ticker"] for m in rows})
    write_json(out, {"built": pd.Timestamp.now(tz="UTC").isoformat(), "draft": draft["built"],
                     "hand_sha256": digest(hand), "mappings": rows,
                     "without_cik": unmapped})  # fmt: skip


def download_filings(out, identity=IDENTITY):
    """Filings of every accepted CIK in the identity table."""
    out = Path(out)
    if out.exists():
        raise ValueError(f"{out} exists; a new snapshot needs a new folder")
    table = json.loads(Path(identity).read_text())
    ciks = sorted({m["cik"] for m in table["mappings"] if m["periodic_years_ok"]})
    sec = Sec()
    frames = []
    for n, cik in enumerate(ciks, 1):
        frames.append(submissions(sec, cik)[0])
        if n % 50 == 0:
            print(f"filings: {n}/{len(ciks)} companies", flush=True)
    frame = pd.concat(frames, ignore_index=True).drop_duplicates(["cik", "accession"])
    frame["accepted_at"] = pd.to_datetime(frame.accepted_at, utc=True, format="ISO8601")
    out.mkdir(parents=True)
    frame.to_parquet(out / "filings.parquet", index=False)
    write_json(out / "manifest.json", {
        "source": "SEC EDGAR submissions API, GET only, no filing documents",
        "forms": sorted(FORMS), "identity": identity, "identity_sha256": digest(identity),
        "companies": len(ciks), "rows": len(frame),
        "first": frame.filing_date.min(), "last": frame.filing_date.max(),
        "retrieved_at": pd.Timestamp.now(tz="UTC").isoformat(),
        "files": {"filings.parquet": digest(out / "filings.parquet")},
    })  # fmt: skip


def assign_sessions(times, days):
    """The session each record counts for: the first whose 15:40 New York decision time is
    after the record; NaN for a record from before the previous session's decision time,
    which belongs to a session before `days`, and NaN past the last session."""
    before = str(xc.get_calendar("XNYS").previous_session(days[0]).date())
    cutoffs = pd.DatetimeIndex([pd.Timestamp(f"{d} {DECISION}", tz=TZ) for d in [before, *days]])
    times = pd.DatetimeIndex(pd.to_datetime(times, utc=True)).tz_convert(TZ)
    pos = cutoffs.searchsorted(times, side="right")
    out = np.full(len(times), None, dtype=object)
    ok = (pos > 0) & (pos <= len(days))
    out[ok] = np.asarray(days)[pos[ok] - 1]
    return pd.Series(out, dtype="object")


# News is tagged with the symbol a company traded under when the article was published, so
# a ticker's news symbols are not always the symbols holding its bars: Alpaca files BLL's
# whole history under BALL, but its articles are tagged BLL until the rename, and WTW was
# Weight Watchers until 2019. A ticker absent here is tagged with itself. Checked 24
# October 2026 against article counts and headlines by symbol and year; the second group
# (BKNG to UAA) was missed then and found from FINRA's files, where each old symbol's last
# session is the one before the new symbol's first. AA after October 2016 is the new Alcoa.
NEWS_SYMBOLS = {
    "AABA": [("YHOO", None, "2017-06-16"), ("AABA", "2017-06-19", None)],
    "ANDV": [("TSO", None, "2017-07-31"), ("ANDV", "2017-08-01", None)],
    "APTV": [("DLPH", None, "2017-12-04"), ("APTV", "2017-12-05", None)],
    "BHGE": [("BHI", None, "2017-07-03"), ("BHGE", "2017-07-05", None)],
    "BF.B": [("BF.B", None, None), ("BF-B", None, None), ("BFB", None, None),
             ("BF/B", None, None)],
    "WYND": [("WYN", None, "2018-05-31"), ("WYND", "2018-06-01", None)],
    "ARNC": [("AA", None, "2016-10-31"), ("ARNC", "2016-11-01", None)],
    "BKNG": [("PCLN", None, "2018-02-26"), ("BKNG", "2018-02-27", None)],
    "CBRE": [("CBG", None, "2018-03-19"), ("CBRE", "2018-03-20", None)],
    "CPRI": [("KORS", None, "2018-12-31"), ("CPRI", "2019-01-02", None)],
    "IQV": [("Q", None, "2017-11-14"), ("IQV", "2017-11-15", None)],
    "JEF": [("LUK", None, "2018-05-23"), ("JEF", "2018-05-24", None)],
    "KDP": [("DPS", None, "2018-07-09"), ("KDP", "2018-07-10", None)],
    "LHX": [("HRS", None, "2019-06-28"), ("LHX", "2019-07-01", None)],
    "SPGI": [("MHFI", None, "2016-04-27"), ("SPGI", "2016-04-28", None)],
    "TPR": [("COH", None, "2017-10-30"), ("TPR", "2017-10-31", None)],
    "WELL": [("HCN", None, "2018-02-27"), ("WELL", "2018-02-28", None)],
    "UAA": [("UA", None, "2016-12-06"), ("UAA", "2016-12-07", None)],
}  # fmt: skip


def news_symbols(ticker):
    return NEWS_SYMBOLS.get(ticker, [(ticker, None, None)])


def news_flags(news, mask):
    """Sessions x tickers: number of articles that count for that session and were tagged
    with one of the ticker's news symbols in that symbol's dates, each article once."""
    days = list(mask.index)
    news = news.assign(session=assign_sessions(news.created_at, days).to_numpy())
    news = news.dropna(subset=["session"])
    tagged = news.assign(symbol=news.symbols.str.split(",")).explode("symbol")
    by_symbol = {s: g[["id", "session"]] for s, g in tagged.groupby("symbol")}
    empty = pd.DataFrame(columns=["id", "session"])
    out = pd.DataFrame(0, index=days, columns=mask.columns)
    for t in mask.columns:
        picks = []
        for s, first, last in news_symbols(t):
            g = by_symbol.get(s, empty)
            picks.append(g[(g.session >= (first or days[0])) & (g.session <= (last or LAST_DAY))])
        rows = pd.concat(picks).drop_duplicates("id")
        counts = rows.groupby("session").size()
        out[t] = counts.reindex(days, fill_value=0).to_numpy()
    return out


def filing_flags(filings, identity, mask, earnings_only=False):
    """Sessions x tickers: 8-K and 8-K/A filings that count for that session, from each CIK
    only within its mapping's sessions; with `earnings_only`, only those listing item 2.02
    (results of operations)."""
    days = list(mask.index)
    rows = filings[filings.form.isin(["8-K", "8-K/A"])]
    if earnings_only:
        rows = rows[rows["items"].str.split(",").apply(lambda items: "2.02" in items)]
    rows = rows.assign(session=assign_sessions(rows.accepted_at, days).to_numpy())
    rows = rows.dropna(subset=["session"])
    counts = rows.groupby(["session", "cik"]).size().unstack(fill_value=0)
    counts = counts.reindex(index=days, fill_value=0)
    out = pd.DataFrame(0, index=days, columns=mask.columns)
    for m in identity["mappings"]:
        if m["periodic_years_ok"] and m["ticker"] in out and m["cik"] in counts:
            within = ((out.index >= (m.get("from") or days[0]))
                      & (out.index < (m.get("to") or "9999")))  # fmt: skip
            out.loc[within, m["ticker"]] += counts.loc[within, m["cik"]].to_numpy()
    return out


def coverage(flags, mask, groups=None):
    """Per year: records counted, and the share of member-days with at least one."""
    year = mask.index.str[:4]
    on = flags.where(mask, 0)
    report = {"year": {}}
    for y in sorted(set(year)):
        m, f = mask[year == y], on[year == y]
        report["year"][y] = {"records": int(f.to_numpy().sum()),
                             "member_days": int(m.to_numpy().sum()),
                             "share_with_any": round(float((f > 0).to_numpy().sum()
                                                           / m.to_numpy().sum()), 4)}  # fmt: skip
    share = (on > 0).sum() / mask.sum().replace(0, np.nan)
    share = share.dropna()
    report["lowest_tickers"] = {t: round(float(v), 4) for t, v in share.nsmallest(25).items()}
    report["median_ticker_share"] = round(float(share.median()), 4)
    for g in groups or []:
        cols = [t for t in g["tickers"] if t in mask]
        report.setdefault("group", {})[g["name"]] = {
            y: round(float((on.loc[year == y, cols] > 0).to_numpy().sum()
                           / max(1, mask.loc[year == y, cols].to_numpy().sum())), 4)
            for y in sorted(set(year))}  # fmt: skip
    return report


def report(out, membership, news=None, filings=None, identity=IDENTITY):
    """Coverage of each finished snapshot, before any strategy return uses it."""
    groups = json.loads(Path("config/stock_groups_2016_2020.json").read_text())["groups"]
    _, mask = tickers(membership)
    result = {"decision_time": DECISION, "sessions": [mask.index[0], mask.index[-1]]}
    if news:
        frame = pd.read_parquet(Path(news) / "news.parquet")
        result["news"] = {"manifest": digest(Path(news) / "manifest.json"),
                          **coverage(news_flags(frame, mask), mask, groups)}  # fmt: skip
    if filings:
        frame = pd.read_parquet(Path(filings) / "filings.parquet")
        table = json.loads(Path(identity).read_text())
        mapped = {m["ticker"] for m in table["mappings"] if m["periodic_years_ok"]}
        result["filings"] = {
            "manifest": digest(Path(filings) / "manifest.json"),
            "member_days_without_cik": int(mask.drop(columns=list(mapped & set(mask.columns)))
                                           .to_numpy().sum()),
            "any_8k": coverage(filing_flags(frame, table, mask), mask, groups),
            "earnings_8k": coverage(filing_flags(frame, table, mask, True), mask, groups),
        }  # fmt: skip
    write_json(out, result)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    news = commands.add_parser("news")
    news.add_argument("--out", required=True)
    news.add_argument("--membership", required=True)
    news.add_argument("--start", default=FIRST_DAY)
    news.add_argument("--end", default=LAST_DAY)
    ident = commands.add_parser("identity")
    ident.add_argument("--out", required=True)
    ident.add_argument("--membership", required=True)
    cand = commands.add_parser("candidates")
    cand.add_argument("--out", required=True)
    cand.add_argument("--membership", required=True)
    cand.add_argument("--names", default=NAMES)
    final = commands.add_parser("build-identity")
    final.add_argument("--out", default=IDENTITY)
    final.add_argument("--draft", required=True)
    final.add_argument("--hand", default=HAND)
    fil = commands.add_parser("filings")
    fil.add_argument("--out", required=True)
    fil.add_argument("--identity", default=IDENTITY)
    rep = commands.add_parser("coverage")
    rep.add_argument("--out", required=True)
    rep.add_argument("--membership", required=True)
    rep.add_argument("--news")
    rep.add_argument("--filings")
    rep.add_argument("--identity", default=IDENTITY)
    args = parser.parse_args()
    if args.command == "coverage":
        report(args.out, args.membership, args.news, args.filings, args.identity)
    elif args.command == "news":
        download_news(args.out, args.membership, args.start, args.end)
    elif args.command == "identity":
        draft_identity(args.out, args.membership)
    elif args.command == "candidates":
        candidates(args.out, args.membership, args.names)
    elif args.command == "build-identity":
        build_identity(args.out, args.draft, args.hand)
    else:
        download_filings(args.out, args.identity)


if __name__ == "__main__":
    main()
