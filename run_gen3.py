"""GEN-3: turn-of-month window factory (pre-declared). Pick on ETFs 2005-2026, judge once on indexes 1988-2004."""
import numpy as np, pandas as pd, yfinance as yf
from core.backtest import tstat
C = 0.0003; ES = range(-8, 0); XS = [-3, -2, -1, 1, 2, 3, 4, 5]


def windows(s, start=None, end=None):
    """{(E,X): [returns %]} for a daily close series."""
    s = s.dropna().loc[start:end]; idx = s.index; v = s.values; ym = idx.year * 100 + idx.month
    months = list(dict.fromkeys(ym)); pos = {m: np.where(ym == m)[0] for m in months}
    out = {}
    for j, m in enumerate(months[:-1]):
        cur, nxt = pos[m], pos[months[j + 1]]
        if len(cur) < 10:
            continue
        for E in ES:
            for X in XS:
                ei = cur[E]; xi = cur[X] if X < 0 else (nxt[X - 1] if len(nxt) >= X else None)
                if xi is None or xi <= ei:
                    continue
                out.setdefault((E, X), []).append(100 * (v[xi] / v[ei] - 1 - 2 * C))
    return out


etf = yf.download("SPY QQQ IWM TLT EFA EEM LQD AGG TIP GLD VNQ HYG".split(), start="2004-12-01", auto_adjust=True, progress=False)["Close"]
ix = yf.download(["^GSPC", "^IXIC", "^RUT", "^TNX"], start="1987-11-01", end="2005-01-01", auto_adjust=True, progress=False)["Close"]
tnx = ix["^TNX"].dropna(); bond = (1 + (-7.5 * tnx.diff() / 100 + tnx.shift() / 100 / 252)).cumprod()
HOLD = {"SPY": ix["^GSPC"], "QQQ": ix["^IXIC"], "IWM": ix["^RUT"], "TLT": bond}
CUR = {"SPY": (-1, 1), "TLT": (-4, -1), "EFA": (-6, -1), "LQD": (-4, -1), "AGG": (-4, -1), "TIP": (-4, -1)}
for a in "SPY QQQ IWM TLT EFA EEM LQD AGG TIP GLD VNQ HYG".split():
    w = windows(etf[a]); best = max(w, key=lambda k: tstat(w[k])); b = w[best]
    line = "%-4s picked E=%+d X=%+d (%d days): 2005-26 n=%d avg %+.3f%% t %+.2f" % (a, best[0], best[1], best[1] - best[0] - (1 if best[1] > 0 else 0), len(b), np.mean(b), tstat(b))
    if a in HOLD:
        h = windows(HOLD[a]); hb = h[best]
        line += " || 1988-2004 INDEX: n=%d avg %+.3f%% t %+.2f %s" % (len(hb), np.mean(hb), tstat(hb), "<-- PASS" if tstat(hb) >= 2.5 and np.mean(hb) > 0 else "FAIL")
        if a in CUR:
            c = CUR[a]; line += " | current paper window %s: 2005-26 t %+.2f, 1988-2004 t %+.2f" % (c, tstat(w[c]), tstat(h[c]))
    elif a in CUR:
        c = CUR[a]; line += " | current paper window %s: 2005-26 t %+.2f" % (c, tstat(w[c]))
    print(line)
    top = sorted(w, key=lambda k: -tstat(w[k]))[:5]
    print("      top-5 windows 2005-26: " + ", ".join("E%+d/X%+d t%.1f" % (k[0], k[1], tstat(w[k])) for k in top))


print("\nDRIFT CHECK: picked window vs every 7-trading-day hold (same cost), both periods")
for a, s2005, s1988, (E, X) in (("SPY", etf["SPY"], ix["^GSPC"], (-5, 3)), ("QQQ", etf["QQQ"], ix["^IXIC"], (-5, 3))):
    for lab, s in (("2005-26", s2005), ("1988-2004", s1988)):
        s = s.dropna(); v = s.values; L = 7
        anyd = 100 * (v[L:] / v[:-L] - 1 - 2 * C); rule = windows(s)[(E, X)]
        d = (np.mean(rule) - anyd.mean()) / np.sqrt(np.var(rule, ddof=1) / len(rule) + anyd.var(ddof=1) / len(anyd))
        print("  %s %s: window %+.3f%% vs any 7-day hold %+.3f%% -> excess %+.3f%% t %+.2f" % (a, lab, np.mean(rule), anyd.mean(), np.mean(rule) - anyd.mean(), d))
