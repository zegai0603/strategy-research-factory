"""Run the registered stock_rsi2 rule on Yahoo bars, 1998-2015 (stock-dip-long-registration.md).

Run from the test4 root:  uv run python research/strategy-catalogue/stock_dip_long.py [data_dir] [start] [end]
"""
import csv, json, sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).parent))
import stock_dip as sd

DATA = sys.argv[1] if len(sys.argv) > 1 else 'data/sp500-yahoo-1995-2015'
START = sys.argv[2] if len(sys.argv) > 2 else '1998-01-01'
END = sys.argv[3] if len(sys.argv) > 3 else '2015-12-31'
OUT = Path(sys.argv[4] if len(sys.argv) > 4 else 'runs/stock-dip-long')
MEMBERS = 'data/sp500-membership/history-20261019.csv'

def load():
    f = pd.read_parquet(f'{DATA}/bars.parquet')
    f = f[f.date <= END]
    spy = f[f.symbol == 'SPY'].set_index('date').close
    f = f[f.symbol != 'SPY']
    f['ticker'] = f.symbol.str.replace('-', '.', regex=False)
    px = {k: f.pivot_table(index='date', columns='ticker', values=k, aggfunc='last') for k in ['open', 'high', 'low', 'close']}
    sessions = spy.index[(spy.index >= '1996-01-01')]
    with open(MEMBERS) as fh:
        rows = list(csv.reader(fh))[1:]
    ch = {d: set(t.split(',')) for d, t in sorted(rows)}
    dates = sorted(ch); idx = np.searchsorted(dates, list(sessions), side='right') - 1
    tick = sorted(set().union(*(ch[dates[i]] for i in set(idx))))
    mask = pd.DataFrame(False, index=sessions, columns=tick)
    for i in sorted(set(idx)):
        mask.loc[np.asarray(sessions)[idx == i], sorted(ch[dates[i]])] = True
    px = {k: v.reindex(index=sessions, columns=tick) for k, v in px.items()}
    return px, mask, spy.reindex(sessions)

def nw_t(y, x, lags=5):
    X = np.column_stack([np.ones(len(x)), x]); b = np.linalg.lstsq(X, y, rcond=None)[0]; e = y - X @ b
    XtXi = np.linalg.inv(X.T @ X); S = (X * e[:, None]).T @ (X * e[:, None])
    for L in range(1, lags + 1):
        w = 1 - L / (lags + 1); G = (X[L:] * e[L:, None]).T @ (X[:-L] * e[:-L, None]); S += w * (G + G.T)
    V = XtXi @ S @ XtXi
    return b[0], b[0] / np.sqrt(V[0, 0]), b[1]

def sh(r): return r.mean() / r.std() * np.sqrt(252)

if __name__ == '__main__':
    px, mask, spy = load()
    has = px['close'].notna()
    cov = ((mask & has).sum(axis=1) / mask.sum(axis=1)).groupby(pd.to_datetime(mask.index).year).mean()
    elig, trend, rsi, ma5, ibs = sd.indicators(px, mask)
    spyr = spy.pct_change(); spyr.index = pd.to_datetime(spyr.index)
    res = {}
    for lab, at, slip in [('gross', 'close', 0.0), ('base', 'close', 2.0), ('stress', 'close', 5.0), ('harsh', 'close', 10.0), ('delay', 'open', 2.0)]:
        r, log, closed = sd.simulate(px, elig, trend, rsi, ma5, ibs, 'rsi2', at=at, slip=slip, start=START)
        res[lab] = r
        if lab == 'gross': plan = sd.hold_plan(closed); ntr = len(log)
    ctrl = [sd.simulate(px, elig, trend, rsi, ma5, ibs, 'rsi2', at='close', slip=0.0, start=START, plan=plan, rng=np.random.default_rng(s))[0] for s in range(20)]
    st = res['stress']; x = spyr.reindex(st.index).fillna(0.0)
    mid = st.index[len(st) // 2]
    a, t, beta = nw_t(st.values, x.values)
    halves = {}
    for nm, sl in [('first', slice(None, mid)), ('second', slice(mid, None))]:
        ah, th, _ = nw_t(st.loc[sl].values, x.loc[sl].values); halves[nm] = {'alpha_yr': ah * 252, 't': th}
    summary = {
        'period': [START, END], 'trades': ntr, 'coverage_by_year': cov.round(3).to_dict(),
        'sharpe': {k: sh(v) for k, v in res.items()}, 'spy_sharpe': sh(x),
        'total_return': {k: float((1 + v).prod() - 1) for k, v in res.items()}, 'spy_total': float((1 + x).prod() - 1),
        'maxdd_base': float(((1 + res['base']).cumprod() / (1 + res['base']).cumprod().cummax() - 1).min()),
        'stress_alpha_yr': a * 252, 'stress_alpha_t_nw5': t, 'beta': beta, 'halves_split_at': str(mid.date()), 'halves': halves,
        'controls_beaten_gross_mean': int(sum(res['gross'].mean() > c.mean() for c in ctrl)),
        'controls_median_sharpe': float(np.median([sh(c) for c in ctrl])),
        'yearly_base': (res['base'].groupby(res['base'].index.year).apply(lambda z: (1 + z).prod() - 1)).round(4).to_dict(),
        'yearly_spy': (x.groupby(x.index.year).apply(lambda z: (1 + z).prod() - 1)).round(4).to_dict(),
    }
    summary['pass'] = {'1_sharpe_0.2_above_spy': bool(summary['sharpe']['stress'] >= summary['spy_sharpe'] + 0.2),
                       '2_alpha_t_ge_2': bool(t >= 2.0), '3_alpha_positive_both_halves': bool(all(h['alpha_yr'] > 0 for h in halves.values()))}
    OUT.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(res).to_csv(OUT / 'returns.csv')
    json.dump(summary, open(OUT / 'summary.json', 'w'), indent=1, default=float)
    print(json.dumps(summary, indent=1, default=float))
