"""PM-17: the betting desk's prop-model legs bought on Kalshi at real prices (pre-declared in results/sweep_log.csv)."""
import json, os, datetime
from concurrent.futures import ThreadPoolExecutor
import numpy as np
from core.backtest import report, tstat
from run_pm_sharp_study import get, ts
from run_pm_props import K, norm, fee

SER = {"Points": "KXNBAPTS", "Rebounds": "KXNBAREB", "Assists": "KXNBAAST", "3-PT Made": "KXNBA3PT"}
OUT = "data/pm17"; os.makedirs(OUT, exist_ok=True)
legs = [json.loads(l) for l in open("../sports betting/prop_model_paper.jsonl", encoding="utf-8") if l.strip()]
legs = [l for l in legs if l.get("kind") == "leg" and l.get("sp") == "nba" and l["stat"] in SER and l.get("result") in ("W", "L")]
seen = set(); L2 = []
for l in legs:                                         # same pick logged twice (am/pm runs) counts once
    k = (l["day"], l["player"], l["stat"], l["line"], l["side"])
    if k not in seen:
        seen.add(k); L2.append(l)
legs = L2; print("graded single-stat NBA legs:", len(legs))
mf = os.path.join(OUT, "markets.json")
if not os.path.exists(mf):
    lo = int(ts("2026-11-21T00:00:00+00:00")); hi = int(ts("2026-12-03T12:00:00+00:00"))

    def one(ser):
        out, cur = [], None
        for _ in range(100):
            p = dict(series_ticker=ser, limit=1000, min_close_ts=lo, max_close_ts=hi)
            if cur:
                p["cursor"] = cur
            j = get(K + "/markets", **p) or {}
            for m in j.get("markets", []):
                if ":" in (m.get("yes_sub_title") or "") and m.get("occurrence_datetime"):
                    out.append(dict(tk=m["ticker"], ser=ser, who=norm(m["yes_sub_title"].split(":")[0]), line=float(m.get("floor_strike") or -1),
                                    occ=m["occurrence_datetime"], res=m.get("result"), sub=m["yes_sub_title"]))
            cur = j.get("cursor")
            if not cur or not j.get("markets"):
                break
        return out
    ms = []
    with ThreadPoolExecutor(4) as ex:
        for r in ex.map(one, SER.values()):
            ms += r
    json.dump(ms, open(mf, "w"))
ms = json.load(open(mf)); print("kalshi NBA prop markets in window:", len(ms), "| sample:", ms[0]["sub"] if ms else "-", ms[0]["line"] if ms else "")
idx = {}
for m in ms:
    idx.setdefault((m["ser"], m["who"], m["line"]), []).append(m)
rows = []
for l in legs:
    st = ts(l["start"]); cands = [m for m in idx.get((SER[l["stat"]], norm(l["player"]), float(l["line"])), []) if abs(ts(m["occ"]) - st) < 12 * 3600]
    if cands:
        rows.append((l, cands[0]))
print("matched to a Kalshi market at the same line:", len(rows))


def candles(m, t_buy):
    f = os.path.join(OUT, m["tk"] + ".json")
    if not os.path.exists(f):
        j = get(f"{K}/series/{m['ser']}/markets/{m['tk']}/candlesticks", start_ts=int(t_buy - 6 * 3600), end_ts=int(t_buy), period_interval=1) or {}
        json.dump([(x["end_period_ts"], (x.get("yes_ask") or {}).get("close_dollars"), (x.get("yes_bid") or {}).get("close_dollars"))
                   for x in j.get("candlesticks", [])], open(f, "w"))
    return json.load(open(f))


tr = []
for l, m in rows:
    st = ts(l["start"]); lg = datetime.datetime.fromisoformat(l["logged"]).timestamp() + 6 * 3600   # logged is CT naive -> UTC
    t_buy = min(max(lg, st - 3 * 3600), st - 900)
    c = [x for x in candles(m, t_buy) if x[1] and x[2] and x[0] <= t_buy]
    if not c or m["res"] not in ("yes", "no"):
        continue
    ask, bid = float(c[-1][1]), float(c[-1][2])
    price = ask if l["side"] == "over" else 1 - bid
    if not 0.02 <= price <= 0.98:
        continue
    win = (m["res"] == "yes") == (l["side"] == "over")
    tr.append(dict(day=l["day"], p=l["p"], price=price, win=win, net=(1.0 if win else 0.0) - price - fee(price) - 0.01))
print("priced trades:", len(tr))
if tr:
    report("PM-17 model legs on Kalshi ($ per 1 contract)", [t["net"] for t in tr], [t["day"] for t in tr])
    print("  hit %.1f%% vs avg price paid %.1fc (+fee+slip %.1fc); model said %.1f%%" % (100 * np.mean([t["win"] for t in tr]), 100 * np.mean([t["price"] for t in tr]),
          100 * np.mean([t["price"] + fee(t["price"]) + .01 for t in tr]), 100 * np.mean([t["p"] for t in tr])))
    json.dump(tr, open(os.path.join(OUT, "trades.json"), "w"))
