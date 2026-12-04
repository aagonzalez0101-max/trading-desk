"""AN-1: 'use past candles to bet now' -- nearest-neighbour candle analogs, walk-forward (pre-declared in results/sweep_log.csv)."""
import numpy as np, pandas as pd, yfinance as yf
from core.backtest import report, tstat
SYMS = {"SPY": 0.0002, "QQQ": 0.0002, "TLT": 0.0002, "GLD": 0.0002, "EURUSD=X": 0.0001, "BTC-USD": 0.0005}
raw = yf.download(list(SYMS), start="2004-01-01", auto_adjust=True, progress=False, group_by="ticker")
pool = []
for s, C in SYMS.items():
    d = raw[s].dropna(); r = d.Close.pct_change(); vol = r.rolling(60).std()
    F = pd.concat([r / vol, (d.High - d.Low) / d.Close / vol, (d.Close - d.Open) / d.Close / vol], axis=1).values
    nxt = r.shift(-1).values; n = len(d); W = 10
    X = np.full((n, 3 * W), np.nan)
    for i in range(W + 60, n):
        X[i] = F[i - W + 1:i + 1].ravel()
    ok = ~np.isnan(X).any(1) & ~np.isnan(nxt)
    out = []
    for t in range(810, n - 1):
        if not ok[t]:
            continue
        past = np.where(ok[:t - 1])[0]                         # neighbours must have their next day known before t
        if len(past) < 750:
            continue
        dist = ((X[past] - X[t]) ** 2).sum(1); nb = past[np.argpartition(dist, 50)[:50]]
        sg = np.sign(nxt[nb].mean())
        if sg:
            out.append((d.index[t], 100 * (sg * nxt[t] - 2 * C)))
    v = [x for _, x in out]
    report(f"AN-1 {s} candle analogs, next day (% per trade)", v, [k.date() for k, _ in out], unit="%")
    pool += out
pool.sort(); v = [x for _, x in pool]
print("\nPOOLED 6 markets: n=%d avg %+.4f%% t %+.2f | win %.1f%%" % (len(v), np.mean(v), tstat(v), 100 * np.mean([x > 0 for x in v])))
