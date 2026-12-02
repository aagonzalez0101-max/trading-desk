"""Archive 1-minute micro futures bars (MES, MNQ) from Yahoo's free feed (12/1).
Yahoo only serves 1-min bars for the last ~30 days, 7 days per request, so this must run at least every few weeks.
It merges into data/futures_1m_<SYM>.csv (ts_utc, open, high, low, close, volume) and never deletes rows.
Usage: python futures_archive.py                        # local: data/futures_1m_<SYM>.csv
       python futures_archive.py --store collected/futures   # GitHub (12/1): one gzip per symbol per UTC month, committed
"""
import os, csv, gzip, sys, time, datetime, requests

HERE = os.path.dirname(os.path.abspath(__file__))
SYMS = ("MES=F", "MNQ=F")


def fetch(sym, start, end):
    j = requests.get("https://query1.finance.yahoo.com/v8/finance/chart/" + sym,
                     params={"interval": "1m", "period1": start, "period2": end},
                     headers={"User-Agent": "Mozilla/5.0"}, timeout=30).json()
    r = (j.get("chart", {}).get("result") or [None])[0]
    if not r or not r.get("timestamp"):
        return []
    q = r["indicators"]["quote"][0]
    return [(t, q["open"][i], q["high"][i], q["low"][i], q["close"][i], q["volume"][i])
            for i, t in enumerate(r["timestamp"]) if None not in (q["open"][i], q["close"][i])]


def store(sym, rows, folder):
    """merge rows into <folder>/<SYM>_<YYYY-MM>.csv.gz (one file per UTC month: a daily commit only rewrites the current month)."""
    os.makedirs(folder, exist_ok=True)
    by = {}
    for r in rows:
        by.setdefault(datetime.datetime.fromtimestamp(int(r[0]), datetime.timezone.utc).strftime("%Y-%m"), []).append(r)
    added = 0
    for ym, rs in by.items():
        path = os.path.join(folder, "%s_%s.csv.gz" % (sym, ym))
        have = {}
        if os.path.exists(path):
            for row in csv.reader(gzip.open(path, "rt")):
                have[int(row[0])] = row
        n0 = len(have)
        for r in rs:
            have[int(r[0])] = list(r)
        added += len(have) - n0
        with gzip.open(path, "wt", newline="") as f:
            csv.writer(f).writerows(have[k] for k in sorted(have))
    return added


def main():
    if "--store" in sys.argv:
        folder = os.path.join(HERE, sys.argv[sys.argv.index("--store") + 1]); now = int(time.time())
        for sym in SYMS:
            rows = []
            for k in range(4, -1, -1):
                rows += fetch(sym, now - (k + 1) * 6 * 86400, now - k * 6 * 86400); time.sleep(0.5)
            print("%s: fetched %d bars, +%d new -> %s" % (sym, len(rows), store(sym.split("=")[0], rows, folder), folder))
        return
    os.makedirs(os.path.join(HERE, "data"), exist_ok=True)
    now = int(time.time())
    for sym in SYMS:
        path = os.path.join(HERE, "data", "futures_1m_%s.csv" % sym.split("=")[0])
        have = {}
        if os.path.exists(path):
            for row in csv.reader(open(path)):
                have[int(row[0])] = row
        before = len(have)
        for k in range(4, -1, -1):                       # ~29 days back, 6-day chunks
            s, e = now - (k + 1) * 6 * 86400, now - k * 6 * 86400
            for row in fetch(sym, s, e):
                have[int(row[0])] = list(row)
            time.sleep(0.5)
        with open(path, "w", newline="") as f:
            csv.writer(f).writerows(have[k] for k in sorted(have))
        print("%s: %d bars (+%d new) -> %s" % (sym, len(have), len(have) - before, os.path.basename(path)))


if __name__ == "__main__":
    main()
