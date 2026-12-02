"""PM-13: Kalshi KXBTC15M ('BTC up in the next 15 mins?') vs the live Coinbase BTC path -- the PM-12 rule unchanged (pre-declared in
results/sweep_log.csv). Coinbase 1-min: data/coinbase_1m_BTC.csv (ts, open, high, low, close). Kalshi: settled markets + 1-min candles.
    python run_pm_btc15_path.py fetch
    python run_pm_btc15_path.py
"""
import collections, csv, json, math, os, sys
from concurrent.futures import ThreadPoolExecutor
import numpy as np

from core.backtest import report, tstat
from run_pm_sharp_study import get, ts
from run_fut_kalshi15 import ncdf, fee

K = "https://api.elections.kalshi.com/trade-api/v2"
SER = "KXBTC15M"
OUT = "data/pm_btc15"
EDGE, SLIP = 0.03, 0.01


def coinbase():
    return {int(r[0]): float(r[4]) for r in csv.reader(open("data/coinbase_1m_BTC.csv"))}


def fetch(lo="2026-10-03T00:00:00+00:00", hi="2026-12-01T23:59:00+00:00"):
    os.makedirs(os.path.join(OUT, "c"), exist_ok=True)
    mf = os.path.join(OUT, "markets.json")
    if not os.path.exists(mf):
        ms, cur = [], None
        while True:
            p = dict(series_ticker=SER, status="settled", limit=1000, min_close_ts=int(ts(lo)), max_close_ts=int(ts(hi)))
            if cur:
                p["cursor"] = cur
            j = get(K + "/markets", **p) or {}
            ms += [{k: m.get(k) for k in ("ticker", "open_time", "close_time", "floor_strike", "result")} for m in j.get("markets", [])]
            cur = j.get("cursor")
            if not cur or not j.get("markets"):
                break
        json.dump(ms, open(mf, "w"))
    ms = json.load(open(mf)); print("windows", len(ms), flush=True)

    def one(m):
        f = os.path.join(OUT, "c", m["ticker"] + ".json")
        if os.path.exists(f):
            return
        try:
            j = get(f"{K}/series/{SER}/markets/{m['ticker']}/candlesticks", start_ts=int(ts(m["open_time"])), end_ts=int(ts(m["close_time"])),
                    period_interval=1)
        except RuntimeError:
            return
        json.dump([(x["end_period_ts"], (x.get("yes_ask") or {}).get("close_dollars"), (x.get("yes_bid") or {}).get("close_dollars"))
                   for x in (j or {}).get("candlesticks", [])], open(f, "w"))
    with ThreadPoolExecutor(8) as ex:
        list(ex.map(one, ms))


def run(edge=EDGE, lag=0, CB=None):
    CB = CB or coinbase(); out = []
    for m in json.load(open(os.path.join(OUT, "markets.json"))):
        f = os.path.join(OUT, "c", m["ticker"] + ".json")
        if not os.path.exists(f) or m["result"] not in ("yes", "no"):
            continue
        t0 = int(ts(m["open_time"])) // 60 * 60
        c = {x[0]: x for x in json.load(open(f)) if x[1] is not None and x[2] is not None}
        base = CB.get(t0 - 60)
        h = [CB.get(t0 - 60 * k) for k in range(61, 0, -1)]
        if base is None or sum(x is not None for x in h) < 40:
            continue
        h = [x for x in h if x is not None]
        sig = float(np.std(np.diff(h), ddof=1))
        if not sig:
            continue
        for k in range(1, 13):
            tk = t0 + 60 * k
            ref = CB.get(tk - 60 - 60 * lag); q = c.get(tk)
            if ref is None or q is None:
                continue
            p = ncdf((ref - base) / (sig * math.sqrt(15 - k)))
            ask, bid = float(q[1]), float(q[2]); na = 1 - bid
            side = None
            if 0.02 <= ask <= 0.98 and p - ask - fee(ask) - SLIP >= edge:
                side, cost, won = "YES", ask, m["result"] == "yes"
            elif 0.02 <= na <= 0.98 and (1 - p) - na - fee(na) - SLIP >= edge:
                side, cost, won = "NO", na, m["result"] == "no"
            if side:
                out.append(dict(tk=m["ticker"], day=m["open_time"][:10], t=tk, k=k, side=side, p=p if side == "YES" else 1 - p, cost=cost,
                                won=won, net=(1 - cost if won else -cost) - fee(cost) - SLIP))
                break
    return out


def main():
    CB = coinbase(); tr = run(CB=CB)
    print("PM-13: windows %d, trades %d (YES %d / NO %d), median entry minute %s" % (
        len(json.load(open(os.path.join(OUT, "markets.json")))), len(tr), sum(t["side"] == "YES" for t in tr), sum(t["side"] == "NO" for t in tr),
        np.median([t["k"] for t in tr]) if tr else "-"))
    if not tr:
        return
    print("  per contract: net $%+.2f avg %+.4f, won %.1f%% vs Coinbase-path model %.1f%% at avg cost %.3f" % (
        sum(t["net"] for t in tr), np.mean([t["net"] for t in tr]), 100 * np.mean([t["won"] for t in tr]), 100 * np.mean([t["p"] for t in tr]),
        np.mean([t["cost"] for t in tr])))
    report("PM-13 kalshi BTC 15-min vs Coinbase path (per window)", [t["net"] for t in tr], [t["t"] for t in tr])
    for e in (0.024, 0.036, 0.05):
        v = [t["net"] for t in run(e, CB=CB)]; print("  edge >= %.1fc: n=%d net $%+.2f avg %+.4f t %+.2f" % (100 * e, len(v), sum(v), np.mean(v) if v else 0, tstat(v)))
    v = [t["net"] for t in run(lag=5, CB=CB)]; print("  placebo (Coinbase 5 min stale): n=%d net $%+.2f t %+.2f" % (len(v), sum(v), tstat(v)))
    d = collections.defaultdict(float)
    for t in tr:
        d[t["day"]] += t["net"]
    print("  days %d; drop best 2 days: $%+.2f -> $%+.2f" % (len(d), sum(d.values()), sum(d.values()) - sum(sorted(d.values())[-2:])))
    json.dump(tr, open("results/pm_btc15_trades.json", "w"))


if __name__ == "__main__":
    fetch() if "fetch" in sys.argv else main()
