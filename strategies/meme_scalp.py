"""MEME-COIN SCALP PAPER ARENA (user 12/4: "be a degenerate then and fast trade meme coins in seconds ... on paper").
Solana meme coins, DexScreener free API (no key), price polled every ~10 seconds. PAPER ONLY: no wallet, no keys, no orders.
Pre-declared in results/sweep_log.csv (MC-1..MC-3) BEFORE the first paper trade. Long only (a DEX has no short side).

Each bot: $1,000 paper, $20 per trade (2% -- a rug can take the whole position, so the position IS the risk).
Cost per side: 1.25% (DEX fee + slippage + priority fee) + price impact (trade size / pool liquidity). ~2.5%+ round trip.
  MC-1 pump_follow : 5-min move >= +15%, buys >= 1.3x sells (and >= 50), pool >= $15k  -> buy.   exit +25% / -12% / 10 min
  MC-2 dip_bounce  : 5-min move <= -20%, pair older than 30 min, pool >= $15k and >= 70% of its peak (not a rug) -> buy.
                     exit +15% / -12% / 10 min
  MC-3 fresh_boost : token just showed up in DexScreener's paid-boost feed, pool >= $10k -> buy at the first price seen.
                     exit +30% / -20% / 30 min
Exits fill at the first OBSERVED price past the level (a 10-second gap fills worse, as it would live). Rug rules: pool down 70% from
entry or the pair missing from the API for 2+ minutes -> closed at -100%. One position per token per rule, 10-min cooldown after.
    python -m strategies.meme_scalp run --minutes 330     # the GitHub loop
    python -m strategies.meme_scalp status
"""
import datetime, gzip, json, os, sys, time
import requests

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG = os.path.join(HERE, "results", "meme_scalp.jsonl")
SNAP = os.path.join(HERE, "collected", "meme")
API = "https://api.dexscreener.com"
H = {"User-Agent": "Mozilla/5.0"}
BANK, SIZE, COST = 1000.0, 20.0, 0.0125
RULES = {"pump_follow": (0.25, 0.12, 600), "dip_bounce": (0.15, 0.12, 600), "fresh_boost": (0.30, 0.20, 1800)}
MOON = {"pump_moon": ("pump_follow", 2.0, 0.12, 300), "dip_moon": ("dip_bounce", 2.0, 0.12, 300),    # user 12/4: take profit +200%
        "boost_moon": ("fresh_boost", 2.0, 0.20, 300)}                                               # (MC-1m..3m, --fast only)
WATCH_SECS, POLL, COOLDOWN, GONE = 3 * 3600, 10, 600, 120
MAXHOLD = 10 ** 9   # --fast: every rule capped at 5 min (MC-1f..3f)
WIDE = False        # --fast 12/4: also watch GeckoTerminal's 5-min trending + new Solana pools and DexScreener ads (MC-*w)
LOOSE = {"pump_loose": (0.20, 0.12, 300), "dip_loose": (0.12, 0.12, 300)}   # MC-4/MC-5 (--fast only): looser triggers
SKIP = {"So11111111111111111111111111111111111111112", "EPjFWdd5AufqSSqxM8RnHHK9hCBjQbVVdaqtUcmPRyZnvC", "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB"}


def get(path):
    for k in range(3):
        try:
            r = requests.get(API + path, headers=H, timeout=15)
            if r.status_code == 429:
                time.sleep(5 + 5 * k); continue
            return r.json()
        except (requests.RequestException, ValueError):
            time.sleep(2 + 2 * k)
    return None


def num(x, d=0.0):
    try:
        return float(x)
    except (TypeError, ValueError):
        return d


class Arena:
    def __init__(self):
        self.watch = {}        # token -> {"added": ts, "boost": bool, "peak_liq": x, "last_seen": ts}
        self.open = {}         # (rule, token) -> position
        self.cool = {}         # (rule, token) -> ts allowed again
        self.seen_boosts = set()
        self.last_disc = 0
        self.last_snap = {}

    def discover(self, now):
        first = not self.seen_boosts
        for path, boost in (("/token-profiles/latest/v1", False), ("/token-boosts/latest/v1", True), ("/token-boosts/top/v1", False)):
            for x in get(path) or []:
                if not isinstance(x, dict) or x.get("chainId") != "solana":
                    continue
                t = x.get("tokenAddress")
                new_boost = boost and t not in self.seen_boosts and not first     # first sweep = old boosts, not "just paid"
                if boost:
                    self.seen_boosts.add(t)
                w = self.watch.setdefault(t, {"added": now, "boost": False, "peak_liq": 0.0, "last_seen": now})
                w["boost"] = w["boost"] or new_boost
                w["added"] = max(w["added"], now) if new_boost else w["added"]
        if WIDE:
            for x in get("/ads/latest/v1") or []:
                if isinstance(x, dict) and x.get("chainId") == "solana" and x.get("tokenAddress"):
                    self.watch.setdefault(x["tokenAddress"], {"added": now, "boost": False, "peak_liq": 0.0, "last_seen": now})
            for path in ("trending_pools?duration=5m&page=1", "trending_pools?duration=5m&page=2", "trending_pools?duration=5m&page=3",
                         "new_pools?page=1", "new_pools?page=2"):
                try:
                    d = requests.get("https://api.geckoterminal.com/api/v2/networks/solana/" + path,
                                     headers={**H, "Accept": "application/json"}, timeout=15).json().get("data") or []
                except (requests.RequestException, ValueError):
                    d = []
                for x in d:
                    t = (((x.get("relationships") or {}).get("base_token") or {}).get("data") or {}).get("id", "").replace("solana_", "")
                    if t and t not in SKIP:
                        w = self.watch.setdefault(t, {"added": now, "boost": False, "peak_liq": 0.0, "last_seen": now})
                        w["added"] = max(w["added"], now) if "trending" in path else w["added"]   # still trending -> keep watching
        for t in [t for t, w in self.watch.items() if now - w["added"] > WATCH_SECS and not any(k[1] == t for k in self.open)]:
            del self.watch[t]

    def quotes(self):
        from concurrent.futures import ThreadPoolExecutor
        toks, out = list(self.watch), {}
        with ThreadPoolExecutor(6) as ex:
            pages = list(ex.map(lambda i: get("/tokens/v1/solana/" + ",".join(toks[i:i + 30])) or [], range(0, len(toks), 30)))
        for pg in pages:
            for p in pg:
                if not isinstance(p, dict):
                    continue
                t = (p.get("baseToken") or {}).get("address")
                liq = num((p.get("liquidity") or {}).get("usd"))
                if t in self.watch and (t not in out or liq > out[t]["liq"]):        # the token's deepest pool
                    m5 = (p.get("txns") or {}).get("m5") or {}
                    out[t] = dict(px=num(p.get("priceUsd")), liq=liq, ch5=num((p.get("priceChange") or {}).get("m5")) / 100,
                                  buys=int(num(m5.get("buys"))), sells=int(num(m5.get("sells"))), sym=(p.get("baseToken") or {}).get("symbol"),
                                  created=num(p.get("pairCreatedAt")) / 1000, vol5=num((p.get("volume") or {}).get("m5")))
        return out

    def signal(self, rule, t, q, now):
        rule = MOON[rule][0] if rule in MOON else rule
        w = self.watch[t]
        if q["px"] <= 0:
            return False
        if rule == "pump_loose":
            return q["liq"] >= 10000 and q["ch5"] >= 0.10 and q["buys"] >= 30 and q["buys"] >= 1.2 * max(q["sells"], 1)
        if rule == "dip_loose":
            return (q["liq"] >= 10000 and q["ch5"] <= -0.15 and now - q["created"] >= 1800 and q["liq"] >= 0.7 * w["peak_liq"])
        if rule == "pump_follow":
            return q["liq"] >= 15000 and q["ch5"] >= 0.15 and q["buys"] >= 50 and q["buys"] >= 1.3 * max(q["sells"], 1)
        if rule == "dip_bounce":
            return (q["liq"] >= 15000 and q["ch5"] <= -0.20 and now - q["created"] >= 1800 and q["liq"] >= 0.7 * w["peak_liq"])
        if rule == "fresh_boost":
            return w["boost"] and now - w["added"] <= 120 and q["liq"] >= 10000
        return False

    def close(self, key, now, px, how, q=None):
        p = self.open.pop(key)
        gross = px / p["entry"] - 1 if how != "rug" else -1.0
        net = (1 + gross) * (1 - p["exit_cost"]) * (1 - p["entry_cost"]) - 1 if how != "rug" else -1.0
        row = dict(rule=key[0], token=key[1], sym=p["sym"], entry_ts=p["ts"], exit_ts=int(now), entry=p["entry"], exit=px, how=how,
                   move_pct=round(100 * gross, 2), net_pct=round(100 * net, 2), pnl=round(SIZE * net, 2), liq_entry=p["liq"],
                   peak_pct=round(100 * (p.get("peak", p["entry"]) / p["entry"] - 1), 2), universe="wide" if WIDE else "feeds", mode="PAPER", tag="STRATEGY")
        with open(LOG, "a") as f:
            f.write(json.dumps(row) + "\n")
        self.cool[key] = now + COOLDOWN
        print(time.strftime("%H:%M:%S"), "EXIT ", key[0], p["sym"], how, "%+.1f%%" % row["net_pct"], flush=True)

    def step(self, now):
        if now - self.last_disc >= 60:
            self.discover(now); self.last_disc = now
        qs = self.quotes()
        for t, q in qs.items():
            w = self.watch[t]; w["last_seen"] = now; w["peak_liq"] = max(w["peak_liq"], q["liq"])
            if now - self.last_snap.get(t, 0) >= 60:                          # one research snapshot per token per minute
                self.last_snap[t] = now
                os.makedirs(SNAP, exist_ok=True)
                with gzip.open(os.path.join(SNAP, datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d") + ".jsonl.gz"), "at") as f:
                    f.write(json.dumps(dict(ts=int(now), t=t, **{k: q[k] for k in ("px", "liq", "ch5", "buys", "sells", "vol5")})) + "\n")
        for key, p in list(self.open.items()):                                # exits first
            tp, sl, mx = RULES[key[0]]; q = qs.get(key[1])
            if q is not None and q["px"] > 0:
                p["peak"] = max(p.get("peak", p["entry"]), q["px"])
            if q is None or q["px"] <= 0:
                if now - self.watch.get(key[1], {}).get("last_seen", now) >= GONE:
                    self.close(key, now, 0.0, "rug")
                continue
            r = q["px"] / p["entry"] - 1
            p["exit_cost"] = COST + SIZE / max(q["liq"], 1)
            if q["liq"] < 0.3 * p["liq"]:
                self.close(key, now, q["px"], "rug")
            elif r <= -sl:
                self.close(key, now, q["px"], "stop")
            elif r >= tp:
                self.close(key, now, q["px"], "target")
            elif now - p["ts"] >= min(mx, MAXHOLD):
                self.close(key, now, q["px"], "time")
        for t, q in qs.items():                                               # then entries
            for rule in RULES:
                key = (rule, t)
                if key in self.open or self.cool.get(key, 0) > now or not self.signal(rule, t, q, now):
                    continue
                c = COST + SIZE / max(q["liq"], 1)
                self.open[key] = dict(ts=int(now), entry=q["px"], liq=q["liq"], sym=q["sym"], entry_cost=c, exit_cost=c)
                if rule in ("fresh_boost", "boost_moon") and all((r, t) in self.open for r in RULES if "boost" in r):
                    self.watch[t]["boost"] = False
                print(time.strftime("%H:%M:%S"), "ENTRY", rule, q["sym"], "px %.8g liq $%.0f 5m %+.0f%%" % (q["px"], q["liq"], 100 * q["ch5"]), flush=True)

    def run(self, minutes):
        end = time.time() + 60 * minutes
        while time.time() < end:
            t0 = time.time()
            try:
                self.step(t0)
            except Exception as e:                                            # one bad response never kills the run
                print("error:", e, flush=True)
            time.sleep(max(0.0, POLL - (time.time() - t0)))
        for key, p in list(self.open.items()):                                # run over: close at the last price (no dangling)
            q = self.quotes().get(key[1])
            self.close(key, time.time(), q["px"], "end") if q and q["px"] > 0 else self.close(key, time.time(), 0.0, "rug")


def status():
    import numpy as np
    rows = [json.loads(x) for x in open(LOG)] if os.path.exists(LOG) else []
    print("MEME SCALP PAPER ($%.0f/trade, $%.0f per bot, ~2.5%%+ round-trip cost): %d trades" % (SIZE, BANK, len(rows)))
    for rule in RULES:
        v = [r["net_pct"] for r in rows if r["rule"] == rule]
        if v:
            t = np.mean(v) / (np.std(v, ddof=1) / len(v) ** 0.5) if len(v) > 1 and np.std(v) > 0 else 0
            print("  %-12s n=%4d  won %3d  avg %+6.2f%%/trade  t %+.2f  P&L $%+8.2f  rugs %d" % (
                rule, len(v), sum(x > 0 for x in v), np.mean(v), t, sum(r["pnl"] for r in rows if r["rule"] == rule),
                sum(r["how"] == "rug" for r in rows if r["rule"] == rule)))
    print("  total P&L $%+.2f" % sum(r["pnl"] for r in rows))
    if rows:                                     # what-if only, NOT the sizing: the whole bankroll rolled into every trade in order
        b, free, k = BANK, 0, 0
        for r in sorted(rows, key=lambda r: (r["entry_ts"], r["exit_ts"])):
            if r["entry_ts"] >= free:                                     # one trade at a time: the whole roll is in it
                b *= 1 + r["net_pct"] / 100; free = r["exit_ts"]; k += 1
        print("  what-if ALL-IN, one trade at a time (%d of %d trades fit): $%.0f -> $%.2f" % (k, len(rows), BANK, b))


if __name__ == "__main__":
    a = sys.argv[1:]
    if "--fast" in a:                            # user 12/4: $100, in and out in seconds, max hold 5 min, 3-second polls
        LOG = os.path.join(HERE, "results", "meme_fast.jsonl")
        BANK, SIZE, POLL, MAXHOLD, COOLDOWN = 100.0, 2.0, 3, 300, 60
        RULES.update({k: v[1:] for k, v in MOON.items()}); RULES.update(LOOSE)
        WIDE, WATCH_SECS, POLL = True, 3600, 4
    if a and a[0] == "run":
        Arena().run(float(a[a.index("--minutes") + 1]) if "--minutes" in a else 330)
    status()
