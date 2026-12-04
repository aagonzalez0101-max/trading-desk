"""GEN-2: strategy factory v2 -- ~54k rules, vectorized; picked on 2005-2015, judged once on 2016-2026 (pre-declared)."""
import itertools
import numpy as np, pandas as pd, yfinance as yf
A = "SPY QQQ IWM DIA EFA EEM EWJ FXI VGK TLT IEF SHY LQD HYG TIP GLD SLV USO DBC XLE XLF XLK XLV XLU XLP XLI XLY XLB VNQ".split()
raw = yf.download(A + ["^VIX"], start="2004-01-01", auto_adjust=True, progress=False)["Close"]
px = raw[A].dropna(); vix = raw["^VIX"].reindex(px.index).ffill(); idx = px.index; n = len(idx); C = 0.0003
ym = idx.year * 100 + idx.month; dom_s = np.zeros(n, int); dom_e = np.zeros(n, int)
for m in np.unique(ym):
    w = np.where(ym == m)[0]; dom_s[w] = np.arange(1, len(w) + 1); dom_e[w] = -np.arange(len(w), 0, -1)
P = px.values; lag = lambda a: np.r_[np.nan, a[:-1]]                    # value at the PRIOR close
firstidx = {m: np.where(ym == m)[0][0] for m in np.unique(ym)}
base = np.array([P[firstidx[m] - 1] if firstidx[m] > 0 else np.full(len(A), np.nan) for m in ym])
MTD = P / base - 1; R1 = px.pct_change().values; R5 = (px / px.shift(5) - 1).values; SMA = px.rolling(200).mean().values
gap = MTD[:, A.index("SPY")] - MTD[:, A.index("TLT")]; rel5 = R5 - R5[:, [A.index("SPY")]]
L = lambda x: np.vstack([np.full((1,) + x.shape[1:], np.nan), x[:-1]])
MTDl, R1l, R5l, ABv, RELl = L(MTD), L(R1), L(R5), L(P > SMA).astype(float), L(rel5)
ABv[L(np.isnan(SMA)).astype(bool)] = np.nan; vixl = lag(vix.values); gapl = lag(gap)
timing = {f"dom{d:+d}": (dom_e == d) if d < 0 else (dom_s == d) for d in list(range(-8, 0)) + list(range(1, 9))}
for k, nm in enumerate(["Mon", "Tue", "Wed", "Thu", "Fri"]):
    timing[nm] = idx.weekday.values == k
train = idx.year.values <= 2015; test = idx.year.values >= 2016
FWD = {H: np.vstack([P[H:] / P[:-H] - 1, np.full((H, len(A)), np.nan)]) for H in (1, 3, 5)}
valid = np.arange(n) >= 201


def tst(x):
    return x.mean() / x.std(ddof=1) * np.sqrt(len(x)) if len(x) > 2 and x.std(ddof=1) > 0 else 0.0


rows = []
for k, a in enumerate(A):
    cond = {"always": np.ones(n, bool), "mtd>+2": MTDl[:, k] > .02, "mtd<-2": MTDl[:, k] < -.02, "5d>+3": R5l[:, k] > .03, "5d<-3": R5l[:, k] < -.03,
            "1d>+2": R1l[:, k] > .02, "1d<-2": R1l[:, k] < -.02, "above200": ABv[:, k] == 1, "below200": ABv[:, k] == 0,
            "rel5>+3": RELl[:, k] > .03, "rel5<-3": RELl[:, k] < -.03, "vix>25": vixl > 25, "vix<15": vixl < 15, "gap>+2": gapl > .02, "gap<-2": gapl < -.02}
    for (tn, tm), (cn, cm), H in itertools.product(timing.items(), cond.items(), (1, 3, 5)):
        m = tm & cm & valid & ~np.isnan(FWD[H][:, k])
        r = FWD[H][m, k]; tr_ = r[train[m]]
        if len(tr_) < 60:
            continue
        for sd in (1, -1):
            x = 100 * (sd * tr_ - 2 * C); rows.append((a, tn, H, cn, sd, len(x), x.mean(), tst(x)))
print("rules with n >= 60 in training:", len(rows))
T = np.array([r[7] for r in rows]); print("training t >= 2: %d (luck ~%d) | t >= 3: %d (luck ~%d) | t >= 4: %d" % ((T >= 2).sum(), int(.023 * len(T)), (T >= 3).sum(), int(.00135 * len(T)), (T >= 4).sum()))
rows.sort(key=lambda r: -r[7]); top, seen = [], set()
for r in rows:
    fam = (r[0], r[1], r[2], r[4])
    if fam in seen:
        continue
    seen.add(fam); top.append(r)
    if len(top) == 30:
        break
GEN1 = {("TLT", "dom-6", 5, 1), ("EFA", "dom-6", 5, 1), ("SPY", "dom-1", 1, 1)}
print("\nTOP 30 (training) judged ONCE on 2016-2026  [PASS = holdout t >= 2.9 and excess-over-any-day t >= 2]")
pos = 0
for a, tn, H, cn, sd, nn, av, t in top:
    k = A.index(a)
    cm = {"always": np.ones(n, bool)}.get(cn)
    cond_all = {"always": np.ones(n, bool), "mtd>+2": MTDl[:, k] > .02, "mtd<-2": MTDl[:, k] < -.02, "5d>+3": R5l[:, k] > .03, "5d<-3": R5l[:, k] < -.03,
                "1d>+2": R1l[:, k] > .02, "1d<-2": R1l[:, k] < -.02, "above200": ABv[:, k] == 1, "below200": ABv[:, k] == 0,
                "rel5>+3": RELl[:, k] > .03, "rel5<-3": RELl[:, k] < -.03, "vix>25": vixl > 25, "vix<15": vixl < 15, "gap>+2": gapl > .02, "gap<-2": gapl < -.02}[cn]
    ok = cond_all & valid & ~np.isnan(FWD[H][:, k]) & test
    rule = 100 * (sd * FWD[H][ok & timing[tn], k] - 2 * C); anyd = 100 * (sd * FWD[H][ok, k] - 2 * C)
    ht = tst(rule); ex = (rule.mean() - anyd.mean()) / np.sqrt(rule.var(ddof=1) / len(rule) + anyd.var(ddof=1) / len(anyd)) if len(rule) > 2 else 0
    pos += rule.mean() > 0
    flag = "<-- PASS" if ht >= 2.9 and ex >= 2 and rule.mean() > 0 else ""
    print("  %-4s %s %-6s hold %d %-9s | train n=%d %+.3f%% t %+.2f | HOLDOUT n=%d %+.3f%% t %+.2f excess t %+.2f %s%s" % (
        a, "LONG " if sd > 0 else "SHORT", tn, H, cn, nn, av, t, len(rule), rule.mean(), ht, ex, flag, " (GEN-1)" if (a, tn, H, sd) in GEN1 else ""))
print("top 30 positive in holdout: %d of 30 (luck ~15)" % pos)
