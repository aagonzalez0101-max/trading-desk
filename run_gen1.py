"""GEN-1: strategy factory -- thousands of our own calendar x condition rules, picked on 2005-2015, judged once on 2016-2026 (pre-declared)."""
import itertools
import numpy as np, pandas as pd, yfinance as yf
from core.backtest import tstat
A = ["SPY", "QQQ", "IWM", "EFA", "EEM", "TLT", "IEF", "LQD", "GLD", "XLE", "XLF", "XLK"]
px = yf.download(A, start="2004-01-01", auto_adjust=True, progress=False)["Close"].dropna()
idx = px.index; n = len(idx); C = 0.0003
ym = idx.year * 100 + idx.month
pos_from_end = np.zeros(n, int); pos_from_start = np.zeros(n, int)
for m in np.unique(ym):
    w = np.where(ym == m)[0]; pos_from_start[w] = np.arange(1, len(w) + 1); pos_from_end[w] = -np.arange(len(w), 0, -1)
first = {m: np.where(ym == m)[0][0] for m in np.unique(ym)}
ret = px.pct_change(); r5 = px / px.shift(5) - 1; sma = px.rolling(200).mean()
prevclose_month = {m: (first[m] - 1) for m in first}
mtd = pd.DataFrame(index=idx, columns=A, dtype=float)
for m, f in first.items():
    w = np.where(ym == m)[0]
    if f > 0:
        mtd.iloc[w] = (px.iloc[w].values / px.iloc[f - 1].values - 1)
gap = mtd["SPY"] - mtd["TLT"]
P = px.values
conds = {
    "always": lambda a, i: True,
    "mtd>+2": lambda a, i: mtd[a].iat[i] > 0.02, "mtd<-2": lambda a, i: mtd[a].iat[i] < -0.02,
    "5d>+3": lambda a, i: r5[a].iat[i] > 0.03, "5d<-3": lambda a, i: r5[a].iat[i] < -0.03,
    "above200": lambda a, i: px[a].iat[i] > sma[a].iat[i], "below200": lambda a, i: px[a].iat[i] < sma[a].iat[i],
    "gap>+2": lambda a, i: gap.iat[i] > 0.02, "gap<-2": lambda a, i: gap.iat[i] < -0.02}
days = list(range(-8, 0)) + list(range(1, 9)); col = {a: k for k, a in enumerate(A)}
# precompute entry indices per D
ent = {D: [i for i in range(201, n - 6) if (pos_from_end[i] == D if D < 0 else pos_from_start[i] == D)] for D in days}
res = []
for a, D, H, cn, sd in itertools.product(A, days, (1, 3, 5), conds, (1, -1)):
    f = conds[cn]; k = col[a]; tr, te = [], []
    for i in ent[D]:
        if not f(a, i - 1):
            continue
        r = 100 * (sd * (P[i + H, k] / P[i, k] - 1) - 2 * C)
        (tr if idx[i].year <= 2015 else te).append(r)
    if len(tr) >= 60:
        res.append(dict(a=a, D=D, H=H, c=cn, sd=sd, n=len(tr), avg=np.mean(tr), t=tstat(tr), te=te))
print("rules generated with n >= 60 in training:", len(res))
print("training t >= 2: %d (luck alone ~%d); t >= 3: %d" % (sum(r["t"] >= 2 for r in res), int(0.023 * len(res)), sum(r["t"] >= 3 for r in res)))
res.sort(key=lambda r: -r["t"]); top, seen = [], set()
for r in res:
    fam = (r["a"], r["D"], r["H"], r["sd"])
    if fam in seen:
        continue
    seen.add(fam); top.append(r)
    if len(top) == 20:
        break
print("\nTOP 20 from training, judged ONCE on 2016-2026 holdout (pass = holdout t >= 2.6 and avg > 0):")
npos = 0
for r in top:
    v = r["te"]; ht = tstat(v) if len(v) > 2 else 0; npos += np.mean(v) > 0 if v else 0
    print("  %-4s %s day %+d hold %d %-9s | train n=%d avg %+.3f%% t %+.2f | HOLDOUT n=%d avg %+.3f%% t %+.2f %s" % (
        r["a"], "LONG " if r["sd"] > 0 else "SHORT", r["D"], r["H"], r["c"], r["n"], r["avg"], r["t"], len(v), np.mean(v) if v else 0, ht,
        "<-- PASS" if ht >= 2.6 and np.mean(v) > 0 else ""))
print("top 20 positive in holdout: %d of 20 (luck ~10)" % npos)


# ---- baseline check: does each holdout passer beat an ordinary hold of the same length (drift), same condition? ----
print("\nDRIFT CHECK (holdout 2016-2026): rule avg vs every-day hold of the same length/condition")
for a, D, H, cn in (("TLT", -6, 5, "always"), ("EFA", -6, 5, "always"), ("SPY", -1, 1, "above200")):
    k = col[a]; f = conds[cn]
    base = [100 * (P[i + H, k] / P[i, k] - 1 - 2 * C) for i in range(201, n - 6) if idx[i].year >= 2016 and f(a, i - 1)]
    rule = [100 * (P[i + H, k] / P[i, k] - 1 - 2 * C) for i in ent[D] if idx[i].year >= 2016 and f(a, i - 1)]
    d = (np.mean(rule) - np.mean(base)) / np.sqrt(np.var(rule, ddof=1) / len(rule) + np.var(base, ddof=1) / len(base))
    print("  %s day %+d hold %d %s: rule %+.3f%% vs any-day %+.3f%% -> excess %+.3f%% t %+.2f" % (a, D, H, cn, np.mean(rule), np.mean(base), np.mean(rule) - np.mean(base), d))
