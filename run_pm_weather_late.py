"""PM-16: Kalshi daily-high brackets at 4pm local vs the observed max so far (pre-declared in results/sweep_log.csv).
Observations: Iowa Environmental Mesonet ASOS hourly archive (free). Kalshi: the PM-6 market lists (data/pm_weather/*_mk.json) + 1-min candles
for 15:00-16:00 local.
    python run_pm_weather_late.py fetch
    python run_pm_weather_late.py
"""
import collections, csv, datetime, io, json, os, sys
from concurrent.futures import ThreadPoolExecutor
from zoneinfo import ZoneInfo
import numpy as np
import requests

from core.backtest import report, tstat
from run_pm_sharp_study import get
from run_pm_weather import CITY, bracket, day_of, fee

K = "https://api.elections.kalshi.com/trade-api/v2"
OUT = "data/pm_weather_late"
STN = {"KXHIGHNY": "NYC", "KXHIGHCHI": "MDW", "KXHIGHMIA": "MIA", "KXHIGHAUS": "AUS", "KXHIGHLAX": "LAX", "KXHIGHDEN": "DEN", "KXHIGHPHIL": "PHL"}
SLIP = 0.01


def fetch():
    os.makedirs(os.path.join(OUT, "c"), exist_ok=True)
    for ser, (lat, lon, tz) in CITY.items():
        f = os.path.join(OUT, ser + "_obs.csv")
        if not os.path.exists(f):
            r = requests.get("https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py", params=dict(
                station=STN[ser], data="tmpf", year1=2026, month1=9, day1=1, year2=2026, month2=12, day2=2, tz=tz, format="onlycomma",
                latlon="no", missing="M", direct="no", report_type=[3, 4]), timeout=120)
            open(f, "w").write(r.text)
        ms = json.load(open(os.path.join("data/pm_weather", ser + "_mk.json")))

        def one(m):
            g = os.path.join(OUT, "c", m["ticker"] + ".json")
            if os.path.exists(g):
                return
            D = datetime.datetime.combine(day_of(m["event_ticker"]), datetime.time(16, 0), ZoneInfo(tz)).timestamp()
            try:
                j = get(f"{K}/series/{ser}/markets/{m['ticker']}/candlesticks", start_ts=int(D - 3600), end_ts=int(D), period_interval=1)
            except RuntimeError:
                return
            json.dump([(x["end_period_ts"], (x.get("yes_ask") or {}).get("close_dollars"), (x.get("yes_bid") or {}).get("close_dollars"))
                       for x in (j or {}).get("candlesticks", [])], open(g, "w"))
        with ThreadPoolExecutor(6) as ex:
            list(ex.map(one, ms))
        print(ser, "done", flush=True)


def obs(ser):
    out = collections.defaultdict(list)
    for r in csv.DictReader(io.StringIO(open(os.path.join(OUT, ser + "_obs.csv")).read())):
        if r.get("tmpf") in (None, "M", ""):
            continue
        out[r["valid"][:10]].append((r["valid"][11:16], float(r["tmpf"])))
    return out


def run(cap=0.90, placebo=False):
    tr = []
    for ser, (lat, lon, tz) in CITY.items():
        O = obs(ser); ms = json.load(open(os.path.join("data/pm_weather", ser + "_mk.json")))
        ev = collections.defaultdict(list)
        for m in ms:
            ev[m["event_ticker"]].append(m)
        for e, mm in ev.items():
            d = day_of(e); rows = [x for x in O.get(d.isoformat(), []) if x[0] <= "16:00"]
            if len(rows) < 10:
                continue
            mx = max(v for _, v in rows); now = rows[-1][1]
            if now > mx - 2:
                continue                                 # only when it is clearly cooling (peak likely passed)
            target = round(mx) + (2 if placebo else 0)
            pick = next((m for m in mm if bracket(m)[0] <= target <= bracket(m)[1]), None)
            if placebo and pick is not None:
                above = [m for m in mm if bracket(m)[0] > round(mx)]
                pick = min(above, key=lambda m: bracket(m)[0]) if above else None
            if not pick:
                continue
            g = os.path.join(OUT, "c", pick["ticker"] + ".json")
            if not os.path.exists(g):
                continue
            q = [x for x in json.load(open(g)) if x[1] is not None]
            if not q:
                continue
            a = float(q[-1][1])
            if not (0.02 <= a <= cap):
                continue
            won = pick["result"] == "yes"
            tr.append(dict(city=ser, day=d.isoformat(), ask=a, won=won, net=(1 - a if won else -a) - fee(a) - SLIP, mx=mx, now=now))
    return tr


def main():
    tr = run()
    print("PM-16 trades %d (city-days, cooling by 4pm, bracket of max-so-far ask <= 90c)" % len(tr))
    if not tr:
        return
    print("  won %.1f%% at avg ask %.3f; net $%+.2f avg %+.4f" % (100 * np.mean([t["won"] for t in tr]), np.mean([t["ask"] for t in tr]),
                                                                sum(t["net"] for t in tr), np.mean([t["net"] for t in tr])))
    for c in CITY:
        v = [t for t in tr if t["city"] == c]
        if v:
            print("  %-10s n=%3d won %.0f%% avg ask %.2f net $%+.2f" % (c, len(v), 100 * np.mean([t["won"] for t in v]), np.mean([t["ask"] for t in v]),
                                                                       sum(t["net"] for t in v)))
    report("PM-16 Kalshi daily high, buy the max-so-far bracket at 4pm when cooling (per city-day)", [t["net"] for t in tr], [t["day"] for t in tr])
    for cap in (0.85, 0.95):
        v = [t["net"] for t in run(cap)]; print("  ask cap %.2f: n=%d net $%+.2f t %+.2f" % (cap, len(v), sum(v), tstat(v)))
    v = [t["net"] for t in run(placebo=True)]; print("  placebo (bracket above): n=%d net $%+.2f t %+.2f" % (len(v), sum(v), tstat(v)))
    d = collections.defaultdict(float)
    for t in tr:
        d[t["day"]] += t["net"]
    print("  days %d; drop best 2 days: $%+.2f -> $%+.2f" % (len(d), sum(d.values()), sum(d.values()) - sum(sorted(d.values())[-2:])))


if __name__ == "__main__":
    fetch() if "fetch" in sys.argv else main()
