"""F-15: last-half-hour continuation after big days (leveraged-ETF hedging flow), SPY/QQQ 30-min 2016-2026 (pre-declared in sweep_log)."""
import numpy as np, pandas as pd
from core.backtest import report, tstat


def days(f):
    d = pd.read_csv(f); d["t"] = pd.to_datetime(d[d.columns[0]], utc=True).dt.tz_convert("America/New_York")
    d = d[(d.t.dt.time >= pd.Timestamp("09:30").time()) & (d.t.dt.time < pd.Timestamp("16:00").time())]
    out = {}
    for day, g in d.groupby(d.t.dt.date):
        g = g.set_index(g.t.dt.strftime("%H:%M"))
        if "15:00" in g.index and "15:30" in g.index and len(g) >= 12:
            out[day] = (g.loc["15:00", "close"], g.loc["15:30", "close"])           # price at 15:30, regular-session close at 16:00
    return out


def run(D, th=0.01, cost=0.0002, placebo=False, seed=1):
    rng = np.random.default_rng(seed); ks = sorted(D); out = []
    for a, b in zip(ks, ks[1:]):
        prev_close = D[a][1]; p1530, close = D[b]
        mv = p1530 / prev_close - 1
        if placebo:
            if abs(mv) >= 0.003:
                continue
            s = rng.choice([-1, 1])
        else:
            if abs(mv) <= th:
                continue
            s = 1 if mv > 0 else -1
        out.append((b, 100 * (s * (close / p1530 - 1) - 2 * cost)))
    return out


for sym in ("SPY", "QQQ"):
    D = days(f"data/{sym}_30m.csv"); print(sym, "trading days", len(D))
    t = run(D); x = [r for _, r in t]
    report("F-15 %s last half hour with the day's move, |move| > 1%% (%% per trade, 0.02%%/side)" % sym, x, [d for d, _ in t], unit="%")
    for th in (0.008, 0.012):
        v = [r for _, r in run(D, th)]; print("  threshold %.1f%%: n=%d avg %+.3f%% t %+.2f" % (100 * th, len(v), np.mean(v), tstat(v)))
    v = [r for _, r in run(D, cost=0.0005)]; print("  stress cost 0.05%%/side: n=%d avg %+.3f%% t %+.2f" % (len(v), np.mean(v), tstat(v)))
    v = [r for _, r in run(D, placebo=True)]; print("  placebo (quiet days, random side): n=%d avg %+.3f%% t %+.2f" % (len(v), np.mean(v), tstat(v)))
    srt = sorted(x); print("  drop best 2 days: total %+.2f%% -> %+.2f%%" % (sum(x), sum(srt[:-2])))
    for lab, a, b in (("2016-2020", 2016, 2021), ("2021-2026", 2021, 2027)):
        v = [r for d, r in t if a <= d.year < b]; print("  %s: n=%d avg %+.3f%% t %+.2f" % (lab, len(v), np.mean(v), tstat(v)))
    print()
