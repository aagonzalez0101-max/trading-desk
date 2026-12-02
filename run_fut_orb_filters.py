"""F-2: hourly ORB proxy (futures_orb_2y.py rules) traded only on days that pass a filter known at entry (pre-declared in sweep_log)."""
import datetime, statistics, requests
from zoneinfo import ZoneInfo
from core.backtest import report, tstat
ET = ZoneInfo("America/New_York")


def days(sym):
    j = requests.get("https://query1.finance.yahoo.com/v8/finance/chart/" + sym, params={"interval": "1h", "range": "730d"},
                     headers={"User-Agent": "Mozilla/5.0"}, timeout=30).json()["chart"]["result"][0]
    q = j["indicators"]["quote"][0]; D = {}
    for i, t in enumerate(j["timestamp"]):
        d = datetime.datetime.fromtimestamp(t, ET)
        if None in (q["open"][i], q["high"][i], q["low"][i], q["close"][i]) or d.weekday() > 4 or not 9 <= d.hour <= 15:
            continue
        D.setdefault(d.date(), []).append((d.hour, q["open"][i], q["high"][i], q["low"][i], q["close"][i]))
    return {d: v for d, v in sorted(D.items()) if len(v) >= 7 and v[0][0] == 9}


def trades(D, ppt, tick, filt, flip=False, R=2.0):
    cost = 1.5 + 2 * tick * ppt; ds = sorted(D); out = []
    for i, d in enumerate(ds):
        if i < 21:
            continue
        v = D[d]; hi = max(b[2] for b in v[:2]); lo = min(b[3] for b in v[:2]); rng = hi - lo
        prior = [max(b[2] for b in D[x][:2]) - min(b[3] for b in D[x][:2]) for x in ds[i - 20:i]]
        if filt == "narrow" and not rng < statistics.median(prior):
            continue
        if filt == "gap" and not abs(v[0][1] - D[ds[i - 1]][-1][4]) > 0.5 * statistics.mean(prior):
            continue
        side = 0
        for k in range(2, len(v) - 1):
            if v[k][4] > hi: side = 1; break
            if v[k][4] < lo: side = -1; break
        if not side:
            continue
        if flip:
            side = -side
        e = v[k + 1][1]; stop = (lo if side > 0 else hi) if not flip else e - side * rng; risk = abs(e - stop)
        if risk <= 0:
            continue
        tg = e + side * R * risk; ex = v[-1][4]
        for b in v[k + 1:]:
            if (side > 0 and b[3] <= stop) or (side < 0 and b[2] >= stop): ex = stop; break
            if (side > 0 and b[2] >= tg) or (side < 0 and b[3] <= tg): ex = tg; break
        out.append((d, side * (ex - e) * ppt - cost))
    return out


for sym, ppt, tick in (("MES=F", 5.0, .25), ("MNQ=F", 2.0, .25)):
    D = days(sym)
    for filt in ("narrow", "gap"):
        t = trades(D, ppt, tick, filt)
        report("F-2 %s ORB 2R only on %s days ($ per micro contract)" % (sym, filt.upper()), [x for _, x in t], [d for d, _ in t])
        p = [x for _, x in trades(D, ppt, tick, filt, flip=True)]
        print("  placebo (flipped direction): n=%d $%+.2f/trade t %+.2f\n" % (len(p), sum(p) / max(1, len(p)), tstat(p)))
