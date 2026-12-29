"""Strategy factory: mass-generate rules, filter for overfitting, combine survivors in layers.

Two catalogues share the pipeline: intraday rules on minute bars (`horizon: intraday`) and
daily/weekly rules on daily bars traded at the next open (`horizon: daily`).
Pipeline: generate a fixed rule catalogue -> unit-notional daily returns per rule under
three cost/delay scenarios -> in-sample gates, deflated Sharpe and CSCV overfitting check
-> decorrelated picks -> inverse-vol weights within market/horizon sleeves and across
sleeves -> one netted $100,000 account simulation with per-order fees. Only in-sample
sessions choose rules or weights; validation and test are reported, never used to select.
No order submission, broker connection, data download or reserved-holdout read.
"""

import argparse
import html
import json
import shutil
import time
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from intraday_research.factory_data import load_daily_panel, load_panel
from intraday_research.factory_selection import (
    block_positive,
    decorrelated,
    deflated_sharpe,
    expected_max_sharpe,
    layered_weights,
    pbo,
    random_subsets,
    sharpe,
)
from intraday_research.factory_strategies import (
    Features,
    daily_positions,
    generate,
    generate_daily,
    overnight,
    positions,
)
from intraday_research.market_data import write_json
from intraday_research.project import source_hashes

CONFIG = "config/strategy_factory.json"
SOURCES = [
    "intraday_research/factory_data.py",
    "intraday_research/factory_strategies.py",
    "intraday_research/factory_selection.py",
    "intraday_research/strategy_factory.py",
    "intraday_research/market_data.py",
    CONFIG,
    "uv.lock",
]
SCENARIOS = ["base", "stress", "delay"]


class Engine:
    """Unit-notional rule returns on the finest bar grid, aggregated to sessions."""

    def __init__(self, panel, plan):
        self.panel, self.plan = panel, plan
        self.base = min(plan["bar_minutes"])
        b = panel.bars[self.base]
        self.grid = b
        close = b.close.to_numpy()
        nxt = np.vstack([close[1:], close[-1:]])
        self.ret = np.where(b.last[:, None], 0.0, nxt / close - 1)
        self.first = b.pos == 0
        s = panel.sessions
        nxt_open = panel.day_open.shift(-1).to_numpy()
        ok = s.consecutive.shift(-1, fill_value=False).to_numpy()[:, None]
        self.overnight_ret = np.where(ok, nxt_open / panel.day_close.to_numpy() - 1, 0.0)
        self.overnight_ret = np.nan_to_num(self.overnight_ret)
        price = b.close.median()
        self.cost = {k: per_side_cost(plan["costs"], price, k) for k in ["base", "stress"]}
        self.features = Features(panel)
        self.col = {s: i for i, s in enumerate(panel.symbols)}

    def expand(self, series, minutes):
        """Map a coarse decision (made at its bar close) onto the fine grid."""
        if minutes == self.base:
            return series.to_numpy(float)
        stamp = series.index + pd.to_timedelta(int(minutes - self.base), unit="min")
        fine = pd.Series(np.nan, index=self.grid.close.index)
        fine.loc[stamp[stamp.isin(fine.index)]] = series.to_numpy(float)[stamp.isin(fine.index)]
        out = fine.groupby(self.grid.code).ffill().fillna(0.0).to_numpy()
        out[self.grid.last] = 0.0
        return out

    def legs(self, spec):
        if spec.horizon == "overnight":
            return {spec.symbols[0]: overnight(spec, self.panel).to_numpy(float)}
        return {s: self.expand(p, spec.minutes) for s, p in positions(spec, self.features).items()}

    def delayed(self, p):
        out = np.r_[0.0, p[:-1]]
        out[self.first] = 0.0
        out[self.grid.last] = 0.0
        return out

    def returns(self, spec):
        """Daily unit-notional returns per scenario plus activity counts."""
        days = len(self.panel.sessions)
        out = {k: np.zeros(days) for k in SCENARIOS}
        active = np.zeros(days, bool)
        entries = 0
        for sym, p in self.legs(spec).items():
            j = self.col[sym]
            if spec.horizon == "overnight":
                gross = p * self.overnight_ret[:, j]
                for k in SCENARIOS:
                    c = self.cost["stress" if k == "stress" else "base"][sym]
                    out[k] += gross - 2 * np.abs(p) * c
                active |= p != 0
                entries += int((p != 0).sum())
                continue
            for k in SCENARIOS:
                q = self.delayed(p) if k == "delay" else p
                prev = np.r_[0.0, q[:-1]]
                prev[self.first] = 0.0
                c = self.cost["stress" if k == "stress" else "base"][sym]
                bar = q * self.ret[:, j] - np.abs(q - prev) * c
                out[k] += np.bincount(self.grid.code, weights=bar, minlength=days)
            active |= np.bincount(self.grid.code, weights=np.abs(p), minlength=days) > 0
            prev = np.r_[0.0, p[:-1]]
            prev[self.first] = 0.0
            entries += int(((p != 0) & (np.sign(p) != np.sign(prev))).sum())
        return out, active, entries


class DailyEngine:
    """Unit-notional returns of rules decided at a session close and traded at the next open.

    A target decided at close t is held from open t+1 to open t+2 (base and stress) or from
    open t+2 (delay); each session's return is open-to-open on dividend-adjusted prices.
    """

    def __init__(self, panel, plan):
        self.panel, self.plan = panel, plan
        o = panel.open.to_numpy()
        self.ret = np.nan_to_num(np.vstack([o[1:] / o[:-1] - 1, np.zeros((1, o.shape[1]))]))
        price = panel.close.median()
        self.cost = {k: per_side_cost(plan["costs"], price, k) for k in ["base", "stress"]}
        self.col = {s: i for i, s in enumerate(panel.symbols)}

    def legs(self, spec):
        return {s: p.to_numpy(float) for s, p in daily_positions(spec, self.panel).items()}

    @staticmethod
    def held(p, lag):
        return np.r_[np.zeros(lag), p[:-lag]]

    def returns(self, spec):
        days = len(self.panel.sessions)
        out = {k: np.zeros(days) for k in SCENARIOS}
        active = np.zeros(days, bool)
        entries = 0
        for sym, p in self.legs(spec).items():
            j = self.col[sym]
            for k in SCENARIOS:
                q = self.held(p, 2 if k == "delay" else 1)
                c = self.cost["stress" if k == "stress" else "base"][sym]
                out[k] += q * self.ret[:, j] - np.abs(q - np.r_[0.0, q[:-1]]) * c
            q = self.held(p, 1)
            active |= q != 0
            entries += int(((q != 0) & (np.sign(q) != np.sign(np.r_[0.0, q[:-1]]))).sum())
        return out, active, entries


def per_side_cost(costs, price, scenario):
    """Slippage plus per-share fees as a fraction of a reference-size order."""
    shares = costs["reference_order_notional"] / price
    commission = np.maximum(costs["minimum_commission"], costs["commission_per_share"] * shares)
    fees = commission * (1 + costs["service_tax_rate"]) + costs["other_fees_per_share"] * shares
    return (
        costs["slippage_bps"][scenario] / 1e4 + fees / costs["reference_order_notional"]
    ).to_dict()


def build_catalogue(panel, plan, log=print):
    if plan["horizon"] == "daily":
        engine, specs = DailyEngine(panel, plan), generate_daily(panel.symbols)
    else:
        engine, specs = Engine(panel, plan), generate(panel.symbols, plan["bar_minutes"])
    names = [s.name for s in specs]
    if len(set(names)) != len(names):
        raise ValueError("Duplicate rule names in the catalogue")
    days = panel.sessions.index
    mats = {k: np.zeros((len(days), len(specs))) for k in SCENARIOS}
    rows = []
    start = time.time()
    for i, spec in enumerate(specs):
        out, active, entries = engine.returns(spec)
        for k in SCENARIOS:
            mats[k][:, i] = out[k]
        rows.append({"name": spec.name, "family": spec.family, "symbols": "/".join(spec.symbols),
                     "minutes": spec.minutes, "horizon": spec.horizon, "sleeve": spec.sleeve,
                     "params": json.dumps(dict(spec.params)), "active": active,
                     "entries": entries})  # fmt: skip
        if (i + 1) % 250 == 0:
            log(f"  {i + 1}/{len(specs)} rules simulated ({time.time() - start:.0f}s)")
    returns = {k: pd.DataFrame(v, index=days, columns=names) for k, v in mats.items()}
    return specs, pd.DataFrame(rows).set_index("name"), returns, engine


def score(table, returns, sessions, gates):
    ins = sessions.split == "in_sample"
    blocks = sessions.block[ins]
    out = table.drop(columns="active").copy()
    active = np.vstack(table.active.to_numpy()).T
    out["active_days_in_sample"] = active[ins.to_numpy()].sum(axis=0)
    for split in ["in_sample", "validation", "test"]:
        m = sessions.split == split
        for k in SCENARIOS:
            out[f"sharpe_{k}_{split}"] = returns[k].loc[m].apply(sharpe)
        out[f"return_base_{split}"] = returns["base"].loc[m].sum()
    out["mean_bps_in_sample"] = returns["base"].loc[ins].mean() * 1e4
    out["positive_blocks"] = returns["base"].loc[ins].apply(lambda r: block_positive(r, blocks))
    eligible = out.active_days_in_sample >= gates["min_active_days"]
    daily_sr = returns["base"].loc[ins, eligible].apply(lambda r: sharpe(r, 1))
    benchmark = expected_max_sharpe(float(daily_sr.var()), len(out))
    out["deflated_sharpe"] = returns["base"].loc[ins].apply(lambda r: deflated_sharpe(r, benchmark))
    out["eligible"] = eligible
    out["candidate"] = (
        eligible
        & (out.sharpe_base_in_sample >= gates["min_sharpe"])
        & (out.sharpe_stress_in_sample >= gates["min_stress_sharpe"])
        & (out.sharpe_delay_in_sample >= gates["min_delay_sharpe"])
        & (out.positive_blocks >= gates["min_positive_blocks"])
    )
    return out, benchmark


def select(scored, returns, sessions, plan):
    ins = sessions.split == "in_sample"
    sel = plan["selection"]
    cands = scored[scored.candidate].sort_values("sharpe_base_in_sample", ascending=False)
    picked = decorrelated(cands, returns["base"].loc[ins], sel["max_corr"],
                          sel["max_strategies"], sel["max_per_sleeve"])  # fmt: skip
    if not picked:
        return picked, pd.Series(dtype=float), pd.Series(dtype=float)
    weights, sleeves = layered_weights(
        returns["base"].loc[ins, picked],
        scored.loc[picked, "sleeve"],
        plan["portfolio"]["target_vol"],
    )
    return picked, weights, sleeves


def net_targets(engine, specs, weights):
    """Netted account fractions per symbol: intraday on the fine grid, overnight per session."""
    b = engine.grid
    intraday = np.zeros(b.close.shape)
    nightly = np.zeros(engine.panel.day_close.shape)
    by_name = {s.name: s for s in specs}
    for name, w in weights.items():
        spec = by_name[name]
        for sym, p in engine.legs(spec).items():
            target = nightly if spec.horizon == "overnight" else intraday
            target[:, engine.col[sym]] += w * p
    return intraday, nightly


def simulate_account(engine, intraday, nightly, plan, scenario):
    """$100,000 account, compounding daily, netted orders, per-order fees and slippage."""
    costs, account = plan["costs"], plan["portfolio"]
    b, s = engine.grid, engine.panel.sessions
    slip = costs["slippage_bps"]["stress" if scenario == "stress" else "base"] / 1e4
    close, ret = b.close.to_numpy(), engine.ret
    if scenario == "delay":
        intraday = np.column_stack(
            [engine.delayed(intraday[:, j]) for j in range(intraday.shape[1])]
        )
    starts = np.flatnonzero(engine.first)
    ends = np.r_[starts[1:], len(close)]
    equity = account["initial_equity"]
    rows = []
    for d, (a, z) in enumerate(zip(starts, ends)):
        held = np.zeros(close.shape[1])
        pnl = fees = slipped = traded = borrow = 0.0
        gross = 0.0
        for t in range(a, z):
            want = intraday[t] * equity
            delta = want - held
            go_ = np.abs(delta) >= account["min_trade_notional"]
            if go_.any():
                notional = np.abs(delta[go_])
                fees += order_fees(costs, notional / close[t, go_]).sum()
                slipped += slip * notional.sum()
                traded += notional.sum()
                held = np.where(go_, want, held)
            gross = max(gross, np.abs(held).sum() / equity)
            pnl += held @ ret[t]
            borrow += account["borrow_rate"] / 360 * np.clip(-held, 0, None).sum() / (z - a)
        night = nightly[d] * equity
        if np.abs(night).sum() > 0:
            notional = np.abs(night[np.abs(night) >= account["min_trade_notional"]])
            px_close, px_open = (
                engine.panel.day_close.iloc[d],
                engine.panel.day_open.shift(-1).iloc[d],
            )
            live = np.abs(night) >= account["min_trade_notional"]
            fees += order_fees(costs, notional / px_close.to_numpy()[live]).sum()
            fees += order_fees(costs, notional / px_open.to_numpy()[live]).sum()
            slipped += 2 * slip * notional.sum()
            traded += 2 * notional.sum()
            pnl += night[live] @ engine.overnight_ret[d][live]
            borrow += account["borrow_rate"] / 360 * np.clip(-night[live], 0, None).sum()
            gross = max(gross, np.abs(night).sum() / equity)
        net = pnl - fees - slipped - borrow
        rows.append({"date": s.index[d], "split": s.split.iloc[d], "equity_start": equity,
                     "gross_pnl": pnl, "fees": fees, "slippage": slipped, "borrow": borrow,
                     "net_pnl": net, "traded_notional": traded, "max_gross": gross})  # fmt: skip
        equity += net
    out = pd.DataFrame(rows).set_index("date")
    out["return"] = out.net_pnl / out.equity_start
    return out


def daily_targets(engine, specs, weights):
    """Netted account fractions per session and symbol, decided at each close."""
    out = np.zeros(engine.panel.close.shape)
    by_name = {s.name: s for s in specs}
    for name, w in weights.items():
        for sym, p in engine.legs(by_name[name]).items():
            out[:, engine.col[sym]] += w * p
    return out


def simulate_daily_account(engine, targets, plan, scenario):
    """$100,000 account rebalanced at each open to the targets decided at earlier closes."""
    costs, account = plan["costs"], plan["portfolio"]
    s, panel = engine.panel.sessions, engine.panel
    slip = costs["slippage_bps"]["stress" if scenario == "stress" else "base"] / 1e4
    lag = 2 if scenario == "delay" else 1
    want_frac = np.vstack([np.zeros((lag, targets.shape[1])), targets[:-lag]])
    opens = panel.open.to_numpy()
    dates = pd.to_datetime(s.index)
    nights = np.r_[np.diff(dates).astype("timedelta64[D]").astype(int), 1]
    equity = account["initial_equity"]
    held = np.zeros(targets.shape[1])
    rows = []
    for d in range(len(s)):
        want = want_frac[d] * equity
        delta = want - held
        go_ = np.abs(delta) >= account["min_trade_notional"]
        notional = np.abs(delta[go_])
        fees = order_fees(costs, notional / opens[d, go_]).sum() if go_.any() else 0.0
        slipped = slip * notional.sum()
        held = np.where(go_, want, held)
        pnl = held @ engine.ret[d]
        borrow = account["borrow_rate"] / 360 * nights[d] * np.clip(-held, 0, None).sum()
        net = pnl - fees - slipped - borrow
        rows.append({"date": s.index[d], "split": s.split.iloc[d], "equity_start": equity,
                     "gross_pnl": pnl, "fees": fees, "slippage": slipped, "borrow": borrow,
                     "net_pnl": net, "traded_notional": notional.sum(),
                     "max_gross": np.abs(held).sum() / equity})  # fmt: skip
        held = held * (1 + engine.ret[d])
        equity += net
    out = pd.DataFrame(rows).set_index("date")
    out["return"] = out.net_pnl / out.equity_start
    return out


def passive_sharpe(engine, sessions):
    """Sharpe by split of holding every symbol long, inverse to in-sample volatility, no costs."""
    ret = pd.DataFrame(engine.ret, index=sessions.index)
    ins = sessions.split == "in_sample"
    w = 1 / ret[ins].std()
    mix = ret @ (w / w.sum())
    return {k: round(sharpe(mix[sessions.split == k]), 3) for k in ["in_sample", "validation",
                                                                    "test"]}  # fmt: skip


def order_fees(costs, shares):
    commission = np.maximum(costs["minimum_commission"], costs["commission_per_share"] * shares)
    return commission * (1 + costs["service_tax_rate"]) + costs["other_fees_per_share"] * shares


def gross_scale(engine, intraday, nightly, sessions, cap):
    ins = (sessions.split == "in_sample").to_numpy()
    fine = ins[engine.grid.code]
    peak = max(np.abs(intraday[fine]).sum(axis=1).max(initial=0),
               np.abs(nightly[ins]).sum(axis=1).max(initial=0))  # fmt: skip
    return min(1.0, cap / peak) if peak > 0 else 1.0


def summarize(daily):
    out = {}
    for split, part in daily.groupby("split", sort=False):
        r = part["return"]
        curve = (1 + r).cumprod()
        out[split] = {
            "sessions": len(r),
            "net_pnl": round(float(part.net_pnl.sum()), 2),
            "total_return": round(float(curve.iloc[-1] - 1), 5),
            "annualized_vol": round(float(r.std(ddof=1) * np.sqrt(252)), 5),
            "sharpe": round(sharpe(r), 3),
            "max_drawdown": round(float((curve / curve.cummax() - 1).min()), 5),
            "positive_days": round(float((r > 0).mean()), 3),
            "fees": round(float(part.fees.sum()), 2),
            "slippage": round(float(part.slippage.sum()), 2),
            "turnover_x": round(float((part.traded_notional / part.equity_start).sum()), 1),
            "max_gross": round(float(part.max_gross.max()), 3),
        }
    return out


def verdict(results, null_pct, rules):
    base, stress = results["base"], results["stress"]
    checks = {
        "validation_sharpe": base["validation"]["sharpe"] >= rules["min_validation_sharpe"],
        "validation_stress_positive": stress["validation"]["net_pnl"] > 0,
        "test_sharpe": base["test"]["sharpe"] >= rules["min_test_sharpe"],
        "beats_random_picks": null_pct >= rules["min_null_percentile"],
    }
    return all(checks.values()), checks


def run(out, plan_path=CONFIG, log=print):
    out = Path(out)
    if out.exists():
        raise ValueError(f"Output directory already exists: {out}")
    plan = json.loads(Path(plan_path).read_text())
    out.mkdir(parents=True)
    write_json(out / "sources.json", source_hashes(SOURCES))
    shutil.copy2(plan_path, out / "config.json")
    log("Loading panel")
    panel = load_daily_panel(plan) if plan["horizon"] == "daily" else load_panel(plan)
    sessions = panel.sessions
    write_json(out / "data_report.json", panel.report)
    log(f"Simulating rule catalogue on {len(sessions)} sessions")
    specs, table, returns, engine = build_catalogue(panel, plan, log)
    scored, benchmark = score(table, returns, sessions, plan["gates"])
    ins = sessions.split == "in_sample"
    pool = scored.index[scored.eligible]
    overfit, logits = pbo(returns["base"].loc[ins, pool].to_numpy(), plan["pbo_chunks"])
    picked, weights, sleeve_share = select(scored, returns, sessions, plan)
    scored.to_csv(out / "catalogue.csv")
    for k in SCENARIOS:
        returns[k].to_parquet(out / f"rule_returns_{k}.parquet")
    summary = {
        "rules": len(specs),
        "eligible": int(scored.eligible.sum()),
        "candidates": int(scored.candidate.sum()),
        "picked": len(picked),
        "deflated_sharpe_benchmark_daily": benchmark,
        "deflated_sharpe_ge_0.95": int((scored.deflated_sharpe >= 0.95).sum()),
        "pbo_best_rule": overfit,
        "families": scored.groupby("family").size().to_dict(),
        "data": {k: v for k, v in panel.report.items() if k != "dropped_sessions"},
    }
    if plan["horizon"] == "daily":
        summary["passive_inverse_vol_sharpe"] = passive_sharpe(engine, sessions)
    if not picked:
        summary["verdict"] = "No rule passed the in-sample gates; nothing to combine."
        write_json(out / "summary.json", summary)
        report(out, summary, scored, None, None, None, None)
        return summary
    cap = plan["portfolio"]["max_gross"]
    if plan["horizon"] == "daily":
        targets = daily_targets(engine, specs, weights)
        peak = np.abs(targets[ins.to_numpy()]).sum(axis=1).max(initial=0)
        scale = min(1.0, cap / peak) if peak > 0 else 1.0
        targets = targets * scale
        daily = {k: simulate_daily_account(engine, targets, plan, k) for k in SCENARIOS}
    else:
        intraday, nightly = net_targets(engine, specs, weights)
        scale = gross_scale(engine, intraday, nightly, sessions, cap)
        intraday, nightly = intraday * scale, nightly * scale
        daily = {k: simulate_account(engine, intraday, nightly, plan, k) for k in SCENARIOS}
    weights = weights * scale
    picks = scored.loc[picked, ["family", "symbols", "minutes", "sleeve", "params",
                                "sharpe_base_in_sample", "sharpe_stress_in_sample",
                                "positive_blocks", "deflated_sharpe"]].assign(weight=weights)  # fmt: skip
    picks.to_csv(out / "selected.csv")
    for k, frame in daily.items():
        frame.to_csv(out / f"portfolio_{k}.csv")
    results = {k: summarize(v) for k, v in daily.items()}
    mask = {"fit": ins, "eval": sessions.split == "validation"}
    null = random_subsets(
        returns["base"], pool, len(picked), plan["null_draws"], mask, plan["seed"]
    )
    unit = returns["base"].loc[mask["eval"], picked] @ weights
    null_pct = float((null < sharpe(unit)).mean())
    ok, checks = verdict(results, null_pct, plan["advance"])
    summary.update({
        "gross_scale": scale,
        "sleeve_risk_share": sleeve_share.round(4).to_dict(),
        "portfolio": results,
        "null_validation_sharpe": {"selected": sharpe(unit), "percentile": null_pct,
                                   "median_random": float(np.median(null))},
        "checks": checks,
        "advances": ok,
        "verdict": ("Advance to paper trading and the reserved 2026 holdout" if ok else
                    "Does not advance: see failed checks"),
    })  # fmt: skip
    write_json(out / "summary.json", summary)
    report(out, summary, scored, picks, daily, logits, null)
    return summary


def table_html(frame, digits=3):
    return frame.to_html(float_format=lambda x: f"{x:,.{digits}f}", border=0, classes="t")


def report(out, summary, scored, picks, daily, logits, null):
    parts = [f"<h1>Strategy factory</h1><p><b>{html.escape(summary['verdict'])}</b></p>"]
    funnel = pd.Series({"Rules generated": summary["rules"],
                        "Enough in-sample activity": summary["eligible"],
                        "Passed in-sample gates": summary["candidates"],
                        "Picked after decorrelation": summary["picked"],
                        "Deflated Sharpe >= 0.95": summary["deflated_sharpe_ge_0.95"]})  # fmt: skip
    parts.append("<h2>Funnel</h2>" + funnel.to_frame("count").to_html(border=0, classes="t"))
    parts.append(f"<p>CSCV probability that the in-sample best rule is below median out of "
                 f"sample: <b>{summary['pbo_best_rule']:.2f}</b>.</p>")  # fmt: skip
    fam = scored.groupby("family").agg(
        rules=("sharpe_base_in_sample", "size"),
        median_is_sharpe=("sharpe_base_in_sample", "median"),
        candidates=("candidate", "sum"),
        median_val_sharpe=("sharpe_base_validation", "median"),
    )
    parts.append("<h2>Families</h2>" + table_html(fam, 2))
    if picks is not None:
        parts.append("<h2>Selected rules (in-sample metrics only)</h2>" + table_html(picks, 3))
        res = pd.DataFrame({(k, split): v for k, by in summary["portfolio"].items()
                            for split, v in by.items()}).T  # fmt: skip
        parts.append("<h2>Netted $100,000 account</h2>" + table_html(res, 3))
        n = summary["null_validation_sharpe"]
        parts.append(f"<p>Validation Sharpe of the selected unit-notional mix: {n['selected']:.2f};"
                     f" random same-size mixes median {n['median_random']:.2f}; selected beats "
                     f"{n['percentile']:.0%} of them.</p>")  # fmt: skip
        if "passive_inverse_vol_sharpe" in summary:
            b = summary["passive_inverse_vol_sharpe"]
            parts.append("<p>Passive comparison, every symbol long at inverse in-sample volatility "
                         "and no costs: Sharpe " + ", ".join(f"{k} {v:.2f}" for k, v in b.items())
                         + ".</p>")  # fmt: skip
        parts.append("<p>Checks: " + ", ".join(f"{k}={'pass' if v else 'fail'}"
                                               for k, v in summary["checks"].items()) + "</p>")  # fmt: skip
        fig = go.Figure()
        for k, frame in daily.items():
            fig.add_scatter(x=frame.index, y=frame.equity_start + frame.net_pnl, name=k)
        for split in ["validation", "test"]:
            first = daily["base"].index[daily["base"].split == split]
            if len(first):
                fig.add_vline(x=first[0], line_dash="dot")
        fig.update_layout(title="Account equity (sessions are not contiguous before 2025)",
                          xaxis_type="category", height=420)  # fmt: skip
        parts.append(fig.to_html(full_html=False, include_plotlyjs="inline"))
        monthly = daily["base"].groupby(daily["base"].index.str[:7]).net_pnl.sum()
        parts.append("<h2>Monthly net P&amp;L (base)</h2>" + table_html(monthly.to_frame(), 0))
    css = ("<style>body{font:14px system-ui;margin:24px;max-width:1200px}"
           ".t{border-collapse:collapse}.t td,.t th{padding:3px 8px;border-bottom:1px solid #ddd;"
           "text-align:right}</style>")  # fmt: skip
    (Path(out) / "report.html").write_text(
        f"<!doctype html><meta charset=utf-8><title>Strategy factory</title>{css}" + "".join(parts)
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    go_ = sub.add_parser("run", help="Run the full factory into a new output directory")
    go_.add_argument("--out", required=True)
    go_.add_argument("--config", default=CONFIG)
    args = parser.parse_args()
    summary = run(args.out, args.config)
    print(json.dumps({k: summary[k] for k in ["rules", "candidates", "picked", "verdict"]}))


if __name__ == "__main__":
    main()
