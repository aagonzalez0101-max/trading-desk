"""F-35: S&P 500 short-term reversal (pre-declared in results/sweep_log.csv). Wikipedia membership + Yahoo prices (free)."""
import re, datetime, os
import numpy as np, pandas as pd, requests, yfinance as yf
from core.backtest import report, tstat

H = {"User-Agent": "Mozilla/5.0 (research script)"}
wp = lambda page: requests.get("https://en.wikipedia.org/w/api.php", params=dict(action="parse", page=page, prop="wikitext", format="json"),
                               headers=H, timeout=60).json()["parse"]["wikitext"]["*"]
cur_w = wp("List of S&P 500 companies"); cur_t = cur_w[:cur_w.find("\n|}")]
current = set(re.findall(r"\{\{(?:NyseSymbol|NasdaqSymbol|nyse|nasdaq|NYSE|NASDAQ)\|([A-Z.\-]+)\}\}", cur_t, flags=re.I))
print("current members parsed:", len(current))
w = wp("Historical components of the S&P 500"); tab = w[w.find('id="changes"'):]; tab = tab[:tab.find("\n|}")]
rows = []; last_d = None
clean = lambda x: re.sub(r"<.*?>|\[\[|\]\]", "", x).strip()
tk = lambda x: x.strip() if re.match(r"^[A-Z][A-Z.\-]{0,5}$", x.strip()) else ""
for chunk in tab.split("\n|-")[1:]:
    cells = [ln.lstrip("|").strip() for ln in chunk.split("\n") if ln.startswith("|")]
    if not cells:
        continue
    try:
        d = datetime.datetime.strptime(clean(cells[0]), "%B %d, %Y").date(); cells = cells[1:]; last_d = d
    except ValueError:
        if last_d is None:
            continue
        d = last_d
    rows.append((d, tk(cells[0]) if cells else "", tk(cells[2]) if len(cells) > 2 else ""))
rows.sort(reverse=True)
mem = set(current); spans = []                           # walk back: before change d, members = after - added + removed
for d, a, r in rows:
    spans.append((d, frozenset(mem)))
    if a: mem.discard(a)
    if r: mem.add(r)
spans.append((datetime.date(1990, 1, 1), frozenset(mem)))
spans = sorted(spans)                                      # (from_date, members valid from that date on)
allt = sorted({t.replace(".", "-") for _, s in spans for t in s} | {"SPY"})
cache = "data/f35_prices.pkl"
if os.path.exists(cache):
    px = pd.read_pickle(cache)
else:
    old = pd.read_pickle("data/f28_prices.pkl"); need = [t for t in allt if t not in old.columns]
    print("downloading", len(need)); new = yf.download(need, start="2004-10-01", auto_adjust=True, progress=False, threads=True)["Close"]
    px = old.join(new, how="outer"); px.to_pickle(cache)
px = px.loc["2005-01-01":]; px = px.loc[:, px.notna().sum() > 50]
print("tickers with prices:", px.shape[1], "of", len(allt))
r5 = px / px.shift(5) - 1; dates = px.index; spy = px["SPY"]
sp_dates = [pd.Timestamp(d) for d, _ in spans]


def members(t):
    i = np.searchsorted(sp_dates, t, side="right") - 1
    return [m.replace(".", "-") for m in spans[i][1]]


C = 0.0005; N = 10; H5 = 5
rng = np.random.default_rng(35)
res = []; cover = []
for i in range(6, len(dates) - H5 - 1, H5):                # non-overlapping cohorts
    t = dates[i]; sig = r5.iloc[i - 1]
    m = [x for x in members(t) if x in sig.index and not np.isnan(sig[x]) and not np.isnan(px[x].iloc[i]) and not np.isnan(px[x].iloc[i + H5])]
    cover.append(len(m))
    if len(m) < 100:
        continue
    s = sig[m].sort_values(); lo, hi = list(s.index[:N]), list(s.index[-N:])
    fwd = px[m].iloc[i + H5] / px[m].iloc[i] - 1; sr = spy.iloc[i + H5] / spy.iloc[i] - 1
    L = fwd[lo].mean() - sr - 2 * C; S = sr - fwd[hi].mean() - 2 * C
    pk = rng.choice(m, 2 * N, replace=False); P = fwd[pk[:N]].mean() - fwd[pk[N:]].mean() - 4 * C
    res.append((t.date(), 100 * (L + S) / 2, 100 * L, 100 * S, 100 * P))
print("avg members priced per cohort: %.0f" % np.mean(cover))
k = [r[0] for r in res]
report("F-35 reversal 10 worst long / 10 best short, 5-day hold (% per $ per cohort)", [r[1] for r in res], k, unit="%")
for j, lab in ((2, "long losers vs SPY"), (3, "short winners vs SPY"), (4, "PLACEBO random 10/10")):
    v = [r[j] for r in res]; print("  %s: avg %+.3f%% t %+.2f" % (lab, np.mean(v), tstat(v)))
v = [r[1] for r in res if r[0].year >= 2016]; print("  2016-2026: n=%d avg %+.3f%% t %+.2f" % (len(v), np.mean(v), tstat(v)))
for y in range(2005, 2027, 3):
    v = [r[1] for r in res if y <= r[0].year < y + 3]; print("   %d-%d avg %+.3f%% t %+.2f" % (y, y + 2, np.mean(v), tstat(v)))
