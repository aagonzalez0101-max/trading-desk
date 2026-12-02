"""F-3: volatility risk premium -- hold SVXY only while VIX < VIX3M (pre-declared in results/sweep_log.csv). Yahoo daily, free."""
import numpy as np, pandas as pd, yfinance as yf
from core.backtest import report, tstat
import run_phase2_backtest as B

px = yf.download(["SVXY", "SPY", "BIL", "^VIX", "^VIX3M"], start="2011-01-01", auto_adjust=True, progress=False)["Close"].dropna(subset=["SVXY", "^VIX", "^VIX3M", "SPY"])
bil = B.load()["BIL"].reindex(px.index).ffill()
r = px[["SVXY", "SPY"]].pct_change().fillna(0); rb = bil.pct_change().fillna(0)
print("data", px.index[0].date(), "->", px.index[-1].date(), len(px), "days")


def strat(inmkt):
    pos = inmkt.shift(2).fillna(0)                       # decide at close t, trade at close t+1, earn from t+2's return
    sw = pos.diff().abs().fillna(0)
    ret = pos * r["SVXY"] + (1 - pos) * rb - 0.001 * sw
    return (1 + ret).cumprod()


def show(name, eq):
    s = B.stats(eq, rb); m = eq.resample("ME").last().pct_change().dropna() * 100
    print("%-28s CAGR %+6.1f%%  Sharpe %.2f  worst DD %6.1f%%" % (name, 100 * s["cagr"], s["sharpe"], 100 * s["maxdd"]))
    return s, m


ratio = px["^VIX"] / px["^VIX3M"]
base = (ratio < 1.0).astype(float)
s, m = show("F-3 SVXY if VIX<VIX3M", strat(base))
show("SVXY buy-and-hold", (1 + r["SVXY"]).cumprod()); sp, _ = show("SPY buy-and-hold", (1 + r["SPY"]).cumprod())
print("time in market %.0f%%" % (100 * base.mean()))
ok = report("F-3 monthly net % (2011-2026)", list(m.values), list(m.index), unit="%")
print("  vs SPY: Sharpe %.2f vs %.2f, worst DD %.1f%% vs %.1f%% -> %s" % (s["sharpe"], sp["sharpe"], 100 * s["maxdd"], 100 * sp["maxdd"],
      "BEATS" if s["sharpe"] > sp["sharpe"] and s["maxdd"] > sp["maxdd"] else "does NOT beat"))
for th in (0.95, 1.05):
    show("threshold %.2f" % th, strat((ratio < th).astype(float)))
rng = np.random.default_rng(5); pl = []
for _ in range(200):
    fake = pd.Series((rng.random(len(base)) < base.mean()).astype(float), index=base.index)
    pl.append(B.stats(strat(fake), rb)["sharpe"])
print("placebo random in/out (same time in market) x200: Sharpe median %.2f, 95th %.2f; real %.2f beats %.0f%%" % (
    np.median(pl), np.percentile(pl, 95), s["sharpe"], 100 * np.mean(np.array(pl) < s["sharpe"])))
for lab, a, b in (("2011-2018", "2011", "2019"), ("2019-2026", "2019", "2027")):
    e = strat(base); e = e[(e.index >= a) & (e.index < b)]; x = B.stats(e / e.iloc[0], rb)
    print("  %s: CAGR %+.1f%% Sharpe %.2f DD %.1f%%" % (lab, 100 * x["cagr"], x["sharpe"], 100 * x["maxdd"]))
