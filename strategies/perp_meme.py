"""MEME PERPS LONG/SHORT (user 12/4: "for coins can we buy the lower?" -> short the big meme coins on Hyperliquid perps).
PAPER ONLY: Hyperliquid's public info API (free, no key, no wallet). 30 meme perps. Pre-declared in results/sweep_log.csv (PF-1/PF-2).
  PF-1 fade_short : coin up >= 4% over the last 5 min -> SHORT.  take profit at -3% price, stop at +3%, max 15 min
  PF-2 pump_long  : same trigger -> LONG (the DEX pump lines win; does it carry to big memes?). +3% / -3% / 15 min
Cost 0.075% per side (0.045% taker fee + slippage), 1x (results are % of the position; 3x = 3 times the %, fees too).
Live paper fills use Hyperliquid's own impact prices (what a real order of size would get), exits at the observed price.
    python -m strategies.perp_meme backtest            # last ~3.5 days of 1-min candles (Hyperliquid keeps 5,000 bars)
    python -m strategies.perp_meme run --minutes 290   # paper loop (GitHub overnight)
    python -m strategies.perp_meme status
"""
import json, os, sys, time
import numpy as np, requests

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG = os.path.join(HERE, "results", "perp_meme.jsonl")
URL = "https://api.hyperliquid.xyz/info"
COINS = ["kPEPE", "kBONK", "WIF", "POPCAT", "FARTCOIN", "PENGU", "MEW", "kSHIB", "DOGE", "TRUMP", "BRETT", "MOODENG", "PNUT", "GOAT",
         "SPX", "kFLOKI", "TURBO", "kNEIRO", "PUMP", "AIXBT", "CHILLGUY", "BOME", "MELANIA", "ZEREBRO", "GRIFFAIN", "VINE", "YZY",
         "USELESS", "kLUNC"]
TRIG, TP, SL, MAXS, COST = 0.04, 0.03, 0.03, 900, 0.00075
RULES = {"fade_short": -1, "pump_long": 1}


def post(body):
    for k in range(3):
        try:
            return requests.post(URL, json=body, timeout=20).json()
        except (requests.RequestException, ValueError):
            time.sleep(2 + 2 * k)
    return None


def sim(side, o, h, l, c, i):
    """Enter at bar i's open, walk bars; stop checked before target inside a bar. Returns (move, how, exit bar)."""
    p0 = o[i]
    for j in range(i, min(i + MAXS // 60, len(o))):
        adv = (h[j] - p0) / p0 if side < 0 else (p0 - l[j]) / p0
        fav = (p0 - l[j]) / p0 if side < 0 else (h[j] - p0) / p0
        if adv >= SL:
            return -SL, "stop", j
        if fav >= TP:
            return TP, "target", j
    j = min(i + MAXS // 60, len(o)) - 1
    return side * (c[j] - p0) / p0, "time", j


def backtest():
    from core.backtest import report
    end = int(time.time() * 1000)
    res = {r: [] for r in RULES}; days = {r: [] for r in RULES}
    for coin in COINS:
        b = post({"type": "candleSnapshot", "req": {"coin": coin, "interval": "1m", "startTime": end - 5000 * 60000, "endTime": end}}) or []
        if len(b) < 500:
            continue
        o, h, l, c = (np.array([float(x[k]) for x in b]) for k in ("o", "h", "l", "c"))
        t = np.array([x["t"] for x in b])
        for rule, side in RULES.items():
            i = 5
            while i < len(o) - 1:
                if c[i] / c[i - 5] - 1 >= TRIG:
                    mv, how, j = sim(side, o, h, l, c, i + 1)
                    res[rule].append(100 * (mv - 2 * COST)); days[rule].append(int(t[i + 1] // 86400000))
                    i = j + 1
                else:
                    i += 1
        time.sleep(0.3)
    for rule in RULES:
        if res[rule]:
            report("%s (%% per trade at 1x, after 0.15%% round-trip cost)" % rule, res[rule], days[rule], unit="%")


def run(minutes):
    hist, opn, cool = {}, {}, {}
    end = time.time() + 60 * minutes
    while time.time() < end or (opn and time.time() < end + MAXS + 60):
        t0 = time.time()
        try:
            r = post({"type": "metaAndAssetCtxs"})
            names = [u["name"] for u in r[0]["universe"]]
            q = {}
            for coin in COINS:
                if coin in names:
                    a = r[1][names.index(coin)]
                    if a.get("midPx") and a.get("impactPxs"):
                        q[coin] = (float(a["midPx"]), float(a["impactPxs"][0]), float(a["impactPxs"][1]))
            for coin, (mid, bid, ask) in q.items():
                hs = hist.setdefault(coin, []); hs.append((t0, mid))
                while hs and t0 - hs[0][0] > 600:
                    hs.pop(0)
            for key, p in list(opn.items()):                      # exits: close at the side we'd hit (buy back at ask / sell at bid)
                rule, coin = key
                if coin not in q:
                    continue
                mid, bid, ask = q[coin]; px = ask if p["side"] < 0 else bid
                mv = p["side"] * (px - p["entry"]) / p["entry"]
                how = "stop" if mv <= -SL else "target" if mv >= TP else "time" if t0 - p["ts"] >= MAXS else None
                if how:
                    row = dict(rule=rule, coin=coin, side=p["side"], entry_ts=p["ts"], exit_ts=int(t0), entry=p["entry"], exit=px, how=how,
                               net_pct=round(100 * (mv - 2 * COST), 3), mode="PAPER", tag="STRATEGY")
                    open(LOG, "a").write(json.dumps(row) + "\n")
                    del opn[key]; cool[key] = t0 + 60
                    print(time.strftime("%H:%M:%S"), "EXIT ", rule, coin, how, "%+.2f%%" % row["net_pct"], flush=True)
            if time.time() < end:
                for coin, (mid, bid, ask) in q.items():
                    old = [x for ts, x in hist[coin] if 290 <= t0 - ts <= 320]
                    if not old or mid / old[0] - 1 < TRIG:
                        continue
                    for rule, side in RULES.items():
                        key = (rule, coin)
                        if key in opn or cool.get(key, 0) > t0:
                            continue
                        opn[key] = dict(ts=int(t0), side=side, entry=bid if side < 0 else ask)
                        print(time.strftime("%H:%M:%S"), "ENTRY", rule, coin, "5m %+.1f%%" % (100 * (mid / old[0] - 1)), flush=True)
        except Exception as e:
            print("error:", e, flush=True)
        time.sleep(max(0.0, 5 - (time.time() - t0)))


def status():
    rows = [json.loads(x) for x in open(LOG)] if os.path.exists(LOG) else []
    print("MEME PERPS PAPER (1x, %% of position after costs): %d trades" % len(rows))
    for rule in RULES:
        v = [r["net_pct"] for r in rows if r["rule"] == rule]
        if v:
            t = np.mean(v) / (np.std(v, ddof=1) / len(v) ** 0.5) if len(v) > 1 and np.std(v) > 0 else 0
            print("  %-10s n=%4d  won %3d  avg %+.3f%%/trade  t %+.2f  (at 3x: %+.2f%%/trade)" % (rule, len(v), sum(x > 0 for x in v), np.mean(v), t, 3 * np.mean(v)))


if __name__ == "__main__":
    a = sys.argv[1:]
    if a and a[0] == "backtest":
        backtest()
    elif a and a[0] == "run":
        run(float(a[a.index("--minutes") + 1]) if "--minutes" in a else 290)
        status()
    else:
        status()
