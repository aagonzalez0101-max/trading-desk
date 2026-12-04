"""F-36: F-5 pension month-end rebalancing traded in 3x ETFs (pre-declared in results/sweep_log.csv)."""
import numpy as np, yfinance as yf
from core.backtest import report, tstat
px = yf.download(["SPY", "TLT", "EEM", "UPRO", "TMF", "EDC"], start="2009-06-01", auto_adjust=True, progress=False)["Close"].dropna()
idx = px.index; me = [i for i in range(len(idx) - 1) if idx[i].month != idx[i + 1].month]; COST = 0.001


def f5(sig_s, sig_b, tr_s, tr_b, th=0.02):
    out = []
    for e in me:
        b = e - 5; m0 = next((i for i in range(b, -1, -1) if idx[i].month != idx[b].month), None)
        if m0 is None or b < 1:
            continue
        mtd = (px[sig_s].iloc[b] / px[sig_s].iloc[m0] - 1) - (px[sig_b].iloc[b] / px[sig_b].iloc[m0] - 1)
        if abs(mtd) < th:
            continue
        sd = -1 if mtd > 0 else 1
        out.append((idx[e], 100 * (sd * (px[tr_s].iloc[e] / px[tr_s].iloc[b] - 1) - sd * (px[tr_b].iloc[e] / px[tr_b].iloc[b] - 1) - 4 * COST)))
    return out


print("sample", idx[0].date(), "..", idx[-1].date())
for lab, s, b, ts, tb in (("US", "SPY", "TLT", "UPRO", "TMF"), ("EM", "EEM", "TLT", "EDC", "TMF")):
    one = f5(s, b, s, b); three = f5(s, b, ts, tb)
    report(f"F-36 {lab} pension fade in 3x ({ts}/{tb}) (% per $ per side)", [x for _, x in three], [d for d, _ in three], unit="%")
    a1, a3 = np.mean([x for _, x in one]), np.mean([x for _, x in three])
    print("  same trades in 1x %s/%s: avg %+.3f%% t %+.2f | 3x/1x = %.2fx | worst 3x trade %+.2f%% | best %+.2f%%\n" % (
        s, b, a1, tstat([x for _, x in one]), a3 / a1 if a1 else float('nan'), min(x for _, x in three), max(x for _, x in three)))


# ---- sanity checks (bug hunt: 3x/1x came out > 4x) ----
r = px.pct_change().dropna()
for l, u in (("UPRO", "SPY"), ("TMF", "TLT"), ("EDC", "EEM")):
    d = r[l] - 3 * r[u]
    print("  tracking %s vs 3x%s: daily diff median %+.3f%% | days off by >2%%: %d" % (l, u, 100 * d.median(), (d.abs() > 0.02).sum()))
for lab, s, b, ts, tb in (("US", "SPY", "TLT", "UPRO", "TMF"), ("EM", "EEM", "TLT", "EDC", "TMF")):
    one = dict(f5(s, b, s, b)); three = dict(f5(s, b, ts, tb)); k = sorted(three)
    v3 = np.array([three[x] for x in k]); v1 = np.array([one[x] for x in k])
    o = np.argsort(v3)[::-1]; keep = np.ones(len(v3), bool); keep[o[:2]] = False
    print("  %s: median 3x %+.2f%% vs 1x %+.2f%% | drop best 2: 3x avg %+.2f%% t %+.2f | 3x minus 3*(1x) avg %+.2f%% (t %+.2f)" % (
        lab, np.median(v3), np.median(v1), v3[keep].mean(), tstat(list(v3[keep])), (v3 - 3 * v1).mean(), tstat(list(v3 - 3 * v1))))
    big = [(str(x.date()), round(three[x], 1), round(one[x], 1)) for x in k if abs(three[x]) > 15]; print("    trades beyond +-15%%: %s" % big)


# ---- F-36b (pre-declared): cash-account version, both legs bought (inverse 3x for the short side) ----
inv = yf.download(["SPXU", "TMV", "EDZ"], start="2009-06-01", auto_adjust=True, progress=False)["Close"]
px = px.join(inv, how="inner"); idx = px.index; me = [i for i in range(len(idx) - 1) if idx[i].month != idx[i + 1].month]


def f5b(sig_s, L_s, I_s):
    out = []
    for e in me:
        b = e - 5; m0 = next((i for i in range(b, -1, -1) if idx[i].month != idx[b].month), None)
        if m0 is None or b < 1:
            continue
        mtd = (px[sig_s].iloc[b] / px[sig_s].iloc[m0] - 1) - (px["TLT"].iloc[b] / px["TLT"].iloc[m0] - 1)
        if abs(mtd) < 0.02:
            continue
        legs = ("TMF", I_s) if mtd > 0 else (L_s, "TMV")
        g = lambda s: px[s].iloc[e] / px[s].iloc[b] - 1
        out.append((idx[e], 100 * (g(legs[0]) + g(legs[1]) - 4 * COST)))
    return out


print("\n=== F-36b cash-account version (both legs bought) ===")
for lab, s, L, I in (("US", "SPY", "UPRO", "SPXU"), ("EM", "EEM", "EDC", "EDZ")):
    t = f5b(s, L, I); report(f"F-36b {lab}: buy {L}/{I} + TMF/TMV (% per $ per leg)", [x for _, x in t], [d for d, _ in t], unit="%")
    v = sorted(x for _, x in t); print("  worst %+.1f%% best %+.1f%% | drop best 2 t %+.2f\n" % (v[0], v[-1], tstat(v[:-2])))
