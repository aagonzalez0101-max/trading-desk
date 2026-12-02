"""KALSHI BTC PAPER TRADER (12/1, user: "paper it for the next few hours ... so i can get a grasp of trading").
PAPER ONLY -- no orders, no key used. Public Kalshi + Coinbase data.

Every 5 min until STOP (default 09:00 CT):
  - spot = Coinbase BTC-USD; vol = realized stdev of 1-min log returns over the last 60 min
  - KXBTCD (hourly 'BTC >= strike at the top of the hour'): fair = P(spot_T >= K) under a lognormal, driftless
  - KXBTC15M ('BTC up in next 15 mins' vs target): fair = same model vs the target price
  - paper BUY the side whose ask is >= EDGE below our fair (after Kalshi taker fee), 1 contract, at the ask
  - grade every open trade once Kalshi posts the market result
Log: results/kalshi_btc_paper.jsonl     Summary: python run_kalshi_btc_paper.py report
Known model limits: settles on CF Benchmarks BRTI (60-s average), we price off Coinbase spot; fat tails not modelled.
"""
import sys, json, math, time, datetime, os, requests
from zoneinfo import ZoneInfo

CT = ZoneInfo("America/Chicago")
K = "https://api.elections.kalshi.com/trade-api/v2"
LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results", "kalshi_btc_paper.jsonl")
EDGE, MIN_MIN, MAX_MIN = 0.05, 4, 55          # min edge (after fee); only markets closing 4-55 min out
H = {"User-Agent": "Mozilla/5.0"}


def ncdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def fee(p):
    return math.ceil(0.07 * p * (1 - p) * 100) / 100


def spot_and_vol():
    s = float(requests.get("https://api.exchange.coinbase.com/products/BTC-USD/ticker", headers=H, timeout=20).json()["price"])
    c = requests.get("https://api.exchange.coinbase.com/products/BTC-USD/candles", params={"granularity": 60}, headers=H, timeout=20).json()
    closes = [x[4] for x in sorted(c[:61])]
    r = [math.log(b / a) for a, b in zip(closes, closes[1:])]
    m = sum(r) / len(r)
    sd = math.sqrt(sum((x - m) ** 2 for x in r) / (len(r) - 1))
    return s, max(sd, 1e-5)                   # per-minute stdev


def p_above(s, k, sd_min, mins):
    if mins <= 0:
        return 1.0 if s >= k else 0.0
    z = math.log(k / s) / (sd_min * math.sqrt(mins))
    return 1 - ncdf(z)


def markets(series):
    return requests.get(K + "/markets", params={"series_ticker": series, "status": "open", "limit": 500}, timeout=30).json().get("markets", [])


def rows():
    return [json.loads(l) for l in open(LOG, encoding="utf-8")] if os.path.exists(LOG) else []


def write(R):
    open(LOG, "w", encoding="utf-8").write("".join(json.dumps(r) + "\n" for r in R))


def scan():
    now = datetime.datetime.now(datetime.timezone.utc)
    s, sd = spot_and_vol()
    R = rows(); held = {r["ticker"] for r in R}
    new = []
    for series in ("KXBTCD", "KXBTC15M"):
        for m in markets(series):
            close = datetime.datetime.fromisoformat(m["close_time"].replace("Z", "+00:00"))
            mins = (close - now).total_seconds() / 60
            if not (MIN_MIN <= mins <= MAX_MIN) or m["ticker"] in held:
                continue
            if series == "KXBTCD":
                k = m.get("floor_strike")
            else:
                k = m.get("floor_strike") or m.get("cap_strike")
            if not k:
                continue
            fy = p_above(s, float(k), sd, mins)
            for side, ask, fair in (("yes", m.get("yes_ask_dollars"), fy), ("no", m.get("no_ask_dollars"), 1 - fy)):
                ask = float(ask or 0)
                if not (0.03 <= ask <= 0.97):
                    continue
                e = fair - ask - fee(ask)
                if e >= EDGE:
                    new.append(dict(ts=now.astimezone(CT).isoformat(timespec="seconds"), series=series, ticker=m["ticker"], title=m.get("title"),
                                    strike=float(k), side=side, price=ask, fee=fee(ask), fair=round(fair, 3), edge=round(e, 3),
                                    spot=s, vol_min=round(sd, 6), mins_left=round(mins, 1), close=m["close_time"], result=None, net=None))
                    break
    R += new; write(R)
    print("%s spot %.0f vol/min %.4f%%  new paper trades %d" % (now.astimezone(CT).strftime("%H:%M"), s, 100 * sd, len(new)))
    for t in new:
        print("   BUY %s %s @%.2f fair %.2f edge +%.2f  (%s, %.0f min)" % (t["side"].upper(), t["ticker"], t["price"], t["fair"], t["edge"], t["title"][:50], t["mins_left"]))


def grade():
    R = rows(); n = 0
    for r in R:
        if r["result"] is None and datetime.datetime.fromisoformat(r["close"].replace("Z", "+00:00")) < datetime.datetime.now(datetime.timezone.utc):
            m = requests.get(K + "/markets/" + r["ticker"], timeout=30).json().get("market", {})
            res = m.get("result")
            if res in ("yes", "no"):
                win = res == r["side"]
                r["result"] = "W" if win else "L"; r["net"] = round((1 if win else 0) - r["price"] - r["fee"], 2); n += 1
    write(R)
    return n


def report():
    R = [r for r in rows() if r["result"]]
    if not R:
        print("no graded trades yet"); return
    for label, sub in (("ALL", R), ("hourly KXBTCD", [r for r in R if r["series"] == "KXBTCD"]), ("15-min KXBTC15M", [r for r in R if r["series"] == "KXBTC15M"])):
        if not sub:
            continue
        w = sum(r["result"] == "W" for r in sub); net = sum(r["net"] for r in sub); cost = sum(r["price"] + r["fee"] for r in sub)
        exp = sum(r["fair"] for r in sub)
        print("%-16s %3d-%-3d  net $%+.2f on $%.2f risked (%+.1f%%)   wins expected by our fair: %.1f" % (label, w, len(sub) - w, net, cost, 100 * net / cost, exp))
    pend = len([r for r in rows() if not r["result"]])
    print("open: %d" % pend)


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["report"]:
        grade(); report(); sys.exit()
    stop_h = int(a[0]) if a else 9
    while datetime.datetime.now(CT).hour != stop_h:
        try:
            scan(); grade()
        except Exception as e:
            print("error:", e)
        sys.stdout.flush()
        time.sleep(300)
    time.sleep(3700)                          # let the last trades close, then grade
    grade(); report()
