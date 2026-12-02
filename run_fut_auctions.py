"""F-11: Treasury long-end auction recovery (pre-declared in results/sweep_log.csv). Auction dates: fiscaldata.treasury.gov; prices: Yahoo."""
import collections, datetime, re
import numpy as np, pandas as pd, requests, yfinance as yf
from core.backtest import report, tstat

U = "https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v1/accounting/od/auctions_query"
ds = set()
for typ in ("Bond", "Note"):
    for x in requests.get(U, params={"fields": "auction_date,security_term", "filter": f"security_type:eq:{typ},auction_date:gte:2004-01-01",
                                      "page[size]": "10000"}, timeout=60).json()["data"]:
        t = x["security_term"]
        if re.match(r"^(10-Year|9-Year 1[01]-Month|20-Year|19-Year|30-Year|29-Year)", t):
            ds.add(pd.Timestamp(x["auction_date"]))
px = yf.download(["TLT", "IEF"], start="2003-12-01", auto_adjust=True, progress=False)["Close"].dropna()
idx = px.index
weeks = collections.defaultdict(list)
for d in sorted(ds):
    if d in idx:
        weeks[(d.isocalendar().year, d.isocalendar().week)].append(idx.get_loc(d))
print("long-end auctions on trading days:", sum(len(v) for v in weeks.values()), "| auction weeks:", len(weeks))
COST = 0.001


def trades(sym="TLT", after=2, wk=None):
    out = []
    for k, v in sorted((wk or weeks).items()):
        a, b = min(v), max(v) + after
        if b < len(idx):
            out.append((idx[a], px[sym].iloc[b] / px[sym].iloc[a] - 1 - 2 * COST))
    return out


t = trades(); x = [100 * r for _, r in t]
report("F-11 TLT auction-week recovery (% per trade, 2004-2026)", x, [d for d, _ in t], unit="%")
for a in (1, 3):
    v = [100 * r for _, r in trades(after=a)]; print("  exit +%d days: n=%d avg %+.3f%% t %+.2f" % (a, len(v), np.mean(v), tstat(v)))
v = [100 * r for _, r in trades("IEF")]; print("  IEF instead: n=%d avg %+.3f%% t %+.2f" % (len(v), np.mean(v), tstat(v)))
pre = []
for k, v in sorted(weeks.items()):
    a = min(v)
    if a >= 5:
        pre.append(100 * (px["TLT"].iloc[a] / px["TLT"].iloc[a - 5] - 1))
print("  pre-auction sag (5 days before -> auction close): avg %+.3f%% t %+.2f (n=%d)" % (np.mean(pre), tstat(pre), len(pre)))
rng = np.random.default_rng(11); auc_wk = set(weeks)
non = [i for i in range(len(idx) - 6) if (idx[i].isocalendar().year, idx[i].isocalendar().week) not in auc_wk]
span = int(np.median([max(v) - min(v) for v in weeks.values()]))
pl = []
for _ in range(200):
    s = rng.choice(non, size=len(t), replace=False)
    pl.append(np.mean([100 * (px["TLT"].iloc[i + span + 2] / px["TLT"].iloc[i] - 1 - 2 * COST) for i in s]))
print("  placebo (random non-auction weeks, same length) x200: avg %+.3f%% (95th %+.3f%%) vs real %+.3f%%; real beats %.0f%%" % (
    np.mean(pl), np.percentile(pl, 95), np.mean(x), 100 * np.mean(np.array(pl) < np.mean(x))))
for lab, a, b in (("2004-2014", 2004, 2015), ("2015-2026", 2015, 2027)):
    v = [100 * r for d, r in t if a <= d.year < b]; print("  %s: n=%d avg %+.3f%% t %+.2f" % (lab, len(v), np.mean(v), tstat(v)))
