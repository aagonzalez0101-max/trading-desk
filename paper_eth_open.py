"""PAPER: ETH US-open short (12/1). The best cell of lev_backtest.py (n=47, t 1.85 at 1x, +3.3%/trade at 10x),
which is below the bar, so it is being tested FORWARD on days it never saw. No orders, no keys.

Rule, every weekday: if ETH fell from 8:30 to 8:45 CT, paper SHORT at the 8:45 open. Target -2%, stop +1%, else close after 8 hours.
Graded from Coinbase 1-min candles after the fact, so the PC does not have to be on at 8:45. Start date: 2026-12-02.
Cost model matches lev_backtest.py: 0.05% taker per side on notional, 0.01%/8h funding, 0.5% maintenance margin.
Usage: python paper_eth_open.py      (fills in every finished day since the start, then prints the record)
"""
import os, json, math, datetime, requests
from zoneinfo import ZoneInfo

CT = ZoneInfo("America/Chicago")
HERE = os.path.dirname(os.path.abspath(__file__))
LOG = os.path.join(HERE, "results", "paper_eth_open.jsonl")
START = datetime.date(2026, 12, 2)
TP, SL, MAXMIN, FEE, FUND8H, MM = 0.02, 0.01, 480, 0.0005, 0.0001, 0.005
LEVS = (1, 5, 10, 25)


def candles(t0, t1):
    out = {}
    t = t0
    while t < t1:
        t2 = min(t + 300 * 60, t1)
        c = requests.get("https://api.exchange.coinbase.com/products/ETH-USD/candles",
                         params={"granularity": 60, "start": datetime.datetime.fromtimestamp(t, datetime.timezone.utc).isoformat(),
                                 "end": datetime.datetime.fromtimestamp(t2, datetime.timezone.utc).isoformat()},
                         headers={"User-Agent": "Mozilla/5.0"}, timeout=30).json()
        for x in c if isinstance(c, list) else []:
            out[int(x[0])] = (x[3], x[2], x[1], x[4])      # open, high, low, close
        t = t2
    return out


def day(d):
    t830 = int(datetime.datetime.combine(d, datetime.time(8, 30), CT).timestamp())
    t845 = t830 + 900
    C = candles(t830, t845 + MAXMIN * 60 + 60)
    if t830 not in C or t845 not in C:
        return dict(date=d.isoformat(), signal=None, note="missing candles")
    move = C[t845 - 60][3] - C[t830][0]
    if move >= 0:
        return dict(date=d.isoformat(), signal="none", move=round(move, 2))
    p0 = C[t845][0]
    res = {}
    for L in LEVS:
        liq = 1.0 / L - MM
        stop = min(SL, liq)
        mv, held, how = None, MAXMIN, "time"
        for m in range(MAXMIN):
            ts = t845 + 60 * m
            if ts not in C:
                continue
            o, h, l, c = C[ts]
            if (h - p0) / p0 >= stop:
                mv, held, how = (-1.0, m + 1, "LIQUIDATED") if liq <= SL else (-SL, m + 1, "stop")
                break
            if (p0 - l) / p0 >= TP:
                mv, held, how = TP, m + 1, "target"
                break
        if mv is None:
            last = max(k for k in C if k < t845 + MAXMIN * 60)
            mv = (p0 - C[last][3]) / p0
        r = -1.0 if how == "LIQUIDATED" else max(L * mv - 2 * FEE * L - FUND8H * L * held / 480, -1.0)
        res[str(L)] = dict(roi=round(r, 4), exit=how, minutes=held)
    return dict(date=d.isoformat(), signal="SHORT", entry=p0, move=round(move, 2), result=res)


def main():
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    R = [json.loads(l) for l in open(LOG)] if os.path.exists(LOG) else []
    done = {r["date"] for r in R}
    now = datetime.datetime.now(CT)
    d = START
    while d <= now.date():
        finished = now >= datetime.datetime.combine(d, datetime.time(8, 45), CT) + datetime.timedelta(minutes=MAXMIN + 5)
        if d.weekday() < 5 and d.isoformat() not in done and finished:
            R.append(day(d))
        d += datetime.timedelta(days=1)
    with open(LOG, "w") as f:
        f.writelines(json.dumps(r) + "\n" for r in R)
    T = [r for r in R if r.get("signal") == "SHORT"]
    print("ETH US-open short, paper since %s: %d weekdays logged, %d trades" % (START, len(R), len(T)))
    for L in LEVS:
        x = [r["result"][str(L)]["roi"] for r in T]
        if x:
            m = sum(x) / len(x)
            sd = math.sqrt(sum((v - m) ** 2 for v in x) / (len(x) - 1)) if len(x) > 1 else 0
            print("  %2dx: %d-%d  avg %+.3f per $1  t %+.2f" % (L, sum(v > 0 for v in x), sum(v <= 0 for v in x), m, m / (sd / math.sqrt(len(x))) if sd else 0))
    print("  bar to go live: 40+ trades, t >= 2 at 1x, positive at 10x")


if __name__ == "__main__":
    main()
