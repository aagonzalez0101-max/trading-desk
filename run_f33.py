"""F-33: month-end FX hedge rebalance (pre-declared in results/sweep_log.csv). Yahoo daily closes (free)."""
import numpy as np, pandas as pd, yfinance as yf
from core.backtest import report, tstat

px = yf.download(["SPY", "^STOXX50E", "EURUSD=X", "^N225", "JPY=X"], start="2000-01-01", auto_adjust=True, progress=False)["Close"]
px = px.ffill(limit=3)


def run(stock, foreign, fx, th=0.02, C=0.0002, mid=False, inv=False, label=None, verbose=True):
    d = px[[stock, foreign, fx]].dropna()
    out = []
    for _, m in d.groupby([d.index.year, d.index.month]):
        if len(m) < 15:
            continue
        prev = d.loc[:m.index[0]].iloc[:-1]
        if prev.empty:
            continue
        base = prev.iloc[-1]
        e = len(m) - 6 if not mid else len(m) // 2 - 5            # signal/entry close
        x = len(m) - 1 if not mid else len(m) // 2                 # exit close
        if e < 3:
            continue
        dd = (m[stock].iloc[e] / base[stock] - 1) - (m[foreign].iloc[e] / base[foreign] - 1)
        if abs(dd) <= th:
            continue
        r = m[fx].iloc[x] / m[fx].iloc[e] - 1                      # EURUSD up = USD down
        if inv:
            r = -r                                                 # JPY=X is USD/JPY: up = USD up
        sg = 1 if dd > 0 else -1                                   # US beat -> sell USD
        out.append((m.index[e], 100 * (sg * r - 2 * C)))
    if verbose:
        report(label or f"{fx} {'MID' if mid else 'month-end'} th {th:.0%}", [v for _, v in out], [k for k, _ in out], unit="%")
    return out


print("sample from", px[["SPY", "^STOXX50E", "EURUSD=X"]].dropna().index[0].date())
main = run("SPY", "^STOXX50E", "EURUSD=X", label="F-33 EURUSD month-end hedge fade, th 2% (% per trade)")
for th in (0.01, 0.03):
    v = [x for _, x in run("SPY", "^STOXX50E", "EURUSD=X", th=th, verbose=False)]; print("  th %d%%: n=%d avg %+.3f%% t %+.2f" % (th*100, len(v), np.mean(v), tstat(v)))
print("\nPLACEBO (mid-month window):"); run("SPY", "^STOXX50E", "EURUSD=X", mid=True)
print("\nSECONDARY (not counted): USDJPY with Nikkei"); run("SPY", "^N225", "JPY=X", inv=True)
for lab, a, b in (("2003-2014", 2000, 2015), ("2015-2026", 2015, 2027)):
    v = [x for k, x in main if a <= k.year < b]; print("  %s: n=%d avg %+.3f%% t %+.2f" % (lab, len(v), np.mean(v), tstat(v)))


# ---------------- F-33b (pre-declared): 4 untouched pairs ----------------
if __name__ == "__main__":
    extra = yf.download(["^FTSE", "GBPUSD=X", "^AXJO", "AUDUSD=X", "^GSPTSE", "CAD=X", "^SSMI", "CHF=X"], start="2000-01-01",
                        auto_adjust=True, progress=False)["Close"].ffill(limit=3)
    px = px.join(extra, how="outer")
    print("\n=== F-33b ===")
    pool = []
    for f, fx, inv in (("^FTSE", "GBPUSD=X", False), ("^AXJO", "AUDUSD=X", False), ("^GSPTSE", "CAD=X", True), ("^SSMI", "CHF=X", True)):
        o = run("SPY", f, fx, inv=inv, verbose=False); v = [x for _, x in o]; pool += o
        print("  %-9s n=%d avg %+.3f%% t %+.2f (from %s)" % (fx, len(v), np.mean(v), tstat(v), o[0][0].date() if o else "-"))
    pool.sort()
    report("F-33b pooled 4 pairs (% per trade)", [x for _, x in pool], [k for k, _ in pool], unit="%")
    print("  pooled t %.2f (needs >= 2.5)" % tstat([x for _, x in pool]))
