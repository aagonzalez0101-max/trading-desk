"""GEN-5: out-of-sample check of GEN-3 turn-of-month windows on pre-ETF Vanguard mutual-fund NAVs (pre-declared)."""
import numpy as np, yfinance as yf
from core.backtest import tstat
g3 = {}; exec(open("run_gen3.py").read().split("etf = yf.download")[0], g3); windows = g3["windows"]; C = 0.0003
mf = yf.download(["VEIEX", "VGSIX", "VWEHX"], start="1987-11-01", end="2005-01-01", auto_adjust=True, progress=False)["Close"]
for etf, fund, start, (E, X) in (("EEM", "VEIEX", "1995-01-01", (-5, 1)), ("VNQ", "VGSIX", "1997-01-01", (-7, 2)), ("HYG", "VWEHX", "1988-01-01", (-5, 3))):
    s = mf[fund].dropna().loc[start:]
    w = windows(s)[(E, X)]; L = X - E - (1 if X > 0 else 0) + (1 if X > 0 else 0)
    L = len(s.loc[s.index[0]:]) and (X - E if X < 0 else X - E - 1)
    v = s.values; anyd = 100 * (v[L:] / v[:-L] - 1 - 2 * C)
    ex = (np.mean(w) - anyd.mean()) / np.sqrt(np.var(w, ddof=1) / len(w) + anyd.var(ddof=1) / len(anyd))
    print("%s window E%+d/X%+d on %s %s..2004 (%d bars, hold %d days): n=%d avg %+.3f%% t %+.2f | any-%d-day hold %+.3f%% -> excess %+.3f%% t %+.2f %s" % (
        etf, E, X, fund, s.index[0].date(), len(s), L, len(w), np.mean(w), tstat(w), L, anyd.mean(), np.mean(w) - anyd.mean(), ex,
        "<-- PASS" if tstat(w) >= 2.4 and ex >= 2 else "FAIL"))


print("\nBUG CHECK: split window returns by whether a distribution's ex-date falls inside the window")
import pandas as pd
for fund, start, (E, X) in (("VGSIX", "1997-01-01", (-7, 2)), ("VWEHX", "1988-01-01", (-5, 3))):
    tk = yf.Ticker(fund); dv = tk.dividends; dv.index = dv.index.tz_localize(None)
    raw = yf.download(fund, start="1987-11-01", end="2005-01-01", auto_adjust=False, progress=False)
    s = mf[fund].dropna().loc[start:]; idx = s.index; v = s.values; ym = idx.year * 100 + idx.month; months = list(dict.fromkeys(ym)); pos = {m: np.where(ym == m)[0] for m in months}
    a, b = [], []
    for j, m in enumerate(months[:-1]):
        cur, nxt = pos[m], pos[months[j + 1]]
        if len(cur) < 10 or len(nxt) < X:
            continue
        ei = cur[E]; xi = cur[X] if X < 0 else nxt[X - 1]
        r = 100 * (v[xi] / v[ei] - 1 - 2 * C)
        has = ((dv.index > idx[ei]) & (dv.index <= idx[xi])).any()
        (a if has else b).append(r)
    print("  %s: windows WITH an ex-date n=%d avg %+.3f%% | WITHOUT n=%d avg %+.3f%% t %+.2f | dividends in data: %d" % (fund, len(a), np.mean(a) if a else 0, len(b), np.mean(b) if b else 0, tstat(b) if len(b) > 2 else 0, len(dv)))
    rc = raw["Close"].squeeze().loc[start:]; ac = raw["Adj Close"].squeeze().loc[start:]
    print("     raw vs adjusted total change %s..2004: raw %+.0f%%, adjusted %+.0f%%" % (start[:4], 100 * (rc.iloc[-1] / rc.iloc[0] - 1), 100 * (ac.iloc[-1] / ac.iloc[0] - 1)))
