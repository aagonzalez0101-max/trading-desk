"""2-year check of the opening-range idea on hourly ES/NQ futures (Yahoo free hourly bars are on the hour, so the 'range' is
9:00-11:00 ET -- 30 min of pre-market + first 90 min of cash). Long/short on the first hourly CLOSE beyond the range after 11:00,
stop = other side of the range, exit at target (1R/2R) or the 15:00-16:00 bar close. Per 1 micro contract after costs."""
import requests, datetime, math
from zoneinfo import ZoneInfo
ET = ZoneInfo("America/New_York")
for sym, ppt, tick in (("MES=F", 5.0, .25), ("MNQ=F", 2.0, .25)):
    j = requests.get("https://query1.finance.yahoo.com/v8/finance/chart/" + sym, params={"interval": "1h", "range": "730d"}, headers={"User-Agent": "Mozilla/5.0"}, timeout=30).json()["chart"]["result"][0]
    q = j["indicators"]["quote"][0]; D = {}
    for i, t in enumerate(j["timestamp"]):
        d = datetime.datetime.fromtimestamp(t, ET)
        if None in (q["open"][i], q["high"][i], q["low"][i], q["close"][i]) or d.weekday() > 4 or not 9 <= d.hour <= 15: continue
        D.setdefault(d.date(), []).append((d.hour, q["open"][i], q["high"][i], q["low"][i], q["close"][i]))
    cost = 1.5 + 2 * tick * ppt
    for R in (1.0, 2.0, 99.0):
        for fade in (False, True):
            res = []
            for d, v in sorted(D.items()):
                if len(v) < 7 or v[0][0] != 9: continue
                hi = max(b[2] for b in v[:2]); lo = min(b[3] for b in v[:2]); side = 0
                for k in range(2, len(v) - 1):
                    if v[k][4] > hi: side = 1; break
                    if v[k][4] < lo: side = -1; break
                if not side: continue
                if fade: side = -side
                e = v[k + 1][1]; stop = (lo if side > 0 else hi) if not fade else e - side * (hi - lo); risk = abs(e - stop)
                if risk <= 0: continue
                tg = e + side * R * risk; ex = v[-1][4]
                for b in v[k + 1:]:
                    if (side > 0 and b[3] <= stop) or (side < 0 and b[2] >= stop): ex = stop; break
                    if (side > 0 and b[2] >= tg) or (side < 0 and b[3] <= tg): ex = tg; break
                res.append((d, side * (ex - e) * ppt - cost))
            x = [r for _, r in res]; n = len(x); m = sum(x) / n; sd = math.sqrt(sum((a - m) ** 2 for a in x) / (n - 1))
            yrs = {}
            for d, r in res: yrs.setdefault(d.year, []).append(r)
            print("%s %-6s %-7s n=%3d win %4.1f%% $/trade %+7.2f t %+5.2f | " % (sym, "FADE" if fade else "BREAK", "close" if R > 50 else "%gR" % R, n, 100 * sum(a > 0 for a in x) / n, m, m / (sd / math.sqrt(n)))
                  + "  ".join("%d: %+6.2f (n%d)" % (y, sum(v) / len(v), len(v)) for y, v in sorted(yrs.items())))
