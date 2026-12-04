"""AN-2: candle analogs, trade only when signals stack (pre-declared in results/sweep_log.csv)."""
import numpy as np, pandas as pd, yfinance as yf
from core.backtest import report, tstat
SYMS = {"SPY": 0.0002, "QQQ": 0.0002, "TLT": 0.0002, "GLD": 0.0002, "EURUSD=X": 0.0001, "BTC-USD": 0.0005}
raw = yf.download(list(SYMS), start="2004-01-01", auto_adjust=True, progress=False, group_by="ticker")
A, B = [], []
for s, C in SYMS.items():
    d = raw[s].dropna(); r = d.Close.pct_change(); vol = r.rolling(60).std(); sma = d.Close.rolling(200).mean().values; cl = d.Close.values
    F = pd.concat([r / vol, (d.High - d.Low) / d.Close / vol, (d.Close - d.Open) / d.Close / vol], axis=1).values
    nxt = r.shift(-1).values; n = len(d); W = 10
    X = np.full((n, 3 * W), np.nan)
    for i in range(W + 60, n):
        X[i] = F[i - W + 1:i + 1].ravel()
    ok = ~np.isnan(X).any(1) & ~np.isnan(nxt)
    a, b = [], []
    for t in range(810, n - 1):
        if not ok[t] or np.isnan(sma[t]):
            continue
        past = np.where(ok[:t - 1])[0]
        if len(past) < 750:
            continue
        nb = past[np.argpartition(((X[past] - X[t]) ** 2).sum(1), 50)[:50]]
        up = np.mean(nxt[nb] > 0); sg = 1 if up >= 0.5 else -1; agree = max(up, 1 - up)
        ret = 100 * (sg * nxt[t] - 2 * C)
        if agree >= 0.70:
            a.append((d.index[t], ret))
        trend = 1 if cl[t] > sma[t] else -1
        if agree >= 0.65 and sg == trend:
            b.append((d.index[t], ret))
    for lab, o in (("2a", a), ("2b", b)):
        v = [x for _, x in o]; print("  %s %-9s n=%4d avg %+.3f%% t %+.2f win %.0f%%" % (lab, s, len(v), np.mean(v) if v else 0, tstat(v) if len(v) > 2 else 0, 100 * np.mean([x > 0 for x in v]) if v else 0))
    A += a; B += b
for lab, o in (("AN-2a >=70% of analogs agree", A), ("AN-2b >=65% agree AND with the 200-day trend", B)):
    o.sort(); report(f"{lab}, pooled 6 markets (% per trade)", [x for _, x in o], [k.date() for k, _ in o], unit="%")
