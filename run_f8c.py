"""F-8c: EEM-vs-TLT daily fade with the signal taken at 15:45 ET (executable) and entry at that day's close (pre-declared in sweep_log)."""
import os, json, datetime
import numpy as np, pandas as pd, requests
from dotenv import load_dotenv
from core.backtest import report, tstat
load_dotenv(".env")
H = {"APCA-API-KEY-ID": os.environ["ALPACA_KEY_10K"], "APCA-API-SECRET-KEY": os.environ["ALPACA_SECRET_10K"]}
OUT = "data/f8c"; os.makedirs(OUT, exist_ok=True)


def bars(sym, tf):
    f = os.path.join(OUT, f"{sym}_{tf}.json")
    if os.path.exists(f):
        return json.load(open(f))
    out, tok = [], None
    while True:
        p = dict(symbols=sym, timeframe=tf, start="2016-01-01", end="2026-11-30", adjustment="all", feed="sip", limit=10000)
        if tok:
            p["page_token"] = tok
        j = requests.get("https://data.alpaca.markets/v2/stocks/bars", params=p, headers=H, timeout=60).json()
        out += [(b["t"], b["c"]) for b in j.get("bars", {}).get(sym, [])]
        tok = j.get("next_page_token")
        if not tok:
            break
    json.dump(out, open(f, "w")); return out


ET = "America/New_York"
P = {}
for s in ("EEM", "TLT"):
    d = pd.Series({pd.Timestamp(t).tz_convert(ET).date(): c for t, c in bars(s, "1Day")})
    q = pd.Series({pd.Timestamp(t).tz_convert(ET): c for t, c in bars(s, "15Min")})
    q = q[q.index.time == datetime.time(15, 30)]                        # bar 15:30-15:45 -> its close = the 15:45 price
    P[s] = (d.sort_index(), pd.Series(q.values, index=[x.date() for x in q.index]))
days = sorted(set(P["EEM"][0].index) & set(P["TLT"][0].index) & set(P["EEM"][1].index) & set(P["TLT"][1].index))
print("days with daily closes + a 15:45 price:", len(days), days[0], "->", days[-1])
E, Ei = P["EEM"]; T, Ti = P["TLT"]
dl = {d: i for i, d in enumerate(days)}


def run(th=0.02, hold=2, C=0.0012, rand=None):
    out = []; i = 1
    while i < len(days) - hold:
        d0, d1 = days[i - 1], days[i]
        sig = (Ei[d1] / E[d0] - 1) - (Ti[d1] / T[d0] - 1)
        hit = rand[i] if rand is not None else abs(sig) > th
        s = ((1 if (i * 7919) % 2 else -1) if rand is not None else (-1 if sig > 0 else 1))
        if hit:
            e = days[i + hold]
            out.append((d1, 100 * (s * (E[e] / E[d1] - 1) - s * (T[e] / T[d1] - 1) - C))); i += hold
        else:
            i += 1
    return out


t = run(); x = [r for _, r in t]
report("F-8c EEM-TLT fade, signal at 15:45, enter at the close (% per trade, 0.03%/side)", x, [d for d, _ in t], unit="%")
for th in (0.016, 0.024):
    v = [r for _, r in run(th)]; print("  threshold %.1f%%: n=%d avg %+.3f%% t %+.2f" % (100 * th, len(v), np.mean(v), tstat(v)))
rng = np.random.default_rng(83); p = len(t) / len(days)
pl = [tstat([r for _, r in run(rand=rng.random(len(days)) < p)]) for _ in range(100)]
print("  placebo random days x100: t median %+.2f, 95th %+.2f" % (np.median(pl), np.percentile(pl, 95)))
srt = sorted(x); print("  drop best 2: avg %+.3f%% t %+.2f" % (np.mean(srt[:-2]), tstat(srt[:-2])))
