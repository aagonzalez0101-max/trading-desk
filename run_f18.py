"""F-18: is F-8c a closed-underlying-market effect? EWJ/FXI/VGK (closed during US hours) vs EWZ (open, control). Pre-declared in sweep_log."""
import datetime, numpy as np, pandas as pd
exec(open("run_f8c.py").read().split('ET = "America/New_York"')[0])
from core.backtest import report, tstat
ET = "America/New_York"


def series(s):
    d = pd.Series({pd.Timestamp(t).tz_convert(ET).date(): c for t, c in bars(s, "1Day")}).sort_index()
    q = pd.Series({pd.Timestamp(t).tz_convert(ET): c for t, c in bars(s, "15Min")}); q = q[q.index.time == datetime.time(15, 30)]
    return d, pd.Series(q.values, index=[x.date() for x in q.index])


T, Ti = series("TLT"); rng = np.random.default_rng(18)
for sym in ("EWJ", "FXI", "VGK", "EWZ"):
    E, Ei = series(sym)
    days = sorted(set(E.index) & set(T.index) & set(Ei.index) & set(Ti.index))

    def run(th=0.02, hold=2, C=0.0012, rand=None):
        out = []; i = 1
        while i < len(days) - hold:
            d0, d1 = days[i - 1], days[i]; sig = (Ei[d1] / E[d0] - 1) - (Ti[d1] / T[d0] - 1)
            hit = rand[i] if rand is not None else abs(sig) > th
            s = ((1 if (i * 7919) % 2 else -1) if rand is not None else (-1 if sig > 0 else 1))
            if hit:
                e = days[i + hold]; out.append((d1, 100 * (s * (E[e] / E[d1] - 1) - s * (T[e] / T[d1] - 1) - C))); i += hold
            else:
                i += 1
        return out
    t = run(); x = [r for _, r in t]
    report("F-18 %s-TLT fade, 15:45 signal (%% per trade) %s" % (sym, "-- CONTROL (market open in US hours)" if sym == "EWZ" else "-- needs t >= 2.5"),
           x, [d for d, _ in t], unit="%")
    p = len(t) / len(days); pl = [tstat([r for _, r in run(rand=rng.random(len(days)) < p)]) for _ in range(100)]
    print("  placebo random days x100: t median %+.2f, 95th %+.2f\n" % (np.median(pl), np.percentile(pl, 95)))
