"""Groups of related S&P 500 stocks, fixed once from 2016-2020 daily returns.

A candidate is a membership ticker that was an S&P 500 member on some session of the build
years and has a return on at least `min_coverage` of the sessions in every one of them. A
ticker whose bars switch source symbol during the build years (`stock_universe.SOURCES`, such
as IR, which holds Trane's history until March 2020) is left out, since its history mixes two
companies.
Each stock's daily total return is reduced to a residual by removing its beta, fitted per
calendar year, to the equal-weight mean of all candidates. Share classes of one company
(residual correlation above `share_class_correlation`) keep only the more traded class.

Candidates are clustered by average linkage on 1 - residual correlation over all build years.
The tree is read from the top: a node is a group when it holds at most `max_size` stocks and
its mean pairwise correlation is at least `min_mean_correlation`; otherwise its two branches
are read in turn. Each group is then made stable: in every build year, a member whose mean
correlation with the rest falls below `min_member_correlation` is dropped, repeated until none
is, and the group is kept only if `min_size` members remain and its mean pairwise correlation
is at least `min_year_correlation` in every build year.

Groups are labels on returns only; no strategy return is computed here. During later years a
group member counts only on sessions when it, or the ticker it was renamed to (`successors`
in the registration), is an S&P 500 member. The bellwether is the member with the highest
dollar volume over the previous 60 sessions, chosen at each close.
"""

import argparse
import json
from pathlib import Path

import exchange_calendars as xc
import numpy as np
import pandas as pd
from scipy.cluster.hierarchy import linkage, to_tree
from scipy.spatial.distance import squareform

from intraday_research.market_data import digest, write_json
from intraday_research.stock_universe import (
    members,
    read_membership,
    read_stocks,
    splice,
    stock_returns,
)

REGISTRATION = "config/stock_groups.json"
GROUPS = "config/stock_groups_2016_2020.json"


def sessions(start, end):
    return [str(d.date()) for d in xc.get_calendar("XNYS").sessions_in_range(start, end)]


def candidates(ret, mask, switch, years, min_coverage):
    """Tickers that were members in the build years, have returns in every one of them and
    keep one source symbol throughout."""
    year = ret.index.str[:4]
    keep = mask.any() & ~switch.any()
    for y in years:
        keep &= ret[year == y].notna().mean() >= min_coverage
    return sorted(keep[keep].index)


def residuals(ret, years):
    """Returns less beta times the equal-weight mean, beta fitted within each calendar year."""
    market = ret.mean(axis=1)
    year = ret.index.str[:4]
    out = []
    for y in years:
        r, m = ret[year == y], market[year == y]
        mc = m - m.mean()
        beta = r.sub(r.mean()).mul(mc, axis=0).sum() / (r.notna().mul(mc**2, axis=0).sum())
        out.append(r - np.outer(m, beta))
    return pd.concat(out)


def drop_share_classes(resid, dollar_volume, limit):
    """Keep the more traded of any two tickers whose residuals correlate above `limit`."""
    corr = resid.corr(min_periods=250).to_numpy()
    names = list(resid.columns)
    dropped = set()
    order = dollar_volume.reindex(names).sort_values(ascending=False).index
    rank = {t: i for i, t in enumerate(order)}
    pairs = [(rank[names[i]], rank[names[j]], names[i], names[j])
             for i, j in zip(*np.where(np.triu(corr, 1) > limit))]  # fmt: skip
    for _, _, a, b in sorted(pairs):
        if a in dropped or b in dropped:
            continue
        dropped.add(b if rank[a] < rank[b] else a)
    return [t for t in names if t not in dropped], sorted(dropped)


def mean_pair(corr, idx):
    sub = corr[np.ix_(idx, idx)]
    n = len(idx)
    return (sub.sum() - n) / (n * (n - 1)) if n > 1 else np.nan


def split_tree(corr, max_size, min_mean):
    """Top-down: a node is a group when small and tight enough, else read both branches."""
    dist = np.clip(1 - corr, 0, 2)
    np.fill_diagonal(dist, 0)
    root = to_tree(linkage(squareform(dist, checks=False), method="average"))
    found, stack = [], [root]
    while stack:
        node = stack.pop()
        idx = node.pre_order()
        if len(idx) <= max_size and mean_pair(corr, idx) >= min_mean:
            found.append(sorted(idx))
        elif not node.is_leaf():
            stack.extend([node.get_right(), node.get_left()])
    return found


def stabilize(idx, yearly, min_member, min_size, min_year):
    """Drop members that fall below `min_member` in any year; None if the group fails."""
    idx = list(idx)
    while len(idx) >= min_size:
        worst = None
        for corr in yearly:
            sub = corr[np.ix_(idx, idx)]
            each = (sub.sum(axis=1) - 1) / (len(idx) - 1)
            i = int(np.argmin(each))
            if each[i] < min_member and (worst is None or each[i] < worst[1]):
                worst = (idx[i], each[i])
        if worst is None:
            break
        idx.remove(worst[0])
    if len(idx) < min_size or any(mean_pair(c, idx) < min_year for c in yearly):
        return None
    return idx


def build(reg):
    rules, period = reg["rules"], reg["build"]
    if period["end"] > "2020-12-31":
        raise ValueError("Groups are built from 2016-2020 only")
    if digest(reg["membership"]["path"]) != reg["membership"]["sha256"]:
        raise ValueError("Membership file does not match the registered hash")
    days = sessions(period["start"], period["end"])
    years = sorted({d[:4] for d in days})
    mask = members(read_membership(reg["membership"]["path"]), days)
    bars = read_stocks(reg["data"]["total_return"], "all")
    total, switch = splice(bars, mask)
    ret = stock_returns(total["close"], switch).iloc[1:]
    dollar = splice(dollar_volumes(reg["data"]["total_return"]), mask)[0]["dollar_volume"]
    names = candidates(ret, mask.iloc[1:], switch, years, rules["min_coverage"])
    resid = residuals(ret[names], years)
    names, dropped = drop_share_classes(resid, dollar[names].mean(),
                                        rules["share_class_correlation"])  # fmt: skip
    resid = resid[names]
    corr = resid.corr(min_periods=250).fillna(0).to_numpy()
    year = resid.index.str[:4]
    yearly = [resid[year == y].corr(min_periods=200).fillna(0).to_numpy() for y in years]
    groups = []
    for idx in split_tree(corr, rules["max_size"], rules["min_mean_correlation"]):
        if len(idx) < rules["min_size"]:
            continue
        kept = stabilize(idx, yearly, rules["min_member_correlation"], rules["min_size"],
                         rules["min_year_correlation"])  # fmt: skip
        if kept is None:
            continue
        tickers = sorted(names[i] for i in kept)
        groups.append({
            "tickers": tickers,
            "mean_correlation": round(mean_pair(corr, kept), 3),
            "yearly_mean_correlation": {y: round(mean_pair(c, kept), 3)
                                        for y, c in zip(years, yearly)},
            "median_dollar_volume_m": round(float(dollar[tickers].mean().median()) / 1e6, 1),
        })  # fmt: skip
    groups.sort(key=lambda g: -g["mean_correlation"])
    return {"candidates": len(names), "share_classes_dropped": dropped, "groups": groups}


def dollar_volumes(folder):
    """Daily close times volume by symbol, from the same snapshot as the returns."""
    frame = pd.read_parquet(Path(folder) / "bars.parquet")
    frame["date"] = frame.timestamp.dt.tz_convert("America/New_York").dt.date.astype(str)
    frame["dollar_volume"] = frame.close * frame.volume
    return {k: frame.pivot(index="date", columns="symbol", values=k)
            for k in ["close", "dollar_volume"]}  # fmt: skip


def active(groups, mask, successors):
    """Per group, sessions x tickers: True when the ticker or its successor is a member."""
    out = {}
    for g in groups:
        frame = mask.reindex(columns=g["tickers"], fill_value=False).copy()
        for t in g["tickers"]:
            for new in successors.get(t, []):
                frame[t] |= mask.reindex(columns=[new], fill_value=False)[new]
        out[g["name"]] = frame
    return out


def bellwethers(groups, mask, dollar_volume, window=60):
    """Sessions x group: the member with the highest dollar volume over the previous
    `window` sessions, from data up to the session before; None while no member qualifies."""
    out = {}
    for g in groups:
        cols = g["tickers"]
        dv = dollar_volume.reindex(columns=cols)
        trailing = dv.rolling(window, min_periods=window).sum().shift(1)
        trailing = trailing.where(mask.reindex(index=dv.index, columns=cols, fill_value=False))
        has = trailing.notna().any(axis=1)
        out[g["name"]] = trailing.fillna(-np.inf).idxmax(axis=1).where(has)
    return pd.DataFrame(out)


def load_groups(path=GROUPS):
    return json.loads(Path(path).read_text())["groups"]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--registration", default=REGISTRATION)
    parser.add_argument("--out", default=GROUPS)
    args = parser.parse_args()
    reg = json.loads(Path(args.registration).read_text())
    if Path(args.out).exists():
        raise ValueError(f"{args.out} exists; groups are built once")
    result = build(reg)
    for n, g in enumerate(result["groups"], 1):
        g["name"] = f"group-{n:02d}"
    bars = Path(reg["data"]["total_return"]) / "bars.parquet"
    write_json(args.out, {"registration": args.registration,
                          "registration_sha256": digest(args.registration),
                          "code_sha256": digest(__file__), "bars_sha256": digest(bars),
                          **result})  # fmt: skip
    for g in result["groups"]:
        print(
            f"{g['name']:>24} {len(g['tickers']):>3} {g['mean_correlation']:.2f} "
            f"{' '.join(g['tickers'])}"
        )


if __name__ == "__main__":
    main()
