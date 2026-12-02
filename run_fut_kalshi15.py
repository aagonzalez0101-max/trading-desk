"""PM-12: Kalshi 'S&P 500 up in the next 15 mins?' (KXINX15M) vs the live MES futures path (pre-declared in results/sweep_log.csv).
Reference: collected/futures/MES_*.csv.gz (1-min, Yahoo, archived by futures.yml). Kalshi: settled markets + 1-min candles (public).
    python run_fut_kalshi15.py fetch
    python run_fut_kalshi15.py
"""
import collections, csv, datetime, glob, gzip, json, math, os, sys
from concurrent.futures import ThreadPoolExecutor
import numpy as np

from core.backtest import report, tstat
from run_pm_sharp_study import get, ts

K = "https://api.elections.kalshi.com/trade-api/v2"
OUT = "data/fut_k15"
EDGE, SLIP = 0.03, 0.01


def mes():
    d = {}
    for f in sorted(glob.glob("collected/futures/MES_*.csv.gz")):
        for r in csv.reader(gzip.open(f, "rt")):
            d[int(r[0]) // 60 * 60] = float(r[4])
    return d


def fetch():
    os.makedirs(os.path.join(OUT, "c"), exist_ok=True)
    mf = os.path.join(OUT, "markets.json")
    if not os.path.exists(mf):
        ms, cur = [], None
        lo = int(ts("2026-11-02T00:00:00+00:00"))
        while True:
            p = dict(series_ticker="KXINX15M", status="settled", limit=1000, min_close_ts=lo)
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
            j = get(f"{K}/series/KXINX15M/markets/{m['ticker']}/candlesticks", start_ts=int(ts(m["open_time"])),
                    end_ts=int(ts(m["close_time"])), period_interval=1)
        except RuntimeError:
            return
        json.dump([(x["end_period_ts"], (x.get("yes_ask") or {}).get("close_dollars"), (x.get("yes_bid") or {}).get("close_dollars"))
                   for x in (j or {}).get("candlesticks", [])], open(f, "w"))
    with ThreadPoolExecutor(6) as ex:
        list(ex.map(one, ms))


def ncdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def fee(c):
    return 0.07 * c * (1 - c)


def run(edge=EDGE, lag=0, M=None):
    M = M or mes(); out = []
    for m in json.load(open(os.path.join(OUT, "markets.json"))):
        f = os.path.join(OUT, "c", m["ticker"] + ".json")
        if not os.path.exists(f) or m["result"] not in ("yes", "no"):
            continue
        t0 = int(ts(m["open_time"])) // 60 * 60
        c = {x[0]: x for x in json.load(open(f)) if x[1] is not None and x[2] is not None}
        base = M.get(t0 - 60)                            # MES close of the minute before the window starts = start level
        hist = [M.get(t0 - 60 * k) for k in range(61, 0, -1)]
        if base is None or any(h is None for h in hist[-30:]):
            continue
        h = [x for x in hist if x is not None]
        sig = float(np.std(np.diff(h), ddof=1)) if len(h) > 20 else None
        if not sig:
            continue
        for k in range(1, 13):
            tk = t0 + 60 * k                              # end of minute k
            ref = M.get(tk - 60 - 60 * lag)               # MES close at minute k (lag = placebo: stale futures)
            q = c.get(tk)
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
    M = mes(); tr = run(M=M)
    n_win = len(json.load(open(os.path.join(OUT, "markets.json"))))
    print("PM-12: windows %d, trades %d (YES %d / NO %d), median entry minute %s" % (
        n_win, len(tr), sum(t["side"] == "YES" for t in tr), sum(t["side"] == "NO" for t in tr), np.median([t["k"] for t in tr]) if tr else "-"))
    if not tr:
        return
    print("  per contract: net $%+.2f avg %+.4f, won %.1f%% vs futures-model %.1f%% at avg cost %.3f" % (
        sum(t["net"] for t in tr), np.mean([t["net"] for t in tr]), 100 * np.mean([t["won"] for t in tr]), 100 * np.mean([t["p"] for t in tr]),
        np.mean([t["cost"] for t in tr])))
    report("PM-12 kalshi S&P 15-min vs MES futures (per window)", [t["net"] for t in tr], [t["t"] for t in tr])
    for e in (0.024, 0.036, 0.05):
        v = [t["net"] for t in run(e, M=M)]; print("  edge >= %.1fc: n=%d net $%+.2f avg %+.4f t %+.2f" % (100 * e, len(v), sum(v), np.mean(v) if v else 0, tstat(v)))
    v = [t["net"] for t in run(lag=5, M=M)]; print("  placebo (futures 5 min stale): n=%d net $%+.2f t %+.2f" % (len(v), sum(v), tstat(v)))
    d = collections.defaultdict(float)
    for t in tr:
        d[t["day"]] += t["net"]
    print("  days %d; drop best 2 days: $%+.2f -> $%+.2f" % (len(d), sum(d.values()), sum(d.values()) - sum(sorted(d.values())[-2:])))


if __name__ == "__main__":
    fetch() if "fetch" in sys.argv else main()
