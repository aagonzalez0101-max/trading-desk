"""CF-1: month-end bond hold when the pension signal agrees vs disagrees (pre-declared in results/sweep_log.csv)."""
import numpy as np, yfinance as yf
from core.backtest import report, tstat
px = yf.download(["SPY", "TLT", "TMF"], start="2002-08-01", auto_adjust=True, progress=False)["Close"]
for sym, C, start in (("TLT", 0.0003, "2002-08-01"), ("TMF", 0.001, "2009-06-01")):
    p = px.loc[start:].dropna(subset=["SPY", "TLT", sym]); idx = p.index
    me = [i for i in range(len(idx) - 1) if idx[i].month != idx[i + 1].month]
    G = {"AGREE": [], "AGAINST": [], "NEUTRAL": []}
    for e in me:
        b = e - 5; m0 = next((i for i in range(b, -1, -1) if idx[i].month != idx[b].month), None)
        if m0 is None or e - 3 < 0:
            continue
        gap = (p.SPY.iloc[b] / p.SPY.iloc[m0] - 1) - (p.TLT.iloc[b] / p.TLT.iloc[m0] - 1)
        r = 100 * (p[sym].iloc[e] / p[sym].iloc[e - 3] - 1 - 2 * C)
        G["AGREE" if gap > 0.02 else "AGAINST" if gap < -0.02 else "NEUTRAL"].append((idx[e].date(), r))
    print(f"\n== {sym} ==")
    report(f"CF-1 {sym} month-end hold when pensions ALSO buy bonds (AGREE) (% per trade)", [x for _, x in G['AGREE']], [d for d, _ in G['AGREE']], unit="%")
    for k in ("AGAINST", "NEUTRAL"):
        v = [x for _, x in G[k]]; print("  %s: n=%d avg %+.3f%% t %+.2f" % (k, len(v), np.mean(v), tstat(v)))
    a = [x for _, x in G["AGREE"]]; c = [x for _, x in G["AGAINST"]]
    print("  AGREE minus AGAINST: %+.3f%% t %+.2f" % (np.mean(a) - np.mean(c), (np.mean(a) - np.mean(c)) / np.sqrt(np.var(a, ddof=1) / len(a) + np.var(c, ddof=1) / len(c))))
