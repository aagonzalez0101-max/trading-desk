"""F-12: short IEI into 5Y/7Y note auctions (pre-declared in results/sweep_log.csv; auctions F-11 never used)."""
import collections, re
import numpy as np, pandas as pd, requests, yfinance as yf
from core.backtest import report, tstat

U = "https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v1/accounting/od/auctions_query"
ds = set(pd.Timestamp(x["auction_date"]) for x in requests.get(U, params={"fields": "auction_date,security_term",
         "filter": "security_type:eq:Note,auction_date:gte:2007-02-01", "page[size]": "10000"}, timeout=60).json()["data"]
         if re.match(r"^(5-Year|4-Year 1[01]-Month|7-Year|6-Year 1[01]-Month)", x["security_term"]))
px = yf.download(["IEI", "IEF"], start="2007-01-01", auto_adjust=True, progress=False)["Close"].dropna()
idx = px.index; COST = 0.001
weeks = collections.defaultdict(list)
for d in sorted(ds):
    if d in idx:
        weeks[(d.isocalendar().year, d.isocalendar().week)].append(idx.get_loc(d))
print("5Y/7Y auctions on trading days:", sum(len(v) for v in weeks.values()), "| auction weeks:", len(weeks))


def tr(sym="IEI", before=5):
    out = []
    for k, v in sorted(weeks.items()):
        a = min(v)
        if a - before >= 0:
            out.append((idx[a], -(px[sym].iloc[a] / px[sym].iloc[a - before] - 1) - 2 * COST))      # SHORT
    return out


t = tr(); x = [100 * r for _, r in t]
report("F-12 short IEI 5 days into 5Y/7Y auctions (% per trade)", x, [d for d, _ in t], unit="%")
for b in (4, 6):
    v = [100 * r for _, r in tr(before=b)]; print("  %d days before: n=%d avg %+.3f%% t %+.2f" % (b, len(v), np.mean(v), tstat(v)))
v = [100 * r for _, r in tr("IEF")]; print("  IEF instead: n=%d avg %+.3f%% t %+.2f" % (len(v), np.mean(v), tstat(v)))
rng = np.random.default_rng(12); aw = set(weeks)
non = [i for i in range(5, len(idx)) if (idx[i].isocalendar().year, idx[i].isocalendar().week) not in aw]
pl = [np.mean([100 * (-(px["IEI"].iloc[i] / px["IEI"].iloc[i - 5] - 1) - 2 * COST) for i in rng.choice(non, size=len(t), replace=False)]) for _ in range(200)]
print("  placebo random non-auction 5-day shorts x200: avg %+.3f%% (95th %+.3f%%) vs real %+.3f%%; real beats %.0f%%" % (
    np.mean(pl), np.percentile(pl, 95), np.mean(x), 100 * np.mean(np.array(pl) < np.mean(x))))
for lab, a, b in (("2007-2016", 2007, 2017), ("2017-2026", 2017, 2027)):
    v = [100 * r for d, r in t if a <= d.year < b]; print("  %s: n=%d avg %+.3f%% t %+.2f" % (lab, len(v), np.mean(v), tstat(v)))
