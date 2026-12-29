"""Daily-close rule generator: random single-stock rules from a fixed grammar, registered,
screened and held out with no choice left to a person.

A rule is a trigger, a market context, a universe filter, a side and a holding period. It
decides at a session's close from data through that close and fills at that close (the
volume trigger at the next open), with round 1's account and costs (`stock_events`), on
point-in-time S&P 500 members eligible as `stock_rsi2`. Filings are round 3b's corrected
8-K table; short-sale pressure is round 2's. Every rule is written to an append-only,
hash-chained registry (`registry.jsonl` in the configured output folder) before any return
is computed, and an exact duplicate is never tested again. Development (2017-2020) needs enough entries, a
gross mean above all 20 moved-entry controls (round 3's), a deflated Sharpe probability of
0.95 against every trial so far and a positive stress Sharpe. A development passer goes to
2021-2025 once, behind a receipt written first, against a Bonferroni-style alpha t. A
held-out passer goes to a capped shelf; `ledger_pair` turns a shelf rule into two paper
ledger books, the rule and its moved-entry control, which start only by the ledger's `start`.
"""

import argparse
import hashlib
import json
import subprocess
from pathlib import Path
from statistics import NormalDist

import numpy as np
import pandas as pd

from intraday_research import factory_selection as fs
from intraday_research import stock_events as se
from intraday_research import stock_events2 as se2
from intraday_research import stock_events3 as s3
from intraday_research import stock_events3b as s3b
from intraday_research.market_data import digest, write_json
from intraday_research.stock_universe import stock_returns

CONFIG = "config/rule_generator.json"
BLOCKS = ["trigger", "context", "universe", "side", "hold"]
SOURCES = {"news": "news", "8k-unscheduled": "filings", "8k-results": "filings",
           "short-p>=2": "short", "short-p<=-2": "short"}  # fmt: skip
GENESIS = "0" * 64
N01 = NormalDist()


# Specs and generation


def canonical(spec):
    return json.dumps({b: spec[b] for b in BLOCKS}, sort_keys=True, separators=(",", ":"))


def spec_hash(spec):
    return hashlib.sha256(canonical(spec).encode()).hexdigest()


def seed_of(batch_id):
    return int(hashlib.sha256(batch_id.encode()).hexdigest()[:16], 16)


def draw(grammar, rng):
    return {b: grammar[b][int(rng.integers(len(grammar[b])))] for b in BLOCKS}


def mutate(spec, grammar, rng):
    """The spec with one block, chosen at random, set to a different value of that block."""
    b = BLOCKS[int(rng.integers(len(BLOCKS)))]
    other = [v for v in grammar[b] if v != spec[b]]
    return {**spec, b: other[int(rng.integers(len(other)))]}


def in_grammar(spec, grammar):
    return all(spec[b] in grammar[b] for b in BLOCKS)


def generate(grammar, shelf, seen, size, seed):
    """`size` new specs: half single-block mutations of shelf specs when the shelf has any
    within the grammar, the rest random draws; anything in `seen` (spec hashes) is skipped.
    A shelf spec with a block no longer in the grammar is not mutated."""
    rng = np.random.default_rng(seed)
    seen = set(seen)
    shelf = [s for s in shelf if in_grammar(s, grammar)]
    out = []
    mutants = size // 2 if shelf else 0
    for _ in range(1000 * size):
        if len(out) >= size:
            break
        if len(out) < mutants:
            spec = mutate(shelf[int(rng.integers(len(shelf)))], grammar, rng)
        else:
            spec = draw(grammar, rng)
        h = spec_hash(spec)
        if h not in seen:
            seen.add(h)
            out.append(spec)
    return out


# Registry


def read_registry(path):
    path = Path(path)
    lines = path.read_text().splitlines() if path.exists() else []
    return [json.loads(x) for x in lines], lines


def register(path, specs, batch, head, module_sha256):
    """Append one hash-chained line per spec; returns the lines written."""
    _, lines = read_registry(path)
    prev = hashlib.sha256(lines[-1].encode()).hexdigest() if lines else GENESIS
    written = []
    with Path(path).open("a") as f:
        for spec in specs:
            line = json.dumps({"spec": {b: spec[b] for b in BLOCKS}, "hash": spec_hash(spec),
                               "git_head": head, "module_sha256": module_sha256,
                               "time": pd.Timestamp.now(tz="UTC").isoformat(), "batch": batch,
                               "prev": prev}, sort_keys=True)  # fmt: skip
            f.write(line + "\n")
            prev = hashlib.sha256(line.encode()).hexdigest()
            written.append(line)
    return written


def verify(path):
    """Problems with the registry: a broken chain, a wrong spec hash or a repeated spec."""
    problems, prev, seen = [], GENESIS, set()
    for i, line in enumerate(read_registry(path)[1], 1):
        e = json.loads(line)
        if e["prev"] != prev:
            problems.append(f"line {i}: previous-line hash does not match")
        if spec_hash(e["spec"]) != e["hash"]:
            problems.append(f"line {i}: spec hash does not match its spec")
        if e["hash"] in seen:
            problems.append(f"line {i}: duplicate spec {e['hash'][:12]}")
        seen.add(e["hash"])
        prev = hashlib.sha256(line.encode()).hexdigest()
    return problems


def git_head():
    run = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=False)
    return run.stdout.strip() or None


# Hurdles


def bonferroni_t(count, floor=2.0, alpha=0.05):
    """max(floor, one-sided normal quantile of 1 - alpha/count)."""
    return max(floor, N01.inv_cdf(1 - alpha / max(count, 1)))


def sharpe_benchmark(daily_sharpes, sessions, trials):
    """Expected best daily Sharpe of `trials` zero-edge rules. The variance is that of the
    generator's daily Sharpes so far, floored at a single estimate's own, 1/(sessions-1)."""
    var = np.var(daily_sharpes, ddof=1) if len(daily_sharpes) > 1 else 0.0
    return fs.expected_max_sharpe(max(float(var), 1 / (sessions - 1)), trials)


# Blocks: every frame is sessions x member tickers, from data through each session only


def through(data, session):
    """The data cut at `session`, inclusive."""
    return {k: v.loc[:session] if isinstance(v, pd.DataFrame | pd.Series) else v
            for k, v in data.items()}  # fmt: skip


class Blocks:
    """Trigger, context and universe frames for one data set, built on first use."""

    def __init__(self, data):
        self.d = data
        C = data["close"]
        self.index, self.columns = C.index, C.columns
        self.elig, _, self.rsi, _ = se.dip_indicators({"close": C}, data["mask"])
        self.Cf = C.ffill()
        self.ret = stock_returns(C, data["switch"])
        self.cache = {}

    def get(self, kind, name):
        if (kind, name) not in self.cache:
            self.cache[kind, name] = getattr(self, f"_{kind}")(name)
        return self.cache[kind, name]

    def frame(self, f, fill=np.nan):
        return f.reindex(index=self.index, columns=self.columns, fill_value=fill)

    def z(self, kind):
        d, ret = self.d, self.ret
        if kind.startswith("ret"):
            n = int(kind[3:])
            lr = np.log1p(ret)
            scale = lr.rolling(60, min_periods=50).std().shift(n) * np.sqrt(n)
            return lr.rolling(n, min_periods=n).sum() / scale
        if kind == "gap":
            gap = (d["open"] / d["close"].shift(1) - 1).mask(d["switch"])
            return gap / gap.rolling(60, min_periods=50).std().shift(1)
        if kind == "short-p":
            return self.frame(se2.pressure(d["short_ratio"]))
        gap = d["open"] / d["close"].shift(1) - 1
        out = pd.DataFrame(np.nan, index=self.index, columns=self.columns)
        for ok, ex, _ in se.group_frames(d["groups"], d["mask"], ret, gap).values():
            scale = ex.rolling(60, min_periods=50).std().shift(3) * np.sqrt(3)
            out[ex.columns] = (ex.rolling(3, min_periods=3).sum() / scale).where(ok)
        return out

    def _trigger(self, name):
        """(hit, score): score orders same-session entries, strongest first."""
        if name == "rsi2<10":
            return self.rsi < 10, 10 - self.rsi
        if name == "rsi2>90":
            return self.rsi > 90, self.rsi - 90
        if name == "volume>2x":
            V = self.d["volume"]
            ratio = V / V.rolling(50, min_periods=40).median().shift(1)
            return ratio > 2, ratio
        if name in ("news", "8k-unscheduled", "8k-results"):
            key = {"news": "news", "8k-unscheduled": "unscheduled", "8k-results": "results"}
            f = self.frame(self.d[key[name]], 0).astype(float)
            return f > 0, f
        op = "<=" if "<=" in name else ">="
        kind, level = name.split(op)
        z = self.z(kind.removesuffix("z"))
        return (z <= float(level) if op == "<=" else z >= float(level)), z.abs()

    def _context(self, name):
        if name == "none":
            return pd.Series(True, index=self.index)
        spy = self.d["spy_close"].reindex(self.index)
        r = self.d["spy_ret"].reindex(self.index)
        if name.startswith(("spy>", "spy<")):
            ma = spy.rolling(200, min_periods=190).mean()
            return spy > ma if name == "spy>ma200" else spy < ma
        if name.startswith("spy-day"):
            return r < -0.01 if name == "spy-day<-1%" else r > 0.01
        if name.startswith("breadth"):
            above = (self.Cf > self.Cf.rolling(50, min_periods=45).mean()) & self.elig
            share = above.sum(axis=1) / self.elig.sum(axis=1).replace(0, np.nan)
            return share < 0.3 if name == "breadth<30%" else share > 0.7
        pct = r.rolling(20, min_periods=20).std().rolling(252, min_periods=200).rank(pct=True)
        return pct > 2 / 3 if name == "spy-vol20-top" else pct <= 1 / 3

    def _universe(self, name):
        if name == "none":
            return self.elig
        if name.endswith("ma200"):
            ma = self.Cf.rolling(200, min_periods=190).mean()
            return self.Cf > ma if name == "above-ma200" else self.Cf < ma
        if name.startswith("vol60"):
            v = self.ret.rolling(60, min_periods=50).std().where(self.elig)
            pct = v.rank(axis=1, pct=True)
            return pct > 2 / 3 if name == "vol60-top" else pct <= 1 / 3
        dollar = (self.d["close"] * self.d["volume"]).rolling(60, min_periods=40).mean()
        return dollar.where(self.elig).rank(axis=1, pct=True) > 0.5


def signals(blocks, spec):
    """{session index: [(ticker, side, score)]} for one spec."""
    hit, score = blocks.get("trigger", spec["trigger"])
    ctx = blocks.get("context", spec["context"]).to_numpy()
    univ = blocks.get("universe", spec["universe"])
    on = (hit & blocks.elig & univ).to_numpy() & ctx[:, None]
    side = 1 if spec["side"] == "long" else -1
    S, cols = score.to_numpy(), blocks.columns
    out = {}
    for d, j in zip(*np.nonzero(on)):
        out.setdefault(int(d), []).append((cols[j], side, float(S[d, j])))
    return out


def entries_at(data, spec, session):
    """The entry list a rule makes at `session`'s close, from data through that session
    only: what a ledger book calls each day."""
    cut = through(data, session)
    return signals(Blocks(cut), spec).get(len(cut["close"]) - 1, [])


def control(sig, elig, seed):
    """Round 3's control: each entry on a random eligible session of the same ticker in the
    same calendar year, with the same side."""
    return s3.moved(sig, elig, np.random.default_rng(seed))


# Data


class Study(s3b.Study):
    """Round 3b's checked data (bars, members, groups, corrected 8-Ks) plus round 2's
    short-sale figures."""

    short_figures = se2.Study.short_figures

    def __init__(self, cfg):
        super().__init__(cfg)
        self.short, self.short_valid = None, None


def covered_years(present, mask):
    """Years whose share of member-days with a record is at least half of the 2021-2025
    median share (round 1's rule)."""
    year = mask.index.str[:4]
    share = {y: float((present & mask)[year == y].to_numpy().sum()
                      / max(mask[year == y].to_numpy().sum(), 1)) for y in sorted(set(year))}  # fmt: skip
    median = np.median([s for y, s in share.items() if "2021" <= y <= "2025"])
    return {y for y, s in share.items() if s >= 0.5 * median}


def filing_counts(ev, mask, keep):
    rows = ev[ev["items"].apply(keep)]
    c = rows.groupby(["session", "ticker"]).size().unstack(fill_value=0)
    return c.reindex(index=mask.index, columns=mask.columns, fill_value=0)


def study_data(study, cfg):
    """The frames `Blocks` needs, and the years each event source covers."""
    mask = study.mask
    ratio, _ = study.short_figures()
    unscheduled = {"any": cfg["unscheduled_items"], "exclude": ["2.02"]}
    spy = pd.read_parquet(cfg["data"]["spy"])
    spy.index = spy.timestamp.dt.tz_convert("America/New_York").dt.date.astype(str)
    groups = [{"name": g["name"],
               "tickers": list(dict.fromkeys(t for x in g["tickers"]
                                             for t in [x, *study.successors.get(x, [])]
                                             if t in mask.columns))} for g in study.groups]  # fmt: skip
    data = {"close": study.px["close"], "open": study.px["open"],
            "volume": study.px["volume"], "switch": study.switch, "mask": mask,
            "spy_close": spy.close.reindex(study.days), "spy_ret": study.spy, "groups": groups,
            "news": study.flags("news"),
            "unscheduled": filing_counts(study.ev, mask, lambda xs: s3.rule_items(xs, unscheduled)),
            "results": filing_counts(study.ev, mask, lambda xs: "2.02" in xs),
            "short_ratio": ratio.reindex(index=mask.index, columns=mask.columns)}  # fmt: skip
    years = {"news": study.valid["news"][0], "short": study.short_valid[0],
             "filings": covered_years(filing_counts(study.ev, mask, bool) > 0, mask)}  # fmt: skip
    return data, years


# Runs


def run_rule(study, blocks, years, spec, cfg, window, scenarios, seeds=0, min_entries=0):
    """Daily returns by cost scenario over `window`, moved-entry control returns (gross)
    and the number of entries signalled in the window. Years an event source does not
    cover are left out, as in the rounds."""
    days = study.days
    i0, i1 = days.index(window[0]), days.index(window[1]) + 1
    sig = {d: e for d, e in signals(blocks, spec).items() if d < i1}
    entries = sum(len(e) for d, e in sig.items() if d >= i0)
    close, open_ = study.px["close"].iloc[:i1], study.px["open"].iloc[:i1]
    rule = {"positions": {**cfg["positions"], "hold_sessions": spec["hold"]},
            "costs": cfg["costs"]}  # fmt: skip
    fill = "open" if spec["trigger"] == "volume>2x" else "close"
    keep_years = years.get(SOURCES.get(spec["trigger"]))

    def run(s, sc):
        r = se.simulate(days[:i1], close, open_, s, rule, sc, fill)["return"].iloc[i0:]
        return r if keep_years is None else r[r.index.str[:4].isin(keep_years)]

    returns = {sc: run(sig, sc) for sc in scenarios}
    n = seeds if entries >= min_entries else 0
    controls = [run(control(sig, blocks.elig, s), "gross") for s in range(n)]
    return returns, controls, entries


def daily_sharpe(r):
    r = r.dropna()
    return float(r.mean() / r.std()) if len(r) > 1 and r.std() > 0 else 0.0


def finite(x):
    """JSON-safe: non-finite floats as None."""
    if isinstance(x, dict):
        return {k: finite(v) for k, v in x.items()}
    if isinstance(x, list | tuple):
        return [finite(v) for v in x]
    if isinstance(x, float | np.floating):
        return float(x) if np.isfinite(x) else None
    return x


def screen(study, blocks, years, spec, cfg):
    """Development returns and the gates that do not need the other trials."""
    g = cfg["gates"]["development"]
    returns, controls, entries = run_rule(study, blocks, years, spec, cfg,
                                          cfg["periods"]["development"],
                                          ["gross", "base", "stress"], cfg["controls"],
                                          g["min_entries"])  # fmt: skip
    gross = returns["gross"]
    beaten = int(sum(gross.mean() > c.mean() for c in controls))
    res = {"entries": entries, "controls_beaten": beaten, "gross_mean_bp": gross.mean() * 1e4,
           "control_mean_bp": [round(c.mean() * 1e4, 3) for c in controls],
           "base_daily_sharpe": daily_sharpe(returns["base"]),
           "summary": {sc: se.summary(r, study.spy) for sc, r in returns.items()},
           "yearly_base": se.yearly(returns["base"])}  # fmt: skip
    res["gates"] = {"entries": entries >= g["min_entries"],
                    "beats_all_controls": len(controls) > 0 and beaten == len(controls),
                    "stress_sharpe": res["summary"]["stress"]["sharpe"] > g["stress_sharpe_above"]}  # fmt: skip
    return res, returns["base"]


def heldout(study, blocks, years, spec, dev, cfg, out):
    """The one held-out run of a development passer; the receipt is written first."""
    h = spec_hash(spec)
    if not dev.get("passes_development"):
        raise ValueError(f"{h[:12]} did not pass development; it is not run on the held-out years")
    path = Path(out) / "heldout-receipts.json"
    receipts = json.loads(path.read_text()) if path.exists() else {}
    if h in receipts:
        raise ValueError(f"{h[:12]} was already run on the held-out years ({receipts[h]})")
    receipts[h] = pd.Timestamp.now(tz="UTC").isoformat()
    write_json(path, receipts)
    g = cfg["gates"]["heldout"]
    k = len(receipts)
    t_min = bonferroni_t(k, g["alpha_t_floor"], g["family_alpha"])
    returns, _, entries = run_rule(study, blocks, years, spec, cfg, cfg["periods"]["heldout"],
                                   ["gross", "base", "stress", "harsh"])  # fmt: skip
    halves = [tuple(x) for x in cfg["periods"]["heldout_halves"]]
    stat = se.summary(returns["stress"], study.spy, halves)
    harsh = se.summary(returns["harsh"], study.spy)
    gates = {"alpha_t": stat["alpha_t"] >= t_min,
             "alpha_positive_each_half": all(x["alpha"] > 0 for x in stat["halves"].values()),
             "harsh_sharpe": harsh["sharpe"] >= g["harsh_sharpe_min"]}  # fmt: skip
    gates["pass"] = all(gates.values())
    return {"rules_sent": k, "alpha_t_min": t_min, "entries": entries, "stress": stat,
            "summary": {sc: se.summary(r, study.spy) for sc, r in returns.items()},
            "yearly_stress": se.yearly(returns["stress"]), "gates": gates}  # fmt: skip


def read_shelf(out):
    path = Path(out) / "shelf.json"
    return json.loads(path.read_text()) if path.exists() else {"rules": [], "books_started": 0}


def reports(out):
    return [json.loads(p.read_text()) for p in sorted(Path(out).glob("*/report.json"))]


def run_batch(cfg, out, load=None, batch_id=None):
    """Generate, register, screen, hold out and shelve one batch; None when the shelf is
    full."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    shelf = read_shelf(out)
    if len(shelf["rules"]) >= cfg["shelf_cap"]:
        print(f"The shelf is full ({len(shelf['rules'])} of {cfg['shelf_cap']}); "
              "this batch generates nothing.")  # fmt: skip
        return None
    registry = out / "registry.jsonl"
    entries, _ = read_registry(registry)
    batches = sorted({e["batch"] for e in entries})
    batch_id = batch_id or f"batch-{len(batches) + 1:04d}"
    if batch_id in batches:
        raise ValueError(f"{batch_id} is already in the registry")
    specs = generate(cfg["grammar"], [r["spec"] for r in shelf["rules"]],
                     {e["hash"] for e in entries}, cfg["batch_size"], seed_of(batch_id))  # fmt: skip
    register(registry, specs, batch_id, git_head(), digest(__file__))
    trials = cfg["prior_trials"] + len(read_registry(registry)[0])
    print(f"{batch_id}: registered {len(specs)} rules; {trials} trials", flush=True)

    study = (load or Study)(cfg)
    data, years = study_data(study, cfg)
    blocks = Blocks(data)
    rows, base = [], {}
    for spec in specs:
        res, base[spec_hash(spec)] = screen(study, blocks, years, spec, cfg)
        rows.append({"hash": spec_hash(spec), "spec": spec, "development": res})
        print(f"  {canonical(spec)}: {res['entries']} entries, beats "
              f"{res['controls_beaten']}/{len(res['control_mean_bp'])}", flush=True)  # fmt: skip

    pooled = [r["development"]["base_daily_sharpe"] for rep in reports(out) for r in rep["rules"]]
    pooled += [r["development"]["base_daily_sharpe"] for r in rows]
    sessions = max(len(r) for r in base.values())
    bench = sharpe_benchmark(pooled, sessions, trials)
    g = cfg["gates"]["development"]
    for row in rows:
        dev = row["development"]
        dev["deflated_sharpe"] = fs.deflated_sharpe(base[row["hash"]].dropna().to_numpy(), bench)
        dev["gates"]["deflated_sharpe"] = dev["deflated_sharpe"] >= g["deflated_sharpe_min"]
        dev["passes_development"] = all(dev["gates"].values())
        if dev["passes_development"]:
            row["heldout"] = heldout(study, blocks, years, row["spec"], dev, cfg, out)
            if row["heldout"]["gates"]["pass"]:
                shelve(out, row, batch_id, cfg)

    report = {"batch": batch_id, "time": pd.Timestamp.now(tz="UTC").isoformat(),
              "git_head": git_head(), "module_sha256": digest(__file__),
              "config_sha256": digest(CONFIG), "trials": trials,
              "sharpe_benchmark_daily": bench, "pooled_rules": len(pooled),
              "generated": len(specs),
              "development_passes": sum(r["development"]["passes_development"] for r in rows),
              "heldout_sent": sum("heldout" in r for r in rows),
              "heldout_passed": sum(r.get("heldout", {}).get("gates", {}).get("pass", False)
                                    for r in rows),
              "shelf": len(read_shelf(out)["rules"]), "rules": rows}  # fmt: skip
    folder = out / batch_id
    folder.mkdir(exist_ok=True)
    write_json(folder / "report.json", finite(report))
    (folder / "report.md").write_text(markdown(report))
    return report


def shelve(out, row, batch_id, cfg):
    shelf = read_shelf(out)
    if len(shelf["rules"]) >= cfg["shelf_cap"]:
        return
    entry = next(e for e in read_registry(Path(out) / "registry.jsonl")[0]
                 if e["hash"] == row["hash"])  # fmt: skip
    f = cfg["gates"]["forward"]
    shelf["rules"].append(finite({
        "spec": row["spec"], "hash": row["hash"], "batch": batch_id,
        "registered": entry["time"], "git_head": entry["git_head"],
        "module_sha256": entry["module_sha256"], "shelved": pd.Timestamp.now(tz="UTC").isoformat(),
        "development": {"window": cfg["periods"]["development"],
                        "deflated_sharpe": row["development"]["deflated_sharpe"],
                        "stress_sharpe": row["development"]["summary"]["stress"]["sharpe"]},
        "heldout": {"window": cfg["periods"]["heldout"],
                    "alpha": row["heldout"]["stress"]["alpha"],
                    "alpha_t": row["heldout"]["stress"]["alpha_t"],
                    "alpha_t_min": row["heldout"]["alpha_t_min"]},
        "forward": {"min_ledger_sessions": f["min_ledger_sessions"],
                    "test": "Newey-West (5 lags) t of the book's daily return less its "
                            "moved-entry control book's, at or above max(2.0, one-sided normal "
                            "quantile of 1 - 0.05/m), m = shelf rules whose books were ever "
                            "started, this one included"},
        "ledger": live_reason(row["spec"]) or "ready"}))  # fmt: skip
    write_json(Path(out) / "shelf.json", shelf)


# Ledger: a shelf rule as two forward books for `paper_ledger`

# Blocks a 15:42 plan cannot feed as the backtest did: a book sees only adjusted bars, and
# today's open and volume in a close plan are IEX-only.
NOT_LIVE = {
    "gapz<=-2": "uses today's open, which a 15:42 plan has only from IEX",
    "gapz>=2": "uses today's open, which a 15:42 plan has only from IEX",
    "volume>2x": "uses today's volume, IEX-only at 15:42, and fills at the next open",
    "dollar60-top-half": "uses today's volume, IEX-only at 15:42",
    **dict.fromkeys(["news", "8k-unscheduled", "8k-results", "short-p>=2", "short-p<=-2"],
                    "needs news, 8-K or FINRA data, which the ledger does not give a book"),
}  # fmt: skip


def live_reason(spec):
    """Why a rule cannot run as a ledger book, or None."""
    return next((NOT_LIVE[spec[b]] for b in ("trigger", "universe") if spec[b] in NOT_LIVE), None)


def live_data(px, members, cfg):
    """`Blocks` data from a ledger book's market: adjusted bars (today's latest IEX trade as
    the last close in a close plan), today's members for every row, and the fixed groups."""
    close = px["close"]
    mask = pd.DataFrame(False, index=close.index, columns=close.columns)
    mask[[t for t in close.columns if t in members]] = True
    successors = json.loads(Path(cfg["data"]["groups_registration"]).read_text())["successors"]
    groups = [{"name": g["name"],
               "tickers": list(dict.fromkeys(t for x in g["tickers"]
                                             for t in [x, *successors.get(x, [])]
                                             if t in close.columns))}
              for g in json.loads(Path(cfg["data"]["groups"]).read_text())["groups"]]  # fmt: skip
    none = pd.DataFrame(0, index=close.index, columns=close.columns)
    spy = close["SPY"]
    return {"close": close, "open": px["open"], "volume": px["volume"],
            "switch": mask & False, "mask": mask, "spy_close": spy,
            "spy_ret": spy / spy.shift(1) - 1, "groups": groups, "news": none,
            "unscheduled": none, "results": none, "short_ratio": none * np.nan}  # fmt: skip


def moved_forward(sig, elig, today, rng, window=252):
    """Round 3's moved entries, run forward: each entry the rule signalled in the last
    `window` sessions moves to a random session of that window when its ticker is eligible,
    with the same side; those that land on `today` are today's control entries."""
    E, lo, out = elig.to_numpy(), max(today - window + 1, 0), []
    for d in sorted(x for x in sig if lo <= x <= today):
        for t, side, score in sig[d]:
            choices = lo + np.flatnonzero(E[lo : today + 1, elig.columns.get_loc(t)])
            if len(choices) and rng.choice(choices) == today:
                out.append((t, side, score))
    return out


def live_entries(spec, market, cfg, control_seed=None):
    """Today's entries for the rule, or for its control with a seed fixed per session."""
    blocks = Blocks(live_data(market["px"], market["members"], cfg))
    sig = signals(blocks, spec)
    today = len(blocks.index) - 1
    if control_seed is None:
        return sig.get(today, [])
    rng = np.random.default_rng([control_seed, int(f"{market['session']:%Y%m%d}")])
    return moved_forward(sig, blocks.elig, today, rng)


def ledger_targets(spec, view, market, cfg, control_seed=None):
    """Whole-share targets as `stock_events.simulate` trades: holdings leave after `hold`
    sessions, then entries, strongest first, take 5% of equity each while fewer than 20 are
    held; a stock already held is not entered again."""
    pos, price = cfg["positions"], market["px"]["close"].iloc[-1]
    target = {s: q for s, q in view["shares"].items() if view["age"].get(s, 0) < spec["hold"]}
    entries = live_entries(spec, market, cfg, control_seed)
    for t, side, _ in sorted(entries, key=lambda e: -e[2]):
        if len(target) >= pos["max_positions"]:
            break
        if t in target or not price.get(t, np.nan) > 0:
            continue
        q = int(side * pos["weight"] * view["equity"] / price[t])
        if q:
            target[t] = q
    return target


def ledger_pair(entry, cfg):
    """A shelf rule's two ledger books, the rule and its moved-entry control; none when the
    rule cannot run live. Book ids come from the spec hash, so an id never names another
    spec."""
    spec, h = entry["spec"], entry["hash"]
    if spec_hash(spec) != h:
        raise ValueError(f"Shelf entry {h[:12]} does not match its spec")
    if live_reason(spec):
        return []
    rule_id, seed = f"gen-{h[:12]}", seed_of(h)
    f = cfg["gates"]["forward"]

    def decide_rule(view, market):
        return ledger_targets(spec, view, market, cfg)

    def decide_control(view, market):
        return ledger_targets(spec, view, market, cfg, seed)

    base = {**cfg["ledger"], "allow_short": spec["side"] == "short",
            "registered": entry["shelved"][:10], "symbols": ["SPY"], "spec": spec,
            "shelf_hash": h, "module_sha256": digest(__file__)}  # fmt: skip
    rule = {"id": rule_id, "decide": decide_rule, **base,
            "pass_rule": f"Generator shelf rule {canonical(spec)}, shelved "
                         f"{entry['shelved'][:10]}. After at least {f['min_ledger_sessions']} "
                         f"ledger sessions, the Newey-West (5 lags) t of its daily return less "
                         f"{rule_id}-control's is at least max({f['t_floor']}, one-sided normal "
                         f"quantile of 1 - {f['family_alpha']}/m), m = shelf rules whose books "
                         "were ever started, this one included."}  # fmt: skip
    control_book = {"id": f"{rule_id}-control", "decide": decide_control, **base,
                    "control_seed": seed,
                    "pass_rule": f"Control for {rule_id}: round 3's moved entries run forward, "
                                 f"seed {seed}; not judged on its own."}  # fmt: skip
    return [rule, control_book]


def markdown(rep):
    lines = [f"# Rule generator {rep['batch']}", "",
             (f"{rep['generated']} rules generated; {rep['trials']} trials counted. "
              f"{rep['development_passes']} passed development, {rep['heldout_sent']} went to "
              f"the held-out years and {rep['heldout_passed']} passed. Shelf: {rep['shelf']}."),
             "",
             "| Rule | Entries | Controls beaten | Gross bp/day | Stress Sharpe | Deflated Sharpe | Development |",
             "|---|---:|---:|---:|---:|---:|---|"]  # fmt: skip
    for r in rep["rules"]:
        d = r["development"]
        s = d["summary"]["stress"]["sharpe"]
        lines.append(f"| `{canonical(r['spec'])}` | {d['entries']} | {d['controls_beaten']}/"
                     f"{len(d['control_mean_bp'])} | {fmt(d['gross_mean_bp'])} | {fmt(s)} | "
                     f"{fmt(d['deflated_sharpe'], 3)} | "
                     f"{'pass' if d['passes_development'] else 'fail'} |")  # fmt: skip
    for r in rep["rules"]:
        if "heldout" in r:
            h = r["heldout"]
            lines += ["", (f"Held out `{canonical(r['spec'])}`: stress alpha t "
                           f"{fmt(h['stress']['alpha_t'])} against {h['alpha_t_min']:.2f}; "
                           f"{'pass' if h['gates']['pass'] else 'fail'}.")]  # fmt: skip
    return "\n".join(lines) + "\n"


def fmt(x, digits=2):
    return "–" if x is None or not np.isfinite(x) else f"{x:.{digits}f}"


def status(cfg, out):
    out = Path(out)
    entries, _ = read_registry(out / "registry.jsonl")
    reps = reports(out)
    path = out / "heldout-receipts.json"
    return {"trials": cfg["prior_trials"] + len(entries), "prior_trials": cfg["prior_trials"],
            "registered": len(entries), "batches": len({e["batch"] for e in entries}),
            "development_passes": sum(r["development_passes"] for r in reps),
            "heldout_sent": len(json.loads(path.read_text())) if path.exists() else 0,
            "heldout_passed": sum(r["heldout_passed"] for r in reps),
            "shelf": {canonical(r["spec"]): r.get("ledger") for r in read_shelf(out)["rules"]},
            "shelf_cap": cfg["shelf_cap"]}  # fmt: skip


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["batch", "status", "verify"])
    parser.add_argument("--out", default=None, help="default: the config's output folder")
    parser.add_argument("--batch-id", default=None)
    args = parser.parse_args()
    cfg = json.loads(Path(CONFIG).read_text())
    out = Path(args.out or cfg["out"])
    if args.command == "batch":
        rep = run_batch(cfg, out, batch_id=args.batch_id)
        if rep:
            print(markdown(rep))
    elif args.command == "status":
        print(json.dumps(status(cfg, out), indent=2))
    else:
        problems = verify(out / "registry.jsonl")
        print("\n".join(problems) or "Registry chain intact")
        raise SystemExit(1 if problems else 0)


if __name__ == "__main__":
    main()
