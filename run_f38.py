"""F-38: F-8c EEM-TLT daily fade in 3x cash form (pre-declared in results/sweep_log.csv)."""
import numpy as np, pandas as pd
from core.backtest import report, tstat
import run_f8c as F
X = {s: pd.Series({pd.Timestamp(t).tz_convert(F.ET).date(): c for t, c in F.bars(s, "1Day")}).sort_index() for s in ("EDC", "EDZ", "TMF", "TMV")}
days = [d for d in F.days if all(d in X[s].index for s in X)]
E, Ei = F.P["EEM"]; T, Ti = F.P["TLT"]
one, three = [], []
i = 1
while i < len(days) - 2:
    d0, d1, e = days[i - 1], days[i], days[i + 2]
    sig = (Ei[d1] / E[d0] - 1) - (Ti[d1] / T[d0] - 1)
    if abs(sig) > 0.02:
        s = -1 if sig > 0 else 1
        one.append((d1, 100 * (s * (E[e] / E[d1] - 1) - s * (T[e] / T[d1] - 1) - 0.0012)))
        a, b = ("EDZ", "TMF") if sig > 0 else ("EDC", "TMV")
        three.append((d1, 100 * ((X[a][e] / X[a][d1] - 1) + (X[b][e] / X[b][d1] - 1) - 0.0032)))
        i += 2
    else:
        i += 1
report("F-38 EEM-TLT fade, 3x cash form (% per $ per leg)", [x for _, x in three], [d for d, _ in three], unit="%")
v3 = sorted(x for _, x in three); a1 = np.mean([x for _, x in one])
print("  same trades 1x: avg %+.3f%% t %+.2f | 3x/1x %.2fx | drop best 2 t %+.2f | worst %+.1f%% best %+.1f%% | per yr %.0f" % (
    a1, tstat([x for _, x in one]), np.mean(v3) / a1, tstat(v3[:-2]), v3[0], v3[-1], len(v3) / ((days[-1] - days[0]).days / 365)))
