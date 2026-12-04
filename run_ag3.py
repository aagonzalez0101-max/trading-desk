"""AG-3: Alex G's $50-account head & shoulders, 4H, majors (rules from his video transcript; pre-declared in results/sweep_log.csv)."""
import numpy as np, pandas as pd
from core.backtest import report, tstat
PAIRS = ["EUR_USD", "GBP_USD", "USD_JPY", "AUD_USD", "USD_CAD", "USD_CHF", "NZD_USD"]; K = 3
trades = []
for pair in PAIRS:
    pip = 0.01 if "JPY" in pair else 0.0001; cost = 1.9 * pip
    x = pd.read_csv(f"../trading bot/data/{pair}_H1.csv", parse_dates=["timestamp"]).set_index("timestamp")
    B = x.resample("4h").agg({"open": "first", "high": "max", "low": "min", "close": "last"}).dropna()
    o, h, l, c, t = B.open.values, B.high.values, B.low.values, B.close.values, B.index; n = len(B)
    SH = [i for i in range(K, n - K) if h[i] == h[i - K:i + K + 1].max()]
    SL = [i for i in range(K, n - K) if l[i] == l[i - K:i + K + 1].min()]
    cand = []
    for side in (-1, 1):                                       # -1 = bearish H&S (short), +1 = inverse (long)
        P = SH if side < 0 else SL; Q = SL if side < 0 else SH
        v = (lambda i: h[i]) if side < 0 else (lambda i: -l[i])      # 'height' in pattern direction
        w = (lambda i: l[i]) if side < 0 else (lambda i: -h[i])
        for a in range(1, len(P) - 2):
            ls, hd, rs = P[a], P[a + 1], P[a + 2]
            if not (v(hd) > v(ls) and v(hd) > v(rs)):
                continue
            q1 = [q for q in Q if ls < q < hd]; q2 = [q for q in Q if hd < q < rs]; q0 = [q for q in Q if q < ls]
            if not (q1 and q2 and q0):
                continue
            L1, NLi, L0 = min(q1, key=w), min(q2, key=w), q0[-1]
            if not (w(NLi) > w(L1) and w(L1) > w(L0)):          # higher low into the head = prior up-structure
                continue
            NL = l[NLi] if side < 0 else h[NLi]; RS = h[rs] if side < 0 else l[rs]
            start = rs + K                                       # RS is only known K bars later
            conf = next((j for j in range(start, min(start + 30, n)) if (c[j] < NL if side < 0 else c[j] > NL)), None)
            if conf is None:
                continue
            if any((h[j] > RS if side < 0 else l[j] < RS) for j in range(rs + 1, conf + 1)):
                continue
            fill = None
            for j in range(conf + 1, min(conf + 31, n)):
                if (h[j] > RS) if side < 0 else (l[j] < RS):
                    break
                if (h[j] >= NL + pip) if side < 0 else (l[j] <= NL - pip):
                    fill = j; break
            if fill is None:
                continue
            e = NL; stop = RS + pip if side < 0 else RS - pip; risk = abs(stop - e)
            if risk < 5 * pip:
                continue
            tgt = e - 2 * risk if side < 0 else e + 2 * risk
            for k in range(fill, n):
                if (h[k] >= stop) if side < 0 else (l[k] <= stop):
                    pnl = -risk; break
                if k > fill and ((l[k] <= tgt) if side < 0 else (h[k] >= tgt)):
                    pnl = 2 * risk; break
            else:
                pnl = (e - c[-1]) if side < 0 else (c[-1] - e)
            frac = (NL / (0.01 if "JPY" not in pair else 1.0)) % 50 if "JPY" not in pair else (NL % 0.5) * 100
            psych = min(frac, 50 - frac) * (0.01 if "JPY" not in pair else 0.01) <= 20 * pip if "JPY" not in pair else min(NL % 0.5, 0.5 - NL % 0.5) <= 20 * pip
            cand.append(dict(pair=pair, t=t[fill], end=k, fill=fill, side=side, R=(pnl - cost) / risk, psych=psych))
    busy = -1
    for z in sorted(cand, key=lambda z: z['fill']):          # one open trade per pair, in time order across both sides
        if z['fill'] > busy:
            trades.append(z); busy = z['end']
trades.sort(key=lambda z: z["t"]); v = [z["R"] for z in trades]
report("AG-3 Alex G $50 plan: 4H head & shoulders, neckline retest, stop above RS, 2R (R per trade)", v, [str(z["t"].date()) for z in trades], unit="R")
ex = [z["R"] for z in trades if z["t"].year >= 2022]
print("  2022-now: n=%d avg %+.3fR | won %.0f%% (2R breakeven 33%%) | shorts %+.3fR (n=%d) longs %+.3fR (n=%d) | trades/yr %.0f (~%.1f/week)" % (
    len(ex), np.mean(ex), 100 * np.mean([r > 0 for r in v]), np.mean([z["R"] for z in trades if z["side"] < 0]), sum(z["side"] < 0 for z in trades),
    np.mean([z["R"] for z in trades if z["side"] > 0]), sum(z["side"] > 0 for z in trades), len(v) / 11.9, len(v) / 11.9 / 52))
ps = [z["R"] for z in trades if z["psych"]]; print("  psychological-level variant (not counted): n=%d avg %+.3fR t %+.2f" % (len(ps), np.mean(ps), tstat(ps)))
