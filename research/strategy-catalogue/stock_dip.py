"""Registered stock dip-buying study (stock-dip-registration.md)."""
import csv, numpy as np, pandas as pd, sys
U = '/mnt/user-data/uploads/test4/data'
SOURCES = {  # copied from intraday_research/stock_universe.py
    "AABA": [("YHOO", None, None)], "ANDV": [("TSO", None, "2017-07-31"), ("ANDV", "2017-08-01", None)],
    "APTV": [("DLPH", None, "2017-12-04"), ("APTV", "2017-12-05", None)],
    "BHGE": [("BHI", None, "2017-07-03"), ("BKR", "2017-07-05", None)], "BLL": [("BALL", None, None)],
    "CCE": [("CCEP", None, None)], "FI": [("FISV", None, None)],
    "IR": [("TT", None, "2020-02-28"), ("IR", "2020-03-02", None)], "JEC": [("J", None, None)],
    "PKI": [("RVTY", None, None)], "WLTW": [("WTW", None, None)], "WYND": [("TNL", None, None)]}

def load():
    f = pd.read_parquet(f'{U}/sp500-daily-2015-2025-all/bars.parquet')
    f['date'] = f.timestamp.dt.tz_convert('America/New_York').dt.date.astype(str)
    bars = {k: f.pivot(index='date', columns='symbol', values=k) for k in ['open', 'high', 'low', 'close']}
    sessions = bars['close'].index[bars['close'].notna().sum(axis=1) > 300]
    sessions = sessions[sessions <= '2025-12-31']
    with open(f'{U}/sp500-membership/history-20261019.csv') as fh:
        rows = list(csv.reader(fh))[1:]
    ch = {d: set(t.split(',')) for d, t in sorted(rows)}
    dates = sorted(ch); idx = np.searchsorted(dates, list(sessions), side='right') - 1
    tick = sorted(set().union(*(ch[dates[i]] for i in set(idx))))
    mask = pd.DataFrame(False, index=sessions, columns=tick)
    for i in sorted(set(idx)):
        mask.loc[np.asarray(sessions)[idx == i], sorted(ch[dates[i]])] = True
    out = {k: pd.DataFrame(np.nan, index=sessions, columns=tick) for k in bars}
    for t in tick:
        for src, a, b in SOURCES.get(t, [(t, None, None)]):
            if src not in bars['close']: continue
            rws = (sessions >= (a or sessions[0])) & (sessions <= (b or '2025-12-31'))
            for k in bars:
                out[k].loc[rws, t] = bars[k][src].reindex(sessions[rws]).to_numpy()
    # note: a source switch inside one ticker (5 cases) is treated as continuous adjusted price
    return out, mask

def indicators(px, mask):
    C, H, L = px['close'], px['high'], px['low']
    has = C.notna()
    hist = has.rolling(252, min_periods=1).sum()
    elig = mask & has & (C > 5) & (hist >= 240)
    Cf = C.ffill()
    ma200 = Cf.rolling(200, min_periods=190).mean(); ma5 = Cf.rolling(5).mean()
    d = Cf.diff(); up = d.clip(lower=0).ewm(alpha=0.5, min_periods=2).mean(); dn = (-d.clip(upper=0)).ewm(alpha=0.5, min_periods=2).mean()
    rsi = 100 - 100 / (1 + up / dn.replace(0, np.nan)); rsi[dn == 0] = 100
    ibs = (C - L) / (H - L).replace(0, np.nan)
    return elig, (Cf > ma200), rsi, ma5, ibs

def simulate(px, elig, trend, rsi, ma5, ibs, rule, at='close', slip=2.0, start='2017-01-01', plan=None, rng=None):
    """Return daily returns and the entry log. plan: {t: [hold_len,...]} for control runs."""
    dates = px['close'].index; T = len(dates)
    C, O = px['close'].to_numpy(), px['open'].to_numpy()
    E, TR, RS, M5, IB = elig.to_numpy(), trend.to_numpy(), rsi.to_numpy(), ma5.to_numpy(), ibs.to_numpy()
    s = slip / 1e4; t0 = int(np.searchsorted(dates, start))
    cash, pos = 1.0, {}   # pos[j] = [value, last_px, entry_t, hold_target]
    eq = np.full(T, np.nan); eq[t0 - 1] = 1.0; log = []; pending = None; closed = []
    for t in range(t0, T):
        # 1. mark to market (and execute pending orders at the open in delay mode)
        for j, p in pos.items():
            if at == 'open' and not np.isnan(O[t, j]):
                p[0] *= O[t, j] / p[1]; p[1] = O[t, j]
        if at == 'open' and pending is not None:
            sells, buys = pending
            for j in sells:
                if j in pos and not np.isnan(O[t, j]):
                    cash += pos.pop(j)[0] * (1 - s)
            equity = cash + sum(p[0] for p in pos.values())
            for j, hl in buys:
                if j in pos or np.isnan(O[t, j]) or len(pos) >= 10: continue
                amt = min(0.1 * equity, cash)
                if amt <= 0: break
                cash -= amt; pos[j] = [amt * (1 - s), O[t, j], t, hl]
            pending = None
        for j, p in pos.items():
            if not np.isnan(C[t, j]):
                p[0] *= C[t, j] / p[1]; p[1] = C[t, j]
        # 2. decide at the close
        sells = []
        for j, p in pos.items():
            held = t - p[2]
            if np.isnan(C[t, j]):
                if held >= 15: sells.append(j)   # stale: write off at last price
                continue
            if p[3] is not None:
                if held >= p[3]: sells.append(j)
            elif rule == 'ibs':
                if held >= 1: sells.append(j)
            else:
                if C[t, j] > M5[t, j] or held >= 10 or not E[t, j]: sells.append(j)
        free = 10 - (len(pos) - len(sells))
        held_now = set(pos) - set(sells)
        if plan is None:
            ok = E[t] & TR[t]
            if rule == 'ibs': score = np.where(ok & (IB[t] < 0.2), IB[t], np.nan)
            else: score = np.where(ok & (RS[t] < 10), RS[t], np.nan)
            cand = [j for j in np.argsort(score) if not np.isnan(score[j]) and j not in held_now][:max(free, 0)]
            buys = [(j, None) for j in cand]
        else:
            ok = np.where(E[t] & TR[t])[0]
            ok = [j for j in ok if j not in held_now]
            hls = plan.get(t, [])[:max(free, 0)]
            pick = rng.choice(ok, size=min(len(hls), len(ok)), replace=False) if len(ok) else []
            buys = list(zip(pick, hls))
        if at == 'close':
            for j in sells:
                p = pos.pop(j); closed.append((p[2], t - p[2])); cash += p[0] * (1 - s)
            equity = cash + sum(p[0] for p in pos.values())
            for j, hl in buys:
                amt = min(0.1 * equity, cash)
                if amt <= 1e-9: break
                cash -= amt; pos[j] = [amt * (1 - s), C[t, j], t, hl]; log.append((t, j))
        else:
            pending = (sells, buys); log.extend((t, j) for j, _ in buys)
        eq[t] = cash + sum(p[0] for p in pos.values())
    r = pd.Series(eq, index=pd.to_datetime(dates)).pct_change().loc[start:]
    return r, log, closed

def hold_plan(closed):
    plan = {}
    for t, h in closed: plan.setdefault(t, []).append(max(h, 1))
    return plan

if __name__ == '__main__':
    px, mask = load()
    print('sessions', len(mask), 'tickers', mask.shape[1], 'avg members', mask.sum(axis=1).mean().round(1))
    ind = indicators(px, mask)
    pd.to_pickle((px, mask, ind), 'stock_panel.pkl')
    print('eligible per day', ind[0].sum(axis=1).loc['2017':].describe().round(0).to_dict())
