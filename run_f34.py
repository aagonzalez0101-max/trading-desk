"""F-34: commodity index roll pressure (pre-declared in results/sweep_log.csv)."""
import numpy as np, pandas as pd, yfinance as yf
from core.backtest import report, tstat
px = yf.download(["USO", "USL", "UNG", "UNL"], start="2007-12-01", auto_adjust=True, progress=False)["Close"]


def run(front, strip, a="2000", b="2100", d0=4, d1=9, C=0.0005):
    d = px[[front, strip]].dropna().loc[a:b]; out = []
    for _, m in d.groupby([d.index.year, d.index.month]):
        if len(m) < d1:
            continue
        e, x = m.iloc[d0 - 1], m.iloc[d1 - 1]
        out.append((m.index[d0 - 1], 100 * ((x[strip] / e[strip] - 1) - (x[front] / e[front] - 1) - 4 * C)))
    return out


oil = run("USO", "USL", "2008-01", "2020-03"); gas = run("UNG", "UNL", "2010-01")
for lab, o in (("oil USL-USO", oil), ("gas UNL-UNG", gas)):
    v = [x for _, x in o]; print("  %s n=%d avg %+.3f%% t %+.2f" % (lab, len(v), np.mean(v), tstat(v)))
pool = sorted(oil + gas); report("F-34 roll window days 4->9, pooled (% per trade)", [x for _, x in pool], [k for k, _ in pool], unit="%")
print("  pooled t %.2f (needs >= 2.5)" % tstat([x for _, x in pool]))
pl = sorted(run("USO", "USL", "2008-01", "2020-03", 14, 19) + run("UNG", "UNL", "2010-01", None, 14, 19))
report("PLACEBO days 14->19 pooled", [x for _, x in pl], [k for k, _ in pl], unit="%")
v = [x for _, x in run("USO", "USL", "2020-05")]; print("  NOT-APPEAR oil after USO roll change (2020-05+): n=%d avg %+.3f%% t %+.2f" % (len(v), np.mean(v), tstat(v)))
