"""SEC company numbers (CIKs) for listed-universe securities, dated by each security's span.

`listed_universe` has no company identity, so filing rules cannot run on it. For each part of
each security that is ever a member (one symbol of a chain of symbol changes), this finds the
one SEC registrant that filed periodic reports while the part traded. Candidates come from
SEC's current ticker file, only for parts still trading on the last session, and from EDGAR's
list of every entity name with its CIK, by normalised name or, failing that, by the same set
of words (EDGAR writes "SMITH A O CORP" for A. O. Smith).

Periodic reports (10-K, 10-Q, 20-F, 40-F) count from a part's first bar to 100 days after its
last, so a final report counts. A name candidate passes when it filed one and its current or a
former EDGAR name agrees with one of the part's Nasdaq Trader names; the current-ticker
candidate passes on its filings alone, since SEC's own file names it. A part is mapped when
one candidate passes. When several pass, the ticker candidate is taken only if every passing
candidate files across the whole span (a parent and a subsidiary that report jointly);
otherwise the part is ambiguous and is not guessed. A mapping covers only the part's span
within 120 days of the first and last periodic report found (400 for a filer of annual
reports only), and the rest of the part is unmapped. The 8-K flag is dated by year, since a
filer can move between 8-Ks and foreign forms. Every request is a GET to SEC's public hosts
with the contact line SEC asks for, under ten a second. Nothing after 2025 is read.
"""

import argparse
import json
import os
import re
import time
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from intraday_research import listed_universe as lu
from intraday_research.event_flags import FILING_COLUMNS, IDENTITY, Sec
from intraday_research.market_data import digest, write_json
from intraday_research.stock_groups import sessions
from intraday_research.stock_universe import LAST_DAY

TICKERS = "https://www.sec.gov/files/company_tickers_exchange.json"
LOOKUP = "https://www.sec.gov/Archives/edgar/cik-lookup-data.txt"
SUBMISSIONS = "https://data.sec.gov/submissions/{name}"
FIRST_DAY = "2015-01-01"
NAME_LOOKBACK_DAYS = 400  # snapshots from before a part's first bar that still name it
AFTER_LAST_DAYS = 100  # a final 10-K or 20-F comes after the last bar
COVER_DAYS = 120  # a mapping reaches this far from the first and last periodic report
ANNUAL_COVER_DAYS = 400  # the same for a filer of annual reports only, a year apart
QUARTERLY = {"10-Q", "10-Q/A"}
PERIODIC = {"10-K", "10-K/A", "10-KT", "10-Q", "10-Q/A", "20-F", "20-F/A", "40-F", "40-F/A"}
EIGHT_K = {"8-K", "8-K/A"}
SIX_K = {"6-K", "6-K/A"}
FILING_FORMS = {"8-K", "8-K/A", "10-K", "10-Q", "6-K"}
PAR = r"(?:no\s+)?par\s+value(?:\s+\$?[\d.,]+)?|\$?[\d.,]+\s+par\s+value"
CLASS = (r"\b(common shares of beneficial interest|shares of beneficial interest|"
         r"beneficial interest|common stock|common shares?|ordinary shares?|class [a-z]|"
         r"series [a-z]|new|subordinate voting|voting|american depositary shares?|"
         r"american depositary receipts?|american depository receipts?|depositary shares?|"
         r"ads|adr|shares?|units?)\b")  # fmt: skip
SUFFIX = (r"\b(sab de cv|sa de cv|de cv|inc|incorporated|corp|corporation|co|company|ltd|"
          r"limited|plc|holdings?|group|sa|nv|spa|ab|asa|oyj|kgaa|lp|llc|ag|se|the)\b")  # fmt: skip


# Names


def norm(name, nasdaq=False):
    """A company name reduced for exact matching: lower case, without EDGAR's state and status
    tags (/DE/, /NEW), parentheses, par-value wording, apostrophes, punctuation, share-class
    words (removed until none is left) and company suffixes. Runs of single letters join
    (N.V., S.p.A., A. O.), "intl" reads as "international" and "aktiengesellschaft" as "ag".
    Nasdaq Trader's "Name - Common Stock" loses the part after the dash."""
    n = (name or "").lower()
    if nasdaq:
        n = re.sub(r"\s+-\s+.*$", "", n)
    n = re.sub(r"\([^)]*\)", " ", n)
    n = re.sub(PAR, " ", n)
    n = re.sub(r"\s*/[a-z]{2,4}\b/?", " ", n)
    n = re.sub(r"['’`]", "", n).replace("&", " and ")
    n = " ".join(re.sub(r"[^\w\s]", " ", n).split())
    n = re.sub(r"\b(?:[a-z] )+[a-z]\b", lambda m: m.group(0).replace(" ", ""), n)
    n = re.sub(r"\bintl\b", "international", n)
    n = re.sub(r"\baktiengesellschaft\b", "ag", n)
    while (m := " ".join(re.sub(CLASS, " ", n).split())) != n:
        n = m
    return " ".join(re.sub(SUFFIX, " ", n).split())


def words(key):
    """The fallback key: a normalised name's distinct words in sorted order."""
    return " ".join(sorted(set(key.split())))


def lookup_index(text):
    """({normalised name: CIKs}, {its words: CIKs}) from cik-lookup-data.txt ("NAME:CIK:")."""
    exact, by_words = defaultdict(set), defaultdict(set)
    for line in text.splitlines():
        if line.count(":") < 2:
            continue
        name, cik = line.rstrip(":").rsplit(":", 1)
        key = norm(name)
        if key and cik.isdigit():
            exact[key].add(int(cik))
            by_words[words(key)].add(int(cik))
    return exact, by_words


def ticker_index(body):
    """{symbol with a dot for classes: CIKs} from company_tickers_exchange.json."""
    out = defaultdict(set)
    fields = body["fields"]
    for row in body["data"]:
        r = dict(zip(fields, row))
        if r["ticker"]:
            out[r["ticker"].replace("-", ".").upper()].add(int(r["cik"]))
    return out


def agreement(names, body):
    """How a candidate's EDGAR names agree with a part's names: "name" or "former name",
    with " (words)" when only the word sets agree; None when neither does."""
    keys = {norm(n, nasdaq=True) for n in names} - {""}
    ws = {words(k) for k in keys}
    current, former = (
        norm(body.get("name")),
        [norm(x.get("name")) for x in body.get("formerNames", [])],
    )
    if current in keys:
        return "name"
    if any(f in keys for f in former):
        return "former name"
    if current and words(current) in ws:
        return "name (words)"
    if any(f and words(f) in ws for f in former):
        return "former name (words)"
    return None


# Securities


def ever_members(securities, snapshots, bars, changes):
    """One row per part of each security that is ever a member (security, symbol, its first
    and last traded bar, its Nasdaq Trader names from snapshots near its span), and the
    member sessions of each security. The universe is rebuilt and checked against
    `securities` (the report's table)."""
    days = sessions("2016-01-04", LAST_DAY)
    table = lu.symbol_table(snapshots)
    ch, sp = lu.read_changes([changes])
    b, span, history, _ = lu.securities(pd.read_parquet(Path(bars) / "bars.parquet"), table,
                                        days, ch, sp)  # fmt: skip
    member = lu.universe(b, span, history, days)[0]
    ever = member.columns[member.any().to_numpy()]
    given = pd.read_parquet(securities)
    cols = ["symbols", "first", "last"]
    if not given.reindex(ever)[cols].equals(span.loc[ever, cols]):
        raise ValueError(f"{securities} does not match the universe rebuilt from its inputs")
    every = b.groupby(["security", "symbol"]).date.agg(first="min", last="max").reset_index()
    parts = every[every.security.isin(ever)].sort_values(["security", "first"])
    ends = {s: sorted(g["last"]) for s, g in every.groupby("symbol")}
    by_symbol = {s: g for s, g in table.groupby("symbol")}
    names = []
    for p in parts.itertuples(index=False):
        g = by_symbol.get(p.symbol)
        lo = name_window(p.first, [e for e in ends[p.symbol] if e < p.first])
        sel = [] if g is None else g.name[(g.created >= lo) & (g.created <= p.last)]
        names.append("|".join(sorted(set(sel))))
    on = member[ever].stack()
    on = on[on].index
    days_on = pd.DataFrame({"date": on.get_level_values(0), "security": on.get_level_values(1)})
    return parts.assign(names=names).reset_index(drop=True), days_on, days[-1]


def name_window(first, earlier_ends):
    """The first snapshot date that can name a part: up to NAME_LOOKBACK_DAYS before its first
    bar, but after the last bar of any earlier holder of the same symbol."""
    lo = shift(first, -NAME_LOOKBACK_DAYS)
    if earlier_ends:
        lo = max(lo, shift(max(earlier_ends), 1))
    return lo


def candidates(parts, tickers, lookup, last_day):
    """{part index: {cik: "ticker", "name" or "words"}}: the current-ticker CIK for a part
    trading on the last session, and every CIK whose EDGAR name normalises like one of the
    part's names, or has the same words."""
    exact, by_words = lookup
    out = {}
    for i, p in parts.iterrows():
        found = {}
        for n in filter(None, p.names.split("|")):
            key = norm(n, nasdaq=True)
            for cik in by_words.get(words(key), ()) if key else ():
                found.setdefault(cik, "words")
            for cik in exact.get(key, ()):
                found[cik] = "name"
        if p["last"] == last_day:
            for cik in tickers.get(p.symbol, ()):
                found[cik] = "ticker"
        out[i] = found
    return out


# Filings


def shift(day, n):
    return (date.fromisoformat(day) + timedelta(days=n)).isoformat()


def filings(body, pages):
    """(form, filing date) pairs from a submissions body and its older pages."""
    rows = [body["filings"]["recent"]] + list(pages)
    return [(f, d) for r in rows for f, d in zip(r["form"], r["filingDate"])]


def evaluate(names, lo, hi, body, pages):
    """A candidate against a part from `lo` to `hi`: its periodic forms and their first and
    last dates from `lo` to 100 days after `hi` (not past 2025), how its EDGAR names agree
    with the part's, and all its (form, date) pairs."""
    every = filings(body, pages)
    end = min(shift(hi, AFTER_LAST_DAYS), LAST_DAY)
    dates = sorted(d for f, d in every if f in PERIODIC and lo <= d <= end)
    forms = sorted({f for f, d in every if f in PERIODIC and lo <= d <= end})
    return {"periodic": forms, "first": dates[0] if dates else None,
            "last": dates[-1] if dates else None, "how": agreement(names, body), "all": every}  # fmt: skip


def cover(e):
    """How far a candidate's reports reach: ANNUAL_COVER_DAYS when its periodic forms in the
    window are annual only (10-K, 20-F, 40-F), else COVER_DAYS."""
    return COVER_DAYS if set(e["periodic"]) & QUARTERLY else ANNUAL_COVER_DAYS


def covers(e, lo, hi):
    """Its periodic reports start within its cover of `lo` and run to within it of `hi`."""
    return e["first"] <= shift(lo, cover(e)) and e["last"] >= shift(hi, -cover(e))


def decide(part, found, load):
    """(status, row or None, passing CIKs) for one part; `load(cik)` gives (body, pages) or
    None. Status is mapped, partly mapped (the mapping covers only part of the span),
    ambiguous or none."""
    names = [n for n in part["names"].split("|") if n]
    lo, hi = part["first"], part["last"]
    passing = {}
    for cik, source in sorted(found.items()):
        got = load(cik)
        if got is None:
            continue
        e = evaluate(names, lo, hi, *got)
        if e["periodic"] and (e["how"] or source == "ticker"):
            passing[cik] = (source, got[0].get("name"), e)
    if len(passing) > 1:
        tick = [c for c, (s, _, _) in passing.items() if s == "ticker"]
        if len(tick) == 1 and all(covers(e, lo, hi) for _, _, e in passing.values()):
            passing = {tick[0]: passing[tick[0]]}
    if len(passing) != 1:
        return ("ambiguous" if passing else "none"), None, sorted(passing)
    cik, (source, name, e) = next(iter(passing.items()))
    start, stop = max(lo, shift(e["first"], -cover(e))), min(hi, shift(e["last"], cover(e)))
    inside = [(f, d) for f, d in e["all"] if start <= d <= stop]
    years_8k = sorted({d[:4] for f, d in inside if f in EIGHT_K})
    row = {"security": part["security"], "symbol": part["symbol"], "cik": cik,
           "from": start, "to": stop, "name": name,
           "method": "ticker" if source == "ticker" else e["how"],
           "periodic_forms": ",".join(e["periodic"]), "files_8k": bool(years_8k),
           "years_8k": ",".join(years_8k),
           "years_6k": ",".join(sorted({d[:4] for f, d in inside if f in SIX_K}))}  # fmt: skip
    return ("mapped" if (start, stop) == (lo, hi) else "partly mapped"), row, [cik]


def filing_rows(cik, body, pages):
    """Rows of event_flags.FILING_COLUMNS for FILING_FORMS filed in 2015-2025, parsed as
    event_flags.submissions does."""
    rows = []
    for c in [body["filings"]["recent"]] + list(pages):
        for i, form in enumerate(c["form"]):
            if form in FILING_FORMS and FIRST_DAY <= c["filingDate"][i] <= LAST_DAY:
                rows.append({"cik": int(cik), "accession": c["accessionNumber"][i], "form": form,
                             "filing_date": c["filingDate"][i],
                             "accepted_at": c["acceptanceDateTime"][i],
                             "items": c.get("items", [""] * len(c["form"]))[i] or ""})  # fmt: skip
    return rows


# Commands


def fetch_text(sec, url, path):
    """Save one SEC file as it comes, under the client's rate limit."""
    for attempt in range(5):
        time.sleep(max(0.0, sec.last + 0.15 - time.monotonic()))
        sec.last = time.monotonic()
        r = sec.session.get(url, timeout=600)
        if r.status_code in (403, 429) or r.status_code >= 500:
            time.sleep(2 ** (attempt + 1))
            continue
        r.raise_for_status()
        path.write_bytes(r.content)
        return
    raise ValueError(f"SEC request failed after retries: {url}")


def pages_needed(body):
    return [f["name"] for f in (body or {}).get("filings", {}).get("files", [])
            if f["filingTo"] >= FIRST_DAY and f["filingFrom"] <= LAST_DAY]  # fmt: skip


def load_saved(folder, cik):
    path = Path(folder) / "submissions" / f"CIK{cik:010d}.json"
    if not path.exists():
        return None
    body = json.loads(path.read_text())
    if body is None:
        return None
    sub = Path(folder) / "submissions"
    pages = [json.loads((sub / n).read_text()) for n in pages_needed(body) if (sub / n).exists()]
    return body, pages


def indexes(folder):
    folder = Path(folder)
    tickers = ticker_index(json.loads((folder / "company_tickers_exchange.json").read_text()))
    lookup = lookup_index((folder / "cik-lookup-data.txt").read_text(encoding="latin-1"))
    return tickers, lookup


def download(out, securities, snapshots, bars, changes, reuse=None):
    """The two SEC lists, the ever-member parts and member sessions, and the submissions of
    every candidate CIK with the older pages that reach 2015-2025; a saved file is kept, so a
    stopped run resumes. With `reuse`, files already saved in that folder are hard-linked in
    instead of fetched again, and the manifest says so. The manifest is written last."""
    out = Path(out)
    if (out / "manifest.json").exists():
        raise ValueError(f"{out} is complete; a new snapshot needs a new folder")
    sub = out / "submissions"
    sub.mkdir(parents=True, exist_ok=True)
    if reuse:
        reuse = Path(reuse)
        for src in [reuse / "company_tickers_exchange.json", reuse / "cik-lookup-data.txt",
                    *sorted((reuse / "submissions").iterdir())]:  # fmt: skip
            dst = out / src.relative_to(reuse)
            if not dst.exists():
                os.link(src, dst)
    sec = Sec()
    for url in (TICKERS, LOOKUP):
        path = out / url.rsplit("/", 1)[1]
        if not path.exists():
            fetch_text(sec, url, path)
    parts, days_on, last_day = ever_members(securities, snapshots, bars, changes)
    parts.to_parquet(out / "parts.parquet", index=False)
    days_on.to_parquet(out / "members.parquet", index=False)
    tickers, lookup = indexes(out)
    found = candidates(parts, tickers, lookup, last_day)
    ciks = sorted({c for f in found.values() for c in f})
    pages = 0
    for n, cik in enumerate(ciks):
        path = sub / f"CIK{cik:010d}.json"
        if not path.exists():
            path.write_text(json.dumps(sec.get(SUBMISSIONS.format(name=path.name))))
        for name in pages_needed(json.loads(path.read_text())):
            if not (sub / name).exists():
                (sub / name).write_text(json.dumps(sec.get(SUBMISSIONS.format(name=name))))
            pages += 1
        if n % 500 == 0:
            print(f"submissions: {n}/{len(ciks)}", flush=True)
    files = sorted(p for p in out.rglob("*") if p.is_file() and p.name != "manifest.json")
    saved = [p for p in files if p.name not in ("parts.parquet", "members.parquet")]
    # a hard link shares its inode with the reused folder's file; anything else was fetched here
    linked = [p for p in saved if reuse and (reuse / p.relative_to(out)).exists()
              and os.stat(p).st_ino == os.stat(reuse / p.relative_to(out)).st_ino]  # fmt: skip
    write_json(out / "manifest.json", {
        "source": {"tickers": TICKERS, "names": LOOKUP, "submissions": SUBMISSIONS},
        "securities": str(securities), "securities_sha256": digest(securities),
        "parts": len(parts), "ever_member_securities": int(parts.security.nunique()),
        "member_days": len(days_on), "candidate_ciks": len(ciks), "submission_pages": pages,
        "fetched_files": len(saved) - len(linked),
        "reused": ({"folder": str(reuse), "hard_linked_files": len(linked),
                    "note": "files saved there earlier, not fetched again"} if reuse else None),
        "retrieved_at": pd.Timestamp.now(tz="UTC").isoformat(),
        "files": {str(p.relative_to(out)): digest(p) for p in files}})  # fmt: skip


def build(identity, out):
    """identity.parquet (one row per mapped part) and identity.status.parquet (every part)."""
    identity, out = Path(identity), Path(out)
    if not (identity / "manifest.json").exists():
        raise ValueError(f"{identity} has no manifest; the download did not finish")
    parts = pd.read_parquet(identity / "parts.parquet")
    tickers, lookup = indexes(identity)
    found = candidates(parts, tickers, lookup, sessions("2016-01-04", LAST_DAY)[-1])
    cache = {}

    def load(cik):
        if cik not in cache:
            cache[cik] = load_saved(identity, cik)
        return cache[cik]

    rows, status = [], []
    for i, p in parts.iterrows():
        st, row, passing = decide(p, found[i], load)
        if row:
            rows.append(row)
        status.append({"security": p.security, "symbol": p.symbol, "first": p["first"],
                       "last": p["last"], "status": st, "candidates": len(found[i]),
                       "passing": ",".join(map(str, passing)), "names": p.names})  # fmt: skip
    out.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_parquet(out, index=False)
    pd.DataFrame(status).to_parquet(out.with_suffix(".status.parquet"), index=False)


def write_filings(identity, build_path, out):
    """filings.parquet for every mapped CIK from the saved submissions; a needed page that was
    not saved is fetched into `out/pages/` and listed in the manifest."""
    identity, out = Path(identity), Path(out)
    if out.exists():
        raise ValueError(f"{out} exists; a new snapshot needs a new folder")
    mapped = pd.read_parquet(build_path)
    ciks = sorted(set(mapped.cik.astype(int)))
    missing, sec, frames = [], None, []
    for cik in ciks:
        body = json.loads((identity / "submissions" / f"CIK{cik:010d}.json").read_text())
        pages = []
        for name in pages_needed(body):
            path = identity / "submissions" / name
            if not path.exists():
                path = out / "pages" / name
                if not path.exists():
                    sec = sec or Sec()
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(json.dumps(sec.get(SUBMISSIONS.format(name=name))))
                missing.append(name)
            pages.append(json.loads(path.read_text()))
        frames.append(pd.DataFrame(filing_rows(cik, body, pages), columns=FILING_COLUMNS))
    frame = pd.concat(frames, ignore_index=True).drop_duplicates(["cik", "accession"])
    frame["accepted_at"] = pd.to_datetime(frame.accepted_at, utc=True, format="ISO8601")
    eight = frame[frame.form.isin(EIGHT_K)]
    out.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(out / "filings.parquet", index=False)
    write_json(out / "manifest.json", {
        "source": "SEC EDGAR submissions saved in the identity folder; no filing documents",
        "identity_folder": str(identity), "identity_manifest_sha256": digest(identity / "manifest.json"),
        "identity_build": str(build_path), "identity_build_sha256": digest(build_path),
        "forms": sorted(FILING_FORMS), "companies": len(ciks), "rows": len(frame),
        "first": frame.filing_date.min(), "last": frame.filing_date.max(),
        "rows_by_year": frame.filing_date.str[:4].value_counts().sort_index().to_dict(),
        "rows_by_form": frame.form.value_counts().to_dict(),
        "share_8k_empty_items": round(float((eight["items"] == "").mean()), 4) if len(eight) else None,
        "pages_missing_from_identity": missing,
        "built_at": pd.Timestamp.now(tz="UTC").isoformat(),
        "files": {str(p.relative_to(out)): digest(p) for p in sorted(out.rglob("*"))
                  if p.is_file() and p.name != "manifest.json"}})  # fmt: skip


def report(mapped, status, hand, days_on, last_day):
    """Coverage by part, security and member-day; agreement with the hand-checked S&P map;
    foreign and no-8-K filers by year; the member-days a filing rule can see; dual-class
    pairs; mappings by word set; and examples of ambiguous and unmapped parts."""
    years = [str(y) for y in range(2016, int(last_day[:4]) + 1)]
    ok = status.status.isin(["mapped", "partly mapped"])
    sec_status = status.assign(ok=ok, full=status.status == "mapped").groupby("security").agg(
        full=("full", "all"), any=("ok", "any"))  # fmt: skip
    by_t = defaultdict(list)
    for m in hand:
        by_t[m["ticker"]].append(m)
    agree = {"parts_with_hand_mapping": 0, "mapped": 0, "same_cik": 0, "ambiguous": 0, "none": 0}
    agree_years = dict(agree)
    differ, differ_years = [], []
    cik_of = {(r.security, r.symbol): r.cik for r in mapped.itertuples(index=False)}

    def window(m, member_only):
        """A hand mapping's dates; with `member_only`, only its S&P member years, since the hand map
        names a company by its later ticker and the same symbol can mean another company."""
        lo, hi = m.get("from") or "0000", m.get("to") or "9999"
        if member_only and m.get("member_years"):
            lo, hi = (
                max(lo, f"{m['member_years'][0]}-01-01"),
                min(hi, f"{m['member_years'][1]}-12-31"),
            )
        return lo, hi

    for member_only, tally, diffs in ((False, agree, differ), (True, agree_years, differ_years)):
        for p in status.itertuples(index=False):
            ms = [m for m in by_t.get(p.symbol, [])
                  if window(m, member_only)[0] <= p.last and window(m, member_only)[1] > p.first]  # fmt: skip
            if not ms:
                continue
            tally["parts_with_hand_mapping"] += 1
            if p.status in ("ambiguous", "none"):
                tally[p.status] += 1
                continue
            tally["mapped"] += 1
            got = cik_of[(p.security, p.symbol)]
            if got in {int(m["cik"]) for m in ms}:
                tally["same_cik"] += 1
            else:
                diffs.append(f"{p.security} {p.symbol} {p.first}..{p.last}: {got} against "
                             f"{sorted(int(m['cik']) for m in ms)}")  # fmt: skip
    no8k = {}
    for y in years:
        live = mapped[(mapped["from"] <= f"{y}-12-31") & (mapped["to"] >= f"{y}-01-01")]
        has8 = live.years_8k.str.contains(y)
        has6 = live.years_6k.str.contains(y)
        no8k[y] = {"mapped_parts": len(live), "no_8k_6k_filer": int((~has8 & has6).sum()),
                   "no_8k_or_6k": int((~has8 & ~has6).sum())}  # fmt: skip
    cov = days_on.merge(mapped[["security", "from", "to", "years_8k"]], on="security", how="left")
    cov = cov[(cov.date >= cov["from"]) & (cov.date <= cov["to"])]
    cov = cov.assign(sees=[d[:4] in y.split(",") for d, y in zip(cov.date, cov.years_8k)])
    cov = cov.groupby(["security", "date"]).sees.any().reset_index()
    total = days_on.groupby(days_on.date.str[:4]).size()
    mapped_days = cov.groupby(cov.date.str[:4]).size().reindex(total.index, fill_value=0)
    seen_days = cov[cov.sees].groupby(cov.date.str[:4]).size().reindex(total.index, fill_value=0)
    days = {y: {"member_days": int(total[y]), "mapped": round(float(mapped_days[y] / total[y]), 4),
                "mapped_and_files_8k": round(float(seen_days[y] / total[y]), 4)}
            for y in total.index}  # fmt: skip
    dual = []
    for cik, g in mapped.groupby("cik"):
        g = g.sort_values("from")
        for a, b in zip(g.itertuples(index=False), g.iloc[1:].itertuples(index=False)):
            if a.security != b.security and b[3] <= a.to:
                dual.append(f"{cik}: {a.symbol} {a[3]}..{a.to} and {b.symbol} {b[3]}..{b.to}")
    by_words = mapped[mapped.method.fillna("").str.contains("words")]

    def examples(st):
        s = status[status.status == st].head(15)
        return [f"{r.security} {r.symbol} {r.first}..{r.last} names={r.names.split('|')[:2]} "
                f"candidates={r.candidates} passing={r.passing}" for r in s.itertuples(index=False)]  # fmt: skip

    return {
        "ever_member_securities": int(status.security.nunique()), "parts": len(status),
        "parts_by_status": status.status.value_counts().to_dict(),
        "securities": {"every part fully mapped": int(sec_status.full.sum()),
                       "some mapping": int((sec_status["any"] & ~sec_status.full).sum()),
                       "no mapping": int((~sec_status["any"]).sum())},
        "member_days": {"total": int(total.sum()), "mapped": round(float(mapped_days.sum() / total.sum()), 4),
                        "mapped_and_files_8k": round(float(seen_days.sum() / total.sum()), 4),
                        "by_year": days},
        "mapped_by_method": mapped.method.value_counts().to_dict() if len(mapped) else {},
        "hand_map_agreement_by_symbol": agree, "hand_map_differences_by_symbol": differ,
        "hand_map_agreement_in_member_years": agree_years,
        "hand_map_differences_in_member_years": differ_years,
        "no_8k_by_year": no8k, "dual_class_shared_cik": dual[:40], "dual_class_count": len(dual),
        "word_set_mappings": len(by_words),
        "word_set_examples": [f"{r.security} {r.symbol} -> {r.cik} {r.name!r} ({r.method})"
                              for r in by_words.head(15).itertuples(index=False)],
        "ambiguous_examples": examples("ambiguous"), "none_examples": examples("none"),
        "partly_mapped_examples": examples("partly mapped"),
    }  # fmt: skip


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    get = commands.add_parser("download")
    get.add_argument("--out", required=True)
    get.add_argument("--securities", required=True)
    get.add_argument("--snapshots", required=True)
    get.add_argument("--bars", default="data/listed-daily-2016-2025b")
    get.add_argument("--changes", default="data/alpaca-corporate-actions-2015-2025")
    get.add_argument("--reuse")
    make = commands.add_parser("build")
    make.add_argument("--identity", required=True)
    make.add_argument("--out", required=True)
    rep = commands.add_parser("report")
    rep.add_argument("--identity", required=True)
    rep.add_argument("--build", required=True)
    rep.add_argument("--out", required=True)
    fil = commands.add_parser("filings")
    fil.add_argument("--identity", required=True)
    fil.add_argument("--build", required=True)
    fil.add_argument("--out", required=True)
    args = parser.parse_args()
    if args.command == "download":
        download(args.out, args.securities, args.snapshots, args.bars, args.changes, args.reuse)
    elif args.command == "build":
        build(args.identity, args.out)
    elif args.command == "filings":
        write_filings(args.identity, args.build, args.out)
    else:
        path = Path(args.build)
        mapped = pd.read_parquet(path)
        status = pd.read_parquet(path.with_suffix(".status.parquet"))
        hand = json.loads(Path(IDENTITY).read_text())["mappings"]
        days_on = pd.read_parquet(Path(args.identity) / "members.parquet")
        write_json(args.out, {"build_sha256": digest(path),
                              **report(mapped, status, hand, days_on,
                                       sessions("2016-01-04", LAST_DAY)[-1])})  # fmt: skip


if __name__ == "__main__":
    main()
