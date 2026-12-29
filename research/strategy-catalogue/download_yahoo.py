"""Download Yahoo daily bars for every S&P 500 member of 1996-2015 (stock-dip-long-registration.md).

Run from the test4 root:  uv run --with yfinance python research/strategy-catalogue/download_yahoo.py
Writes data/sp500-yahoo-1995-2015/{bars.parquet,manifest.json}. Nothing after 2015 is requested.
"""
import csv, json, sys, time
from pathlib import Path
import pandas as pd, yfinance as yf

OUT = Path('data/sp500-yahoo-1995-2015')
START, END = '1995-01-01', '2016-01-01'   # END is exclusive in yfinance
if OUT.exists():
    sys.exit(f'{OUT} exists; choose a new folder to keep the original snapshot')
with open('data/sp500-membership/history-20261019.csv') as fh:
    rows = list(csv.reader(fh))[1:]
tick = sorted(set().union(*(set(t.split(',')) for d, t in rows if '1996-01-01' <= d <= '2015-12-31')))
ymap = {t: t.replace('.', '-') for t in tick}
frames, missing = [], []
syms = list(ymap.values()) + ['SPY']
for i in range(0, len(syms), 50):
    chunk = syms[i:i + 50]
    for attempt in range(4):
        try:
            df = yf.download(chunk, start=START, end=END, auto_adjust=True, group_by='ticker', progress=False, threads=True)
            break
        except Exception as e:
            print('retry', attempt, e, flush=True); time.sleep(2 ** attempt * 5)
    for s in chunk:
        try:
            d = df[s].dropna(how='all') if len(chunk) > 1 else df.dropna(how='all')
        except KeyError:
            d = pd.DataFrame()
        if d.empty or d['Close'].notna().sum() == 0:
            missing.append(s); continue
        d = d.reset_index().rename(columns=str.lower)
        d['symbol'] = s
        frames.append(d[['symbol', 'date', 'open', 'high', 'low', 'close', 'volume']])
    print(f'{min(i + 50, len(syms))}/{len(syms)} symbols, missing so far {len(missing)}', flush=True)
    time.sleep(1)
bars = pd.concat(frames, ignore_index=True)
bars['date'] = pd.to_datetime(bars.date).dt.strftime('%Y-%m-%d')
OUT.mkdir(parents=True)
bars.to_parquet(OUT / 'bars.parquet', index=False)
inv = {v: k for k, v in ymap.items()}
json.dump({'source': 'Yahoo Finance via yfinance, auto_adjust=True', 'start': START, 'end_exclusive': END,
           'requested': len(syms), 'received': bars.symbol.nunique(), 'missing': missing,
           'ticker_map': {k: v for k, v in ymap.items() if k != v},
           'retrieved_at': pd.Timestamp.now(tz='UTC').isoformat()}, open(OUT / 'manifest.json', 'w'), indent=1)
print('done', bars.shape, 'missing', len(missing))
