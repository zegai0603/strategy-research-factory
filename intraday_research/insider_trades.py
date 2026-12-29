"""SEC insider transactions (Forms 3, 4 and 5) for 2015-2025, as one table of Form 4 lines.

The source is SEC's Insider Transactions Data Sets: one zip a quarter, by filing date, built
from the XML of every Form 3, 4 and 5. `download` saves the 44 zips for 2015Q1-2025Q4 as they
come, and the EDGAR submissions of every listed-identity issuer not already saved, with their
older pages. `build` keeps the non-derivative transaction lines of Forms 4 and 4/A, one row a
line. A filing with several reporting owners (a fund and its manager, say) carries its lines
once, under the owner SEC's data set lists first (not always the XML's first), with the
owner count and every owner's CIK alongside. The data set stores shares and prices to the
cent, so a sub-cent average price in the XML is rounded.
Each row's acceptance time comes from the issuer's submissions, joined by accession. A 4/A
names the date of the filing it amends; when exactly one Form 4 of the same issuer and first
owner was filed that day, its accession is given too. `report` checks the table against
EDGAR and counts what a filing rule on the listed universe would see. Every request is a GET
to SEC's public hosts with the contact line SEC asks for, under ten a second. Nothing from
2026 is read.
"""

import argparse
import io
import json
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import exchange_calendars as xc
import numpy as np
import pandas as pd

from intraday_research import listed_identity as li
from intraday_research.event_flags import TZ, Sec, assign_sessions
from intraday_research.market_data import digest, write_json
from intraday_research.stock_groups import sessions

OUT = "data/sec-insider-2015-2025"
URL = "https://www.sec.gov/files/structureddata/data/insider-transactions-data-sets/{q}_form345.zip"
QUARTERS = [f"{y}q{k}" for y in range(2015, 2026) for k in range(1, 5)]
TABLES = ["SUBMISSION", "REPORTINGOWNER", "NONDERIV_TRANS", "FOOTNOTES"]
SAVED = ["data/sec-identity-listed-2026c", "data/sec-filings-2015-2025b"]
IDENTITY = "data/listed-identity-2026c/identity.parquet"
MEMBERS = "data/sec-identity-listed-2026c/members.parquet"
FORMS = {"4", "4/A"}
ROLES = {"director": "Director", "officer": "Officer", "ten_percent_owner": "TenPercentOwner",
         "other": "Other"}  # fmt: skip
FLAG = {"1": True, "true": True, "0": False, "false": False}


# Download


def download(out=OUT, identity=IDENTITY, saved=SAVED):
    """The quarterly zips, then submissions for mapped issuers missing from `saved`. A file
    already saved is kept, so a stopped run resumes; the manifest is written last."""
    out = Path(out)
    if (out / "manifest.json").exists():
        raise ValueError(f"{out} is complete; a new snapshot needs a new folder")
    raw = out / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    sec = Sec()
    zips = {}
    for q in QUARTERS:
        path = raw / f"{q}_form345.zip"
        if not path.exists():
            li.fetch_text(sec, URL.format(q=q), path)
        with zipfile.ZipFile(path) as z:
            missing = {f"{t}.tsv" for t in TABLES} - set(z.namelist())
        if missing:
            raise ValueError(f"{path} lacks {sorted(missing)}; the data set is incomplete")
        zips[q] = {"url": URL.format(q=q), "bytes": path.stat().st_size, "sha256": digest(path)}
        print(f"zip {q}: {zips[q]['bytes']:,} bytes", flush=True)
    sub = out / "submissions"
    sub.mkdir(exist_ok=True)
    fetched = []
    for cik in sorted(set(pd.read_parquet(identity).cik.astype(int))):
        name = f"CIK{cik:010d}.json"
        if any((Path(f) / "submissions" / name).exists() for f in saved):
            continue
        if not (sub / name).exists():
            li.fetch_text(sec, f"https://data.sec.gov/submissions/{name}", sub / name)
        fetched.append(name)
        for page in li.pages_needed(json.loads((sub / name).read_text())):
            if not (sub / page).exists():
                li.fetch_text(sec, f"https://data.sec.gov/submissions/{page}", sub / page)
            fetched.append(page)
    write_json(out / "manifest.json", {
        "source": "SEC Insider Transactions Data Sets (Forms 3, 4, 5), quarterly by filing date",
        "page": "https://www.sec.gov/data-research/sec-markets-data/insider-transactions-data-sets",
        "quarters": zips, "submissions_reused_from": saved,
        "submissions_fetched": len(fetched), "identity": identity,
        "identity_sha256": digest(identity),
        "retrieved_at": pd.Timestamp.now(tz="UTC").isoformat(),
        "submission_files": {f"submissions/{n}": digest(sub / n) for n in sorted(set(fetched))}})  # fmt: skip


# Build


def read_quarter(path):
    """The four tables of one zip, every field as text."""
    with zipfile.ZipFile(path) as z:
        return {t: pd.read_csv(io.BytesIO(z.read(f"{t}.tsv")), sep="\t", dtype=str,
                               keep_default_na=False, quoting=3, encoding_errors="replace")
                for t in TABLES}  # fmt: skip


def day(text):
    return pd.to_datetime(text, format="%d-%b-%Y", errors="coerce").dt.strftime("%Y-%m-%d")


def number(text):
    return pd.to_numeric(text, errors="coerce")


def parse(sub, owners, trans, notes):
    """One row per non-derivative transaction line of a Form 4 or 4/A."""
    acc = "ACCESSION_NUMBER"
    sub = sub[sub.DOCUMENT_TYPE.isin(FORMS)].drop_duplicates(acc)
    g = owners.groupby(acc, sort=False)
    first = g.first()
    who = pd.DataFrame({"reporter_cik": number(first.RPTOWNERCIK).astype("Int64"),
                        "reporter_name": first.RPTOWNERNAME,
                        "officer_title": first.RPTOWNER_TITLE,
                        "reporters": g.size(),
                        "reporter_ciks": g.RPTOWNERCIK.agg(
                            lambda s: ";".join(str(int(c)) for c in s if c))})  # fmt: skip
    rel = first.RPTOWNER_RELATIONSHIP.str.split(",")
    for col, word in ROLES.items():
        who[col] = rel.apply(lambda r, w=word: w in r)
    t = trans.merge(sub, on=acc).merge(who, left_on=acc, right_index=True, how="left")
    fn = [c for c in trans.columns if c.endswith("_FN")]
    ids = t[fn].apply(lambda r: sorted({i.strip() for v in r for i in v.split(",") if i.strip()}),
                      axis=1) if fn else pd.Series([[]] * len(t), index=t.index)  # fmt: skip
    text = {(a, i): x for a, i, x in zip(notes[acc], notes.FOOTNOTE_ID, notes.FOOTNOTE_TXT)}
    shares, price = number(t.TRANS_SHARES), number(t.TRANS_PRICEPERSHARE)
    aff = t.AFF10B5ONE if "AFF10B5ONE" in t else pd.Series("", index=t.index)
    out = pd.DataFrame({
        "accession": t[acc], "line_sk": number(t.NONDERIV_TRANS_SK).astype("Int64"),
        "form": t.DOCUMENT_TYPE, "issuer_cik": number(t.ISSUERCIK).astype("Int64"),
        "issuer_symbol": t.ISSUERTRADINGSYMBOL, "filing_date": day(t.FILING_DATE),
        "period_of_report": day(t.PERIOD_OF_REPORT), "original_date": day(t.DATE_OF_ORIG_SUB),
        "reporter_cik": t.reporter_cik, "reporter_name": t.reporter_name,
        "director": t.director, "officer": t.officer, "ten_percent_owner": t.ten_percent_owner,
        "other": t.other, "officer_title": t.officer_title, "reporters": t.reporters,
        "reporter_ciks": t.reporter_ciks, "security_title": t.SECURITY_TITLE,
        "trans_date": day(t.TRANS_DATE), "trans_code": t.TRANS_CODE,
        "acquired_disposed": t.TRANS_ACQUIRED_DISP_CD, "shares": shares, "price": price,
        "value": shares * price, "shares_after": number(t.SHRS_OWND_FOLWNG_TRANS),
        "direct_indirect": t.DIRECT_INDIRECT_OWNERSHIP,
        "rule_10b5_1": aff.str.lower().map(FLAG).astype("boolean"),
        "footnotes": [" | ".join(text.get((a, i), "") for i in ii) for a, ii in zip(t[acc], ids)]})  # fmt: skip
    return out.reset_index(drop=True)


def dedup(rows):
    """A line listed in two quarterly sets (same accession and line key) is kept once; equal
    lines of one filing with different keys are separate trades and stay."""
    return rows.drop_duplicates(["accession", "line_sk"]).reset_index(drop=True)


def amended(rows):
    """For each 4/A, the one Form 4 of the same issuer and first owner filed on the date the
    amendment names, if exactly one."""
    orig = rows[rows.form == "4"].drop_duplicates("accession")
    keys = orig.groupby(["issuer_cik", "reporter_cik", "filing_date"]).accession.agg(
        lambda s: s.iloc[0] if len(s) == 1 else None
    )
    amend = rows.form == "4/A"
    look = pd.MultiIndex.from_arrays([rows.issuer_cik, rows.reporter_cik, rows.original_date])
    found = keys.reindex(look).to_numpy()
    return pd.Series(np.where(amend, found, None), index=rows.index, dtype="object")


def acceptance(folders):
    """accession -> EDGAR acceptance time (UTC) for every Form 4 and 4/A in the saved
    submissions of `folders`, main files and older pages alike."""
    out = {}
    for f in folders:
        for path in sorted((Path(f) / "submissions").glob("CIK*.json")):
            body = json.loads(path.read_text())
            if not body:
                continue
            chunk = body["filings"]["recent"] if "filings" in body else body
            for form, a, t in zip(chunk["form"], chunk["accessionNumber"],
                                  chunk["acceptanceDateTime"]):  # fmt: skip
                if form in FORMS:
                    out.setdefault(a, t)
    return out


def build(out=OUT):
    out = Path(out)
    manifest = json.loads((out / "manifest.json").read_text())
    parts = []
    for q in QUARTERS:
        path = out / "raw" / f"{q}_form345.zip"
        if digest(path) != manifest["quarters"][q]["sha256"]:
            raise ValueError(f"{path} does not match its manifest")
        t = read_quarter(path)
        parts.append(parse(t["SUBMISSION"], t["REPORTINGOWNER"], t["NONDERIV_TRANS"],
                           t["FOOTNOTES"]).assign(quarter=q))  # fmt: skip
        print(f"build {q}: {len(parts[-1]):,} lines", flush=True)
    rows = pd.concat(parts, ignore_index=True)
    before = len(rows)
    rows = dedup(rows)
    rows["amends_accession"] = amended(rows)
    acc = acceptance([*manifest["submissions_reused_from"], out])
    rows["accepted_at"] = pd.to_datetime(rows.accession.map(acc), utc=True, format="ISO8601")
    rows.to_parquet(out / "transactions.parquet", index=False)
    write_json(out / "build.json", {
        "rows": len(rows), "line_duplicates_dropped": before - len(rows),
        "manifest_sha256": digest(out / "manifest.json"),
        "transactions_sha256": digest(out / "transactions.parquet"),
        "built_at": pd.Timestamp.now(tz="UTC").isoformat()})  # fmt: skip


# Report


def xml_lines(xml):
    """The reporting owners (by CIK: name and roles) and non-derivative lines of one Form 4
    XML, in the table's terms."""
    root = ET.fromstring(xml)

    def v(node, path):
        x = node.find(path)
        return x.text.strip() if x is not None and x.text else ""

    owners = {}
    for o in root.findall("reportingOwner"):
        rel = o.find("reportingOwnerRelationship")
        owners[int(v(o, "reportingOwnerId/rptOwnerCik"))] = {
            "reporter_name": v(o, "reportingOwnerId/rptOwnerName"),
            **{c: v(rel, tag) in ("1", "true") for c, tag in
               [("director", "isDirector"), ("officer", "isOfficer"),
                ("ten_percent_owner", "isTenPercentOwner"), ("other", "isOther")]}}  # fmt: skip
    lines = []
    for n in root.findall("nonDerivativeTable/nonDerivativeTransaction"):
        lines.append((v(n, "transactionDate/value")[:10], v(n, "transactionCoding/transactionCode"),
                      v(n, "transactionAmounts/transactionAcquiredDisposedCode/value"),
                      _num(v(n, "transactionAmounts/transactionShares/value")),
                      _num(v(n, "transactionAmounts/transactionPricePerShare/value")),
                      _num(v(n, "postTransactionAmounts/sharesOwnedFollowingTransaction/value"))))  # fmt: skip
    return owners, sorted(lines, key=str)


def _num(s):
    try:
        return float(s)
    except ValueError:
        return None


def table_lines(g):
    return sorted([(d, c, a, *(None if pd.isna(x) else float(x) for x in (s, p, f)))
                   for d, c, a, s, p, f in zip(g.trans_date, g.trans_code, g.acquired_disposed,
                                               g.shares, g.price, g.shares_after)], key=str)  # fmt: skip


def same_lines(xml, table):
    """Equal codes and dates, and numbers within half a cent: SEC's data set stores shares
    and prices as NUMBER(16,2), so a sub-cent price in the XML is rounded there."""
    if len(xml) != len(table):
        return False
    for x, t in zip(sorted(xml, key=lambda r: r[:3] + tuple(round(v or 0, 2) for v in r[3:])),
                    sorted(table, key=lambda r: r[:3] + tuple(round(v or 0, 2) for v in r[3:]))):  # fmt: skip
        if x[:3] != t[:3]:
            return False
        for a, b in zip(x[3:], t[3:]):
            if (a is None) != (b is None) or (a is not None and abs(a - b) > 0.005 + 1e-9):
                return False
    return True


def edgar_check(rows, folder, seed=13, n=20, timed=10):
    """n random Form 4 accessions with an acceptance time (the rows a rule would use) against
    their XML on EDGAR; the first `timed` of them also against the filing index's time."""
    sec = Sec()
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    four = rows[(rows.form == "4") & rows.accepted_at.notna()]
    pick = np.random.default_rng(seed).choice(four.accession.unique(), n, replace=False)
    out = []
    for k, a in enumerate(pick):
        g = four[four.accession == a]
        cik, base = int(g.issuer_cik.iloc[0]), a.replace("-", "")
        index = sec.get(f"https://www.sec.gov/Archives/edgar/data/{cik}/{base}/index.json")
        name = next(i["name"] for i in index["directory"]["item"]
                    if i["name"].endswith(".xml") and "/" not in i["name"])  # fmt: skip
        path = folder / f"{a}.xml"
        if not path.exists():
            li.fetch_text(sec, f"https://www.sec.gov/Archives/edgar/data/{cik}/{base}/{name}", path)
        owners, lines = xml_lines(path.read_bytes())
        first = g.iloc[0]
        named = owners.get(int(first.reporter_cik), {})
        row = {
            "accession": a,
            "issuer_cik": cik,
            "lines": len(g),
            "lines_exact": lines == table_lines(g),
            "lines_match": same_lines(lines, table_lines(g)),
            "owners_match": set(owners) == {int(c) for c in first.reporter_ciks.split(";")},
            "reporter_match": bool(named) and all(named[c] == first[c] for c in named),
        }
        if k < timed:
            page = folder / f"{a}-index.htm"
            if not page.exists():
                li.fetch_text(sec, f"https://www.sec.gov/Archives/edgar/data/{cik}/{base}/{a}-index.htm",
                              page)  # fmt: skip
            m = re.search(r'Accepted</div>\s*<div class="info">([^<]+)<', page.read_text())
            ours = first.accepted_at.tz_convert(TZ).strftime("%Y-%m-%d %H:%M:%S")
            row.update({"accepted_ny": ours, "index_accepted": m.group(1).strip() if m else None})
            row["accepted_match"] = row["index_accepted"] == ours
        out.append(row)
    return out


def lag_sessions(rows):
    """Sessions from the transaction date to the New York date of acceptance."""
    cal = xc.get_calendar("XNYS", start="1995-01-03").sessions_in_range("1995-01-03", "2025-12-31")
    cal = cal.strftime("%Y-%m-%d")
    acc = rows.accepted_at.dt.tz_convert(TZ).dt.strftime("%Y-%m-%d")
    ok = acc.notna() & rows.trans_date.notna()
    lag = pd.Series(np.nan, index=rows.index)
    lag[ok] = (np.searchsorted(cal, acc[ok], side="right")
               - np.searchsorted(cal, rows.trans_date[ok], side="right"))  # fmt: skip
    return lag


def side_stats(rows, code, ad):
    x = rows[(rows.trans_code == code) & (rows.acquired_disposed == ad)]
    year = x.trans_date.str[:4]
    out = {}
    for y, g in x[year.between("2015", "2025")].groupby(year):
        out[y] = {"lines": len(g), "filings": g.accession.nunique(),
                  "issuers": int(g.issuer_cik.nunique()), "total_value": float(g.value.sum()),
                  "median_value": float(g.value.median()),
                  "share_price_zero_or_missing": round(float((g.price.fillna(0) == 0).mean()), 4),
                  "share_value_over_10m": round(float((g.value > 1e7).mean()), 4)}  # fmt: skip
    return out


def member_rows(rows, identity, members):
    """Rows of mapped issuers on sessions their security was a member, by filing session."""
    days = sessions("2016-01-04", "2025-12-31")
    rows = rows[rows.accepted_at.notna()]
    filed = rows.drop_duplicates("accession")[["accession", "accepted_at"]]
    filed = filed.assign(session=assign_sessions(filed.accepted_at, days).to_numpy())
    rows = rows.merge(filed[["accession", "session"]], on="accession").dropna(subset=["session"])
    m = identity[["security", "cik", "from", "to"]].rename(columns={"cik": "issuer_cik"})
    m["issuer_cik"] = m.issuer_cik.astype("Int64")
    j = rows.merge(m, on="issuer_cik")
    j = j[(j.session >= j["from"]) & (j.session <= j["to"])]
    on = set(zip(members.security, members.date))
    return j[[k in on for k in zip(j.security, j.session)]]


def clusters(buys, k, window=30):
    """Times an issuer's distinct buying reporters within `window` calendar days first reach
    k, by year of the day it happens; the count resets once a window passes with fewer."""
    out = {}
    for _, g in buys.groupby("issuer_cik"):
        g = g.dropna(subset=["trans_date"]).sort_values("trans_date")
        d = pd.to_datetime(g.trans_date).to_numpy()
        who = g.reporter_cik.to_numpy()
        on = False
        for i in range(len(g)):
            n = len(set(who[(d >= d[i] - np.timedelta64(window, "D")) & (d <= d[i])]))
            if n >= k and not on:
                y = str(d[i])[:4]
                out[y] = out.get(y, 0) + 1
            on = n >= k
    return dict(sorted(out.items()))


def coverage(rows, identity, members):
    j = member_rows(rows, identity, members)
    year = j.session.str[:4]
    buys = j[(j.trans_code == "P") & (j.acquired_disposed == "A")]
    m = members.merge(identity[["security", "cik", "from", "to"]], on="security")
    m = m[(m.date >= m["from"]) & (m.date <= m["to"])].assign(year=m.date.str[:4])
    filed = rows.dropna(subset=["issuer_cik"]).assign(year=rows.filing_date.str[:4])
    had = set(zip(filed.issuer_cik.astype(int), filed.year))
    m["had"] = [(int(c), y) in had for c, y in zip(m.cik, m.year)]
    member_days = members.assign(year=members.date.str[:4]).groupby("year").size()
    out = {}
    for y in sorted(set(member_days.index)):
        b = buys[year[buys.index] == y]
        out[y] = {"member_days": int(member_days[y]),
                  "share_member_days_mapped": round(float((m.year == y).sum() / member_days[y]), 4),
                  "share_member_days_company_had_form4": round(
                      float(m[m.year == y].had.sum() / member_days[y]), 4),
                  "members_with_purchase": int(b.security.nunique()),
                  "purchase_filings": int(b.accession.nunique()),
                  "purchase_filings_by_session_median": float(
                      b.groupby("session").accession.nunique().median()) if len(b) else 0.0}  # fmt: skip
    out["clusters_2_reporters"] = clusters(buys, 2)
    out["clusters_3_reporters"] = clusters(buys, 3)
    return out


def report(out=OUT, dest="runs/insider-trades/report.json", identity=IDENTITY, members=MEMBERS):
    out = Path(out)
    rows = pd.read_parquet(out / "transactions.parquet")
    ident = pd.read_parquet(identity)
    mapped = rows.issuer_cik.isin(set(ident.cik.astype(int)))
    year = rows.filing_date.str[:4]
    miss = rows[mapped & rows.accepted_at.isna()]
    lag = lag_sessions(rows)
    lag_year = rows.trans_date.str[:4]
    dup_cols = ["accession", "reporter_cik", "trans_date", "trans_code", "shares", "price"]
    dup = rows[rows.duplicated(dup_cols, keep=False)]
    result = {
        "rows": len(rows), "transactions_sha256": digest(out / "transactions.parquet"),
        "rows_by_year_form": rows.groupby([year, rows.form]).size().unstack(fill_value=0)
        .to_dict(orient="index"),
        "share_with_accepted_at": round(float(rows.accepted_at.notna().mean()), 4),
        "share_with_accepted_at_mapped": round(float(rows[mapped].accepted_at.notna().mean()), 4),
        "mapped_missing_accepted_at": {"rows": len(miss), "filings": miss.accession.nunique(),
                                       "by_issuer": {str(k): int(v) for k, v in
                                                     miss.groupby("issuer_cik").accession.nunique()
                                                     .sort_values(ascending=False).head(20).items()},
                                       "by_year": miss.filing_date.str[:4].value_counts()
                                       .sort_index().to_dict()},
        "amendments": {"rows_4a": int((rows.form == "4/A").sum()),
                       "with_amended_accession": int(rows.amends_accession.notna().sum())},
        "lag_sessions": {y: {"median": float(g.median()), "p90": float(g.quantile(0.9)),
                             "p99": float(g.quantile(0.99)), "share_over_2": round(float((g > 2).mean()), 4)}
                         for y, g in lag.groupby(lag_year) if "2015" <= y <= "2025"},
        "purchases_P": side_stats(rows, "P", "A"), "sales_S": side_stats(rows, "S", "D"),
        "duplicates": {"rows": len(dup), "groups": int(dup.groupby(dup_cols).ngroups),
                       "examples": dup.sort_values(dup_cols).head(10)[dup_cols + ["line_sk"]]
                       .astype(str).to_dict(orient="records")},
        "coverage": coverage(rows, ident, pd.read_parquet(members)),
        "edgar_check": edgar_check(rows, Path(dest).parent / "edgar")}  # fmt: skip
    write_json(dest, result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["download", "build", "report"])
    parser.add_argument("--out", default=OUT)
    parser.add_argument("--report", default="runs/insider-trades/report.json")
    args = parser.parse_args()
    if args.command == "download":
        download(args.out)
    elif args.command == "build":
        build(args.out)
    else:
        report(args.out, args.report)


if __name__ == "__main__":
    main()
