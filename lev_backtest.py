"""LEVERAGED CRYPTO BACKTEST (12/1, user: "build it").  PAPER / HISTORY ONLY -- no orders, no keys.

Replays Coinbase 1-minute candles as if trading a perpetual future with isolated margin:
  - entry at the next minute's open after a signal, long or short
  - exit at take-profit / stop-loss (same candle hits both -> assume the STOP), or a time stop
  - liquidation when the move against you reaches 1/L - maintenance margin -> you lose the whole margin
  - taker fee on the FULL notional both ways; funding charged pro-rata on notional
Return is per $1 of margin (what you put in). -1.00 = wiped.

Rules tested (each long+short):
  reversal3 / reversal4 : after 3 (4) same-direction 5-min candles, bet the other way
  breakout60            : 5-min close breaks the prior 60-min high (long) / low (short)
  usopen                : at 8:45 CT, follow the 8:30-8:45 CT move
  random                : coin-flip entry every 2 hours (the control -- what zero skill does)

Usage:
  python lev_backtest.py fetch [days]     download/refresh candles (default 90 days, BTC+ETH)
  python lev_backtest.py                  run the grid and print the table
"""
import sys, os, csv, time, math, random, datetime, requests
from zoneinfo import ZoneInfo

CT = ZoneInfo("America/Chicago")
HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
COINS = ("BTC-USD", "ETH-USD")
H = {"User-Agent": "Mozilla/5.0"}

FEE = 0.0005            # taker per side, on notional (typical perp exchange)
MM = 0.005              # maintenance margin -> liquidation before the full 1/L move
FUND_8H = 0.0001        # 0.01% per 8h on notional
LEVS = (1, 3, 5, 10, 25, 100)
EXITS = ((0.005, 0.005, 60), (0.01, 0.01, 240), (0.01, 0.005, 120), (0.02, 0.01, 480), (0.015, 0.005, 240))   # TP, SL, max minutes; last = 3:1 (Riley Coleman video)


def path(coin):
    return os.path.join(DATA, "coinbase_1m_%s.csv" % coin.split("-")[0])


def fetch(days=90):
    os.makedirs(DATA, exist_ok=True)
    for coin in COINS:
        have = {}
        if os.path.exists(path(coin)):
            for r in csv.reader(open(path(coin))):
                have[int(r[0])] = r
        end = int(time.time()) // 60 * 60
        start = end - days * 86400
        t = start
        while t < end:
            t2 = min(t + 300 * 60, end)
            if all(x in have for x in range(t, t2, 60)):
                t = t2; continue
            for _ in range(5):
                try:
                    c = requests.get("https://api.exchange.coinbase.com/products/%s/candles" % coin,
                                     params={"granularity": 60, "start": datetime.datetime.utcfromtimestamp(t).isoformat(),
                                             "end": datetime.datetime.utcfromtimestamp(t2).isoformat()}, headers=H, timeout=30).json()
                    break
                except Exception:
                    time.sleep(2)
            for x in c if isinstance(c, list) else []:
                have[int(x[0])] = [int(x[0]), x[3], x[2], x[1], x[4]]     # ts, open, high, low, close
            t = t2
            time.sleep(0.12)
        rows = [have[k] for k in sorted(have)]
        with open(path(coin), "w", newline="") as f:
            csv.writer(f).writerows(rows)
        print(coin, len(rows), "candles", datetime.datetime.fromtimestamp(rows[0][0], CT), "->", datetime.datetime.fromtimestamp(rows[-1][0], CT))


def load(coin):
    R = [list(map(float, r)) for r in csv.reader(open(path(coin)))]
    return [int(r[0]) for r in R], [r[1] for r in R], [r[2] for r in R], [r[3] for r in R], [r[4] for r in R]


def signals(ts, o, h, l, c):
    """(index of entry minute, side +1 long / -1 short, rule)"""
    S = []
    n = len(ts)
    # 5-min bars aligned on the clock
    bars = []                                    # (entry index after bar, open, close, high, low)
    i = 0
    while i < n and ts[i] % 300:
        i += 1
    while i + 5 < n:
        if ts[i + 4] - ts[i] == 240:
            bars.append((i + 5, o[i], c[i + 4], max(h[i:i + 5]), min(l[i:i + 5])))
        i += 5
    run = 0; last = 0
    for k, (e, bo, bc, bh, bl) in enumerate(bars):
        d = 1 if bc > bo else -1 if bc < bo else 0
        run = run + 1 if d == last and d else (1 if d else 0); last = d
        if run == 3:
            S.append((e, -d, "reversal3"))
        if run == 4:
            S.append((e, -d, "reversal4"))
        if k >= 12:
            ph = max(b[3] for b in bars[k - 12:k]); pl = min(b[4] for b in bars[k - 12:k])
            if bc > ph:
                S.append((e, 1, "breakout60"))
            elif bc < pl:
                S.append((e, -1, "breakout60"))
    # popular online rules on 5-min closes: EMA 9/21 cross, EMA cross + RSI 50-70 (TradingView idea), RSI(14) 30/70, Bollinger(20,2)
    closes = [b[2] for b in bars]
    def ema(x, p):
        k = 2 / (p + 1); out = [x[0]]
        for v in x[1:]:
            out.append(v * k + out[-1] * (1 - k))
        return out
    e9, e21 = ema(closes, 9), ema(closes, 21)
    gains = [max(closes[i] - closes[i - 1], 0) for i in range(1, len(closes))]
    losses = [max(closes[i - 1] - closes[i], 0) for i in range(1, len(closes))]
    rsi = [50.0] * len(closes)
    if len(gains) > 14:
        ag = sum(gains[:14]) / 14; al = sum(losses[:14]) / 14
        for i in range(15, len(closes)):
            ag = (ag * 13 + gains[i - 1]) / 14; al = (al * 13 + losses[i - 1]) / 14
            rsi[i] = 100 - 100 / (1 + ag / al) if al else 100
    for k in range(21, len(bars)):
        e = bars[k][0]
        up = e9[k] > e21[k] and e9[k - 1] <= e21[k - 1]; dn = e9[k] < e21[k] and e9[k - 1] >= e21[k - 1]
        if up or dn:
            S.append((e, 1 if up else -1, "ema9_21"))
        if up and 50 <= rsi[k] <= 70:
            S.append((e, 1, "ema+rsi"))
        if dn and 30 <= rsi[k] <= 50:
            S.append((e, -1, "ema+rsi"))
        if rsi[k] < 30 <= rsi[k - 1]:
            S.append((e, 1, "rsi30_70"))
        if rsi[k] > 70 >= rsi[k - 1]:
            S.append((e, -1, "rsi30_70"))
        w = closes[k - 19:k + 1]; m = sum(w) / 20; sd = math.sqrt(sum((v - m) ** 2 for v in w) / 20)
        if sd and closes[k] < m - 2 * sd and closes[k - 1] >= m - 2 * sd:
            S.append((e, 1, "bollinger"))
        if sd and closes[k] > m + 2 * sd and closes[k - 1] <= m + 2 * sd:
            S.append((e, -1, "bollinger"))
    rnd = random.Random(7)
    for j in range(n):
        t = datetime.datetime.fromtimestamp(ts[j], CT)
        if t.hour == 8 and t.minute == 45 and j >= 15 and ts[j] - ts[j - 15] == 900:
            mv = c[j - 1] - o[j - 15]
            if mv:
                S.append((j, 1 if mv > 0 else -1, "usopen"))
        if t.minute == 0 and t.hour % 2 == 0:
            S.append((j, rnd.choice((1, -1)), "random"))
            S.append((j, 1, "always"))
            S.append((j, -1, "always"))
    return S


def trade(ts, o, h, l, c, e, side, tp, sl, mx, L):
    """return per $1 margin, liquidated?, minutes held"""
    if e >= len(ts):
        return None
    p0 = o[e]
    liq = 1.0 / L - MM
    stop = min(sl, liq) if liq > 0 else 0
    for j in range(e, min(e + mx, len(ts))):
        if ts[j] - ts[e] > mx * 60:
            break
        adverse = (p0 - l[j]) / p0 if side > 0 else (h[j] - p0) / p0
        favor = (h[j] - p0) / p0 if side > 0 else (p0 - l[j]) / p0
        held = (ts[j] - ts[e]) / 60 + 1
        if adverse >= stop:                                   # stop or liquidation first (conservative)
            if liq <= sl:
                return -1.0, True, held
            mv = -sl
            break
        if favor >= tp:
            mv = tp
            break
    else:
        j = min(e + mx, len(ts)) - 1
        held = (ts[j] - ts[e]) / 60 + 1
        mv = side * (c[j] - p0) / p0
    fees = 2 * FEE * L + FUND_8H * L * held / 480
    return max(L * mv - fees, -1.0), False, held


def stats(x):
    n = len(x)
    if n < 2:
        return n, 0, 0, 0
    m = sum(x) / n
    sd = math.sqrt(sum((v - m) ** 2 for v in x) / (n - 1))
    return n, m, sd, (m / (sd / math.sqrt(n)) if sd else 0)


def run():
    out = []
    for coin in COINS:
        if not os.path.exists(path(coin)):
            print("no data -- run: python lev_backtest.py fetch"); return
        ts, o, h, l, c = load(coin)
        S = signals(ts, o, h, l, c)
        mid = ts[len(ts) // 2]
        print("%s: %d candles, %.0f days, %d signals" % (coin, len(ts), (ts[-1] - ts[0]) / 86400, len(S)))
        rules = ("reversal3", "reversal4", "breakout60", "usopen", "ema9_21", "ema+rsi", "rsi30_70", "bollinger", "always", "random")
        for rule0, sd_ in [(r, 0) for r in rules if r != "always"] + [(r, s) for r in rules if r != "random" for s in (1, -1)]:
            rule = rule0 + ("" if not sd_ else "_LONG" if sd_ > 0 else "_SHORT")
            sub = [s for s in S if s[2] == rule0 and (not sd_ or s[1] == sd_)]
            for tp, sl, mx in EXITS:
                for L in LEVS:
                    R = []
                    for e, side, _ in sub:
                        t = trade(ts, o, h, l, c, e, side, tp, sl, mx, L)
                        if t:
                            R.append((t[0], t[1], ts[e] < mid))
                    if not R:
                        continue
                    x = [r[0] for r in R]
                    n, m, sd, tt = stats(x)
                    a = [r[0] for r in R if r[2]]; b = [r[0] for r in R if not r[2]]
                    run_, worst = 0, 0
                    for v in x:
                        run_ = run_ + 1 if v < 0 else 0; worst = max(worst, run_)
                    out.append(dict(coin=coin[:3], rule=rule, exit="TP%.1f/SL%.1f/%dm" % (100 * tp, 100 * sl, mx), L=L, n=n,
                                    win=sum(v > 0 for v in x) / n, roi=m, t=tt, liq=sum(r[1] for r in R) / n,
                                    h1=sum(a) / len(a) if a else 0, h2=sum(b) / len(b) if b else 0, streak=worst))
    hdr = "%-4s %-10s %-17s %4s %5s %6s %8s %6s %6s %8s %8s %5s" % ("coin", "rule", "exit", "lev", "n", "win%", "roi/$1", "t", "liq%", "1st-half", "2nd-half", "Lrun")
    print("\n=== every rule x exit: roi per $1 of margin at each leverage (t and win% at 1x) ===")
    print("%-4s %-17s %-17s %5s %6s %6s " % ("coin", "rule", "exit", "n", "win1x", "t1x") + " ".join("%7s" % ("%dx" % L) for L in LEVS) + "  liq@100x")
    key = {}
    for r in out:
        key.setdefault((r["coin"], r["rule"], r["exit"]), {})[r["L"]] = r
    for (cn, ru, ex), d in key.items():
        a = d[1]
        print("%-4s %-17s %-17s %5d %5.1f%% %+6.2f " % (cn, ru, ex, a["n"], 100 * a["win"], a["t"]) + " ".join("%+7.3f" % d[L]["roi"] for L in LEVS) + "  %5.1f%%" % (100 * d[100]["liq"]))
    good = [r for r in out if r["roi"] > 0 and r["t"] >= 2 and r["h1"] > 0 and r["h2"] > 0 and r["rule"] != "random"]
    print("\n=== PASSES (roi > 0, t >= 2, positive in BOTH halves) ===")
    print(hdr)
    for r in sorted(good, key=lambda r: -r["t"]):
        print("%-4s %-10s %-17s %4d %5d %5.1f%% %+7.3f %+6.2f %5.1f%% %+8.3f %+8.3f %5d" % (r["coin"], r["rule"], r["exit"], r["L"], r["n"], 100 * r["win"], r["roi"], r["t"], 100 * r["liq"], r["h1"], r["h2"], r["streak"]))
    if not good:
        print("   none")
    tested = len([r for r in out if r["rule"] != "random"])
    print("\n%d rule/exit/leverage combos tested -- at t>=2 about %.0f would pass by luck alone" % (tested, tested * 0.023))


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["fetch"]:
        fetch(int(a[1]) if len(a) > 1 else 90)
    else:
        run()
