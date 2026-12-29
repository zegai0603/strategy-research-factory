"""Overfitting controls and layered weighting for the strategy factory.

References: Bailey & López de Prado (2014) deflated Sharpe ratio; Bailey, Borwein,
López de Prado & Zhu (2017) probability of backtest overfitting via CSCV.
"""

import itertools
from statistics import NormalDist

import numpy as np
import pandas as pd

EULER = 0.5772156649015329
N01 = NormalDist()


def sharpe(r, periods=252):
    r = np.asarray(r, float)
    sd = r.std(ddof=1) if len(r) > 1 else 0.0
    return float(r.mean() / sd * np.sqrt(periods)) if sd > 0 else 0.0


def moments(r):
    r = np.asarray(r, float)
    sd = r.std()
    if sd == 0:
        return 0.0, 3.0
    z = (r - r.mean()) / sd
    return float((z**3).mean()), float((z**4).mean())


def expected_max_sharpe(variance, trials):
    """Expected maximum of `trials` zero-mean Sharpe estimates with the given variance."""
    if trials < 2 or variance <= 0:
        return 0.0
    a = N01.inv_cdf(1 - 1 / trials)
    b = N01.inv_cdf(1 - 1 / (trials * np.e))
    return float(np.sqrt(variance) * ((1 - EULER) * a + EULER * b))


def deflated_sharpe(r, benchmark):
    """Probability that the per-period Sharpe exceeds `benchmark` (also per period)."""
    r = np.asarray(r, float)
    n = len(r)
    sd = r.std(ddof=1)
    if n < 3 or sd == 0:
        return 0.0
    sr = r.mean() / sd
    skew, kurt = moments(r)
    denom = 1 - skew * sr + (kurt - 1) / 4 * sr**2
    return float(N01.cdf((sr - benchmark) * np.sqrt(n - 1) / np.sqrt(max(denom, 1e-12))))


def pbo(matrix, chunks=10):
    """CSCV probability that the in-sample best strategy ranks below the median out of sample.

    `matrix` is periods x strategies. Returns (pbo, logits).
    """
    m = np.asarray(matrix, float)
    parts = np.array_split(np.arange(len(m)), chunks)
    logits = []
    for train in itertools.combinations(range(chunks), chunks // 2):
        tr = np.concatenate([parts[i] for i in train])
        te = np.concatenate([parts[i] for i in range(chunks) if i not in train])
        best = np.argmax(column_sharpe(m[tr]))
        test = column_sharpe(m[te])
        rank = (test < test[best]).sum() + 0.5 * ((test == test[best]).sum() - 1) + 1
        w = rank / (m.shape[1] + 1)
        logits.append(np.log(w / (1 - w)))
    logits = np.array(logits)
    return float((logits <= 0).mean()), logits


def column_sharpe(m):
    sd = m.std(axis=0, ddof=1)
    return np.where(sd > 0, m.mean(axis=0) / np.where(sd > 0, sd, 1), 0.0)


def decorrelated(candidates, returns, max_corr, max_total, max_per_sleeve):
    """Greedy pick in candidate order, skipping anything too correlated with a pick."""
    picked = []
    per_sleeve = {}
    corr = returns[candidates.index].corr().fillna(0.0)
    for name, row in candidates.iterrows():
        if len(picked) >= max_total:
            break
        if per_sleeve.get(row.sleeve, 0) >= max_per_sleeve:
            continue
        if picked and corr.loc[name, picked].abs().max() > max_corr:
            continue
        picked.append(name)
        per_sleeve[row.sleeve] = per_sleeve.get(row.sleeve, 0) + 1
    return picked


def layered_weights(returns, sleeves, target_vol):
    """Inverse-vol within each sleeve, inverse-vol across sleeves, then scale to target vol.

    `returns` is in-sample days x picked strategies (unit notional each).
    """
    vol = returns.std(ddof=1).replace(0, np.nan)
    inner = (1 / vol).groupby(sleeves).transform(lambda x: x / x.sum()).fillna(0.0)
    sleeve_ret = (returns * inner).T.groupby(sleeves).sum().T
    svol = sleeve_ret.std(ddof=1).replace(0, np.nan)
    outer = (1 / svol) / (1 / svol).sum()
    w = inner * sleeves.map(outer).fillna(0.0)
    daily = float((returns @ w).std(ddof=1))
    scale = target_vol / np.sqrt(252) / daily if daily > 0 else 0.0
    return (w * scale).rename("weight"), outer.rename("sleeve_risk_share")


def random_subsets(returns, pool, size, draws, mask, seed):
    """Validation Sharpe of inverse-vol portfolios of random strategies from `pool`."""
    rng = np.random.default_rng(seed)
    pool = list(pool)
    out = []
    ins, oos = returns.loc[mask["fit"], pool], returns.loc[mask["eval"], pool]
    vol = ins.std(ddof=1).replace(0, np.nan)
    for _ in range(draws):
        pick = rng.choice(len(pool), size=min(size, len(pool)), replace=False)
        cols = [pool[i] for i in pick]
        w = (1 / vol[cols]).fillna(0.0)
        out.append(sharpe(oos[cols] @ w))
    return np.array(out)


def block_positive(r, blocks):
    by = pd.Series(np.asarray(r, float), index=blocks.index).groupby(blocks).sum()
    return float((by > 0).mean())
