"""TJR-1: sweep -> market-structure shift -> fair-value-gap entry at the NY open, QQQ 1-min 2016-2026 (pre-declared in results/sweep_log.csv)."""
import os, json, datetime
import numpy as np, pandas as pd, requests
from dotenv import load_dotenv
from core.backtest import report, tstat
load_dotenv(".env")
H = {"APCA-API-KEY-ID": os.environ["ALPACA_KEY_10K"], "APCA-API-SECRET-KEY": os.environ["ALPACA_SECRET_10K"]}
F = "data/tjr_qqq_1m.parquet"
if not os.path.exists(F):
    rows, tok = [], None
    while True:
        p = dict(symbols="QQQ", timeframe="1Min", start="2016-01-01", end="2026-12-02", adjustment="all", feed="sip", limit=10000)
        if tok:
            p["page_token"] = tok
        for k in range(5):
            try:
                j = requests.get("https://data.alpaca.markets/v2/stocks/bars", params=p, headers=H, timeout=90).json(); break
            except Exception:
                import time; time.sleep(3 + 3 * k)
        rows += [(b["t"], b["o"], b["h"], b["l"], b["c"]) for b in j.get("bars", {}).get("QQQ", [])]
        tok = j.get("next_page_token")
        if len(rows) % 500000 < 10000:
            print("  bars", len(rows), rows[-1][0] if rows else "", flush=True)
        if not tok:
            break
    d = pd.DataFrame(rows, columns=["t", "o", "h", "l", "c"]); d["t"] = pd.to_datetime(d["t"], utc=True).dt.tz_convert("America/New_York")
    d.to_parquet(F)
d = pd.read_parquet(F); d["day"] = d["t"].dt.date; d["mins"] = d["t"].dt.hour * 60 + d["t"].dt.minute
print("bars:", len(d), d["t"].iloc[0], "->", d["t"].iloc[-1])
TC = 0.01


def day_trade(g, pdh, pdl, R=2.0):
    pre = g[(g.mins >= 240) & (g.mins < 570)]; rth = g[(g.mins >= 570) & (g.mins < 956)].reset_index(drop=True)
    if len(rth) < 300 or pre.empty:
        return None
    hi_pools = [pdh, pre.h.max()]; lo_pools = [pdl, pre.l.min()]
    o, h, l, c, m = rth.o.values, rth.h.values, rth.l.values, rth.c.values, rth.mins.values
    body = np.abs(c - o)
    for i in range(11, len(rth)):
        if m[i] >= 660:                                       # sweeps only 9:30-11:00
            break
        for side in (-1, 1):
            swept = (h[i] > max(hi_pools)) if side < 0 else (l[i] < min(lo_pools))
            if not swept:
                continue
            ext = h[i] if side < 0 else l[i]
            ref = l[i - 10:i].min() if side < 0 else h[i - 10:i].max()
            for k in range(i + 1, min(i + 31, len(rth) - 2)):
                ext = max(ext, h[k]) if side < 0 else min(ext, l[k])
                avgb = body[max(0, k - 20):k].mean()
                brk = (c[k] < ref) if side < 0 else (c[k] > ref)
                if not (brk and body[k] >= 1.5 * avgb and avgb > 0):
                    continue
                top, bot = (l[k - 1], h[k + 1]) if side < 0 else (l[k + 1], h[k - 1])   # gap between bar k-1 and k+1
                if not top > bot:
                    break                                      # displacement without a gap -> no setup
                entry = (top + bot) / 2; stop = ext + 0.02 * (-side) * -1 if False else (ext + 0.02 if side < 0 else ext - 0.02)
                risk = abs(stop - entry)
                if risk < 0.05:
                    break
                tgt = entry - R * risk if side < 0 else entry + R * risk
                for f in range(k + 2, min(k + 22, len(rth))):
                    filled = (h[f] >= entry + 0.01) if side < 0 else (l[f] <= entry - 0.01)
                    if not filled:
                        continue
                    for x in range(f, len(rth)):
                        hit_stop = (h[x] >= stop) if side < 0 else (l[x] <= stop)
                        hit_tgt = (l[x] <= tgt) if side < 0 else (h[x] >= tgt)
                        if hit_stop:                          # stop first if both in one bar (conservative)
                            px = stop + (0.01 if side < 0 else -0.01); break
                        if hit_tgt and x > f:
                            px = tgt; break
                    else:
                        px = c[-1]
                    pnl = (entry - px) if side < 0 else (px - entry)
                    return dict(day=str(g.day.iloc[0]), side="short" if side < 0 else "long", R=(pnl - 2 * TC) / risk,
                                pct=100 * (pnl - 2 * TC) / entry, risk_pct=100 * risk / entry)
                return None                                    # setup formed but never filled -> done for the day
            break
    return None


days = sorted(d.day.unique()); G = dict(tuple(d.groupby("day")))
res = {2.0: [], 3.0: []}
prev = None
for dy in days:
    g = G[dy]; r = g[(g.mins >= 570) & (g.mins < 960)]
    if prev is not None:
        for RR in res:
            t = day_trade(g, prev[0], prev[1], RR)
            if t:
                res[RR].append(t)
    if len(r):
        prev = (r.h.max(), r.l.min())
for RR, tr in res.items():
    v = [t["R"] for t in tr]
    if RR == 2.0:
        report("TJR-1 sweep->MSS->FVG, QQQ NY open, 2R (R per trade)", v, [t["day"] for t in tr], unit="R")
    print("  %.0fR: n=%d avg %+.3fR t %+.2f | won %.0f%% | longs %d avg %+.3fR, shorts %d avg %+.3fR | avg risk %.2f%% of price | trades/yr %.0f" % (
        RR, len(v), np.mean(v), tstat(v), 100 * np.mean([x > 0 for x in v]), sum(t["side"] == "long" for t in tr),
        np.mean([t["R"] for t in tr if t["side"] == "long"]), sum(t["side"] == "short" for t in tr), np.mean([t["R"] for t in tr if t["side"] == "short"]),
        np.mean([t["risk_pct"] for t in tr]), len(v) / 10.9))
json.dump(res[2.0], open("results/tjr_trades.json", "w"))
