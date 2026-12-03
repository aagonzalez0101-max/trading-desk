"""F-28: S&P 500 inclusion unwind (pre-declared in results/sweep_log.csv). Wikipedia change history + Yahoo prices (free)."""
import re, datetime, json, os
import numpy as np, pandas as pd, requests, yfinance as yf
from core.backtest import report, tstat

H = {"User-Agent": "Mozilla/5.0 (research script)"}
w = requests.get("https://en.wikipedia.org/w/api.php", params=dict(action="parse", page="Historical components of the S&P 500", prop="wikitext",
                                                                    format="json"), headers=H, timeout=60).json()["parse"]["wikitext"]["*"]
tab = w[w.find('id="changes"'):]; tab = tab[:tab.find("\n|}")]
rows = []; last_d = None; ANN = {}
for chunk in tab.split("\n|-")[1:]:
    cells = [ln.lstrip("|").strip() for ln in chunk.split("\n") if ln.startswith("|")]      # one cell per line; blanks kept in place
    if not cells:
        continue
    clean = lambda x: re.sub(r"<.*?>|\[\[|\]\]", "", x).strip()
    try:
        d = datetime.datetime.strptime(clean(cells[0]), "%B %d, %Y").date(); cells = cells[1:]; last_d = d
    except ValueError:
        if last_d is None:
            continue
        d = last_d                                                                            # merged date cell (rowspan)
    tk = lambda x: x.strip() if re.match(r"^[A-Z][A-Z.\-]{0,5}$", x.strip()) else ""
    add = tk(cells[0]) if len(cells) > 0 else ""; rem = tk(cells[2]) if len(cells) > 2 else ""
    m = re.search(r"date\s*=\s*([A-Z][a-z]+ \d{1,2}, \d{4})", chunk)
    try:
        ann = datetime.datetime.strptime(m.group(1), "%B %d, %Y").date() if m else None
    except ValueError:
        ann = None
    ANN[(d, add)] = ann if (ann and ann < d and (d - ann).days <= 45) else None
    rows.append((d, add, rem))
rows = [r for r in rows if r[0].year >= 2005]
print("changes since 2005:", len(rows), "| with an added ticker:", sum(1 for r in rows if r[1]), "| removed:", sum(1 for r in rows if r[2]))
tick = sorted({r[1].replace(".", "-") for r in rows if r[1]} | {r[2].replace(".", "-") for r in rows if r[2]} | {"SPY"})
cache = "data/f28_prices.pkl"
if os.path.exists(cache):
    px = pd.read_pickle(cache)
else:
    px = yf.download(tick, start="2004-10-01", auto_adjust=True, progress=False)["Close"]; px.to_pickle(cache)
idx = px.index; spy = px["SPY"]


def trade(sym, d, hold=5, short=True, C=0.002):
    sym = sym.replace(".", "-")
    if sym not in px or px[sym].dropna().empty:
        return None
    e = idx.searchsorted(pd.Timestamp(d)) - 1                      # last trading day before the effective date
    if e < 1 or e + hold >= len(idx):
        return None
    s = px[sym]
    if np.isnan(s.iloc[e]) or np.isnan(s.iloc[e + hold]):
        return None
    sg = -1 if short else 1
    return 100 * (sg * (s.iloc[e + hold] / s.iloc[e] - 1) - sg * (spy.iloc[e + hold] / spy.iloc[e] - 1) - C)


adds = [(d, a) for d, a, _ in rows if a]; rems = [(d, r) for d, _, r in rows if r]
t = [(d, trade(a, d)) for d, a in adds]; t = [(d, x) for d, x in t if x is not None]
print("additions priced: %d of %d" % (len(t), len(adds)))
report("F-28 short S&P additions vs SPY, effective close -> +5 days (% per trade)", [x for _, x in t], [d for d, _ in t], unit="%")
for h in (3, 10):
    v = [x for x in (trade(a, d, h) for d, a in adds) if x is not None]; print("  exit %d days: n=%d avg %+.3f%% t %+.2f" % (h, len(v), np.mean(v), tstat(v)))
v = [x for x in (trade(r, d, short=False) for d, r in rems) if x is not None]
print("  REMOVED stocks (long, should rebound): n=%d avg %+.3f%% t %+.2f" % (len(v), np.mean(v), tstat(v)))
rng = np.random.default_rng(28); pl = []
for _ in range(100):
    vv = []
    for d, a in adds:
        rd = idx[rng.integers(300, len(idx) - 20)].date()
        x = trade(a, rd)
        if x is not None:
            vv.append(x)
    pl.append(tstat(vv))
print("  placebo (same stocks, random dates) x100: t median %+.2f, 95th %+.2f" % (np.median(pl), np.percentile(pl, 95)))
for lab, a, b in (("2005-2015", 2005, 2016), ("2016-2026", 2016, 2027)):
    vv = [x for d, x in t if a <= d.year < b]; print("  %s: n=%d avg %+.3f%% t %+.2f" % (lab, len(vv), np.mean(vv), tstat(vv)))


# ---------------- F-29: announcement -> effective-close run-up (pre-declared) ----------------
def runup(sym, ann, eff, C=0.002, shift=None):
    sym = sym.replace(".", "-")
    if sym not in px or px[sym].dropna().empty:
        return None
    a = idx.searchsorted(pd.Timestamp(ann)) + 1                    # NEXT trading day's close after the announcement (safe)
    e = idx.searchsorted(pd.Timestamp(eff)) - 1                    # effective close
    if shift is not None:
        a, e = shift, shift + (e - a)
    if a < 1 or e <= a or e >= len(idx):
        return None
    s = px[sym]
    if np.isnan(s.iloc[a]) or np.isnan(s.iloc[e]):
        return None
    return 100 * ((s.iloc[e] / s.iloc[a] - 1) - (spy.iloc[e] / spy.iloc[a] - 1) - C)


ev = [(d, a, ANN.get((d, a))) for d, a, _ in rows if a and ANN.get((d, a))]
print("\nadditions with an announcement date:", len(ev))
r29 = [(d, runup(a, an, d)) for d, a, an in ev]; r29 = [(d, x) for d, x in r29 if x is not None]
report("F-29 buy S&P additions from announcement (+1 day) to the effective close vs SPY (% per trade)", [x for _, x in r29], [d for d, _ in r29], unit="%")
rng = np.random.default_rng(29); pl = []
for _ in range(100):
    vv = [runup(a, an, d, shift=int(rng.integers(300, len(idx) - 40))) for d, a, an in ev]
    pl.append(tstat([x for x in vv if x is not None]))
print("  placebo (same stocks/lengths, random dates) x100: t median %+.2f, 95th %+.2f" % (np.median(pl), np.percentile(pl, 95)))
for lab, a, b in (("2005-2015", 2005, 2016), ("2016-2026", 2016, 2027)):
    vv = [x for d, x in r29 if a <= d.year < b]; print("  %s: n=%d avg %+.3f%% t %+.2f" % (lab, len(vv), np.mean(vv) if vv else 0, tstat(vv)))
