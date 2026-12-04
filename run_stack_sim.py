import numpy as np, pandas as pd, yfinance as yf, sys, json, datetime
sys.path.insert(0, "."); sys.argv = ["x"]
from core.backtest import tstat
g3 = {}; exec(open("run_gen3.py").read().split("etf = yf.download")[0], g3)
px = yf.download("SPY TLT EEM UPRO SPXU TMF TMV EDC EDZ".split(), start="2009-07-01", auto_adjust=True, progress=False)["Close"].dropna()
idx = px.index; C = 0.001; ym = idx.year * 100 + idx.month; months = list(dict.fromkeys(ym)); pos = {m: np.where(ym == m)[0] for m in months}
g = lambda s, a, z: px[s].iloc[z] / px[s].iloc[a] - 1
busy = np.zeros(len(idx), bool); M = []
for j, m in enumerate(months[:-1]):
    cur, nxt = pos[m], pos[months[j + 1]]
    if len(cur) < 10 or len(nxt) < 3: continue
    e5, x3, e4, last, b = cur[-5], nxt[2], cur[-4], cur[-1], cur[-6]
    m0 = cur[0] - 1
    upro = g("UPRO", e5, x3) - 2 * C; tmf = g("TMF", e4, last) - 2 * C
    gap = g("SPY", m0, b) - g("TLT", m0, b)
    if abs(gap) > 0.02:
        a, c = ("TMF", "SPXU") if gap > 0 else ("UPRO", "TMV"); pen = (g(a, b, last) + g(c, b, last)) / 2 - 2 * C
    else:
        pen = upro
    M.append((idx[last], (upro + tmf + pen) / 3)); busy[b:x3 + 1] = True
# EEM fade 3x on daily closes (close-based signal approximation of the 15:45 rule), outside the month-end window
eem, tlt = px["EEM"].pct_change(), px["TLT"].pct_change(); F = []; i = 1
while i < len(idx) - 2:
    d = eem.iloc[i] - tlt.iloc[i]
    if abs(d) > 0.02 and not busy[i:i + 3].any():
        a, c = ("EDZ", "TMF") if d > 0 else ("EDC", "TMV"); F.append((idx[i], (g(a, i, i + 2) + g(c, i, i + 2)) / 2 - 2 * C)); i += 2
    else:
        i += 1
fomc = np.random.default_rng(3).normal(3 * 0.0018 - 2 * C, 3 * 0.009, 8 * 17)       # FOMC 3x, ~8/yr (synthetic from the passed SPY numbers)
ev = sorted(M + F); eq = [50.0]
for _, r in ev:
    eq.append(eq[-1] * (1 + r))
for r in fomc:
    eq.append(eq[-1] * (1 + r))
eq = np.array(eq); yrs = (idx[-1] - idx[0]).days / 365.25
dd = (eq / np.maximum.accumulate(eq) - 1).min()
print("stack 2009-26: month-end cycles %d (avg %+.2f%%), EEM fades %d (avg %+.2f%%), FOMC %d" % (len(M), 100 * np.mean([r for _, r in M]), len(F), 100 * np.mean([r for _, r in F]), len(fomc)))
print("$50 all-in on the stack: $%.0f after %.1f yrs (%+.0f%%/yr) | worst drop %.0f%%" % (eq[-1], yrs, 100 * ((eq[-1] / 50) ** (1 / yrs) - 1), 100 * dd))
by = {}
for (d, r) in ev:
    by.setdefault(d.year, []).append(r)
print("per year:", " ".join("%d %+.0f%%" % (y, 100 * (np.prod([1 + r for r in v]) - 1)) for y, v in sorted(by.items())))
# time to $1k / $2k / $5k with monthly deposits
cagr = (eq[-1] / 50) ** (1 / yrs) - 1; mr = (1 + cagr) ** (1 / 12) - 1
for dep in (0, 100, 250, 500):
    bal, m, hit = 50.0, 0, {}
    while m < 600 and len(hit) < 3:
        m += 1; bal = bal * (1 + mr) + dep
        for tgt in (1000, 2000, 5000):
            if bal >= tgt and tgt not in hit: hit[tgt] = m
    print("  deposit $%d/month: $1k in %s, $2k in %s, $5k in %s months" % (dep, hit.get(1000, ">600"), hit.get(2000, ">600"), hit.get(5000, ">600")))
