"""Archive 1-minute micro futures bars (MES, MNQ) from Yahoo's free feed (12/1).
Yahoo only serves 1-min bars for the last ~30 days, 7 days per request, so this must run at least every few weeks.
It merges into data/futures_1m_<SYM>.csv (ts_utc, open, high, low, close, volume) and never deletes rows.
Usage: python futures_archive.py
"""
import os, csv, time, requests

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


def main():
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
