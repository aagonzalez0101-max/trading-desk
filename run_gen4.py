"""GEN-4 mid-month payday window, H-1 pre-holiday, TOM-INT foreign turn-of-month (pre-declared in results/sweep_log.csv)."""
import numpy as np, pandas as pd, yfinance as yf
from core.backtest import tstat, report
import importlib.util
spec = importlib.util.spec_from_file_location("g3", "run_gen3.py"); src = open("run_gen3.py").read().split("etf = yf.download")[0]
g3 = {}; exec(src, g3); windows = g3["windows"]; C = 0.0003


def dt(a, b):
    a, b = np.asarray(a), np.asarray(b); return (a.mean() - b.mean()) / np.sqrt(a.var(ddof=1) / len(a) + b.var(ddof=1) / len(b))


def mid(s):
    s = s.dropna(); v = s.values; idx = s.index; out = {}
    ym = idx.year * 100 + idx.month
    for m in dict.fromkeys(ym):
        w = np.where((ym == m) & (idx.day <= 15))[0]
        if not len(w):
            continue
        t0 = w[-1]
        for E in range(-4, 1):
            for X in range(1, 6):
                if t0 + E < 0 or t0 + X >= len(v):
                    continue
                out.setdefault((E, X), []).append(100 * (v[t0 + X] / v[t0 + E] - 1 - 2 * C))
    return out


def anyhold(s, L):
    v = s.dropna().values; return 100 * (v[L:] / v[:-L] - 1 - 2 * C)


etf = yf.download(["SPY", "QQQ", "TLT"], start="2004-12-01", auto_adjust=True, progress=False)["Close"]
ix = yf.download(["^GSPC", "^IXIC", "^TNX", "^FTSE", "^GDAXI", "^N225"], start="1987-11-01", end="2005-01-01", auto_adjust=True, progress=False)["Close"]
tnx = ix["^TNX"].dropna(); bond = (1 + (-7.5 * tnx.diff() / 100 + tnx.shift() / 100 / 252)).cumprod()
print("=== GEN-4 mid-month payday window ===")
for a, h in (("SPY", ix["^GSPC"]), ("QQQ", ix["^IXIC"]), ("TLT", bond)):
    w = mid(etf[a]); best = max(w, key=lambda k: tstat(w[k])); L = best[1] - best[0]
    hw = mid(h)[best]
    print("  %s picked E%+d/X%+d (%dd): 2005-26 avg %+.3f%% t %+.2f excess t %+.2f || 1988-2004 avg %+.3f%% t %+.2f excess t %+.2f %s" % (
        a, best[0], best[1], L, np.mean(w[best]), tstat(w[best]), dt(w[best], anyhold(etf[a], L)), np.mean(hw), tstat(hw), dt(hw, anyhold(h, L)),
        "<-- PASS" if tstat(hw) >= 2.4 and dt(hw, anyhold(h, L)) >= 2 and dt(w[best], anyhold(etf[a], L)) >= 2 else "FAIL"))
print("\n=== H-1 pre-holiday ===")
for lab, s in (("SPY 2005-26", etf["SPY"]), ("^GSPC 1988-2004", ix["^GSPC"])):
    s = s.dropna(); idx = s.index; v = s.values; r = []
    for i in range(len(idx) - 1):
        gapd = (idx[i + 1] - idx[i]).days; wk = idx[i].weekday()
        if (wk == 4 and gapd > 3) or (wk < 4 and gapd > 1):       # a weekday closure follows
            r.append((idx[i].date(), 100 * (v[i + 1] / v[i] - 1 - 2 * C)))
    x = [q for _, q in r]
    report(f"H-1 pre-holiday {lab} (% per trade)", x, [d for d, _ in r], unit="%")
    print("  excess over any 1-day hold t %+.2f" % dt(x, anyhold(s, 1)))
print("\n=== TOM-INT foreign turn-of-month 1988-2004 (local indexes) ===")
pool = {(-5, 3): [], (-6, -1): []}
for a in ("^FTSE", "^GDAXI", "^N225"):
    w = windows(ix[a])
    for k in pool:
        pool[k] += w[k]
    print("  %s: E-5/X+3 avg %+.3f%% t %+.2f | E-6/X-1 avg %+.3f%% t %+.2f" % (a, np.mean(w[(-5, 3)]), tstat(w[(-5, 3)]), np.mean(w[(-6, -1)]), tstat(w[(-6, -1)])))
for k, v in pool.items():
    print("  pooled %s: n=%d avg %+.3f%% t %+.2f" % (k, len(v), np.mean(v), tstat(v)))
