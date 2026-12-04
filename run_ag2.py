"""AG-2: Alex G 'set and forget' swing model, 13 OANDA pairs 2015-2026 (pre-declared in results/sweep_log.csv)."""
import glob, os
import numpy as np, pandas as pd
from core.backtest import report, tstat
FILES = sorted(glob.glob("../trading bot/data/*_H1.csv"))
MAJ = {"EUR_USD", "GBP_USD", "USD_JPY", "AUD_USD", "USD_CAD", "USD_CHF", "NZD_USD"}


def swings(h, l, k=2):
    sh = [i for i in range(k, len(h) - k) if h[i] == max(h[i - k:i + k + 1])]
    sl = [i for i in range(k, len(l) - k) if l[i] == min(l[i - k:i + k + 1])]
    return sh, sl


trades = []
for f in FILES:
    pair = os.path.basename(f)[:7]; pip = 0.01 if "JPY" in pair else 0.0001
    cost = ((1.4 if pair in MAJ else 2.5) + 0.5) * pip
    x = pd.read_csv(f, parse_dates=["timestamp"]).set_index("timestamp")
    D = x.resample("1D").agg({"open": "first", "high": "max", "low": "min", "close": "last"}).dropna()
    H4 = x.resample("4h").agg({"open": "first", "high": "max", "low": "min", "close": "last"}).dropna()
    tr = np.maximum(D.high - D.low, np.maximum(abs(D.high - D.close.shift()), abs(D.low - D.close.shift())))
    D["atr"] = tr.rolling(14).mean()
    dh, dl = D.high.values, D.low.values; sh, sl = swings(dh, dl)
    di = D.index; o, h, l, c = (H4[k].values for k in ("open", "high", "low", "close")); t4 = H4.index
    busy_until = None
    for j in range(1, len(H4) - 1):
        if busy_until is not None and t4[j] <= busy_until:
            continue
        d = di.searchsorted(t4[j].normalize()) - 1                  # last COMPLETED daily bar
        if d < 130 or np.isnan(D.atr.iloc[d]):
            continue
        atr = D.atr.iloc[d]
        csh = [i for i in sh if i + 2 <= d]; csl = [i for i in sl if i + 2 <= d]   # swings confirmed by day d
        if len(csh) < 2 or len(csl) < 2:
            continue
        up = dh[csh[-1]] > dh[csh[-2]] and dl[csl[-1]] > dl[csl[-2]]
        dn = dh[csh[-1]] < dh[csh[-2]] and dl[csl[-1]] < dl[csl[-2]]
        if not (up or dn):
            continue
        pts = [dh[i] for i in csh if i >= d - 120] + [dl[i] for i in csl if i >= d - 120]
        pts = np.sort(pts); levels = []
        for p in pts:
            near = pts[np.abs(pts - p) <= 0.25 * atr]
            if len(near) >= 3:
                levels.append(near.mean())
        if not levels:
            continue
        bull = c[j] > o[j] and c[j - 1] < o[j - 1] and c[j] >= o[j - 1] and o[j] <= c[j - 1]
        bear = c[j] < o[j] and c[j - 1] > o[j - 1] and c[j] <= o[j - 1] and o[j] >= c[j - 1]
        side = 0
        if up and bull and any(0 <= l[j] - lv <= 0.25 * atr or (l[j] < lv < c[j]) for lv in levels):
            side = 1
        if dn and bear and any(0 <= lv - h[j] <= 0.25 * atr or (h[j] > lv > c[j]) for lv in levels):
            side = -1
        if not side:
            continue
        e = o[j + 1]; stop = (min(l[j], l[j - 1]) - 0.1 * atr) if side > 0 else (max(h[j], h[j - 1]) + 0.1 * atr)
        risk = abs(e - stop)
        if risk <= 0:
            continue
        tgt = e + side * 2.5 * risk
        for k in range(j + 1, len(H4)):
            if (l[k] <= stop) if side > 0 else (h[k] >= stop):
                pnl = -risk; break
            if (h[k] >= tgt) if side > 0 else (l[k] <= tgt):
                pnl = 2.5 * risk; break
        else:
            pnl = side * (c[-1] - e)
        busy_until = t4[k]
        trades.append(dict(pair=pair, t=t4[j], side=side, R=(pnl - cost) / risk))
v = [t["R"] for t in trades]
report("AG-2 Alex G set-and-forget (daily trend, 3-touch area, 4H engulfing, 2.5R) -- R per trade", v, [str(t["t"].date()) for t in trades], unit="R")
ex = [t["R"] for t in trades if t["t"].year >= 2022]; tr_ = [t["R"] for t in trades if t["t"].year < 2022]
print("  training 2015-21: n=%d avg %+.3fR t %+.2f | final exam 2022-now: n=%d avg %+.3fR t %+.2f | won %.0f%% (break-even at 2.5R ~29%%)" % (
    len(tr_), np.mean(tr_), tstat(tr_), len(ex), np.mean(ex), tstat(ex), 100 * np.mean([x > 0 for x in v])))
print("  longs avg %+.3fR (n=%d), shorts avg %+.3fR (n=%d) | trades per year %.0f" % (
    np.mean([t["R"] for t in trades if t["side"] > 0]), sum(t["side"] > 0 for t in trades), np.mean([t["R"] for t in trades if t["side"] < 0]),
    sum(t["side"] < 0 for t in trades), len(v) / 11.9))
