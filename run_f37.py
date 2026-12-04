"""F-37: early-month Treasury reversal (pre-declared in results/sweep_log.csv)."""
import numpy as np, yfinance as yf
from core.backtest import report, tstat
px = yf.download(["TLT", "TMV", "ZROZ", "^TNX"], start="1962-01-01", auto_adjust=True, progress=False)["Close"]


def run(sym, a=3, z=8, sign=-1, C=0.0003, start=None, end=None, yld=False):
    s = px[sym].dropna().loc[start:end]; out = []
    for _, m in s.groupby([s.index.year, s.index.month]):
        if len(m) < z + 1:
            continue
        if yld:                                                   # 10y bond return ~ -7.5 x yield change (in % points)
            r = -7.5 * (m.iloc[z - 1] - m.iloc[a - 1]) / 100
        else:
            r = m.iloc[z - 1] / m.iloc[a - 1] - 1
        out.append((m.index[a - 1], 100 * (sign * r - 2 * C)))
    return out


t = run("TLT", start="2002-08-01"); report("F-37 SHORT TLT, close of day 3 -> close of day 8 (% per trade)", [x for _, x in t], [d for d, _ in t], unit="%")
rng = np.random.default_rng(37); s = px["TLT"].dropna().loc["2002-08-01":]
mid = [i for i in range(len(s) - 6) if 12 <= s.index[i].day <= 20]
pl = [np.mean([100 * (-(s.iloc[i + 5] / s.iloc[i] - 1) - 0.0006) for i in rng.choice(mid, len(t))]) for _ in range(200)]
print("  placebo random mid-month 5-day shorts x200: 95th %+.3f%% vs real %+.3f%% -> beats %.0f%%" % (np.percentile(pl, 95), np.mean([x for _, x in t]), 100 * np.mean(np.array(pl) < np.mean([x for _, x in t]))))
for sym, lab, sg in (("TMV", "3x cash form: BUY TMV", 1), ("ZROZ", "short ZROZ", -1)):
    v = [x for _, x in run(sym, sign=sg, C=0.001 if sym == "TMV" else 0.0003)]; print("  %s: n=%d avg %+.3f%% t %+.2f" % (lab, len(v), np.mean(v), tstat(v)))
for lab, a, b in (("NOT-APPEAR 1962-1985 (pre-indexing, 10y yield)", "1962", "1985"), ("1986-2002 (10y yield)", "1986", "2002"), ("2003-2026 (10y yield)", "2003", "2026")):
    v = [x for _, x in run("^TNX", start=a, end=b, yld=True, C=0)]; print("  %s: n=%d avg %+.3f%% t %+.2f" % (lab, len(v), np.mean(v), tstat(v)))
