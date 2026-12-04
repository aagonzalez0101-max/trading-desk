"""F-40 big-move filter out-of-sample (1986-2002 yields) and F-41 pension fade at quarter-ends (pre-declared in results/sweep_log.csv)."""
import numpy as np, pandas as pd, yfinance as yf
from core.backtest import report, tstat


def diff_t(a, b):
    return (np.mean(a) - np.mean(b)) / np.sqrt(np.var(a, ddof=1) / len(a) + np.var(b, ddof=1) / len(b))


y = yf.download(["^GSPC", "^TNX"], start="1985-10-01", end="2002-08-01", auto_adjust=True, progress=False)["Close"].dropna()
bond = (1 + (-7.5 * y["^TNX"].diff() / 100 + y["^TNX"].shift() / 100 / 252)).cumprod()
p = pd.DataFrame({"S": y["^GSPC"], "B": bond}).dropna(); idx = p.index
me = [i for i in range(len(idx) - 1) if idx[i].month != idx[i + 1].month]
big, calm = [], []
for e in me:
    b = e - 5; m0 = next((i for i in range(b, -1, -1) if idx[i].month != idx[b].month), None)
    if m0 is None:
        continue
    gap = (p.S.iloc[b] / p.S.iloc[m0] - 1) - (p.B.iloc[b] / p.B.iloc[m0] - 1)
    r = 100 * (p.B.iloc[e] / p.B.iloc[e - 3] - 1)
    (big if abs(gap) > 0.02 else calm).append(r)
print("F-40 (1986-2002, never seen): BIG months n=%d avg %+.3f%% t %+.2f | CALM n=%d avg %+.3f%% t %+.2f | BIG-CALM %+.3f%% t %+.2f" % (
    len(big), np.mean(big), tstat(big), len(calm), np.mean(calm), tstat(calm), np.mean(big) - np.mean(calm), diff_t(big, calm)))

px = yf.download(["SPY", "TLT", "EEM"], start="2002-08-01", auto_adjust=True, progress=False)["Close"]
for sig in ("SPY", "EEM"):
    q = px[[sig, "TLT"]].dropna(); idx = q.index; me = [i for i in range(len(idx) - 1) if idx[i].month != idx[i + 1].month]
    Q, O = [], []
    for e in me:
        b = e - 5; m0 = next((i for i in range(b, -1, -1) if idx[i].month != idx[b].month), None)
        if m0 is None:
            continue
        g = (q[sig].iloc[b] / q[sig].iloc[m0] - 1) - (q.TLT.iloc[b] / q.TLT.iloc[m0] - 1)
        if abs(g) < 0.02:
            continue
        sd = -1 if g > 0 else 1
        r = 100 * (sd * (q[sig].iloc[e] / q[sig].iloc[b] - 1) - sd * (q.TLT.iloc[e] / q.TLT.iloc[b] - 1) - 0.004)
        (Q if idx[e].month in (3, 6, 9, 12) else O).append((idx[e].date(), r))
    a, o = [x for _, x in Q], [x for _, x in O]
    print("F-41 %s/TLT: QUARTER-END n=%d avg %+.3f%% t %+.2f | other months n=%d avg %+.3f%% t %+.2f | diff %+.3f%% t %+.2f" % (
        sig, len(a), np.mean(a), tstat(a), len(o), np.mean(o), tstat(o), np.mean(a) - np.mean(o), diff_t(a, o)))
