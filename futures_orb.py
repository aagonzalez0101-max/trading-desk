"""FUTURES OPENING-RANGE BACKTEST (12/1). History only, no orders.

Instruments (Yahoo free data): MES=F micro S&P ($5/pt), MNQ=F micro Nasdaq ($2/pt).
Costs per round trip per micro contract: commission+exchange ~$1.50 + 1 tick slippage each way.

Rules (one trade a day, New York cash open 9:30 ET):
  ORB15 / ORB30 : first 5-min CLOSE beyond the 9:30-9:45 (9:30-10:00) range -> enter next bar open in that direction.
                  stop = other side of the range; target 1R / 2R; else exit 15:55 ET.   (Crabel; Fabio Valentini video)
  CANDLE930     : range = first 5-min candle. First close beyond it, then wait for price to RETEST the level by 11:00 ET,
                  enter at the level, stop = far end of the breakout candle, target 2R.   (Scarface Trades video)
  FADE15        : the opposite of ORB15 (control).    RANDOM : coin flip at 9:45 with ORB15 stop/target (control).
Same-bar stop and target -> counts the STOP.
Usage: python futures_orb.py            (5-min, last 60 days)
"""
import requests, datetime, math, random
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
SPEC = {"MES=F": (5.0, 0.25), "MNQ=F": (2.0, 0.25)}      # $ per point, tick
COMM = 1.50


def bars(sym, interval="5m", rng="60d"):
    j = requests.get("https://query1.finance.yahoo.com/v8/finance/chart/" + sym, params={"interval": interval, "range": rng},
                     headers={"User-Agent": "Mozilla/5.0"}, timeout=30).json()["chart"]["result"][0]
    q = j["indicators"]["quote"][0]
    out = []
    for i, t in enumerate(j["timestamp"]):
        if None in (q["open"][i], q["high"][i], q["low"][i], q["close"][i]):
            continue
        out.append((datetime.datetime.fromtimestamp(t, ET), q["open"][i], q["high"][i], q["low"][i], q["close"][i]))
    return out


def days(B):
    D = {}
    for b in B:
        if datetime.time(9, 30) <= b[0].time() < datetime.time(16, 0) and b[0].weekday() < 5:
            D.setdefault(b[0].date(), []).append(b)
    return {d: v for d, v in D.items() if len(v) >= 70}


def walk(day, k, side, entry, stop, tgt):
    """from bar k on: returns exit price"""
    for b in day[k:]:
        if b[0].time() >= datetime.time(15, 55):
            return b[1]
        hit_stop = b[3] <= stop if side > 0 else b[2] >= stop
        hit_tgt = b[2] >= tgt if side > 0 else b[3] <= tgt
        if hit_stop:
            return stop
        if hit_tgt:
            return tgt
    return day[-1][4]


def orb(day, nbars, R, fade=False, rnd=None):
    hi = max(b[2] for b in day[:nbars]); lo = min(b[3] for b in day[:nbars])
    if rnd is not None:
        side = rnd.choice((1, -1)); k = nbars
    else:
        side = 0
        for k in range(nbars, len(day) - 1):
            if day[k][4] > hi: side = 1; break
            if day[k][4] < lo: side = -1; break
        if not side:
            return None
        k += 1
        if fade: side = -side
    entry = day[k][1]
    stop = lo if side > 0 else hi
    if fade:
        stop = entry - (hi - lo) if side > 0 else entry + (hi - lo)
    risk = abs(entry - stop)
    if risk <= 0:
        return None
    tgt = entry + side * R * risk
    ex = walk(day, k, side, entry, stop, tgt)
    return side * (ex - entry), risk


def candle930(day, R=2.0):
    hi, lo = day[0][2], day[0][3]
    side = 0
    for k in range(1, len(day)):
        if day[k][4] > hi: side = 1; break
        if day[k][4] < lo: side = -1; break
    if not side:
        return None
    brk = day[k]
    level = hi if side > 0 else lo
    stop = brk[3] if side > 0 else brk[2]
    if (side > 0 and stop >= level) or (side < 0 and stop <= level):
        stop = lo if side > 0 else hi
    for j in range(k + 1, len(day)):
        if day[j][0].time() > datetime.time(11, 0):
            return None
        touched = day[j][3] <= level if side > 0 else day[j][2] >= level
        if touched:
            risk = abs(level - stop)
            if risk <= 0:
                return None
            tgt = level + side * R * risk
            # same bar: did it also hit the stop?
            if (side > 0 and day[j][3] <= stop) or (side < 0 and day[j][2] >= stop):
                return -risk, risk
            ex = walk(day, j + 1, side, level, stop, tgt)
            return side * (ex - level), risk
    return None


def summarize(label, res, ppt, tick):
    res = [r for r in res if r]
    if len(res) < 5:
        print("%-22s n=%d" % (label, len(res))); return
    cost = COMM + 2 * tick * ppt
    usd = [p * ppt - cost for p, _ in res]
    rr = [(p * ppt - cost) / (rk * ppt) for p, rk in res]          # result in R (multiples of risk)
    n = len(usd); m = sum(usd) / n; sd = math.sqrt(sum((x - m) ** 2 for x in usd) / (n - 1))
    w = sum(x > 0 for x in usd)
    gw = sum(x for x in usd if x > 0); gl = -sum(x for x in usd if x < 0)
    half = n // 2
    print("%-22s n=%3d  win %5.1f%%  $/trade %+7.2f  avg R %+5.2f  PF %4.2f  t %+5.2f  1st half %+7.2f  2nd half %+7.2f  avg risk $%.0f"
          % (label, n, 100 * w / n, m, sum(rr) / n, gw / gl if gl else 99, m / (sd / math.sqrt(n)) if sd else 0,
             sum(usd[:half]) / half, sum(usd[half:]) / (n - half), sum(rk for _, rk in res) / n * ppt))


if __name__ == "__main__":
    for sym, (ppt, tick) in SPEC.items():
        D = days(bars(sym))
        ks = sorted(D)
        print("\n%s  %d sessions  %s -> %s   (results per 1 micro contract, after ~$%.2f costs)" % (sym, len(ks), ks[0], ks[-1], COMM + 2 * tick * ppt))
        rnd = random.Random(1)
        for R in (1.0, 2.0, 99.0):
            tag = "close" if R > 50 else "%gR" % R
            summarize("ORB15 tgt %s" % tag, [orb(D[d], 3, R) for d in ks], ppt, tick)
            summarize("ORB30 tgt %s" % tag, [orb(D[d], 6, R) for d in ks], ppt, tick)
        summarize("CANDLE930 tgt 2R", [candle930(D[d], 2.0) for d in ks], ppt, tick)
        summarize("CANDLE930 tgt 1R", [candle930(D[d], 1.0) for d in ks], ppt, tick)
        summarize("FADE15 tgt 1R (ctrl)", [orb(D[d], 3, 1.0, fade=True) for d in ks], ppt, tick)
        summarize("RANDOM tgt 1R (ctrl)", [orb(D[d], 3, 1.0, rnd=rnd) for d in ks], ppt, tick)
