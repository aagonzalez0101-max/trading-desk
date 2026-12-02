"""F-4 month-end Treasury buying; F-5 pension rebalancing (pre-declared in results/sweep_log.csv). Yahoo daily, free."""
import numpy as np, pandas as pd, yfinance as yf
from core.backtest import report, tstat

px = yf.download(["SPY", "TLT", "IEF"], start="2002-07-01", auto_adjust=True, progress=False)["Close"].dropna()
idx = px.index; me = [i for i in range(len(idx) - 1) if idx[i].month != idx[i + 1].month]      # month-end positions
COST = 0.001


def f4(sym="TLT", days=3, starts=None):
    out = []
    for e in (starts or me):
        b = e - days
        if b < 0:
            continue
        out.append((idx[e], px[sym].iloc[e] / px[sym].iloc[b] - 1 - 2 * COST))
    return out


def f5(th=0.02, ends=None):
    out = []
    for e in (ends or me):
        b = e - 5; m0 = next((i for i in range(b, -1, -1) if idx[i].month != idx[b].month), None)
        if m0 is None or b < 1:
            continue
        mtd = (px["SPY"].iloc[b] / px["SPY"].iloc[m0] - 1) - (px["TLT"].iloc[b] / px["TLT"].iloc[m0] - 1)
        if abs(mtd) < th:
            continue
        side = -1 if mtd > 0 else 1                     # stocks led -> short SPY / long TLT
        r = side * (px["SPY"].iloc[e] / px["SPY"].iloc[b] - 1) - side * (px["TLT"].iloc[e] / px["TLT"].iloc[b] - 1) - 4 * COST
        out.append((idx[e], r))
    return out


rng = np.random.default_rng(3)
for name, fn, kw in (("F-4 TLT last 3 days", f4, {}),):
    t = fn(**kw); x = [100 * r for _, r in t]
    report(name + " (% per month-end trade)", x, [d for d, _ in t], unit="%")
    for k in (2, 4):
        v = [100 * r for _, r in f4(days=k)]; print("  last %d days: n=%d avg %+.3f%% t %+.2f" % (k, len(v), np.mean(v), tstat(v)))
    v = [100 * r for _, r in f4("IEF")]; print("  IEF instead: n=%d avg %+.3f%% t %+.2f" % (len(v), np.mean(v), tstat(v)))
    mid = [i for i in range(10, len(idx)) if 8 <= idx[i].day <= 20]
    pl = [np.mean([r for _, r in f4(starts=list(rng.choice(mid, size=len(me), replace=False)))]) * 100 for _ in range(200)]
    print("  placebo random mid-month 3-day TLT holds x200: avg %+.3f%% (95th %+.3f%%) vs real %+.3f%%\n" % (np.mean(pl), np.percentile(pl, 95), np.mean(x)))
t = f5(); x = [100 * r for _, r in t]
report("F-5 pension rebalance, |MTD SPY-TLT| > 2% (% per trade)", x, [d for d, _ in t], unit="%")
for th in (0.01, 0.03):
    v = [100 * r for _, r in f5(th)]; print("  threshold %.0f%%: n=%d avg %+.3f%% t %+.2f" % (100 * th, len(v), np.mean(v), tstat(v)))
mid = [i for i in range(30, len(idx)) if 10 <= idx[i].day <= 20]
pl = [tstat([r for _, r in f5(ends=sorted(rng.choice(mid, size=len(me), replace=False)))]) for _ in range(100)]
print("  placebo (same rule ending mid-month) x100: t median %+.2f, 95th %+.2f" % (np.median(pl), np.percentile(pl, 95)))
