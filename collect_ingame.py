"""K-NC1 collector: Kalshi game-winner prices next to ESPN's live score/clock, every ~30 s while any game is live (free, no keys).
Rows -> collected/ingame/<UTC date>_<run id>.jsonl.gz: one 'espn' row per live game + one 'kal' row per market of today's games, written only
when something changed, plus a 'pass' heartbeat. Matching Kalshi <-> ESPN is done at analysis time (Kalshi event tickers carry team codes).
    python collect_ingame.py once
    python collect_ingame.py run 335        # GitHub job: loop ~5.6 h
"""
import datetime, gzip, json, os, sys, time
import requests

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "collected", "ingame")
ESPN = {"nba": "basketball/nba", "nhl": "hockey/nhl", "nfl": "football/nfl", "cfb": "football/college-football"}
KAL = {"nba": "KXNBAGAME", "nhl": "KXNHLGAME", "nfl": "KXNFLGAME", "cfb": "KXNCAAFGAME"}
K = "https://api.elections.kalshi.com/trade-api/v2"
S = requests.Session(); S.headers.update({"User-Agent": "Mozilla/5.0"})
_last = {}


def j(url, **p):
    try:
        r = S.get(url, params=p, timeout=20)
        return r.json() if r.status_code == 200 else None
    except Exception:
        return None


def once():
    os.makedirs(OUT, exist_ok=True)
    ts = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    rows, live = [], 0
    for lg, path in ESPN.items():
        for e in (j(f"https://site.api.espn.com/apis/site/v2/sports/{path}/scoreboard") or {}).get("events", []):
            c = e["competitions"][0]; st = c["status"]
            if st["type"]["state"] != "in":
                continue
            live += 1
            teams = {t["homeAway"]: (t["team"]["abbreviation"], t["team"].get("displayName"), t.get("score")) for t in c["competitors"]}
            rows.append(("espn", e["id"], dict(lg=lg, id=e["id"], name=e.get("shortName"), period=st.get("period"), clock=st.get("displayClock"),
                                                secs=st.get("clock"), home=teams.get("home"), away=teams.get("away"))))
    if live:                                             # Kalshi only while something is live (keeps the files small)
        today = datetime.datetime.now(datetime.timezone.utc)
        for lg, ser in KAL.items():
            for m in (j(f"{K}/markets", series_ticker=ser, status="open", limit=1000) or {}).get("markets", []):
                occ = m.get("occurrence_datetime") or ""
                try:
                    t = datetime.datetime.fromisoformat(occ.replace("Z", "+00:00"))
                except ValueError:
                    continue
                if abs((t - today).total_seconds()) > 8 * 3600:
                    continue                             # only games happening now-ish
                rows.append(("kal", m["ticker"], dict(lg=lg, tk=m["ticker"], ev=m["event_ticker"], team=m.get("yes_sub_title"),
                                                       ask=m.get("yes_ask_dollars"), bid=m.get("yes_bid_dollars"), last=m.get("last_price_dollars"))))
    n = 0
    with gzip.open(os.path.join(OUT, f"{ts[:10]}_{os.getenv('GITHUB_RUN_ID', 'local')}.jsonl.gz"), "at", encoding="utf-8") as f:
        for src, key, r in rows:
            sig = json.dumps(r, sort_keys=True)
            if _last.get((src, key)) == sig:
                continue
            _last[(src, key)] = sig
            f.write(json.dumps(dict(ts=ts, src=src, **r)) + "\n"); n += 1
        f.write(json.dumps(dict(ts=ts, src="pass", live=live, written=n)) + "\n")
    return ts, live, n


if __name__ == "__main__":
    if sys.argv[1:2] == ["run"]:
        end = time.time() + 60 * float(sys.argv[2] if len(sys.argv) > 2 else 335)
        while time.time() < end:
            t0 = time.time()
            try:
                print(*once(), flush=True)
            except Exception as e:
                print("pass failed:", e, flush=True)
            time.sleep(max(5, 30 - (time.time() - t0)))
    else:
        print(*once())
