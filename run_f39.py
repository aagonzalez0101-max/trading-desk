"""F-39: month-end bond effect vs the duration Treasury issued that month (pre-declared in results/sweep_log.csv)."""
import datetime, json, os
import numpy as np, pandas as pd, requests, yfinance as yf
from core.backtest import report, tstat
U = "https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v1/accounting/od/auctions_query"
f = "data/f39_auctions.json"
if not os.path.exists(f):
    rows, pg = [], 1
    while True:
        j = requests.get(U, params={"fields": "auction_date,announcemt_date,issue_date,maturity_date,offering_amt,security_type",
                                    "filter": "security_type:in:(Note,Bond),issue_date:gte:2001-01-01", "page[size]": 10000, "page[number]": pg}, timeout=120).json()
        rows += j["data"]
        if pg >= j["meta"]["total-pages"]:
            break
        pg += 1
    json.dump(rows, open(f, "w"))
A = pd.DataFrame(json.load(open(f)))
for c in ("announcemt_date", "issue_date", "maturity_date", "auction_date"):
    A[c] = pd.to_datetime(A[c], errors="coerce")
A["ann"] = A["announcemt_date"].fillna(A["auction_date"] - pd.Timedelta(days=7))
A["amt"] = pd.to_numeric(A["offering_amt"], errors="coerce").fillna(0)
A["yrs"] = (A["maturity_date"] - A["issue_date"]).dt.days / 365.25; A["dur"] = A["amt"] * A["yrs"] / 1e9
print("auctions:", len(A), A["issue_date"].min().date(), "->", A["issue_date"].max().date())
px = yf.download(["TLT", "TMF"], start="2002-08-01", auto_adjust=True, progress=False)["Close"]


def run(sym, C):
    s = px[sym].dropna(); out = []; hist = []
    for (y, m), g in s.groupby([s.index.year, s.index.month]):
        if len(g) < 10:
            continue
        ent = g.index[-4]
        d = A[(A.issue_date.dt.year == y) & (A.issue_date.dt.month == m) & (A.ann <= ent)]["dur"].sum()
        med = np.median(hist[-12:]) if len(hist) >= 6 else None
        hist.append(d)
        if med is None:
            continue
        out.append((g.index[-1].date(), d > med, 100 * (g.iloc[-1] / g.loc[ent] - 1 - 2 * C), d))
    return out


for sym, C in (("TLT", 0.0003), ("TMF", 0.001)):
    o = run(sym, C); hi = [(d, x) for d, h, x, _ in o if h]; lo = [(d, x) for d, h, x, _ in o if not h]
    report(f"F-39 {sym} month-end, HIGH-issuance months (% per trade)", [x for _, x in hi], [d for d, _ in hi], unit="%")
    a, b = [x for _, x in hi], [x for _, x in lo]
    diff_t = (np.mean(a) - np.mean(b)) / np.sqrt(np.var(a, ddof=1) / len(a) + np.var(b, ddof=1) / len(b))
    print("  LOW months: n=%d avg %+.3f%% t %+.2f | high-minus-low %+.3f%% t %+.2f | corr(dur$, return) %+.2f\n" % (
        len(b), np.mean(b), tstat(b), np.mean(a) - np.mean(b), diff_t, np.corrcoef([q[3] for q in o], [q[2] for q in o])[0, 1]))
