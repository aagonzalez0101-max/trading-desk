"""CRYPTO SCALP PAPER ARENA (user 12/3: "cant we trade overnight? or rn? paper") -- BTC + ETH, 1-min bars, 10x, in and out in minutes.
Pre-declared in results/sweep_log.csv (CS-1..CS-3) BEFORE the backtest. Paper only: no keys, no orders. Coinbase public candles.

Each bot: $1,000 paper, 10x ($10,000 notional), one position at a time per coin. Exit: stop -0.2% price (= -2% of the bot, the guard's
max risk), target +0.4%, or 60 minutes. Cost 0.05% taker per side on notional (= 1% of the bot per round trip at 10x).
  CS-1 rev3_5m : three 5-min candles in a row the same direction -> fade at the next 5-min open
  CS-2 brk60   : 1-min close breaks the prior 60-min high (low) -> follow, long (short) at the next open
  CS-3 flush   : a 1-min candle whose range is >= 4x the average range of the prior 60 -> fade it at the next open
                 (forced liquidations overshoot -- the one forced-flow idea in this set)
Signals use only bars that have closed; the entry is the NEXT bar's open, so the paper fills are ones a bot could get.
    python -m strategies.crypto_scalp backtest      # 90 days of history in data/coinbase_1m_*.csv
    python -m strategies.crypto_scalp paper         # grade every finished minute since the last run (GitHub runs this in a loop)
    python -m strategies.crypto_scalp paper --loop 330 --every 300
    python -m strategies.crypto_scalp status
"""
import datetime, json, os, sys, time
import numpy as np, requests

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG = os.path.join(HERE, "results", "crypto_scalp.jsonl")
STATE = os.path.join(HERE, "results", "crypto_scalp_state.json")
COINS = ("BTC", "ETH"); RULES = ("rev3_5m", "brk60", "flush")
LEV, BANK, FEE, SL, TP, MAXMIN = 10, 1000.0, 0.0005, 0.002, 0.004, 60
START = int(datetime.datetime(2026, 12, 3, 6, 0, tzinfo=datetime.timezone.utc).timestamp())   # paper starts 12/3 00:00 CT


def signal(rule, ts, o, h, l, c, i):
    """+1 long / -1 short / 0, using bars <= i only (bar i has closed)."""
    if rule == "rev3_5m":
        if (ts[i] + 60) % 300 or i < 15:                 # act only when a 5-min candle has just closed
            return 0
        d = [np.sign(c[i - 5 * k] - o[i - 5 * k - 4]) for k in range(3)]
        return int(-d[0]) if d[0] != 0 and d[0] == d[1] == d[2] else 0
    if rule == "brk60":
        if i < 61:
            return 0
        hi, lo = h[i - 60:i].max(), l[i - 60:i].min()
        return 1 if c[i] > hi else (-1 if c[i] < lo else 0)
    if rule == "flush":
        if i < 61:
            return 0
        avg = (h[i - 60:i] - l[i - 60:i]).mean()
        if avg <= 0 or (h[i] - l[i]) < 4 * avg:
            return 0
        return -int(np.sign(c[i] - o[i]))
    return 0


def simulate(rule, ts, o, h, l, c, start):
    """Sequential trades whose entry bar is after `start`. Returns (closed trades, entry ts of a still-open trade or None)."""
    out, i, n = [], 0, len(ts)
    while i < n - 1:
        if ts[i + 1] <= start:
            i += 1; continue
        s = signal(rule, ts, o, h, l, c, i)
        if not s:
            i += 1; continue
        e = i + 1; p0 = o[e]; how = None
        for j in range(e, min(e + MAXMIN, n)):
            if ts[j] - ts[e] >= MAXMIN * 60:
                break
            adv = (p0 - l[j]) / p0 if s > 0 else (h[j] - p0) / p0
            fav = (h[j] - p0) / p0 if s > 0 else (p0 - l[j]) / p0
            if adv >= SL:
                mv, how = -SL, "stop"; break          # stop checked first inside a bar (conservative)
            if fav >= TP:
                mv, how = TP, "target"; break
        else:
            j = min(e + MAXMIN, n) - 1
        if how is None:
            if ts[j] - ts[e] < (MAXMIN - 1) * 60 and j == n - 1:
                return out, int(ts[e])                # not finished yet: leave it for the next run
            mv, how = s * (c[j] - p0) / p0, "time"
        net = LEV * (mv - 2 * FEE)
        out.append(dict(rule=rule, entry_ts=int(ts[e]), exit_ts=int(ts[j]), side="long" if s > 0 else "short", entry=float(p0),
                        how=how, move_pct=round(100 * mv, 4), net_pct=round(100 * net, 3), pnl=round(BANK * net, 2)))
        i = j + 1
    return out, None


def load_csv(coin):
    a = np.loadtxt(os.path.join(HERE, "data", f"coinbase_1m_{coin}.csv"), delimiter=",")
    a = a[np.argsort(a[:, 0])]
    return a[:, 0], a[:, 1], a[:, 2], a[:, 3], a[:, 4]


def fetch(coin, t0, t1):
    rows = {}
    t = t0
    while t < t1:
        t2 = min(t + 300 * 60, t1)
        for k in range(4):
            try:
                r = requests.get(f"https://api.exchange.coinbase.com/products/{coin}-USD/candles",
                                 params={"granularity": 60, "start": datetime.datetime.fromtimestamp(t, datetime.timezone.utc).isoformat(),
                                         "end": datetime.datetime.fromtimestamp(t2, datetime.timezone.utc).isoformat()},
                                 headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
                if r.status_code == 429:
                    time.sleep(2 + 2 * k); continue
                for x in r.json() if isinstance(r.json(), list) else []:
                    rows[int(x[0])] = (x[3], x[2], x[1], x[4])      # open, high, low, close
                break
            except (requests.RequestException, ValueError):
                time.sleep(2 + 2 * k)
        t = t2; time.sleep(0.2)
    k = sorted(rows)
    A = np.array([[t] + list(rows[t]) for t in k], dtype=float) if k else np.zeros((0, 5))
    return A[:, 0], A[:, 1], A[:, 2], A[:, 3], A[:, 4]


def backtest():
    from core.backtest import report, tstat
    for coin in COINS:
        ts, o, h, l, c = load_csv(coin)
        print(f"\n{coin}: {len(ts):,} bars {datetime.datetime.utcfromtimestamp(ts[0]).date()} .. {datetime.datetime.utcfromtimestamp(ts[-1]).date()}")
        for rule in RULES:
            tr, _ = simulate(rule, ts, o, h, l, c, 0)
            v = [t["net_pct"] for t in tr]
            if not v:
                print("  ", rule, "no trades"); continue
            report(f"  {coin} {rule} (% of the bot per trade, 10x, after fees)", v, [t["entry_ts"] // 86400 for t in tr], unit="%")
            gross = [LEV * t["move_pct"] for t in tr]
            print("     trades/day %.1f | before fees avg %+.3f%% | $ on $1,000 over the 90 days: %+.0f | longs %d shorts %d" % (
                len(v) / ((ts[-1] - ts[0]) / 86400), np.mean(gross), sum(t["pnl"] for t in tr), sum(t["side"] == "long" for t in tr),
                sum(t["side"] == "short" for t in tr)))


def paper_once():
    st = json.load(open(STATE)) if os.path.exists(STATE) else {}
    now = int(time.time()) // 60 * 60 - 120                       # last fully closed minute, with a margin
    new = 0
    for coin in COINS:
        starts = {r: st.get(f"{coin}:{r}", START) for r in RULES}
        t0 = min(starts.values()) - 3 * 3600
        ts, o, h, l, c = fetch(coin, t0, now)
        if len(ts) < 100:
            print(coin, "no candles"); continue
        for rule in RULES:
            tr, open_entry = simulate(rule, ts, o, h, l, c, starts[rule])
            with open(LOG, "a") as f:
                for t in tr:
                    t["coin"] = coin; t["mode"] = "PAPER"; t["tag"] = "STRATEGY"
                    f.write(json.dumps(t) + "\n"); new += 1
            nxt = (open_entry - 60) if open_entry else (tr[-1]["exit_ts"] if tr and tr[-1]["exit_ts"] > ts[-1] - 120 else int(ts[-1]) - 60)
            if tr:
                nxt = max(nxt, tr[-1]["exit_ts"]) if not open_entry else open_entry - 60
            st[f"{coin}:{rule}"] = int(max(nxt, starts[rule]))
    json.dump(st, open(STATE, "w"), indent=1)
    print(datetime.datetime.now().strftime("%H:%M:%S"), "new paper trades:", new)
    return new


def status():
    rows = [json.loads(x) for x in open(LOG)] if os.path.exists(LOG) else []
    print("CRYPTO SCALP PAPER (10x, $1,000 per bot, since 12/3 00:00 CT): %d trades" % len(rows))
    for coin in COINS:
        for rule in RULES:
            v = [r for r in rows if r["coin"] == coin and r["rule"] == rule]
            if v:
                w = sum(r["pnl"] > 0 for r in v)
                print("  %-4s %-8s n=%4d  won %3d  P&L $%+8.2f  avg $%+.2f" % (coin, rule, len(v), w, sum(r["pnl"] for r in v), np.mean([r["pnl"] for r in v])))
    print("  total P&L $%+.2f" % sum(r["pnl"] for r in rows))


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a or a[0] == "status":
        status()
    elif a[0] == "backtest":
        backtest()
    elif a[0] == "paper":
        if "--loop" in a:
            mins, every = float(a[a.index("--loop") + 1]), int(a[a.index("--every") + 1]) if "--every" in a else 300
            end = time.time() + 60 * mins
            while time.time() < end:
                try:
                    paper_once()
                except Exception as e:                     # one bad fetch never kills the run
                    print("error:", e)
                time.sleep(every)
        else:
            paper_once()
        status()
